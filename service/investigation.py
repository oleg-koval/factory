"""Export reviewed Git blobs and select bounded evidence from a read-only checkout."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
from pathlib import Path

ROOT = Path("/etc/factory-jobs/investigation")
REPO = "oleg-koval/factory"
FILES = ("assistant.py", "jobs.py", "metrics.py", "pilot.py", "sandbox.py")
GOOSE = "oleg-koval/goose-owner"
PROFILES = {
    REPO: tuple("service/" + name for name in FILES),
    GOOSE: ("git-receipt", "control/control.py"),
}
LIMIT = 128 * 1024
OWNER = 0


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def export(out, repo=REPO):
    def git(*args):
        return subprocess.check_output(["git", "--no-replace-objects", *args], timeout=15)

    if git("remote", "get-url", "origin").decode().strip() not in (
        f"git@github.com:{repo}.git", f"https://github.com/{repo}.git"
    ):
        raise ValueError("use a verified checkout for the selected repository")
    revision = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    out.mkdir(mode=0o700)

    hashes = {}
    for path in PROFILES[repo]:
        (out / path).parent.mkdir(exist_ok=True)
        entry = git("ls-tree", "-l", revision, "--", path).decode().split()
        if (len(entry) != 5 or entry[0] not in ("100644", "100755")
                or entry[1] != "blob" or entry[4] != path or int(entry[3]) > LIMIT):
            raise ValueError("expected bounded regular source file")
        raw = git("cat-file", "blob", entry[2])
        raw.decode()
        (out / path).write_bytes(raw)
        hashes[path] = digest(raw)
    (out / "manifest.json").write_text(json.dumps({"repo": repo, "revision": revision, "files": hashes}, sort_keys=True))


def read(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if info.st_uid != OWNER or not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT or info.st_mode & 0o222:
            raise ValueError("expected read-only file")
        return stream.read(LIMIT + 1)


def checkout(repo=REPO):
    try:
        paths = PROFILES[repo]
        root = ROOT if repo == REPO else ROOT.with_name("investigation-goose-owner")
        for directory in {(root / path).parent for path in paths} | {root}:
            info = directory.lstat()
            if info.st_uid != OWNER or not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o222:
                raise ValueError
        raw = read(root / "manifest.json")
        manifest = json.loads(raw)
        if not isinstance(manifest, dict) or manifest.get("repo", REPO) != repo:
            raise ValueError
        revision = manifest["revision"]
        hashes = manifest["files"]
        if not re.fullmatch("[a-f0-9]{40}", revision) or not isinstance(hashes, dict) or set(hashes) != set(paths):
            raise ValueError
        files = {}
        for path, expected in hashes.items():
            source = read(root / path)
            if digest(source) != expected or b"\0" in source:
                raise ValueError
            files[path] = source.decode()
        return {"repo": repo, "revision": revision, "files": sorted(files), "token": digest(raw)[:32]}, files
    except (OSError, KeyError, TypeError, RecursionError, ValueError) as error:
        raise ValueError("checkout unavailable") from error


def profile(repo=REPO):
    try:
        return checkout(repo)[0]
    except ValueError:
        return {}


def evidence(data):
    profile, files = checkout(data["project"])
    if data["source"] != profile["token"]:
        raise ValueError("checkout changed")
    terms = set(re.findall(r"[a-z0-9]{3,}", data["brief"].lower())) - {
        "what", "how", "why", "are", "the", "and", "does", "from", "for", "this", "that", "which",
    }
    blocks = []
    for path, text in files.items():
        lines = text.splitlines()
        for start in range(0, len(lines), 14):
            chunk = lines[start:start + 14]
            body = "\n".join(chunk)
            words = set(re.findall(r"[a-z0-9]+", body.lower()))
            score = 2 * len(terms & words) + (3 if Path(path).stem in terms else 0)
            if score and body.strip():
                ref = f"{path}:{start + 1}-{start + len(chunk)}"
                blocks.append((-score, ref, body))
    selected = {}
    remaining = 5200
    for _, ref, body in sorted(blocks):
        size = len(body.encode()) + len(ref) + 2
        if size <= remaining:
            selected[ref] = body
            remaining -= size
        if len(selected) == 4:
            break
    return selected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--repo", choices=PROFILES, default=REPO)
    args = parser.parse_args()
    export(args.out, args.repo)
