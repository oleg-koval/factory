#!/usr/bin/env python3
"""Noninteractive AgentOS client for the private Factory socket via Tailscale SSH."""

import argparse
import json
import os
import re
import subprocess
import sys

TASKS = ("proof", "preflight", "inspect", "implement")


def request(host, args):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("op", choices=("health", "get", "submit"))
    parser.add_argument("id", nargs="?")
    parser.add_argument("task", nargs="?", choices=TASKS)
    cmd = parser.parse_args(args)
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*@[a-zA-Z0-9][a-zA-Z0-9.-]*", host):
        parser.error("set FACTORY_HOST to user@machine")
    if "--" in args or len(args) != {"health": 1, "get": 2, "submit": 3}[cmd.op]:
        parser.error("expected health, get ID, or submit ID TASK")
    if cmd.op != "health" and not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", cmd.id or ""):
        parser.error("invalid job ID")
    if cmd.task in ("proof", "preflight") and re.fullmatch("[a-f0-9]{64}", cmd.id):
        parser.error("digest reserved for approved jobs")
    if cmd.task in ("inspect", "implement") and not re.fullmatch("[a-f0-9]{64}", cmd.id):
        parser.error("expected a registered approval digest")
    remote = "python3 -I /opt/factory-jobs/service/client.py " + " ".join(
        filter(None, (cmd.op, cmd.id, cmd.task))
    )
    try:
        result = subprocess.run(
            ["tailscale", "ssh", host, remote],
            stdin=subprocess.DEVNULL,
            check=False,
            capture_output=True,
            timeout=30,
        )
        reply = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        raise SystemExit("Factory unavailable. Check Tailscale SSH and reconcile by ID.") from exc
    if isinstance(reply, dict):
        if result.returncode == 1 and isinstance(reply.get("error"), str):
            raise SystemExit("Factory rejected the request. Check the ID, task and approval.")
        if result.returncode == 0 and "error" not in reply:
            if cmd.op == "health":
                if isinstance(reply.get("counts"), dict) and isinstance(reply.get("limit"), int):
                    return reply
            elif (
                reply.get("id") == cmd.id
                and isinstance(reply.get("state"), str)
                and reply.get("task") in TASKS
                and (cmd.task is None or reply["task"] == cmd.task)
            ):
                return reply
    raise SystemExit("Unexpected Factory reply. Reconcile by ID.")


if __name__ == "__main__":
    print(json.dumps(request(os.environ.get("FACTORY_HOST", ""), sys.argv[1:])))
