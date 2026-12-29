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
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


def model_configured():
    directory = os.environ.get("CREDENTIALS_DIRECTORY")
    return bool(directory and (Path(directory) / "openai").is_file())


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
            CREATE TABLE IF NOT EXISTS events (id TEXT, state TEXT, at REAL);
        """)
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
        with self.ready, self.db:
            if data == {"op": "health"}:
                return {
                    "limit": 1,
                    "model_configured": model_configured(),
                    "counts": dict(self.db.execute("SELECT state,count(*) FROM jobs GROUP BY state")),
                }
            key = data.get("id")
            if not isinstance(key, str) or not NAME.fullmatch(key):
                raise ValueError("invalid job id")
            job = self.db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
            if data.get("op") == "submit" and set(data) == {"op", "id", "task"}:
                task = data["task"]
                if task not in ("proof", "preflight", "inspect", "implement"):
                    raise ValueError("unknown task")
                if job and task != job["task"]:
                    raise ValueError("id already used for another task")
                if not job:
                    if task in ("inspect", "implement"):
                        try:
                            content = approval(key).read_bytes()
                        except OSError as error:
                            raise ValueError("no registered approval") from error
                        if (
                            hashlib.sha256(content).hexdigest() != key
                            or json.loads(content).get("action") != task
                        ):
                            raise ValueError("approval mismatch")
                    if task == "implement" and not model_configured():
                        raise ValueError("model not configured")
                    now = time.time()
                    self.db.execute("INSERT INTO jobs VALUES (?,?,'queued',?,NULL,NULL)", (key, task, now))
                    self.db.execute("INSERT INTO events VALUES (?,'queued',?)", (key, now))
                    self.ready.notify()
                    return {"id": key, "state": "queued", "task": task}
            elif data != {"op": "get", "id": key}:
                raise ValueError("invalid request")
            if not job:
                raise ValueError("unknown job")
            history = self.db.execute("SELECT state,at FROM events WHERE id=? ORDER BY rowid", (key,))
            return dict(job, events=[dict(row) for row in history])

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
            outcome = execute(key, task)
            with self.ready, self.db:
                self.transition(key, outcome)
            print(json.dumps({"id": key, "task": task, "state": outcome}), flush=True)


def approval(key):
    return Path("/etc/factory-jobs") / (key + ".json")


def execute(key, task):
    env = {"PATH": os.environ["PATH"], "HOME": "/tmp", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        if task == "proof":
            cmd = ["bash", ROOT / "proof/terminal-gate/run.sh"]
        elif task == "preflight":
            cmd = [sys.executable, "-B", ROOT / "service/worker.py", "preflight"]
        else:
            if task == "implement":
                credential = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "openai"
                if not credential.is_file():
                    return "blocked"
                env["OPENAI_API_KEY"] = credential.read_text().strip()
                if not env["OPENAI_API_KEY"]:
                    return "blocked"
            work = Path.cwd() / "work" / key
            work.mkdir(parents=True, mode=0o700)
            network = ["--share-net"] if task == "implement" else []
            cmd = [
                "bwrap",
                "--die-with-parent",
                "--new-session",
                "--unshare-all",
                *network,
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
                "--ro-bind",
                "/etc/resolv.conf",
                "/etc/resolv.conf",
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
    except (OSError, KeyError, ValueError):
        return "blocked"


class Handler(socketserver.StreamRequestHandler):
    timeout = 5

    def handle(self):
        try:
            line = self.rfile.readline(2049)
            if len(line) > 2048 or not line.endswith(b"\n"):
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
