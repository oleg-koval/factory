export const terminalStates = [
  ["ready-for-commit", "The local checks passed. The work is still in the worktree and nothing has been pushed."],
  ["pending-delivery", "The pull request is open. A required check on the pushed commit is still running or has failed."],
  ["delivered", "Every criterion has proof and every question has an answer. Required checks passed on the exact commit. The PR merged or you explicitly accepted the open PR."],
  ["delivered-with-gaps", "The same PR and check requirements apply. You explicitly accepted each named check that could not run."],
  ["blocked", "A decision, missing evidence, failed criterion or exhausted budget prevents the run from continuing."],
  ["intentionally-unchanged", "The diagnosis showed why the code should stay as it is."],
] as const;
