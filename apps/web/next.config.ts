import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// Version of the interface (one version for the whole project; tests/unit/test_release_consistency.py).
const appVersion: string = JSON.parse(readFileSync(path.join(process.cwd(), "package.json"), "utf8")).version;
// Identifies this build to the update notice and the service worker (components/Pwa.tsx, public/sw.js).
// Release builds pass the commit in AG_BUILD_ID. Only a hash is published (/version.json), not the version.
const buildTag = createHash("sha256").update(`${appVersion}+${process.env.AG_BUILD_ID ?? ""}`).digest("hex").slice(0, 16);

// The browser only talks to this origin; /api/* is proxied to the FastAPI backend so the
// HttpOnly session cookie and the CSRF cookie stay first-party.
const apiOrigin = process.env.AG_API_ORIGIN ?? "http://localhost:8000";

// Content Security Policy (Phase 5). Next.js emits inline bootstrap scripts, so script-src needs
// 'unsafe-inline' (no nonce pipeline yet); everything else is restricted to this origin, which blocks
// third-party script loading and exfiltration through fetch/XHR. Development also needs 'unsafe-eval'.
const dev = process.env.NODE_ENV !== "production";
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src 'self'${dev ? " ws:" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

// Request bodies proxied to the API (uploads). Next.js 16 truncates proxied bodies at 10 MB by default,
// which broke every upload above 10 MB with an HTTP 500 after 30 s (production-readiness audit, B1). The
// API accepts up to AG_MAX_UPLOAD_BYTES (100 MiB by default) plus multipart overhead, so the proxy allows
// 110 MiB, the same as the Caddy profile. Read at build time: rebuild the web image after changing it.
const proxyMaxBodyMb = Number(process.env.AG_PROXY_MAX_BODY_MB ?? "110");

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
  env: {
    NEXT_PUBLIC_AG_VERSION: appVersion,
    NEXT_PUBLIC_AG_BUILD: buildTag,
  },
  experimental: {
    proxyClientMaxBodySize: Math.max(1, proxyMaxBodyMb) * 1024 * 1024,
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "Content-Security-Policy", value: csp },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()" },
        ],
      },
      // the service worker and the offline page must never be served stale from the HTTP cache
      { source: "/sw.js", headers: [{ key: "Cache-Control", value: "no-cache" }] },
      { source: "/offline.html", headers: [{ key: "Cache-Control", value: "no-cache" }] },
    ];
  },
};

export default nextConfig;
