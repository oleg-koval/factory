import type { Metadata } from "next";
import { SiteFooter } from "../../_components/SiteFooter";
import { terminalStates } from "../../_components/terminalStates";
import { SiteHeader } from "../../_components/SiteHeader";
import { StructuredData } from "../../_components/StructuredData";

export const metadata: Metadata = {
  title: "When should an AI coding agent say “not delivered”?",
  description: "A coding agent reported success with five questions unanswered. Oleg Koval explains which checks now stop Factory from making the same mistake.",
  alternates: { canonical: "/essays/right-to-say-not-delivered/" },
  openGraph: { title: "When should an AI coding agent say “not delivered”?", description: "A coding agent reported success with five questions unanswered. Oleg Koval explains which checks now stop Factory from making the same mistake.", url: "/essays/right-to-say-not-delivered/", type: "article", images: [{ url: "/og-factory.png", width: 1200, height: 630 }] },
};

export default function EssayPage() {
  return (
    <>
      <StructuredData data={{
        "@context": "https://schema.org", "@type": "TechArticle",
        headline: "When should an AI coding agent say “not delivered”?",
        description: metadata.description,
        datePublished: "2026-09-21", dateModified: "2026-12-26",
        author: { "@type": "Person", name: "Oleg Koval", url: "https://factory.olegkoval.com/oleg-koval/" },
        mainEntityOfPage: "https://factory.olegkoval.com/essays/right-to-say-not-delivered/",
      }} />
      <SiteHeader />
      <main className="article-page">
        <header className="article-hero">
          <p className="eyebrow">Essay / delivery systems</p>
          <h1>Your software factory needs the right to say “not delivered.”</h1>
          <p className="article-lede">An agent marked a change as delivered with five blocking questions still open. I wanted to know how it had got that far.</p>
          <div className="article-byline"><span>By <a href="/oleg-koval/">Oleg Koval</a></span><span>21 September 2026</span><span>3 minute read</span></div>
        </header>

        <article className="article-body">
          <p className="dropcap">When an agent says “done,” I have two questions before I even open the diff. Did the test ever fail? Which commit did CI check?</p>
          <p>Those answers change how I read a patch. A passing test that also passed before the fix tells me very little. A green check on yesterday’s commit tells me even less about the code I’m looking at today.</p>

          <h2>What has to be true before a run can finish?</h2>
          <p>In Factory, the agent writes down what the change must do, how it tested each requirement and which decisions are still open. A script reads that record when the agent asks to mark the run as delivered.</p>
          <aside className="article-pullquote">If I have to read the entire chat to decide whether the fix worked, the handoff is incomplete.</aside>

          <h2>The failure that became the first gate</h2>
          <p>The same run had a second problem. Two acceptance criteria were marked <code>partly met</code>, a phrase that sounded encouraging but had no enforceable meaning.</p>
          <p>The prose rules already said not to do this. The run did it anyway.</p>
          <p>Factory now accepts only three acceptance-criterion results: <code>met</code>, <code>unrunnable</code>, or <code>failed</code>. An unanswered blocking question prevents delivery. An unrunnable check is not silently promoted to success; it requires a named gap and explicit acceptance before the run can use <code>delivered-with-gaps</code>.</p>
          <div className="article-proof"><span>Runnable receipt</span><pre><code>{`[false-delivery] exit=1\nGATE: BLOCKED\n5 blocking questions unanswered\n2 acceptance criteria invalid`}</code></pre><a href="/proof/">Inspect the complete proof ↗</a></div>

          <h2>“Blocked” is a product feature</h2>
          <p>Two changes can pass the same local tests and have very different prospects. One is still on a laptop. The other is waiting for CI. Factory distinguishes six outcomes.</p>
          <ul>
            {terminalStates.map(([state, meaning]) => (
              <li key={state}><code>{state}</code> — {meaning}</li>
            ))}
          </ul>
          <p>That distinction tells me what to do next. I can review a local diff, look up a failing CI job or answer the question holding up the work.</p>

          <h2>The gate must be allowed to fail too</h2>
          <p>An executable gate is not automatically trustworthy. It is software, and software can encode the wrong rule.</p>
          <p>While preparing Factory’s public proof, the gate exposed its own defect. It validated the terminal requested on the command line but did not compare that request with the terminal already recorded in the run state. A caller could ask it to validate <code>delivered</code> against a run recorded as <code>blocked</code>. If the other checks were clean, the old gate returned <code>PASS</code>.</p>
          <p>The <a href="/case-studies/terminal-state-mismatch/">terminal-state mismatch case study</a> preserves the baseline output, the regression, and the fixed refusal. That bug is part of the product story, not an embarrassment edited out of it. A quality system earns trust by making its claims falsifiable—including claims about itself.</p>

          <h2>What I want to find in a handoff</h2>
          <p>For a bug fix, I look for the command that reproduced it and the commit that changed the result. I also want to see what happened when the agent took the patch back out. If the test still passed, what was it testing?</p>
          <p>On this site, a React hydration warning appeared only in development. A production test would have passed all along. The <a href="/case-studies/development-hydration-warning/">browser regression test</a> caught it again as soon as we removed the fix.</p>
          <p className="article-ending">Sometimes the most useful line in a handoff is the one that tells me exactly why the work is still blocked.</p>
        </article>

        <section className="article-next"><p className="eyebrow">Continue</p><h2>Run the check on the five unanswered questions.</h2><a className="button button-primary" href="/proof/">Open the runnable proof <span aria-hidden="true">↗</span></a></section>
      </main>
      <SiteFooter />
    </>
  );
}
