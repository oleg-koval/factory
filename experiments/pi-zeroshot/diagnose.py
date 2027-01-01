"""Check a Pi provider with Zeroshot's validator without starting a model."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def validate(provider):
    # Never search the caller's checkout or scratch directory via relative entries.
    path = os.pathsep.join(entry for entry in os.environ.get("PATH", "").split(os.pathsep)
                           if os.path.isabs(entry))
    executable = shutil.which("zeroshot", path=path) if path else None
    if executable is None:
        raise FileNotFoundError("zeroshot")
    with tempfile.TemporaryDirectory() as home:
        work = Path(home) / "work"
        work.mkdir()
        # Keep the workspace separate from Zeroshot's state and the operator's logins.
        options = {
            "cwd": work, "env": {"HOME": home, "PATH": path},
            "stdin": subprocess.DEVNULL, "capture_output": True, "timeout": 15,
        }
        template = subprocess.run([executable, "template", "show", "single-worker", "--json"],
                                  check=True, **options)
        (work / "graph.json").write_bytes(template.stdout)
        (work / "input.json").write_text('{"task":"validation only"}')
        (work / "lane.json").write_text(json.dumps(
            {"harness": "pi", "provider": provider, "model": "MODEL_ID"}
        ))
        return subprocess.run(
            [executable, "run", "--workspace", "--cwd", str(work), "--title", "check",
             "--graph", "graph.json", "--input", "input.json",
             "--uniform-runtime-config", "lane.json", "--validate-only"],
            check=False, **options,
        )


def main(args):
    if len(args) != 1 or not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", args[0]):
        print("Usage: diagnose.py PROVIDER", file=sys.stderr)
        return 2
    provider = args[0]
    try:
        result = validate(provider)
        if result.returncode == 0:
            response = json.loads(result.stdout)
            if isinstance(response, dict) and response.get("valid") is True:
                print(f"Zeroshot accepts pi/{provider}. Login and model availability are unverified.")
                return 0
        elif f"harness/provider lane pi/{provider} is incompatible".encode() in result.stderr:
            print(f"Zeroshot rejected pi/{provider} as incompatible.", file=sys.stderr)
            if provider == "openai-codex":
                print("Check pi/openai separately. Verify its credentials and billing before any run.",
                      file=sys.stderr)
            return 1
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    print("Inconclusive. Check the trusted Zeroshot executable and CLI version.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
