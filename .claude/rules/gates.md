---
paths:
  - "scripts/**"
  - "templates/**"
  - "tests/**"
---

# Gates

- Fail closed: missing, empty or unreadable input is a block with a reason, never a pass.
- Every new rule needs a case in `tests/check.sh` that watches the gate block. Revert the rule and confirm the case fails.
- `tests/check.sh` runs under zsh, not bash, and must print a `FAIL` line for each failure.
- `templates/state.json` stays under 4096 bytes; receipts belong in `receipts.md`.
- Valid acceptance statuses are `met`, `unrunnable` and `failed`. Adding one means updating `gate.py` and its tests together.
