---
name: factory-status
description: Check the private Factory job service, look up a job ID, or reconcile an uncertain submission. Use for queue status and worker health without starting work.
---

# Check Factory jobs

Use the trusted `factory-jobs` MCP connection. Leave host, transport and permissions to the operator.

- For service health, call `factory_health()`. Report the concurrency limit, counts by state and whether a model provider is configured. A healthy queue does not guarantee a particular task is approved.
- For a specific job, call `factory_get(job_id="check-1")` with the actual ID. Use the original ID after any lost response. A Console row number or GitHub issue URL is not a job ID.
- Return the job ID, task and observed state. `queued` and `running` are pending. `succeeded` means that one worker step passed. Never infer merge, publication or delivery. Report failures as observed.
- If the ID is unknown, the task differs, or access fails, report what is unconfirmed. Stop without submitting, retrying or changing access.

Only in a separately authorized CLI-only setup, use `factory-job health` or `factory-job get "$id"`. Never use the CLI to bypass a missing or denied MCP permission. Keep private responses out of public reports.
