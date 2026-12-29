# Submit from AgentOS

For a trusted operator on an authenticated tailnet machine with Python 3 and
Tailscale SSH, install this single client from a reviewed Factory checkout.
Set the destination in the agent's trusted environment. Do not let a prompt or
tool argument change it. SSH access still grants the underlying account's
permissions. Give this client only to agents already trusted with that account.

```sh
install -Dm755 service/agent.py "$HOME/.local/bin/factory-job"
export FACTORY_HOST=operator@worker
factory-job health
factory-job submit check-1 proof
factory-job get check-1
```

For `inspect` and `implement`, use the exact approved digest as the ID and
follow [registration](README.md#register-one-approved-milestone) first. The
agent never transfers code, credentials or command text. A successful response
is JSON. Inspect the returned job state for completion. Exit 2 means invalid
arguments. Exit 1 means rejection, a transport problem or an invalid reply.
On timeout (30 seconds) or disconnect, use `get` with the original ID before
resubmitting. Never generate a fresh ID to retry. If necessary, complete the
identity check separately with `tailscale ssh "$FACTORY_HOST" true`.

# Propose a regression and a lesson

Use only trusted operator closeout receipts from one repository. Never read
job-controlled checkout files on the host. Review failure evidence in isolation,
verify the same mechanism independently for each incident, then record a row
in each run's trusted `receipts.md` per the [pilot](../references/improvement-pilot.md).
Replace ID with the registered job digest. Mark only real incidents as live.

```text
| now | 6 | reviewer | check | - | - | cause=wrong-route; occurrence=1; evidence=job:ID; cohort=live |
```

The operator attests the cause and cohort. The tool checks the job outcome and
the digest-bound approval's action and run slug. It counts only failed
implementation jobs from at least two distinct runs. Use a single confirmed
row per cause per run. Retries, copied receipts, inspections and proof jobs
cannot establish a recurrence.

Supply a sanitized minimal reproducer in `case.json`, for example

```json
{"cause":"wrong-route","mechanism":"Uppercase risk ignored","prevention":"Normalize before routing","path":"route.py","test_id":"test_uppercase","owner":"operator","input":{"risk":"HIGH"},"expected":{"review":true}}
```

Run on the worker host with read access to approvals, the jobs database and
these trusted receipts. Keep drafts private. Use a fresh output file.

```sh
umask 077
python3 -I /opt/factory-jobs/service/learning.py propose case.json runs/one runs/two > draft.json
```

The draft contains a JSON test fixture and proposed lesson. In an isolated test
environment, run the target code on `fixture.input` and pass its actual result
to the checker as `{"input":{"risk":"HIGH"},"actual":{"review":true}}`.

```sh
python3 -I service/learning.py check draft.json < replay.json
```

Require a regression mismatch on the original code and a match on the fix.
Check a valid control too. Add the executable test and sanitized lesson to a
review PR for the target repository. Include the failing and passing evidence,
owner and safe references. A human reviewer must verify those before merging
the test and the entry in `docs/factory-lessons.md`. This tool only emits a draft
and checks replays. It cannot publish a lesson or execute receipt text.
