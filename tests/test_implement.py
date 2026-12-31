import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service"))
import implement as run

REAL_VERIFY = run.verify


class ImplementationTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.spec = {
            "action": "implement",
            "runner": run.sandbox.RUNNER,
            "repo": "owner/demo",
            "commit": "a" * 40,
            "test_commit": "b" * 40,
            "files": {
                "src/value.py": "def value():\n    return 0\n",
                "test.py": "# suite\n# regression\n",
            },
            "test": "test.py",
            "case": "Test.test_value",
            "target": "src/value.py",
            "first": 2,
            "last": 2,
            "brief": "Return one.",
        }
        raw = json.dumps(self.spec, sort_keys=True).encode()
        key = hashlib.sha256(raw).hexdigest()
        self.path = self.home / (key + ".json")
        self.path.write_bytes(raw)
        self.out = self.path.with_suffix(".patch")
        self.task = {
            "project": "owner/demo",
            "goal": "Review",
            "model": "astra",
            "review": True,
            "effort": "high",
            "brief": "Return one.\nImplementation " + key,
        }
        self.enterContext(patch("builtins.print"))
        self.confirm = self.enterContext(patch("builtins.input", return_value="RUN"))
        self.enterContext(patch.object(run, "baseline", return_value="# suite\n"))
        self.verify = self.enterContext(patch.object(run, "verify"))
        self.ask = self.enterContext(patch.object(run.owner, "invoke"))
        self.good = json.dumps({"replacement": "    return 1"})
        self.bad = json.dumps({"replacement": "    return 2"})
        self.yes = '{"verdict":"approve","reason":"Correct"}'
        self.no = '{"verdict":"revise","reason":"Fix value"}'

    def test_scoped_consent(self):
        for changed in (
            {"brief": "other"},
            {"project": "wrong/repo"},
            {"review": False},
            {"goal": "Plan"},
            {"model": "auto"},
            {"effort": "medium"},
        ):
            with self.assertRaises(ValueError):
                run.implement(self.path, self.task | changed)
        self.confirm.assert_not_called()
        self.confirm.return_value = ""
        with self.assertRaises(ValueError):
            run.implement(self.path, self.task)
        self.path.write_bytes(self.path.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            run.implement(self.path, self.task)
        self.verify.assert_not_called()
        self.ask.assert_not_called()

    def test_repair_after_failing_test_and_combined_patch(self):
        self.verify.side_effect = [(42, 2), (42, 2), (43, 2)]
        self.ask.side_effect = [self.bad, self.good, self.yes]
        answer = run.implement(self.path, self.task)["answer"]
        self.assertIn("Awaiting owner approval", answer)
        self.assertIn("+    return 1", self.out.read_text())
        self.assertIn("+# regression", self.out.read_text())
        self.assertTrue(answer.endswith(self.out.read_text()))
        self.assertEqual(self.ask.call_args.args[0], run.owner.MODELS["opus"])

    def test_review_requires_retest_and_fresh_approval(self):
        self.verify.side_effect = [(42, 2), (43, 2), (43, 2)]
        self.ask.side_effect = [self.bad, self.no, self.good, self.no]
        self.assertIn("BLOCKED", run.implement(self.path, self.task)["answer"])
        self.assertEqual(self.ask.call_count, 4)
        self.assertEqual(self.verify.call_count, 3)
        self.assertFalse(self.out.exists())

    def test_wrong_baseline_suite_or_review(self):
        for checks in ([(43, 2)], [(42, 2), (43, 1)], [(42, 2), (43, 2)]):
            self.verify.side_effect = checks
            self.ask.side_effect = [
                self.good,
                '{"verdict":"revise","verdict":"approve","reason":"ok"}',
            ]
            with self.assertRaises(ValueError):
                run.implement(self.path, self.task)
            self.assertFalse(self.out.exists())

    def test_bad_evidence(self):
        with (
            patch.object(run.subprocess, "run") as ssh,
            patch.object(run, "verify", REAL_VERIFY),
        ):
            for reply in (
                ["wrong", 43, 1],
                [self.path.stem, 43, False],
                [self.path.stem, 0, 1],
            ):
                ssh.return_value.stdout = json.dumps(reply)
                with self.assertRaises(ValueError):
                    run.verify(self.path.stem, None, None)
        with self.assertRaises(ValueError):
            run.worker("../not-an-id")


if __name__ == "__main__":
    unittest.main()
