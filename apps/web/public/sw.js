/* AcademicGuard service worker (registered by components/Pwa.tsx as /sw.js?v=<build tag>).
 *
 * What it does
 *   - Keeps the offline page and the app icons (stored when the worker is installed) and the build's static
 *     files under /_next/static/ (scripts, styles, fonts: content-hashed, never changed in place) after
 *     their first use, so the interface starts faster.
 *   - When a page cannot be loaded because the device is offline or the server does not answer, it shows
 *     the offline page instead of the browser's error page.
 *
 * What it never does
 *   - It never handles /api/ requests: documents, reports, accounts and sessions always go to the server
 *     and are never stored by this worker (the API also answers with Cache-Control: no-store).
 *   - It never stores pages (HTML), so nothing a signed-in user has seen remains in its caches.
 *   - It does not make analysis available offline: analysis runs on the server.
 *
 * Updates: the registration URL carries the build tag, so each new release installs a new worker, which
 * takes over at once and removes the previous release's offline page and icons.
 */
"use strict";

const VERSION = new URL(self.location.href).searchParams.get("v") || "dev";
const SHELL_CACHE = `ag-shell-${VERSION}`;
const STATIC_CACHE = "ag-static-v1";
const STATIC_MAX_ENTRIES = 300;
const OFFLINE_URL = "/offline.html";
const PRECACHE = [
  OFFLINE_URL,
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable-192.png",
  "/icons/icon-maskable-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(SHELL_CACHE);
      await cache.addAll(PRECACHE.map((url) => new Request(url, { cache: "reload" })));
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const names = await caches.keys();
      await Promise.all(
        names.filter((n) => n.startsWith("ag-") && n !== SHELL_CACHE && n !== STATIC_CACHE).map((n) => caches.delete(n)),
      );
      if (self.registration.navigationPreload) await self.registration.navigationPreload.enable();
      await self.clients.claim();
    })(),
  );
});

async function offlinePage() {
  const cache = await caches.open(SHELL_CACHE);
  return (await cache.match(OFFLINE_URL)) || Response.error();
}

async function navigate(event) {
  try {
    const response = (await event.preloadResponse) || (await fetch(event.request));
    // a proxy in front of the web server answers 502-504 when the server is down: same advice as offline
    if (response.status >= 502 && response.status <= 504) return offlinePage();
    return response;
  } catch {
    return offlinePage();
  }
}

async function trim(cache) {
  const keys = await cache.keys(); // oldest first
  const excess = keys.length - STATIC_MAX_ENTRIES;
  if (excess > 0) await Promise.all(keys.slice(0, excess).map((k) => cache.delete(k)));
}

async function staticAsset(event) {
  const cache = await caches.open(STATIC_CACHE);
  const hit = await cache.match(event.request);
  if (hit) return hit;
  const response = await fetch(event.request);
  if (response.ok && response.type === "basic") {
    event.waitUntil(cache.put(event.request, response.clone()).then(() => trim(cache)));
  }
  return response;
}

async function shellAsset(event) {
  const hit = await (await caches.open(SHELL_CACHE)).match(event.request);
  return hit || fetch(event.request);
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return; // private data and sessions: always the network, never stored
  if (request.mode === "navigate") {
    event.respondWith(navigate(event));
  } else if (url.pathname.startsWith("/_next/static/")) {
    event.respondWith(staticAsset(event));
  } else if (url.pathname.startsWith("/icons/")) {
    event.respondWith(shellAsset(event));
  }
});
