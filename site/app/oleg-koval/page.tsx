import type { Metadata } from "next";
import { SiteFooter } from "../_components/SiteFooter";
import { SiteHeader } from "../_components/SiteHeader";
import { StructuredData } from "../_components/StructuredData";

export const metadata: Metadata = {
  title: "Oleg Koval | Engineer and creator of Factory",
  description: "Oleg Koval explains why he built Factory for Claude Code and Codex and shares the tests, pull requests and failures behind it.",
  alternates: { canonical: "/oleg-koval/" },
  openGraph: { title: "Oleg Koval | Engineer and creator of Factory", description: "Oleg Koval explains why he built Factory for Claude Code and Codex and shares the tests, pull requests and failures behind it.", url: "/oleg-koval/", type: "profile", images: [{ url: "/og-factory.png", width: 1200, height: 630 }] },
};

export default function OlegPage() {
  return (
    <>
      <StructuredData data={{
        "@context": "https://schema.org", "@type": "ProfilePage", name: "Oleg Koval",
        url: "https://factory.olegkoval.com/oleg-koval/",
        mainEntity: { "@type": "Person", name: "Oleg Koval", url: "https://olegkoval.com/", sameAs: ["https://github.com/oleg-koval", "https://www.linkedin.com/in/kovaloleg/", "https://olko.substack.com/"] },
      }} />
      <SiteHeader />
      <main className="inner-page">
        <header className="profile-hero">
          <div className="profile-monogram" aria-hidden="true">OK</div>
          <div><p className="eyebrow">Oleg Koval / lead engineer + fractional CTO</p><h1>I’m Oleg Koval. I built Factory.</h1><p className="page-deck">I’ve spent more than ten years building software in fintech, e-commerce and mobility. These days I’m interested in how engineers review code written by agents.</p></div>
        </header>

        <section className="profile-body">
          <aside><span>Operating principle</span><blockquote>Trust the claim only when another engineer can inspect the evidence behind it.</blockquote></aside>
          <div>
            <h2>Why Factory exists</h2>
            <p>When I review a bug fix, I want to see the test fail on the original code. A passing test on the new branch only tells me half the story.</p>
            <p>I built Factory so I could find that test, the patch and the review in one run record without scrolling back through a conversation.</p>
            <p>I still have to decide whether we picked the right problem and whether the fix is worth shipping.</p>
          </div>
        </section>

        <section className="work-evidence">
          <div className="section-heading"><p className="eyebrow">Selected work</p><h2>Tests and case studies</h2><p>Here are two bugs in Factory itself and the checks you can run locally.</p></div>
          <div className="link-ledger">
            <a href="/proof/"><span>01</span><strong>Runnable terminal gate</strong><em>False completion rejected; corrected record accepted</em><b>↗</b></a>
            <a href="/case-studies/terminal-state-mismatch/"><span>02</span><strong>Gate bypass case study</strong><em>Regression, before state, and fixed refusal</em><b>↗</b></a>
            <a href="/case-studies/development-hydration-warning/"><span>03</span><strong>Full hydration run</strong><em>Warning reproduced at two widths; deployed fix verified</em><b>↗</b></a>
            <a href="/how-it-works/"><span>04</span><strong>Delivery contract</strong><em>Seven gates shared by Claude Code and Codex</em><b>↗</b></a>
            <a href="/essays/right-to-say-not-delivered/"><span>05</span><strong>The argument</strong><em>Why a software factory needs refusal states</em><b>↗</b></a>
          </div>
        </section>

        <section className="terminal-section profile-topics">
          <div className="section-heading">
            <p className="eyebrow">Code review</p>
            <h2>Three questions I ask about a fix</h2>
            <p>The answers should be in the run record.</p>
          </div>
          <div className="terminal-grid">
            <article><code>01 / SCOPE</code><p>Which reported behavior did the patch change?</p></article>
            <article><code>02 / TESTS</code><p>Does the regression test fail when I remove the patch?</p></article>
            <article><code>03 / CI</code><p>Did CI check the exact commit I’m reviewing?</p></article>
          </div>
          <a className="text-link section-link" href="/proof/">Run the examples locally <span aria-hidden="true">↗</span></a>
        </section>

        <section className="elsewhere-section"><p className="eyebrow">Elsewhere</p><div><a href="https://olegkoval.com/">Portfolio ↗</a><a href="https://github.com/oleg-koval">GitHub ↗</a><a href="https://www.linkedin.com/in/kovaloleg/">LinkedIn ↗</a><a href="https://olko.substack.com/">Writing ↗</a></div></section>
      </main>
      <SiteFooter />
    </>
  );
}
