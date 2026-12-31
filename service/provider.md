# Private model access

Model work defaults to disabled. An operator must approve the project, model,
total spend and rate assumptions before activating this service. Use a dedicated,
revocable OpenAI API credential for one project. Keep interactive login profiles
and personal subscriptions off the worker.

## Enable only after approval

1. Confirm the model supports Pi's OpenAI Responses API and check the full
   context window and highest applicable pricing, including long-context rates.
   Require a separate provider-side spending control if an absolute invoice
   limit is needed. The local ledger can enforce only its configured bounds.
2. Store the dedicated key and a JSON policy as separate root-only files outside
   the installation and job directories. Supply them through a systemd drop-in
   for `factory-jobs.service`. Restrict access to the private service account.
   Never put a key into the unit, command line, environment, manifest or repo.

   ```ini
   [Service]
   LoadCredential=openai:/path/to/dedicated-key
   LoadCredential=policy:/path/to/reviewed-policy.json
   ```

3. Use exactly the following policy fields. The values shown are an **offline
   fixture** and cannot be used to price a real model.

   ```json
   {
     "model": "fixture",
     "context_tokens": 1000,
     "max_output_tokens": 50,
     "input_microusd": 1,
     "output_microusd": 2,
     "cap_microusd": 1100
   }
   ```

   All numbers must be positive integers. One microdollar is USD 0.000001.
   Pin one model ID. Set `context_tokens` at least as high as its **entire**
   input window. Set each rate to an upper bound in microdollars **per token**,
   rounded up. The relay clamps output to `max_output_tokens`. Undersized
   bounds or later price changes can cause an overrun on the first affected
   call. Recheck these assumptions before a model or pricing change.

4. Reload systemd and restart the service when idle. Check `client.py health`.
   `model_configured` means both credentials are locally valid and the ledger
   can reserve another call. It does not test the provider or incur charges.
   Disable by removing the drop-in and reloading and restarting when idle.
   Revoke compromised credentials immediately. Preserve the ledger on upgrade,
   disablement and rollback. Never roll back to a build that forwards API keys
   while credentials are installed.

## Enforcement and telemetry

The relay checks the approved model at admission and dispatch. It reserves
`context_tokens × input_microusd + max_output_tokens × output_microusd` under
a SQLite write lock before **every** provider request, including retries.
The cap is cumulative across jobs, restarts and key rotations. There is no
calendar reset. Keep one installation and one database per spending authority.

A completed response with trustworthy token counts replaces that reservation
with estimated spend at the configured rates. Missing usage, failed calls
and crashes retain the full reservation. An out-of-policy usage report sets
`provider_usage.anomaly` and blocks further calls, even if the cap increases.
Stop model work and reconcile the provider invoice and ledger before restoring
a backup, correcting a reservation or clearing an anomaly. Never discard spend
history to make a task run.

The sandbox has private loopback and no host network. Pi uses a placeholder
key and a loopback endpoint. Only an implementation job gets a per-job Unix
socket. The trusted host accepts text requests for the approved model and
forwards them only to `https://api.openai.com/v1/responses` over verified TLS.
It supplies its own headers and rejects redirects, hosted tools and non-text
input. Requests and streamed replies are limited to 8 MiB each. The relay forwards
chunks immediately and retains a bounded copy in memory to settle usage after
complete transfer. An interrupted upstream keeps the full reservation. Both direct Pi and
Pi launched by Zeroshot use the same boundary. Any code in an implementation
job can submit text through that socket and consume the remaining budget.
Review repo contents and the brief for sensitive data before authorizing a job.

Run `python3 -B tests/test_provider.py` for offline checks. The test substitutes
the HTTPS upstream and exercises the real loopback and Unix socket path.
