"""Opt-in local Pi runs. No model tools or provider logins."""

import hashlib
import json
import os
import re
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import regression

SOURCE = Path(__file__).with_name("README.md")
ENABLED = Path("/etc/factory-jobs/local-docs.enabled")
FILE = "service/README.md"
MARKER = "\n### Register one approved milestone\n"
MODEL = "qwen2.5-coder:7b"
SCHEMA = """CREATE TABLE IF NOT EXISTS pilots(
    id TEXT PRIMARY KEY, instruction TEXT NOT NULL, stage TEXT NOT NULL,
    hold INTEGER DEFAULT 0, addition TEXT, base TEXT, pr INTEGER)"""


def validate(text):
    if not isinstance(text, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ,.'():;?!-]{9,399}", text):
        raise ValueError("one plain paragraph required")
    if re.search(r"(?i)https?:|www\.|[a-z0-9]{32}|[a-z0-9]\.[a-z]{2,}\b", text):
        raise ValueError("links and identifiers are not allowed")
    return text


COST_NOTE = "Neither preflight nor proof calls a model."
BILLING = re.compile(r"(?i)token|bill|credit|cost|spend|charg|pric|money|paid|free|model|payment|quota|inference")


def check_addition(text):
    validate(text)
    prose = text.removesuffix(" " + COST_NOTE)
    if BILLING.search(prose) or not re.search(r"(?i)\b(proof|preflight|job|queue|inspect|submit|worker)\b", prose):
        raise ValueError("unverified claim")
    return text


def apply(source, addition):
    check_addition(addition)
    if source.count(MARKER) != 1 or addition in source:
        raise ValueError("unexpected source or duplicate")
    return source.replace(MARKER, "\n" + addition + "\n" + MARKER)


def configure(home):
    agent = home / "agent"
    agent.mkdir()
    provider = {
        "api": "openai-completions", "baseUrl": "http://127.0.0.1:18461/v1",
        "apiKey": "local", "models": [{"id": MODEL, "name": "Qwen", "contextWindow": 8192, "maxTokens": 256}],
    }
    (agent / "models.json").write_text(json.dumps({"providers": {"factory-local": provider}}))
    return {"HOME": str(home), "PI_CODING_AGENT_DIR": str(agent), "PATH": os.environ["PATH"],
            "LANG": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}


def generate(work, env, prompt, stop, *, code=False, system=None):
    cmd = ["pi", "--provider", "factory-local", "--model", MODEL, "--no-tools", "--no-context-files",
           "--no-mcp", "--no-extensions", "--no-skills", "--no-session", "--no-prompt-templates",
           "--no-themes", "--thinking", "off", "--system-prompt",
           system or "Return only the requested Python exception handler." if code else
           "Write one accurate plain English documentation paragraph, 1 or 2 sentences, under 400 characters. "
           "Return only prose. No Markdown, links, code, headings or quotes. Never include a secret. Never discuss costs, models, tokens or pricing. A separate verified note covers those topics.", "-p"]
    with subprocess.Popen(cmd, cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, start_new_session=True) as child:
        def kill():
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        with stop["lock"]:
            stop["kill"] = kill
            if stop["cancelled"]:
                kill()
        try:
            output, _ = child.communicate(prompt.encode(), timeout=max(1,stop["deadline"]-time.monotonic()))
        except subprocess.TimeoutExpired:
            kill()
            raise
        finally:
            with stop["lock"]:
                stop["kill"] = None
        if child.returncode:
            raise OSError("Pi failed")
        if code:
            return output.decode().strip()
        return validate(" ".join(output.decode().strip().replace("`", "").split()))


def stage(q, key, name, **values):
    with q.ready, q.db:
        row = q.db.execute("SELECT stage FROM pilots WHERE id=?", (key,)).fetchone()
        if row["stage"] == "Cancelled":
            return False
        q.db.execute("UPDATE pilots SET stage=?, addition=?, base=? WHERE id=?",
                     (name, values.get("addition"), values.get("base"), key))
        q.db.execute("INSERT INTO events VALUES (?,?,?)", (key, name, time.time()))
        return True


def run(q, key):
    with q.ready:
        text = q.db.execute("SELECT instruction FROM pilots WHERE id=?", (key,)).fetchone()[0]
        stop = {"deadline": time.monotonic()+300, "lock": threading.Lock(), "kill": None, "cancelled": False}
        q.active_pilot = (key, stop)
    try:
        if not ENABLED.is_file() or not stage(q, key, "Checkout"):
            return "blocked"
        if key.startswith("code-"):
            if not regression.ENABLED.is_file():
                return "blocked"

            def progress(name):
                if not stage(q, key, name):
                    raise ValueError("cancelled")

            with tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                env = configure(home)
                files = {path: (regression.ROOT / path).read_bytes() for path in regression.PINS}
                handler, _ = regression.verify(
                    files, lambda: generate(home, env, regression.PROMPT, stop, code=True), progress)
                if not stage(q, key, "Verified", addition=handler, base=regression.PINS[regression.SOURCE]):
                    return "blocked"
                return "succeeded"
        original = SOURCE.read_bytes()
        source = original.decode()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = configure(home)
            work = home / "work"
            work.mkdir()

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=work, env=env, timeout=15,
                                               stderr=subprocess.DEVNULL)

            git("init", "-q")
            target = work / FILE
            target.parent.mkdir()
            target.write_bytes(original)
            git("add", "--", FILE)
            if not stage(q, key, "Generating"):
                return "blocked"
            context = source.split("## Usage\n", 1)[1].split(MARKER, 1)[0].replace(" without spending tokens", "")
            request = " ".join(sentence for sentence in re.split(r"(?<=[.!?]) ", text)
                               if not BILLING.search(sentence))
            if not request:
                request = "Explain when to use Proof and Preflight."
            prompt = ("Existing usage documentation:\n" + context +
                      "\nWrite a short additional usage note. The two checks are independent. "
                      "Proof tests completion rules. Preflight checks runtime readiness. "
                      "Do not imply that either is a prerequisite. Request: " + request)
            for attempt in range(2):
                try:
                    addition = generate(work, env, prompt, stop)
                    if BILLING.search(text):
                        addition += " " + COST_NOTE
                    target.write_text(apply(source, addition))
                    break
                except ValueError:
                    if attempt or stop["cancelled"]:
                        raise
                    prompt += " Use one short plain ASCII sentence, no formatting. Mention preflight or proof."
            git("diff", "--check")
            if git("diff", "--name-only").decode().splitlines() != [FILE]:
                raise ValueError("scope")
            if not stage(q, key, "Verified", addition=addition, base=hashlib.sha256(original).hexdigest()):
                return "blocked"
            return "succeeded"
    except subprocess.TimeoutExpired:
        return "timeout"
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return "failed"
    finally:
        with q.ready:
            q.active_pilot = None


def control(q, data):
    # All state checks and writes share the queue's lock and transaction.
    op = data["op"]
    if data == {"op": "claim-docs"}:
        if not ENABLED.is_file():
            raise ValueError("pilot disabled")
        row = q.db.execute("""SELECT p.id,p.base,p.addition FROM pilots p JOIN jobs j ON p.id=j.id
            WHERE j.state='succeeded' AND p.stage='Verified' AND p.hold=0
            AND (p.id NOT GLOB 'code-*' OR ?) ORDER BY j.rowid LIMIT 1""",
            (regression.ENABLED.is_file(),)).fetchone()
        if not row:
            return {}
        q.db.execute("UPDATE pilots SET stage='Publishing' WHERE id=?", (row["id"],))
        return dict(row)
    if op == "source-changed" and set(data) == {"op", "id"}:
        key = data["id"]
        if not isinstance(key, str) or not q.db.execute(
            "UPDATE pilots SET stage='Source changed',addition=NULL WHERE id=? AND stage='Publishing'",
            (key,)).rowcount:
            raise ValueError
        q.db.execute("UPDATE jobs SET state='blocked' WHERE id=?", (key,))
        q.db.execute("INSERT INTO events VALUES (?,?,?)", (key, "Source changed", time.time()))
        return {}
    if op == "published" and set(data) == {"op", "id", "pr"}:
        if type(data["pr"]) is not int or not 0 < data["pr"] < 2**31:
            raise ValueError
        if not isinstance(data["id"], str) or not q.db.execute(
            "UPDATE pilots SET stage='Draft PR',pr=? WHERE id=? AND stage='Publishing'",
            (data["pr"], data["id"])).rowcount:
            raise ValueError
        return {}
    if set(data) != {"op", "number"} or type(data["number"]) is not int or not 0 < data["number"] < 2**63:
        raise ValueError
    row = q.db.execute("""SELECT p.*,j.state FROM pilots p JOIN jobs j ON p.id=j.id
                           WHERE j.rowid=?""", (data["number"],)).fetchone()
    if not row or row["stage"] in ("Cancelled", "Publishing", "Draft PR"):
        raise ValueError
    key = row["id"]
    if op in ("pause", "resume") and row["state"] in ("queued", "running", "succeeded"):
        q.db.execute("UPDATE pilots SET hold=? WHERE id=?", (int(op == "pause"), key))
    elif op == "cancel" and row["state"] in ("queued", "running", "succeeded"):
        q.db.execute("UPDATE pilots SET stage='Cancelled',addition=NULL WHERE id=?", (key,))
        active = getattr(q, "active_pilot", None)
        if active and active[0] == key:
            stop = active[1]
            with stop["lock"]:
                stop["cancelled"] = True
                if stop["kill"]:
                    stop["kill"]()
        if row["state"] != "running":
            q.db.execute("UPDATE jobs SET state='blocked',ended=? WHERE id=?", (time.time(), key))
        q.db.execute("INSERT INTO events VALUES (?,?,?)", (key, "Cancelled", time.time()))
    else:
        raise ValueError
    return {"accepted": True}
