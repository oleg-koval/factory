import type { Metadata } from "next";
import { CompleteRunMap } from "../_components/RunMap";
import { SiteFooter } from "../_components/SiteFooter";
import { SiteHeader } from "../_components/SiteHeader";
import { StructuredData } from "../_components/StructuredData";

export const metadata: Metadata = {
  title: "How Factory runs a coding task from ticket to pull request",
  description:
    "Follow a Factory run from a bug report to a pull request. See how to run one approved step in Codex overnight and check what still needs your decision.",
  alternates: { canonical: "/how-it-works/" },
  openGraph: {
    title: "How Factory runs a coding task from ticket to pull request",
    description:
      "Follow a Factory run from a bug report to a pull request. See how to run one approved step in Codex overnight and check what still needs your decision.",
    url: "/how-it-works/",
    type: "article",
    images: [{ url: "/og-factory.png", width: 1200, height: 630 }],
  },
  twitter: {
    card: "summary_large_image",
    title: "How Factory runs a coding task from ticket to pull request",
    description:
      "Follow a Factory run from a bug report to a pull request. See how to run one approved step in Codex overnight and check what still needs your decision.",
    images: ["/og-factory.png"],
  },
};

export default function HowItWorksPage() {
  return (
    <>
      <StructuredData data={{
        "@context": "https://schema.org",
        "@type": "TechArticle",
        headline: "How Factory runs a coding task from ticket to pull request",
        description: metadata.description,
        dateModified: "2026-12-26",
        author: {
          "@type": "Person",
          name: "Oleg Koval",
          url: "https://factory.olegkoval.com/oleg-koval/",
        },
        mainEntityOfPage: "https://factory.olegkoval.com/how-it-works/",
        about: [
          "AI coding agent workflow",
          "human-in-the-loop software delivery",
          "software verification gates",
        ],
      }} />
      <SiteHeader />
      <main className="inner-page run-map-page">
        <header className="page-hero run-map-hero">
          <p className="eyebrow">Factory workflow</p>
          <h1>How Factory takes a ticket to a pull request</h1>
          <p className="page-deck">
            Follow one ticket through nine phases. See what Codex can do overnight, when you need to step in and how Factory verifies a pull request before calling it delivered.
          </p>
          <div className="run-hero-command">
            <span>Run one session</span>
            <code>scripts/run.sh &lt;slug&gt; --max 1</code>
          </div>
        </header>

        <CompleteRunMap />
      </main>
      <SiteFooter />
    </>
  );
}
