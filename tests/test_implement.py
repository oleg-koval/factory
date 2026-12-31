import hashlib
import io
import json
import os
import runpy
import shlex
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
        self.display = self.enterContext(patch("builtins.print"))
        self.confirm = self.enterContext(patch("builtins.input", side_effect=["RUN", "APPROVE DRAFT"]))
        self.base = self.enterContext(patch.object(run.sandbox, "current_base", return_value="c" * 40))
        self.enterContext(patch.object(run, "baseline", return_value="# suite\n"))
        self.verify = self.enterContext(patch.object(run, "verify"))
        self.ask = self.enterContext(patch.object(run.owner, "invoke"))
        self.good = json.dumps({"replacement": "    return 1"})
        self.bad = json.dumps({"replacement": "    return 2"})
        self.yes = '{"verdict":"approve","reason":"Correct"}'
        self.no = json.dumps({"verdict": "revise", "reason": "private reviewer note " + "🚫" * 1400})

    def test_exact_implementation_profile_and_legacy_separation(self):
        task = self.task | {"goal": "Implement", "profile": self.path.stem, "brief": self.spec["brief"]}
        for wrong in (self.task | {"profile": self.path.stem}, task | {"profile": "a" * 64},
                      task | {"brief": self.task["brief"]}, task | {"project": "owner/other"}):
            with self.assertRaises(ValueError):
                run.implement(self.path, wrong)
        self.confirm.assert_not_called()
        self.verify.side_effect = [(42, 2, None), (43, 2, "    return 1")]
        self.ask.side_effect = [self.good, self.yes]
        updates = []
        run.implement(self.path, task, updates.append)
        self.assertEqual(updates, ["confirming", "running"])
        self.assertTrue(self.out.is_file())

    def test_release_preflight_before_relay(self):
        self.enterContext(patch.object(run, "INSTALL", self.home))
        self.enterContext(patch.object(run.sys.stdin, "isatty", return_value=True))
        self.enterContext(patch.object(run.sys.stdout, "isatty", return_value=True))
        relay = self.enterContext(patch.object(run.owner, "relay", return_value=0))
        remote = self.enterContext(patch.object(run.subprocess, "check_output"))

        def install(revision):
            for name in run.MODULES:
                (self.home / name).write_bytes((revision + name).encode())
            remote.side_effect = [(self.home / name).read_bytes() for name in run.MODULES]
            release = run.manifest(revision)
            remote.side_effect = None
            self.assertEqual(release["revision"], revision)
            (self.home / "release.json").write_text(json.dumps(release))
            remote.return_value = "".join(
                f"{digest}  {name}\n" for name, digest in release["files"].items()
            ).encode()

        args = [str(self.path)]
        self.assertEqual(run.main(args), 1)
        remote.assert_not_called()
        install("a" * 40)
        current = remote.return_value
        (self.home / "owner_session.py").write_text("stale")
        self.assertEqual(run.main(args), 1)
        install("a" * 40)
        remote.return_value = b"stale\n" + current
        self.assertEqual(run.main(args), 1)
        relay.assert_not_called()
        remote.return_value = current
        self.assertEqual(run.main(args), 0)
        self.assertIn(f"&& {run.worker_check()} && cd ", remote.call_args.args[0][-1])
        self.assertEqual(relay.call_args.kwargs, {"v2": True, "profile": self.path.stem})
        install("b" * 40)
        self.assertEqual(run.main(["--preflight"]), 0)
        install("a" * 40)
        self.assertEqual(run.main(["--preflight"]), 0)
        self.out.write_bytes(b"existing private patch")
        self.assertEqual(run.main(args), 1)
        self.assertEqual(self.out.read_bytes(), b"existing private patch")
        relay.assert_called_once()
        self.out.unlink()
        relay.side_effect = run.DraftDeclined
        self.assertEqual(run.main(args), 3)
        self.assertFalse(self.out.exists())

    def test_remote_install_must_be_root_owned_and_immutable_to_worker(self):
        for name in run.MODULES:
            (self.home / name).write_bytes(name.encode())
        original = Path.lstat
        uid = {}

        def ownership(path):
            fields = list(original(path))
            fields[4] = uid.get(path, 0)
            return os.stat_result(fields)

        with patch.object(run, "ROOT", self.home), patch.object(Path, "lstat", ownership):
            argv = shlex.split(run.worker_check())
            self.assertEqual(argv[:3], ["python3", "-IB", "-c"])
            self.assertEqual(argv[4:], [str(self.home), *run.MODULES])
            check = self.home / "check.py"
            check.write_text(argv[3])

            def verify():
                with patch.object(sys, "argv", ["-c", *argv[4:]]):
                    runpy.run_path(str(check))

            verify()
            for item in [self.home, *(self.home / name for name in run.MODULES)]:
                uid[item] = 1000
                with self.assertRaises(SystemExit):
                    verify()
                uid.clear()
                mode = item.stat().st_mode
                for bit in (0o020, 0o002):
                    item.chmod(mode | bit)
                    with self.assertRaises(SystemExit):
                        verify()
                item.chmod(mode)
            module = self.home / run.MODULES[0]
            module.unlink()
            module.symlink_to(self.home / run.MODULES[1])
            with self.assertRaises(SystemExit):
                verify()
            module.unlink()
            module.mkdir()
            with self.assertRaises(SystemExit):
                verify()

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
        self.confirm.side_effect = [""]
        with self.assertRaises(ValueError):
            run.implement(self.path, self.task)
        self.path.write_bytes(self.path.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            run.implement(self.path, self.task)
        self.verify.assert_not_called()
        self.ask.assert_not_called()

    def test_repair_after_failing_test_and_combined_patch(self):
        self.verify.side_effect = [(42, 2, None), (42, 2, "    return 2"), (43, 2, "    return 1")]
        self.ask.side_effect = [self.bad, self.good, self.yes]
        answer = run.implement(self.path, self.task)["answer"]
        self.assertIn("Awaiting owner approval", answer)
        self.assertIn("+    return 1", self.out.read_text())
        self.assertIn("+# regression", self.out.read_text())
        self.assertIn(self.path.stem, answer)
        self.assertIn("2 tests passed", answer)
        self.assertNotIn("Return one", answer)
        self.assertNotIn("src/value.py", answer)
        self.assertNotIn("Correct", answer)
        self.assertNotIn(self.out.read_text(), answer)
        self.assertLessEqual(len(answer.encode()), 1024)
        self.assertEqual(self.ask.call_args.args[0], run.owner.MODELS["opus"])

    def test_draft_requires_distinct_owner_approval_after_review(self):
        self.confirm.side_effect = ["RUN", "RUN"]
        self.verify.side_effect = [(42, 2, None), (43, 2, "    return 1")]
        self.ask.side_effect = [self.good, self.yes]
        with self.assertRaises(run.DraftDeclined):
            run.implement(self.path, self.task)
        self.assertIn("APPROVE DRAFT", self.confirm.call_args.args[0])
        self.assertFalse(self.out.exists())

    def test_deadline_before_or_during_draft_approval(self):
        for slow_display in (True, False):
            self.verify.side_effect = [(42, 2, None), (43, 2, "    return 1")]
            self.ask.side_effect = [self.good, self.yes]
            self.confirm.reset_mock()
            with patch.object(run.time, "monotonic", return_value=0) as clock:
                def display(*args, **kwargs):
                    if kwargs.get("flush") and "Opus verdict: approve." in args:
                        clock.return_value = 1441

                def confirm(prompt):
                    if "APPROVE DRAFT" in prompt:
                        clock.return_value = 1441
                        return "APPROVE DRAFT"
                    return "RUN"

                self.display.side_effect = display if slow_display else None
                self.confirm.side_effect = confirm
                with self.assertRaises(TimeoutError):
                    run.implement(self.path, self.task)
            self.assertEqual(self.confirm.call_count, 1 if slow_display else 2)
            self.assertFalse(self.out.exists())

    def test_changed_base_invalidates_draft_before_or_after_confirmation(self):
        for revisions in (["a", "b"], ["a", "a", "b"]):
            self.base.side_effect = [rev * 40 for rev in revisions]
            self.verify.side_effect = [(42, 2, None), (43, 2, "    return 1")]
            self.ask.side_effect = [self.good, self.yes]
            self.confirm.reset_mock()
            self.confirm.side_effect = ["RUN", "APPROVE DRAFT"]
            with self.assertRaisesRegex(ValueError, "base"):
                run.implement(self.path, self.task)
            self.assertEqual(self.confirm.call_count, len(revisions) - 1)
            self.assertFalse(self.out.exists())

    def test_formatter_output_is_tested_reviewed_and_saved(self):
        self.spec["repo"] = self.task["project"] = "Oleg-Koval/Goose-Owner"
        raw = json.dumps(self.spec).encode()
        key = hashlib.sha256(raw).hexdigest()
        path = self.home / (key + ".json")
        path.write_bytes(raw)
        self.task["brief"] = "Return one.\nImplementation " + key
        final = "def value():\n    return 1\n"
        self.ask.side_effect = [json.dumps({"replacement": "    return  1"}), self.yes]
        with (
            patch.object(run.sandbox, "format_candidate", return_value=final) as fmt,
            patch.object(run.sandbox, "check", side_effect=[(42, 2), (43, 2)]) as check,
        ):
            self.verify.side_effect = lambda key, edit, deadline: run.test_candidate(self.spec, edit)
            summary = run.implement(path, self.task)["answer"]
            fmt.assert_called_once_with(self.spec, "def value():\n    return  1\n")
            check.assert_called_with(self.spec, final, attended=True)
            fmt.return_value = "def other():\n    return 1\n"
            with self.assertRaisesRegex(ValueError, "range"):
                run.test_candidate(self.spec, "    return  1")
            self.assertEqual(check.call_count, 2)
        draft = path.with_suffix(".patch").read_text()
        self.assertIn("+    return 1\n", draft)
        review = self.ask.call_args.args[2]
        self.assertIn(json.dumps(draft), review)
        self.assertIn("Ruff", review)
        terminal = "\n".join(str(arg) for call in self.display.call_args_list for arg in call.args)
        for value in (draft, "c" * 40, hashlib.sha256(draft.encode()).hexdigest(), "Ruff"):
            self.assertIn(value, terminal)
            self.assertNotIn(value, summary)

    def test_interruption_during_review_stops_without_a_patch_or_repair(self):
        self.verify.side_effect = [(42, 2, None), (43, 2, "    return 1")]
        self.ask.side_effect = [self.good, KeyboardInterrupt]
        with self.assertRaises(KeyboardInterrupt):
            run.implement(self.path, self.task)
        self.assertEqual(self.ask.call_count, 2)
        self.assertEqual(self.verify.call_count, 2)
        self.assertFalse(self.out.exists())

    def test_interruption_while_installing_draft_leaves_no_partial_patch(self):
        self.verify.side_effect = [(42, 2, None), (43, 2, "    return 1")]
        self.ask.side_effect = [self.good, self.yes]
        real_open = io.open

        def interrupted_open(file, mode, *args, **kwargs):
            stream = real_open(file, mode, *args, **kwargs)
            if mode in ("xb", "w+b"):
                write = stream.write

                def interrupted_write(data):
                    write(data[:10])
                    raise KeyboardInterrupt

                stream.write = interrupted_write
            return stream

        with patch.object(io, "open", side_effect=interrupted_open), self.assertRaises(KeyboardInterrupt):
            run.implement(self.path, self.task)
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.home.iterdir()), [self.path])

    def test_review_requires_retest_and_fresh_approval(self):
        self.verify.side_effect = [(42, 2, None), (43, 2, "    return 2"), (43, 2, "    return 1")]
        self.ask.side_effect = [self.bad, self.no, self.good, self.no]
        summary = run.implement(self.path, self.task)["answer"]
        self.assertIn("BLOCKED", summary)
        self.assertLessEqual(len(summary.encode()), 1024)
        self.assertNotIn("private reviewer note", summary)
        self.assertNotIn("🚫", summary)
        self.assertEqual(self.ask.call_count, 4)
        self.assertIn("private reviewer note", self.ask.call_args_list[2].args[2])
        self.assertEqual(self.verify.call_count, 3)
        self.assertFalse(self.out.exists())

    def test_wrong_baseline_suite_or_review(self):
        for checks in ([(43, 2, None)], [(42, 2, None), (43, 1, "    return 1")], [(42, 2, None), (43, 2, "    return 1")]):
            self.confirm.side_effect = ["RUN"]
            self.verify.side_effect = checks
            self.ask.side_effect = [
                self.good,
                '{"verdict":"revise","verdict":"approve","reason":"ok"}',
            ]
            with self.assertRaises(ValueError):
                run.implement(self.path, self.task)
            self.assertFalse(self.out.exists())

    def test_worker_reply_is_bound_to_attempt_kind_and_size(self):
        key = self.path.stem
        with patch.object(run.subprocess, "run") as ssh:
            for replacement in ("    return 1", None, 1, "x" * (run.LIMIT + 1)):
                ssh.return_value.stdout = json.dumps([key, 43, 2, replacement]).encode()
                if replacement == "    return 1":
                    self.assertEqual(REAL_VERIFY(key, "    return  1", None), (43, 2, replacement))
                else:
                    with self.assertRaises(ValueError):
                        REAL_VERIFY(key, "    return  1", None)

    def test_bad_evidence(self):
        with (
            patch.object(run.subprocess, "run") as ssh,
            patch.object(run, "verify", REAL_VERIFY),
        ):
            for reply in (
                ["wrong", 43, 1, None],
                [self.path.stem, 43, False, None],
                [self.path.stem, 0, 1, None],
                [self.path.stem, 42, 1, "unexpected edit"],
            ):
                ssh.return_value.stdout = json.dumps(reply)
                with self.assertRaises(ValueError):
                    run.verify(self.path.stem, None, None)
        with self.assertRaises(ValueError):
            run.worker("../not-an-id")


if __name__ == "__main__":
    unittest.main()
