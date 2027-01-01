# Factory

[![skills.sh](https://skills.sh/b/oleg-koval/factory)](https://skills.sh/oleg-koval/factory)

Your agent can write code. Factory makes it earn the word **delivered**.

Factory is an Agent Skill that turns a ticket, incident, or rough request into an isolated
software change with testable acceptance criteria, milestone reviews, proof receipts, and an
explicit terminal state. It runs on Claude Code and Codex.

![Terminal recording of the delivery gate blocking a false "delivered" claim, then passing an honest one.](docs/assets/factory-demo.gif)

_Redacted reconstruction of the gate; re-render with `vhs docs/demo.tape`._

Factory does not make an agent type faster. It changes what the agent must prove before it can
claim the work is finished.

[Website](https://factory.olegkoval.com/) · [Runnable proof](https://factory.olegkoval.com/proof/) · [Install](https://factory.olegkoval.com/install/)

## Why it exists

Factory is built from delivery failures that ordinary agent loops did not catch:

- A run called itself delivered with five unanswered questions and two partly met acceptance
  criteria. Factory now has an executable terminal gate and no "partly met" status.
- A test failed alone but passed inside its real file. Factory now requires the full file to fail
  before the fix, pass after it, then fail again when the fix is removed.
- An orchestrator approved its own fallback into the user's active checkout. Factory now creates
  an external worktree and only the user can accept in-place operation.
- Clean milestones broke an invariant across commits. Factory now reviews both each milestone
  and the whole branch, including callers and adversarial concurrency orderings.

The rules are not a checklist beside the workflow. The scripts enforce them.

## The run

Factory moves one phase at a time:

1. Intake: separate a reported symptom from evidence and write testable acceptance criteria.
2. Isolate: create a clean worktree and measure the existing baseline there.
3. Diagnose: reproduce the problem and name what remains unknown.
4. Plan: write the human plan and close blocking questions before code.
5. Build: lock approved scope, make a test suited to the change fail first, and verify each milestone's release checkpoint. See the [milestone workflow](references/phase-4-milestones.md).
6. Prove: remove the fix, rerun the test, scan the full changed files, and review the branch.
7. Stop: run the executable gate and issue one honest terminal state.

Terminal states are `ready-for-commit`, `pending-delivery`, `delivered`, `delivered-with-gaps`,
`blocked`, and `intentionally-unchanged`. The [delivery contract](references/delivery.md) defines
these gates. `pending-delivery` requires passed local gates and an open PR at the exact pushed
head with required checks pending or failing. `delivered` requires completed proof (all ACs met
and questions answered), green required checks on that exact head, and a merged PR or explicit
user acceptance of an open PR.

## Install for AI agents

The canonical public source is [`oleg-koval/factory`](https://github.com/oleg-koval/factory):

```bash
# Install the Factory workflow in the current repository for both agents
npx --yes skills add oleg-koval/factory -a claude-code -a codex -y
```

The [agent install guide](https://factory.olegkoval.com/install/) has the host-specific commands,
first-use examples, and the limits of what has been verified.

Public-source discovery and installation have been verified in a disposable repository; see
[`docs/install-verification.md`](docs/install-verification.md).

Once installed:

```text
Claude Code: /factory consult <request>
Codex:       Use .agents/skills/factory/SKILL.md specifically, then consult <request>.
```

### Connect to a private Factory worker

Use [factory-status](skills/factory-status/SKILL.md) to check health or look up a job.
Use [factory-submit](skills/factory-submit/SKILL.md) to queue authorized checks and
registered work. The [MCP setup guide](service/agents.md#connect-over-mcp) covers
both skills and the read-only default. Installing skills alone grants no worker access.

## Install telemetry

`npx skills add` runs the [skills CLI](https://github.com/vercel-labs/skills), which sends
anonymous install telemetry to [skills.sh](https://skills.sh) to rank skills on its leaderboard. An install event contains the
repository name, skill names and file paths, target agents, the agent running the CLI if detected,
global or project scope, CLI version, whether it ran in CI, and any JSON you pass with `--metadata`.

To opt out, set `DISABLE_TELEMETRY=1` when you install:

```sh
DISABLE_TELEMETRY=1 npx --yes skills add oleg-koval/factory -a claude-code -a codex -y
```

`DO_NOT_TRACK=1` works too. To opt out of every install, set either variable in each environment
that runs installs. A shell profile covers your interactive shells, but not CI jobs. Either variable
also skips the CLI's security audit lookup, unless you pass `--audit`.

## Inspect run progress

Run the installed `scripts/status.py` with `"$slug"` as a separately quoted argument; its path is
`.agents/skills/factory` in Codex and `.claude/skills/factory` in Claude Code. Add `--json` for
JSON output. Append `progress.jsonl` events on assignment, result, gate, blocker and
delivery changes. Running needs a recent runtime observation; CI needs a timestamp under 24 hours
old and a SHA matching the remote SHA. Corrupt or missing data stays unknown, pending roadmap ACs
are listed separately, and a slice terminal does not prove roadmap completion.

The Codex skill picker may show a user-wide skill with the same name as the project-local one. The
path-directed prompt avoids relying on ambiguous name selection and was verified to load the
project-local copy. `$factory` is a shorter alternative only when there is no same-name conflict;
the interactive picker's duplicate-name behavior remains unverified. See the [install verification
record](docs/install-verification.md).

The command above installs project-local skills in the current repository. A global `-g`
installation is also supported by the installer, but has not yet been independently verified
for Factory; see the [install verification record](docs/install-verification.md).

Use `consult` to get the CTO view without writing files. Start a full run with a ticket id,
Sentry URL, or plain-language request. Use `resume <slug>` to continue a gated run.

[Configure the opt-in unattended dispatcher](references/dispatcher.md).

## Inspect the machinery

- [`SKILL.md`](SKILL.md) is the compact operating contract.
- [`references/`](references/) holds one phase at a time so context stays bounded.
- [`scripts/gate.py`](scripts/gate.py) decides whether a phase or terminal claim is allowed.
- [`scripts/scope_lock.py`](scripts/scope_lock.py) seals approved plans and detects unreviewed scope changes.
- [`scripts/deferred_ideas.py`](scripts/deferred_ideas.py) records optional ideas and links actionable ones at an attended GitHub Issues handoff.
- [`scripts/change-scan.sh`](scripts/change-scan.sh) expands review beyond diff hunks.
- [`tests/check.sh`](tests/check.sh) watches the gates fail as well as pass.
- [`proof/terminal-gate/`](proof/terminal-gate/) is a runnable redacted specimen showing a false
  delivery claim blocked and the corrected state passing.
- [`proof/case-studies/terminal-state-mismatch/`](proof/case-studies/terminal-state-mismatch/)
  reproduces a real gate bypass against the pre-fix commit and preserves its before/after output.
- [`proof/case-studies/hydration-warning/`](proof/case-studies/hydration-warning/) summarizes a
  full Phase 0–6 Factory run on the site, with public browser tests, merged PR, deployment, and
  explicit evidence limits.
- [`proof/manifest.json`](proof/manifest.json) is the machine-readable claim-to-artifact map used
  by `python3 scripts/verify-proof.py`.
- [`docs/demo-script.md`](docs/demo-script.md) and [`scripts/demo.sh`](scripts/demo.sh) turn the
  committed gate artifacts into a deterministic three-minute guest-demo path.
- [`docs/install-verification.md`](docs/install-verification.md) records the tested local
  installation boundary for Claude Code and Codex.
- [`docs/product-brief.md`](docs/product-brief.md) states the product claim and its evidence boundary.
- [`docs/how-it-works.md`](docs/how-it-works.md) is the canonical public narrative for Factory's
  seven delivery gates and six terminal states.
- [`docs/podcast-brief.md`](docs/podcast-brief.md) positions the proof as a timely follow-up to
  Greg Isenberg's recent software-factory episode; it is staged and has not been sent.
- [`docs/essay-right-to-say-not-delivered.md`](docs/essay-right-to-say-not-delivered.md) is the
  evidence-backed source for the launch essay promised by the product brief.
- [`docs/author-profile.md`](docs/author-profile.md) stages a source-bounded personal-brand page
  from Oleg's public portfolio while keeping first-person outreach claims approval-gated.
- [`docs/seo-spec.md`](docs/seo-spec.md) and [`docs/seo-routes.json`](docs/seo-routes.json) define
  the validated search, metadata, crawl, and evidence contract for the site.
- [`SECURITY.md`](SECURITY.md) states the skill's real permission boundary, enforced controls, and
  the private-reporting gate required before publication.
- [`CHANGELOG.md`](CHANGELOG.md) ties product rules to the failures that changed them.

Follow the [contributor setup](CONTRIBUTING.md#run-the-checks), then run the same gate used by CI:

```bash
zsh tests/check.sh
```

## Evidence status

The structural suite passes on the current working tree, public-source project-local installation
was verified on 2026-09-28, Claude Code project-local `consult` was verified on 2026-09-23, and one
full Factory run on this codebase is documented. A 2026-09-28 Codex check found a same-name
user-wide skill was selected instead of the project-local copy. `factory.olegkoval.com` is live.
Independent adoption, performance outcomes, and a complete cross-provider run are not claimed.

Built by [Oleg Koval](https://olegkoval.com/).

See [private Factory jobs](service/README.md) for a single-worker queue and SSH client.

### Optional phase 4 implementation with Pi

In a trusted linked worktree with a sealed version 2 local plan, set
`FACTORY_PI_MODEL` for automatic routing of attended step b. Use Pi 1.12 with
OpenAI authentication and Zeroshot 19 for reviewed work. Preview the choice first.

```bash
export FACTORY_PI_MODEL=gpt-6.1-sol
/absolute/factory/scripts/run.sh "$slug" --runner codex --dry-run
/absolute/factory/scripts/run.sh "$slug" --runner codex --max 1
```

A light feature or refactor with only M1, explicit `risk: low` and no INV IDs uses
one direct Pi launch. Other plans, including missing risk labels, use a Pi worker
and two parallel reviewers via Zeroshot, up to three attempts. The original
`FACTORY_ZEROSHOT_MODEL` takes precedence and forces review. Unset both variables
for the usual implementer. Codex or Claude coordinates the session. Factory keeps
regression checks, commits, budget accounting and delivery. Routing never retries
a failed graph on the cheaper path. Inspect the worktree and receipts on failure.

Set `FACTORY_PI_BIN` to an absolute path for a custom installation. Otherwise
Factory checks `~/.pi/agent/bin/pi` before PATH and validates the CLI and OpenAI
readiness before charging a leaf. A sandbox that denies Pi profile locks gets a
private temporary profile without global extensions. Use a writable dedicated
`PI_CODING_AGENT_DIR` if you require those extensions. The temporary profile uses
an environment API key or the current OpenAI access token without refresh authority.
Renew expired credentials outside the sandbox. Model network access and writable
Zeroshot state are still required. Each launch consumes usage. Preview plans and
overnight execution are unsupported.

For recurring verified causes, see the [receipt analysis and regression workflow](references/improvement-pilot.md).

### Overnight steps (opt in)

To try it safely first, follow the [worked example](docs/overnight-example.md).

Use a dedicated clone outside temporary directories with reflogs enabled. Choose
the branch factory-night/SLUG/work at isolation. After attended intake and
plan approval through phase 3, run from the isolated
linked worktree. Keep the approved scope digest outside the agent workspace.

```sh
slug=demo
pin=$(shasum -a 256 ".factory/$slug/scope-lock.json" | cut -d' ' -f1)
python3 /absolute/factory/scripts/overnight.py "$slug" "$pin"
# Add --step for one local Codex session.
```

The last JSON line is the receipt. Only ready permits another step. A review
means phase 5 passed and still requires attended phase 6. Reconcile blocked
runs before retrying. Use Fleet's goal scheduler for timeouts and stall limits.
Use a trusted dedicated worker without publishing credentials or external
tools. Workspace-write also receives the linked Git directory, object store and the
per-goal ref and reflog directories. Do not share the clone with unrelated work.
Validate local commits on the target sandbox before relying on milestones.
Never loosen isolation to force progress. Do not edit the run concurrently.

Overnight mode accepts local-only plans. A sealed plan with a preview
checkpoint returns to attended Factory even if a worker wrote a verification
receipt. Leave at least three leaf slots for admission. Before every spawn,
including retries, the orchestrator must reserve one leaf with
`python3 /absolute/factory/scripts/charge.py .factory/SLUG/state.json leaves`.
Do not spawn if reservation fails. This replaces the ordinary post-spawn
increment. The CLI relies on the orchestrator following this dispatch protocol.

An interrupted or failed step can leave a `factory-night-SLUG.pending` marker
under `git rev-parse --git-common-dir`. It records the pre-step revision.
Confirm the worker stopped, compare HEAD and the diff with the marker, and
reconcile milestone commits, receipts and budget in attended Factory. Only
then remove that run's marker and recheck without `--step`.
