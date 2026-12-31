"""Private, digest-approved Python repairs. Only Bubblewrap executes repository code."""

import argparse
import difflib
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path

POLICY = Path("/etc/factory-jobs/sandbox.json")
BWRAP = Path("/opt/factory-tools/bin/bwrap")
RUFF = Path("/opt/factory-tools/bin/ruff")
MAX_BYTES = 512 * 1024
RUNNER = "local-sandbox-v1"


def safe_path(name):
    if not isinstance(name, str) or not re.fullmatch(
        r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*(/[a-zA-Z0-9_][a-zA-Z0-9_.-]*)*", name
    ):
        raise ValueError("invalid snapshot path")
    return name


def validate(spec):
    if (
        set(spec)
        != {
            "action",
            "runner",
            "repo",
            "commit",
            "test_commit",
            "files",
            "test",
            "case",
            "target",
            "first",
            "last",
            "brief",
        }
        or spec["runner"] != RUNNER
        or spec["action"] != "implement"
    ):
        raise ValueError("invalid sandbox manifest")
    if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_][A-Za-z0-9_.-]*", spec["repo"]):
        raise ValueError("invalid repository")
    for field in ("commit", "test_commit"):
        if not re.fullmatch("[a-f0-9]{40}", spec[field]):
            raise ValueError("full commit required")
    files = spec["files"]
    if not isinstance(files, dict) or not 2 <= len(files) <= 64:
        raise ValueError("expected 2-64 files")
    for name, text in files.items():
        safe_path(name)
        if not isinstance(text, str) or "\0" in text:
            raise ValueError("expected text files")
    test, target = spec["test"], spec["target"]
    if test == target or any(p not in files or not p.endswith(".py") for p in (test, target)):
        raise ValueError("separate target and test required")
    if not files[target].endswith("\n") or "\r" in files[target]:
        raise ValueError("target must use LF and end with a newline")
    if not re.fullmatch(r"[A-Za-z_]\w*\.test_\w+", spec["case"]):
        raise ValueError("expected TestClass.test_method")
    first, last = spec["first"], spec["last"]
    if (
        type(first) is not int
        or type(last) is not int
        or not 1 <= first <= last <= len(files[target].splitlines())
    ):
        raise ValueError("invalid edit range")
    if not isinstance(spec["brief"], str) or not 1 <= len(spec["brief"].strip()) <= 2000:
        raise ValueError("invalid brief")


def authorize(spec, key):
    validate(spec)
    raw = json.dumps(spec, sort_keys=True).encode()
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != key:
        raise ValueError("sandbox digest mismatch")
    try:
        policy = json.loads(POLICY.read_bytes())
        approved = policy[spec["repo"]][spec["test"]]
    except (OSError, KeyError, TypeError) as error:
        raise ValueError("no sandbox approval") from error
    if not isinstance(approved, list) or key not in approved or not os.access(BWRAP, os.X_OK):
        raise ValueError("sandbox denied or unavailable")


CONSOLE = Path("/etc/factory-jobs/console-sandboxes.json")


def listings():
    try:
        entries = json.loads(CONSOLE.read_bytes())
    except FileNotFoundError:
        return {}
    return validate_catalog(entries)


def validate_catalog(entries):
    if not isinstance(entries, dict) or len(entries) > 32:
        raise ValueError("invalid console catalog")
    for key, title in entries.items():
        if (
            not re.fullmatch("[a-f0-9]{64}", key)
            or not isinstance(title, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .,?!'():_-]{2,139}", title)
        ):
            raise ValueError("invalid console entry")
    return entries


def profile(key, title, approval, *, launch):
    raw = approval(key).read_bytes()
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != key:
        raise ValueError("changed manifest")
    spec = json.loads(raw)
    if launch:
        authorize(spec, key)
    else:
        validate(spec)
    fields = {k: spec[k] for k in ("repo", "target", "test", "case", "first", "last")}
    if any(len(fields[k]) > 200 for k in ("repo", "target", "test", "case")):
        raise ValueError("unsupported label")
    token = hashlib.sha256(f"console:{key}:{title}".encode()).hexdigest()[:32]
    return dict(fields, title=title, token=token, revision=spec["commit"][:8])


def read_patch(key, target):
    # Reject redirected directories, pipes and oversized files before rendering.
    parent = os.open("work", os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        folder = os.open(key, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            fd = os.open("candidate.patch", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        finally:
            os.close(folder)
    finally:
        os.close(parent)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("invalid patch")
        raw = stream.read(32769)
    if len(raw) > 32768 or not raw.startswith(f"--- a/{target}\n+++ b/{target}\n@@ ".encode()):
        raise ValueError("unexpected patch")
    return raw.decode()


def console(queue, data, approval):
    entries = listings()
    if data == {"op": "sandboxes"} or (
        data["op"] == "sandbox-start" and set(data) == {"op", "token"} and isinstance(data["token"], str)
    ):
        profiles = []
        for key, title in entries.items():
            row = queue.db.execute(
                "SELECT rowid, state FROM jobs WHERE id=? AND task='implement'", (key,)
            ).fetchone()
            if row and data["op"] == "sandboxes":
                continue
            try:
                item = profile(key, title, approval, launch=True)
            except (OSError, ValueError, TypeError, RecursionError):
                continue
            if data.get("token") == item["token"]:
                # Reuse the digest-idempotent submit path, including policy checks.
                job = queue.request({"op": "submit", "id": key, "task": "implement"})
                number = queue.db.execute("SELECT rowid FROM jobs WHERE id=?", (key,)).fetchone()[0]
                return {"number": number, "state": job["state"], "kind": "sandbox"}
            profiles.append(item)
        if data["op"] == "sandboxes":
            return {"profiles": profiles}
    if data["op"] == "sandbox-diff" and set(data) == {"op", "number"}:
        number = data["number"]
        if type(number) is int and 0 < number < 2**63:
            row = queue.db.execute(
                "SELECT id FROM jobs WHERE rowid=? AND task='implement' AND state='succeeded'", (number,)
            ).fetchone()
            if row and row[0] in entries:
                key = row[0]
                item = profile(key, entries[key], approval, launch=False)
                return item | {"patch": read_patch(key, item["target"])}
    raise ValueError("sandbox profile unavailable")


# No test output or workspace crosses back to the host. Distinguish a real
# assertion failure from a missing dependency, startup error or early exit.
HARNESS = """
import os, runpy, sys, types, unittest
attended = sys.argv[3:] == ["attended"]
if attended:
    os.environ["HOME"] = "/tmp"
    sys.path.append(os.path.dirname(os.path.abspath(sys.argv[1])))
    report = os.dup(1)
    os.dup2(2, 1)
module = types.ModuleType("approved_tests")
sys.modules[module.__name__] = module
sys.path.append("/work")
class Result(unittest.TestResult):
    selected = 0

    def startTest(self, test):
        super().startTest(test)
        if test.id().endswith("." + sys.argv[2]):
            self.selected += 1

try:
    module.__dict__.update(runpy.run_path(sys.argv[1], run_name=module.__name__))
    suite = unittest.defaultTestLoader.loadTestsFromModule(module)
    result = Result()
    suite.run(result)
except SystemExit:
    sys.exit(1)
if (result.selected != 1 or result.errors or result.skipped or result.expectedFailures
        or result.unexpectedSuccesses):
    sys.exit(1)
if attended:
    os.write(report, str(result.testsRun).encode())
if result.wasSuccessful():
    sys.exit(43)
if len(result.failures) == 1 and result.failures[0][0].id().endswith("." + sys.argv[2]):
    sys.exit(42)
sys.exit(1)
"""


def _isolated(tmp, *, formatter=False):
    mounts = limits = ()
    if formatter:
        mounts = ("--ro-bind", RUFF, "/ruff", "--setenv", "RAYON_NUM_THREADS", "1")
        limits = (f"--fsize={MAX_BYTES}",)
    return [
        BWRAP,
        "--die-with-parent",
        "--new-session",
        "--unshare-all",
        "--unshare-user",
        "--disable-userns",
        "--cap-drop",
        "ALL",
        "--clearenv",
        "--setenv",
        "PATH",
        "/usr/bin",
        "--ro-bind",
        "/usr/bin",
        "/usr/bin",
        "--ro-bind",
        "/usr/lib",
        "/usr/lib",
        "--ro-bind-try",
        "/usr/lib64",
        "/usr/lib64",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--symlink",
        "usr/bin",
        "/bin",
        "--dev",
        "/dev",
        "--size",
        "67108864",
        "--tmpfs",
        "/tmp",
        "--ro-bind",
        tmp,
        "/work",
        "--chdir",
        "/work",
        *mounts,
        "--remount-ro",
        "/",
        "--",
        "/usr/bin/prlimit",
        "--cpu=15",
        "--as=536870912",
        "--nproc=32",
        "--nofile=128",
        "--core=0",
        *limits,
        "--",
    ]


def requires_ruff(spec):
    return spec["repo"].lower() == "oleg-koval/goose-owner"


def format_candidate(spec, source):
    """Run the approved goose-owner checks on the two draft files only."""
    if not requires_ruff(spec):
        return source
    target, test = spec["target"], spec["test"]
    with tempfile.TemporaryDirectory() as tmp:
        cmd = _isolated(tmp, formatter=True) + ["/ruff"]
        options = ["--isolated", "--no-cache", "--target-version", "py39"]

        def ruff(*args, data=b""):
            # prlimit bounds stdout even for malformed inputs. Never forward diagnostics.
            with tempfile.TemporaryFile() as output:
                subprocess.run(
                    [*cmd, *args], env={}, input=data, stdout=output, stderr=subprocess.DEVNULL,
                    check=True, timeout=15,
                )
                output.seek(0)
                return output.read(MAX_BYTES)

        if ruff("--version").strip() != b"ruff 0.17.6":
            raise ValueError("unexpected Ruff version")
        final = ruff("format", *options, "--stdin-filename", target, "-", data=source.encode())
        if not final.strip():
            raise ValueError("empty formatted source")
        for name, contents in ((target, final), (test, spec["files"][test].encode())):
            path = Path(tmp) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents)
        ruff("check", *options, target, test)
        ruff("format", "--check", *options, target, test)
        return final.decode()


def check(spec, source, *, attended=False):
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in spec["files"].items():
            path = Path(tmp) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((source if name == spec["target"] else text).encode())
        cmd = _isolated(tmp) + [
            "/usr/bin/python3",
            "-ISB",
            "-c",
            HARNESS,
            spec["test"],
            spec["case"],
        ]
        if attended:
            cmd.append("attended")
            # Require suite completion as well as an exit code. Never buffer arbitrary test logs.
            with subprocess.Popen(cmd, env={}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as proc:
                try:
                    code = proc.wait(timeout=75)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    raise
                count = proc.stdout.read(10)
                if code not in (42, 43) or not re.fullmatch(rb"[1-9][0-9]{0,7}", count):
                    raise ValueError("suite incomplete")
                return code, int(count)
        return subprocess.run(
            cmd,
            check=False,
            env={},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        ).returncode


def propose(spec, lines):
    import pilot

    start, end = spec["first"] - 1, spec["last"]
    excerpt = "".join(lines[max(0, start - 8) : start]) + "<EDIT>\n" + "".join(lines[start:end])
    excerpt += "</EDIT>\n" + "".join(lines[end : end + 8])
    if len(excerpt) > 6000:
        raise ValueError("excerpt too large")
    stop = {"deadline": time.monotonic() + 300, "lock": threading.Lock(), "kill": None, "cancelled": False}
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        return pilot.generate(
            home,
            pilot.configure(home),
            spec["brief"] + "\n" + excerpt,
            stop,
            code=True,
            system="Return only replacement Python for the EDIT region. Preserve indentation. No tags or explanation.",
        )


def run(spec, key):
    authorize(spec, key)
    path = spec["target"]
    source = spec["files"][path]
    if check(spec, source) != 42:
        return "failed"
    lines = source.splitlines(keepends=True)
    start, end = spec["first"] - 1, spec["last"]
    authorize(spec, key)
    answer = propose(spec, lines)
    fence = re.fullmatch(r"```(?:python|py)?\n(.+)\n```", answer, re.DOTALL)
    code = fence[1] if fence else answer
    if not code.strip() or len(code) > 8192 or "\0" in code or "\r" in code:
        return "failed"
    indent = re.match(r"[ \t]*", lines[start])[0]
    replacement = indent + code.lstrip(" \t") + "\n"
    candidate = "".join(lines[:start]) + replacement + "".join(lines[end:])
    authorize(spec, key)
    if candidate == source or check(spec, candidate) != 43:
        return "failed"
    authorize(spec, key)
    diff = difflib.unified_diff(lines, candidate.splitlines(keepends=True), "a/" + path, "b/" + path)
    out = Path("work") / key
    out.mkdir(mode=0o700, parents=True)
    (out / "candidate.patch").write_text("".join(diff))
    return "succeeded"


def snapshot(args):
    def git(*cmd):
        return subprocess.check_output(["git", *cmd], timeout=15).decode()

    remote = git("remote", "get-url", "origin").strip()
    match = re.fullmatch(r"(?:git@github\.com:|https://github\.com/)([^/]+/[^/]+?)\.git", remote)
    if not match:
        raise ValueError("expected a GitHub origin ending in .git")
    commit = git("rev-parse", "HEAD").strip()
    test_commit = args.test_commit or commit
    if not re.fullmatch("[a-f0-9]{40}", test_commit):
        raise ValueError("full test commit required")
    files = {}
    for path in [args.target, args.test, *args.include]:
        rev = test_commit if path == args.test else commit
        if not git("ls-tree", rev, "--", safe_path(path)).startswith(("100644 blob ", "100755 blob ")):
            raise ValueError("expected regular tracked files")
        files[path] = git("show", rev + ":" + path)
    spec = {
        "action": "implement",
        "runner": RUNNER,
        "repo": match[1],
        "commit": commit,
        "test_commit": test_commit,
        "files": files,
        "target": args.target,
        "test": args.test,
        "case": args.case,
        "first": args.first,
        "last": args.last,
        "brief": args.brief,
    }
    validate(spec)
    raw = json.dumps(spec, sort_keys=True).encode()
    if len(raw) > MAX_BYTES:
        raise ValueError("snapshot exceeds 512 KiB")
    return raw


def pack(args):
    raw = snapshot(args)
    spec = json.loads(raw)
    key = hashlib.sha256(raw).hexdigest()
    args.out.mkdir(mode=0o700)
    (args.out / (key + ".json")).write_bytes(raw)
    (args.out / "sandbox.json").write_text(json.dumps({spec["repo"]: {args.test: [key]}}, indent=2))
    return key


def add_scope(parser):
    for name in ("target", "test", "case", "brief"):
        parser.add_argument("--" + name, required=True)
    for name in ("first", "last"):
        parser.add_argument("--" + name, type=int, required=True)
    parser.add_argument("--include", action="append", default=[])
    parser.add_argument("--test-commit")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    add_scope(parser)
    print(pack(parser.parse_args()))


def current_base(spec, before):
    """Match the public default tip to every reviewed input, including executable bits."""
    validate(spec)
    # Keep URL rewrites, credential helpers and checkout settings out of the lookup.
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.check_output(
            ["git", "-c", "http.followRedirects=false", "ls-remote",
             f"https://github.com/{spec['repo']}.git", "HEAD"],
            cwd=tmp, timeout=15, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env={"PATH": os.defpath, "HOME": tmp, "GIT_CONFIG_NOSYSTEM": "1",
                 "GIT_CEILING_DIRECTORIES": str(Path(tmp).resolve().parent),
                 "GIT_TERMINAL_PROMPT": "0"},
        )
    match = re.fullmatch(rb"([a-f0-9]{40})\tHEAD\n", result)
    if not match:
        raise ValueError("invalid public default branch")
    tip = match[1].decode()
    files = spec["files"] | {spec["test"]: before}

    def tree(revision):
        try:
            return subprocess.check_output(
                ["git", "--no-replace-objects", "ls-tree", "--full-tree", revision, "--", *files],
                env=dict(os.environ, GIT_NO_LAZY_FETCH="1"), stderr=subprocess.DEVNULL, timeout=15,
            ).decode().splitlines()
        except subprocess.CalledProcessError:
            raise ValueError("fetch the current base and retry") from None

    entries = tree(tip)
    if len(entries) != len(files) or entries != tree(spec["commit"]):
        raise ValueError("base changed in the approved files")
    for entry in entries:
        mode, kind, oid, name = entry.split()
        data = files[name].encode()
        # Git blob IDs cover the exact bytes without worktree filters.
        if (mode not in ("100644", "100755") or kind != "blob"
                or hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest() != oid):
            raise ValueError("snapshot differs from base")
    return tip
