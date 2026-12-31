---
paths:
  - "SKILL.md"
  - "references/**"
  - "agents/**"
---

# Prompt files

- These files are the product. An agent follows them literally, so check a change against every other phase that mentions the same state or file.
- `tests/check.sh` rejects em dashes and unfinished placeholder words here.
- Never hard-code a model id or add `model:` or `tools:` to `agents/*.md`; Codex and Claude Code both load them.
- `SKILL.md` section headings are asserted by the tests. Rename one only together with its test.
