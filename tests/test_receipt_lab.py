"""Offline checks for the pinned receipt sandbox and its evidence contract."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service"))
import receipt_lab as lab


def evidence(case):
    commit = "6151d57aa595a9fc64f1201459c1e4ccde61d45a"
    failed = case != "cache"
    return {
        "commit": commit,
        "fingerprint": hashlib.sha256((commit + "\n").encode()).hexdigest(),
        "run_exit": 0, "before": "current", "after_change": "current",
        "recheck_exit": int(failed), "after_recheck": "command_failed" if failed else "current",
    }


class ReceiptLabTest(unittest.TestCase):
    def test_only_named_cases(self):
        with patch.object(lab, "stage") as stage:
            for names in ([], ["runtime", "runtime"], ["cache", "other"], ["--help"], ["../cache"]):
                with self.assertRaises(ValueError):
                    lab.experiment(names)
            stage.assert_not_called()

    def test_pinned_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "control").mkdir()
            (root / "out").mkdir()
            fake = {}
            for name in lab.BLOBS:
                (root / name).write_bytes(name.encode())
                (root / name).chmod(0o444)
                fake[name] = hashlib.sha256(name.encode()).hexdigest()
            real = Path.lstat

            def owned(path):
                fields = list(real(path))
                fields[4] = 0  # Only synthetic fixtures simulate root ownership.
                return os.stat_result(fields)

            with patch.object(lab, "ROOT", root), patch.object(Path, "lstat", owned):
                with self.assertRaises(ValueError):
                    lab.stage(root / "out")
                with patch.object(lab, "BLOBS", fake):
                    lab.stage(root / "out")
                    self.assertEqual((root / "out/git-receipt").read_bytes(), b"git-receipt")
                    (root / "git-receipt").chmod(0o644)
                    with self.assertRaises(ValueError):
                        lab.stage(root / "out")
                    (root / "git-receipt").unlink()
                    (root / "git-receipt").symlink_to(root / "out/git-receipt")
                    with self.assertRaises(ValueError):
                        lab.stage(root / "out")

    def test_isolation_and_results(self):
        def run(cmd, **kwargs):
            self.assertEqual(cmd[0], "/opt/factory-tools/bin/bwrap")
            self.assertEqual(kwargs["env"], {})
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            self.assertLessEqual(kwargs["timeout"], 30)
            for flag in ("--unshare-all", "--disable-userns", "--clearenv", "--die-with-parent",
                         "--remount-ro", "--tmpfs", "--cap-drop"):
                self.assertIn(flag, cmd)
            self.assertNotIn("--bind", cmd)
            self.assertNotIn("--share-net", cmd)
            self.assertEqual(cmd[-2], lab.HARNESS)
            return subprocess.CompletedProcess(cmd, 0, json.dumps(evidence(cmd[-1])).encode())

        with patch.object(lab, "stage"), patch.object(subprocess, "run", side_effect=run):
            report = lab.experiment(lab.CASES)
        self.assertEqual(report["cases"], {key: evidence(key) for key in lab.CASES})
        self.assertEqual(report["revision"], "3ee3692ede76d9dad53951b6bafcb123034ab54f")
        self.assertLess(len(json.dumps(report)), 12000)

    def test_reject_inconsistent_or_unexpected_output(self):
        for bad in ({"after_change": "stale"}, {"fingerprint":"f"*64}, {"recheck_exit":0},
                    {"after_recheck":"passed"}, {"untrusted":"extra"}):
            result = subprocess.CompletedProcess([], 0, json.dumps(evidence("runtime") | bad).encode())
            with patch.object(subprocess, "run", return_value=result), self.assertRaises(ValueError):
                lab.run_case("/fixture", "runtime")


if __name__ == "__main__":
    unittest.main()
