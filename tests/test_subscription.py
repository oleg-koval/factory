import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service"))
import subscription as sub

PI = {"status": "ready", "provider": "openai", "authType": "oauth"}
CLAUDE = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "pro"}


class SubscriptionTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("pwd.getpwuid")).return_value.pw_dir = str(self.home)
        self.run_cli = self.enterContext(patch("subprocess.run"))
        self.stdout = self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.stderr = self.enterContext(patch("sys.stderr", new_callable=io.StringIO))
        self.enterContext(patch("sys.stdin", new_callable=io.StringIO))

    def test_status_redacts_and_fails_closed(self):
        self.run_cli.side_effect = [
            subprocess.CompletedProcess([], 0, json.dumps(dict(PI, secret="hidden"))),
            subprocess.TimeoutExpired("hidden", 15),
        ]
        self.assertEqual(sub.main(["status"]), 1)
        self.assertEqual(json.loads(self.stdout.getvalue()), {"pi": True, "claude": False})
        self.assertNotIn("hidden", self.stderr.getvalue())

    def test_unattended_and_extra_args(self):
        self.assertEqual(sub.main(["pi"]), 1)
        self.assertEqual(sub.main(["pi", "astra"]), 1)
        for args in (["claude", "astra"], ["pi", "unknown"], ["pi", "astra", "hidden"]):
            self.assertEqual(sub.main(args), 2)
        self.run_cli.assert_not_called()

    def test_reject_other_credentials(self):
        for client, data in (
            ("pi", dict(PI, authType="apiKey")), ("pi", dict(PI, provider="other")),
            ("claude", dict(CLAUDE, loggedIn=1)), ("claude", dict(CLAUDE, authMethod="api")),
            ("claude", dict(CLAUDE, subscriptionType=None)), ("claude", dict(CLAUDE, apiProvider="other")),
            ("pi", []),
        ):
            self.run_cli.return_value.stdout = json.dumps(data)
            self.assertFalse(sub.ready(client, self.home, self.home, {}))

    def test_repeat_after_native_startup(self):
        for client, name, config, login in (
            ("pi", ".pi/agent/settings.json", {"deviceId": "test", "lastChangelogVersion": "1.12.0"}, PI),
            ("claude", ".claude/settings.json", {"theme": "dark"}, CLAUDE),
        ):
            path = self.home / name
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(config))
            self.run_cli.return_value.stdout = json.dumps(login)
            self.assertTrue(sub.ready(client, self.home, self.home, {}))

    def test_reject_settings(self):
        for client, name in (("pi", ".pi/agent/settings.json"), ("pi", ".pi/agent/models.json"),
                             ("pi", ".pi/agent/SYSTEM.md"), ("pi", ".pi/agent/APPEND_SYSTEM.md"),
                             ("claude", ".claude/settings.json")):
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{"env": {}}')
            self.assertFalse(sub.ready(client, self.home, self.home, {}))
            path.unlink()
        self.run_cli.assert_not_called()

    @patch.dict(os.environ, OPENAI_API_KEY="hidden", ANTHROPIC_API_KEY="hidden", HOME="/wrong")
    def test_attended_launch(self):
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            stream.isatty = lambda: True
        for args, data, model, thinking in (
            (["pi"], PI, "gpt-6.2-sol", "medium"),
            (["pi", "astra"], PI, "gpt-6.3-astra", "high"),
            (["claude"], CLAUDE, "claude-opus-5-6", None),
        ):
            self.run_cli.side_effect = [
                subprocess.CompletedProcess([], 0, json.dumps(data)), subprocess.CompletedProcess([], 7),
            ]
            self.assertEqual(sub.main(args), 7)
            check, start = self.run_cli.call_args_list[-2:]
            self.assertEqual(check.kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(start.kwargs["env"], check.kwargs["env"])
            self.assertEqual(set(start.kwargs["env"]), {"HOME", "PATH", "TERM", "LANG"})
            self.assertEqual(start.kwargs["env"]["HOME"], str(self.home))
            self.assertEqual(start.kwargs["cwd"], check.kwargs["cwd"])
            self.assertFalse(Path(start.kwargs["cwd"]).exists())
            command = start.args[0]
            self.assertIn("--no-tools" if args[0] == "pi" else "--safe-mode", command)
            self.assertIn("--model", command)
            self.assertEqual(command[command.index("--model") + 1], model)
            if thinking:
                self.assertEqual(command[command.index("--thinking") + 1], thinking)


class OwnerSessionTest(unittest.TestCase):
    def test_requires_confirmation_and_explicit_review(self):
        import owner_session as owner

        task = {"goal":"Investigate", "project":"a/b", "brief":"test", "review":True, "effort":"auto", "model":"astra"}
        with patch("builtins.print"), patch.object(owner,"invoke",side_effect=["proposal","critique"]) as run:
            with patch("builtins.input",return_value="STOP"), self.assertRaises(ValueError):
                owner.perform(task)
            run.assert_not_called()
            with patch("builtins.input",return_value="RUN"):
                result = owner.perform(task)
            self.assertIn("critique",result["answer"])
            self.assertEqual([call.args[:2] for call in run.call_args_list],
                             [("gpt-6.3-astra","high"),("claude-opus-5-6","high")])
            self.assertIn("proposal",run.call_args.args[2])
            self.assertIn("Investigate",run.call_args.args[2])
        for bad in ({"model":"local"},{"effort":"max"},{"goal":"Fix"}):
            with self.assertRaises((KeyError,ValueError)):
                owner.select(task | bad)

    def test_client_boundaries(self):
        import owner_session as owner

        def fake(cmd, **kw):
            self.assertNotIn("OPENAI_API_KEY",kw["env"])
            self.assertNotIn("ANTHROPIC_API_KEY",kw["env"])
            if "--help" in cmd:
                return subprocess.CompletedProcess(cmd,0,"--no-read-memories --no-subagents")
            if "login" in cmd:
                return subprocess.CompletedProcess(cmd,0,"","Logged in using ChatGPT")
            if "auth" in cmd:
                return subprocess.CompletedProcess(cmd,0,json.dumps(CLAUDE))
            self.assertEqual(kw["input"],"private")
            self.assertNotIn("private",cmd)
            if "exec" in cmd:
                for arg in ("--ignore-user-config","read-only","--ephemeral","--no-subagents","shell_tool"):
                    self.assertIn(arg,cmd)
                cmd[cmd.index("-o")+1].write_text("answer")
            else:
                self.assertIn("--safe-mode",cmd)
                self.assertEqual(cmd[cmd.index("--tools")+1],"")
                return subprocess.CompletedProcess(cmd,0,json.dumps({"subtype":"success","is_error":False,"result":"answer"}))
        with patch.object(subprocess,"run",side_effect=fake):
            for model in owner.MODELS.values():
                self.assertEqual(owner.invoke(model,"medium","private"),"answer")
        with patch("builtins.print"), patch.object(subprocess,"run",return_value=subprocess.CompletedProcess([],0,"{}","")) as run:
            for model in owner.MODELS.values():
                with self.assertRaises(ValueError):
                    owner.invoke(model,"medium","private")
            self.assertEqual(run.call_count,len(owner.MODELS))


class ReceiptLabTest(unittest.TestCase):
    def setUp(self):
        import owner_session as owner

        self.owner = owner
        self.task = {"project": "oleg-koval/goose-owner", "goal": "Investigate",
                     "model": "astra", "review": True, "effort": "high",
                     "brief": "https://github.com/oleg-koval/goose-owner/issues/3\nReview runtime drift"}
        self.enterContext(patch("builtins.print"))
        self.confirm = self.enterContext(patch("builtins.input", return_value="RUN"))
        self.model = self.enterContext(patch.object(owner, "invoke"))
        self.ssh = self.enterContext(patch.object(subprocess, "run"))
        self.fingerprint = "27ed8cc551b7130a4c21f1e2513f9218580ff7680ab658629bb1367ca6304f4c"
        self.cases = {
            name: {"commit": "6151d57aa595a9fc64f1201459c1e4ccde61d45a", "fingerprint": self.fingerprint, "before": "current",
                   "run_exit": 0, "after_change": "current", "recheck_exit": int(name != "cache"),
                   "after_recheck": "current" if name == "cache" else "command_failed"}
            for name in owner.CASES
        }
        self.ssh.return_value.stdout = json.dumps({"revision": owner.REVISION, "cases": self.cases}).encode()
        self.plan = '["dependency","cache","runtime"]'
        self.revise = '{"verdict":"revise","reason":"Address wrappers"}'
        self.approve = '{"verdict":"approve","reason":"Evidence consistent"}'

    def test_scope_and_consent(self):
        for bad in ({"project":"other/repo"}, {"model":"auto"}, {"review":1}, {"review":False},
                    {"goal":"Plan"}, {"effort":"auto"}, {"brief":"https://github.com/oleg-koval/goose-owner/issues/30\nx"}):
            with self.assertRaises(ValueError):
                self.owner.perform(self.task | bad, receipt_lab=True)
        self.confirm.assert_not_called()
        self.confirm.return_value = "STOP"
        with self.assertRaises(ValueError):
            self.owner.perform(self.task, receipt_lab=True)
        self.model.assert_not_called()
        self.ssh.assert_not_called()

    def test_execution_is_only_a_permutation(self):
        for plan in ('["runtime","runtime","cache"]', '["runtime","dependency","cache; pwd"]',
                     '["runtime","cache"]', '{}', 'ok', '["runtime","dependency","cache", "runtime"]'):
            self.model.return_value = plan
            with self.assertRaises(ValueError):
                self.owner.perform(self.task, receipt_lab=True)
        self.ssh.assert_not_called()
        with self.assertRaises(TimeoutError):
            self.owner.run_cases(self.plan, 0)
        self.ssh.assert_not_called()

    def test_incomplete_or_altered_evidence_blocks_synthesis(self):
        for patch_row in ({"recheck_exit":0}, {"run_exit":False}, {"raw_log":"unsafe"}, {"commit":"c"*40}):
            cases = self.cases | {"dependency": self.cases["dependency"] | patch_row}
            self.ssh.return_value.stdout = json.dumps({"revision": self.owner.REVISION, "cases":cases}).encode()
            self.model.return_value = self.plan
            with self.assertRaises(ValueError):
                self.owner.perform(self.task, receipt_lab=True)
        self.assertEqual(self.model.call_count,4)
        for out in (b" "*12001, b'{"revision":"bad","cases":{}}', b'{"cases":{},"cases":{}}'):
            self.ssh.return_value.stdout = out
            with self.assertRaises(ValueError):
                self.owner.run_cases(self.plan,None)

    def test_reject_consistent_stale_fixture(self):
        old = {"commit": "204bc7d196498e47f98456a4f3f2e5211081c2a4",
               "fingerprint": "2715d40d806b7c6e770c135dd84787ea48be0122c35decd3610d0a50c0a8a086"}
        cases = {name: row | old for name, row in self.cases.items()}
        self.ssh.return_value.stdout = json.dumps({"revision": self.owner.REVISION, "cases": cases}).encode()
        with self.assertRaises(ValueError):
            self.owner.run_cases(self.plan, None)

    def test_repair_and_fresh_review(self):
        self.model.side_effect = [self.plan,"draft",self.revise,"fixed",self.approve]
        result = self.owner.perform(self.task, receipt_lab=True)
        self.ssh.assert_called_once()
        self.assertEqual(self.ssh.call_args.args[0],["tailscale","ssh","fleet@fleet-i5",
                         "python3 -IB /opt/factory-jobs/service/receipt_lab.py dependency cache runtime"])
        calls = self.model.call_args_list
        self.assertEqual([c.args[0] for c in calls],
                         [self.owner.MODELS[k] for k in ("astra","astra","opus","astra","opus")])
        self.assertIn("Address wrappers",calls[3].args[2])
        self.assertIn("fixed",calls[4].args[2])
        self.assertNotIn("Address wrappers",calls[4].args[2])
        for call in calls[1:]:
            self.assertIn("command_failed",call.args[2])
        self.assertIn("Awaiting owner approval",result["answer"])
        self.assertIn(self.fingerprint,result["answer"])
        self.assertIn("fixed",result["answer"])
        self.assertNotIn("Address wrappers",result["answer"])

    def test_review_never_silently_approves(self):
        self.model.side_effect = [self.plan,"draft",self.revise,"fix",self.revise]
        result = self.owner.perform(self.task, receipt_lab=True)
        self.assertEqual(self.model.call_count,5)
        self.assertIn("BLOCKED",result["answer"])
        for bad in ('yes','{"verdict":"approve","reason":""}',
                    '{"verdict":"revise","verdict":"approve","reason":"ok"}'):
            self.model.side_effect = [self.plan,"draft",bad]
            with self.assertRaises(ValueError):
                self.owner.perform(self.task, receipt_lab=True)


class SessionProgressTests(unittest.TestCase):
    def setUp(self):
        import owner_session as owner
        self.owner = owner
        self.console = self.enterContext(patch("builtins.print"))
        self.tty = self.enterContext(patch.object(sys.stdin, "isatty", return_value=False))
        self.input = self.enterContext(patch("builtins.input", return_value="RUN"))
        self.process = self.enterContext(patch.object(subprocess, "Popen"))
        self.link = self.process.return_value.__enter__.return_value
        self.link.stdout.readline.side_effect = ['{"brief":"private text"}', "saved"]

    def handle(self, task, progress):
        self.owner.confirm_run("Confirm", progress)
        return {"answer": "result"}

    def test_v2_status_messages_are_fixed_and_ordered(self):
        profile = "a" * 64
        self.assertEqual(self.owner.relay(self.handle, v2=True, profile=profile), 0)
        self.assertTrue(self.process.call_args.args[0][-1].endswith("--v2 " + profile))
        self.assertEqual([json.loads(call.args[0]) for call in self.link.stdin.write.call_args_list],
                         [{"state":"confirming"}, {"state":"running"}, {"answer":"result"}])

    def test_decline_sends_only_confirmation_phase(self):
        self.input.return_value = "stop"
        self.assertEqual(self.owner.relay(self.handle, v2=True), 3)
        self.link.stdin.write.assert_called_once_with('{"state":"confirming"}\n')

    def test_reject_profile_in_native_session(self):
        with self.assertRaises(ValueError):
            self.owner.perform({"profile": "a"*64, "goal": "Review"})
        self.input.assert_not_called()

    def test_unavailable_focus_marker_still_confirms_once(self):
        self.tty.return_value = True
        events = []
        with patch.object(sys, "platform", "darwin"), patch.object(Path, "mkdir", side_effect=PermissionError):
            self.owner.confirm_run("Confirm", events.append)
        self.input.assert_called_once_with("Confirm")
        self.assertEqual(events, ["confirming", "running"])

    def test_competing_marker_preserves_owner_and_input_error(self):
        self.tty.return_value = True
        events = []
        self.input.side_effect = OSError("input failed")
        with tempfile.TemporaryDirectory() as home, patch.object(self.owner, "HOME", Path(home)), \
                patch.object(sys, "platform", "darwin"), patch.object(os, "ttyname", return_value="/dev/ttys001"):
            marker = Path(home) / ".local/state/factory/pending"
            with self.owner.pending_terminal():
                original = marker.read_text()
                self.assertEqual(original, f"{os.getpid()} /dev/ttys001")
                with self.assertRaisesRegex(OSError, "input failed"):
                    self.owner.confirm_run("Confirm", events.append)
                self.assertEqual(marker.read_text(), original)
            self.assertEqual(marker.read_text(), "")
        self.input.assert_called_once_with("Confirm")
        self.assertEqual(events, ["confirming"])

    def test_focus_ignores_stale_terminal(self):
        with tempfile.TemporaryDirectory() as home, patch.object(self.owner, "HOME", Path(home)), \
                patch.object(sys, "platform", "darwin"), patch.object(subprocess, "run") as script:
            marker = Path(home) / ".local/state/factory/pending"
            marker.parent.mkdir(parents=True)
            marker.write_text("123 /dev/ttys001")
            self.assertEqual(self.owner.focus(), 1)
            script.assert_not_called()
            self.input.assert_not_called()


if __name__ == "__main__":
    unittest.main()
