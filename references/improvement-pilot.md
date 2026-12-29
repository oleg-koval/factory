# Manual improvement pilot

This is an opt-in closeout practice, not a new phase gate. It uses the existing
append-only `receipts.md` table and the normal Phase 2, 4, 5 and 6 criteria,
approvals and publication rules. Do not change receipt columns, `state.json`,
progress-event shape, dispatch, or normal phase behavior for this pilot. Record
an intent or a dry run as such; neither is evidence of real cohort outcomes.

## Setup and boundaries

Before collecting runs, pin the same Factory skill revision for baseline and
pilot and confirm it supports `status` and progress events. Compare runs from
the same repository and risk class, with the same workflow mode and review
capacity. Use six baseline runs and six pilot runs. If existing baseline
receipts lack required measurements, collect a prospective six-run baseline;
do not fill gaps from memory. The sole pilot change is the manual recurrence
closeout below. Baseline runs collect measurements only; they do not trigger
this pilot's follow-up practice. Existing defect handling and delivery gates
still apply. Do not include the Contax practice in these runs.

Keep the existing Phase 5 acceptance criteria and all approval and publishing
rules in force. A pilot replay supplements normal proof; it never substitutes
for a required test, milestone, review, gate, or human approval.

## Toyota: close one confirmed cause

At closeout, attribute a cause only when evidence identifies the failure
mechanism and its earliest reliably observable phase. Similar error text is not
enough. A run is the unique `.factory/<slug>` run directory. Count at most one
occurrence of a given cause in a run, however many retries or repeated messages
it contains.

To find candidates, run `python3 <skill-dir>/scripts/lessons.py .factory/*/`
on trusted run directories with receipts from one repository. Pass explicit run
paths for archived worktrees. It returns cause IDs and slug:line references,
counting each slug once. Verify the referenced evidence and any corrections
before acting. The report neither edits files nor opens issues.

Open one owned follow-up when the same confirmed cause occurs in two distinct
runs, or when a confirmed defect is found after Factory marked an acceptance
criterion met. If both conditions apply, still create only one follow-up for
that cause. Link every source run and receipt, assign one owner, and state the
smallest change to an existing check or instruction plus the proof that will
show it works. If a follow-up already exists for that cause, link it and add
the new evidence; do not create a duplicate.

For a confirmed recurrence, use Phase 5 regression proof on the follow-up.
When approved in scope, add or update one entry per cause in the target
repository's `docs/factory-lessons.md`. Include affected paths, mechanism,
prevention rule, test ID, owner and safe evidence references. Keep private
receipts and credentials out. Recheck that test at the next applicable intake.
If outside scope, keep the proposal in the follow-up.

For pilot runs, append a closeout row to the existing `receipts.md` table. Put
the following fields in its `result` cell, separated by semicolons; use
`unknown` when evidence is unavailable and `n/a` when a field does not apply.
The Sony per-run row below already records run and first-pass outcome, so do
not duplicate those fields here. Baseline rows use only the Sony measurement
fields and never open pilot follow-ups.

```text
cause=<cause-id|none>; occurrence=<1|0>; evidence=<phase and receipt locator|unknown>; escaped_after_pass=<yes|no|unknown>; follow_up=<id and linked source runs|none>; owner=<name|n/a>; replay=<failure-caught-at phase; valid-control result|pending|n/a>
```

Use one stable cause ID for the same confirmed mechanism across runs. `occurrence=1`
means this cause was confirmed in this run; `0` means it was not. For a cause
with a follow-up, its single follow-up receipt must name all source run slugs,
receipt timestamps or row commands, one owner, the earliest detection point,
the proposed minimal change, and the replay proof. Append later findings as new
receipt rows; never rewrite an earlier row.

Copy this into one additional receipt row for the follow-up itself:

```text
follow_up=<id>; cause=<cause-id>; sources=<slug@receipt locator,...>; owner=<name>; earliest_detection=<phase>; smallest_change=<existing check or instruction>; replay=<failure caught at phase; valid control result>; next_run=<slug|pending>
```

Replay the original failure against the original workflow, then repeat with the
proposed correction. Record where the corrected workflow catches it and show a
valid counterpart still advances. Also check the next applicable real run for
recurrence. Record replay and next-run evidence separately; do not claim that a
manual example is a real user run.

### Manual closeout decision examples

These examples demonstrate the recording rule only; they are not cohort data.

| Receipt inputs | Correct closeout action |
|---|---|
| Run `alpha` has three retries with the same confirmed cause `C-1`; no second run is affected. | Record one `C-1` occurrence for `alpha`; do not open a recurrence follow-up yet. |
| Run `beta` has the same error text as `alpha`, but evidence shows an unrelated cause. | Give it a different cause ID (or `none` if unconfirmed); do not count it as a `C-1` recurrence. |
| `alpha` and `gamma` confirm `C-1`, and follow-up `FP-1` already links both with owner `A`. | Keep one `FP-1`; append/link evidence if needed. Do not open another follow-up or add a second owner. |
| A confirmed acceptance-criterion defect is found after a pass in `delta`. | Record `escaped_after_pass=yes` and open one owned follow-up, even without a second affected run. |
| A replay shows the original failure, the correction catches it earlier, and a valid control still advances. | Record both replay outcomes and the detection phase. The valid control is not a recurrence or new blocker; verify the change again on the next applicable run. |

## Sony: compare six baseline and six pilot runs

Report all twelve runs individually. Use one Sony measurement row per run in
the existing receipt table, with these fields in the `result` cell:

```text
cohort=<baseline|pilot>; run=<slug>; risk=<class>; mode=<workflow mode>; review_capacity=<value>; phase5_first_attempt=<pass|fail|not-reached>; post_pass_defect_7d=<n/a:no-pass|none after complete window|confirmed:cause-id|window-incomplete|unknown>; intake_to_first_phase5_pass=<duration|not-yet-passed|unknown>; review_wait=<duration|unknown>; blocked_time=<duration|unknown>; model_cost=<amount or tokens|unknown>; human_review=<minutes|unknown>; recurrence=<cause-id@run and detection phase|none|unknown>
```

The pilot owner summarizes the twelve runs and decision in the existing
`.factory/<pilot-slug>/report.md`, with a receipt path and timestamp or row
command for each run. This is supplemental to the required Phase 6 report
contents; do not create a new report type. Use a consistent cost unit across
both cohorts (model spend or tokens); do not
convert missing values to zero. For a run with a Phase 5 pass, a seven-day
defect window that has not elapsed is `window-incomplete`, not `none`; use
`unknown` if the window status or evidence is unknown. Use `n/a:no-pass` when
there was no Phase 5 pass, and `none after complete window` only after all
seven days have been observed. A run without a pass is `not-yet-passed` for
speed; if it passed but timestamps are missing, speed is `unknown`, not
unfinished. Keep runs that have not passed visible separately from completed
speed measurements. Report first-pass yield as passes divided by Phase 5 first
attempts, alongside all six run outcomes and the not-yet-reached count. If
there are zero first attempts, yield is `unknown`, not zero. Report the median
intake to first Phase 5 pass for completed runs and count runs not yet passed
separately.
Keep review wait and blocked time separate when evidenced. Show model effort
for all runs, including retries and blocked work, and human review minutes as a
separate measure. State which fields remain unknown or incomplete.

Review individual runs before deciding. A run with a Phase 5 pass can be
recorded as having no post-pass defect only after its complete seven-day
observation window. Runs without a pass have no post-pass window to assess and
remain visible in the all-run outcomes. Do not claim there were no escapes or
keep the practice while any passed pilot run's window is incomplete or
unknown. Keep the receipt practice only if the pilot produces
a verified preventive change, first-pass yield holds or improves, and no new
post-pass defects are confirmed. Compare unfinished-run
counts before interpreting speed. For each effort measure that can be
verified, median model effort and median human review minutes per run must each
stay within its baseline. Report missing effort data before deciding; unknown
is not a pass. Six runs can show usefulness but provide limited evidence of a
durable performance change.

If the qualifying failure does not occur, or evidence is too incomplete to
make the decision, record “insufficient evidence” and make no permanent rule.
If the closeout step adds overhead without a verified improvement, stop the
extra closeout step and retain the normal delivery evidence and gates.

## Separate Contax follow-up pilot

Only after the Toyota/Sony recurrence pilot has been evaluated, a separately
opted-in pilot may move one interface check forward. Keep it outside the six
baseline and six recurrence-pilot runs so its effect is not attributed to the
recurrence practice. In that separate pilot, use the existing Phase 2
acceptance criterion and Phase 4 milestone: name the downstream owner, record
one real producer input and the consumer outcome at the first milestone, bind
the receipt to the tested commit, include a representative invalid or
incompatible input that fails for the expected reason, and rerun the valid
check in Phase 5. If the integration environment cannot run it, record the
existing evidence gap with its owner and resume condition. This is a future,
separate opt-in follow-up; it does not alter regular phases now.
