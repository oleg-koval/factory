# Project profile: factory

## What it is

An agent skill for Claude Code and Codex that takes a ticket to a finished change through gated phases.
It ships markdown prompts (`SKILL.md`, `references/`, `agents/`), Python and shell gates (`scripts/`), and a
Cloudflare-hosted site (`site/`). People install it straight from this repository, so `main` is the release.

## What a real failure looks like here

The product is trust in its verdict. The worst failure is a gate that says PASS when the work is not done:

- `scripts/gate.py` accepting a missing, malformed or unproven acceptance criterion
- a run marked `delivered` while a required check is failing or was never read
- a prompt that lets an agent skip evidence, or contradicts another phase so the agent picks either reading
- untrusted ticket text reaching a command
- `scripts/run.sh` looping past a human decision or a budget cap

A gate that blocks wrongly is annoying. A gate that passes wrongly defeats the project.

## Blast radius

Every user's own repository. Runs edit code, open pull requests and spend model budget, sometimes unattended.

## Who runs and maintains it

One maintainer, a few outside contributors, no on-call. CI runs `zsh tests/check.sh` and the site checks.

## Reporting bar

Report any path to a false PASS, however narrow. Report prompt text at the severity of the action it would
cause, not as a documentation nit. A gate change without a test that fails when the change is reverted is a
finding. Do not report style in `site/`, or anything already recorded in `docs/backlog/`.
