import { terminalStates } from "./_components/terminalStates";
import type { Metadata } from "next";
import { ProofExplorer } from "./_components/ProofExplorer";
import { RunMapOverview } from "./_components/RunMap";
import { SiteFooter } from "./_components/SiteFooter";
import { SiteHeader } from "./_components/SiteHeader";
import { StructuredData } from "./_components/StructuredData";

export const metadata: Metadata = {
  title: "Factory | Verify code changes in Claude Code and Codex",
  description:
    "Factory is an open-source skill for Claude Code and Codex. Check bug fixes against failing tests, review the diff and verify CI on the commit you pushed.",
  alternates: { canonical: "/" },
  openGraph: {
    title: "Factory | Verify code changes in Claude Code and Codex",
    description:
      "Factory is an open-source skill for Claude Code and Codex. Check bug fixes against failing tests, review the diff and verify CI on the commit you pushed.",
    url: "/",
    type: "website",
    images: [{ url: "/og-factory.png", width: 1200, height: 630 }],
  },
};

const gates = [
  ["01", "Intake", "Separate the reported symptom from evidence. Write acceptance criteria that can fail."],
  ["02", "Isolate", "Create a clean branch and worktree. Measure the baseline where the work will run."],
  ["03", "Diagnose", "Reproduce the problem, name the cause, and keep the unknowns visible."],
  ["04", "Plan", "Agree on what to change and resolve any decisions that affect the fix."],
  ["05", "Build", "Test and review one milestone at a time. Demonstrate each release checkpoint."],
  ["06", "Prove", "Remove the fix and watch the test fail. Check the code that calls it."],
  ["07", "Stop", "Check the results and record what shipped or what still needs work."],
];

const failures = [
  {
    title: "Five unanswered questions still looked green",
    body: "The original run counted two requirements as partly met. Factory now rejects that status and lists each unanswered blocking question.",
    mark: "5 + 2",
  },
  {
    title: "A concurrency test missed the race",
    body: "The test never put the two operations in the order that triggered the bug. Factory now reruns the whole test file with the patch removed.",
    mark: "red → green → red",
  },
  {
    title: "A blocked run passed the check",
    body: "The script trusted the requested status and ignored the one on disk. A regression test now covers that mismatch.",
    mark: "blocked ≠ delivered",
  },
];

export default function Home() {
  return (
    <>
      <StructuredData data={{
        "@context": "https://schema.org",
        "@graph": [
          {
            "@type": "WebSite",
            "@id": "https://factory.olegkoval.com/#website",
            name: "Factory",
            url: "https://factory.olegkoval.com/",
            description: "Factory is an open-source skill for Claude Code and Codex. Check bug fixes against failing tests, review the diff and verify CI on the commit you pushed.",
            author: { "@id": "https://factory.olegkoval.com/oleg-koval/#person" },
          },
          {
            "@type": "SoftwareSourceCode",
            name: "Factory",
            codeRepository: "https://github.com/oleg-koval/factory",
            license: "https://opensource.org/license/mit",
            programmingLanguage: ["Markdown", "Python", "Shell"],
            runtimePlatform: ["Claude Code", "Codex"],
            author: {
              "@type": "Person",
              "@id": "https://factory.olegkoval.com/oleg-koval/#person",
              name: "Oleg Koval",
              url: "https://factory.olegkoval.com/oleg-koval/",
            },
          },
        ],
      }} />
      <SiteHeader />
      <main>
        <section className="hero" id="top">
          <div className="hero-studio-meta">
            <p className="eyebrow">Open-source agent skill for Claude Code + Codex</p>
            <span>Factory / example bug fix</span>
          </div>
          <div className="hero-studio-layout">
            <div className="hero-message">
              <h1>
                <span>Verify bug fixes</span>{" "}
                <span>in Claude Code</span>{" "}
                <span>and Codex.</span>
              </h1>
              <div className="hero-lower">
                <p className="hero-copy">Factory is an open-source skill for Claude Code and Codex. Your agent reproduces the bug, tests the fix, then temporarily removes the patch to make sure the test catches the original failure.</p>
                <div className="hero-actions">
                  <a className="button button-primary" href="#run-flow">Run the flow <span aria-hidden="true">↓</span></a>
                  <a className="text-link" href="/install/">Install Factory <span aria-hidden="true">↗</span></a>
                </div>
              </div>
            </div>
            <aside className="studio-contact-sheet" aria-label="The four parts of a Factory delivery decision">
              <div className="studio-tape">Example run</div>
              <div className="specimen-frame specimen-claim">
                <div className="specimen-meta"><span>01</span><strong>Claim</strong></div>
                <div className="specimen-mark" aria-hidden="true"><i /><i /><i /></div>
                <p>Agent fixes a bug</p>
              </div>
              <div className="specimen-frame specimen-evidence">
                <div className="specimen-meta"><span>02</span><strong>Evidence</strong></div>
                <div className="specimen-mark" aria-hidden="true"><i /><i /><i /></div>
                <p>Test passes</p>
              </div>
              <div className="specimen-frame specimen-gate">
                <div className="specimen-meta"><span>03</span><strong>Gate</strong></div>
                <div className="specimen-mark" aria-hidden="true"><i /><i /><i /></div>
                <p>Remove the fix</p>
              </div>
              <div className="specimen-frame specimen-state">
                <div className="specimen-meta"><span>04</span><strong>State</strong></div>
                <div className="specimen-question" aria-hidden="true">?</div>
                <p>Does the test fail?</p>
              </div>
            </aside>
          </div>
          <dl className="proof-strip" aria-label="Factory properties">
            <div><dt>Isolated worktree</dt><dd>Work on a separate branch</dd></div>
            <div><dt>Tests fail first</dt><dd>Reproduce the bug before editing</dd></div>
            <div><dt>Code review</dt><dd>Review each step and the full diff</dd></div>
            <div><dt>Pull request checks</dt><dd>Match CI to the pushed commit</dd></div>
          </dl>
        </section>

        <div className="process-ticker" role="region" aria-label="Factory delivery phases" tabIndex={0}>
          <span>Intake</span><span>Isolate</span><span>Diagnose</span><span>Plan</span>
          <span>Build</span><span>Prove</span><span>Stop</span>
        </div>

        <RunMapOverview />

        <section className="proof-section" id="proof">
          <div className="section-heading">
            <p className="eyebrow">Example / failed check</p>
            <h2>Five questions were still open.</h2>
            <p>
              The agent reported success. Two requirements were marked “partly met” and five decisions still needed answers. Run the same check locally to see why it fails.
            </p>
          </div>
          <ProofExplorer />
          <aside className="evidence-boundary">
            <span>About this example</span>
            <p>
              This example recreates the failure with private details removed. <a href="/case-studies/development-hydration-warning/">Inspect a separate full run from baseline reproduction through deployment</a>. No adoption, speed, or defect-reduction claim is implied.
            </p>
          </aside>
          <div className="section-actions">
            <a className="button button-outline" href="/proof/">Inspect every receipt <span aria-hidden="true">↗</span></a>
          </div>
        </section>

        <section className="gates-section" id="how-it-works">
          <div className="section-heading">
            <p className="eyebrow">Workflow overview</p>
            <h2>How Factory checks a bug fix</h2>
            <p>Start with a bug report. Follow the test, the patch and the pull request through review.</p>
          </div>
          <ol className="gate-list">
            {gates.map(([number, title, body]) => (
              <li key={number}>
                <span>{number}</span>
                <h3>{title}</h3>
                <p>{body}</p>
              </li>
            ))}
          </ol>
          <a className="text-link section-link" href="/how-it-works/">Follow all nine phases <span aria-hidden="true">↗</span></a>
        </section>

        <section className="failure-section">
          <div className="section-heading">
            <p className="eyebrow">Bug reports</p>
            <h2>Three bugs that changed Factory</h2>
            <p>One of them was in the script that decides whether a run can finish.</p>
          </div>
          <div className="failure-grid">
            {failures.map((failure, index) => (
              <article key={failure.title}>
                <div className="failure-mark"><span>0{index + 1}</span><code>{failure.mark}</code></div>
                <h3>{failure.title}</h3>
                <p>{failure.body}</p>
              </article>
            ))}
          </div>
          <div className="section-actions">
            <a className="button button-outline" href="/case-studies/development-hydration-warning/">Inspect a full Factory run <span aria-hidden="true">↗</span></a>
          </div>
        </section>

        <section className="comparison-section">
          <div className="section-heading compact-heading">
            <p className="eyebrow">Code review</p>
            <h2>What to check before you merge</h2>
          </div>
          <div className="table-wrap" role="region" aria-label="Factory comparison table" tabIndex={0}>
            <table>
              <thead><tr><th scope="col">Decision</th><th scope="col">If you only have a summary</th><th scope="col">Factory</th></tr></thead>
              <tbody>
                <tr><th scope="row">Starting point</th><td>Prompt</td><td>Source evidence + testable criteria</td></tr>
                <tr><th scope="row">Workspace</th><td>Current checkout</td><td>Isolated worktree and branch</td></tr>
                <tr><th scope="row">Tests</th><td>Run after implementation</td><td>Fail, pass, remove fix, fail again</td></tr>
                <tr><th scope="row">Review</th><td>Latest diff</td><td>Milestones + callers + invariants</td></tr>
                <tr><th scope="row">Failure</th><td>Retry or summarize</td><td>Bounded loops + explicit blocked state</td></tr>
                <tr><th scope="row">Completion</th><td>Agent says done</td><td>Executable gate permits a claim</td></tr>
                <tr><th scope="row">Handoff</th><td>Chat summary</td><td>Matrix, commits, receipts, gaps</td></tr>
              </tbody>
            </table>
          </div>
        </section>

        <section className="terminal-section">
          <div className="section-heading">
            <p className="eyebrow">Six possible outcomes</p>
            <h2>Did the code reach the pull request?</h2>
            <p>Local tests passed. Has the change been pushed? Did CI check the same commit? Factory records the answer at each handoff.</p>
          </div>
          <div className="terminal-grid">
            {terminalStates.map(([state, meaning]) => (
              <article key={state}>
                <code>{state}</code>
                <p>{meaning}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="essay-promo">
          <p className="eyebrow">Essay by Oleg Koval</p>
          <blockquote>Your software factory needs the right to say “not delivered.”</blockquote>
          <p>
            What should happen when the tests pass but the person who requested the change still has a decision to make?
          </p>
          <a className="button button-inverse" href="/essays/right-to-say-not-delivered/">Read the essay <span aria-hidden="true">↗</span></a>
        </section>

        <section className="install-promo">
          <div>
            <p className="eyebrow">Claude Code and Codex</p>
            <h2>Try a read-only review.</h2>
            <p>
              Run this command from the repository you want to review. Then ask Factory about a change you’re considering.
            </p>
          </div>
          <div className="install-preview">
            <p className="release-note"><span>Public source</span> Project-local install checked 2026-09-28.</p>
            <pre><code>{`# Install the verified project-local skill for both agents\nnpx --yes skills add oleg-koval/factory -a claude-code -a codex -y\n\n# Claude Code\n/factory consult "Review this change request"\n\n# Codex\n$factory consult "Review this change request"`}</code></pre>
            <p>Consult answers in chat and does not write files. Start a full run with a ticket, Sentry URL, or plain-language request.</p>
            <p className="install-note">Already have a user-wide <code>factory</code> skill? Tell Codex: “Use <code>.agents/skills/factory/SKILL.md</code> specifically.”</p>
            <a className="text-link" href="/install/">Read the install and verification guide <span aria-hidden="true">↗</span></a>
          </div>
        </section>

        <section className="author-promo">
          <div className="author-index">OK</div>
          <div>
            <p className="eyebrow">Built by Oleg Koval</p>
            <h2>Why I built Factory</h2>
            <p>
              I wanted to review a fix without reading the whole chat. I needed to see the failing test, the commit that fixed it and any checks the agent had to skip.
            </p>
            <a className="text-link" href="/oleg-koval/">More from Oleg <span aria-hidden="true">↗</span></a>
          </div>
        </section>

        <section className="closing-section">
          <p>Try the three examples in the repository.</p>
          <h2>Which runs should pass?</h2>
          <a className="button button-primary" href="/proof/">Compare the test results <span aria-hidden="true">↗</span></a>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
