---
name: factory-upstream
description: Prepare one upstream contribution with Factory. Use for contributor coordination, reproducing integration issues, fixing verified review findings and learning from repeat failures.
---

# Contribute one verified change

1. Confirm the upstream owner, default branch and local fork. Read the current contribution guide and applicable agent instructions. Check open issues, PRs and existing discussions for duplicate work. Continue an existing PR when it already covers the request.
2. Coordinate before starting where required. For Zeroshot, check The Open Engine's Discord `#contributors` and the original thread. Verify the signed-in account and recipient. Propose one symptom, one change and one regression test. Send only within the user's authorization. Record the message link and any response separately. Never infer agreement from silence. If blocked, keep the proposal private and continue independent local checks.
3. Pin the base revision and tool versions. In an isolated checkout, reproduce the failure and a working control. Keep credentials, private paths and raw logs out of public evidence. Use no model calls. Make the smallest correction and rerun both cases plus the required repository checks.
4. Open one focused PR only when authorized. Verify each review claim against the current head. Reproduce and fix valid findings, or explain contrary evidence. Limit reproduction to two attempts and repairs to two rounds per milestone. Stop on unresolved failures and report the evidence. Recheck CI and open threads after each push. Leave upstream merges to maintainers.

## Pi and Zeroshot example

Run the offline provider check from a trusted Factory checkout. Use only trusted absolute directories on PATH for Zeroshot and its dependencies. The helper ignores empty and relative entries. For a trusted local install, prepend its absolute bin directory with `export PATH="/absolute/path/to/bin:$PATH"`.

```sh
python3.12 -IB experiments/pi-zeroshot/diagnose.py openai
python3.12 -IB experiments/pi-zeroshot/diagnose.py openai-codex
```

With Zeroshot 19.1.0 expect exit 0 for the first and exit 1 for the incompatible pair. Exit 2 means inconclusive. The helper uses `--uniform-runtime-config` for one lane. Reserve `--runtime-config` for full plans with nodes. `--validate-only` cannot prove login or credential forwarding. Verify separate provider credentials and billing before any live run.

For a PATH collision, compare `type -a pi` with the operator's trusted absolute path without executing any discovered binary. Use two temporary directories containing harmless executable stubs named `pi`. Reverse PATH order in a subshell and verify that `command -v pi` changes while the absolute selection stays fixed. Factory's `FACTORY_PI_BIN` applies to its own launcher. Test an upstream fix against the actual resolver, including missing and non-executable paths.

## Learn at closeout

From a trusted Factory checkout, follow `references/improvement-pilot.md`. Run `python3 scripts/lessons.py RUN_DIR_A RUN_DIR_B` on actual receipt directories for one repository. Verify the cited rows. Two distinct run slugs with the same confirmed mechanism, or a confirmed defect escaping a passed acceptance check, warrant one owned follow-up. Deduplicate retries. Never invent receipts or count synthetic probes as live incidents. Preserve a minimal failing test and a valid control, then check the next applicable run. Keep proposed guidance private pending review.
