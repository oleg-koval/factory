import http.client
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from http.server import HTTPServer
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1] / "service"
sys.path.insert(0, str(SERVICE))
import metrics


class MetricsTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.home / "jobs.sqlite"
        self.conn = self.enterContext(closing(sqlite3.connect(self.db)))
        self.conn.executescript("""
        CREATE TABLE jobs(id TEXT PRIMARY KEY,task TEXT,state TEXT,created REAL,started REAL,ended REAL);
        CREATE TABLE events(id TEXT,state TEXT,at REAL);
        CREATE TABLE job_routes(job_id TEXT PRIMARY KEY,route TEXT);
        CREATE TABLE provider_usage(job_id TEXT,model TEXT,reserved_microusd INTEGER,input_tokens INTEGER,output_tokens INTEGER,cost_microusd INTEGER);
        INSERT INTO jobs VALUES ('secret-1','proof','failed',1,2,10),
        ('secret-2','inspect','interrupted',1,2,11),('secret-3','implement','succeeded',2,5,7),
        ('secret-4','implement','queued',8,NULL,NULL);
        INSERT INTO events VALUES ('secret-3','running',5);
        INSERT INTO job_routes VALUES ('secret-3','direct-pi'), ('secret-4','secret-route');
        """)

    def test_pilot_is_separate_from_checks(self):
        with self.conn:
            self.conn.execute("INSERT INTO jobs VALUES ('docs','pilot','succeeded',1,5,50)")
            self.conn.execute("INSERT INTO events VALUES ('docs','running',5)")
            self.conn.execute("INSERT INTO job_routes VALUES ('docs','direct-pi')")
        body = metrics.snapshot(self.db)
        self.assertIn('factory_success_ratio{kind="check"} 0.0\n', body)
        self.assertIn('factory_wait_seconds{kind="check"} 1.0\n', body)
        self.assertNotIn('factory_retries{kind="check"}', body)
        self.assertIn('factory_duration_seconds{kind="pilot"} 45.0\n', body)
        self.assertIn('factory_routes{kind="pilot",route="direct-pi"} 1\n', body)

    def test_scopes_and_unobserved(self):
        body = metrics.snapshot(self.db)
        self.assertIn('factory_jobs{kind="check",state="interrupted"} 1\n', body)
        self.assertIn('factory_jobs{kind="implement",state="queued"} 1\n', body)
        self.assertIn('factory_wait_seconds{kind="implement"} 3.0\n', body)
        self.assertIn('factory_duration_seconds{kind="implement"} 2.0\n', body)
        self.assertIn('factory_success_ratio{kind="implement"} 1.0\n', body)
        self.assertIn('factory_success_ratio{kind="check"} 0.0\n', body)
        self.assertIn('factory_routes{kind="check",route="unknown"} 1\n', body)
        self.assertIn('factory_routes{kind="implement",route="direct-pi"} 1\n', body)
        self.assertIn('factory_retries{kind="implement"} 0\n', body)
        self.assertNotIn('factory_retries{kind="check"}', body)
        self.assertNotIn("factory_cost_usd", body)
        self.assertNotIn("factory_tokens", body)
        self.assertNotIn("secret", body)

    def test_provider_unknown_zero_and_actual(self):
        for row in [(1, None, None, None), (2, 0, 0, 0), (3, 2, 4, 125000)]:
            with self.conn:
                self.conn.execute(
                    "INSERT INTO provider_usage(job_id,model,reserved_microusd,input_tokens,output_tokens,cost_microusd) VALUES('secret-3','secret-model',?,?,?,?)",
                    row,
                )
            body = metrics.snapshot(self.db)
            self.assertIn("factory_unsettled_requests 1\n", body)
            self.assertNotIn("secret", body)
            if row[0] == 1:
                self.assertNotIn("factory_tokens", body)
                self.assertNotIn("factory_cost_usd", body)
            else:
                self.assertIn(f'factory_tokens{{direction="input"}} {row[1]}\n', body)
                self.assertIn(f'factory_tokens{{direction="output"}} {row[2]}\n', body)
                self.assertIn(f"factory_cost_usd {row[3] / 1e6}\n", body)

    def test_unsettled_reservations(self):
        body = metrics.snapshot(self.db)
        self.assertIn("factory_unsettled_reserved_usd 0.0\n", body)
        self.assertNotIn("factory_cost_usd", body)
        self.conn.executescript("""
        INSERT INTO provider_usage VALUES
            ('secret-1','secret-model',250000,NULL,NULL,NULL),
            ('secret-2','secret-model',125000,NULL,NULL,NULL),
            ('secret-3','secret-model',500000,0,0,0),
            ('secret-4','secret-model',750000,2,4,125000);
        """)
        body = metrics.snapshot(self.db)
        self.assertIn("factory_unsettled_reserved_usd 0.375\n", body)
        self.assertIn("factory_unsettled_requests 2\n", body)
        self.assertIn("factory_cost_usd 0.125\n", body)
        self.assertNotIn("secret", body)
        with self.conn:
            self.conn.execute("UPDATE provider_usage SET cost_microusd=62500 WHERE cost_microusd IS NULL")
        body = metrics.snapshot(self.db)
        self.assertIn("factory_unsettled_reserved_usd 0.0\n", body)
        self.assertIn("factory_unsettled_requests 0\n", body)
        self.assertIn("factory_cost_usd 0.25\n", body)

    def test_scraper_only(self):
        with HTTPServer(("127.0.0.1", 0), metrics.Handler) as server:
            server.database = self.db
            for source, route, status in [
                ("192.0.2.1", "/metrics", 403),
                ("127.0.0.1", "/", 404),
                ("127.0.0.1", "/metrics", 200),
            ]:
                server.scraper = source
                thread = threading.Thread(target=server.handle_request)
                thread.start()
                with closing(http.client.HTTPConnection(*server.server_address, timeout=3)) as c:
                    c.request("GET", route, headers={"X-Forwarded-For": source})
                    reply = c.getresponse()
                    self.assertEqual(reply.status, status)
                    self.assertEqual(b"factory_jobs" in reply.read(), status == 200)
                thread.join(3)

    def test_dashboard(self):
        doc = json.loads((SERVICE / "dashboard.json").read_text())
        self.assertEqual(doc["uid"], "factory-jobs")
        self.assertTrue(doc["panels"])
        for panel in doc["panels"]:
            self.assertEqual(panel["datasource"]["uid"], "fleet-k3s")
            for target in panel["targets"]:
                self.assertIn("factory_", target["expr"])


if __name__ == "__main__":
    unittest.main()
