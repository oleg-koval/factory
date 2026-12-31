"""One reviewed status-reader repair. Neither prompts nor job payloads supply executable code."""

import hashlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ENABLED = Path("/etc/factory-jobs/status-regression.enabled")
ROOT = Path(__file__).resolve().parents[1]
SOURCE = "scripts/status.py"
TEST = "tests/test_status.py"
PINS = {
    SOURCE: "edcaa9a4d52b2ae464aab2fe59d5634c5185a504db9ba2f85f06866744591dd1",
    TEST: "b7a89c016d71978621408a88797d009fd5a5342a20292f0e7186206e2c3eda31",
    "templates/progress-event.json": "de181ceb2fa49702082874a31526505399b01c8e5db8a37658929c573a50a5f8",
}
TASK = "Handle oversized JSON integers in both Factory status readers."
OLD = "except json.JSONDecodeError:"
PROMPT = f"""{TASK}
Both readers use try: json.loads(contents) followed by {OLD} and return ("corrupt", {{}}).
A 5000-digit integer raises ValueError instead. Pick the narrowest handler that catches both errors.
Output just the replacement except line, including the colon. No explanation, tuple or Markdown."""
CASE = '''
    def test_oversized_json_integer(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data"
            path.write_text('{"n":' + "1" * 5000 + "}")
            for reader in ("read_state", "read_progress"):
                with self.subTest(reader=reader):
                    self.assertEqual(API[reader](path), ("corrupt", {}))
'''


class SourceChanged(ValueError):
    """The reviewed inputs changed before any GitHub write."""


def check_inputs(files):
    for name, digest in PINS.items():
        if hashlib.sha256(files[name]).hexdigest() != digest:
            raise SourceChanged


def suite(work, red=False):
    cmd = [sys.executable, "-ISB", "-X", "int_max_str_digits=4300", TEST]
    if red:
        cmd.append("StatusTests.test_oversized_json_integer")
    result = subprocess.run(cmd, cwd=work, env={"TMPDIR": str(work)}, timeout=15,
                            stdin=subprocess.DEVNULL, capture_output=True)
    if red:
        if (result.returncode != 1 or result.stderr.count(b"ValueError: Exceeds the limit") != 2
                or b"FAILED (errors=2)" not in result.stderr):
            raise ValueError("expected both oversized integer failures")
    elif result.returncode or b"OK" not in result.stderr:
        raise ValueError("status suite failed")


def normalize(answer):
    if not isinstance(answer, str):
        raise ValueError("invalid handler")
    fence = re.fullmatch(r"```(?:python|py)?\n([^\n]+)\n```", answer)
    line = fence[1].strip() if fence else answer
    # JSONDecodeError is a ValueError subclass. Write only reviewed literals.
    if line in ("except (json.JSONDecodeError, ValueError):", "except (ValueError, json.JSONDecodeError):"):
        return "except ValueError:"
    if line not in ("except ValueError:", "except RecursionError:", "except TypeError:"):
        raise ValueError("unapproved handler")
    return line


def verify(files, choose, progress):
    check_inputs(files)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name in PINS:
            path = work / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(files[name])
        suite(work)
        marker = "class StatusTests(unittest.TestCase):\n"
        test = files[TEST].decode().replace(marker, marker + CASE, 1)
        (work / TEST).write_text(test)
        suite(work, red=True)
        progress("Regression reproduced")
        progress("Generating")
        handler = normalize(choose())
        source = files[SOURCE].decode().replace(OLD, handler)
        (work / SOURCE).write_text(source)
        progress("Testing")
        suite(work)
        progress("Tests passed")
        return handler, {SOURCE: source, TEST: test}
