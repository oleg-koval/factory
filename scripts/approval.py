"""Persistent approval checkpoints for the single-worker dispatcher."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path


def command(*args, env=None):
    return subprocess.check_output(args, env=env, timeout=60).decode().strip()


def git(path, *args, env=None):
    return command("git", "-C", str(path), *args, env=env)


def snapshot(path, base=None):
    head = git(path, "rev-parse", "HEAD")
    base = head if base is None else base
    git(path, "merge-base", "--is-ancestor", base, head)
    with tempfile.TemporaryDirectory() as directory:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(directory) / "index")}
        git(path, "read-tree", head, env=env)
        git(path, "add", "--all", "--", ".", env=env)
        tree = git(path, "write-tree", env=env)
    if tree == git(path, "rev-parse", f"{base}^{{tree}}"):
        raise ValueError("approval worktree has no changes")
    patch = subprocess.check_output(
        ["git", "-C", str(path), "diff", "--binary", "--no-ext-diff", "--no-textconv",
         "--no-renames", "--ignore-submodules=none", "--submodule=short", base, tree, "--"], timeout=60,
    )
    digest = hashlib.sha256(base.encode() + b"\0" + head.encode() + b"\0" + tree.encode() + b"\0" + patch).hexdigest()
    return head, tree, patch, digest


def checkpoint_path(args):
    return args.scheduler_dir / "approval.json"


def save(path, record):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(record) + "\n")
    temp.replace(path)


def base_ref(path, repo):
    remote = f"git@github.com:{repo}.git"
    lines = git(path, "ls-remote", "--symref", remote, "HEAD").splitlines()
    if len(lines) != 2 or not lines[0].startswith("ref: refs/heads/"):
        raise ValueError("default branch unavailable")
    return lines[0].split("\t")[0].removeprefix("ref: refs/heads/"), lines[1].split("\t")[0]


def pr_template(path, base):
    files = git(path, "ls-tree", "-r", "--name-only", base).splitlines()
    templates = [name for name in files if name.lower() in {
        "pull_request_template.md", ".github/pull_request_template.md", "docs/pull_request_template.md",
    }]
    if len(templates) > 1:
        raise ValueError("multiple default PR templates; cannot choose one")
    return git(path, "show", f"{base}:{templates[0]}") if templates else ""


def sections(markdown):
    clean = re.sub(r"<!--.*?-->", "", markdown, flags=re.DOTALL)
    headings = {}
    parents = []
    for line in clean.splitlines():
        heading = re.fullmatch(r" {0,3}(#{1,6}) +(.+?) *#* *", line)
        if heading:
            level, name = len(heading[1]), heading[2].strip()
            while parents and parents[-1][0] >= level:
                parents.pop()
            parents.append((level, name))
            headings.setdefault(name, False)
        elif line.strip():
            for _, name in parents:
                headings[name] = True
    return headings

def validate_pr_body(template, body):
    expected = sections(template)
    actual = sections(body)
    missing = [heading for heading in expected if not actual.get(heading)]
    if missing:
        raise ValueError("PR description missing required content: " + ", ".join(missing))
    if not body.strip():
        raise ValueError("PR description is empty")


def approval_digest(diff_digest, body):
    return hashlib.sha256(diff_digest.encode() + b"\0" + body.encode()).hexdigest()


def prepare(args, issue, path):
    path = Path(path)
    if not path.is_absolute() or Path(git(path, "rev-parse", "--show-toplevel")) != path.resolve():
        raise ValueError("approval requires an absolute worktree root")
    remote = git(path, "remote", "get-url", "origin").lower()
    repo = args.repo.lower()
    if remote.removesuffix(".git") not in {f"git@github.com:{repo}", f"https://github.com/{repo}"}:
        raise ValueError("approval worktree origin does not match the scheduler repository")
    base, remote_head = base_ref(path, args.repo)
    head, _, patch, digest = snapshot(path, remote_head)
    template = pr_template(path, remote_head)
    draft = args.scheduler_dir / "approval-pr-body.md"
    body = draft.read_text().strip() if draft.is_file() else (
        "" if template else f"Approved Factory handoff for #{issue}."
    )
    digest = approval_digest(digest, body)
    record = dict(repo=args.repo, issue=issue, worktree=str(path.resolve()), head=head,
                  base=base, base_head=remote_head, digest=digest, pr_body=body)
    try:
        validate_pr_body(template, body)
    except ValueError as error:
        record["description_error"] = str(error)
    (args.scheduler_dir / "approval.patch").write_bytes(patch)
    save(checkpoint_path(args), record)
    if "description_error" in record:
        raise ValueError(record["description_error"])
    return digest


def publish(args, issue, record):
    path = record["worktree"]
    base_head = record["base_head"]
    head, tree, patch, digest = snapshot(path, base_head)
    body = record.get("pr_body")
    if body is not None:
        draft = args.scheduler_dir / "approval-pr-body.md"
        if draft.is_file() and draft.read_text().strip() != body:
            raise ValueError("PR description changed; review a refreshed checkpoint")
        validate_pr_body(pr_template(path, base_head), body)
        digest = approval_digest(digest, body)
    if (args.resume_approval != record["digest"] or digest != record["digest"]
            or head != record["head"] or patch != (args.scheduler_dir / "approval.patch").read_bytes()):
        raise ValueError("approval no longer matches the worktree; review a refreshed checkpoint")

    if body is None:
        raise ValueError("approval predates PR description validation; refresh the checkpoint")
    branch = f"factory/issue-{issue}"
    remote = f"git@github.com:{args.repo}.git"
    commit = record.get("commit")
    if commit is None:
        if base_ref(path, args.repo) != (record["base"], base_head):
            raise ValueError("remote base changed; review a refreshed checkpoint")
        if git(path, "ls-remote", "--refs", remote, f"refs/heads/{branch}"):
            raise ValueError("approval branch already exists remotely")
        commit = git(path, "commit-tree", tree, "-p", base_head, "-m", f"feat: address Factory issue #{issue}")
        record["commit"] = commit
        save(checkpoint_path(args), record)
    if git(path, "show", "-s", "--format=%T %P", commit) != f"{tree} {base_head}":
        raise ValueError("saved publication commit does not match the approved snapshot")
    git(path, "push", remote, f"{commit}:refs/heads/{branch}")

    prs = json.loads(command("gh", "pr", "list", "-R", args.repo, "--state", "all",
                             "--head", branch, "--limit", "2", "--json",
                             "number,state,isDraft,headRefOid,isCrossRepository,baseRefName,body"))
    if len(prs) > 1 or any(pr["state"] != "OPEN" or not pr["isDraft"] or pr["isCrossRepository"]
                          or pr["headRefOid"] != commit or pr["baseRefName"] != record["base"] for pr in prs):
        raise ValueError("existing PR does not match the approved draft")
    if prs:
        if prs[0]["body"].strip() != body:
            raise ValueError("existing draft description does not match the approved text")
        number = prs[0]["number"]
    else:
        url = command("gh", "pr", "create", "-R", args.repo, "--draft", "--head", branch, "--base", record["base"],
                      "--title", f"Factory handoff for issue #{issue}",
                      "--body", body)
        number = int(url.rsplit("/", 1)[1])
    (args.scheduler_dir / "handoff.json").write_text(json.dumps(number))
    command("gh", "pr", "edit", str(number), "-R", args.repo, "--add-label", "factory-review-ready")
    command("gh", "issue", "edit", str(issue), "-R", args.repo, "--remove-label", "factory-eligible")
