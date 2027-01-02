"""Blind replay of Zeroshot #2030. Run untrusted Rust only inside a disposable
offline sandbox without secrets, with resource limits and a private build cache.
An existing CARGO_TARGET_DIR may be reused only between trusted fixture builds.
"""

import json
import os
import re
import selectors
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

PARENT = "d98847b0c92f89222fad3d6e5aac58931e0eb545"
FIX = "a4efabf3b95d11fb23e7cf02d1b6c112550b7eda"
PI = Path("zeroshot/src/harnesses/adapters/core/pi")
SOURCE = PI / "transcript.rs"
TESTS = ("tests.rs", "tests/output_limit.rs", "transcript/tests.rs", "transcript/tests/output_limit.rs")
EXPECTED = {
    "native_v2_pi::tests::output_limit::" + name for name in (
        "length_stops_continue_with_a_new_answer_without_requesting_json_correction",
        "repeated_length_or_a_spent_budget_fails_with_the_output_limit_cause",
        "unsafe_replay_does_not_continue_a_length_stop",
        "cancellation_during_output_limit_recovery_never_starts_a_second_turn",
        "runner_preserves_usage_and_node_instance_sessions_without_a_correction_exchange",
    )
} | {
    "native_v2_pi::transcript::tests::output_limit::" + name for name in (
        "length_stops_never_supply_an_answer_regardless_of_content_or_prior_answers",
        "a_later_complete_answer_supersedes_length_but_incomplete_input_disables_retry",
    )
}


def prepare(oracle, candidate, work):
    # The candidate is a static snapshot. Never run Git or Cargo in that directory.
    source = candidate.absolute() / SOURCE
    if any(path.is_symlink() for path in (source, *source.parents)) or not source.is_file():
        raise ValueError("invalid candidate")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=oracle, env=env,
                                       stderr=subprocess.DEVNULL, timeout=60)

    if git("rev-parse", "--verify", FIX + "^").strip() != PARENT.encode():
        raise ValueError("unexpected parent")
    archive = work.parent / "parent.tar"
    git("archive", "--format=tar", "--output", str(archive), PARENT)
    with tarfile.open(archive, "r:") as tree:
        tree.extractall(work, filter="data")
    for test in TESTS:
        path = PI / test
        (work / path).write_bytes(git("show", f"{FIX}:{path}"))
    (work / SOURCE).write_bytes(source.read_bytes())


def verdict(result):
    # Ignore captured failure details, which may contain arbitrary text.
    output = result.stdout.partition(b"\nfailures:")[0]
    rows = re.findall(rb"^test ([a-z0-9_:]+) \.\.\. (ok|FAILED)$", output, re.MULTILINE)
    passed = sum(status == b"ok" for _, status in rows)
    if len(rows) == len(EXPECTED) and {name.decode() for name, _ in rows} == EXPECTED:
        if result.returncode == 0 and passed == len(EXPECTED):
            return 0, passed
        if result.returncode == 101 and passed < len(EXPECTED):
            return 1, passed
    return 2, 0


def drain(proc, timeout=900):
    # Retain only expected test rows while draining all stdout to avoid pipe backpressure.
    deadline = time.monotonic() + timeout
    expected = {name.encode() for name in EXPECTED}
    max_line = max((len(name) for name in expected), default=0) + len(b"test  ... FAILED")
    rows = {}
    pending = bytearray()
    discarding = False
    diagnostics = False
    invalid = False

    def record(line):
        nonlocal diagnostics, invalid
        if diagnostics:
            return
        if line.startswith(b"failures:"):
            diagnostics = True
            return
        if line.startswith(b"test result:") or not line.startswith(b"test "):
            return
        match = re.fullmatch(rb"test ([a-z0-9_:]+) \.\.\. (ok|FAILED)", line)
        if not match or match[1] not in expected or match[1] in rows:
            invalid = True
            return
        rows[match[1]] = bytes(line)

    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise subprocess.TimeoutExpired(proc.args, timeout)
            chunk = os.read(proc.stdout.fileno(), 8192)
            if not chunk:
                break
            parts = chunk.split(b"\n")
            for index, part in enumerate(parts):
                complete = index < len(parts) - 1
                if discarding:
                    if complete:
                        discarding = False
                    continue
                candidate = pending + part
                if candidate.startswith(b"failures:"):
                    diagnostics = True
                    pending.clear()
                    discarding = not complete
                    continue
                if len(candidate) > max_line:
                    if candidate.startswith(b"test ") and not candidate.startswith(b"test result:"):
                        invalid = True
                    pending.clear()
                    discarding = not complete
                    continue
                pending.extend(part)
                if complete:
                    record(bytes(pending))
                    pending.clear()
    if pending:
        record(bytes(pending))
    proc.wait(timeout=max(0, deadline - time.monotonic()))
    return b"" if invalid or not rows else b"\n".join(rows.values()) + b"\n"


def main(args):
    code, passed = 2, 0
    try:
        oracle, candidate = map(Path, args)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "workspace"
            work.mkdir()
            prepare(oracle, candidate, work)
            cmd = ["cargo", "test", "--locked", "--offline", "--color", "never", "-p", "zeroshot",
                   "--lib", "--", "--exact", *sorted(EXPECTED),
                   "--test-threads=1", "--color", "never"]
            env = os.environ.copy()
            env.pop("RUSTUP_TOOLCHAIN", None)
            with subprocess.Popen(cmd, cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  stdin=subprocess.DEVNULL, start_new_session=True) as proc:
                try:
                    output = drain(proc)
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    if os.name == "posix":
                        os.killpg(proc.pid, signal.SIGKILL)
                    else:
                        proc.kill()
                    raise
                code, passed = verdict(subprocess.CompletedProcess(cmd, proc.returncode, output))
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError):
        pass
    print(json.dumps({"status": ("pass", "regression", "inconclusive")[code],
                      "passed": passed, "expected": len(EXPECTED)}))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
