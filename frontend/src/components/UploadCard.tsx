"use client";

import { useCallback, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";

const MAX_BYTES = 10 * 1024 * 1024;

/* Decorative floating lease document. */
function FloatingDoc({ className, style }: { className?: string; style?: React.CSSProperties }) {
  return (
    <svg viewBox="0 0 52 68" fill="none" aria-hidden className={`pointer-events-none absolute ${className}`} style={style}>
      <rect width="52" height="68" rx="6" fill="var(--surface)" />
      <rect x="9" y="13" width="34" height="3.5" rx="1.75" fill="var(--ink-subtle)" opacity="0.3" />
      <rect x="9" y="22" width="26" height="3.5" rx="1.75" fill="var(--ink-subtle)" opacity="0.2" />
      <rect x="9" y="31" width="30" height="3.5" rx="1.75" fill="var(--sev-illegal)" opacity="0.5" />
      <rect x="9" y="40" width="18" height="3.5" rx="1.75" fill="var(--ink-subtle)" opacity="0.15" />
      <rect x="42" y="29" width="10" height="8" rx="1.5" fill="var(--sev-illegal)" opacity="0.65" />
    </svg>
  );
}

function Spinner() {
  return (
    <div className="relative inline-flex">
      <div aria-hidden className="absolute -inset-4 rounded-full bg-[var(--accent)]"
        style={{ animation: "pulseRing 1.8s ease-in-out infinite" }} />
      <svg width="84" height="84" viewBox="0 0 84 84" aria-hidden style={{ animation: "spin360 1.6s linear infinite" }}>
        <circle cx="42" cy="42" r="32" fill="none" stroke="rgba(217,119,87,0.12)" strokeWidth="4.5" />
        <circle cx="42" cy="42" r="32" fill="none" stroke="var(--accent)" strokeWidth="4.5"
          strokeLinecap="round" strokeDasharray="56 145" />
      </svg>
    </div>
  );
}

export function UploadCard() {
  const router = useRouter();
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const handle = useCallback(async (file: File) => {
    setError(null);
    if (file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf")) {
      return setError("Only PDF files are supported.");
    }
    if (file.size > MAX_BYTES) return setError("File must be under 10 MB.");
    setBusy(true);
    try {
      const res = await api.upload(file);
      try { sessionStorage.setItem(`pii:${res.file_id}`, JSON.stringify(res.pii_redacted)); } catch { /* optional */ }
      // One call starts the whole background job (metadata → analysis); the
      // processing page polls its progress.
      await api.analyze(res.file_id);
      router.push(`/processing?file_id=${res.file_id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }, [router]);

  const onDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const f = e.dataTransfer.files[0];
    if (f) void handle(f);
  }, [handle]);

  return (
    <div role="region" aria-label="Upload your lease">
      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false); }}
        onDrop={onDrop}
        className={`glass-card px-11 pb-11 pt-13 transition-[transform,border-color,box-shadow] duration-300 ${
          dragging ? "scale-[1.012] !border-[var(--accent)] !shadow-[0_0_0_5px_rgba(217,119,87,0.1),0_20px_60px_rgba(20,20,19,0.13)]" : ""}`}
      >
        <FloatingDoc className="-right-2.5 -top-3.5 w-[60px] opacity-40" style={{ animation: "docFloat 4.2s ease-in-out infinite" }} />
        <FloatingDoc className="-bottom-2 -left-2 w-[38px] opacity-20" style={{ animation: "docFloat 5.8s ease-in-out 1.1s infinite" }} />

        {busy ? (
          <div className="flex flex-col items-center gap-6 py-6" style={{ animation: "fadeSlideUp .35s ease both" }}>
            <Spinner />
            <div className="flex flex-col items-center gap-2">
              <p className="text-[15px] font-semibold tracking-[-0.02em] text-[var(--ink)]">Uploading your lease</p>
              <p className="shimmer-text text-sm">Removing personal details on the server…</p>
            </div>
          </div>
        ) : (
          <div className="flex flex-col items-center">
            <div className="relative mb-5 inline-flex items-center justify-center">
              {!dragging && (
                <div aria-hidden className="pointer-events-none absolute h-[72px] w-[72px] rounded-full"
                  style={{ background: "radial-gradient(circle, var(--accent) 0%, transparent 70%)", animation: "haloBreath 3s ease-in-out infinite" }} />
              )}
              <div className={`relative flex h-[52px] w-[52px] items-center justify-center rounded-2xl border border-[rgba(217,119,87,0.18)] transition-colors ${
                dragging ? "bg-[rgba(217,119,87,0.16)]" : "bg-[rgba(217,119,87,0.10)]"}`}>
                <svg width="36" height="36" viewBox="0 0 36 36" fill="none" aria-hidden
                  className={`transition-transform duration-400 ${dragging ? "-translate-y-1.5 scale-115" : ""}`}>
                  <path d="M18 24V12M18 12l-5 5M18 12l5 5" stroke="var(--accent)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
                  <path d="M9 26h18" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" opacity="0.45" />
                </svg>
              </div>
            </div>

            <p className="text-[17px] font-semibold leading-snug tracking-[-0.025em] text-[var(--ink)]">
              {dragging ? "Release to analyse" : "Drop your lease PDF here"}
            </p>

            <div className="my-5 flex w-full max-w-[280px] items-center gap-4">
              <div className="h-px flex-1 bg-[rgba(107,107,99,0.14)]" />
              <span className="text-[11px] font-medium uppercase tracking-[0.1em] text-[var(--ink-subtle)]">or</span>
              <div className="h-px flex-1 bg-[rgba(107,107,99,0.14)]" />
            </div>

            <button type="button" onClick={() => inputRef.current?.click()} className="btn-primary px-6.5 py-3 font-medium">
              Choose a PDF file
            </button>
            {/* Visually hidden (not display:none): Safari won't open the picker for a
                programmatic click on a display:none input. */}
            <input ref={inputRef} type="file" accept="application/pdf" tabIndex={-1} aria-hidden className="sr-only"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handle(f);
                e.target.value = "";
              }} />

            <p className="mt-4 text-[11px] tracking-[0.02em] text-[var(--ink-subtle)]">
              PDF with selectable text &nbsp;·&nbsp; max 10 MB, 20 pages
            </p>
          </div>
        )}

        {error && (
          <div role="alert" className="alert-error mt-5">
            <svg width="15" height="15" viewBox="0 0 15 15" fill="none" aria-hidden className="mt-px shrink-0">
              <circle cx="7.5" cy="7.5" r="6.5" stroke="currentColor" strokeWidth="1.4" />
              <path d="M7.5 4.5v3.2M7.5 9.8v.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
            </svg>
            <p>{error}</p>
          </div>
        )}
      </div>
    </div>
  );
}
