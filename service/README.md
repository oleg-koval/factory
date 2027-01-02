# Private Factory jobs

Run one trusted operator's jobs on one Linux host. The server and its single
worker thread share SQLite. A Unix socket owned by the operator provides access.
Use SSH to invoke the client. Never forward the socket to untrusted clients.

For AgentOS setup and reviewed regression drafts, see [Agent access and learning](agents.md).

For local Pi repairs with repository and test allowlists, see [Sandbox repairs](SANDBOX.md).

## Private text tasks

Install assistant.py and investigation.py beside jobs.py and the local Pi runtime. Enable with
the root-owned /etc/factory-jobs/local-answers.enabled flag. Removing the
flag blocks new and queued work. In-flight generation is time bounded.
The console submits a plan, review or investigation with a 60, 180 or 300
second inference limit and up to 4,000 characters. Project is a label by default. Pi uses local Qwen with
tools disabled in a temporary directory. No publication occurs.
Requests and answers persist in the private SQLite ledger. Keep secrets out.
The trusted socket can retrieve successful answers by job number. Job history
and metrics contain no prompt or response text.

## Optional read-only investigation

On a trusted Mac at a verified public Factory commit, run
`python3 -I service/investigation.py /tmp/factory-source` with a fresh output path.
Check HEAD against the upstream commit and review the exported files before
enabling. The sparse checkout contains only the five service files in
investigation.FILES and a manifest. Git reads regular blobs at HEAD without
checkout filters, uncommitted changes, .git, hooks or credentials.

Install as /etc/factory-jobs/investigation with root:factory-jobs ownership,
0550 directories and 0440 files. Keep the parent root-controlled. Stage a
complete new directory and rename it into place. Remove the directory to
disable. A changed or missing profile blocks queued investigations and
withholds in-flight results. Removal does not interrupt inference or erase
earlier answers. No network fetch takes place on i5.

For oleg-koval/goose-owner, run the same trusted exporter by absolute path
from that verified checkout with `--repo oleg-koval/goose-owner`. Install at
/etc/factory-jobs/investigation-goose-owner with the same permissions.
Only git-receipt and control/control.py are exported as data. Each profile
can be removed independently. Old Factory manifests remain supported.

Plan, Review and Investigate can opt in. Each job verifies the pinned checkout and
selects up to four 14-line blocks by keyword overlap within 5200 bytes.
Tool-free Pi receives just those excerpts and the question in an empty
workspace. Source text is untrusted. Answers may quote it and are retained
privately alongside the revision and the ranges supplied. Those references
record the model input, not a guarantee of accuracy. Use precise names.

## Review a task with your subscription

Use your own Linux terminal as the trusted operator, outside the queue.
Install Pi in `/opt/factory-tools` and Claude Code in `~/.local/bin`.
Sign in through Pi's `/login openai` with ChatGPT or through Claude Code
with a personal Pro or Max account. Install the launcher from a reviewed checkout.

```sh
install -Dm700 service/subscription.py "$HOME/.local/bin/factory-subscription"
~/.local/bin/factory-subscription status
# Routine work with gpt-6.2-sol at medium thinking
~/.local/bin/factory-subscription pi
# Deeper review with gpt-6.3-astra at high thinking
~/.local/bin/factory-subscription pi astra
# Or start native Claude Code with Opus 5.6 (claude-opus-5-6)
~/.local/bin/factory-subscription claude
```

Choose one session and paste only a reviewed, sanitized milestone or diff.
Review the response before using it. The launcher starts in a temporary
directory with tools disabled. It sends no prompt and accepts no job input.
Use a trusted account and host. This is an interactive client, not a sandbox.
Keep custom provider settings and API keys out of this profile. Check your
plan and disable extra usage before submitting anything. Login status cannot
verify remaining quota or guarantee a zero bill.

The worker still requires its own [provider policy](provider.md).
Its `model_configured` flag excludes personal logins. Never copy login files
to the service account or expose the launcher through the job socket.

## Usage

On the host, run the following from the installed Factory directory.

```sh
python3 service/client.py health
python3 service/client.py submit check-1 proof
python3 service/client.py get check-1
python3 service/client.py submit runtime-1 preflight
```

The protocol is one newline-terminated JSON object per connection, at most
49152 bytes. For example, `{"op":"submit","id":"check-1","task":"proof"}`.
Health reports counts, concurrency and provider readiness. Preflight checks
Pi version and the Zeroshot graph without spending tokens. Proof runs the
terminal gate examples. Each ID identifies one job forever. Repeated submissions
return its state and history. Changing the task for the same ID is rejected.

Preflight checks verify the Pi version and Zeroshot graph, while proof tests completion rules. These checks are independent; running one does not affect the other. Neither preflight nor proof calls a model.

### Find a registered milestone ID

If the original pack ID is missing, an operator with read access to the private
registry can recover it on the worker using the reviewed milestone slug, full
Git commit and task. Run from the installed Factory directory with Python 3.11+.

```sh
python3 -IB service/approval_id.py "$slug" "$head" implement
```

Use `inspect` for an inspection pack. This reads the registry locally and
prints only the ID after verifying the manifest and bundle. It cannot register
or submit work. If several packs match, consult the original review record.
Lookup scans all manifests to detect duplicates and hashes just the matching
bundle. Invalid JSON produces a warning on stderr. An unreadable entry stops
lookup because it could hide a second valid approval. Resolve access with the
operator before retrying. Confirm the exact brief, model and budget before
handing the ID to the agent.
If no pack exists, follow the registration steps below. Share only the ID.

### Register one approved milestone

Use a clean, trusted phase 4 linked checkout. Commit any required test fixtures
first. Pass the original approved scope hash from outside the checkout.
The pack contains the **entire reachable Git history**, plan documents, receipts and state.
Keep it private. Do not pack secrets, untrusted forks, submodules or LFS dependencies.

```sh
id=$(python3 "$FACTORY/service/pack.py" "$slug" "$approved_scope_sha256" "$out")
```

This creates an inspection job. To authorize implementation, review the exact
brief, budget and model and add `--brief reviewed.txt --model "$model"` to
the pack command. Inspect the JSON before registration. Transfer both files
privately and check the approval file digest against the original ID. As the
operator on the server, stage the files on the registry filesystem and publish
the manifest last. From the directory containing the pair, run

```sh
echo "$id  $id.json" | sha256sum --check - &&
registry=/etc/factory-jobs &&
stage=$(sudo mktemp -d "$registry/.pack.XXXXXXXX") &&
sudo install -o root -g factory-jobs -m 0640 "$id.bundle" "$id.json" "$stage/" &&
sudo mv -T "$stage/$id.bundle" "$registry/$id.bundle" &&
sudo mv -T "$stage/$id.json" "$registry/$id.json" &&
sudo rmdir "$stage" &&
python3 /opt/factory-jobs/service/client.py submit "$id" inspect
```

Submit `implement` instead for the explicitly authorized implementation pack.
The server binds the action to the approval digest. Model work defaults to
disabled. Follow [Private model access](provider.md) for credential isolation,
budget policy and restricted network access. The sandbox cannot contact the
provider directly. The host relay handles authorized requests. Use only
trusted repositories and reviewed input.

These milestone packs run the existing linked-worktree and scope checks. Implement runs only
the phase 4 implementation helper. A successful job means that step exited
successfully. Factory still owns regression proof, commits, review and delivery.
Treat all artifacts under `/var/lib/factory-jobs/work/ID` as untrusted.
Review a copy in a disposable offline VM without credentials, mounting the job
directory at `/job`. Inside the VM check `/job/route`, then use `git diff HEAD`
and `git status --short` in `/job/work`. Never run Git against a job on the host.
Repository configuration can execute helpers. Archive
needed evidence and remove completed work directories manually to bound disk use.

## Install and roll back

On Debian with systemd, Python 3.12+, Git and unprivileged user namespaces,
install a reviewed copy of `scripts`, `proof/terminal-gate` and `service` under
`/opt/factory-jobs`, root-owned and executable where applicable. Use
`/opt/factory-tools/bin` for Node 22.22.3, Bubblewrap, Zeroshot 19 and bundled
Restic. Install Pi 1.12 under `/opt/factory-tools/node_modules`. Verify
distributions and keep tools root-owned. Adapt SocketUser for the SSH operator.

```sh
sudo install -D -m 0644 service/factory-jobs.conf /etc/sysusers.d/factory-jobs.conf
sudo systemd-sysusers /etc/sysusers.d/factory-jobs.conf
sudo install -d -m 0755 /etc/factory-jobs
sudo install -m 0644 service/factory-jobs.socket service/factory-jobs.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now factory-jobs.socket
```

The process has no capabilities. Systemd bounds the service to one CPU, 2 GiB
and 128 tasks, with private temporary storage. The server limits implement to 20
minutes and proof, preflight and inspect to 60 seconds. Bubblewrap mounts only the runtime,
one approval and bundle, one writable job directory and, for implementation,
the provider relay socket. Keep the queue on local
disk. Check `journalctl -u factory-jobs.service` for outcomes. For rollback stop
both units, disable the socket and restore the preceding release. Preserve
the database, approvals and work directories. Reconcile interrupted jobs manually.

## Observe the queue

Start the updated service first to initialize its tables. From
`/var/lib/factory-jobs`, run the exporter under an account with read access to
the database. Keep it separate from the provider credentials.

```sh
python3 -IB /opt/factory-jobs/service/metrics.py --print
python3 -IB /opt/factory-jobs/service/metrics.py "$BIND_IP" "$PORT" "$SCRAPER_IP"
```

Bind only on a trusted private network. Restrict the firewall to the scraper.
The HTTP listener serves `GET /metrics` to that single IPv4 peer. It ignores
forwarded addresses. Scrape at 30-second intervals and provision
[Factory jobs](dashboard.json) in Grafana with the Prometheus data source UID
`fleet-k3s`. Use a single exporter per database. Stop the exporter and remove
the scrape target and dashboard to roll back.

The dashboard shows lifetime counts and means as of the selected end time.
A dash indicates missing observations. Estimated costs and tokens include only
settled requests. Unsettled reservations remain separate. Queue retries count
extra starts for the same ID. Duplicate submissions and model requests are
not queue retries. Historical inspections without recorded routes appear as
unknown. Metrics exclude job IDs, prompts, arbitrary model names and paths.

Keep one worker until representative implementation runs establish reliable
recovery, success rates and sustained wait times. Review backlog over time
with `max_over_time(factory_jobs{kind="implement",state="queued"}[24h])`.
Proof, preflight and inspection jobs are checks. Exclude them from the capacity
decision. Any increase requires a separate review of queue isolation, budget
accounting and crash recovery.

### Capacity decision · 2026-12-29

**Keep one worker.** The live queue recorded 15 checks (12 passed, two failed,
one interrupted), a peak backlog of two and a mean wait of 170 ms. There were
no live implementation jobs or provider requests. Implementation latency,
reliability and cost per job remain unmeasured.

In a separate offline burst, four direct Pi jobs queued together. We reopened
the queue after claiming the first job but before dispatch. Resubmitting its ID
left it interrupted. The other three finished serially after waiting 0.002,
1.991 and 4.010 seconds. The simulated provider received three requests.
Paid spend was $0. This verifies recovery in that scenario. Revisit parallelism
when real implementation traffic shows sustained queue pressure.

## Consistency

The jobs table is authoritative. Each transition and audit row commits together.
A process lock excludes another owner. A partial unique index permits one running
job. Systemd kills the unit's control group on restart. Startup interrupts a prior
claim without replay and resumes queued work. This gives at-most-once dispatch
per ID. An interruption can leave partial effects. Inspect them before authorizing
a new pack. No distributed locks, event replay or separate read model are needed.

Run `python3 tests/test_jobs.py`. Check the abstract protocol from this directory
with `java -cp /path/to/tla2tools.jar tlc2.TLC Queue`. Three job IDs, duplicate
requests as stutters, and weak fairness of worker advancement give 112 states
and 217 generated states with TLC 1.8.0. Checks cover exclusivity,
no replay and eventual exit from the queue assuming worker progress. The model
abstracts SQLite transactions, process termination and timeouts as atomic steps.
It does not prove OS isolation or completion of external effects.

## One attended dashboard request on the owner's Mac

Use a private Mac with the native Codex and Claude Code clients in
~/.local/bin and Tailscale SSH access to fleet@fleet-i5. Use Codex CLI 0.180.0
or a compatible release. The launcher checks for `--no-read-memories` and
`--no-subagents` before login. Older CLIs without those options cannot run tasks. Install the matching
Fleet console from #347 first. Check that app credits and extra usage are off.
Install with `install -m700 service/owner_session.py ~/.local/bin/factory-session`.
Keep i5 and the browser free of Mac credentials. No background agent is installed.

Review a text task or public issue on the dashboard. Run
`~/.local/bin/factory-session` in your Mac terminal, click **Run on Mac** within
five minutes and check the exact prompt, effort and recipients. Type RUN only
when approved. A selected Opus review sends the prompt and answer to Claude.
A model or login failure stops the request. The console retains the private
result until removal. No tests run and no repository is opened.

Auto requires a trusted JevKit installation in ~/.local/share/hermes-jev-skills.
It evaluates local rules only. Investigations and briefs over 1,200 characters
use Astra 6.3, shorter reviews use Sol 6.2 and shorter plans use Sol 6.1.
Explicit choices bypass JevKit. Default effort is high for Astra and Opus and
medium for Sol. Each CLI has a ten-minute timeout. A disconnect can leave
an uncertain provider outcome. Check usage before manually creating another
request. Never pass an API key or a credential to the dashboard.

### Attended receipt experiment for goose-owner issue 3

Use the Mac launcher above with `--receipt-lab`. Import the public issue,
choose Investigate, Astra 6.3, high effort and Opus review, then use **Run on Mac**.
Check the issue text and recipients before typing RUN. The launcher checks
the project and URL prefix. Treat the editable brief as untrusted.
Without this flag the normal text-only flow still applies.

Astra prioritizes three fixed cases. The worker runs them concurrently in
separate offline Bubblewrap namespaces with disposable Git fixtures. Only
two hash-pinned files from the repository enter each sandbox. The issue
and model can supply neither a shell command nor a repository path.
The runtime case switches optimization flags on the same Python interpreter.
The dependency case changes one imported module outside Git. The control
writes an unrelated cache file. The runner checks actual interpreter flags,
dependency versions, receipt status, checkout identity and exit codes.

The Mac validates the complete matrix before asking Astra for a report.
Opus independently checks the draft against the evidence. A revision request
allows one rewrite and a fresh review. Unresolved findings block publication.
Only the issue, fixed protocol, sanitized observations and review material
go to the native clients. At most three Astra and two Opus requests run
within a shared 24-minute budget. Review the private result yourself.
There is no publisher or repository write step.

On i5 use the existing Bubblewrap installation and a trusted administrator.
Export the two public blobs from goose-owner at
`3ee3692ede76d9dad53951b6bafcb123034ab54f` with
`git show "$revision:git-receipt"` and `git show "$revision:control/control.py"`.
Install them under `/opt/factory-jobs/receipt-source/` preserving those names
and paths, root-owned with directories 0555 and files 0444. Install
`service/receipt_lab.py` under `/opt/factory-jobs/service/` as root, mode 0644.
Check as the unprivileged fleet user without calling a model.

```sh
python3 -IB /opt/factory-jobs/service/receipt_lab.py runtime dependency cache
```

To disable, omit the flag and remove only the installed receipt runner
and its two public blobs. No daemon or queue migration is involved.

For attended Astra fixes with Opus review, use [the implementation workflow](SANDBOX.md#attended-astra-implementation).
