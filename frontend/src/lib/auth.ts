"use client";

import { useEffect, useState } from "react";
import { api } from "./api";

// The session lives in an HttpOnly cookie set by the backend, so it survives
// reloads and is shared across tabs, while page scripts can never read the token.
// Here we only cache *who* is signed in (from GET /me) for rendering.

type Listener = (email: string | null) => void;
const listeners = new Set<Listener>();
let current: string | null | undefined; // undefined = not loaded yet
let inflight: Promise<string | null> | null = null;
const CHANNEL = "clause:auth";

function publish(email: string | null, broadcast: boolean) {
  current = email;
  listeners.forEach((l) => l(email));
  if (broadcast && typeof window !== "undefined") {
    // Tell other tabs to re-check (no token is ever written to storage).
    try { localStorage.setItem(CHANNEL, String(Date.now())); } catch { /* private mode */ }
  }
}

if (typeof window !== "undefined") {
  window.addEventListener("storage", (e) => {
    if (e.key === CHANNEL) { inflight = null; void loadSession(true); }
  });
}

/** Resolve the signed-in email (null for guests), fetching /me once per page load. */
export function loadSession(force = false): Promise<string | null> {
  if (!force && current !== undefined) return Promise.resolve(current);
  if (!force && inflight) return inflight;
  inflight = api.me()
    .then((r) => r.email)
    .catch(() => null)
    .then((email) => { publish(email, false); return email; });
  return inflight;
}

export function setSignedIn(email: string): void {
  publish(email, true);
}

export async function signOut(): Promise<void> {
  await api.logout().catch(() => {});
  publish(null, true);
}

/** React hook: `undefined` while loading, then the email or `null`. */
export function useSession(): string | null | undefined {
  const [email, setEmail] = useState<string | null | undefined>(current);
  useEffect(() => {
    listeners.add(setEmail);
    void loadSession().then(setEmail);
    return () => { listeners.delete(setEmail); };
  }, []);
  return email;
}

export function isValidEmail(email: string): boolean {
  return /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim());
}
