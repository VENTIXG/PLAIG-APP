import { readFileSync } from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { describe, expect, it, vi } from "vitest";
import { installPlatform, installStore, isNewBuild, serverHasNewBuild, type InstallPromptEvent } from "@/lib/pwa";

describe("update check", () => {
  it("reports a different, well-formed build only", () => {
    expect(isNewBuild("0123456789abcdef", "fedcba9876543210")).toBe(true);
    expect(isNewBuild("0123456789abcdef", "0123456789abcdef")).toBe(false);
    expect(isNewBuild("<html>", "fedcba9876543210")).toBe(false); // e.g. an error page from a proxy
    expect(isNewBuild(undefined, "fedcba9876543210")).toBe(false);
    expect(isNewBuild("0123456789abcdef", "dev")).toBe(false); // development builds never prompt
  });

  it("asks the server without caching or credentials, and tolerates errors", async () => {
    const current = "fedcba9876543210";
    const answer = (status: number, body: string) => vi.fn(async () => new Response(body, { status }));
    const newer = answer(200, JSON.stringify({ build: "0123456789abcdef" }));
    expect(await serverHasNewBuild(newer as unknown as typeof fetch, current)).toBe(true);
    expect(newer).toHaveBeenCalledWith("/version.json", { cache: "no-store", credentials: "omit" });
    expect(await serverHasNewBuild(answer(200, JSON.stringify({ build: current })) as unknown as typeof fetch, current)).toBe(false);
    expect(await serverHasNewBuild(answer(502, "Bad Gateway") as unknown as typeof fetch, current)).toBe(false);
    expect(await serverHasNewBuild(answer(200, "<html>login</html>") as unknown as typeof fetch, current)).toBe(false);
  });
});

describe("install instructions", () => {
  const ua = {
    iphone: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1",
    ipadDesktopMode: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Safari/605.1.15",
    macSafari: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Safari/605.1.15",
    macChrome: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36",
    winEdge: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36 Edg/141.0.0.0",
    androidChrome: "Mozilla/5.0 (Linux; Android 15; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36",
    winFirefox: "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:145.0) Gecko/20100101 Firefox/145.0",
    androidFirefox: "Mozilla/5.0 (Android 15; Mobile; rv:145.0) Gecko/145.0 Firefox/145.0",
  };
  it("chooses the right help text", () => {
    expect(installPlatform(ua.iphone, 5)).toBe("ios");
    expect(installPlatform(ua.ipadDesktopMode, 5)).toBe("ios"); // iPadOS reports a Mac with touch points
    expect(installPlatform(ua.macSafari, 0)).toBe("safari-mac");
    expect(installPlatform(ua.macChrome, 0)).toBe("chromium");
    expect(installPlatform(ua.winEdge, 0)).toBe("chromium");
    expect(installPlatform(ua.androidChrome, 5)).toBe("chromium");
    expect(installPlatform(ua.winFirefox, 0)).toBe("firefox-desktop");
    expect(installPlatform(ua.androidFirefox, 5)).toBe("firefox-android");
    expect(installPlatform("curl/8.0", 0)).toBe("other");
  });
});

describe("install prompt store", () => {
  it("uses a captured prompt once and records the outcome", async () => {
    const changes = vi.fn();
    const stop = installStore.subscribe(changes);
    expect(installStore.canPrompt()).toBe(false);
    expect(await installStore.prompt()).toBe("unavailable");
    const event = Object.assign(new Event("beforeinstallprompt"), {
      prompt: vi.fn(async () => undefined),
      userChoice: Promise.resolve({ outcome: "accepted" as const }),
    }) as InstallPromptEvent;
    installStore.capture(event);
    expect(installStore.canPrompt()).toBe(true);
    expect(await installStore.prompt()).toBe("accepted");
    expect(event.prompt).toHaveBeenCalledOnce();
    expect(installStore.canPrompt()).toBe(false); // a prompt event can be used only once
    expect(installStore.installedNow()).toBe(true);
    expect(changes).toHaveBeenCalled();
    stop();
  });
});

// ------------------------------------------------------------------------------------------------------------
// The service worker itself (public/sw.js), run in a minimal service-worker-like sandbox. The fakes below are
// test doubles for the browser's Cache Storage and fetch; they are not used by the application.
type Handler = (event: unknown) => void;

function loadWorker(fetchImpl: (req: Request) => Promise<Response>) {
  const handlers: Record<string, Handler> = {};
  const stores = new Map<string, Map<string, Response>>();
  const openCache = async (name: string) => {
    if (!stores.has(name)) stores.set(name, new Map());
    const store = stores.get(name)!;
    const key = (r: Request | string) => (typeof r === "string" ? new URL(r, "https://ag.test").href : r.url);
    return {
      match: async (r: Request | string) => store.get(key(r))?.clone(),
      put: async (r: Request, res: Response) => void store.set(key(r), res),
      addAll: async (rs: Request[]) => {
        for (const r of rs) store.set(r.url, new Response(`cached ${new URL(r.url).pathname}`, { status: 200 }));
      },
      keys: async () => [...store.keys()].map((u) => new Request(u)),
      delete: async (r: Request) => store.delete(key(r)),
    };
  };
  const self = {
    location: new URL("https://ag.test/sw.js?v=0123456789abcdef"),
    addEventListener: (type: string, fn: Handler) => (handlers[type] = fn),
    registration: { navigationPreload: null },
    clients: { claim: async () => undefined },
    skipWaiting: async () => undefined,
  };
  const caches = { open: openCache, keys: async () => [...stores.keys()], delete: async (n: string) => stores.delete(n) };
  // in a worker, relative URLs resolve against the worker's location; Node's Request needs that done explicitly
  class WorkerRequest extends Request {
    constructor(input: RequestInfo | URL, init?: RequestInit) {
      const { cache: _ignored, ...rest } = init ?? {};
      super(typeof input === "string" ? new URL(input, self.location) : input, rest);
    }
  }
  const code = readFileSync(path.join(import.meta.dirname, "..", "public", "sw.js"), "utf8");
  vm.runInNewContext(code, { self, caches, fetch: fetchImpl, URL, Request: WorkerRequest, Response, Promise, console });
  return { handlers, stores };
}

function fetchEvent(url: string, init: { method?: string; mode?: RequestMode } = {}) {
  const request = { url, method: init.method ?? "GET", mode: init.mode ?? "cors" } as Request;
  const pending: Promise<unknown>[] = [];
  let responded: Promise<Response> | null = null;
  const event = {
    request,
    preloadResponse: Promise.resolve(undefined),
    respondWith: (p: Promise<Response>) => (responded = p),
    waitUntil: (p: Promise<unknown>) => pending.push(p),
  };
  return { event, responded: () => responded, settled: () => Promise.all(pending) };
}

describe("service worker", () => {
  it("never answers API requests, other origins or non-GET requests", () => {
    const network = vi.fn(async () => new Response("network"));
    const { handlers } = loadWorker(network);
    for (const [url, init] of [
      ["https://ag.test/api/v1/me", {}],
      ["https://ag.test/api/v1/documents/1/export?format=pdf", {}],
      ["https://ag.test/api/v1/documents", { mode: "navigate" as RequestMode }],
      ["https://other.example/_next/static/x.js", {}],
      ["https://ag.test/documents", { method: "POST", mode: "navigate" as RequestMode }],
      ["https://ag.test/manifest.webmanifest", {}],
    ] as const) {
      const e = fetchEvent(url, init);
      handlers.fetch(e.event);
      expect(e.responded(), url).toBeNull(); // left to the browser: the worker neither reads nor stores it
    }
    expect(network).not.toHaveBeenCalled();
  });

  it("shows the offline page when a page cannot be loaded, and never stores pages", async () => {
    let mode: "down" | "502" | "ok" = "down";
    const { handlers, stores } = loadWorker(async () => {
      if (mode === "down") throw new TypeError("Failed to fetch");
      return new Response(mode === "ok" ? "<html>page</html>" : "Bad Gateway", { status: mode === "ok" ? 200 : 502 });
    });
    let install: Promise<unknown> = Promise.resolve();
    handlers.install({ waitUntil: (p: Promise<unknown>) => (install = p) });
    await install;
    for (const [m, expected] of [["down", "cached /offline.html"], ["502", "cached /offline.html"], ["ok", "<html>page</html>"]] as const) {
      mode = m;
      const e = fetchEvent("https://ag.test/documents/7", { mode: "navigate" });
      handlers.fetch(e.event);
      expect(await (await e.responded()!).text()).toBe(expected);
    }
    const stored = [...stores.values()].flatMap((s) => [...s.keys()]);
    expect(stored.some((u) => u.includes("/documents"))).toBe(false);
    expect(stored.every((u) => u.endsWith("/offline.html") || u.includes("/icons/"))).toBe(true);
  });

  it("keeps immutable build files after first use, but not failed responses", async () => {
    let status = 200;
    const network = vi.fn(async () => {
      const res = new Response("chunk", { status });
      Object.defineProperty(res, "type", { value: "basic" }); // as for a same-origin response in a browser
      return res;
    });
    const { handlers, stores } = loadWorker(network);
    const first = fetchEvent("https://ag.test/_next/static/chunks/app-1.js");
    handlers.fetch(first.event);
    expect(await (await first.responded()!).text()).toBe("chunk");
    await first.settled();
    expect([...(stores.get("ag-static-v1")?.keys() ?? [])]).toEqual(["https://ag.test/_next/static/chunks/app-1.js"]);
    const again = fetchEvent("https://ag.test/_next/static/chunks/app-1.js");
    handlers.fetch(again.event);
    expect(await (await again.responded()!).text()).toBe("chunk");
    expect(network).toHaveBeenCalledTimes(1); // second time from the cache
    status = 404;
    const missing = fetchEvent("https://ag.test/_next/static/chunks/gone.js");
    handlers.fetch(missing.event);
    expect((await missing.responded()!).status).toBe(404);
    await missing.settled();
    expect(stores.get("ag-static-v1")?.size).toBe(1); // the 404 was not stored
  });
});
