# Factory reference pack v1 · Pi output limits

Replay [Zeroshot #2030](https://github.com/the-open-engine/zeroshot/pull/2030)
with [Roman’s experimental bench CLI](https://github.com/RmMsr/zeroshot/blob/1d8039c32b96219b4767ea3f48fc0bd19c9df3c0/docs/guides/benchmarking.md)
at `1d8039c32b96219b4767ea3f48fc0bd19c9df3c0`. Only
`zeroshot/src/harnesses/adapters/core/pi/transcript.rs` is scored. Candidate
tests are allowed, but excluded from the score.

## Prepare offline

Run each block in a dedicated clean POSIX shell at the Factory root.
Set `ORACLE` to an absolute path to a trusted local Zeroshot clone containing
the reference fix and parent. Put the pinned fork’s
`zeroshot` on PATH. The setup fetches a single commit without a remote,
shared object store or reference solution. Listing requires no model.

```sh
set -eu
git_vars=$(git rev-parse --local-env-vars) || exit 1
unset $(printf '%s\n' "$git_vars") || exit 1
export GIT_NO_REPLACE_OBJECTS=1
parent=d98847b0c92f89222fad3d6e5aac58931e0eb545
fix=a4efabf3b95d11fb23e7cf02d1b6c112550b7eda
test "$(git -C "$ORACLE" rev-parse "$fix^")" = "$parent"
measured=$(mktemp -d)
measured=$(cd "$measured" && pwd -P)
git init -q "$measured"
git -C "$measured" fetch -q --depth=1 --no-tags --no-write-fetch-head "$ORACLE" "$parent"
git -C "$measured" checkout -q --detach "$parent"
test "$(git -C "$measured" rev-list --all --count HEAD)" = 1
test -z "$(git -C "$measured" remote)"
if git -C "$measured" cat-file -e "$fix" 2>/dev/null; then exit 1; fi
mkdir -p "$measured/.zeroshot/benchmarks"
cp experiments/pi-zeroshot/reference/pi-limit.json "$measured/.zeroshot/benchmarks/"
printf 'Measured checkout: %s\n' "$measured" >&2
(cd "$measured" && zeroshot bench list)
```

Check for one valid `pi-limit` scenario at the parent. Give the worker access
only to the measured repository. Keep the reference pack itself, oracle,
Factory checkout, prior fixes, previous samples and repository network access
outside its environment.
For an authorized measurement, use `zeroshot bench run pi-limit` there with
delivery and Active Memory disabled. A measured run can consume model quota.

## Grade after the run

Grading requires Unix. Use a fresh offline sandbox with resource limits and
no credentials for each untrusted patch and Rust build. Mount the grader
and oracle read-only. Preload
the pinned Rust toolchain, locked dependencies and native build prerequisites
from trusted sources. Never share a writable build cache with another candidate.

First calibrate with the two trusted controls below. Run from the Factory root
with `ORACLE`, `parent` and `fix` set as above. The grader rebuilds the parent,
overlays the four Pi test files from the fix and copies only the candidate’s
scored file. It runs seven output-limit tests offline. Stop unless the parent
fails all seven and the fix passes all seven. The Cargo child drops
`RUSTUP_TOOLCHAIN` so the repository pin takes effect.

```sh
set -eu
git_vars=$(git rev-parse --local-env-vars) || exit 1
unset $(printf '%s\n' "$git_vars") || exit 1
export GIT_NO_REPLACE_OBJECTS=1
grader=experiments/pi-zeroshot/reference/grade.py
file=zeroshot/src/harnesses/adapters/core/pi/transcript.rs
controls=$(mktemp -d)
controls=$(cd "$controls" && pwd -P)
for rev in "$parent" "$fix"; do
  mkdir -p "$controls/$rev/$(dirname "$file")"
  git -C "$ORACLE" show "${rev}:$file" > "$controls/$rev/$file"
done
python3.12 -IB - "$grader" "$ORACLE" "$controls/$parent" "$controls/$fix" <<'PY'
import json
import subprocess
import sys

grader, oracle, before, after = sys.argv[1:]
for path, code, status, count in [(before, 1, "regression", 0), (after, 0, "pass", 7)]:
    result = subprocess.run([sys.executable, "-IB", grader, oracle, path], stdout=subprocess.PIPE)
    score = json.loads(result.stdout)
    expected = {"status": status, "passed": count, "expected": 7}
    if result.returncode != code or json.dumps(score, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise SystemExit(f"Calibration failed for {path}")
    print(json.dumps(score))
PY
```

For each sample, apply its `result.patch` to a clean disposable checkout
of the parent inside the grading sandbox. Leave the parent unchanged for
an empty patch. Set `CANDIDATE` to the absolute physical checkout root.
Do not use a symlink or run the grader from the candidate directory.

```sh
python3.12 -IB experiments/pi-zeroshot/reference/grade.py "$ORACLE" "$CANDIDATE"
```

Exit 0 means seven passes. Exit 1 means the complete suite ran with at least
one regression. Exit 2 means inconclusive, including build errors, missing
dependencies or incomplete evidence. Record patch application errors as
inconclusive too. The focused result cannot establish full repository quality.

The grader assumes cooperative candidates. Candidate code runs in the test
process and can forge test output. Require independent patch review before
counting any pass. Mark results invalid if the candidate interferes with
tests, manipulates stdout directly or terminates the process.

## Compare

On macOS, the pinned parent passed 0/7 tests (regression) and the reference
fix passed 7/7 (pass). These controls calibrate the grader. Exclude both
from model scores.

Hold the parent, scenario, grader and machine fixed. Change one variable at
a time and repeat each configuration equally. Record the fork revision,
harness and version, model, effort, workflow, sample ID, run outcome, grader
status, passed count, run time, token usage and cost with currency.
Stop the run timer when the worker finishes. Report grading overhead
(patch application, build and tests) separately from run time and cost.
Keep unavailable metrics unknown. Report passes, regressions and inconclusives
separately alongside median run time, tokens and cost for comparable samples.
