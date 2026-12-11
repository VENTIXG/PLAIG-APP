"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Logo } from "@/components/AppShell";
import { LanguageToggle } from "@/components/LanguageToggle";
import { useOnline } from "@/components/Pwa";
import { Button, Field, Input, Notice } from "@/components/ui";
import { api, ApiError, safeNextPath } from "@/lib/api";
import { I18nProvider, type Lang, useFormat, useT } from "@/lib/i18n";
import { usePublicLang } from "@/lib/publicLang";
import type { LoginResponse } from "@/lib/types";

function LoginForm({ lang, setLang }: { lang: Lang; setLang: (l: Lang) => void }) {
  const t = useT();
  const f = useFormat();
  const params = useSearchParams();
  const qc = useQueryClient();
  const online = useOnline();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api<LoginResponse>("/auth/login", { method: "POST", json: { email, password } });
      qc.setQueryData(["me"], { user: res.user, memberships: res.memberships });
      window.location.assign(safeNextPath(params.get("next"), window.location.origin));
    } catch (err) {
      setError(err instanceof ApiError ? f.error(err.code, err.message) : t.app.errorBody);
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-sm">
        <div className="mb-8 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <Logo className="size-8" />
            <span className="text-lg font-semibold">{t.app.name}</span>
          </div>
          <LanguageToggle lang={lang} setLang={setLang} />
        </div>
        <div className="rounded-[var(--radius-panel)] border border-line bg-surface p-6 shadow-raised">
          <h1 className="text-xl font-semibold">{t.auth.title}</h1>
          <p className="mt-1 text-sm text-ink-3">{t.auth.intro}</p>
          {params.get("expired") && (
            <Notice tone="warn" className="mt-4">
              {t.auth.expired}
            </Notice>
          )}
          {params.get("signedout") && (
            <Notice tone="neutral" className="mt-4">
              {t.auth.signedOut}
            </Notice>
          )}
          <div role="status" aria-live="polite">
            {!online && (
              <Notice tone="warn" className="mt-4">
                {t.pwa.loginOffline}
              </Notice>
            )}
          </div>
          <form onSubmit={submit} className="mt-5 flex flex-col gap-4" noValidate>
            <Field label={t.auth.email}>
              <Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <Field label={t.auth.password}>
              <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
            {error && (
              <p role="alert" className="text-sm font-medium text-danger">
                {error}
              </p>
            )}
            <Button type="submit" variant="primary" loading={busy} disabled={!email || !password}>
              {busy ? t.auth.submitting : t.auth.submit}
            </Button>
          </form>
        </div>
        <p className="mt-4 text-xs text-ink-3">{t.auth.forgot}</p>
        <p className="mt-1.5 text-xs text-ink-3">{t.auth.noRegistration}</p>
      </div>
    </div>
  );
}

export default function LoginPage() {
  const [lang, setLang] = usePublicLang();
  return (
    <I18nProvider lang={lang}>
      <Suspense>
        <LoginForm lang={lang} setLang={setLang} />
      </Suspense>
    </I18nProvider>
  );
}
