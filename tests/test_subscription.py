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


if __name__ == "__main__":
    unittest.main()
