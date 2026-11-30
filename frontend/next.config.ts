import type { NextConfig } from "next";

// The browser only ever talks to this origin: /api/* is proxied to the FastAPI
// backend. That keeps the HttpOnly session cookie first-party (SameSite=Lax works,
// no third-party-cookie blocking) and removes CORS from the picture.
// BACKEND_URL is read at build time; NEXT_PUBLIC_API_URL is accepted for older deploys.
const BACKEND_URL = (
  process.env.BACKEND_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "http://localhost:8000"
).replace(/\/$/, "");

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND_URL}/:path*` }];
  },
};

export default nextConfig;
