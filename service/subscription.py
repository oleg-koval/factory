#!/usr/bin/python3 -I
"""Check operator logins or open an attended, tool-free subscription session."""

import json
import os
import pwd
import subprocess
import sys
import tempfile
from pathlib import Path

CHECK = {
    "pi": ["pi", "auth", "check", "--provider", "openai", "--json", "--no-refresh"],
    "claude": ["claude", "auth", "status", "--json"],
}
START = {
    "pi": [
        "pi", "--offline", "--provider", "openai",
        "--no-session", "--no-tools", "--no-extensions", "--no-mcp", "--no-skills",
        "--no-prompt-templates", "--no-themes", "--no-context-files", "--no-approve",
    ],
    "claude": [
        "claude", "--model", "claude-opus-5-6", "--safe-mode", "--strict-mcp-config",
        "--tools", "", "--setting-sources", "",
    ],
}


def ready(client, home, cwd, env):
    try:
        # Keep custom endpoints, key helpers and alternate providers out of both runs.
        if client == "pi":
            agent = home / ".pi/agent"
            if any((agent / name).exists() for name in ("models.json", "SYSTEM.md", "APPEND_SYSTEM.md")):
                return False
            settings = agent / "settings.json"
            allowed = {"deviceId", "lastChangelogVersion", "theme"}
        else:
            settings = home / ".claude/settings.json"
            allowed = {"theme"}
        if settings.exists():
            config = json.loads(settings.read_text())
            if not isinstance(config, dict) or config.keys() - allowed:
                return False
        result = subprocess.run(
            CHECK[client], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=15, check=True,
        )
        data = json.loads(result.stdout)
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
        return False
    if not isinstance(data, dict):
        return False
    if client == "pi":
        return (
            data.get("status") == "ready" and data.get("provider") == "openai"
            and data.get("authType") == "oauth"
        )
    return (
        data.get("loggedIn") is True and data.get("authMethod") == "claude.ai"
        and data.get("apiProvider") == "firstParty" and data.get("subscriptionType") in ("pro", "max")
    )


def main(args):
    if args not in (["status"], ["pi"], ["pi", "astra"], ["claude"]):
        print("usage: factory-subscription status|pi [astra]|claude", file=sys.stderr)
        return 2
    client = args[0]
    if client != "status" and not all(s.isatty() for s in (sys.stdin, sys.stdout, sys.stderr)):
        print("An interactive terminal is required.", file=sys.stderr)
        return 1
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    env = {
        "HOME": str(home),
        "PATH": f"/opt/factory-tools/bin:/opt/factory-tools/node_modules/.bin:{home}/.local/bin:/usr/bin:/bin",
        "TERM": os.environ.get("TERM", "xterm"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
    }
    with tempfile.TemporaryDirectory(dir="/tmp") as cwd:
        if client == "status":
            status = {name: ready(name, home, cwd, env) for name in CHECK}
            print(json.dumps(status))
            return 0 if all(status.values()) else 1
        if not ready(client, home, cwd, env):
            print("Subscription unavailable. Check login and settings.", file=sys.stderr)
            return 1
        command = START[client]
        if client == "pi":
            model, thinking = ("gpt-6.3-astra", "high") if len(args) == 2 else ("gpt-6.2-sol", "medium")
            command = [*command, "--model", model, "--thinking", thinking]
        return subprocess.run(command, cwd=cwd, env=env, check=False).returncode


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except OSError:
        sys.exit("Unable to start the subscription session.")
