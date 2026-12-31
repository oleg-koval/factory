"""Private, read-only Prometheus snapshot. Only fixed labels may leave the host."""

import argparse
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path

STATES = ("queued", "running", "succeeded", "failed", "blocked", "timeout", "interrupted")
ROUTES = ("direct-pi", "zeroshot-pi", "unknown")


def snapshot(database):
    lines = []
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.execute("BEGIN")
        for kind in ("check", "implement", "pilot", "assistant"):
            task_filter = "CASE WHEN task IN ('implement','pilot','assistant') THEN task ELSE 'check' END = ?"
            labels = f'kind="{kind}"'
            states = dict(
                db.execute(
                    f"SELECT state,count(*) FROM jobs WHERE {task_filter} GROUP BY state",
                    (kind,),
                )
            )
            for state in STATES:
                lines.append(f'factory_jobs{{{labels},state="{state}"}} {states.get(state, 0)}')
            completed = sum(states.get(s, 0) for s in STATES[2:])
            if completed:
                lines.append(f"factory_success_ratio{{{labels}}} {states.get('succeeded', 0) / completed}")
            wait, duration = db.execute(
                f"""SELECT avg(started-created),avg(ended-started)
                FROM jobs WHERE {task_filter}""",
                (kind,),
            ).fetchone()
            for name, value in (("wait_seconds", wait), ("duration_seconds", duration)):
                if value is not None:
                    lines.append(f"factory_{name}{{{labels}}} {value}")
            retries = db.execute(
                f"""SELECT count(*) - count(DISTINCT j.id) FROM jobs j JOIN events e ON e.id=j.id
                WHERE e.state='running' AND {task_filter} HAVING count(*)>0""",
                (kind,),
            ).fetchone()
            if retries:
                lines.append(f"factory_retries{{{labels}}} {retries[0]}")
            routes = dict(
                db.execute(
                    """SELECT CASE WHEN route IN ('direct-pi','zeroshot-pi') THEN route
                ELSE 'unknown' END,count(*) FROM jobs LEFT JOIN job_routes ON id=job_id WHERE task=? GROUP BY 1""",
                    ("inspect" if kind == "check" else kind,),
                )
            )
            for route in ROUTES:
                lines.append(f'factory_routes{{{labels},route="{route}"}} {routes.get(route, 0)}')
        pending, inputs, outputs, cost, reserved = db.execute("""SELECT count(*)-count(cost_microusd),sum(input_tokens),
            sum(output_tokens),sum(cost_microusd),
            coalesce(sum(CASE WHEN cost_microusd IS NULL THEN reserved_microusd END),0)
            FROM provider_usage""").fetchone()
        lines.append(f"factory_unsettled_requests {pending}")
        lines.append(f"factory_unsettled_reserved_usd {reserved / 1e6}")
        if cost is not None:
            lines.extend(
                [
                    f'factory_tokens{{direction="input"}} {inputs}',
                    f'factory_tokens{{direction="output"}} {outputs}',
                    f"factory_cost_usd {cost / 1e6}",
                ]
            )
    return "\n".join(lines) + "\n"


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.client_address[0] != self.server.scraper:
            self.send_error(403)
            return
        if self.path != "/metrics":
            self.send_error(404)
            return
        try:
            data = snapshot(self.server.database).encode()
        except (sqlite3.Error, OSError):
            self.send_error(503)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--print", action="store_true", dest="dump")
    parser.add_argument("bind", nargs="?", type=IPv4Address)
    parser.add_argument("port", nargs="?", type=int)
    parser.add_argument("scraper", nargs="?", type=IPv4Address)
    args = parser.parse_args()
    path = Path("jobs.sqlite")
    if args.dump:
        print(snapshot(path), end="")
    elif (
        not args.bind
        or not (args.bind.is_private or args.bind in IPv4Network("100.64.0.0/10"))
        or args.bind.is_unspecified
        or not args.port
        or not 1 <= args.port <= 65535
        or not args.scraper
    ):
        parser.error("provide a private bind IP, port and allowed scraper IP")
    else:
        with HTTPServer((str(args.bind), args.port), Handler) as server:
            server.database = path
            server.scraper = str(args.scraper)
            server.serve_forever()
