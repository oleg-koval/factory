"""Review a GitHub issue and register one private repair. Never enqueue a job."""

import argparse
import copy
import fcntl
import grp
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# The privileged receiver runs with -I and only imports from its installed directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sandbox

ISSUE = re.compile(r"https://github\.com/([A-Za-z0-9_-]+/[A-Za-z0-9_][A-Za-z0-9_.-]*)/issues/([1-9][0-9]{0,17})")


def lookup(url, repo):
    match = ISSUE.fullmatch(url)
    if not match or match[1] != repo:
        raise ValueError("use an issue URL from the checkout's exact GitHub repository")
    item = json.loads(subprocess.check_output(
        ["gh", "api", "--hostname", "github.com", f"repos/{repo}/issues/{match[2]}"],
        timeout=30,
    ))
    if item["html_url"] != url or item["state"] != "open" or "pull_request" in item:
        raise ValueError("expected an open issue in the selected repository")
    return item["id"], item["updated_at"], item["title"], item.get("body") or ""


def review(args):
    args = copy.copy(args)
    args.brief = args.brief.strip()
    if not args.brief:
        raise ValueError("provide a reviewed brief")
    args.brief += "\nIssue: " + args.url
    raw = sandbox.snapshot(args)
    spec = json.loads(raw)
    repo = spec["repo"]
    issue = lookup(args.url, repo)
    key = hashlib.sha256(raw).hexdigest()
    label = re.sub(r"[^A-Za-z0-9 .,?!'():_-]+", " ", issue[2]).strip()
    title = ("Issue " + args.url.rsplit("/", 1)[1] + ": " + label)[:140].rstrip()
    print("GitHub issue (untrusted, for review only)", ascii(issue[2]), ascii(issue[3]))
    print("Destination", ascii(args.host), "Console title", title)
    print("Review all files, editable lines, test and brief:")
    files = spec.pop("files")
    print(json.dumps(spec, indent=2, ensure_ascii=True))
    for name, content in files.items():
        print(name)
        for number, line in enumerate(content.split("\n"), 1):
            editable = name == spec["target"] and spec["first"] <= number <= spec["last"]
            print(">" if editable else " ", number, ascii(line))
    print("SHA-256", key, flush=True)
    if not args.register:
        return
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*@[a-zA-Z0-9][a-zA-Z0-9.-]*", args.host):
        raise ValueError("set FACTORY_HOST to user@machine")
    expected = f"{repo} {spec['test']} {key[:12]}"
    if input(f"To approve on {args.host}, type {expected}\n> ") != expected:
        raise ValueError("approval cancelled")
    if lookup(args.url, repo) != issue:
        raise ValueError("issue changed during review")
    subprocess.run(
        ["tailscale", "ssh", args.host,
         "sudo -n /usr/bin/python3 -I /opt/factory-jobs/service/register_issue.py --receive"],
        input=title.encode() + b"\n" + key.encode() + b"\n" + raw, check=True, timeout=45,
    )
    print("Registered. Open New task > Sandbox repair to start separately.")


def replace(path, raw):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(raw)
            tmp.flush()
            os.fchown(tmp.fileno(), 0, grp.getgrnam("factory-jobs").gr_gid)
            os.fchmod(tmp.fileno(), 0o640)
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def receive(stream):
    title = stream.readline(142).decode().removesuffix("\n")
    key = stream.readline(66).decode().removesuffix("\n")
    raw = stream.read(sandbox.MAX_BYTES + 1)
    if len(raw) > sandbox.MAX_BYTES or hashlib.sha256(raw).hexdigest() != key:
        raise ValueError("unexpected snapshot")
    spec = json.loads(raw)
    sandbox.validate(spec)
    if raw != json.dumps(spec, sort_keys=True).encode():
        raise ValueError("noncanonical snapshot")
    match = ISSUE.fullmatch(spec["brief"].split("\n")[-1].removeprefix("Issue: "))
    if not match or match[1] != spec["repo"] or not title.startswith(f"Issue {match[2]}:"):
        raise ValueError("issue mismatch")
    directory = sandbox.POLICY.parent
    with (directory / ".registration.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        entries = sandbox.listings()
        if entries.get(key, title) != title:
            raise ValueError("existing console entry differs")
        entries[key] = title
        sandbox.validate_catalog(entries)
        try:
            policy = json.loads(sandbox.POLICY.read_bytes())
        except FileNotFoundError:
            policy = {}
        if not isinstance(policy, dict) or not isinstance(policy.get(spec["repo"], {}), dict):
            raise TypeError("invalid repository policy")
        keys = policy.setdefault(spec["repo"], {}).setdefault(spec["test"], [])
        if not isinstance(keys, list):
            raise TypeError("invalid test policy")
        if key not in keys:
            keys.append(key)
        manifest = directory / (key + ".json")
        if manifest.exists() and manifest.read_bytes() != raw:
            raise ValueError("existing manifest differs")
        # Commit execution permission last. Retrying the same snapshot repairs partial writes.
        replace(manifest, raw)
        replace(sandbox.CONSOLE, json.dumps(entries, indent=2).encode())
        replace(sandbox.POLICY, json.dumps(policy, indent=2).encode())


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--receive"]:
            if os.geteuid() != 0:
                raise ValueError("operator privileges required")
            receive(sys.stdin.buffer)
        else:
            parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
            parser.add_argument("url")
            parser.add_argument("--register", action="store_true")
            parser.set_defaults(host=os.getenv("FACTORY_HOST", ""))
            sandbox.add_scope(parser)
            review(parser.parse_args())
    except (OSError, EOFError, TypeError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error) or "registration interrupted") from error
