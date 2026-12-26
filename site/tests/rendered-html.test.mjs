import assert from "node:assert/strict";
import { PDFDocument } from "pdf-lib";
import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { readFile, readdir } from "node:fs/promises";
import { setTimeout as delay } from "node:timers/promises";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";

const siteDir = fileURLToPath(new URL("..", import.meta.url));
let workerServer;
let origin;

const routes = [
  ["/", "Factory | Verify code changes in Claude Code and Codex", "Verify bug fixes"],
  ["/proof/", "Factory delivery checks | Three runnable test cases", "Run the Factory delivery check"],
  ["/how-it-works/", "How Factory runs a coding task from ticket to pull request", "How Factory takes a ticket to a pull request"],
  ["/install/", "Install the Factory skill for Claude Code and Codex", "Install Factory for Claude Code and Codex"],
  ["/changelog/", "Factory changelog | Releases and changes on main", "Factory changelog"],
  ["/oleg-koval/", "Oleg Koval | Engineer and creator of Factory", "I’m Oleg Koval. I built Factory."],
  ["/essays/right-to-say-not-delivered/", "When should an AI coding agent say “not delivered”?", "Your software factory needs the right to say “not delivered.”"],
  ["/case-studies/terminal-state-mismatch/", "How a blocked run passed the Factory delivery check", "A blocked run passed the delivery gate."],
  ["/case-studies/development-hydration-warning/", "Fixing a React hydration warning seen only in development", "A React hydration warning that only appeared in development"],
];

async function unusedPort() {
  const listener = createServer();
  await new Promise((ready, reject) => {
    listener.once("error", reject);
    listener.listen(0, "127.0.0.1", ready);
  });
  const port = listener.address().port;
  await new Promise((closed) => listener.close(closed));
  return port;
}

async function stopWorkerServer() {
  if (!workerServer || workerServer.exitCode !== null || workerServer.signalCode !== null) return;
  try { process.kill(-workerServer.pid, "SIGTERM"); } catch (error) {
    if (error.code !== "ESRCH") throw error;
  }
  const deadline = Date.now() + 3_000;
  while (workerServer.exitCode === null && workerServer.signalCode === null && Date.now() < deadline) {
    await delay(50);
  }
  if (workerServer.exitCode === null && workerServer.signalCode === null) {
    try { process.kill(-workerServer.pid, "SIGKILL"); } catch (error) {
      if (error.code !== "ESRCH") throw error;
    }
  }
}

before(async () => {
  const port = await unusedPort();
  origin = `http://127.0.0.1:${port}`;
  workerServer = spawn("npx", ["wrangler", "dev", "--local", "--ip", "127.0.0.1", "--port", String(port)], {
    cwd: siteDir,
    detached: true,
    stdio: ["ignore", "pipe", "pipe"],
  });
  let output = "";
  for (const stream of [workerServer.stdout, workerServer.stderr]) {
    stream.setEncoding("utf8");
    stream.on("data", (chunk) => { output = (output + chunk).slice(-12_000); });
  }
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline) {
    if (workerServer.exitCode !== null || workerServer.signalCode !== null) {
      throw new Error(`Wrangler dev exited early (${workerServer.exitCode ?? workerServer.signalCode})\n${output}`);
    }
    try {
      const response = await fetch(`${origin}/`, { signal: AbortSignal.timeout(2_000) });
      if (response.status === 200) return;
      if (response.status >= 400) throw new Error(`Wrangler dev returned HTTP ${response.status}\n${output}`);
    } catch (error) {
      if (!/fetch failed|abort|timed out/i.test(String(error))) throw error;
    }
    await delay(250);
  }
  await stopWorkerServer();
  throw new Error(`Wrangler dev did not start within 90 seconds\n${output}`);
});

after(stopWorkerServer);

async function render(path) {
  return fetch(`${origin}${path}`, { headers: { accept: "text/html" } });
}

test("canonical HTML stays indexable and alternate-host noindex policy is explicit", async () => {
  for (const [path] of routes) {
    const canonical = await render(path);
    assert.equal(canonical.status, 200, `canonical ${path}`);
    assert.equal(canonical.headers.get("x-robots-tag"), null, `canonical ${path}`);
  }

  // The local Worker runtime routes requests through its configured custom domain,
  // so it cannot emulate a second Host. Keep the alternate-host guard explicit.
  const proxy = await readFile(new URL("../proxy.ts", import.meta.url), "utf8");
  assert.match(proxy, /request\.nextUrl\.hostname !== canonicalHost/);
  assert.match(proxy, /X-Robots-Tag", "noindex, nofollow"/);
});

test("all public pages have distinct titles and descriptions matching the SEO routes", async () => {
  const routesDocument = JSON.parse(
    await readFile(new URL("../../docs/seo-routes.json", import.meta.url), "utf8"),
  );
  const pages = routesDocument.routes;
  assert.deepEqual(pages.map(({ path }) => path).sort(), routes.map(([path]) => path).sort());
  for (const field of ["title", "description"]) {
    assert.equal(new Set(pages.map(page => page[field])).size, pages.length, field);
  }
  for (const { path, title, description } of pages) {
    const html = await render(path).then(response => response.text());
    assert.equal(html.match(/<title>([^<]+)<\/title>/)?.[1], title, path);
    assert.equal(html.match(/<meta name="description" content="([^"]+)"/i)?.[1], description, path);
    assert.equal(html.match(/<h1\b/g)?.length, 1, path);
  }
});

for (const [path, title, h1] of routes) {
  test(`${path} renders unique metadata and meaningful HTML`, async () => {
    const response = await render(path);
    assert.equal(response.status, 200);
    assert.match(response.headers.get("content-type") ?? "", /^text\/html\b/i);
    const html = await response.text();
    assert.ok(html.includes(`<title>${title}</title>`), `missing title for ${path}`);
    assert.ok(html.match(/<h1[^>]*>(.*?)<\/h1>/s)?.[1].includes(h1), `missing H1 text for ${path}`);
    assert.match(html, /<meta name="description" content="[^"]+"/);
    assert.match(html, /<link rel="canonical" href="https:\/\/factory\.olegkoval\.com\//);
    assert.doesNotMatch(html, /codex-preview|react-loading-skeleton|Starter Project/);
  });
}

test("Google Analytics tag is present in the initial HTML", async () => {
  const response = await render("/");
  const html = await response.text();

  assert.ok(
    html.includes("https://www.googletagmanager.com/gtag/js?id=G-0RRTME2WMJ"),
    "Google Analytics library must be discoverable before client hydration",
  );
  assert.ok(
    html.includes("gtag('config', 'G-0RRTME2WMJ')"),
    "Google Analytics must configure the expected measurement ID",
  );
});

test("proof manifest is synchronized with the repository manifest", async () => {
  const [published, canonical] = await Promise.all([
    readFile(new URL("../public/proof/manifest.json", import.meta.url), "utf8"),
    readFile(new URL("../../proof/manifest.json", import.meta.url), "utf8"),
  ]);
  assert.deepEqual(JSON.parse(published), JSON.parse(canonical));
});

test("proof page contains parseable structured data and visible boundaries", async () => {
  const response = await render("/proof/");
  const html = await response.text();
  const jsonLd = html.match(/<script type="application\/ld\+json">([^<]+)<\/script>/);
  assert.ok(jsonLd);
  assert.equal(JSON.parse(jsonLd[1])["@type"], "CollectionPage");
  assert.match(html, /Project-local public-source installation was verified in a disposable repository on 2026-09-28/);
  assert.match(html, /plain \$factory selected that copy/);
  assert.match(html, /explicit project-path prompt selected \.agents\/skills\/factory\/SKILL\.md/);
  assert.match(html, /href="\/proof\/manifest\.json"/);
  assert.match(html, /href="https:\/\/github\.com\/oleg-koval\/factory\/blob\/main\/proof\/terminal-gate\/false-delivery\/state\.json"/);
});

test("homepage JSON-LD is escaped so it cannot contain a raw angle bracket", async () => {
  const html = await render("/").then((response) => response.text());
  const body = html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)?.[1];
  assert.ok(body, "homepage must carry a JSON-LD block");
  assert.ok(!body.includes("<"), "JSON-LD body must not contain a raw <");
  assert.doesNotThrow(() => JSON.parse(body));
});

test("install and changelog publish structured data matching visible content", async () => {
  const [install, changelog] = await Promise.all([
    render("/install/").then((response) => response.text()),
    render("/changelog/").then((response) => response.text()),
  ]);
  const jsonLd = /<script type="application\/ld\+json">([^<]+)<\/script>/;
  const installData = JSON.parse(install.match(jsonLd)?.[1] ?? "null");
  const changelogData = JSON.parse(changelog.match(jsonLd)?.[1] ?? "null");
  assert.deepEqual(installData["@graph"].map((entry) => entry["@type"]), ["WebPage", "SoftwareSourceCode"]);
  const installCommand = install.match(/<code>(npx --yes skills add oleg-koval\/factory[^<]*)<\/code>/)?.[1];
  assert.equal(installCommand, "npx --yes skills add oleg-koval/factory -a claude-code -a codex -y");
  assert.match(install, /\.agents\/skills\/factory\/SKILL\.md/);
  assert.match(install, /shorter alternative only if Codex has no other skill named/);
  assert.doesNotMatch(installCommand, /(?:^|\s)-g(?:\s|$)/);
  assert.equal(changelogData["@type"], "CollectionPage");
  const titles = Array.from(changelog.matchAll(/<article><span class="change-kind [^"]+">.*?<h2>([^<]+)<\/h2>/gs), match => match[1]);
  assert.ok(titles.length > 12);
  assert.deepEqual(changelogData.mainEntity.itemListElement.map(item => item.name), titles);
  assert.match(changelog, /Changelog \/ Public source/);
  assert.match(changelog, /Milestone release checkpoints/);
  assert.match(changelog, /Nine-route discovery contract/);
  assert.match(changelog, /Install verification boundary/);
});

test("AC-2 case-study initial HTML retains Analytics and TechArticle matching visible content", async () => {
  const response = await render("/case-studies/terminal-state-mismatch/");
  const html = await response.text();
  assert.match(html, /googletagmanager\.com\/gtag\/js\?id=G-0RRTME2WMJ/);
  assert.match(html, /gtag\('config', 'G-0RRTME2WMJ'\)/);
  const jsonLd = html.match(/<script type="application\/ld\+json">([^<]+)<\/script>/);
  assert.ok(jsonLd, "TechArticle must be in the initial response");
  const article = JSON.parse(jsonLd[1]);
  assert.equal(article["@type"], "TechArticle");
  assert.equal(article.headline, "How a blocked run passed the Factory delivery check");
  assert.ok(html.includes(`<title>${article.headline}</title>`));
  assert.equal(article.description, "Factory accepted a request to mark a blocked run as delivered. Reproduce the bug and compare the exit codes before and after the fix.");
  assert.ok(html.includes(`<meta name="description" content="${article.description}"`));
  assert.equal(article.mainEntityOfPage, "https://factory.olegkoval.com/case-studies/terminal-state-mismatch/");
  assert.ok(html.includes(`<link rel="canonical" href="${article.mainEntityOfPage}"`));
  assert.equal(article.author.name, "Oleg Koval");
  assert.match(html, /<span>By <a href="\/oleg-koval\/">Oleg Koval<\/a><\/span>/);
  assert.match(html, /<h1>A blocked run passed the delivery gate\.<\/h1>/);
  assert.match(html, /<meta property="og:title" content="How a blocked run passed the Factory delivery check"/);
  assert.match(html, /<meta property="og:description" content="Factory accepted a request/);
  assert.match(html, /<meta name="twitter:title" content="How a blocked run passed the Factory delivery check"/);
  assert.match(html, /<meta name="twitter:description" content="Factory accepted a request/);
  assert.doesNotMatch(html, /<meta (?:property="og:image"|name="twitter:image")/);
  assert.match(html, /GATE: PASS {2}run=mismatched-terminal terminal=delivered matrix=clean/);
  assert.match(html, /state\.terminal &#x27;blocked&#x27; does not match requested terminal &#x27;delivered&#x27;/);
  assert.match(html, /not<\/strong> a complete Phase 0–6 Factory-orchestrated run/);
  assert.match(html, /regression-test\.patch/);
  assert.match(html, /e0f8277804949502fda1134e75e4e6056c8478ae/);
  assert.match(html, /fd1cd03381451bc610e7424123132cb2f6a12aba/);
});

test("full-run case study exposes evidence, limits, and route-specific metadata", async () => {
  const response = await render("/case-studies/development-hydration-warning/");
  const html = await response.text();
  const jsonLd = html.match(/<script type="application\/ld\+json">([^<]+)<\/script>/);
  assert.ok(jsonLd);
  const article = JSON.parse(jsonLd[1]);
  assert.equal(article["@type"], "TechArticle");
  assert.equal(article.headline, "Fixing a React hydration warning seen only in development");
  assert.equal(article.mainEntityOfPage, "https://factory.olegkoval.com/case-studies/development-hydration-warning/");
  assert.match(html, /<meta property="og:title" content="Fixing a React hydration warning seen only in development"/);
  assert.match(html, /<meta name="twitter:title" content="Fixing a React hydration warning seen only in development"/);
  assert.doesNotMatch(html, /<meta (?:property="og:image"|name="twitter:image")/);
  assert.match(html, /AC-1 \/ exact baseline/);
  assert.match(html, /AC-2 \/ fixed site/);
  assert.match(html, /exact internal rendering branch also remains unidentified/);
  assert.match(html, /one request failed in each recorded live session/);
  assert.match(html, /GATE: PASS {2}run=hydration-warning-on-case-study-20260923 terminal=delivered matrix=clean/);
  assert.match(html, /href="https:\/\/github\.com\/oleg-koval\/factory\/pull\/15"/);
});

test("Oleg's profile links directly to the full-run case study", async () => {
  const response = await render("/oleg-koval/");
  const html = await response.text();
  assert.match(html, /<strong>Full hydration run<\/strong>/);
  assert.match(html, /href="\/case-studies\/development-hydration-warning\/"/);
  assert.match(html, /Warning reproduced at two widths; deployed fix verified/);
});

test("AC-2 CI runs read-only browser validation without deployment credentials", async () => {
  const workflow = await readFile(new URL("../../.github/workflows/validate.yml", import.meta.url), "utf8");
  assert.match(workflow, /npm (?:--prefix site run|run) test:hydration\b/, "CI must run the case-study browser regression");
  assert.match(workflow, /playwright install(?:\s+--with-deps)?\s+chromium\b/, "CI must install Chromium for browser validation");
  assert.match(workflow, /npm (?:--prefix site )?ci\b/, "CI must install the site's declared dependencies");
  assert.match(workflow, /contents:\s*read\b/, "CI token must stay read-only");
  assert.doesNotMatch(workflow, /(?:wrangler|cloudflare)\s+(?:deploy|publish)\b|(?:CLOUDFLARE_API_TOKEN|CLOUDFLARE_ACCOUNT_ID|DEPLOY_TOKEN)/i);
});

test("displayed gate results match the published executable receipt", async () => {
  const [resultsText, receipt] = await Promise.all([
    readFile(new URL("../public/proof/gate-results.json", import.meta.url), "utf8"),
    readFile(new URL("../public/proof/terminal-gate.txt", import.meta.url), "utf8"),
  ]);
  const results = JSON.parse(resultsText);
  assert.equal(Object.keys(results).length, 3);

  for (const [caseId, output] of Object.entries(results)) {
    assert.ok(receipt.includes(output), `${caseId} does not match the published gate receipt`);
  }
});

test("built proof receipt matches the committed public asset", async () => {
  const [source, built] = await Promise.all([
    readFile(new URL("../public/proof/terminal-gate.txt", import.meta.url)),
    readFile(new URL("../dist/client/proof/terminal-gate.txt", import.meta.url)),
  ]);
  assert.deepEqual(built, source);
});

test("run map exposes the complete phase contract and both PDF editions", async () => {
  const response = await render("/how-it-works/");
  const html = await response.text();

  for (const phase of ["Intake", "Isolate", "Diagnosis", "Human plan", "Grill", "Agent plan", "Milestones", "Proof", "Stop"]) {
    assert.ok(html.includes(phase), `missing ${phase} phase`);
  }
  assert.match(html, /Compact state and run artifacts cross sessions/);
  assert.match(html, /scope lock/);
  assert.match(html, /checkpoint receipt/);
  assert.match(html, /href="\/downloads\/factory-run-flow-onepage\.pdf"/);
  assert.match(html, /href="\/downloads\/factory-run-flow-a4\.pdf"/);
});

test("run-map downloads are valid PDFs with the expected page counts", async () => {
  const onePage = await readFile(new URL("../public/downloads/factory-run-flow-onepage.pdf", import.meta.url));
  assert.equal(onePage.subarray(0, 5).toString(), "%PDF-");
  assert.ok(onePage.byteLength > 3_000, "factory-run-flow-onepage.pdf is unexpectedly small");
  assert.equal((await PDFDocument.load(onePage)).getPageCount(), 1);

  const a4 = await readFile(new URL("../public/downloads/factory-run-flow-a4.pdf", import.meta.url));
  assert.equal(a4.subarray(0, 5).toString(), "%PDF-");
  assert.ok(a4.byteLength > 10_000, "factory-run-flow-a4.pdf is unexpectedly small");
  assert.equal((await PDFDocument.load(a4)).getPageCount(), 4);
});

test("install page states verified counts and invocation limits", async () => {
  const response = await render("/install/");
  const html = await response.text();
  assert.match(html, /The nine-route search specification passed locally/);
  assert.match(html, /In Codex, use <code>\.agents\/skills\/factory\/SKILL\.md<\/code> specifically/);
  assert.doesNotMatch(html, /seven-route search specification/);
  assert.match(html, /same-name user-wide skill/);
  assert.match(html, /path-directed Codex consult used/);
  assert.match(html, /Duplicate-name behavior in the interactive skill picker remains unverified/);
  assert.match(html, /A fresh Claude Code session used/);
  assert.match(html, /One complete run on the Factory codebase is documented/);
  assert.match(html, /docs\/install-verification\.md/);
});

test("install page gives a truthful, evidence-backed first-run path", async () => {
  const response = await render("/install/");
  const html = await response.text();
  assert.match(html, /Bring one bug you actually observed/);
  assert.match(html, /Claude Code: \/factory I observed \[actual behavior\]/);
  assert.match(html, /Codex: Use \.agents\/skills\/factory\/SKILL\.md specifically\. Then consult: I observed \[actual behavior\]/);
  assert.match(html, /Use \.agents\/skills\/factory\/SKILL\.md specifically/);
  assert.match(html, /records intake under <code>\.factory\/<\/code>/);
  assert.match(html, /creates an external worktree and measures its baseline before code edits/);
  assert.match(html, /consult<\/code>: it reads and advises without writing files/);
  assert.match(html, /Don’t invent a bug just to exercise the workflow/);
});

test("wide proof receipts and comparison tables are keyboard-accessible", async () => {
  const [home, proof, caseStudy] = await Promise.all([
    render("/").then((response) => response.text()),
    render("/proof/").then((response) => response.text()),
    render("/case-studies/terminal-state-mismatch/").then((response) => response.text()),
  ]);
  assert.match(home, /class="table-wrap" role="region" aria-label="Factory comparison table" tabindex="0"/);
  assert.match(home, /href="\/case-studies\/development-hydration-warning\/"/);
  assert.match(proof, /role="region" aria-label="Factory gate output" tabindex="0"/);
  assert.match(caseStudy, /role="region" aria-label="Baseline false-pass receipt" tabindex="0"/);
  const fullRun = await render("/case-studies/development-hydration-warning/").then((response) => response.text());
  assert.match(fullRun, /role="region" aria-label="Baseline desktop and mobile results" tabindex="0"/);
  assert.match(fullRun, /role="region" aria-label="Fixed-site desktop and mobile results" tabindex="0"/);
});

test("unknown routes return the custom 404", async () => {
  const response = await render("/does-not-exist/");
  assert.equal(response.status, 404);
  assert.match(await response.text(), /This route did not earn “delivered.”/);
});

test("Cloudflare serves built assets before falling back to the SSR worker", async () => {
  const config = JSON.parse(
    await readFile(new URL("../wrangler.jsonc", import.meta.url), "utf8"),
  );

  assert.notEqual(config.assets?.run_worker_first, true);
});

test("GitHub Actions validates the site without deploying it", async () => {
  const workflowsDir = new URL("../../.github/workflows/", import.meta.url);
  const workflowNames = (await readdir(workflowsDir)).filter((name) => /\.ya?ml$/.test(name));
  const workflows = await Promise.all(workflowNames.map(async (name) =>
    [name, await readFile(new URL(name, workflowsDir), "utf8")],
  ));
  const siteWorkflow = workflows.find(([name]) => name === "deploy-site.yml")?.[1];
  assert.ok(siteWorkflow, "site validation workflow must exist");
  assert.match(siteWorkflow, /name: Validate Factory site/);
  assert.match(siteWorkflow, /pull_request:/);
  assert.match(siteWorkflow, /push:/);
  assert.match(siteWorkflow, /run: npm run audit/);
  assert.match(siteWorkflow, /run: npm test/);
  assert.match(siteWorkflow, /HYDRATION_SERVER_MODE=production npm run test:hydration/);
  const deployCommand = /cloudflare\/wrangler-action|wrangler\s+deploy|secrets\.CLOUDFLARE_(?:API_TOKEN|ACCOUNT_ID)/i;
  assert.throws(() => assert.doesNotMatch("uses: cloudflare/wrangler-action@v4", deployCommand),
    "the policy test must reject the former deployment action");
  for (const [name, source] of workflows) {
    assert.doesNotMatch(source, deployCommand,
      `${name} must not deploy Factory from GitHub Actions`);
  }
});

test("the public workflow distinguishes local, pending and delivered work", async () => {
  for (const route of ["/", "/how-it-works/", "/essays/right-to-say-not-delivered/"]) {
    const html = await (await render(route)).text();
    for (const state of ["ready-for-commit", "pending-delivery", "delivered", "delivered-with-gaps", "blocked", "intentionally-unchanged"]) {
      assert.ok(html.includes(`<code>${state}</code>`), `${route} is missing ${state}`);
    }
  }
  const guide = await (await render("/how-it-works/")).text();
  assert.match(guide, /id="overnight"/);
  assert.match(guide, /scripts\/status.py/);
  const changes = await (await render("/changelog/")).text();
  assert.match(changes, /Unreleased.*October 13, 2026/s);
  for (const pr of [46, 55, 60, 61, 65, 66, 67, 69, 90, 96]) {
    assert.ok(changes.includes(`href="https://github.com/oleg-koval/factory/pull/${pr}"`));
  }
});
