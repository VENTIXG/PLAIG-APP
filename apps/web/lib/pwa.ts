// Installable-app (PWA) helpers without React, so they can be unit-tested (tests/pwa.test.ts).

/** Identifies this build (a hash of the version and the release commit, set in next.config.ts). */
export const BUILD_TAG = process.env.NEXT_PUBLIC_AG_BUILD || "dev";
/** The interface version, shown in Settings for signed-in users. */
export const APP_VERSION = process.env.NEXT_PUBLIC_AG_VERSION || "0.0.0";

/** True when the server serves a different build than the one running in this tab. */
export function isNewBuild(served: unknown, current: string = BUILD_TAG): boolean {
  return typeof served === "string" && /^[0-9a-f]{16}$/.test(served) && served !== current && current !== "dev";
}

/** Asks the server which build it runs (/version.json, never cached) and compares it with this tab's build. */
export async function serverHasNewBuild(fetchFn: typeof fetch = fetch, current: string = BUILD_TAG): Promise<boolean> {
  const r = await fetchFn("/version.json", { cache: "no-store", credentials: "omit" });
  if (!r.ok) return false;
  const body: unknown = await r.json().catch(() => null);
  return isNewBuild(body && typeof body === "object" ? (body as { build?: unknown }).build : undefined, current);
}

export type InstallPlatform = "ios" | "safari-mac" | "firefox-desktop" | "firefox-android" | "chromium" | "other";

/** Which installation instructions apply. Used only to choose help text; never for access decisions. */
export function installPlatform(ua: string, maxTouchPoints = 0): InstallPlatform {
  const ios = /iPad|iPhone|iPod/.test(ua) || (/Macintosh/.test(ua) && maxTouchPoints > 1); // iPadOS reports a Mac
  if (ios) return "ios";
  if (/Firefox\//.test(ua)) return /Android/.test(ua) ? "firefox-android" : "firefox-desktop";
  if (/Chrome\/|Chromium\/|Edg\//.test(ua)) return "chromium";
  if (/Macintosh/.test(ua) && /Safari\//.test(ua)) return "safari-mac";
  return "other";
}

// ---------------------------------------------------------------------------- install prompt store
// Chromium browsers fire `beforeinstallprompt` once the app is installable; Safari and Firefox never do.
export type InstallPromptEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
};

let deferredPrompt: InstallPromptEvent | null = null;
let installedNow = false;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((fn) => fn());

export const installStore = {
  subscribe(fn: () => void) {
    listeners.add(fn);
    return () => listeners.delete(fn);
  },
  canPrompt: () => deferredPrompt !== null,
  installedNow: () => installedNow,
  capture(e: InstallPromptEvent) {
    deferredPrompt = e;
    emit();
  },
  markInstalled() {
    deferredPrompt = null;
    installedNow = true;
    emit();
  },
  async prompt(): Promise<"accepted" | "dismissed" | "unavailable"> {
    const e = deferredPrompt;
    if (!e) return "unavailable";
    deferredPrompt = null; // a prompt can be shown only once
    emit();
    await e.prompt();
    const { outcome } = await e.userChoice;
    if (outcome === "accepted") installedNow = true;
    emit();
    return outcome;
  },
};
