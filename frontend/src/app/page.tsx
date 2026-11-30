"use client";

import Link from "next/link";
import { ServerWarmup } from "@/components/ServerWarmup";
import { useSession } from "@/lib/auth";

const FEATURES = [
  { title: "Exact clause highlights", body: "Every finding is pinned to the precise sentence in your PDF." },
  { title: "Grounded citations", body: "Only statutes, regulations and case law from a curated Massachusetts corpus. No invented law." },
  { title: "Private by design", body: "Names, addresses and contact details are stripped on our server before any text reaches the AI model." },
];

// Product entry: two clear paths. A sample walkthrough that loads instantly, and
// a guest upload. Signing in is optional and only needed to keep a case history.
export default function Home() {
  const email = useSession();

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-3xl flex-col items-center justify-center px-6 py-16 text-center">
      <span className="pill-accent enter-0 mb-6">
        <svg width="12" height="12" viewBox="0 0 14 14" fill="none" aria-hidden>
          <path d="M7 1L2 3.5v4c0 2.5 2.2 4.7 5 5 2.8-.3 5-2.5 5-5v-4L7 1z" fill="var(--accent)" />
        </svg>
        Clause · Massachusetts rental leases
      </span>

      <h1 className="enter-1 mb-4 text-[clamp(2.4rem,6vw,3.4rem)] font-[650] leading-[1.05] tracking-[-0.04em] text-[var(--ink)]">
        Know what you&rsquo;re <span className="text-[var(--accent)]">signing.</span>
      </h1>
      <p className="enter-2 mb-9 max-w-lg text-base font-medium leading-relaxed text-[var(--ink-muted)]">
        Clause reads a residential lease, flags clauses that break Massachusetts tenant law,
        explains why with the statute&rsquo;s own words, and estimates what you could recover.
      </p>

      <div className="enter-3 flex flex-col items-center gap-3 sm:flex-row">
        <Link href="/results/sample" className="btn-primary px-7 py-3.5 text-[15px]">
          Try a sample lease
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden>
            <path d="M3 7h8M8 4l3 3-3 3" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </Link>
        <Link href="/analyze" className="btn-ghost px-7 py-3.5 text-[15px]">
          Upload your own lease
        </Link>
      </div>
      <p className="enter-3 mt-4 text-xs text-[var(--ink-subtle)]">
        The sample opens instantly, with no sign-up. Uploads work as a guest too.{" "}
        {email ? (
          <Link href="/dashboard" className="font-medium text-[var(--accent-deep)] underline-offset-2 hover:underline">
            Go to your cases →
          </Link>
        ) : (
          <Link href="/login" className="font-medium text-[var(--accent-deep)] underline-offset-2 hover:underline">
            Sign in to save your cases
          </Link>
        )}
      </p>

      <ServerWarmup className="enter-4 mt-6 min-h-4" />

      <div className="enter-5 mt-12 grid w-full gap-3 text-left sm:grid-cols-3">
        {FEATURES.map((f) => (
          <div key={f.title} className="step-card rounded-2xl border border-[rgba(107,107,99,0.11)] bg-[rgba(240,238,230,0.5)] p-5 backdrop-blur-sm">
            <p className="mb-1.5 text-sm font-semibold tracking-[-0.02em] text-[var(--ink)]">{f.title}</p>
            <p className="text-xs leading-relaxed text-[var(--ink-muted)]">{f.body}</p>
          </div>
        ))}
      </div>
    </main>
  );
}
