import type { Metadata } from "next";
import { SiteFooter } from "../_components/SiteFooter";
import { SiteHeader } from "../_components/SiteHeader";
import { StructuredData } from "../_components/StructuredData";

export const metadata: Metadata = {
  title: "Factory changelog | Releases and changes on main",
  description: "Compare Factory releases with changes on main, including overnight runs in Codex, pull request checks and fixes to the delivery gate.",
  alternates: { canonical: "/changelog/" },
  openGraph: { title: "Factory changelog | Releases and changes on main", description: "Compare Factory releases with changes on main, including overnight runs in Codex, pull request checks and fixes to the delivery gate.", url: "/changelog/", type: "website", images: [] },
  twitter: { title: "Factory changelog | Releases and changes on main", description: "Compare Factory releases with changes on main, including overnight runs in Codex, pull request checks and fixes to the delivery gate.", images: [] },
};

const recent = [
  ["Added", "One approved step overnight", "Codex checks the sealed plan, linked worktree and budget before starting a local session. An interrupted attempt leaves a marker for review. Preview plans stay attended.", 96],
  ["Added", "Check progress from the command line", "The status command reports milestones, blockers and outstanding criteria. Missing evidence stays unknown. CI evidence must match the remote commit and be less than 24 hours old.", 55],
  ["Added", "Two outcomes before delivery", "A local run can stop at ready-for-commit. An open pull request with a pending or failed required check stays at pending-delivery.", 46],
  ["Fixed", "Green checks must match the commit", "Factory reads the live GitHub pull request and checks the exact pushed commit. An earlier green build cannot establish delivery for a later change.", 60],
  ["Added", "Review before the first push", "When a repository has a matching review checklist, Factory can check the branch before opening it to review bots. The run records why it skipped the check if the configuration does not match.", 46],
  ["Added", "Limit work to review capacity", "The optional dispatcher counts work already awaiting review. Concurrent workers reserve issues so two workers cannot claim the same ticket.", 61],
  ["Added", "Review the patch before publication", "With one review slot, inspect the patch and PR description together. Approval applies to that snapshot. A changed base or patch requires a fresh review.", 66],
  ["Fixed", "Incomplete handoffs stay visible", "The dispatcher checks the target repository’s PR template. Missing sections and headings containing only comments stop publication.", 67],
  ["Updated", "Check the handoff after a restart", "If GitHub takes time to show a completed handoff, the next dispatcher run verifies the review queue and issue label before releasing the slot.", 65],
  ["Updated", "A shorter path for small fixes", "A light run with one milestone skips a separate plan comparison and test-writing agent. The implementer still writes the test first and checks that removing the fix makes it fail.", 46],
  ["Fixed", "Every criterion needs a result", "The gate rejects a row with a missing status. A check that could not run needs a reason and an owner. Accepting that gap is a separate decision.", 90],
  ["Added", "An opt-in improvement pilot", "Compare six baseline runs with six pilot runs from the same repository and risk class. The protocol defines what to measure. No performance gain is claimed.", 69],
] as const;

const changes110 = [
  ["Added", "Approved scope stays locked", "New runs seal approved plans and detect later changes outside the agreed scope."],
  ["Added", "Milestone release checkpoints", "Each milestone can require a demonstration or release receipt, with an explicit human handoff when verification is pending."],
  ["Fixed", "Deferred ideas avoid missed or duplicate issues", "Quoted titles are matched safely, and interrupted issue creation resumes from persisted handoff state."],
  ["Fixed", "Site dependency audit", "The site audit now reports its time-limited advisory policy and checks the supported dependency set."],
];

const changes100 = [
  ["Added", "One provider-neutral skill", "Claude Code and Codex use the same contract while retaining native invocation and runners."],
  ["Added", "Three delivery tests you can run locally", "Run the same script against a complete record, an incomplete one and a run with conflicting statuses."],
  ["Added", "Machine-readable proof manifest", "The manifest lists the files and expected output for each test, along with what the test covers."],
  ["Added", "Nine-route discovery contract", "Unique metadata, canonical URLs, crawl rules, and evidence boundaries are checked locally and on the public site. Indexation remains unverified."],
  ["Updated", "Install verification boundary", "The public skill installs project-locally for Claude Code and Codex. On a machine with a same-name user-wide skill, Codex selected that copy; project-local selection in that collision case remains unverified."],
  ["Fixed", "Terminal-state mismatch bypass", "The gate now rejects a requested terminal that conflicts with the state already recorded by the run."],
  ["Fixed", "Ambiguous gate invocation", "Calls without exactly one phase or terminal now fail with a usage error."],
  ["Fixed", "Unsafe runner inputs", "The runner rejects path traversal, shell syntax in slugs, and non-integer session caps."],
];

export default function ChangelogPage() {
  return (
    <>
      <StructuredData data={{
        "@context": "https://schema.org", "@type": "CollectionPage",
        name: "Factory changelog | Releases and changes on main",
        url: "https://factory.olegkoval.com/changelog/",
        mainEntity: {
          "@type": "ItemList",
          itemListElement: [...recent, ...changes110, ...changes100].map(([, title], index) => ({ "@type": "ListItem", position: index + 1, name: title })),
        },
      }} />
      <SiteHeader />
      <main className="inner-page">
        <header className="page-hero page-hero-short"><p className="eyebrow">Changelog / Public source</p><h1>Factory changelog</h1><p className="page-deck">See what changed on the main branch since v1.1.0. Each entry links to the pull request behind it.</p></header>
        <section className="change-release" aria-label="Unreleased changes">
          <div className="release-title"><span>Unreleased</span><p>On main since v1.1.0</p><a className="text-link" href="/how-it-works/#overnight">Overnight guide ↗</a></div>
          <div className="change-list">
            {recent.map(([kind, title, body, pr]) => (
              <article key={title}>
                <span className={`change-kind change-${kind.toLowerCase()}`}>{kind}</span>
                <div>
                  <h2>{title}</h2><p>{body}</p>
                  <a className="text-link" aria-label={`Pull request ${pr} for ${title}`} href={`https://github.com/oleg-koval/factory/pull/${pr}`}>PR #{pr} ↗</a>
                </div>
              </article>
            ))}
          </div>
        </section>
        <section className="change-release">
          <div className="release-title"><span>v1.1.0</span><p>October 13, 2026 / public source</p></div>
          <div className="change-list">
            {changes110.map(([kind, title, body], index) => <article key={title}><span className={`change-kind change-${kind.toLowerCase()}`}>{kind}</span><div><h2>{title}</h2><p>{body}</p></div><span className="change-index">0{index + 1}</span></article>)}
          </div>
        </section>
        <section className="change-release">
          <div className="release-title"><span>v1.0.0</span><p>September 29, 2026 / first tagged release</p></div>
          <div className="change-list">
            {changes100.map(([kind, title, body], index) => <article key={title}><span className={`change-kind change-${kind.toLowerCase()}`}>{kind}</span><div><h2>{title}</h2><p>{body}</p></div><span className="change-index">{String(index + 1).padStart(2, "0")}</span></article>)}
          </div>
        </section>
        <section className="content-callout"><p className="eyebrow">Bug fix</p><h2>Why a blocked run used to pass</h2><p>A regression preserved a contradiction the original terminal check incorrectly passed. The fixed gate now names both states and exits 1.</p><a className="button button-primary" href="/case-studies/terminal-state-mismatch/">Inspect before and after <span aria-hidden="true">↗</span></a></section>
      </main>
      <SiteFooter />
    </>
  );
}
