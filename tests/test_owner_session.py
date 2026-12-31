import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service"))
import owner_session as owner


class RelayTest(unittest.TestCase):
    def setUp(self):
        self.task = {"goal": "Plan", "project": "a/b", "brief": "private brief",
                     "review": True, "effort": "high", "model": "astra"}
        self.ssh = self.enterContext(patch.object(owner.subprocess, "Popen"))
        self.link = self.ssh.return_value.__enter__.return_value
        self.link.stdout.readline.side_effect = [json.dumps(self.task), "saved\n"]
        self.terminal = self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        self.confirm = self.enterContext(patch("builtins.input", return_value="RUN"))
        self.model = self.enterContext(patch.object(owner, "invoke"))

    def assert_no_result(self):
        self.ssh.assert_called_once()
        self.link.stdin.write.assert_not_called()
        self.link.stdin.flush.assert_not_called()
        self.link.stdin.close.assert_called_once()
        self.assertNotIn("Saved.", self.terminal.getvalue())

    def test_explicit_decline_does_not_invoke_or_send_result(self):
        self.confirm.return_value = "STOP"
        self.assertEqual(owner.relay(owner.perform), 3)
        self.model.assert_not_called()
        self.assert_no_result()
        self.assertIn("Declined", self.terminal.getvalue())
        self.assert_eof_before_wait()
        self.link.kill.assert_not_called()

    def assert_eof_before_wait(self):
        self.assertTrue(self.ssh.call_args.kwargs.get("start_new_session"))
        self.assertLess(self.link.mock_calls.index(call.stdin.close()),
                        self.link.mock_calls.index(call.wait(timeout=2)))

    def test_interrupt_waiting_for_request_kills_unresponsive_transport_after_eof(self):
        self.link.stdout.readline.side_effect = KeyboardInterrupt
        self.link.wait.side_effect = subprocess.TimeoutExpired("ssh", 2)
        self.assertEqual(owner.relay(owner.perform), 130)
        self.confirm.assert_not_called()
        self.model.assert_not_called()
        self.assert_no_result()
        self.assert_eof_before_wait()
        self.link.kill.assert_called_once()
        self.assertLess(self.link.mock_calls.index(call.wait(timeout=2)),
                        self.link.mock_calls.index(call.kill()))

    def test_interrupt_during_review_drops_first_answer_and_does_not_retry(self):
        self.model.side_effect = ["private partial response", KeyboardInterrupt]
        self.assertEqual(owner.relay(owner.perform), 130)
        self.assertEqual(self.model.call_count, 2)
        self.assert_no_result()
        self.assert_eof_before_wait()
        self.link.kill.assert_not_called()
        terminal = self.terminal.getvalue()
        self.assertNotIn("private partial response", terminal)
        self.assertIn("No result sent", terminal)
        self.assertIn("No fallback or automatic retry", terminal)

    def test_interrupt_after_handoff_does_not_claim_result_absent(self):
        self.model.side_effect = ["proposal", "review"]
        self.link.stdout.readline.side_effect = [json.dumps(self.task), KeyboardInterrupt]
        self.assertEqual(owner.relay(owner.perform), 130)
        self.link.stdin.write.assert_called_once()
        self.link.stdin.close.assert_called_once()
        self.ssh.assert_called_once()
        self.assertLess(self.link.mock_calls.index(call.kill()),
                        self.link.mock_calls.index(call.stdin.close()))
        self.assertEqual(self.model.call_count, 2)
        self.assertIn("Result save unconfirmed", self.terminal.getvalue())
        self.assertNotIn("No result sent", self.terminal.getvalue())


if __name__ == "__main__":
    unittest.main()
