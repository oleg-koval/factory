"""One fixed Responses endpoint. Only the host opens TLS or sees credentials."""

import http.client
import json
import os
import re
import socket
import socketserver
import sqlite3
import threading
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ENDPOINT = "/v1/responses"
LIMIT = 8 * 1024 * 1024
NUMBERS = {"cap_microusd", "context_tokens", "max_output_tokens", "input_microusd", "output_microusd"}


def ceiling(policy):
    return (
        policy["context_tokens"] * policy["input_microusd"]
        + policy["max_output_tokens"] * policy["output_microusd"]
    )


def credentials():
    base = Path(os.environ["CREDENTIALS_DIRECTORY"])
    if not base.is_absolute():
        raise ValueError("invalid credential directory")
    token = (base / "openai").read_text().strip()
    policy = json.loads((base / "policy").read_text())
    if (
        not re.fullmatch(r"[a-zA-Z0-9._-]+", token)
        or not isinstance(policy, dict)
        or set(policy) != NUMBERS | {"model"}
        or not isinstance(policy["model"], str)
        or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,79}", policy["model"])
        or any(type(policy[k]) is not int or not 0 < policy[k] <= 10**12 for k in NUMBERS)
        or ceiling(policy) > policy["cap_microusd"]
    ):
        raise ValueError("invalid credential or spending policy")
    return token, policy


def available(db, policy):
    if db.execute("SELECT 1 FROM provider_usage WHERE anomaly LIMIT 1").fetchone():
        return False
    charged = db.execute(
        "SELECT coalesce(sum(coalesce(cost_microusd,reserved_microusd)),0) FROM provider_usage"
    ).fetchone()[0]
    return charged + ceiling(policy) <= policy["cap_microusd"]


def reserve(path, job, policy):
    # Commit BEFORE making the request. Lost replies never release their reservation.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not available(db, policy):
            raise ValueError("provider budget exhausted")
        return db.execute(
            "INSERT INTO provider_usage(job_id,model,reserved_microusd) VALUES(?,?,?)",
            (job, policy["model"], ceiling(policy)),
        ).lastrowid


def settle(path, row, policy, body):
    for line in body.splitlines():
        if line.startswith(b"data: ") and line != b"data: [DONE]":
            event = json.loads(line[6:])
            if event["type"] != "response.completed":
                continue
            usage = event["response"]["usage"]
            i, o = usage["input_tokens"], usage["output_tokens"]
            anomaly = (
                type(i) is not int
                or type(o) is not int
                or not 0 < i <= policy["context_tokens"]
                or not 0 <= o <= policy["max_output_tokens"]
            )
            if anomaly:
                i = o = cost = None
            else:
                cost = i * policy["input_microusd"] + o * policy["output_microusd"]
            with closing(sqlite3.connect(path)) as db, db:
                db.execute(
                    "UPDATE provider_usage SET input_tokens=?,output_tokens=?,cost_microusd=?,anomaly=? WHERE rowid=?",
                    (i, o, cost, anomaly, row),
                )
            if anomaly:
                raise ValueError("provider usage outside policy")
            return


def request_body(raw, policy):
    data = json.loads(raw)
    allowed = {
        "model",
        "input",
        "stream",
        "store",
        "tools",
        "tool_choice",
        "temperature",
        "reasoning",
        "include",
        "prompt_cache_key",
        "max_output_tokens",
    }
    if (
        not isinstance(data, dict)
        or data.keys() - allowed
        or data["model"] != policy["model"]
        or data["stream"] is not True
        or not isinstance(data["input"], list)
        or any(tool["type"] not in ("function", "custom") for tool in data.get("tools", []))
    ):
        raise ValueError("unsupported payload")
    for item in data["input"]:
        if item.get("type", "message") not in (
            "message",
            "function_call",
            "function_call_output",
            "custom_tool_call",
            "custom_tool_call_output",
            "reasoning",
            "configuration_update",
        ):
            raise ValueError("unsupported input")
        for field in ("content", "output"):
            value = item.get(field, "")
            if not isinstance(value, str) and (
                not isinstance(value, list)
                or any(part["type"] not in ("input_text", "output_text", "reasoning_text") for part in value)
            ):
                raise ValueError("text only")
    maximum = policy["max_output_tokens"]
    requested = data.get("max_output_tokens", maximum)
    if type(requested) is not int or requested <= 0:
        raise ValueError("invalid output token limit")
    data.update(store=False, max_output_tokens=min(maximum, requested))
    return json.dumps(data, allow_nan=False).encode()


class Handler(BaseHTTPRequestHandler):
    timeout = 15
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass  # Never persist request content or headers.

    def do_POST(self):
        self.close_connection = True
        started = False

        def emit(chunk):
            nonlocal started
            if not started:
                started = True
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.send_header("Connection", "close")
                self.end_headers()
            self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")

        try:
            n = int(self.headers["Content-Length"])
            if self.path != ENDPOINT or not 0 < n <= LIMIT or self.headers.get("Transfer-Encoding"):
                raise ValueError("unsupported request")
            raw = self.rfile.read(n)
            if len(raw) != n:
                raise ValueError("incomplete request")
            self.server.dispatch(raw, emit)
            if not started:
                raise ValueError("empty upstream")
            self.wfile.write(b"0\r\n\r\n")
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            RecursionError,
            OSError,
            sqlite3.Error,
            http.client.HTTPException,
        ):
            # After headers, an absent final chunk tells both hops the stream failed.
            if not started:
                self.send_error(403)


def send(conn, body, headers, emit):
    with closing(conn):
        conn.request("POST", ENDPOINT, body, headers)
        with closing(conn.getresponse()) as response:
            if response.status != 200:
                raise ValueError("provider unavailable")
            remaining = LIMIT
            while chunk := response.read1(min(65536, remaining + 1)):
                remaining -= len(chunk)
                if remaining < 0:
                    raise ValueError("response too large")
                emit(chunk)
            if response.length:
                raise ValueError("incomplete response")


@contextmanager
def serve(server, dispatch):
    with server:
        server.dispatch = dispatch
        stop = threading.Event()
        server.timeout = 0.25

        def listen():
            while not stop.is_set():
                server.handle_request()

        thread = threading.Thread(target=listen, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=3)
            if thread.is_alive():
                # Fail-stop the unit via jobs.py rather than let an old relay outlive its job.
                raise RuntimeError("relay failed to drain")


def relay(sock, job, path, model):
    key, policy = credentials()
    with closing(sqlite3.connect(path)) as db:
        if model != policy["model"] or not available(db, policy):
            raise ValueError("unapproved model or exhausted budget")

    def dispatch(raw, emit):
        body = request_body(raw, policy)
        row = reserve(path, job, policy)
        conn = http.client.HTTPSConnection("api.openai.com", timeout=120)
        result = bytearray()

        def forward(chunk):
            result.extend(chunk)
            emit(chunk)

        send(conn, body, {"Authorization": "Bearer " + key, "Content-Type": "application/json"}, forward)
        settle(path, row, policy, result)

    return serve(socketserver.UnixStreamServer(str(sock), Handler), dispatch)


@contextmanager
def loopback(sock):
    # Pi accepts a TCP base URL, while the sandbox only gets this job's Unix socket.
    def dispatch(body, emit):
        conn = http.client.HTTPConnection("localhost", timeout=130)
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(130)
            client.connect(str(sock))
            conn.sock = client
            send(conn, body, {"Content-Type": "application/json"}, emit)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    with serve(server, dispatch):
        directory = Path.home() / ".pi/agent"
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        url = f"http://127.0.0.1:{server.server_port}/v1"
        (directory / "models.json").write_text(json.dumps({"providers": {"openai": {"baseUrl": url}}}))
        yield
