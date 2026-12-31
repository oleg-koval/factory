# Replay one Factory fix with Pi

For the three-way comparison with parallel review, repair and recovery, see the
[milestone experiment](MILESTONES.md).

This experiment takes one part of Factory's regression workflow. A Pi worker
edits a historical file. A separate Python probe checks the result. In Zeroshot
the probe runs as a script node, so a failed assertion routes to `proof_failed`
even when Pi reports success. The driver also checks the terminal result and
reruns the probe outside the graph.

Use a full Factory clone with Python 3.12. The offline check uses only Git and
the standard library. Run these commands in this directory.

```sh
python3.12 replay.py check
```

Each case must fail on the parent revision and pass on the historical fix.
The five cases come from three commits. They cover a truncated acceptance
matrix, unverifiable required workflows, in-place checkout selection, a closed
PR handoff, and overnight leaf accounting. GitHub observations are mocked.

## Run locally

Tested with Zeroshot 19.0.0 and Pi 1.12.0 on macOS. Put both on PATH.
Use a model listed under **openai** in `pi --list-models` and authenticate that
Pi provider. Zeroshot 19 rejects `openai-codex` as a Pi provider. The two
provider names can have different credentials and billing.

```sh
python3.12 replay.py validate
python3.12 replay.py direct --model "$MODEL" --case matrix
python3.12 replay.py graph --model "$MODEL" --case matrix
```

Validation spends no model tokens. The last two commands make live model calls.
Omit `--case matrix` to run all five. Both paths use medium effort and the same
task text. Direct Pi disables extensions and skills. Zeroshot supplies its own
agent instructions, tool configuration and output protocol. Active Memory and
postmortems are disabled to avoid cross-run learning.

Run only on a trusted development host. Temporary directories keep edits away
from your checkout but provide no sandbox. Pi has local tool access and the
probe executes generated Python as your user. The driver deletes temporary
fixtures on exit. Zeroshot retains local run history. The graph has no Git
delivery step and does not change the Factory runner, approval flow or gates.

This measures a single implementation attempt and a focused regression probe.
It cannot establish whole-ticket quality, cost savings, recovery, or readiness
to deliver a PR.

## First local run

One observation per case, in seconds, with `gpt-6.1-sol`. Both paths passed
all five probes. Each timer covers the invocation, including the graph's
script node and excluding the independent recheck. The paths overlapped
briefly on the same host. These numbers include model latency and different
tool settings, so they cannot isolate engine overhead.

| Case | Direct Pi | Pi in Zeroshot |
| --- | ---: | ---: |
| Matrix | 30.9 | 39.0 |
| Workflow | 11.2 | 41.8 |
| Checkout | 23.2 | 38.0 |
| Handoff | 29.7 | 62.8 |
| Budget | 8.6 | 42.9 |
| Total | 103.6 | 224.5 |

A script-only control replaced Pi with a successful no-op on the broken
matrix. Zeroshot exited 1 with `proof_failed`. A separate live repeat of
the budget case passed in 49.6 seconds.
