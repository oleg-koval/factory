"""Prepare an operator-reviewed, immutable phase 4 job from a clean linked checkout."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import overnight
import scope_lock
import worker


def pack(slug, pin, out, model=None, brief=None):
    if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", slug):
        raise ValueError("invalid slug")
    run = Path.cwd() / ".factory" / slug
    state = json.loads((run / "state.json").read_text())
    _, check = worker.inspect_phase(run, state, pin)
    worker.job_state(state, "/job/work", check["head"])
    if subprocess.check_output(["git", "status", "--porcelain"], env=overnight.clean_env()):
        raise ValueError("commit reviewed inputs first")
    spec = {
        "state": state,
        "action": "inspect",
        "head": check["head"],
        "scope_sha256": pin,
    }
    for name in ("agent-plan.md", "human-plan.md", "scope-lock.json"):
        spec[name] = (run / name).read_bytes().decode()
    receipts = run / "receipts.md"
    if receipts.is_symlink():
        raise ValueError("redirected receipts")
    if receipts.is_file():
        spec["receipts.md"] = receipts.read_bytes().decode()
    if model or brief:
        if not model or not brief or not brief.strip():
            raise ValueError("provide both a model and a reviewed brief")
        spec.update(action="implement", model=model, brief=brief)
    out.mkdir(mode=0o700)
    bundle = out / "source.bundle"
    subprocess.run(["git", "bundle", "create", bundle, "HEAD"], env=overnight.clean_env(), check=True)
    spec["bundle_sha256"] = scope_lock.digest(bundle)
    manifest = out / "approval.json"
    manifest.write_text(json.dumps(spec, sort_keys=True))
    key = scope_lock.digest(manifest)
    bundle.rename(out / (key + ".bundle"))
    manifest.rename(out / (key + ".json"))
    return key


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("slug")
    parser.add_argument("scope_sha256")
    parser.add_argument("out", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--brief", type=Path)
    args = parser.parse_args()
    print(
        pack(
            args.slug, args.scope_sha256, args.out, args.model, args.brief.read_text() if args.brief else None
        )
    )
