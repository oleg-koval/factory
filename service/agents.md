# Use the private Factory queue from an agent

## Connect over MCP

Run the stdio server on a trusted machine with `uv`, Tailscale SSH and an
operator-approved route to the worker. It opens no listening port. The client
launching the server needs `tailscale` on its PATH. Keep destinations and
permissions in operator-controlled configuration, outside the target checkout.

From a trusted Factory release, install the two client files together in a fresh
directory and create an isolated Python environment.

```sh
umask 077
app="$HOME/.local/share/factory-jobs-mcp"
mkdir -p "$HOME/.local/share"
mkdir "$app" &&
  cp service/agent.py service/factory_mcp.py "$app/" &&
  uv venv --python 3.12 "$app/.venv" &&
  uv pip install --python "$app/.venv/bin/python" 'mcp==1.28.1'
```

For clients using `mcpServers`, merge this entry into their configuration.
Replace both absolute paths and `operator@worker` with the actual installation
and authorized Tailscale SSH destination. Other clients can use the same
command, argument list and environment with their stdio settings.

```json
{
  "mcpServers": {
    "factory-jobs": {
      "command": "/home/operator/.local/share/factory-jobs-mcp/.venv/bin/python",
      "args": ["-IB", "/home/operator/.local/share/factory-jobs-mcp/factory_mcp.py"],
      "env": {"FACTORY_HOST": "operator@worker", "FACTORY_TASKS": ""}
    }
  }
}
```

Restart the client and ask it to call `factory_health()`. Expect a concurrency
limit, model configuration flag and counts by job state. Use
`factory_get(job_id="check-1")` with a known job ID. Both MCP and CLI lookups
support only `proof`, `preflight`, `inspect` and `implement` jobs. Use Factory
Console for `pilot` and `assistant` jobs.

Empty or unset
`FACTORY_TASKS` exposes only these read tools. For an agent explicitly
authorized to run checks, the operator can set `FACTORY_TASKS` to
`proof,preflight`. Then `factory_submit(job_id="runtime-42", task="preflight")`
queues one check, assuming a fresh ID. Neither check calls a model.

The optional `inspect` and `implement` tasks also require a matching
[registered approval digest](README.md#register-one-approved-milestone).
Implementation can consume model budget. Grant only the tasks approved for
that agent. MCP restrictions apply to these tools only. An agent with independent
shell access to the SSH account retains that account's permissions.

Record the ID before submission. A repeated ID with the same task returns the
original job. After a disconnect, look it up before considering any retry.
A queued response confirms acceptance only. A successful job confirms its
worker step only. These tools do not register issues, accept free-form briefs,
expose private drafts, type `RUN` or `APPROVE DRAFT`, or publish work.
Use the [attended Console flow](SANDBOX.md#prepare-and-approve-a-profile) for
owner-reviewed private patches.

## Read queue status from Zeroshot with Pi

The [single-worker runtime](examples/zeroshot-pi-status.json) selects only
`factory_health` and `factory_get` from Factory. Use the read-only server
entry above with `FACTORY_TASKS` empty. The tool selection limits MCP access.
Pi may still have shell and file access, so use a trusted environment.

Zeroshot 19.1.0 reads Pi's native `~/.pi/agent/mcp.json` or
`$PI_CODING_AGENT_DIR/mcp.json` for explicit tool selection. A shared
`~/.config/mcp/mcp.json` entry visible through an adapter alone is insufficient.
Use Pi 1.10 or later with built-in MCP enabled in a separate trusted profile.
Keep the server name out of project overrides. For a separately authorized
live run, replace `MODEL_ID` in a private copy with a model listed under
`openai` by `pi --list-models`.

Check the example from the Factory root with Zeroshot 19.1.0 and `jq`.
This validates the plan without launching Pi, contacting Factory or testing
logins. The second check rejects an empty tool list.

```sh
(
  set -eu
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  printf '%s\n' '{"task":"Report Factory queue health using factory_health only."}' > "$tmp/input.json"
  validate() {
    zeroshot run --template single-worker --title factory-health \
      --workspace --cwd "$tmp" --input "$tmp/input.json" \
      --runtime-config "$1" --validate-only
  }
  plan="$PWD/service/examples/zeroshot-pi-status.json"
  validate "$plan"
  jq '.nodes.worker.mcp["factory-jobs"] = []' "$plan" > "$tmp/invalid.json"
  if validate "$tmp/invalid.json" 2>"$tmp/error"; then exit 1; fi
  grep -F '/nodes/worker' "$tmp/error"
)
```

## Install the skills

From the repository root, `skills add ./skills --list` lists both queue skills.
The root `SKILL.md` provides the separate Factory workflow.

Copy [factory-status](../skills/factory-status/SKILL.md) into your client's
skill directory. Include [factory-submit](../skills/factory-submit/SKILL.md)
only for an authorized submitter. For example, from a reviewed checkout on a
host that discovers `~/.agents/skills`, install a fresh copy of the status skill.

```sh
dest="$HOME/.agents/skills"
mkdir -p "$dest"
mkdir "$dest/factory-status" &&
  cp skills/factory-status/SKILL.md "$dest/factory-status/"
```

For the submission skill, replace the skill name in the
paths with `factory-submit`. Reload skills, then ask “Use factory-status to
report queue health.” Installing instructions alone grants no permissions.

## CLI-only agents

For a trusted operator on an authenticated tailnet machine with Python 3 and
Tailscale SSH, install this single client from a reviewed Factory checkout.
Set the destination in the agent's trusted environment. Do not let a prompt or
tool argument change it. SSH access still grants the underlying account's
permissions. Give this client only to agents already trusted with that account.
The CLI does not enforce the MCP task list. Never use it to bypass tool restrictions.

```sh
mkdir -p "$HOME/.local/bin"
install -m755 service/agent.py "$HOME/.local/bin/factory-job"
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
