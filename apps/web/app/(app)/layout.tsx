"use client";

import { useEffect } from "react";
import { AppShell } from "@/components/AppShell";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { ToastProvider } from "@/components/overlay";
import { ErrorNote, Loading } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { dictFor, I18nProvider } from "@/lib/i18n";
import { SessionProvider, useMe } from "@/lib/session";

/** Route protection: every page under (app) requires a valid session. The server enforces
 * authorization on every request; this guard only avoids rendering pages for signed-out users. */
export default function AuthenticatedLayout({ children }: { children: React.ReactNode }) {
  const me = useMe();
  const unauth = me.error instanceof ApiError && me.error.status === 401;
  useEffect(() => {
    if (unauth) {
      const next = encodeURIComponent(window.location.pathname + window.location.search);
      window.location.replace(`/login?next=${next}`);
    }
  }, [unauth]);
  const lang = typeof document !== "undefined" && document.documentElement.lang === "el" ? "el" : "en";
  if (!me.data) {
    return (
      <I18nProvider lang={lang}>
        <div className="mx-auto max-w-md p-10">
          {me.error && !unauth ? <ErrorNote error={me.error} onRetry={() => void me.refetch()} /> : <Loading />}
        </div>
      </I18nProvider>
    );
  }
  const t = dictFor(me.data.user.preferred_language);
  return (
    <SessionProvider me={me.data}>
      <ToastProvider>
        <AppShell>
          <ErrorBoundary
            fallback={
              <div role="alert" className="rounded-lg border border-line bg-surface p-6">
                <p className="font-medium">{t.app.errorTitle}</p>
                <p className="mt-1 text-sm text-ink-3">{t.app.errorBody}</p>
              </div>
            }
          >
            {children}
          </ErrorBoundary>
        </AppShell>
      </ToastProvider>
    </SessionProvider>
  );
}
