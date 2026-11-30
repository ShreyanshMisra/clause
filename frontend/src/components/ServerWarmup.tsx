"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type Phase = "idle" | "waking" | "ready" | "down";

/**
 * Pings the backend as soon as the page loads so a sleeping free-tier instance
 * starts booting while the visitor reads, not after they click. Shows a calm note
 * only if the ping takes longer than 3s.
 */
export function ServerWarmup({ className = "" }: { className?: string }) {
  const [phase, setPhase] = useState<Phase>("idle");

  useEffect(() => {
    let done = false;
    const slow = setTimeout(() => { if (!done) setPhase("waking"); }, 3000);
    const ping = async (attempt: number): Promise<void> => {
      try {
        await api.health();
        done = true;
        setPhase((p) => (p === "waking" ? "ready" : "idle"));
      } catch {
        // The proxy can time out while the instance boots; keep trying for ~90s.
        if (attempt < 6) return ping(attempt + 1);
        done = true;
        setPhase("down");
      }
    };
    void ping(0);
    return () => { done = true; clearTimeout(slow); };
  }, []);

  if (phase === "idle") return null;
  const text = {
    waking: "Waking the demo server… free hosting sleeps when idle, so the first request can take ~30s.",
    ready: "Server is awake.",
    down: "The demo server isn't responding right now. The sample lease still works.",
  }[phase];
  const color = phase === "down" ? "var(--sev-illegal)" : phase === "ready" ? "var(--sev-favorable)" : "var(--ink-subtle)";

  return (
    <p role="status" aria-live="polite"
      className={`flex items-center justify-center gap-2 text-xs ${className}`} style={{ color }}>
      {phase === "waking" && (
        <span aria-hidden className="inline-block h-3 w-3 rounded-full border-2 border-[var(--accent)] border-r-transparent"
          style={{ animation: "spin360 .9s linear infinite" }} />
      )}
      {text}
    </p>
  );
}
