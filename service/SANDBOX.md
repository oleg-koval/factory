# Local sandbox repairs

Use this for small, reviewed Python changes with a known failing unittest.
The existing single worker accepts an `implement` approval with the
`local-sandbox-v1` runner. This path uses tool-free local Pi with Qwen,
no hosted provider, no GitHub credentials and no publisher. The console
shows activity. Only the trusted operator registers jobs. Missing policy,
unknown runners and missing Bubblewrap fail closed.

## Register from a GitHub issue

Use a trusted operator Mac with GitHub CLI access and Tailscale SSH. Keep the
GitHub login on the Mac. Install the matching reviewed register_issue.py and
sandbox.py in /opt/factory-jobs/service on the worker, owned by root with
mode 0644. The operator must already have root access. Do not grant the
console or worker sudo rights. Use one operator at a time for manual policy
edits. The helper serializes its own registrations.

From the trusted repository checkout, replace the URL with a real open issue
and choose a reviewed test and line range. Use the absolute path to the
trusted Factory helper when working in another checkout.

```sh
export FACTORY_HOST=fleet@fleet-i5
python3 -I service/register_issue.py https://github.com/oleg-koval/factory/issues/NUMBER \
  --target tests/fixtures/sandbox/limit.py --first 5 --last 5 \
  --test tests/fixtures/sandbox/cases.py --case Limits.test_at_capacity \
  --brief 'Return true only when active is strictly less than limit.'
```

By default this only previews. Review the issue, origin, commit IDs, every
file, editable lines marked with >, test, brief, title and destination.
Issue text is untrusted. Only the operator's brief and issue URL go into the
model prompt. A shortened plain-text title appears in the private console.
Use a terminal with sufficient scrollback. Avoid recording sensitive output.

Repeat with `--register` and type the displayed repository, test path and
digest prefix. The helper rechecks the issue, installs the exact snapshot,
adds console visibility and grants execution last. It never submits a job.
Open **New task → Sandbox repair** separately. If disconnected, check the
digest on the host before retrying. Repeating the same approval preserves
other entries and cannot rerun a consumed digest. Closing the GitHub issue
does not revoke permission. Remove the exact digest from sandbox.json to
revoke execution and from console-sandboxes.json to withdraw visibility.

## Prepare a reproducible example

From a trusted Factory checkout with a GitHub origin ending in .git, run

```sh
id=$(python3 service/sandbox.py /tmp/factory-example \
  --target tests/fixtures/sandbox/limit.py --first 5 --last 5 \
  --test tests/fixtures/sandbox/cases.py --case Limits.test_at_capacity \
  --brief 'Return true only when active is strictly less than limit. Replace the return statement with one return statement.')
```

For another repository run the same trusted script by absolute path inside
that checkout. Use a new private output directory. The packer reads regular
UTF-8 files from HEAD, ignoring working tree edits. Set an inclusive line
range in one LF-terminated Python file. Use repeated `--include path` for
support files. Optionally select the test file from a reviewed regression
commit with `--test-commit FULL_SHA`. The limit is 64 files and 512 KiB
serialized. Never include secrets. The brief and the edit region plus up to
eight lines on each side are passed to local inference.

The Python suite must run offline with the standard library. The loader
imports the selected test module and runs its unittest suite. Exactly one
assertion failure in the named method must occur on the base, with no
errors, skips or expected failures. A missing test, an unrelated failure,
a successful baseline or a timeout produces no patch. The changed copy must
pass the suite including the named method. Use ordinary test methods for
the failing case, without subtests.

## Register and run

Review the original repository, commit IDs, file contents, test, allowed
lines, brief and SHA-256 out of band. The remote URL is a label, not proof
of origin. The generated sandbox.json is a proposed policy only. The
operator independently approves a GitHub repository, test path and exact
manifest digest. Every digest covers the complete snapshot and request.

```json
{"owner/repo":{"tests/test_example.py":["FULL_MANIFEST_SHA256"]}}
```

Transfer the reviewed files privately. On the worker verify the digest
against the original ID, install the manifest and merge only the reviewed
entry into the root-owned policy. For a first installation only, from the
transferred directory with id set to the approved digest, run

```sh
echo "$id  $id.json" | sha256sum --check - &&
sudo install -o root -g factory-jobs -m 0640 "$id.json" /etc/factory-jobs/ &&
sudo test ! -e /etc/factory-jobs/sandbox.json &&
sudo install -o root -g factory-jobs -m 0640 sandbox.json /etc/factory-jobs/sandbox.json
python3 /opt/factory-jobs/service/client.py submit "$id" implement
python3 /opt/factory-jobs/service/client.py get "$id"
```

AgentOS can submit the same ID with `factory-job submit "$id" implement`.
Replaying the same ID returns the existing job. On success inspect
`/var/lib/factory-jobs/work/ID/candidate.patch` as untrusted text. Review
and apply it only against the pinned source in a disposable checkout.
The tests and supporting files are never included in the edit. No automatic
commit, push, draft PR or merge is performed.

## Isolation and rollback

Use the single-worker systemd limits, Linux user namespaces, Debian 13,
Python 3.12+, prlimit, the local Pi runtime from LOCAL_DOCS.md and root-owned
Bubblewrap at /opt/factory-tools/bin/bwrap. Install sandbox.py alongside
jobs.py, pilot.py and learning.py. Test on a staging copy under the worker
account with `FACTORY_SANDBOX_TEST=1 python3 -IB tests/test_sandbox.py SandboxTests.test_linux_isolation_and_real_suite`.

Each test starts in a new namespace with a read-only snapshot and runtime,
private devices, loopback only, no host environment or worker socket, and
64 MiB of temporary storage. Each suite has 30 seconds wall time and
per-process limits of 15 CPU seconds and 512 MiB address space. Pi has
a separate 300-second timeout. Test code and edited code share an interpreter.
A malicious program could misreport results. Treat the patch as a proposal
requiring independent review. This is for trusted repositories.

Remove an entry to stop new admissions. The worker rechecks before each
stage and before writing a patch. Revocation does not kill a running
subprocess. Drain the queue before restoring previous worker files and
restarting factory-jobs.service. Preserve the ledger and review artifacts.

## Optional private console

To list an already approved task, install a root-owned, factory-jobs-readable
/etc/factory-jobs/console-sandboxes.json (0640). Use a JSON object mapping
each exact manifest digest to a short, owner-visible description. Limit the
catalog to 32 entries. Use plain English, 3 to 140 characters. Review the
description against the actual brief. Never include secrets.

```json
{"FULL_MANIFEST_SHA256":"Fix the capacity check at the worker limit"}
```

The catalog grants visibility to the repository, revision prefix, editable
lines, test path and case, and the resulting diff including context. Review
these for sensitive information before listing. The socket returns an opaque
selection token. Changing the description or digest invalidates the selection.
Starting a new run also requires current sandbox.json approval. Each digest
runs once. Completed runs leave the launch list.

To keep a successful result available for private review, retain the catalog
entry and digest-named manifest. Execution permission in sandbox.json can
be removed independently. Delete the catalog entry to withdraw console
access. Patches over 32 KiB require operator review on the host. There is
no publish or merge action.

## Attended Astra implementation

This separate entry point uses the same pinned Python snapshot across repositories.
It has no publisher. The ordinary owner session, Qwen queue and receipt lab
retain their existing entry points. Use a reviewed, public, non-sensitive
snapshot. The test module, test changes, target excerpt, evidence and candidate
diff go to the owner's native clients after confirmation. The complete snapshot
is readable by the trusted worker account.

### Install one reviewed release

Install Fleet Console with its v2 relay first. From a trusted Factory checkout
at the reviewed commit, use the same release of `implement.py`, `owner_session.py`,
`sandbox.py` and `prepare.py` on both hosts. Install the i5 copies as root
under `/opt/factory-jobs/implement` (directory 0755, files 0644). Install the
Mac copies and create the release manifest from committed Git blobs.

```sh
umask 077
M="$HOME/.local/share/factory-implement"
install -d -m700 "$M"
install -m600 service/implement.py service/owner_session.py service/sandbox.py service/prepare.py "$M/"
install -m700 service/owner_session.py "$HOME/.local/bin/factory-session"
python3 -IB "$M/implement.py" --manifest "$(git rev-parse HEAD)" > "$M/release.json.new" &&
  mv "$M/release.json.new" "$M/release.json"
python3 -IB "$M/implement.py" --preflight
```

Preflight checks the trusted manifest against both hosts' three execution
modules and confirms relay compatibility before asking for a brief. Verify
the preparation helper separately. On mismatch, reinstall a matching
reviewed release on both hosts. Keep private profiles and draft files intact.

For `oleg-koval/goose-owner`, install a trusted, root-owned Ruff 0.17.6
executable at `/opt/factory-tools/bin/ruff` on i5. The worker checks its
version inside Bubblewrap when checking a candidate. A missing or mismatched
binary stops the run. Other repositories keep their existing test policy
without Ruff.

### Prepare and approve a profile

1. From the trusted target checkout run `python3 -IB "$M/prepare.py" OUT`
   with the same scope flags as the example above. Use a new private OUT
   directory. The helper proposes tracked Python imports from siblings,
   the repository root and directories containing selected Python files.
   It reads Git blobs without importing the project. Verify every file,
   the test commit, editable lines and digest. Supply dynamic imports and
   data fixtures via repeated `--include`. Correct any unresolved imports
   before proceeding. Limits are 64 files and 512 KiB serialized.
   Use an existing LF-terminated test module and target. To add a regression
   pass `--test-commit FULL_SHA`. For issue selection begin the reviewed
   brief with the exact canonical `https://github.com/OWNER/REPO/issues/NUMBER`
   followed by a newline and the operator's instructions.
2. Transfer only the reviewed DIGEST.json to a private staging directory
   outside the i5 profile directory. Check its SHA-256 against the Mac copy.
   As the unprivileged worker run
   `python3 -IB /opt/factory-jobs/implement/prepare.py --baseline STAGING/DIGEST.json`.
   Stop unless exactly the named test fails. The check never registers a
   profile or calls a model. After operator approval install that exact file
   under `/opt/factory-jobs/implement` as root, mode 0644. Keep the matching
   private copy under `$M` on the Mac. Add its digest to the root-owned 0644
   `console.json` in the same i5 directory, a JSON array with up to 16 unique
   digest strings. Preserve existing entries. This opts the brief, scope and
   file names into owner visibility. Remove the digest from the array and
   delete the i5 profile to revoke future checks. This cannot cancel a test
   already running. Leave the shared worker policy unchanged.
3. Choose Implement in Console and review the pinned profile. Save the task,
   then run `git fetch origin HEAD` from the trusted target checkout on the Mac.
   Launch `python3 -IB "$M/implement.py" "$M/DIGEST.json"`. Select Run on Mac.
   Before asking for confirmation, the launcher reads GitHub's public default
   branch tip anonymously and compares local Git objects against the snapshot.
   Unrelated advances are fine if the target, support files and original test
   still match in content and mode. An unavailable tip or missing objects
   stop the run. Restore connectivity or fetch again. For changed inputs,
   prepare and approve a fresh profile.
   When confirmation is pending, `~/.local/bin/factory-session --focus`
   brings the matching Apple Terminal tab forward without sending input.
   Check the source, recipients and usage settings. Type RUN only if you
   approve this run and have confirmed app credits and extra usage are off.
   Other input declines before any model call or new test. For a stopped,
   expired or completed session inspect its outcome before requesting new work.
4. Only one named failure permits generation. The edit replaces one approved
   range. Bubblewrap mounts a fresh read-only sparse copy on each check.
   It has no network access or Git history. The tests may create local Git
   fixtures in /tmp. Each suite has 75 seconds. A passing candidate must
   complete the same number of tests. Tests share a Python process with
   imported code, so review for test manipulation remains essential.

   For `oleg-koval/goose-owner`, Bubblewrap runs Ruff with `--isolated` and
   `--target-version py39` before candidate tests. Ruff formats the target,
   then lints and checks formatting on the final target and unchanged
   regression suite. Failed Ruff checks or edits outside the approved lines
   stop the run. Tests and Opus review use the final formatted bytes.
5. The named failure recurring or Opus requesting revision permits one repair.
   Every changed candidate needs a new check and a passing one needs Opus
   approval. The launcher budgets up to 24 minutes for model and worker calls
   starting before confirmation, with at most two Astra and two Opus calls.
   Invalid output, incomplete suites and transport errors stop the session.
6. After Opus approval, review the combined diff, current base, patch SHA-256
   and check results in the Mac terminal. Type `APPROVE DRAFT` there to save
   `$M/DIGEST.patch` privately. Any other input declines the save. This second
   prompt appears only in Terminal. The launcher checks the tip again before
   showing the diff and after confirmation. If either tip differs from the initial
   SHA, the launcher stops without saving. Fetch and restart.
7. The private Console result contains the model, effort, and a summary of
   at most 1 KiB: snapshot digest, outcome, test counts and review verdicts.
   It does not contain the brief, paths, source, patch, reviewer prose or raw
   logs. Existing drafts are never overwritten. “Awaiting owner approval”
   means publication still requires separate permission. Recheck the base
   and patch digest before publishing. The launcher creates no branch,
   commit or PR.

Ctrl+C stops the attended launcher (exit 130) without fallback or automatic
retry. On decline or interruption before handoff, the launcher sends no result.
It closes the SSH input first and gives the relay two seconds to exit before
killing the local transport. If Fleet receives EOF after claiming a brief, it
records `stopped`; if the relay dies before recording an outcome, the Console
can still show `waiting` until expiry. Once handoff starts, a result can be
saved even if the acknowledgment is lost. Check the Console before authorizing
another run. Also check the Mac: a complete private patch may already exist if
interrupted during finalization or handoff. Stopping locally does not prove
that a provider stopped work already submitted or that an in-flight worker
check stopped; the worker's suite timeout still applies.

The native text flow remains distinct: it returns the requested prose, not an
implementation summary, and never opens a repository or runs its tests. The
attended launchers add no background dispatch, new provider or billable fallback.
They validate native client login but cannot enforce or meter a provider-side
spending cap. Keep paid execution disabled until a dedicated provider and budget
are authorized. A durable run or cancellation state in Console, cancellation
acknowledgment from a provider, and enforceable spending limits are not provided
by this workflow.
