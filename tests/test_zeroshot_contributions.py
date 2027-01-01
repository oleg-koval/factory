"""Offline checks for the optional Zeroshot examples, including shallow clones."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/pi-zeroshot"))
import bench
import diagnose


class ContributionTests(unittest.TestCase):
    def test_scenarios_use_parents_and_distinct_prompts(self):
        prompts = set()
        for case, (revision, name, _) in bench.replay.CASES.items():
            with patch.object(subprocess, "check_output", return_value="a" * 40 + "\n") as git:
                spec = bench.scenario(case)
            self.assertEqual(git.call_args.args[0], ["git", "rev-parse", "--verify", revision + "^"])
            self.assertEqual(spec["startCommit"], "a" * 40)
            self.assertEqual(spec["schema"], "zeroshot.benchmark-scenario/v1")
            task = spec["input"]["task"]
            self.assertIn(name, task)
            self.assertNotIn(revision, task)
            self.assertNotIn("reserve first with", task)
            prompts.add(task)
        self.assertEqual(len(prompts), 5)

    def test_grade_and_reject_redirected_paths(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        scripts = root / "scripts"
        scripts.mkdir()
        target = scripts / "gate.py"
        command = [sys.executable, "-IB", bench.__file__, "matrix", "--grade", root]

        def passes():
            return subprocess.run(command, capture_output=True, timeout=10, check=False).returncode == 0

        target.write_text("def read_matrix(root, reasons): return [('AC-1', 'met')]\n")
        self.assertFalse(passes())
        target.write_text(
            "def read_matrix(root, reasons):\n"
            "    reasons.append('AC-2 missing')\n"
            "    return [('AC-1', 'met')]\n"
        )
        self.assertTrue(passes())
        target.rename(root / "answer.py")
        target.symlink_to(root / "answer.py")
        self.assertFalse(passes())
        target.unlink()
        (root / "answer.py").rename(target)
        scripts.rename(root / "other")
        scripts.symlink_to(root / "other")
        self.assertFalse(passes())

    def test_read_only_worker(self):
        plan = json.loads((ROOT / "service/examples/zeroshot-pi-status.json").read_text())
        self.assertEqual(set(plan["nodes"]), {"worker"})
        self.assertEqual(plan["nodes"]["worker"]["mcp"], {"factory-jobs": ["factory_health", "factory_get"]})


class DiagnosticTests(unittest.TestCase):
    def test_only_absolute_path_entries_reach_lookup_and_subprocess(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "bin").mkdir()
        for directory in (root, root / "bin"):
            trap = directory / "zeroshot"
            trap.write_text(f'#!/bin/sh\necho invoked > "{root}/invoked"\nexit 1\n')
            trap.chmod(0o700)
        cli = root / "trusted" / "zeroshot"
        cli.parent.mkdir()
        cli.write_text(
            "#!/bin/sh\n"
            f'test "$PATH" = "{cli.parent}" || exit 1\n'
            'case "$1" in\n'
            "template) echo '{}' ;;\n"
            "run) echo '{\"valid\":true}' ;;\n"
            "*) exit 1 ;;\nesac\n"
        )
        cli.chmod(0o700)
        for path, expected in [(None, 2), ("", 2), ("bin:", 2), (f":bin:{cli.parent}", 0)]:
            with self.subTest(path=path):
                result = subprocess.run(
                    [sys.executable, "-IB", diagnose.__file__, "openai"], cwd=root,
                    env={} if path is None else {"PATH": path}, capture_output=True, timeout=10,
                    check=False,
                )
                self.assertFalse((root / "invoked").exists())
                self.assertEqual(result.returncode, expected, result.stderr)

    def test_isolated_uniform_lane_and_live_verdict(self):
        def run(cmd, **kwargs):
            work = kwargs["cwd"]
            self.assertEqual(set(kwargs["env"]), {"HOME", "PATH"})
            self.assertEqual(work.parent, Path(kwargs["env"]["HOME"]))
            if cmd[1] == "template":
                self.assertEqual(cmd, ["/bin/zeroshot", "template", "show", "single-worker", "--json"])
                return subprocess.CompletedProcess(cmd, 0, b"{}")
            self.assertEqual(cmd[:2], ["/bin/zeroshot", "run"])
            self.assertIn("--validate-only", cmd)
            self.assertIn("--uniform-runtime-config", cmd)
            self.assertNotIn("--runtime-config", cmd)
            lane = json.loads((work / "lane.json").read_text())
            self.assertEqual(lane, {"harness": "pi", "provider": "openai-codex", "model": "MODEL_ID"})
            return subprocess.CompletedProcess(cmd, 0, b'{"valid":true}')

        # A future CLI may accept the pair that 19.1.0 rejects.
        with (
            patch.dict(os.environ, {"PATH": "/bin"}),
            patch.object(diagnose.shutil, "which", return_value="/bin/zeroshot"),
            patch.object(subprocess, "run", side_effect=run),
            patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            self.assertEqual(diagnose.main(["openai-codex"]), 0)
            self.assertIn("unverified", out.getvalue())

    def test_rejection_and_tool_errors_are_distinct(self):
        error = b"SECRET: harness/provider lane pi/openai-codex is incompatible"
        with patch.object(diagnose, "validate") as validate, patch("sys.stderr", new_callable=io.StringIO) as out:
            self.assertEqual(diagnose.main(["--help"]), 2)
            validate.assert_not_called()
            validate.return_value = subprocess.CompletedProcess([], 1, b"", error)
            self.assertEqual(diagnose.main(["openai-codex"]), 1)
            self.assertIn("credentials and billing", out.getvalue())
            self.assertEqual(diagnose.main(["openai"]), 2)
            validate.return_value = subprocess.CompletedProcess([], 0, b"SECRET", b"")
            self.assertEqual(diagnose.main(["openai"]), 2)
            validate.side_effect = FileNotFoundError("SECRET")
            self.assertEqual(diagnose.main(["openai"]), 2)
            self.assertNotIn("SECRET", out.getvalue())


if __name__ == "__main__":
    unittest.main()
