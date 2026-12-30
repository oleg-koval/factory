import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "service"))
import jobs
import sandbox

SOURCE = "def answer():\n    return 0\n"
TEST = """import os, socket, unittest, runpy
from pathlib import Path

class Check(unittest.TestCase):
    def test_isolation(self):
        for name in ('/run/factory-jobs.sock', '/etc/factory-jobs', '/var/lib/factory-jobs',
                     '/opt/factory-tools', '/proc', '/host-secret'):
            self.assertFalse(Path(name).exists())
        self.assertNotIn('FACTORY_TEST_SECRET', os.environ)
        with self.assertRaises(OSError):
            Path('case.py').write_text('overwritten')
        self.assertEqual(socket.if_nameindex(), [(1, 'lo')])
        self.assertFalse(Path('/tmp/previous').exists())
        Path('/tmp/previous').touch()

    def test_answer(self):
        self.assertEqual(runpy.run_path('src/value.py')['answer'](), 42)
"""


class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(self.home))
        self.q = jobs.Queue(self.home)
        self.addCleanup(self.q.lock.close)
        self.addCleanup(self.q.db.close)
        self.policy = self.home / "policy.json"
        self.enterContext(patch.object(sandbox, "POLICY", self.policy))
        self.enterContext(patch.object(sandbox, "BWRAP", Path(sys.executable)))
        self.spec = {
            "action": "implement",
            "runner": sandbox.RUNNER,
            "repo": "owner/demo",
            "commit": "a" * 40,
            "test_commit": "b" * 40,
            "files": {"src/value.py": SOURCE, "case.py": TEST},
            "test": "case.py",
            "case": "Check.test_answer",
            "target": "src/value.py",
            "first": 2,
            "last": 2,
            "brief": "Return the answer.",
        }
        raw = json.dumps(self.spec, sort_keys=True).encode()
        self.key = hashlib.sha256(raw).hexdigest()
        self.manifest = self.home / (self.key + ".json")
        self.manifest.write_bytes(raw)
        self.enterContext(patch.object(jobs, "approval", return_value=self.manifest))
        self.request = {"op": "submit", "id": self.key, "task": "implement"}
        self.allowed = {"owner/demo": {"case.py": [self.key]}}
        self.policy.write_text(json.dumps(self.allowed))

    @unittest.skipUnless(os.environ.get("FACTORY_SANDBOX_TEST") == "1", "requires Linux Bubblewrap")
    def test_linux_isolation_and_real_suite(self):
        with (
            patch.object(sandbox, "BWRAP", Path("/opt/factory-tools/bin/bwrap")),
            patch.dict(os.environ, FACTORY_TEST_SECRET="unavailable"),
        ):
            self.assertEqual(sandbox.check(self.spec, SOURCE), 42)
            fixed = SOURCE.replace("return 0", "return 42")
            self.assertEqual(sandbox.check(self.spec, fixed), 43)
            self.assertNotEqual(sandbox.check(self.spec | {"case": "Check.test_other"}, fixed), 43)
            self.assertNotEqual(sandbox.check(self.spec, "invalid syntax"), 42)
            self.assertNotEqual(sandbox.check(self.spec, "raise SystemExit(43)"), 43)
            with patch.object(sandbox, "propose", return_value="return 42"):
                self.assertEqual(jobs.execute(self.key, "implement"), "succeeded")

    def test_console_requires_both_approvals_and_pins_the_selection(self):
        catalog = self.home / "console.json"
        self.enterContext(patch.object(sandbox, "CONSOLE", catalog))
        options = {"op": "sandboxes"}
        self.assertEqual(self.q.request(options), {"profiles": []})
        catalog.write_text(json.dumps({self.key: "Repair the limit"}))
        (item,) = self.q.request(options)["profiles"]
        self.assertEqual(item["test"], "case.py")
        for private in (self.key, SOURCE, self.spec["brief"]):
            self.assertNotIn(json.dumps(private)[1:-1], json.dumps(item))
        submit = {"op": "sandbox-start", "token": item["token"]}
        for invalid in (submit | {"id": self.key}, submit | {"token": self.key}, options | {"path": "other"}):
            with self.assertRaises(ValueError):
                self.q.request(invalid)
        catalog.write_text(json.dumps({self.key: "Different description"}))
        with self.assertRaises(ValueError):
            self.q.request(submit)
        catalog.write_text(json.dumps({self.key: "Repair the limit"}))
        self.policy.unlink()
        self.assertEqual(self.q.request(options), {"profiles": []})
        with self.assertRaises(ValueError):
            self.q.request(submit)
        self.policy.write_text(json.dumps(self.allowed))
        response = self.q.request(submit)
        self.assertEqual(response, {"kind": "sandbox", "number": 1, "state": "queued"})
        self.assertEqual(self.q.request(submit), response)
        self.assertEqual(self.q.request(options), {"profiles": []})
        self.assertEqual(self.q.request({"op": "health"})["counts"], {"queued": 1})

    def test_console_private_diff(self):
        catalog = self.home / "console.json"
        self.enterContext(patch.object(sandbox, "CONSOLE", catalog))
        catalog.write_text(json.dumps({self.key: "Repair the limit"}))
        self.q.request(self.request)
        folder = self.home / "work" / self.key
        folder.mkdir(parents=True)
        path = folder / "candidate.patch"
        patch_text = "--- a/src/value.py\n+++ b/src/value.py\n@@ -1 +1 @@\n-0\n+42\n"
        path.write_text(patch_text)
        request = {"op": "sandbox-diff", "number": 1}
        with self.assertRaises(ValueError):
            self.q.request(request)
        self.q.take()
        with self.q.db:
            self.q.transition(self.key, "succeeded")
        self.policy.unlink()
        self.assertEqual(self.q.request(request)["patch"], patch_text)
        for bad in (True, 2, -1, "1"):
            with self.assertRaises(ValueError):
                self.q.request(request | {"number": bad})
        for invalid in (patch_text.replace("value.py", "other.py"), patch_text + "x" * 32768):
            path.write_text(invalid)
            with self.assertRaises(ValueError):
                self.q.request(request)
        path.unlink()
        path.symlink_to(self.manifest)
        with self.assertRaises(ValueError):
            self.q.request(request)
        path.unlink()
        path.write_text(patch_text)
        catalog.unlink()
        with self.assertRaises(ValueError):
            self.q.request(request)

    def test_policy_and_digest(self):
        self.policy.unlink()
        with self.assertRaises(ValueError):
            self.q.request(self.request)
        for policy in (
            {"other/repo": self.allowed["owner/demo"]},
            {"owner/demo": {"other.py": [self.key]}},
            {"owner/demo": {"case.py": ["0" * 64]}},
        ):
            self.policy.write_text(json.dumps(policy))
            with self.assertRaises(ValueError):
                self.q.request(self.request)
        self.policy.write_text(json.dumps(self.allowed))
        with patch.object(sandbox, "BWRAP", self.home / "missing"), self.assertRaises(ValueError):
            self.q.request(self.request)
        with patch.object(jobs, "model_configured", side_effect=AssertionError):
            self.assertEqual(self.q.request(self.request)["state"], "queued")
            self.assertEqual(self.q.request(self.request)["state"], "queued")
        self.assertEqual(self.q.request({"op": "health"})["counts"], {"queued": 1})
        self.assertEqual(self.q.take(), (self.key, "implement"))
        with patch("sandbox.check", side_effect=AssertionError):
            self.policy.unlink()
            self.assertEqual(jobs.execute(self.key, "implement"), "blocked")
            self.policy.write_text(json.dumps(self.allowed))
            self.manifest.write_bytes(self.manifest.read_bytes() + b" ")
            self.assertEqual(jobs.execute(self.key, "implement"), "blocked")

    def test_invalid_scope(self):
        for change in (
            {"target": "case.py"},
            {"first": True},
            {"last": 3},
            {"first": 0},
            {"command": "ls"},
            {"runner": "other"},
            {"case": "test;anything"},
            {"files": self.spec["files"] | {"../x": "bad"}},
            {"test": "/etc/passwd"},
        ):
            with self.assertRaises(ValueError):
                sandbox.validate(self.spec | change)
        with self.assertRaises(ValueError):
            sandbox.authorize(self.spec | {"brief": "other task"}, self.key)

    def test_only_expected_red_then_green_can_produce_patch(self):
        for codes, outcome in (
            ([43], "failed"),
            ([1], "failed"),
            ([42, 42], "failed"),
            ([42, 0], "failed"),
            ([42, subprocess.TimeoutExpired("test", 30)], "timeout"),
            ([42, 43], "succeeded"),
        ):
            with (
                patch("sandbox.check", side_effect=codes),
                patch("sandbox.propose", return_value="return 42") as pi,
            ):
                self.assertEqual(jobs.execute(self.key, "implement"), outcome)
                self.assertEqual(pi.called, len(codes) == 2)
                result = self.home / "work" / self.key / "candidate.patch"
                self.assertEqual(result.exists(), outcome == "succeeded")
        self.assertIn("-    return 0\n+    return 42\n", result.read_text())

    def test_revocation_before_output(self):
        def revoke_on_green(spec, source):
            if source == SOURCE:
                return 42
            self.policy.unlink()
            return 43

        with (
            patch("sandbox.check", side_effect=revoke_on_green),
            patch("sandbox.propose", return_value="return 42"),
        ):
            self.assertEqual(jobs.execute(self.key, "implement"), "blocked")
            self.assertFalse(Path("work").exists())

    def test_pack_reads_commit_and_rejects_symlink(self):
        def git(*args):
            subprocess.run(["git", *args], check=True, stdout=subprocess.DEVNULL)

        git("init", "-q")
        git("remote", "add", "origin", "git@github.com:owner/demo.git")
        Path("value.py").write_text(SOURCE)
        Path("case.py").write_text(TEST)
        Path("linked.py").symlink_to("case.py")
        git("add", "value.py", "case.py", "linked.py")
        git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "test: fixture")
        Path("value.py").write_text("dirty")
        cmd = [
            sys.executable,
            ROOT / "service/sandbox.py",
            "out",
            "--target",
            "value.py",
            "--first",
            "2",
            "--last",
            "2",
            "--brief",
            "fix",
            "--case",
            "Check.test_answer",
            "--test",
        ]
        key = subprocess.check_output([*cmd, "case.py"], text=True).strip()
        spec = json.loads((Path("out") / (key + ".json")).read_text())
        self.assertEqual(spec["files"]["value.py"], SOURCE)
        self.assertEqual(spec["repo"], "owner/demo")
        cmd[2] = "other"
        self.assertNotEqual(
            subprocess.run([*cmd, "linked.py"], check=False, capture_output=True).returncode, 0
        )
        self.assertFalse(Path("other").exists())


if __name__ == "__main__":
    unittest.main()
