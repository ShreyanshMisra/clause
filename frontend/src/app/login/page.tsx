"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { isValidEmail, setSignedIn, useSession } from "@/lib/auth";
import { GooeyAuthForm } from "@/components/GooeyAuthForm";
import { ServerWarmup } from "@/components/ServerWarmup";

type Mode = "signin" | "register";

export default function LoginPage() {
  const router = useRouter();
  const email = useSession();
  const [mode, setMode] = useState<Mode>("signin");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Already signed in (cookie survives reloads) → straight to the dashboard.
  useEffect(() => {
    if (email) router.replace("/dashboard");
  }, [email, router]);

  const handleSubmit = async (address: string, password: string) => {
    setError(null);
    if (!isValidEmail(address)) return setError("Please enter a valid email address.");
    if (password.length < 8) return setError("Password must be at least 8 characters.");
    setBusy(true);
    try {
      const fn = mode === "signin" ? api.login : api.register;
      const { email: normalized } = await fn(address, password);
      setSignedIn(normalized);
      router.replace("/dashboard");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  const switchTo = (m: Mode) => { setMode(m); setError(null); };

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center px-6">
      <div className="glass-card w-full px-10 pb-10 pt-12" style={{ animation: "slideUp .6s cubic-bezier(.16,1,.3,1) both" }}>
        <Link href="/" className="pill-accent mb-6">
          <svg width="13" height="13" viewBox="0 0 14 14" fill="none" aria-hidden>
            <path d="M7 1L2 3.5v4c0 2.5 2.2 4.7 5 5 2.8-.3 5-2.5 5-5v-4L7 1z" fill="var(--accent)" opacity="0.9" />
          </svg>
          Clause
        </Link>

        <h1 className="mb-2 text-[clamp(1.8rem,5vw,2.2rem)] font-[650] leading-[1.1] tracking-[-0.03em] text-[var(--ink)]">
          {mode === "signin" ? "Welcome back." : "Create your account."}
        </h1>
        <p className="mb-6 text-sm font-medium leading-relaxed text-[var(--ink-muted)]">
          {mode === "signin"
            ? "Sign in to see the leases you’ve analysed."
            : "An account keeps a history of the leases you analyse."}
        </p>

        <div role="tablist" aria-label="Account" className="mb-6 flex rounded-full border border-[rgba(107,107,99,0.1)] bg-[rgba(240,238,230,0.7)] p-1">
          {(["signin", "register"] as const).map((m) => (
            <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => switchTo(m)}
              className={`flex-1 rounded-full px-4 py-1.5 text-[13px] font-medium transition-all ${
                mode === m ? "bg-[var(--accent)] text-white shadow-[0_2px_10px_rgba(217,119,87,0.28)]" : "text-[var(--ink-muted)] hover:text-[var(--ink)]"}`}>
              {m === "signin" ? "Sign in" : "Create account"}
            </button>
          ))}
        </div>

        <GooeyAuthForm key={mode} onSubmit={handleSubmit} busy={busy} error={error} newPassword={mode === "register"} />

        <p className="mt-6 text-xs leading-relaxed text-[var(--ink-subtle)]">
          No account needed to try it: <Link href="/results/sample" className="font-medium text-[var(--accent-deep)] hover:underline">open the sample lease</Link>{" "}
          or <Link href="/analyze" className="font-medium text-[var(--accent-deep)] hover:underline">upload as a guest</Link>.
          This is a demo server, so accounts and saved cases may be reset when it restarts.
        </p>
        <ServerWarmup className="mt-4 !justify-start text-left" />
      </div>
    </main>
  );
}
