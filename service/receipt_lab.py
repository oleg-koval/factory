"""Replay goose-owner #3 in separate disposable Git checkouts on the Linux worker."""

import hashlib
import json
import stat
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path("/opt/factory-jobs/receipt-source")
BWRAP = "/opt/factory-tools/bin/bwrap"
REVISION = "3ee3692ede76d9dad53951b6bafcb123034ab54f"
BLOBS = {
    "git-receipt": "321aaf03a7bfebdf45f77989deb9b07ed5010a6e7f9601daf36c1fce293bc408",
    "control/control.py": "6706a7c1adc53ab65eee67ecf332e8783cd5101e68a19af5b66fe98ed5443dae",
}
FIXTURE = "6151d57aa595a9fc64f1201459c1e4ccde61d45a"
CASES = ("runtime", "dependency", "cache")

# Only this fixed harness runs inside the namespace. No host paths in the evidence.
HARNESS = r"""
import json, os, subprocess, sys
from pathlib import Path

case = sys.argv[1]
repo = Path("/tmp/work")
repo.mkdir()
os.chdir(repo)
os.environ.update(HOME="/tmp", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
                  GIT_AUTHOR_DATE="2001-01-01T00:00:00Z", GIT_COMMITTER_DATE="2001-01-01T00:00:00Z",
                  GIT_RECEIPT_STATE="/tmp/state", PYTHONDONTWRITEBYTECODE="1")
for name, flag in (("normal", ""), ("optimized", "'-O',")):
    wrapper = Path("/tmp") / name / "lab-python"
    wrapper.parent.mkdir()
    wrapper.write_text("#!/usr/bin/python3\nimport os\nos.execv('/usr/bin/python3', "
                       "['python3','-I','-S','-B'," + flag + "'check.py'])\n")
    wrapper.chmod(0o500)
os.environ["PATH"] = "/tmp/normal:/tools:/usr/bin"
dep = Path("/tmp/lib/dep.py")
dep.parent.mkdir()
dep.write_text("VERSION = 1\n")
Path("check.py").write_text("import sys\nsys.path.insert(0,'/tmp/lib')\nimport dep\n"
                           "print(sys.flags.optimize, dep.VERSION)\n"
                           "sys.exit(int(sys.flags.optimize != 0 or dep.VERSION != 1))\n")

def git(*args, expected=0):
    p = subprocess.run(["git", *args], capture_output=True, text=True, timeout=5)
    if p.returncode != expected:
        raise ValueError("unexpected git status")
    return p

git("init", "--template=", "-q", "-b", "main")
git("add", "check.py")
git("-c", "user.name=Lab", "-c", "user.email=lab@example.invalid", "commit", "-qm", "fixture")
commit = git("rev-parse", "HEAD").stdout.strip()
command = ["lab", "--", "lab-python", "check.py"]

def show(expected=0):
    data = json.loads(git("receipt", "show", "lab", "--explain", expected=expected).stdout)
    if data["changed"] != [] or data["recorded"] != data["live"]:
        raise ValueError("checkout drift")
    return data["reason"], data["live"]["fingerprint"]

run = git("receipt", "run", *command)
before, fp = show()
if case == "runtime":
    os.environ["PATH"] = "/tmp/optimized:/tools:/usr/bin"
elif case == "dependency":
    dep.write_text("VERSION = 2\n")
elif case == "cache":
    Path("/tmp/unrelated.cache").write_text("unrelated")
else:
    raise ValueError("unknown case")
changed, changed_fp = show()
expected = int(case != "cache")
rerun = git("receipt", "recheck", *command, expected=expected)
marker = {"runtime": "1 1", "dependency": "0 2", "cache": "0 1"}[case]
if run.stderr or rerun.stderr or run.stdout.strip() != "0 1" or rerun.stdout.strip() != marker:
    raise ValueError("unexpected runtime or dependency")
after, after_fp = show(expected)
if fp != changed_fp or fp != after_fp or git("rev-parse", "HEAD").stdout.strip() != commit:
    raise ValueError("checkout changed")
print(json.dumps(dict(commit=commit, fingerprint=fp, run_exit=run.returncode, before=before,
                      after_change=changed, recheck_exit=rerun.returncode, after_recheck=after)))
"""


def stage(folder):
    for directory in (ROOT, ROOT / "control"):
        info = directory.lstat()
        if info.st_uid or not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o022:
            raise ValueError("untrusted source directory")
    for name, digest in BLOBS.items():
        path = ROOT / name
        info = path.lstat()
        if info.st_uid or not stat.S_ISREG(info.st_mode) or info.st_mode & 0o222 or info.st_size > 131072:
            raise ValueError("untrusted source file")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("source revision mismatch")
        dest = folder / name
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(data)
        dest.chmod(0o555 if name == "git-receipt" else 0o444)


def run_case(folder, case):
    cmd = [
        BWRAP, "--die-with-parent", "--new-session", "--unshare-all", "--unshare-user",
        "--disable-userns", "--cap-drop", "ALL", "--clearenv", "--setenv", "PATH", "/usr/bin",
        "--ro-bind", "/usr/bin", "/usr/bin", "--ro-bind", "/usr/lib", "/usr/lib",
        "--ro-bind-try", "/usr/lib64", "/usr/lib64", "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin", "--dev", "/dev",
        "--size", "67108864", "--tmpfs", "/tmp", "--ro-bind", str(folder), "/tools",
        "--chdir", "/tmp", "--remount-ro", "/", "--", "/usr/bin/prlimit",
        "--cpu=15", "--as=536870912", "--nproc=64", "--nofile=128", "--core=0",
        "--", "/usr/bin/python3", "-ISB", "-c", HARNESS, case,
    ]
    completed = subprocess.run(cmd, check=True, env={}, stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=30)
    record = json.loads(completed.stdout)
    expected = int(case != "cache")
    commit = record["commit"]
    if (commit != FIXTURE or record != {
        "commit": commit, "fingerprint": hashlib.sha256((commit + "\n").encode()).hexdigest(),
        "run_exit": 0, "before": "current", "after_change": "current", "recheck_exit": expected,
        "after_recheck": "command_failed" if expected else "current",
    }):
        raise ValueError("unexpected evidence")
    return record


def experiment(names):
    if not 1 <= len(names) <= len(CASES) or len(set(names)) != len(names) or not set(names) <= set(CASES):
        raise ValueError("invalid experiment")
    with tempfile.TemporaryDirectory() as tmp:
        stage(Path(tmp))
        with ThreadPoolExecutor(max_workers=3) as pool:
            cases = dict(zip(names, pool.map(lambda name: run_case(tmp, name), names), strict=True))
    return {"revision": REVISION, "cases": cases}


if __name__ == "__main__":
    try:
        print(json.dumps(experiment(sys.argv[1:])))
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        sys.exit("Receipt experiment failed. No verified evidence.")
