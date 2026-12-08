import assert from "node:assert/strict";
import { test } from "node:test";
import { ensureBaselineCommit, runChecked } from "./hydration-baseline-git.mjs";

test("fetches the baseline only when it is missing", async () => {
  let present = false;
  let fetches = 0;
  const check = async () => {
    if (!present) throw new Error("missing baseline");
  };

  await ensureBaselineCommit(check, async () => {
    fetches += 1;
    present = true;
  });

  assert.equal(fetches, 1);
  assert.equal(present, true);
});

test("terminates a child process when its timeout expires", async () => {
  await assert.rejects(
    runChecked(process.execPath, ["-e", "setTimeout(() => {}, 1000)"], process.cwd(), 30),
    /abort/i,
  );
});
