"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import dynamic from "next/dynamic";
import { api, AnalysisResult, ApiError, saveBlob } from "@/lib/api";
import { useSession } from "@/lib/auth";
import { cleanPlaceholder, describeRedactions } from "@/lib/format";
import type { ScrollTarget } from "@/components/PdfHighlights";
import { ClauseCard } from "@/components/ClauseCard";
import { DemandLetterModal } from "@/components/DemandLetterModal";
import { SEVERITY_COLORS } from "@/app/theme";

// PdfHighlights touches the DOM (pdfjs + react-pdf-highlighter); disable SSR.
const PdfHighlights = dynamic(
  () => import("@/components/PdfHighlights").then((m) => ({ default: m.PdfHighlights })),
  { ssr: false, loading: () => <PdfPanel>Loading PDF viewer…</PdfPanel> }
);

const SAMPLE_ID = "sample";
const SEVERITIES = ["illegal", "high", "medium", "favorable"] as const;
const RISK_COLOR: Record<string, string> = {
  Critical: "var(--sev-illegal)", High: "var(--sev-high)", Medium: "var(--sev-medium)", Low: "var(--sev-favorable)",
};

function PdfPanel({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-[82vh] flex-col items-center justify-center gap-3 rounded-2xl bg-[var(--surface)] p-6 text-center text-sm text-[var(--ink-muted)]">
      {children}
    </div>
  );
}

function Stat({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <div>
      <p className="mb-0.5 text-xs uppercase tracking-wide text-[var(--ink-subtle)]">{label}</p>
      <p className="text-2xl font-semibold" style={{ color: color ?? "var(--ink)" }}>{value}</p>
    </div>
  );
}

function MetaBar({ meta }: { meta: AnalysisResult["documentMetadata"] }) {
  const p = meta?.parties;
  const fields: [string, string][] = [
    ["Landlord", p?.landlord], ["Tenant", p?.tenant], ["Property", p?.property],
    ["Monthly rent", meta?.monthlyRent], ["Lease term", meta?.leaseTerm], ["Security deposit", meta?.securityDeposit],
  ].map(([k, v]) => [k as string, cleanPlaceholder(v)]);
  if (!fields.some(([, v]) => v)) return null;
  return (
    <section className="mb-4 grid grid-cols-2 gap-4 rounded-2xl border border-white/40 bg-[var(--surface)]/60 p-4 backdrop-blur-sm sm:grid-cols-3 lg:grid-cols-6">
      {fields.map(([label, value]) => (
        <div key={label} className="min-w-0">
          <p className="text-[10px] uppercase tracking-wide text-[var(--ink-subtle)]">{label}</p>
          <p className="truncate text-sm font-medium text-[var(--ink)]" title={value}>{value || "—"}</p>
        </div>
      ))}
    </section>
  );
}

function loadError(e: unknown): string {
  if (e instanceof ApiError && e.status === 404) {
    return "We couldn't find this analysis. It may have been deleted, it may belong to another account (try signing in), or the demo server may have been reset.";
  }
  if (e instanceof ApiError && e.status === 0) return e.message;
  return (e as Error)?.message || "Could not load this analysis.";
}

export default function Results() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const email = useSession();
  const isSample = id === SAMPLE_ID;

  const [data, setData] = useState<AnalysisResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pdfUrl, setPdfUrl] = useState<string | null>(null);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [pdfNonce, setPdfNonce] = useState(0);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [scrollTarget, setScrollTarget] = useState<ScrollTarget | null>(null);
  const [letterOpen, setLetterOpen] = useState(false);
  const [filter, setFilter] = useState<Set<string>>(new Set());
  const [notice, setNotice] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const nonce = useRef(0);
  const cardRefs = useRef<Map<string, HTMLDivElement>>(new Map());

  useEffect(() => {
    if (!id) return;
    const load = isSample
      ? fetch("/sample/result.json").then((r) => {
          if (!r.ok) throw new Error("The sample analysis is unavailable.");
          return r.json() as Promise<AnalysisResult>;
        })
      : api.document(id);
    load.then(setData).catch((e) => setError(loadError(e)));
  }, [id, isSample]);

  // The sample PDF is a static file; real cases are owner-scoped, fetched with the
  // session cookie and handed to the viewer as a blob URL (revoked on unmount).
  useEffect(() => {
    if (!id || isSample) return;
    let url: string | null = null;
    let live = true;
    api.pdfObjectUrl(id)
      .then((u) => { url = u; if (live) setPdfUrl(u); else URL.revokeObjectURL(u); })
      .catch((e) => { if (live) setPdfError(loadError(e)); });
    return () => { live = false; if (url) URL.revokeObjectURL(url); };
  }, [id, isSample, pdfNonce]);

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const h of data?.highlights ?? []) c[h.severity] = (c[h.severity] ?? 0) + 1;
    return c;
  }, [data]);
  const visible = useMemo(
    () => (data?.highlights ?? []).filter((h) => filter.size === 0 || filter.has(h.severity)),
    [data, filter]);

  const toggleFilter = (sev: string) => setFilter((prev) => {
    const next = new Set(prev);
    if (next.has(sev)) next.delete(sev); else next.add(sev);
    return next;
  });

  const focusFromCard = useCallback((fid: string) => {
    setActiveId(fid);
    nonce.current += 1;
    setScrollTarget({ id: fid, nonce: nonce.current });
  }, []);
  const focusFromHighlight = useCallback((fid: string) => {
    setActiveId(fid);
    cardRefs.current.get(fid)?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, []);

  const downloadReport = useCallback(async () => {
    setNotice(null);
    setDownloading(true);
    try {
      await saveBlob(await api.report(id), "clause-report.pdf");
    } catch (e) {
      setNotice(`Couldn't download the report: ${(e as Error).message}`);
    } finally {
      setDownloading(false);
    }
  }, [id]);

  const deleteCase = async () => {
    setDeleting(true);
    try {
      await api.deleteCase(id);
      router.replace(email ? "/dashboard" : "/analyze");
    } catch (e) {
      setNotice(`Couldn't delete this case: ${(e as Error).message}`);
      setDeleting(false);
      setConfirmDelete(false);
    }
  };

  const back = email
    ? { href: "/dashboard", label: "Dashboard" }
    : { href: isSample ? "/" : "/analyze", label: isSample ? "Home" : "Upload another" };

  if (error) {
    return (
      <main className="flex min-h-screen flex-col items-center justify-center gap-4 p-10 text-center">
        <p className="max-w-md text-[var(--ink-muted)]">{error}</p>
        <div className="flex gap-3">
          {!email && <Link href="/login" className="btn-ghost">Sign in</Link>}
          <Link href="/analyze" className="btn-primary">Upload a lease</Link>
        </div>
      </main>
    );
  }

  if (!data) {
    return (
      <main className="flex min-h-screen items-center justify-center p-10">
        <div className="text-center">
          <div className="mb-4 inline-block h-10 w-10 rounded-full border-4 border-[var(--accent)] border-r-transparent" style={{ animation: "spin360 1s linear infinite" }} />
          <p className="text-[var(--ink-muted)]">Loading results…</p>
        </div>
      </main>
    );
  }

  const s = data.analysisSummary;
  const pdfSrc = isSample ? "/sample/lease.pdf" : pdfUrl;
  const pii = data.deidentificationSummary?.redactedEntities ?? {};
  const piiTotal = Object.values(pii).reduce((a, b) => a + b, 0);

  return (
    <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Link href={back.href} className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--ink-muted)] hover:text-[var(--ink)]">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden>
            <path d="M10 3L5 8l5 5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          {back.label}
        </Link>
        {!isSample && (
          confirmDelete ? (
            <span className="flex items-center gap-2 text-xs text-[var(--ink-muted)]">
              Permanently delete this case and its PDF?
              <button type="button" onClick={deleteCase} disabled={deleting}
                className="rounded-full bg-[var(--sev-illegal)] px-3 py-1 font-semibold text-white disabled:opacity-60">
                {deleting ? "Deleting…" : "Delete"}
              </button>
              <button type="button" onClick={() => setConfirmDelete(false)} disabled={deleting} className="rounded-full px-3 py-1 hover:bg-black/5">
                Cancel
              </button>
            </span>
          ) : (
            <button type="button" onClick={() => setConfirmDelete(true)}
              className="rounded-full px-3 py-1 text-xs font-medium text-[var(--ink-subtle)] transition-colors hover:bg-[rgba(229,72,77,0.08)] hover:text-[var(--sev-illegal)]">
              Delete case
            </button>
          )
        )}
      </div>

      {isSample && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[rgba(217,119,87,0.22)] bg-[rgba(217,119,87,0.07)] px-4 py-3 text-sm text-[var(--ink-muted)]">
          <span>
            <strong className="font-semibold text-[var(--ink)]">Sample analysis</strong> of a fictional Massachusetts lease,
            precomputed so it opens instantly. Click a highlight or a card to see the legal reasoning.
          </span>
          <Link href="/analyze" className="btn-primary px-4 py-2 text-[13px]">Analyze your own lease</Link>
        </div>
      )}

      <header className="mb-4 flex flex-wrap items-center gap-6 rounded-3xl border border-white/40 bg-[var(--surface)]/70 p-6 shadow-sm backdrop-blur-sm">
        <Stat label="Overall risk" value={s.overallRisk} color={RISK_COLOR[s.overallRisk]} />
        <div className="hidden h-10 w-px bg-[var(--ink-subtle)]/20 sm:block" />
        <Stat label="Issues found" value={String(s.issuesFound)} />
        <div className="hidden h-10 w-px bg-[var(--ink-subtle)]/20 sm:block" />
        <Stat label="Est. recovery" value={s.estimatedRecovery} />

        <div className="ml-auto flex items-center gap-3">
          <button className="btn-ghost" onClick={downloadReport} disabled={isSample || downloading}
            title={isSample ? "Upload your own lease to download a report." : undefined}>
            {downloading ? "Preparing…" : "Download report"}
          </button>
          <button className="btn-primary" disabled={isSample || s.issuesFound === 0}
            title={isSample ? "Upload your own lease to generate a letter." : s.issuesFound === 0 ? "No issues to demand remedy for." : undefined}
            onClick={() => setLetterOpen(true)}>
            Generate demand letter
          </button>
        </div>
      </header>

      {notice && (
        <div role="alert" className="alert-error mb-4 justify-between">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss" className="font-semibold">×</button>
        </div>
      )}

      <MetaBar meta={data.documentMetadata} />

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Filter by severity">
          {SEVERITIES.filter((sev) => counts[sev]).map((sev) => {
            const on = filter.has(sev);
            return (
              <button key={sev} type="button" aria-pressed={on} onClick={() => toggleFilter(sev)}
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium capitalize transition-colors ${
                  on ? "border-transparent bg-[var(--ink)] text-white" : "border-[rgba(107,107,99,0.18)] bg-white/60 text-[var(--ink-muted)] hover:bg-white"}`}>
                <span className="h-2 w-2 rounded-full" style={{ background: SEVERITY_COLORS[sev] }} />
                {sev} · {counts[sev]}
              </button>
            );
          })}
          {filter.size > 0 && (
            <button type="button" onClick={() => setFilter(new Set())} className="text-xs text-[var(--ink-subtle)] underline-offset-2 hover:underline">
              Show all
            </button>
          )}
        </div>
        {piiTotal > 0 && (
          <p className="flex items-center gap-1.5 text-xs text-[var(--sev-favorable)]" title={data.deidentificationSummary?.method}>
            <svg width="12" height="12" viewBox="0 0 14 14" fill="none" aria-hidden>
              <path d="M7 1L2 3.5v4c0 2.5 2.2 4.7 5 5 2.8-.3 5-2.5 5-5v-4L7 1z" stroke="currentColor" strokeWidth="1.4" />
            </svg>
            Removed before AI analysis: {describeRedactions(pii)}
          </p>
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.4fr_1fr]">
        {pdfError ? (
          <PdfPanel>
            <p>{pdfError}</p>
            <button type="button" className="btn-ghost" onClick={() => { setPdfError(null); setPdfNonce((n) => n + 1); }}>Retry</button>
          </PdfPanel>
        ) : pdfSrc ? (
          <PdfHighlights url={pdfSrc} findings={visible} scrollTarget={scrollTarget}
            activeId={activeId} onHighlightClick={focusFromHighlight} />
        ) : (
          <PdfPanel>Loading PDF…</PdfPanel>
        )}

        <div className="flex max-h-[82vh] flex-col gap-3 overflow-y-auto pr-1">
          {data.highlights.length === 0 ? (
            <p className="mt-10 text-center text-[var(--ink-muted)]">
              No clauses flagged against the Massachusetts statutes Clause checks.
            </p>
          ) : (
            visible.map((f) => (
              <div key={f.id} ref={(el) => { if (el) cardRefs.current.set(f.id, el); else cardRefs.current.delete(f.id); }}>
                <ClauseCard f={f} active={activeId === f.id} onClick={() => focusFromCard(f.id)} />
              </div>
            ))
          )}
        </div>
      </div>

      {letterOpen && (
        <DemandLetterModal fileId={id} meta={data.documentMetadata} onClose={() => setLetterOpen(false)} />
      )}
    </main>
  );
}
