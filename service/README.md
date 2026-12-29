# Private Factory jobs

Run one trusted operator's jobs on one Linux host. The server and its single
worker thread share SQLite. A Unix socket owned by the operator provides access.
Use SSH to invoke the client. Never forward the socket to untrusted clients.

## Usage

On the host, run the following from the installed Factory directory.

```sh
python3 service/client.py health
python3 service/client.py submit check-1 proof
python3 service/client.py get check-1
python3 service/client.py submit runtime-1 preflight
```

The protocol is one newline-terminated JSON object per connection, at most
2048 bytes. For example, `{"op":"submit","id":"check-1","task":"proof"}`.
Health reports counts, concurrency and credential presence. Preflight checks
Pi version and the Zeroshot graph without spending tokens. Proof runs the
terminal gate examples. Each ID identifies one job forever. Repeated submissions
return its state and history. Changing the task for the same ID is rejected.

### Register one approved milestone

Use a clean, trusted phase 4 linked checkout. Commit any required test fixtures
first. Pass the original approved scope hash from outside the checkout.
The pack contains the **entire reachable Git history**, plan documents and state.
Keep it private. Do not pack secrets, untrusted forks, submodules or LFS dependencies.

```sh
id=$(python3 "$FACTORY/service/pack.py" "$slug" "$approved_scope_sha256" "$out")
```

This creates an inspection job. To authorize implementation, review the exact
brief, budget and model and add `--brief reviewed.txt --model "$model"` to
the pack command. Inspect the JSON before registration. Transfer both files
privately and check the approval file digest against the original ID. As the
operator on the server, from the directory containing the pair, run

```sh
echo "$id  $id.json" | sha256sum --check - &&
sudo install -o root -g factory-jobs -m 0640 "$id.bundle" "$id.json" /etc/factory-jobs/
python3 /opt/factory-jobs/service/client.py submit "$id" inspect
```

Submit `implement` instead for the explicitly authorized implementation pack.
The server binds the action to the approval digest. It rejects model jobs
when the credential is missing. To enable them, provision a dedicated provider
API key with limited spend via a systemd `LoadCredential=openai:/path/to/key`
drop-in and restart when idle. Do not copy interactive login tokens. The
provider key is available to implementation code and its subprocesses.
Only use trusted repositories and reviewed input. Apply network policy at the
host boundary before enabling model work. Inspect runs have no network.

Jobs run the existing linked-worktree and scope checks. Implement runs only
the phase 4 implementation helper. A successful job means that step exited
successfully. Factory still owns regression proof, commits, review and delivery.
Inspect the preserved `/var/lib/factory-jobs/work/ID/route` and `work/ID/work`
as operator. Paths inside the private mount namespace refer to `/job`.
To inspect changes use `sudo -u factory-jobs git --git-dir=/var/lib/factory-jobs/work/ID/repo.git/worktrees/work --work-tree=/var/lib/factory-jobs/work/ID/work diff HEAD`
and check untracked files separately. Treat job artifacts as untrusted. Archive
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
and 128 tasks, with private temporary storage. The server limits checks to 60
seconds and workspace jobs to 20 minutes. Bubblewrap mounts only the runtime,
one approval and bundle, and one writable job directory. Keep the queue on local
disk. Check `journalctl -u factory-jobs.service` for outcomes. For rollback stop
both units, disable the socket and restore the preceding release. Preserve
the database, approvals and work directories. Reconcile interrupted jobs manually.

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
