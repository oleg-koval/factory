"""Offline grader contract checks without a Rust toolchain or an oracle clone."""

import io
import json
import os
import signal
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments/pi-zeroshot/reference"))
import grade


def result(code=0, failed=0):
    rows = [f"test {name} ... {'FAILED' if index < failed else 'ok'}\n"
            for index, name in enumerate(sorted(grade.EXPECTED))]
    return subprocess.CompletedProcess([], code, "".join(rows).encode())


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.candidate = self.root / "candidate"
        self.source = self.candidate / grade.SOURCE
        self.source.parent.mkdir(parents=True)
        self.source.write_bytes(b"candidate")

    def test_scenario_reveals_only_the_starting_point(self):
        scenario = json.loads(Path(grade.__file__).with_name("pi-limit.json").read_text())
        self.assertEqual(scenario["startCommit"], grade.PARENT)
        self.assertIn(str(grade.SOURCE), scenario["input"]["task"])
        self.assertIn('"output token limit"', scenario["input"]["task"])
        self.assertNotIn(grade.FIX, json.dumps(scenario))
        self.assertNotIn("referenceCommit", json.dumps(scenario))

    def test_only_transcript_comes_from_candidate(self):
        (self.candidate / "Cargo.toml").write_bytes(b"wrong")
        (self.source.parent / "tests.rs").write_bytes(b"wrong")
        parent = self.root / "parent"
        for path in (*grade.TESTS, "transcript.rs"):
            target = parent / grade.PI / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"original")
        (parent / "Cargo.toml").write_bytes(b"trusted")

        def git(cmd, **kwargs):
            self.assertEqual(kwargs["cwd"], self.root)
            self.assertEqual(kwargs["env"]["GIT_NO_REPLACE_OBJECTS"], "1")
            if cmd[1] == "rev-parse":
                self.assertEqual(cmd[-1], grade.FIX + "^")
                return grade.PARENT.encode()
            if cmd[1] == "archive":
                self.assertEqual(cmd[-1], grade.PARENT)
                with tarfile.open(cmd[-2], "w") as archive:
                    archive.add(parent, arcname=".")
                return b""
            self.assertEqual(cmd[1], "show")
            self.assertIn(cmd[2], [f"{grade.FIX}:{grade.PI / path}" for path in grade.TESTS])
            return b"oracle"

        def cargo(cmd, **kwargs):
            work = kwargs["cwd"]
            self.assertEqual((work / "Cargo.toml").read_bytes(), b"trusted")
            self.assertEqual((work / grade.SOURCE).read_bytes(), b"candidate")
            for path in grade.TESTS:
                self.assertEqual((work / grade.PI / path).read_bytes(), b"oracle")
            self.assertEqual(cmd, ["cargo", "test", "--locked", "--offline", "--color", "never",
                                   "-p", "zeroshot", "--lib", "--", "--exact", *sorted(grade.EXPECTED),
                                   "--test-threads=1", "--color", "never"])
            self.assertTrue(kwargs["start_new_session"])
            proc = MagicMock()
            proc.__enter__.return_value = proc
            self.assertNotIn("RUSTUP_TOOLCHAIN", kwargs["env"])
            proc.returncode = 0
            return proc

        with (patch.dict(os.environ, RUSTUP_TOOLCHAIN="wrong"),
              patch.object(grade, "drain", return_value=result().stdout),
              patch.object(subprocess, "check_output", side_effect=git),
              patch.object(subprocess, "Popen", side_effect=cargo),
              patch("sys.stdout", new_callable=io.StringIO) as out):
            self.assertEqual(grade.main([self.root, self.candidate]), 0)
            self.assertEqual(os.environ["RUSTUP_TOOLCHAIN"], "wrong")
            self.assertEqual(json.loads(out.getvalue()), {"status": "pass", "passed": 7, "expected": 7})

    def test_rejects_symlink_components_before_git(self):
        with patch.object(subprocess, "check_output") as git:
            for path in (self.source, self.source.parent, self.candidate):
                original = path.rename(path.with_suffix(".original"))
                path.symlink_to(original)
                with self.assertRaises(ValueError):
                    grade.prepare(self.root, self.candidate, self.root)
                path.unlink()
                original.rename(path)
            git.assert_not_called()

    def test_requires_all_seven_distinct_names_and_consistent_status(self):
        self.assertEqual(grade.verdict(result(101, 2)), (1, 5))
        self.assertEqual(grade.verdict(result(0, 1)), (2, 0))
        self.assertEqual(grade.verdict(result(101)), (2, 0))
        rows = result().stdout.splitlines(keepends=True)
        for data in (b"", b"".join(rows[:-1]), rows[1] + b"".join(rows[1:]),
                     result().stdout.replace(b"native_v2_pi", b"unrelated")):
            self.assertEqual(grade.verdict(subprocess.CompletedProcess([], 0, data)), (2, 0))

    def test_failures_count_line_does_not_hide_passing_rows(self):
        rows = result().stdout
        for prefix in (b"", b"runner output\n"):
            with self.subTest(prefix=prefix):
                stdout = prefix + b"failures: 0\n" + rows
                self.assertEqual(grade.verdict(subprocess.CompletedProcess([], 0, stdout)), (0, 7))
                script = f"import sys; sys.stdout.buffer.write({stdout!r})"
                with subprocess.Popen([sys.executable, "-IB", "-c", script], stdout=subprocess.PIPE) as proc:
                    output = grade.drain(proc, timeout=5)
                    self.assertEqual(grade.verdict(subprocess.CompletedProcess([], proc.returncode, output)), (0, 7))

    def test_split_failures_prefix_is_classified_as_a_complete_line(self):
        rows = result().stdout
        padding = b"x" * (8192 - len(b"\nfailures:"))
        for suffix, expected in ((b" 0\n", rows), (b"\n", b"")):
            with self.subTest(suffix=suffix):
                with subprocess.Popen([sys.executable, "-IB", "-c", "import sys; sys.stdout.write('x')"],
                                      stdout=subprocess.PIPE) as proc:
                    with patch.object(grade.os, "read", side_effect=[padding + b"\nfailures:", suffix + rows, b""]):
                        self.assertEqual(grade.drain(proc, timeout=5), expected)
        self.assertEqual(grade.verdict(subprocess.CompletedProcess([], 0, b"failures:\n" + rows)), (2, 0))

    def test_bounds_output_before_failures_and_drains_large_diagnostics(self):
        rows = result(101, 7).stdout
        for expression in (
            f"{rows!r} + b'\\nfailures:' + b'x' * 2000000",
            f"b'x' * 2000000 + b'\\n' + {rows!r}",
            f"{rows!r} + b'\\n' + b'x' * 2000000",
            f"{rows!r} + b'\\ntest result: ' + b'x' * 2000000",
        ):
            with self.subTest(expression=expression):
                script = f"import sys; sys.stdout.buffer.write({expression}); sys.exit(101)"
                with subprocess.Popen([sys.executable, "-IB", "-c", script], stdout=subprocess.PIPE) as proc:
                    output = grade.drain(proc, timeout=5)
                    self.assertEqual(output, rows)
                    self.assertEqual(proc.returncode, 101)

    def test_invalid_rows_make_output_inconclusive(self):
        rows = result(101, 7).stdout
        first_row = rows.splitlines()[0]
        invalid_rows = (
            first_row,
            b"test native_v2_pi::unknown_test ... ok",
            b"test native_v2_pi::tests::output_limit::malformed .. ok",
        )
        for invalid in invalid_rows:
            with self.subTest(invalid=invalid):
                script = f"import sys; sys.stdout.buffer.write({rows!r} + b'\\n' + {invalid!r}); sys.exit(101)"
                with subprocess.Popen([sys.executable, "-IB", "-c", script], stdout=subprocess.PIPE) as proc:
                    self.assertEqual(grade.drain(proc, timeout=5), b"")
                    self.assertEqual(proc.returncode, 101)

    def test_failure_diagnostics_after_marker_do_not_change_rows(self):
        rows = result(101, 7).stdout
        diagnostic = b"test native_v2_pi::unknown_test ... ok\n" + b"test " + b"x" * 500 + b"\n"
        stdout = rows + b"\nfailures:\n" + diagnostic
        self.assertEqual(grade.verdict(subprocess.CompletedProcess([], 101, stdout)), (1, 0))
        script = f"import sys; sys.stdout.buffer.write({stdout!r}); sys.exit(101)"
        with subprocess.Popen([sys.executable, "-IB", "-c", script], stdout=subprocess.PIPE) as proc:
            self.assertEqual(grade.drain(proc, timeout=5), rows)
            self.assertEqual(proc.returncode, 101)

    def test_overlong_test_row_split_after_prefix_is_inconclusive(self):
        rows = result(101, 7).stdout
        # Force the first read to end after "te", then return the rest on the next read.
        prefix = rows + b"x" * (8190 - len(rows) - 1) + b"\nte"
        suffix = b"st " + b"x" * 200 + b"\n"
        with subprocess.Popen([sys.executable, "-IB", "-c", "import sys; sys.stdout.buffer.write(b'x')"],
                              stdout=subprocess.PIPE) as proc:
            with patch.object(grade.os, "read", side_effect=[prefix, suffix, b""]):
                self.assertEqual(grade.drain(proc, timeout=5), b"")
            self.assertEqual(proc.returncode, 0)

    def test_deadline_covers_silent_pipe_and_wait_after_eof(self):
        for close in ("", "os.close(1)"):
            script = f"import os, time\n{close}\ntime.sleep(10)"
            with subprocess.Popen([sys.executable, "-IB", "-c", script], stdout=subprocess.PIPE) as proc:
                try:
                    with self.assertRaises(subprocess.TimeoutExpired):
                        grade.drain(proc, timeout=0.25)
                finally:
                    proc.kill()

    @unittest.skipUnless(os.name == "posix", "requires Unix process groups")
    def test_timeout_kills_process_group_without_leaking_logs(self):
        with (patch.object(grade, "prepare"),
              patch.object(subprocess, "Popen") as popen,
              patch.object(grade, "drain", side_effect=subprocess.TimeoutExpired("private", 900)),
              patch.object(os, "killpg") as killpg,
              patch("sys.stdout", new_callable=io.StringIO) as out):
            proc = popen.return_value.__enter__.return_value
            self.assertEqual(grade.main([self.root, self.candidate]), 2)
            killpg.assert_called_once_with(proc.pid, signal.SIGKILL)
            self.assertEqual(json.loads(out.getvalue()), {"status": "inconclusive", "passed": 0, "expected": 7})


if __name__ == "__main__":
    unittest.main()
