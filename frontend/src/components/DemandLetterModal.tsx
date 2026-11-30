"use client";

import { useEffect, useRef, useState } from "react";
import { api, saveBlob } from "@/lib/api";
import { cleanPlaceholder } from "@/lib/format";

type Party = { name: string; address: string };

function Field({ label, value, onChange, multiline, invalid, autoFocus }: {
  label: string; value: string; onChange: (v: string) => void;
  multiline?: boolean; invalid?: boolean; autoFocus?: boolean;
}) {
  const common = {
    "aria-label": label, placeholder: label, value, "aria-invalid": invalid || undefined,
    className: "text-field mb-2", autoFocus,
  };
  return multiline
    ? <textarea {...common} rows={2} onChange={(e) => onChange(e.target.value)} />
    : <input {...common} type="text" onChange={(e) => onChange(e.target.value)} />;
}

export function DemandLetterModal({ fileId, onClose, meta }: {
  fileId: string;
  onClose: () => void;
  meta?: { parties?: { landlord?: string; tenant?: string; property?: string } };
}) {
  // Prefill from the extracted parties (tenant sends, landlord receives). The
  // backend restores real values, but scrub any leftover [TYPE_N] tokens anyway.
  const [sender, setSender] = useState<Party>({ name: cleanPlaceholder(meta?.parties?.tenant), address: "" });
  const [recipient, setRecipient] = useState<Party>({ name: cleanPlaceholder(meta?.parties?.landlord), address: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [touched, setTouched] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === "Escape" && !busy) onClose(); };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [busy, onClose]);

  const missingSender = !sender.name.trim();
  const missingRecipient = !recipient.name.trim();

  const generate = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (missingSender || missingRecipient) {
      setError("Enter both your name and the landlord's name.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await saveBlob(await api.demandLetter(fileId, sender, recipient), "demand-letter.pdf");
      onClose();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div role="dialog" aria-modal="true" aria-labelledby="dl-title" onClick={() => !busy && onClose()}
      className="fixed inset-0 z-50 flex items-center justify-center bg-[rgba(20,18,16,0.36)] p-4 backdrop-blur-sm"
      style={{ animation: "fadeIn .22s ease both" }}>
      <div ref={dialogRef} onClick={(e) => e.stopPropagation()}
        className="glass-card w-full max-w-[440px] !bg-[rgba(250,249,245,0.85)] px-8 pb-7 pt-8"
        style={{ animation: "cardIn .28s cubic-bezier(.34,1.46,.64,1) both" }}>
        <div className="mb-6 flex items-start justify-between">
          <div>
            <span className="pill-accent mb-2 !px-2.5 !py-0.5 !text-[10px]">Legal document</span>
            <h2 id="dl-title" className="text-xl font-bold leading-tight tracking-[-0.03em] text-[var(--ink)]">
              Generate demand letter
            </h2>
            <p className="mt-1 text-[13px] leading-normal text-[var(--ink-subtle)]">
              Your details are added to the PDF after drafting. They are never sent to the AI model.
            </p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" disabled={busy}
            className="-mt-0.5 ml-3 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border-[1.5px] border-[rgba(107,107,99,0.18)] bg-white/60 transition-colors hover:bg-white/90 disabled:cursor-not-allowed disabled:opacity-40">
            <svg width="10" height="10" viewBox="0 0 10 10" fill="none" aria-hidden>
              <path d="M1 1l8 8M9 1L1 9" stroke="var(--ink-subtle)" strokeWidth="1.5" strokeLinecap="round" />
            </svg>
          </button>
        </div>

        <form onSubmit={generate} noValidate>
          <fieldset className="mb-5" disabled={busy}>
            <legend className="mb-2 text-[10px] font-semibold uppercase tracking-[0.1em] text-[var(--ink-subtle)]">Your details</legend>
            <Field label="Your full name (required)" value={sender.name} autoFocus={!sender.name}
              invalid={touched && missingSender} onChange={(v) => setSender({ ...sender, name: v })} />
            <Field label="Your address" value={sender.address} multiline onChange={(v) => setSender({ ...sender, address: v })} />
          </fieldset>
          <fieldset className="mb-5" disabled={busy}>
            <legend className="mb-2 text-[10px] font-semibold uppercase tracking-[0.1em] text-[var(--ink-subtle)]">Landlord details</legend>
            <Field label="Landlord name (required)" value={recipient.name}
              invalid={touched && missingRecipient} onChange={(v) => setRecipient({ ...recipient, name: v })} />
            <Field label="Landlord address" value={recipient.address} multiline onChange={(v) => setRecipient({ ...recipient, address: v })} />
          </fieldset>

          {error && <div role="alert" className="alert-error mb-4">{error}</div>}

          <div className="flex gap-2.5">
            <button type="button" onClick={onClose} disabled={busy} className="btn-ghost flex-1">Cancel</button>
            <button type="submit" disabled={busy} className="btn-primary flex-[2]">
              {busy ? (
                <>
                  <span aria-hidden className="inline-block h-4 w-4 rounded-full border-2 border-white/30 border-t-white"
                    style={{ animation: "spin360 1s linear infinite" }} />
                  Drafting letter…
                </>
              ) : "Download PDF"}
            </button>
          </div>
        </form>

        <p className="mt-3.5 text-center text-[11px] text-[var(--ink-subtle)]">
          Review the letter before sending. This is not legal advice.
        </p>
      </div>
    </div>
  );
}
