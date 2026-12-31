# Contributing

Evidence status: describes the repository as of 1.0.0. Nothing here claims outside contributions
have been received yet.

## Run the checks

Use Python 3.12 in an active virtual environment. Install the test dependencies before running
the checks.

```bash
python3 -m pip install -r tests/requirements.txt
zsh tests/check.sh
python3 scripts/verify-proof.py
python3 scripts/verify-seo-spec.py
node --test tests/contributor-governance.test.mjs
```

`tests/check.sh` is the same gate CI runs. Run it with zsh, not bash. It exits 0 when every check
passes and prints a `FAIL` line for each check that does not. The site has its own checks; see
`site/package.json` (`npm ci`, `npm run lint`, `npm run build`).

## Report a problem

Report security vulnerabilities privately using the [security reporting instructions](SECURITY.md#reporting-a-vulnerability).

For other problems, use the issue templates. If Factory said a run was delivered and it was not,
use "Factory said delivered but it wasn't". Paste real output and redact anything private.

## Before writing code

Fixes for bugs and documentation are welcome without prior agreement. For anything else (a feature,
a new option, a dependency, a refactoring), open an issue first and wait for a maintainer to agree.
State the problem you actually hit, not only the behavior you want.

Weigh what the change adds against the code it brings. Small, focused changes that help most users
are the easiest to accept.

## Pull requests

Every pull request from outside the project needs an issue in this repository with a list under
an "Acceptance criteria" heading. If a bug report has none, add them to your report or ask a
maintainer to.

Fill in the pull request template. For each criterion, copy its exact text and add your evidence:

```markdown
#### Criterion: The gate rejects a row with no status
Evidence: `zsh tests/check.sh` exits 0; the new assertion fails without the fix
```

The `Contributor governance` check applies this:

| Contributor | What the check does |
|---|---|
| Whitelisted in the [policy](.github/contributor-policy.json) | Skips the issue and evidence checks |
| Trusted automation, on its own branch in this repository | Skips the issue and evidence checks |
| Everyone else | Requires the issue and evidence, and adds `needs-maintainer-review` |
| Blacklisted in the policy | Fails with the recorded reason |

It confirms that evidence is present, not that it is correct. A maintainer decides that. It fails
if GitHub data cannot be read. Account age and history are logged for the maintainer and never
decide the result. Editing the pull request description runs the check again; after editing
only the issue, re-run the check or edit the description.

Commit messages must follow Conventional Commits (`fix:`, `feat:`, `docs:`). CI checks them.

## AI-assisted contributions

AI-assisted work is welcome, under these conditions:

- Review the code yourself before submitting. You must be able to explain every line.
- Keep each pull request to one concern and small enough for a person to review. Send unrelated
  cleanup separately.
- Include tests that fail without your change. Checking generated code for security problems is
  your job.
- Write a specific description. Generic generated text is not enough.

Pull requests that ignore these rules or review feedback may be closed.

## Propose a hard rule

Factory's hard rules exist because a real run failed in a specific way. A rule proposal needs the same:

1. The failure: what happened, with output or a link to the run. A hypothetical is not enough.
2. The check: something the scripts can enforce, not advice for the agent to remember.
3. The test: add it to `tests/check.sh` so it is seen failing on the bad input and passing on the
   good one.
4. The changelog line: say which failure changed the rule.

Rules with no failure behind them will be declined.

## Style

Docs state their evidence status and do not claim more than was verified. Skill, reference, and
agent files avoid em dashes; `tests/check.sh` enforces this.
