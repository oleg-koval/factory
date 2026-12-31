"""One trusted Mac invocation claims at most one verified Factory docs patch."""

import base64
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pilot
import regression
from regression import SourceChanged

REPO = "oleg-koval/factory"
REMOTE = ["tailscale", "ssh", "fleet@fleet-i5", "python3 -IB /opt/factory-jobs/service/publish_docs.py bridge"]


def bridge():
    import socket

    line = sys.stdin.buffer.readline(2049)
    request = json.loads(line)
    if request.get("op") not in ("claim-docs", "published", "source-changed") or not line.endswith(b"\n"):
        raise ValueError
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(8)
        client.connect("/run/factory-jobs.sock")
        client.sendall(line)
        with client.makefile("rb") as stream:
            sys.stdout.buffer.write(stream.readline(8192))


def relay(data):
    response = subprocess.run(REMOTE, input=json.dumps(data).encode() + b"\n",
                              stdout=subprocess.PIPE, timeout=30, check=True)
    result = json.loads(response.stdout)
    if not isinstance(result, dict) or "error" in result:
        raise ValueError("worker unavailable")
    return result


def github(path, method="GET", **body):
    cmd = ["gh", "api", "--method", method, f"repos/{REPO}/{path}"]
    if body:
        cmd.extend(["--input", "-"])
    return json.loads(subprocess.check_output(cmd, timeout=40, input=json.dumps(body).encode() if body else b""))


def code_commit(base, item, title):
    files = {}
    for path in regression.PINS:
        file = github(f"contents/{path}?ref={base}")
        if file["type"] != "file":
            raise SourceChanged
        files[path] = base64.b64decode(file["content"])
    if item["base"] != regression.PINS[regression.SOURCE]:
        raise SourceChanged
    _, edits = regression.verify(files, lambda: item["addition"], lambda stage: None)
    parent = github("git/commits/" + base)
    tree = github("git/trees", "POST", base_tree=parent["tree"]["sha"], tree=[
        {"path": path, "mode": "100644" if path == regression.TEST else "100755",
         "type": "blob", "content": content} for path, content in edits.items()])
    commit = github("git/commits", "POST", message=title, tree=tree["sha"], parents=[base])["sha"]
    diff = github(f"compare/{base}...{commit}")
    if diff["total_commits"] != 1 or len(diff["files"]) != 2 or {
        (f["filename"], f["status"], f["deletions"]) for f in diff["files"]
    } != {(regression.SOURCE, "modified", 2), (regression.TEST, "modified", 0)}:
        raise ValueError("unexpected code change")
    return commit


def publish(item):
    key = item["id"]
    if not re.fullmatch(r"(docs|code)-[a-f0-9]{32}", key):
        raise ValueError("unexpected run")
    base = github("git/ref/heads/main")["object"]["sha"]
    branch = "factory-pilot/" + key
    if key.startswith("code-"):
        title = "fix: report oversized status integers as corrupt"
        body = ("Local Pi pilot. Both readers reproduced the oversized integer failure on the base. "
                "The full status suite passed on the candidate and was rechecked on the publisher. "
                "Review the two handlers and regression before merging.")
        commit = code_commit(base, item, title)
        github("git/refs", "POST", ref="refs/heads/" + branch, sha=commit)
    else:
        body = "Local Pi documentation pilot. Only the Usage note changed. Check factual accuracy before merging."
        file = github(f"contents/{pilot.FILE}?ref={base}")
        content = base64.b64decode(file["content"])
        if file["type"] != "file" or hashlib.sha256(content).hexdigest() != item["base"]:
            raise SourceChanged
        updated = pilot.apply(content.decode(), item["addition"])
        title = "docs: clarify Factory job usage"
        # The ref is created once. Never force push or adopt an existing branch.
        github("git/refs", "POST", ref="refs/heads/" + branch, sha=base)
        commit = github("contents/" + pilot.FILE, "PUT", sha=file["sha"], branch=branch, message=title,
                        content=base64.b64encode(updated.encode()).decode())["commit"]["sha"]
        diff = github(f"compare/{base}...{commit}")
        if (diff["total_commits"] != 1 or len(diff["files"]) != 1 or diff["files"][0]["filename"] != pilot.FILE
                or diff["files"][0]["deletions"] != 0 or diff["files"][0]["additions"] != 2):
            raise ValueError("unexpected change")
    result = github("pulls", "POST", head=branch, base="main", title=title, draft=True,
                    body=body)
    if not result["draft"] or result["head"]["sha"] != commit:
        raise ValueError("check remote PR")
    return result["number"]


def main():
    if sys.argv[1:] == ["bridge"]:
        return bridge()
    if sys.argv[1:] != ["publish-one"]:
        raise SystemExit("use publish-one on the trusted publisher")
    # Authenticate before claiming a non-replayable item.
    subprocess.run(["gh","auth","status","--hostname","github.com"],stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL,timeout=15,check=True)
    item = relay({"op": "claim-docs"})
    if item:
        try:
            number = publish(item)
        except SourceChanged:
            relay({"op": "source-changed", "id": item["id"]})
            return
        relay({"op": "published", "id": item["id"], "pr": number})
        print(f"https://github.com/{REPO}/pull/{number}")


if __name__ == "__main__":
    main()
