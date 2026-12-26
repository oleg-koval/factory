# Try an overnight step

Evidence status: the inspect, step and stop commands below were run on 2026-12-26 against a
minimal hand-built run with a stub `codex`. The statuses and reasons are from those
checks; the sample receipt is illustrative. A live Codex session completing a milestone is not
claimed here.

Work from free checks to one real session. Use a throwaway repository. Read
[Overnight steps](../README.md#overnight-steps-opt-in) first for the isolation rules.

## 1. Run the automated tests

This needs no Codex session. From a Factory checkout:

```sh
python3 -m unittest discover -s tests -p test_overnight.py
```

## 2. Prepare a run and inspect it

1. Make a dedicated clone of a small repository with a working test command. Keep it outside
   temporary directories.
2. Start Factory there, attended, with a small task such as "add a `--version` flag". Ask for:
   - slug `demo`, in a worktree on branch `factory-night/demo/work`
   - two milestones, both with checkpoint `target: none`
   - a stop after phase 3, once you have approved the plan
3. From that worktree, inspect the run. This does not start Codex:

```sh
overnight=/absolute/factory/scripts/overnight.py
pin=$(shasum -a 256 .factory/demo/scope-lock.json | cut -d' ' -f1)
python3 "$overnight" demo "$pin"
```

The last line is the receipt. A run that can continue looks like this, with your own values:

```json
{"head": "0722934...", "phase": "3", "next": "4", "done": 0, "total": 2, "questions": [], "status": "ready", "reason": "Continue phase 4"}
```

## 3. Run one real step

This starts one Codex session and uses quota:

```sh
python3 "$overnight" demo "$pin" --step
git log --oneline -3
python3 -m json.tool .factory/demo/state.json
```

Check that:

- there is a new milestone commit, and `state.json` marks that milestone `done` with its SHA
- `sessions_used` went up by 1
- `leaves_used` went up by the number of leaves spawned; the cap relies on the session reserving
  each one

Repeat only while the status is `ready`. With two milestones, expect about three steps: one per
milestone, then phase 5, which ends in `review`. Phase 6 is attended.

## 4. Check that it stops

Back up `state.json` before editing it, and restore it after each check.

| Try this | Status | Reason |
|---|---|---|
| Pass a wrong digest | `blocked` | Check isolation, scope and state. |
| Set `leaves_used` to 2 below `leaves_max`, then inspect | `blocked` | Insufficient leaf budget for an overnight phase. |
| Press Ctrl-C during `--step`, then inspect | `blocked` | Reconcile interrupted step and pending marker. |
| Approve a plan with `target: preview`, then inspect | `decision` | Preview plan requires attended verification. Resume in Factory. |

After the Ctrl-C check, confirm Codex has stopped and compare HEAD and the diff with the marker.
Reconcile anything it left behind, then remove only this run's marker:

```sh
rm "$(git rev-parse --git-common-dir)/factory-night-demo.pending"
```

## Before leaving it alone overnight

`--step` runs one session, not a whole night. A scheduler must call it again while the status is
`ready` and enforce a timeout. It should also stop when `head`, `phase` and `done` do not change:
a session that exits cleanly without doing anything still returns `ready`.
