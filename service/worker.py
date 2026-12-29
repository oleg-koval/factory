"""One-shot adapter. Only the operator provisions manifests and Git bundles."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gate
import overnight
import scope_lock
import zeroshot_leaf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import provider


def preflight():
    zeroshot_leaf.executable()
    graph = json.loads(
        subprocess.check_output(
            ["zeroshot", "template", "show", "software-change", "--delivery", "none", "--json"]
        )
    )
    zeroshot_leaf.configure(graph, "preflight")


def prepare(manifest, bundle):
    state = manifest["state"]
    slug = state["slug"]
    head = manifest["head"]
    if (
        not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", slug)
        or not re.fullmatch("[0-9a-f]{40}", head)
        or scope_lock.digest(bundle) != manifest["bundle_sha256"]
    ):
        raise ValueError("invalid approval")
    subprocess.run(["git", "clone", "--bare", str(bundle), "repo.git"], check=True)
    subprocess.run(
        ["git", "--git-dir=repo.git", "worktree", "add", "-b", "job/" + slug, "work", head], check=True
    )
    os.chdir("work")
    run = Path.cwd() / ".factory" / slug
    if (Path.cwd() / ".factory").exists() or (Path.cwd() / ".factory").is_symlink():
        raise ValueError("redirected run directory")
    run.mkdir(parents=True)
    (run / "state.json").write_bytes(job_state(state, str(Path.cwd()), head))
    for name in ("agent-plan.md", "human-plan.md", "scope-lock.json"):
        (run / name).write_text(manifest[name])
    if "receipts.md" in manifest:
        (run / "receipts.md").write_text(manifest["receipts.md"])
    route, check = inspect_phase(run, state, manifest["scope_sha256"])
    if check["head"] != head:
        raise ValueError("unexpected head")
    return slug, route


def job_state(state, worktree, head):
    isolation = {"mode": "worktree", "branch": "job/" + state["slug"], "worktree": worktree, "base_sha": head}
    raw = json.dumps(state | {"isolation": isolation}, ensure_ascii=False, separators=(",", ":")).encode()
    if len(raw) > gate.STATE_MAX_BYTES:
        raise ValueError("restored state too large")
    return raw


def inspect_phase(run, state, pin):
    route = zeroshot_leaf.select_route(run, state)
    check = overnight.inspect_run(run, pin, minimum_leaves=1 if route == "direct-pi" else 3)
    if check["status"] != "ready" or check["next"] != "4":
        raise ValueError("not ready for phase 4: " + check["reason"])
    return route, check


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "preflight":
        preflight()
    elif action in ("inspect", "implement"):
        content = Path("/approval.json").read_bytes()
        if hashlib.sha256(content).hexdigest() != sys.argv[2]:
            sys.exit("approval changed")
        spec = json.loads(content)
        if spec["action"] != action:
            sys.exit("action mismatch")
        preflight()
        slug, route = prepare(spec, Path("/source.bundle"))
        Path("/job/route").write_text(route)
        if action == "implement":
            os.environ["FACTORY_PI_MODEL"] = spec["model"]
            with provider.loopback("/relay.sock"):
                zeroshot_leaf.execute(slug, spec["brief"])
    else:
        sys.exit("unknown job")
