import assert from "node:assert/strict";
import { test } from "node:test";
import { ensureBaselineCommit, runChecked } from "./hydration-baseline-git.mjs";

test("fetches the baseline only when it is missing", async () => {
  let present = false;
  let fetches = 0;
  let checks = 0;
  const check = async () => {
    checks += 1;
    if (!present) throw new Error("missing baseline");
  };

  await ensureBaselineCommit(check, async () => {
    fetches += 1;
    present = true;
  }, (error) => error.message === "missing baseline");

  assert.equal(fetches, 1);
  assert.equal(checks, 2);
  assert.equal(present, true);
});

test("does not fetch when the baseline is already present", async () => {
  let fetches = 0;

  await ensureBaselineCommit(async () => {}, async () => { fetches += 1; }, () => true);

  assert.equal(fetches, 0);
});

test("rethrows unrelated Git errors without fetching", async () => {
  let fetches = 0;

  await assert.rejects(
    ensureBaselineCommit(
      async () => { throw new Error("Git config error"); },
      async () => { fetches += 1; },
      (error) => error.message === "missing baseline",
    ),
    /Git config error/,
  );
  assert.equal(fetches, 0);
});

test("terminates a child process when its timeout expires", async () => {
  let childPid;
  try {
    await assert.rejects(
      runChecked(process.execPath, ["-e", "console.log('pid=' + process.pid); setTimeout(() => {}, 2000)"], process.cwd(), 300),
      (error) => {
        childPid = Number(error.message.match(/pid=(\d+)/)?.[1]);
        assert.ok(childPid > 0);
        assert.throws(() => process.kill(childPid, 0), { code: "ESRCH" });
        return /timed out/i.test(error.message);
      },
    );
  } finally {
    if (childPid) {
      try {
        process.kill(childPid, "SIGKILL");
      } catch {
        // The timeout may already have exited the child.
      }
    }
  }
});
