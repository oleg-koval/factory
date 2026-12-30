import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service"))
import learning


class LearningTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.home / "jobs.sqlite"
        self.conn = sqlite3.connect(self.db)
        self.addCleanup(self.conn.close)
        self.conn.execute("CREATE TABLE jobs(id TEXT PRIMARY KEY, task TEXT, state TEXT)")
        self.case = {
            "cause": "wrong-route",
            "input": {"risk": "high"},
            "expected": {"review": True},
            "mechanism": "Uppercase risk ignored",
            "prevention": "Normalize before routing",
            "path": "route.py",
            "test_id": "test_uppercase",
            "owner": "operator",
        }
        self.first = self.run_dir("one")

    def run_dir(self, slug, task="implement", state="failed", cohort="live", cause="wrong-route"):
        raw = json.dumps({"action": task, "state": {"slug": slug}}).encode()
        key = hashlib.sha256(raw).hexdigest()
        (self.home / (key + ".json")).write_bytes(raw)
        with self.conn:
            self.conn.execute("INSERT INTO jobs VALUES(?,?,?)", (key, task, state))
        run = self.home / slug
        run.mkdir()
        (run / "receipts.md").write_text(
            (
                f"| now | 6 | reviewer | check | - | - | cause={cause}; occurrence=1; evidence=job:{key}; cohort={cohort} |\n"
            )
            * 2
        )
        return run

    def draft(self, *others):
        return learning.propose(self.case, [self.first, *others], self.db, self.home)

    def test_repeated_runs_generate_fixture_not_permission_to_publish(self):
        second = self.run_dir("two")
        draft = self.draft(second, self.first)
        self.assertEqual(draft["sources"], ["one:1", "two:1"])
        self.assertEqual(draft["status"], "needs-review")
        self.assertEqual(draft["lesson"]["prevention"], self.case["prevention"])
        self.assertNotIn("job:", json.dumps(draft))
        for result in [{"review": False}, {"review": 1}]:
            self.assertFalse(learning.matches(draft, {"input": self.case["input"], "actual": result}))
        self.assertFalse(learning.matches(draft, {"input": {}, "actual": {"review": True}}))
        self.assertTrue(learning.matches(draft, {"input": self.case["input"], "actual": {"review": True}}))

    def test_sandbox_jobs_have_no_milestone_receipt(self):
        raw = json.dumps({"action": "implement", "runner": "local-sandbox-v1"}).encode()
        key = hashlib.sha256(raw).hexdigest()
        (self.home / (key + ".json")).write_bytes(raw)
        with self.conn:
            self.conn.execute("INSERT INTO jobs VALUES (?, 'implement', 'failed')", (key,))
        fields = {"cohort": "live", "evidence": "job:" + key}
        self.assertFalse(learning.verified(self.conn, self.home, self.first, fields))

    def test_smoke_before_live_does_not_hide_recurrence(self):
        second = self.run_dir("two")
        receipt = second / "receipts.md"
        receipt.write_text(receipt.read_text().replace("cohort=live", "cohort=smoke", 1))
        self.assertEqual(self.draft(second)["sources"], ["one:1", "two:2"])

    def test_duplicate_smoke_unrelated_or_unverified_jobs_do_not_count(self):
        for other in [
            self.first,
            self.run_dir("two", task="inspect"),
            self.run_dir("three", cohort="smoke"),
            self.run_dir("four", cause="different"),
            self.run_dir("five", state="interrupted"),
            self.run_dir("six", state="succeeded"),
        ]:
            with self.assertRaisesRegex(ValueError, "two"):
                self.draft(other)

    def test_copied_receipts_and_changed_approval_are_rejected(self):
        second = self.run_dir("two")
        second_receipt = second / "receipts.md"
        original = second_receipt.read_text()
        second_receipt.write_text((self.first / "receipts.md").read_text())
        with self.assertRaisesRegex(ValueError, "two"):
            self.draft(second)
        second_receipt.write_text(original)
        for approval in self.home.glob("*.json"):
            approval.write_bytes(approval.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "two"):
            self.draft(second)


if __name__ == "__main__":
    unittest.main()
