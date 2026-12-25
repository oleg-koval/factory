---
worth: yes
where: .github/scripts/contributor-governance.cjs:119
added: 2026-12-25
---
# Governance comment lists the maintainer's own commits as foreign

`otherCommitAuthors` reports every commit whose author is not the pull request account. When the maintainer
merges `main` into a contributor's branch, the comment asks the contributor to explain the maintainer's commit.
Seen on PR #90. It should skip whitelisted authors. The draft shared copy in `oleg-koval/workflows` PR #43 has
the same bug, so fix both together.
