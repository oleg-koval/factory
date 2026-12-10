import { spawn } from "node:child_process";

export async function runChecked(command, args, cwd, timeoutMs = 0) {
  const child = spawn(command, args, {
    cwd,
    stdio: ["ignore", "pipe", "pipe"],
    ...(timeoutMs > 0 && { signal: AbortSignal.timeout(timeoutMs) }),
  });
  let output = "";
  for (const stream of [child.stdout, child.stderr]) {
    stream.setEncoding("utf8");
    stream.on("data", (chunk) => { output = (output + chunk).slice(-16_000); });
  }
  const code = await new Promise((done, reject) => {
    child.once("error", reject);
    child.once("close", done);
  });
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
