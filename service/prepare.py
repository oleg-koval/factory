"""Prepare a private sparse Python snapshot. Never register or launch a task."""

import argparse
import ast
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sandbox


class TrackedPaths:
    """Check only the import candidates at this commit, including cached misses."""

    def __init__(self, commit):
        self.commit = commit
        self.cache = {}

    def __contains__(self, path):
        if path not in self.cache:
            entry = subprocess.check_output(
                [
                    "git",
                    "--literal-pathspecs",
                    "ls-tree",
                    "-z",
                    self.commit,
                    "--",
                    path,
                ],
                timeout=15,
            )
            if entry and not entry.startswith(
                (b"100644 blob ", b"100755 blob ", b"040000 tree ")
            ):
                raise ValueError("expected regular tracked module")
            self.cache[path] = entry.startswith((b"100644 blob ", b"100755 blob "))
        return self.cache[path]


def dependencies(path, source, tracked, roots, namespaces=None):
    """Resolve ordinary imports against committed modules without importing them."""
    parent = Path(path).parent

    def resolve(base, module):
        if not module:
            # A relative import can refer to an attribute defined by the package.
            init = base / "__init__.py"
            return init if str(init) in tracked else None
        stem = base.joinpath(*module.split("."))
        package = stem / "__init__.py"
        file = stem.with_suffix(".py")
        for choice in (package, file):
            if str(choice) in tracked:
                return choice
        return None

    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        direct = isinstance(node, ast.Import)
        level = 0 if direct else node.level
        if level > len(parent.parts):
            raise ValueError(f"relative import outside package in {path}")
        bases = (
            (parent.parents[level - 2] if level > 1 else parent,)
            if level
            else dict.fromkeys((parent, Path("."), *roots))
        )
        names = [name.name for name in node.names]
        modules = names if direct else [node.module or ""]
        for module in modules:
            top = module.split(".", 1)[0]
            standard = not level and top in sys.stdlib_module_names
            found = False
            for base in bases:
                match = resolve(base, module)
                if match is not None:
                    found = True
                    yield match
                elif standard and top != module:
                    shadow = resolve(base, top)
                    if shadow is not None:
                        yield shadow
                if not direct:
                    for name in names:
                        child = resolve(base, ".".join(filter(None, (module, name))))
                        if child is not None:
                            found = True
                            yield child
            if not found and not standard:
                message = f"unresolved local import in {path} line {node.lineno}"
                if not direct or namespaces is None:
                    raise ValueError(message)
                # Resolve namespace directories after collecting concrete modules.
                candidates = [base.joinpath(*module.split(".")) for base in bases]
                namespaces.append((candidates, message))


def prepare(args):
    spec = json.loads(sandbox.snapshot(args))
    commit = spec["commit"]
    tracked = TrackedPaths(commit)
    files = spec["files"]
    # Test suites sometimes add a source directory to sys.path. Only consider
    # directories already identified by the operator. Never evaluate path code.
    roots = sorted({Path(name).parent for name in files if name.endswith(".py")})
    namespaces = []
    todo = list(files)
    while todo:
        path = todo.pop()
        if not path.endswith(".py"):
            continue
        for module in dependencies(path, files[path], tracked, roots, namespaces):
            for name in [
                module,
                *(folder / "__init__.py" for folder in module.parents if folder.parts),
            ]:
                relative = str(name)
                if relative in tracked and relative not in files:
                    sandbox.safe_path(relative)
                    if len(files) >= 64:
                        raise ValueError("more than 64 snapshot files")
                    blob = commit + ":" + relative
                    size = int(
                        subprocess.check_output(
                            ["git", "cat-file", "-s", blob], timeout=15
                        )
                    )
                    if (
                        size + sum(len(text.encode()) for text in files.values())
                        > sandbox.MAX_BYTES
                    ):
                        raise ValueError("snapshot exceeds 512 KiB")
                    files[relative] = subprocess.check_output(
                        ["git", "cat-file", "blob", blob], timeout=15
                    ).decode()
                    todo.append(relative)
    directories = {
        parent
        for name in files
        if name.endswith(".py")
        for parent in Path(name).parents
    }
    for candidates, message in namespaces:
        if directories.isdisjoint(candidates):
            raise ValueError(message)
    # Check every discovered entry is regular and reject a moved base between reads.
    args.include = sorted(set(files) - {args.target, args.test})
    raw = sandbox.snapshot(args)
    if json.loads(raw) != spec:
        raise ValueError("source changed while preparing")
    key = hashlib.sha256(raw).hexdigest()
    args.out.mkdir(mode=0o700)
    (args.out / (key + ".json")).write_bytes(raw)
    print(f"{spec['repo']} @ {commit}, test revision {spec['test_commit']}")
    print(
        f"Edit {args.target} lines {args.first}-{args.last}. Test {args.test} {args.case}."
    )
    for path in sorted(files):
        print(f"  {path} ({len(files[path].encode())} bytes)")
    print(f"Review all {len(raw)} bytes before staging. No registration or execution.")
    print(
        "Limits: 64 files, 512 KiB. Check dynamic imports and data fixtures manually (--include)."
    )
    print(
        "After review stage only this file privately on i5, outside the installed profiles."
    )
    print(
        f"Run python3 -IB /opt/factory-jobs/implement/prepare.py --baseline STAGING/{key}.json"
    )
    print(key)


def baseline(path):
    if os.geteuid() == 0:
        raise ValueError("run the baseline as an unprivileged user")
    with path.open("rb") as stream:
        raw = stream.read(sandbox.MAX_BYTES + 1)
    key = hashlib.sha256(raw).hexdigest()
    if path.name != key + ".json" or len(raw) > sandbox.MAX_BYTES:
        raise ValueError("invalid snapshot")
    spec = json.loads(raw)
    sandbox.validate(spec)
    code, count = sandbox.check(spec, spec["files"][spec["target"]], attended=True)
    if code != 42:
        raise ValueError("expected named failure")
    print(
        f"Verified the named failure across {count} tests. No registration performed."
    )
    print(
        f"After operator approval, install {key}.json root-owned 0644 under /opt/factory-jobs/implement."
    )


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "--baseline":
            baseline(Path(sys.argv[2]))
        else:
            parser = argparse.ArgumentParser(description=__doc__)
            parser.add_argument("out", type=Path)
            sandbox.add_scope(parser)
            prepare(parser.parse_args())
    except (
        OSError,
        KeyError,
        TypeError,
        RecursionError,
        SyntaxError,
        ValueError,
        subprocess.SubprocessError,
    ) as error:
        if sys.argv[1:2] == ["--baseline"]:
            sys.exit(
                "Baseline unverified. Check digest, includes, sandbox and named failure. Do not register."
            )
        sys.exit(
            f"Preparation failed. Check tracked files and explicit includes. {str(error)!a}"
        )
