"""Submit or inspect a job on the local Unix socket."""

import argparse
import json
import socket

parser = argparse.ArgumentParser()
parser.add_argument("op", choices=["health", "submit", "get"])
parser.add_argument("id", nargs="?")
parser.add_argument("task", nargs="?", choices=["proof", "preflight", "inspect", "implement"])
args = parser.parse_args()
with socket.socket(socket.AF_UNIX) as client:
    client.settimeout(10)
    client.connect("/run/factory-jobs.sock")
    client.sendall(json.dumps({k: v for k, v in vars(args).items() if v is not None}).encode() + b"\n")
    reply = json.loads(client.makefile("rb").readline())
    print(json.dumps(reply, indent=2))
    raise SystemExit(int("error" in reply))
