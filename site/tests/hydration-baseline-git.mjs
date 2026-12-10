import { spawn } from "node:child_process";

export async function runChecked(command, args, cwd, timeoutMs = 0) {
  const timeout = timeoutMs > 0 ? AbortSignal.timeout(timeoutMs) : undefined;
  const child = spawn(command, args, {
    cwd,
    stdio: ["ignore", "pipe", "pipe"],
    ...(timeout && { signal: timeout }),
  });
  let output = "";
  for (const stream of [child.stdout, child.stderr]) {
    stream.setEncoding("utf8");
    stream.on("data", (chunk) => { output = (output + chunk).slice(-16_000); });
  }
  const { code, childError } = await new Promise((done) => {
    let childError;
    child.once("error", (error) => { childError = error; });
    child.once("close", (exitCode) => {
      done({ code: exitCode, childError });
    });
  });
  if (timeout?.aborted) throw new Error(`${command} ${args.join(" ")} timed out\n${output}`, { cause: timeout.reason });
  if (childError) throw childError;
  if (code !== 0) throw new Error(`${command} ${args.join(" ")} failed (${code})\n${output}`);
  return output;
}

export async function ensureBaselineCommit(check, fetch, isMissing) {
  try {
    await check();
  } catch (error) {
    if (!isMissing(error)) throw error;
    await fetch();
    await check();
  }
}
