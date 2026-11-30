"use client";

import { Suspense, useEffect, useState, useSyncExternalStore } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import { ChurningLoader } from "@/components/ChurningLoader";

const SUB_MESSAGES = [
  "Reading every paragraph carefully…",
  "Matching clauses against Massachusetts tenant law…",
  "Identifying unusual or one-sided language…",
  "Estimating potential recovery amounts…",
  "Checking security-deposit and fee terms…",
  "Reviewing notice and termination provisions…",
  "Almost there — compiling your report…",
];

function ProgressBar({ progress, failed }: { progress: number; failed: boolean }) {
  return (
    <div className="relative h-1.5 w-full overflow-hidden rounded-full bg-[rgba(107,107,99,0.10)]">
      <div
        className="absolute inset-y-0 left-0 overflow-hidden rounded-full transition-[width] duration-700 ease-out"
        style={{
          width: `${progress}%`,
          background: failed ? "var(--sev-illegal)" : "linear-gradient(90deg, var(--accent-deep), var(--accent) 60%, #E8A47A)",
          boxShadow: failed ? "0 0 10px rgba(229,72,77,0.35)" : "0 0 12px rgba(217,119,87,0.45)",
        }}
      >
        {!failed && (
          <div aria-hidden className="absolute inset-y-0 w-2/5 rounded-full"
            style={{ background: "linear-gradient(90deg, transparent, rgba(255,255,255,0.55), transparent)", animation: "sheenSlide 1.8s ease-in-out infinite" }} />
        )}
      </div>
    </div>
  );
}

function SubMessage() {
  const [idx, setIdx] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setIdx((i) => (i + 1) % SUB_MESSAGES.length), 5000);
    return () => clearInterval(t);
  }, []);
  return (
    <p key={idx} className="min-h-5 text-[13px] leading-normal text-[var(--ink-subtle)]" style={{ animation: "fadeSlideUp .4s ease both" }}>
      {SUB_MESSAGES[idx]}
    </p>
  );
}

function PiiNote({ count }: { count: number | null }) {
  return (
    <div className="flex items-center gap-2 rounded-full border border-[rgba(63,163,114,0.16)] bg-[rgba(63,163,114,0.07)] px-4 py-2.5"
      style={{ animation: "fadeSlideUp .55s cubic-bezier(.16,1,.3,1) .5s both" }}>
      <span aria-hidden className="relative inline-flex h-2.5 w-2.5 shrink-0 items-center justify-center">
        <span className="absolute inset-0 rounded-full bg-[var(--sev-favorable)]" style={{ animation: "statusPulse 2.4s ease-in-out infinite" }} />
        <span className="relative h-1.5 w-1.5 rounded-full bg-[var(--sev-favorable)]" />
      </span>
      <span className="text-xs text-[var(--sev-favorable)]">
        {count
          ? `${count} piece${count === 1 ? "" : "s"} of personal information removed before the AI sees the text`
          : "Personal details are removed on the server before the AI sees the text"}
      </span>
    </div>
  );
}

const noopSubscribe = () => () => {};

function readPiiCount(fileId: string): number | null {
  try {
    const raw = sessionStorage.getItem(`pii:${fileId}`);
    const total = raw ? Object.values(JSON.parse(raw) as Record<string, number>).reduce((s, n) => s + n, 0) : 0;
    return total || null;
  } catch {
    return null;
  }
}

function Processing() {
  const params = useSearchParams();
  const router = useRouter();
  const fileId = params.get("file_id") ?? "";

  const [progress, setProgress] = useState(10);
  const [message, setMessage] = useState("Starting analysis…");
  const [failed, setFailed] = useState(false);
  const [retryNonce, setRetryNonce] = useState(0);
  // Count stashed by the upload step (client-only; null during SSR).
  const piiCount = useSyncExternalStore(noopSubscribe, () => readPiiCount(fileId), () => null);

  const retry = async () => {
    setFailed(false);
    setProgress(10);
    setMessage("Restarting analysis…");
    try {
      await api.analyze(fileId);
      setRetryNonce((n) => n + 1);
    } catch (e) {
      setFailed(true);
      setMessage((e as Error).message);
    }
  };

  useEffect(() => {
    if (!fileId) return;
    let active = true;
    let misses = 0;
    const tick = async () => {
      try {
        const s = await api.status(fileId);
        if (!active) return;
        misses = 0;
        setProgress(s.progress);
        setMessage(s.message);
        if (s.status === "completed") return router.push(`/results/${fileId}`);
        if (s.status === "failed") {
          setFailed(true);
          setMessage("Analysis failed. Please try again.");
          return;
        }
      } catch {
        // Tolerate cold-start blips, but don't poll a dead job forever.
        if (++misses > 30 && active) {
          setFailed(true);
          setMessage("Lost contact with the server. Try again in a moment.");
          return;
        }
      }
      if (active) setTimeout(tick, 1000);
    };
    void tick();
    return () => { active = false; };
  }, [fileId, router, retryNonce]);

  const steps = [
    { label: "Upload", done: true },
    { label: "Analysis", done: progress >= 90 },
    { label: "Report", done: false },
  ];

  return (
    <main className="mx-auto flex min-h-screen max-w-lg flex-col items-center justify-center gap-5 px-6">
      <div className="glass-card w-full px-11 pb-11 pt-12" style={{ animation: "cardIn .65s cubic-bezier(.16,1,.3,1) both" }}>
        <div className="flex flex-col items-center gap-8">
          <ChurningLoader failed={failed} />

          <div className="flex w-full flex-col items-center gap-2 text-center">
            <p className="mb-0.5 text-[10px] font-bold uppercase tracking-[0.16em] text-[var(--accent)] opacity-70">Clause</p>
            <p key={message} aria-live="polite"
              className={`text-[17px] font-semibold leading-snug tracking-[-0.025em] ${failed ? "text-[var(--sev-illegal)]" : "text-[var(--ink)]"}`}
              style={{ animation: "fadeSlideUp .35s ease both" }}>
              {message}
            </p>
            {!failed && <SubMessage />}
          </div>

          <div className="flex w-full flex-col gap-2">
            <ProgressBar progress={progress} failed={failed} />
            <div className="flex items-center justify-between">
              <span className="text-[11px] tracking-[0.02em] text-[var(--ink-subtle)]">
                {failed ? "Error" : progress < 100 ? "Analysing" : "Complete"}
              </span>
              <span className={`text-xs font-semibold tabular-nums ${failed ? "text-[var(--sev-illegal)]" : "text-[var(--accent-deep)]"}`}>
                {progress}%
              </span>
            </div>
          </div>

          {failed && (
            <div className="flex gap-3">
              <button type="button" onClick={retry} className="btn-primary px-6 py-2.5">Try again</button>
              <button type="button" onClick={() => router.push("/analyze")} className="btn-ghost px-6 py-2.5">Upload another</button>
            </div>
          )}

          <div aria-hidden className="h-px w-full bg-[rgba(107,107,99,0.10)]" />

          <div className="flex w-full items-center justify-center gap-6">
            {steps.map((step, i) => (
              <div key={step.label} className="flex items-center gap-2">
                {i > 0 && <div aria-hidden className={`h-px w-5 transition-colors duration-500 ${step.done ? "bg-[var(--accent)]" : "bg-[rgba(107,107,99,0.18)]"}`} />}
                <div className="flex flex-col items-center gap-1">
                  <div className={`h-2 w-2 rounded-full transition-all duration-500 ${step.done ? "bg-[var(--accent)] shadow-[0_0_8px_rgba(217,119,87,0.45)]" : "bg-[rgba(107,107,99,0.2)]"}`} />
                  <span className={`text-[9px] font-semibold uppercase tracking-[0.08em] transition-all duration-500 ${step.done ? "text-[var(--accent-deep)]" : "text-[var(--ink-subtle)] opacity-55"}`}>
                    {step.label}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <PiiNote count={piiCount} />
    </main>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<main className="flex min-h-screen items-center justify-center"><p className="text-sm text-[var(--ink-subtle)]">Loading…</p></main>}>
      <Processing />
    </Suspense>
  );
}
