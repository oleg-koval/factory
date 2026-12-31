import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "service/agent.py"


class AgentTest(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.log = tmp / "log"
        stub = tmp / "tailscale"
        stub.write_text("""#!/bin/sh
echo "$*" >> "$LOG"
echo "$RESULT"
exit "$RC"
""")
        stub.chmod(0o700)

    def invoke(self, *args, host="runner@worker", result="{}", rc="0"):
        env = dict(
            os.environ, PATH=str(self.log.parent), FACTORY_HOST=host, LOG=str(self.log), RESULT=result, RC=rc
        )
        return subprocess.run(
            [sys.executable, SCRIPT, *args], env=env, text=True, check=False, capture_output=True, timeout=5
        )

    def test_submit_and_reconcile(self):
        key = "a" * 64
        result = json.dumps({"id": key, "state": "queued", "task": "inspect"})
        for command in [["submit", key, "inspect"], ["get", key]]:
            reply = self.invoke(*command, result=result)
            self.assertEqual(reply.returncode, 0, reply.stderr)
            self.assertEqual(json.loads(reply.stdout)["id"], key)
        self.assertEqual(
            self.log.read_text().splitlines(),
            [
                "ssh runner@worker python3 -I /opt/factory-jobs/service/client.py " + cmd
                for cmd in [f"submit {key} inspect", f"get {key}"]
            ],
        )
        self.assertEqual(self.invoke("health", result='{"limit":1,"counts":{}}').returncode, 0)

    def test_server_decides_legacy_check_replay(self):
        for task, key in [("proof", "a" * 64), ("preflight", "0" * 64)]:
            job = {"id": key, "state": "succeeded", "task": task}
            reply = self.invoke("submit", key, task, result=json.dumps(job))
            self.assertEqual(reply.returncode, 0, reply.stderr)
            self.assertEqual(json.loads(reply.stdout), job)
        rejected = self.invoke("submit", "b" * 64, "proof", result='{"error":"reserved"}', rc="1")
        self.assertEqual(rejected.returncode, 1)
        self.assertEqual(len(self.log.read_text().splitlines()), 3)

    def test_untrusted_arguments_never_connect(self):
        for command in [
            ["submit", "id;ls", "proof"],
            ["get", "x\ny"],
            ["get", "-id"],
            ["submit", "id", "shell"],
            ["health", "id"],
            ["submit", "abc", "implement"],
            ["submit", "id"],
            ["submit", "id", "--"],
            ["get"],
        ]:
            self.assertEqual(self.invoke(*command).returncode, 2)
        for host in ["", "-oProxyCommand=ls", "user@host;ls", "a@b@c", "user@host\n"]:
            self.assertEqual(self.invoke("health", host=host).returncode, 2)
        self.assertFalse(self.log.exists())

    def test_failure_does_not_repeat_or_echo_garbage(self):
        for result, rc in [
            ("malformed", "0"),
            ('{"id":"other","state":"queued","task":"proof"}', "0"),
            ('{"error":"unavailable"}', "1"),
            ("malformed", "255"),
        ]:
            reply = self.invoke("submit", "job", "proof", result=result, rc=rc)
            self.assertEqual(reply.returncode, 1)
            self.assertNotIn("malformed", reply.stdout + reply.stderr)
        self.assertEqual(len(self.log.read_text().splitlines()), 4)

    def test_timeout_once(self):
        sys.path.insert(0, str(SCRIPT.parent))
        import agent

        with patch.object(
            agent.subprocess, "run", side_effect=subprocess.TimeoutExpired("tailscale", 30)
        ) as run:
            with self.assertRaises(SystemExit):
                agent.request("runner@worker", ["get", "job"])
            run.assert_called_once()
            self.assertLessEqual(run.call_args.kwargs["timeout"], 30)
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)


if __name__ == "__main__":
    unittest.main()
