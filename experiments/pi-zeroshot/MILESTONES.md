# Pi milestone experiment

For incremental upstream changes, use [factory-upstream](../../skills/factory-upstream/SKILL.md).

Can a Pi worker, a fresh Pi reviewer and a Python test gate complete a
Factory milestone without repeating successful work after a failure?

This is a local experiment. It starts at the boundary between phases 3 and
4 with a benchmark plan, a Factory scope seal, a baseline commit and a
disposable linked Git worktree. No case has a remote. The production runner,
approval flow, delivery gates and installed skills are unchanged.

## Reproduce

Use a full Factory clone, Python 3.12, Git, Zeroshot 19 with its bundled
Restic executable, and Pi 1.12 on PATH. Run in `experiments/pi-zeroshot`.
The first command only needs Git and Python. These commands use no model calls.

```sh
python3.12 milestone.py check
python3.12 milestone.py validate
python3.12 recovery.py
```

For live comparisons, authenticate the `openai` provider in Pi and sign in to
Codex. The Factory arm uses Codex CLI 0.180 and the user's existing
`~/.factory/roles.json` bindings. Pick a model available to both hosts.
Each command below runs one case. Omit `matrix` for the whole suite.
A rejected case gives the batch a nonzero exit after all cases run.

```sh
python3.12 milestone.py direct matrix --model "$MODEL"
python3.12 milestone.py factory matrix --model "$MODEL"
python3.12 milestone.py graph matrix --model "$MODEL"
```

Run on a trusted development host. Live calls consume model usage. Pi and the
test commands execute generated code with local access. A worktree isolates
changes but provides no security sandbox. Both Pi paths disable extensions
and skills for the experiment, including any interactive reminders. The graph
uses a temporary Pi launcher on its own PATH. User configuration stays intact.
The local driver deletes temporary event files and worktrees when it exits.
Zeroshot retains its own local history. Use the recovery control to exercise
resume while the temporary worktree exists.

## What runs

- **Direct** gives Pi one implementation attempt and a new test to write.
- **Factory** runs the repository's `scripts/run.sh` with Codex in unattended
  mode for one full-depth milestone. It must close phase 4, pass its gate,
  leave a clean worktree and record the actual commit. This measures the
  phase runner without the outer scheduling and publication wrappers.
- **Graph** exports Zeroshot's `software-change` template with delivery disabled.
  A Pi worker hands the result to parallel Python acceptance and Pi code
  review. The loop allows two repairs. Either rejection returns feedback to
  the worker. Only a successful terminal result can count. A suspended command
  can exit zero. The graph uses a Git worktree so checkpoint recovery works.

Every arm gets the same task and baseline files. The driver checks the
pinned scope seal, protects the historical tests and requires an added
`tests/test_regression.py`. The new file must fail with an assertion against
the original implementation and pass with the fix. A missing function can
produce an error instead of an assertion. That fails the proof even if the
implementation is correct. The graph runs this check during review. All
arms get a final independent assessment, including one extra boundary case
from `boundary.py`. These checks cannot prove arbitrary generated tests
are meaningful or cover all defects.

| Case | Source | Independent check |
| --- | --- | --- |
| matrix | Parent of a39b418, regression adapted from the shell suite | Status column moved |
| claims | Parent of 0f2d4fc, fixed revision's dispatcher tests | Wrong PR number |
| retry | Parent of 541fa60, fixed revision's dispatcher tests | Stale worker success marker |
| snapshot | 833c72e with the new snapshot function removed | Staged and unstaged binary changes |
| body | a917600 with sections and validation removed | Nested headings and multiline comments |

The last two are reconstruction tasks. All five require changes to source
and tests. Only claims normally needs edits in two production modules.

## Interruption control

`recovery.py` uses script stand-ins to avoid timing a live model or killing
a real development session. The direct and Factory commands each lose a
child twice. The direct command has no persistent model session. The phase
runner charges both attempts and keeps phase 4 pending. These controls
check restart behavior at the CLI boundary.

The graph receives a successful no-op and must reject it through the real
test gate. Its second implementation restores the historical fix and adds a
regression test. The reviewer process then terminates itself on both attempts.
The test requires a failed run, resumes its checkpoint and asserts that the
reviewer ran a fourth time while the worker count remained at two. This tests
a failed review node, not a power loss, a killed controller or recovery of
external side effects.

## First comparison on Factory 88fb1bc

All 15 candidate suites and all 15 independent boundary checks passed.
The table shows wall time in seconds. Each case ran once per arm with
`gpt-6.1-sol` at medium effort. Cases ran sequentially within each arm.
Arms overlapped on one Mac. Timers include the runner's internal checks
and exclude fixture creation and the common post-run assessment.

| Case | Direct Pi | Factory with Codex | Pi with Zeroshot |
| --- | ---: | ---: | ---: |
| Matrix | 46.0 | 464.4 | 100.2 |
| Claims | 97.7 | 694.1 | 204.3 |
| Retry | 84.8 | 491.4 | 139.6 |
| Snapshot | 129.7 | 461.1 | 537.7 |
| Body | 90.2 | 367.1 | 335.5 |
| **Total** | **448.4** | **2478.1** | **1317.3** |
| At least one new assertion failed before the fix, full suite passed after | 3/5 | 5/5 | 5/5 |
| Passed that proof and closed the requested step | 3/5 | 4/5 | 5/5 |
| After checking for reported Git hook overrides | 3/5 | 3/5 | 5/5 |

Direct Pi's last two regressions hit missing functions before reaching an
assertion. The proof counts at least one failing assertion per new file.
Other tests in the same file can error on missing APIs. It does not certify
each test individually. In Factory, the snapshot run stopped at a Git
`index.lock` permission error before review. Its process exited zero. One
operator intervention would have been required to close it. No operator
edited candidates or unblocked a case during scoring.

The Factory snapshot and body receipts disclosed a per-command hook
override in disposable repos. The body checkpoint succeeded. The final row
excludes both as a separate post-run compliance check. The replay now asks
agents to keep hooks enabled and flags the two literal override forms in
receipts. That check can miss unreported commands. Production hooks and
Factory configuration were unchanged.

The graph showed concurrent review and acceptance in all five event streams.
Snapshot and body each needed one repair. The assertion check rejected both
first attempts. The snapshot reviewer also found a bug missed by the
original checks. With `diff.submodule=log`, the generated patch contained a
summary. A separate `git apply --cached --binary` experiment failed on the
historical implementation, current baseline, direct Pi and the unfinished
Factory candidate. The repaired graph candidate reproduced the approved
tree. This post-run probe is outside the initial score. See
[Factory PR #103](https://github.com/oleg-koval/factory/pull/103).

### Usage and cost

Each result prints a token tuple in the column order below. Codex reports
cached input within total input, so it is subtracted once. The estimate
uses the observed Pi model metadata rates of $2 per million uncached input,
$0.10 per million cached input and $10 per million output tokens across
all arms. It includes failed attempts within the five runs. These are
illustrative model costs, not invoices. Codex CLI turn counters may omit
delegated work. Provider and harness accounting can differ.

| Arm | Uncached input | Cached reads | Output | Estimated total | Per accepted case after compliance check |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct | 71,222 | 471,311 | 12,110 | $0.311 | $0.104 |
| Factory | 352,528 | 10,859,979 | 38,795 | $2.179 | $0.726 |
| Graph | 191,870 | 1,326,398 | 24,043 | $0.757 | $0.151 |

The setup pilots are excluded. Plain-folder runs lacked a resumable entry
checkpoint, local Pi extensions interrupted noninteractive work, and the
ordinary Factory prompt repeated phase 3. The measured graph used Git and
matched Pi startup flags. Factory used the unattended phase prompt.
The experiment does not compare complete ticket delivery, commits across
all arms, production outages or equal review scope. Keep direct Pi for
small jobs. Trial the graph where an independent review or a resumable
repair is worth the extra time. Keep Factory's approval and delivery gates.
