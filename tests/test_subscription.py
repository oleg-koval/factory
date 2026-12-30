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


if __name__ == "__main__":
    unittest.main()
