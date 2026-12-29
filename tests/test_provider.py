"""Offline checks for authenticated, bounded Factory provider requests."""

import hashlib
import http.client
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir, closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service"))
import jobs
import provider

POLICY = {
    "model": "fixture",
    "cap_microusd": 1100,
    "context_tokens": 1000,
    "max_output_tokens": 50,
    "input_microusd": 1,
    "output_microusd": 2,
}
PAYLOAD = {"model": "fixture", "input": [{"role": "user", "content": "hello"}], "stream": True}
SSE = b'data: {"type":"response.completed","response":{"usage":{"input_tokens":16,"output_tokens":5}}}\n\n'


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, CREDENTIALS_DIRECTORY=str(self.home)))
        self.key = self.home / "openai"
        self.key.write_text("test-only-secret")
        self.policy = self.home / "policy"
        self.q = jobs.Queue(self.home)
        self.addCleanup(self.q.db.close)
        self.addCleanup(self.q.lock.close)

    def test_key_alone_never_enables_jobs(self):
        for config in (
            {},
            POLICY | {"cap_microusd": 0},
            POLICY | {"input_microusd": True},
            POLICY | {"model": "bad model"},
            POLICY | {"cap_microusd": 1099},
        ):
            self.policy.write_text(json.dumps(config))
            self.assertFalse(self.q.request({"op": "health"})["model_configured"])
        self.policy.write_text(json.dumps(POLICY))
        self.assertTrue(self.q.request({"op": "health"})["model_configured"])
        self.key.write_text("  ")
        self.assertFalse(self.q.request({"op": "health"})["model_configured"])

    def test_reservation_precedes_dispatch_and_survives_unknown_result(self):
        path = self.home / "jobs.sqlite"

        def reserve(i):
            try:
                provider.reserve(path, str(i), POLICY)
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(reserve, range(4))), 1)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(
                db.execute("SELECT reserved_microusd, cost_microusd FROM provider_usage").fetchall(),
                [(1100, None)],
            )
        self.assertFalse(reserve(5))

    def test_usage_drift_latches_off_across_policy_raise(self):
        path = self.home / "jobs.sqlite"
        row = provider.reserve(path, "job", POLICY)
        with self.assertRaises(ValueError):
            provider.settle(path, row, POLICY, SSE.replace(b'"input_tokens":16', b'"input_tokens":2000'))
        self.assertFalse(provider.available(self.q.db, POLICY | {"cap_microusd": 999999}))
        self.assertEqual(self.q.db.execute("SELECT anomaly FROM provider_usage").fetchone()[0], 1)

    def test_implementation_only_mounts_the_relay(self):
        self.policy.write_text(json.dumps(POLICY))
        manifest = self.home / "approval.json"
        manifest.write_text(json.dumps({"action": "implement", "model": "fixture"}))
        job = hashlib.sha256(manifest.read_bytes()).hexdigest()
        with (
            chdir(self.home),
            patch.object(jobs, "approval", return_value=manifest),
            patch("jobs.subprocess.Popen") as launch,
        ):
            launch.return_value.__enter__.return_value.wait.return_value = 0
            self.assertEqual(jobs.execute(job, "implement"), "succeeded")
            args = launch.call_args.args[0]
            self.assertIn("--unshare-all", args)
            self.assertNotIn("--share-net", args)
            self.assertIn("/relay.sock", args)
            self.assertNotIn("CREDENTIALS_DIRECTORY", launch.call_args.kwargs["env"])
            self.assertNotIn("test-only-secret", repr(launch.call_args))
            self.policy.write_text(json.dumps(POLICY | {"model": "changed"}))
            self.assertEqual(jobs.execute(job, "implement"), "blocked")
            launch.assert_called_once()

    def test_loopback_provider(self):
        self.policy.write_text(json.dumps(POLICY))
        self.enterContext(patch.dict(os.environ, HOME=str(self.home)))
        self.enterContext(patch("provider.http.client.HTTPSConnection"))
        upstream = provider.http.client.HTTPSConnection.return_value
        response = upstream.getresponse.return_value
        response.status = 200
        response.read.return_value = SSE
        sock = self.home / "relay"
        self.enterContext(provider.relay(sock, "approved", self.home / "jobs.sqlite", "fixture"))
        self.enterContext(provider.loopback(sock))
        cfg = json.loads((self.home / ".pi/agent/models.json").read_text())
        url = cfg["providers"]["openai"]["baseUrl"]
        self.assertTrue(url.startswith("http://127.0.0.1:"))
        self.assertNotIn("test-only-secret", json.dumps(cfg))

        def post(data, path="/v1/responses"):
            client = http.client.HTTPConnection(url.split("/")[2], timeout=5)
            try:
                client.request("POST", path, json.dumps(data), {"Authorization": "Bearer not-accepted"})
                reply = client.getresponse()
                return reply.status, reply.read()
            finally:
                client.close()

        for change in (
            {"model": "other"},
            {"max_output_tokens": -1},
            {"previous_response_id": "x"},
            {"tools": [{"type": "web_search"}]},
            {"input": [{"role": "user", "content": [{"type": "input_image", "image_url": "blocked"}]}]},
            {"service_tier": "priority"},
        ):
            self.assertEqual(post(PAYLOAD | change)[0], 403)
        self.assertEqual(post(PAYLOAD, "/other")[0], 403)
        upstream.request.assert_not_called()
        self.assertEqual(post(PAYLOAD | {"max_output_tokens": 5000}), (200, SSE))
        self.assertEqual(provider.http.client.HTTPSConnection.call_args.args[0], "api.openai.com")
        method, path, body, headers = upstream.request.call_args.args
        self.assertEqual((method, path), ("POST", "/v1/responses"))
        self.assertEqual(headers["Authorization"], "Bearer test-only-secret")
        self.assertEqual(json.loads(body)["max_output_tokens"], 50)
        self.assertEqual(
            tuple(
                self.q.db.execute(
                    "SELECT job_id,input_tokens,output_tokens,cost_microusd FROM provider_usage"
                ).fetchone()
            ),
            ("approved", 16, 5, 26),
        )
        self.assertEqual(post(PAYLOAD)[0], 403)
        upstream.request.assert_called_once()
        self.assertFalse(self.q.request({"op": "health"})["model_configured"])


if __name__ == "__main__":
    unittest.main()
