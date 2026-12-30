"""Private, single-host Factory queue. The Unix socket is the authorization boundary."""

import fcntl
import hashlib
import json
import os
import re
import signal
import socket
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assistant
import provider
import pilot
import regression
import sandbox
import worker

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


def model_configured(db, model=None):
    try:
        _, policy = provider.credentials()
        return (model is None or policy["model"] == model) and provider.available(db, policy)
    except (OSError, KeyError, ValueError, RecursionError):
        return False


def approved_route(spec):
    with tempfile.TemporaryDirectory() as folder:
        run = Path(folder)
        (run / "agent-plan.md").write_text(spec["agent-plan.md"])
        return worker.zeroshot_leaf.select_route(run, spec["state"])


class Queue:
    def __init__(self, directory):
        self.lock = (directory / "owner").open("a")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock.close()
            raise
        self.ready = threading.Condition()
        self.db = sqlite3.connect(directory / "jobs.sqlite", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, task TEXT NOT NULL, state TEXT NOT NULL,
                created REAL NOT NULL, started REAL, ended REAL);
            CREATE UNIQUE INDEX IF NOT EXISTS one_active ON jobs(state) WHERE state='running';
            CREATE TABLE IF NOT EXISTS provider_usage (
                job_id TEXT NOT NULL, model TEXT NOT NULL, reserved_microusd INTEGER NOT NULL,
                input_tokens INTEGER, output_tokens INTEGER, cost_microusd INTEGER,
                anomaly INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS job_routes (job_id TEXT PRIMARY KEY, route TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events (id TEXT, state TEXT, at REAL);
        """)
        self.db.execute(pilot.SCHEMA)
        self.db.execute(assistant.SCHEMA)
        with self.db:
            for row in self.db.execute("SELECT id FROM jobs WHERE state='running'").fetchall():
                self.transition(row["id"], "interrupted")

    def transition(self, key, state):
        now = time.time()
        column = "started" if state == "running" else "ended"
        previous = "queued" if state == "running" else "running"
        result = self.db.execute(
            f"UPDATE jobs SET state=?, {column}=? WHERE id=? AND state=?", (state, now, key, previous)
        )
        if result.rowcount != 1:
            raise RuntimeError("invalid transition")
        self.db.execute("INSERT INTO events VALUES (?,?,?)", (key, state, now))

    def request(self, data):
        if not isinstance(data, dict):
            raise TypeError("object required")
        if data.get("op") in ("sandboxes", "sandbox-start", "sandbox-diff"):
            with self.ready:
                try:
                    return sandbox.console(self, data, approval)
                except OSError as error:
                    raise ValueError("sandbox unavailable") from error
        with self.ready, self.db:
            if data.get("op") in ("describe", "answer", "investigation"):
                return assistant.request(self, data)
            if data == {"op": "health"}:
                return {
                    "limit": 1,
                    "model_configured": model_configured(self.db),
                    "counts": dict(self.db.execute("SELECT state,count(*) FROM jobs GROUP BY state")),
                }
            if data.get("op") in ("pause", "resume", "cancel", "claim-docs", "published", "source-changed"):
                return pilot.control(self, data)
            key = data.get("id")
            if not isinstance(key, str) or not NAME.fullmatch(key):
                raise ValueError("invalid job id")
            job = self.db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
            code = key.startswith("code-")
            if data.get("op") == "submit-code" and set(data) == {"op", "id"} and code:
                data = {"op": "submit", "id": key, "task": "pilot", "instruction": regression.TASK}
            if data.get("op") == "retry" and set(data) == {"op","id","number"}:
                if type(data["number"]) is not int or not 0 < data["number"] < 2**63:
                    raise ValueError
                source = self.db.execute("""SELECT p.instruction,p.id FROM pilots p JOIN jobs j ON p.id=j.id
                    WHERE j.rowid=? AND j.state IN ('failed','timeout','interrupted','blocked')""",
                    (data["number"],)).fetchone()
                if not source or source[1].startswith("code-") != code:
                    raise ValueError("not retryable")
                data = {"op":"submit","id":key,"task":"pilot","instruction":source[0]}
            if data.get("op") == "submit" and data.get("task") == "pilot":
                if not pilot.ENABLED.is_file() or not re.fullmatch("(docs|code)-[a-f0-9]{32}", key):
                    raise ValueError("disabled or invalid pilot")
                if set(data) != {"op", "id", "task", "instruction"}:
                    raise ValueError("invalid pilot")
                text = pilot.validate(data["instruction"])
                if code and (text != regression.TASK or not regression.ENABLED.is_file()):
                    raise ValueError("unapproved code task")
                if job:
                    match = self.db.execute("SELECT 1 FROM pilots WHERE id=? AND instruction=?", (key,text))
                    if not match.fetchone():
                        raise ValueError("conflicting retry")
                else:
                    if code and self.db.execute("""
                        SELECT 1 FROM jobs WHERE task='pilot' AND id GLOB 'code-*'
                        AND state IN ('queued','running','succeeded')""").fetchone():
                        raise ValueError("code task already active or delivered")
                    if self.db.execute("SELECT count(*) FROM jobs WHERE task='pilot' AND state IN ('queued','running')").fetchone()[0] >= 3:
                        raise ValueError("pilot capacity")
                    self.db.execute("INSERT INTO pilots(id,instruction,stage) VALUES (?,?,'Queued')", (key,text))
                    self.db.execute("INSERT INTO job_routes VALUES (?, 'direct-pi')", (key,))
                data = {"op":"submit","id":key,"task":"pilot"}
            if data.get("op") == "submit" and set(data) == {"op", "id", "task"}:
                task = data["task"]
                if task not in ("proof", "preflight", "inspect", "implement", "pilot"):
                    raise ValueError("unknown task")
                if job and task != job["task"]:
                    raise ValueError("id already used for another task")
                if not job:
                    if task in ("proof", "preflight") and re.fullmatch("[a-f0-9]{64}", key):
                        raise ValueError("digest reserved for approved jobs")
                    if task in ("inspect", "implement"):
                        try:
                            content = approval(key).read_bytes()
                        except OSError as error:
                            raise ValueError("no registered approval") from error
                        spec = json.loads(content)
                        if (
                            hashlib.sha256(content).hexdigest() != key
                            or not isinstance(spec, dict)
                            or spec.get("action") != task
                        ):
                            raise ValueError("approval mismatch")
                        if "runner" in spec:
                            sandbox.authorize(spec, key)
                            route = "direct-pi"
                        else:
                            if task == "implement" and not model_configured(self.db, spec.get("model") or ""):
                                raise ValueError("model not configured")
                            if not isinstance(spec.get("state"), dict) or not isinstance(
                                spec.get("agent-plan.md"), str
                            ):
                                raise ValueError("invalid approved plan")
                            route = approved_route(spec)
                        self.db.execute("INSERT INTO job_routes VALUES (?,?)", (key, route))
                    now = time.time()
                    self.db.execute("INSERT INTO jobs VALUES (?,?,'queued',?,NULL,NULL)", (key, task, now))
                    self.db.execute("INSERT INTO events VALUES (?,'queued',?)", (key, now))
                    self.ready.notify()
                    if task == "pilot":
                        return {"id": key, "state": "queued", "task": task,
                                "number": self.db.execute("SELECT rowid FROM jobs WHERE id=?", (key,)).fetchone()[0]}
                    return {"id": key, "state": "queued", "task": task}
            elif data != {"op": "get", "id": key}:
                raise ValueError("invalid request")
            if not job:
                raise ValueError("unknown job")
            history = self.db.execute("SELECT state,at FROM events WHERE id=? ORDER BY rowid", (key,))
            info = dict(job, events=[dict(row) for row in history])
            if job["task"] == "pilot":
                publication = self.db.execute("""SELECT j.rowid AS number,p.stage,p.hold,p.pr
                    FROM jobs j JOIN pilots p ON p.id=j.id WHERE j.id=?""",(key,)).fetchone()
                info.update(publication)
                info["hold"] = bool(info["hold"])
            return info

    def take(self):
        with self.ready, self.db:
            while True:
                job = self.db.execute(
                    "SELECT id,task FROM jobs WHERE state='queued' ORDER BY rowid LIMIT 1"
                ).fetchone()
                if job:
                    self.transition(job["id"], "running")
                    return job["id"], job["task"]
                self.ready.wait()

    def work(self, execute):
        while True:
            key, task = self.take()
            if task == "assistant":
                outcome = assistant.run(self, key)
            else:
                outcome = pilot.run(self, key) if task == "pilot" else execute(key, task)
            with self.ready, self.db:
                if task == "pilot" and self.db.execute("SELECT stage FROM pilots WHERE id=?", (key,)).fetchone()[0] == "Cancelled":
                    outcome = "blocked"
                self.transition(key, outcome)
            print(json.dumps({"id": key, "task": task, "state": outcome}), flush=True)


def approval(key):
    return Path("/etc/factory-jobs") / (key + ".json")


def execute(key, task):
    env = {"PATH": os.environ["PATH"], "HOME": "/tmp", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
    stack = ExitStack()
    try:
        if task == "proof":
            cmd = ["bash", ROOT / "proof/terminal-gate/run.sh"]
        elif task == "preflight":
            cmd = [sys.executable, "-B", ROOT / "service/worker.py", "preflight"]
        else:
            relay = []
            if task == "implement":
                content = approval(key).read_bytes()
                if hashlib.sha256(content).hexdigest() != key:
                    return "blocked"
                spec = json.loads(content)
                if "runner" in spec:
                    return sandbox.run(spec, key)
                sock = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "relay"
                stack.enter_context(
                    provider.relay(sock, key, Path.cwd() / "jobs.sqlite", spec["model"])
                )
                env["OPENAI_API_KEY"] = "factory-sandbox"
                relay = ["--ro-bind", sock, "/relay.sock"]
            work = Path.cwd() / "work" / key
            work.mkdir(parents=True, mode=0o700)
            cmd = [
                "bwrap",
                "--die-with-parent",
                "--new-session",
                "--unshare-all",
                *relay,
                "--ro-bind",
                "/usr",
                "/usr",
                "--symlink",
                "usr/bin",
                "/bin",
                "--symlink",
                "usr/lib",
                "/lib",
                "--symlink",
                "usr/lib64",
                "/lib64",
                "--ro-bind",
                "/etc/ssl",
                "/etc/ssl",
                "--dev",
                "/dev",
                "--proc",
                "/proc",
                "--tmpfs",
                "/tmp",
                "--ro-bind",
                ROOT,
                ROOT,
                "--ro-bind",
                "/opt/factory-tools",
                "/opt/factory-tools",
                "--ro-bind",
                approval(key),
                "/approval.json",
                "--ro-bind",
                approval(key).with_suffix(".bundle"),
                "/source.bundle",
                "--bind",
                work,
                "/job",
                "--chdir",
                "/job",
                sys.executable,
                "-B",
                ROOT / "service/worker.py",
                task,
                key,
            ]
        with subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
        ) as child:
            try:
                code = child.wait(timeout=1200 if task == "implement" else 60)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                return "timeout"
        return "succeeded" if code == 0 else "failed"
    except subprocess.TimeoutExpired:
        return "timeout"
    except (OSError, KeyError, ValueError, TypeError, RecursionError):
        return "blocked"
    finally:
        stack.close()


class Handler(socketserver.StreamRequestHandler):
    timeout = 5

    def handle(self):
        try:
            # JSON can escape each of 4,000 Unicode characters as a surrogate pair.
            limit = 48 * 1024
            line = self.rfile.readline(limit + 1)
            if len(line) > limit or not line.endswith(b"\n"):
                raise ValueError("expected one bounded JSON line")
            response = self.server.jobs.request(json.loads(line))
        except (TypeError, ValueError, RecursionError, TimeoutError):
            response = {"error": "invalid request, conflicting id or unavailable task"}
        self.wfile.write(json.dumps(response).encode() + b"\n")


def serve():
    if os.environ.get("LISTEN_PID") != str(os.getpid()) or os.environ.get("LISTEN_FDS") != "1":
        sys.exit("Requires a single systemd socket")
    server = socketserver.UnixStreamServer("", Handler, bind_and_activate=False)
    server.socket.close()
    server.socket = socket.socket(fileno=3)
    server.jobs = Queue(Path.cwd())
    # Fail the unit if the only worker dies. systemd kills the entire control group.
    threading.excepthook = lambda args: os._exit(1)
    threading.Thread(target=server.jobs.work, args=(execute,), daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    serve()
