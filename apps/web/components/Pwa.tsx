"use client";

import { RefreshCw, WifiOff, X } from "lucide-react";
import { useEffect, useState, useSyncExternalStore } from "react";
import { useT } from "@/lib/i18n";
import { BUILD_TAG, type InstallPromptEvent, installStore, serverHasNewBuild } from "@/lib/pwa";
import { Button } from "./ui";

const production = process.env.NODE_ENV === "production";

/** Registers the service worker (public/sw.js) and keeps the browser's install prompt for Settings. */
export function PwaBoot() {
  useEffect(() => {
    const onPrompt = (e: Event) => {
      e.preventDefault(); // offered from Settings instead of an unrequested banner
      installStore.capture(e as InstallPromptEvent);
    };
    const onInstalled = () => installStore.markInstalled();
    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    // Service workers need a secure context (HTTPS, or localhost for development).
    if (production && "serviceWorker" in navigator && window.isSecureContext) {
      navigator.serviceWorker
        .register(`/sw.js?v=${encodeURIComponent(BUILD_TAG)}`, { scope: "/", updateViaCache: "none" })
        .catch(() => undefined); // the interface works without it; nothing to report to the user
    }
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);
  return null;
}

function subscribeOnline(fn: () => void) {
  window.addEventListener("online", fn);
  window.addEventListener("offline", fn);
  return () => {
    window.removeEventListener("online", fn);
    window.removeEventListener("offline", fn);
  };
}

/** The browser's view of the network. True on the server render. */
export function useOnline(): boolean {
  return useSyncExternalStore(subscribeOnline, () => navigator.onLine, () => true);
}

function subscribeStandalone(fn: () => void) {
  const mq = window.matchMedia("(display-mode: standalone)");
  mq.addEventListener("change", fn);
  return () => mq.removeEventListener("change", fn);
}

/** True when the interface runs in an installed app window rather than a browser tab. */
export function useStandalone(): boolean {
  return useSyncExternalStore(
    subscribeStandalone,
    () => window.matchMedia("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true,
    () => false,
  );
}

export function useInstallState() {
  const canPrompt = useSyncExternalStore(installStore.subscribe, installStore.canPrompt, () => false);
  const installedNow = useSyncExternalStore(installStore.subscribe, installStore.installedNow, () => false);
  return { canPrompt, installedNow };
}

/** Polls /version.json (no-store) while the tab is visible: true once the server runs a newer build. */
export function useUpdateAvailable(): boolean {
  const [available, setAvailable] = useState(false);
  useEffect(() => {
    if (!production || available) return;
    let stopped = false;
    const check = async () => {
      if (document.visibilityState !== "visible" || !navigator.onLine) return;
      try {
        if ((await serverHasNewBuild()) && !stopped) setAvailable(true);
      } catch {
        // offline or the server is restarting: try again at the next check
      }
    };
    const timer = window.setInterval(() => void check(), 10 * 60_000);
    const onVisible = () => void check();
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("online", onVisible);
    void check();
    return () => {
      stopped = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("online", onVisible);
    };
  }, [available]);
  return available;
}

/** Connection and update notices under the app header. The live region always exists, so changes are announced. */
export function ConnectionNotices() {
  const t = useT();
  const online = useOnline();
  const update = useUpdateAvailable();
  const [later, setLater] = useState(false);
  const showUpdate = online && update && !later;
  return (
    <div role="status" aria-live="polite" className="sticky top-14 z-20 lg:ml-[17rem]">
      {!online && (
        <div className="flex items-start gap-2.5 border-b border-line bg-warn-soft px-4 py-2.5 text-sm text-ink sm:px-6 lg:px-10">
          <WifiOff aria-hidden className="mt-0.5 size-4 shrink-0 text-warn" />
          <p className="min-w-0">
            <span className="font-medium">{t.pwa.offlineTitle}</span> <span className="text-ink-2">{t.pwa.offlineBody}</span>
          </p>
        </div>
      )}
      {showUpdate && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-info-soft px-4 py-2 text-sm text-ink sm:px-6 lg:px-10">
          <RefreshCw aria-hidden className="size-4 shrink-0 text-info" />
          <p className="min-w-0 flex-1">{t.pwa.updateBody}</p>
          <div className="flex items-center gap-1.5">
            <Button size="sm" variant="primary" onClick={() => window.location.reload()}>
              {t.pwa.reload}
            </Button>
            <Button size="sm" variant="ghost" icon={<X aria-hidden className="size-4" />} onClick={() => setLater(true)}>
              {t.pwa.later}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
