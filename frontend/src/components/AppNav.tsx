"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { signOut, useSession } from "@/lib/auth";

const TABS = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/analyze", label: "Upload & Analyze" },
];

export function AppNav() {
  const pathname = usePathname();
  const router = useRouter();
  const email = useSession();

  const logout = async () => {
    await signOut();
    router.replace("/");
  };

  return (
    <header className="sticky top-0 z-50 border-b border-[rgba(107,107,99,0.12)] bg-[rgba(250,249,245,0.72)] backdrop-blur-xl">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-3 px-5 py-3">
        <Link href="/" className="flex items-center gap-2">
          <svg width="16" height="16" viewBox="0 0 14 14" fill="none" aria-hidden>
            <path d="M7 1L2 3.5v4c0 2.5 2.2 4.7 5 5 2.8-.3 5-2.5 5-5v-4L7 1z" fill="var(--accent)" opacity="0.9" />
          </svg>
          <span className="text-sm font-bold uppercase tracking-[0.12em] text-[var(--accent-deep)]">Clause</span>
        </Link>

        <nav className="flex items-center gap-1 rounded-full border border-[rgba(107,107,99,0.1)] bg-[rgba(240,238,230,0.7)] p-1">
          {TABS.map((tab) => {
            const active = pathname === tab.href;
            return (
              <Link key={tab.href} href={tab.href}
                className={`rounded-full px-4 py-1.5 text-[13px] font-medium tracking-[-0.01em] transition-all ${
                  active ? "bg-[var(--accent)] text-white shadow-[0_2px_10px_rgba(217,119,87,0.28)]" : "text-[var(--ink-muted)] hover:text-[var(--ink)]"}`}>
                {tab.label}
              </Link>
            );
          })}
        </nav>

        <div className="flex min-w-[120px] items-center justify-end gap-3">
          {email ? (
            <>
              <span className="hidden max-w-[180px] truncate text-xs text-[var(--ink-subtle)] sm:inline" title={email}>{email}</span>
              <button type="button" onClick={logout}
                className="rounded-full border border-[rgba(107,107,99,0.16)] px-3 py-1.5 text-xs font-medium text-[var(--ink-muted)] transition-colors hover:bg-[rgba(107,107,99,0.06)]">
                Sign out
              </button>
            </>
          ) : email === null ? (
            <Link href="/login"
              className="rounded-full border border-[rgba(107,107,99,0.16)] px-3 py-1.5 text-xs font-medium text-[var(--ink-muted)] transition-colors hover:bg-[rgba(107,107,99,0.06)]">
              Sign in
            </Link>
          ) : null}
        </div>
      </div>
    </header>
  );
}
