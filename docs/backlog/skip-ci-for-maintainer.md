---
worth: no
where: .github/workflows/validate.yml
added: 2026-12-25
---
# Skip heavy CI jobs on the maintainer's own pull requests

umputun/agterm does this because the owner has already run the same gates locally. Here agents open many pull
requests under the maintainer's account, so "the owner tested it" is not a safe assumption. Reconsider only if
CI proves that the local gates ran, for example with a signed receipt for the exact commit.
