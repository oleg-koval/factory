---
worth: later
added: 2026-12-25
---
# A failed check does not block a merge to main

`main` has no branch protection, so the contributor gate and the test jobs only inform. What would settle it:
whether required checks get in the way of the automatic merges done by `fleet-automerge.yml`. Try it with
`Contributor governance` as the only required check first, as veto does.
