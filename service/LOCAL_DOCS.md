# Local Pi usage-note pilot

This is opt-in. The existing worker serializes all jobs. The only approved
target is the Usage section of service/README.md in oleg-koval/factory.
A prompt is public-bound input. Do not send secrets. Only submit through a
trusted, isolated operator account. The normal implementation provider and
subscription sessions are unaffected.

## Setup

1. Install jobs.py, metrics.py, pilot.py, publish_docs.py and the matching README.md from
   service/ in /opt/factory-jobs/service, root-owned. Keep a backup. Stop
   admission and let running jobs finish before restarting factory-jobs.
   SQLite adds a pilots table on startup. Pending instructions persist there.
2. Run an operator-approved, cloud-disabled local Ollama on 127.0.0.1:18461
   with qwen2.5-coder:7b installed. Keep the model outside the worker cgroup.
   Pi gets an empty HOME, an ephemeral local-only provider, no tools, extensions,
   MCP, skills or context files. It sees a public Usage excerpt and the instruction.
   Generation times out at 300 seconds. A temporary Git index contains the one
   allowed file. The worker checks scope, whitespace and constrained prose.
   Draft review is still required for meaning and factual accuracy.
3. Only after approving public draft publication, install an empty root-owned
   /etc/factory-jobs/local-docs.enabled. Require trusted host processes, private
   socket access and the owner-only Fleet console. The local pilot is distinct
   from the paid API provider and does not change model_configured.
4. On the trusted Mac, use a reviewed copy of pilot.py and publish_docs.py
   outside writable checkouts. Run python3 -IB publish_docs.py publish-one
   via an operator LaunchAgent with gh and tailscale on PATH. It needs GitHub
   permission for contents and draft PRs on that repository. It claims at most
   one ready item. Never run this script from a task checkout. The publisher
   verifies the file digest, reconstructs the edit locally, creates a new
   branch, checks the GitHub comparison and opens a draft. It cannot merge.
   Keep the Mac online for publication.

## Recovery

Pause holds publication only. Cancel stops local generation or discards a
verified patch before claim. Retry creates a fresh run for a failed or stopped
job. Local success means verification succeeded. Only the PR link proves delivery.
If the README digest changes before the first GitHub write, the job is blocked.
Refresh the reviewed worker README from main before retrying with a new run.
A crash after claim deliberately leaves Publishing. Inspect the matching
factory-pilot/docs-* branch and PR before any manual reconciliation. Never
blindly reset or replay a claimed run. Remove the enable file to stop new
admissions and claims, stop the publisher, drain jobs, then restore the
previous service files and restart. Already claimed work needs separate
reconciliation. Do not delete the ledger on rollback.

Check service/Handoff.tla with TLC using Handoff.cfg. The model covers one
request and one durable claim, with arbitrary holds and cancellation before
claim. It assumes a single create attempt per claim and durable local commits.
Weak fairness of verification, claim and publication gives eventual completion
or an explicit stop when holds eventually clear. A publisher crash is a stop,
not an automatic retry. Queue.tla covers the separate single-worker invariant.

## Host service and publisher

Install factory-local-model.service under /etc/systemd/system after placing the
verified Linux CPU binary and libraries under /opt/factory-ollama/{bin,lib}
and the checksummed model under /opt/factory-ollama/models. Keep binaries and
model files root-owned. For Ollama 0.40.25 include bin/ollama,
lib/ollama/llama-server and lib/ollama/*.so* and pre-create models/manifests-v2
before starting with a read-only model directory. Run systemctl daemon-reload and enable the local
model service. Check the loopback endpoint for the expected model. Never
expose that port to the network. The shared i5 requires trusted local users.

The Mac publisher command is python3 -IB publish_docs.py publish-one. Use
an absolute interpreter and script path in launchd, with a 60-second
StartInterval and no embedded credentials. Leave ProcessType at the launchd
default. Background scheduling caused GitHub and Tailscale timeouts on the
operator Mac. Verify an idle invocation exits successfully before enabling. Only the publisher uses the Mac
login. Remove the LaunchAgent and disable factory-local-model.service when
retiring the pilot. The instruction may be reflected in the public PR.

## Optional status repair

The shared worker and trusted publisher both require regression.py alongside
pilot.py, even for documentation. Keep local-docs.enabled as the master switch.
For this one additional task install the three files named by regression.PINS
from Factory 29fbd082908060182c4b6f5da514230c8e7fb00e under /opt/factory-jobs,
preserving their relative paths. Verify the SHA-256 values before enabling.
Use Python 3.12+ with the standard library. The operator must explicitly
approve public code drafts before creating /etc/factory-jobs/status-regression.enabled
as an empty root-owned file. Remove it to stop new code admissions and claims.
Reconcile an existing claim before rollback.

The console sends a nonce, never executable input. One active or successful
code job consumes the task. A stopped attempt can be retried under a fresh
code ID. The worker tests copies in a temporary directory, using isolated
Python with an empty environment except TMPDIR and 15 seconds per suite.
Only the pinned source, test, template, trusted regression and three literal
handler choices may run. This isolates files, not arbitrary programs. Do not
extend it to arbitrary code without a separate execution sandbox.

Both hosts require the original status suite to pass, two specific oversized
integer failures with the added test, and the complete revised suite to pass.
The Mac reconstructs the patch against a pinned main snapshot before writing
a single commit and a public draft for scripts/status.py and tests/test_status.py.
Review before merging. Changes to any pinned input require a new review.
