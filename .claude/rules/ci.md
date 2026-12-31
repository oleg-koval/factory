---
paths:
  - ".github/**"
---

# CI

- `validate.yml` and `deploy-site.yml` run on pull requests, on `main` and nightly.
- The nightly run repeats everything even when `main` has not moved: a new npm advisory can break `npm run audit` with no commit.
- `contributor-governance.yml` uses `pull_request_target`. It must never check out or run pull request code.
- GitHub blocks `pull_request_target` in public repositories unless an Actions policy allows that workflow file. Renaming the file breaks the gate.
