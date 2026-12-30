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


class SourceChanged(ValueError):
    """The reviewed file changed before the first GitHub write."""


def publish(item):
    key = item["id"]
    if not re.fullmatch(r"docs-[a-f0-9]{32}", key):
        raise ValueError("unexpected run")
    base = github("git/ref/heads/main")["object"]["sha"]
    file = github(f"contents/{pilot.FILE}?ref={base}")
    content = base64.b64decode(file["content"])
    if file["type"] != "file" or hashlib.sha256(content).hexdigest() != item["base"]:
        raise SourceChanged
    updated = pilot.apply(content.decode(), item["addition"])
    branch = "factory-pilot/" + key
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
                    body="Local Pi documentation pilot. Only the Usage note changed. Check factual accuracy before merging.")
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
