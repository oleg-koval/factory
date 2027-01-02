"""Recover a registered milestone ID locally without exposing the plan or submitting work."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path


def lookup(directory, slug, head, task):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", slug) or not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("provide the milestone slug and full Git commit")
    match = None
    for path in directory.iterdir():
        if not re.fullmatch(r"[0-9a-f]{64}\.json", path.name) or path.is_symlink():
            continue
        try:
            content = path.read_bytes()
            spec = json.loads(content)
        except OSError as error:
            # An unreadable manifest could hide a second valid approval.
            raise ValueError(f"unreadable registry entry {path.name}") from error
        except (ValueError, RecursionError):
            print(f"Skipping malformed registry entry {path.name}", file=sys.stderr)
            continue
        if not isinstance(spec, dict) or "runner" in spec or spec.get("action") != task or spec.get("head") != head:
            continue
        state = spec.get("state")
        if not isinstance(state, dict) or state.get("slug") != slug:
            continue
        if hashlib.sha256(content).hexdigest() != path.stem:
            raise ValueError("registered approval mismatch")
        if match is not None:
            raise ValueError("multiple approvals match, use the original reviewed ID")
        match = path, spec.get("bundle_sha256")
    if match is None:
        raise ValueError("no matching registered milestone")
    path, expected = match
    bundle = path.with_suffix(".bundle")
    if bundle.is_symlink() or not bundle.is_file():
        raise ValueError("missing or redirected bundle")
    with bundle.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("registered bundle mismatch")
    return path.stem


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slug")
    parser.add_argument("head")
    parser.add_argument("task", choices=("inspect", "implement"))
    args = parser.parse_args()
    try:
        print(lookup(Path("/etc/factory-jobs"), args.slug, args.head, args.task))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Approval lookup failed: {error}\n")
