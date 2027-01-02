---
name: factory-submit
description: Submit an authorized Factory proof, preflight, inspection or implementation to the private job queue. Use for a requested check or an existing registered approval digest.
---

# Submit a Factory job

Use the trusted `factory-jobs` MCP connection. If submission is unavailable or denied, stop and report the restriction. Never change host, access policy, credentials or registered approvals.

1. Match the user's request to a task. For a new check, choose one stable, nonsecret ID matching `[a-z0-9][a-z0-9_-]{0,63}`. Reserve 64 lowercase hex characters for operator-issued digests.

   | Task | Input and effect |
   | --- | --- |
   | `proof` | New check ID. Exercises completion rules without a model call. |
   | `preflight` | New check ID. Verifies Pi and the Zeroshot graph without a model call. |
   | `inspect` | Exact digest of a registered inspection pack. |
   | `implement` | Exact digest of a registered implementation approval. Can consume model budget. Verify explicit authorization for that work and spend. |

   If the ID is missing, stop before submission. Direct the operator to
   [Find a registered milestone ID](https://github.com/oleg-koval/factory/blob/main/service/README.md#find-a-registered-milestone-id).
   They need the milestone slug, full Git commit and task. Ask only for the
   resulting ID and any outstanding spend authorization. If health reports
   `model_configured=false`, flag worker model readiness separately from consent.

2. Record the ID and task before submitting once. For example, call `factory_submit(job_id="runtime-42", task="preflight")` with the chosen ID. Never derive a digest from an issue, substitute another task, or send a prompt, shell command or code.
3. Return ID, task and observed state. If submission times out or disconnects, call `factory_get(job_id="runtime-42")` with the same ID. Repeating an ID and task retrieves the original job. Never invent a retry ID. If the result remains unclear, report it and stop.
4. A successful step still needs the applicable review and delivery checks. Leave attended Console confirmations, draft approval and publication to the owner.

Only in a separately authorized CLI-only setup, use `factory-job submit "$id" "$task"` and `factory-job get "$id"`. Never switch to the CLI to bypass an MCP restriction.
