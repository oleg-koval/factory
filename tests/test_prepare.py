import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service"))
import prepare


class PreparationTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(patch("builtins.print"))
        self.git("init", "-q", "--template=")
        self.git("remote", "add", "origin", "https://github.com/example/demo.git")
        Path("src/lib").mkdir(parents=True)
        Path("src/value.py").write_text("import helper\n")
        Path("src/helper.py").write_text("import value\nfrom lib import worker\n")
        Path("src/lib/worker.py").write_text("from . import sibling\n")
        Path("src/lib/sibling.py").write_text("import os\n")
        Path("src/lib/__init__.py").write_text("raise RuntimeError('never import')\n")
        Path("case.py").write_text("import value\n")
        Path("data.txt").write_text("fixture")
        self.commit()
        self.args = prepare.argparse.Namespace(
            out=Path("out"),
            target="src/value.py",
            test="case.py",
            first=1,
            last=1,
            brief="Check output",
            case="Example.test_output",
            test_commit=None,
            include=["data.txt"],
        )

    def git(self, *args):
        return subprocess.check_output(["git", *args]).decode().strip()

    def commit(self):
        self.git("add", ".")
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=t@example.invalid",
            "commit",
            "-qm",
            "test: fixture",
        )

    def snapshot(self):
        prepare.prepare(self.args)
        (manifest,) = self.args.out.iterdir()
        self.assertEqual(
            hashlib.sha256(manifest.read_bytes()).hexdigest(), manifest.stem
        )
        return manifest

    def test_discovers_pinned_imports_without_execution_or_registration(self):
        Path("src/helper.py").write_text("dirty")
        with patch.object(prepare.sandbox, "check") as check:
            files = json.loads(self.snapshot().read_bytes())["files"]
            check.assert_not_called()
        self.assertEqual(set(files), set(self.git("ls-files").splitlines()))
        self.assertNotIn("dirty", files["src/helper.py"])

    def test_searches_local_modules_before_stdlib_fallback(self):
        Path("src/json.py").write_text("VALUE = 1\n")
        Path("src/value.py").write_text("import json, sys\n")
        self.commit()
        self.assertIn("src/json.py", json.loads(self.snapshot().read_bytes())["files"])

    def test_only_queries_and_caches_candidate_paths(self):
        Path("case.py").write_text("import helper, value\n")
        self.commit()
        with patch("subprocess.check_output", wraps=subprocess.check_output) as git:
            self.snapshot()
        lookups = [
            call.args[0] for call in git.call_args_list if "ls-tree" in call.args[0]
        ]
        self.assertTrue(lookups)
        for cmd in lookups:
            self.assertNotIn("-r", cmd)
            self.assertEqual(cmd[-2], "--")
        self.assertEqual(sum(cmd[-1] == "src/helper/__init__.py" for cmd in lookups), 1)

    def test_bare_namespace_requires_an_included_module(self):
        Path("pkg").mkdir()
        Path("pkg/item.py").write_text("VALUE = 1\n")
        Path("pkg/unrelated.py").write_text("other = 2\n")
        Path("case.py").write_text("import pkg\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "unresolved"):
            prepare.prepare(self.args)
        Path("case.py").write_text("import pkg\nfrom pkg.item import VALUE\n")
        self.commit()
        files = json.loads(self.snapshot().read_bytes())["files"]
        self.assertIn("pkg/item.py", files)
        self.assertNotIn("pkg/unrelated.py", files)

    def test_relative_import_of_package_attribute(self):
        imports = prepare.dependencies(
            "pkg/worker.py", "from . import VALUE", {"pkg/__init__.py"}, []
        )
        self.assertEqual(list(imports), [Path("pkg/__init__.py")])
        with self.assertRaisesRegex(ValueError, "unresolved"):
            list(
                prepare.dependencies(
                    "pkg/worker.py", "from . import VALUE", {"pkg.py"}, []
                )
            )

    def test_missing_and_symlink_dependencies_fail_closed(self):
        Path("src/value.py").write_text("import missing_local\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "unresolved"):
            prepare.prepare(self.args)
        Path("src/missing_local.py").symlink_to("helper.py")
        self.commit()
        with self.assertRaises(ValueError):
            prepare.prepare(self.args)
        self.assertFalse(self.args.out.exists())

    def test_baseline_requires_pinned_named_failure_and_unprivileged_user(self):
        path = self.snapshot()
        with patch.object(prepare.sandbox, "check") as check:
            with patch("os.geteuid", return_value=0), self.assertRaises(ValueError):
                prepare.baseline(path)
            check.assert_not_called()
            with patch("os.geteuid", return_value=123):
                check.return_value = (43, 4)
                with self.assertRaises(ValueError):
                    prepare.baseline(path)
                check.return_value = (42, 4)
                prepare.baseline(path)
                self.assertEqual(check.call_args.kwargs, {"attended": True})
                path.write_bytes(path.read_bytes() + b" ")
                with self.assertRaises(ValueError):
                    prepare.baseline(path)
                self.assertEqual(check.call_count, 2)


if __name__ == "__main__":
    unittest.main()
