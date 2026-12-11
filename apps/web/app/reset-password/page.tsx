"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Logo } from "@/components/AppShell";
import { LanguageToggle } from "@/components/LanguageToggle";
import { Button, Field, Input, Notice } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { I18nProvider, type Lang, useFormat, useT } from "@/lib/i18n";
import { usePublicLang } from "@/lib/publicLang";
import { tokenFromHash } from "@/lib/resetToken";

function ResetForm({ lang, setLang }: { lang: Lang; setLang: (l: Lang) => void }) {
  const t = useT();
  const f = useFormat();
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    const found = tokenFromHash(window.location.hash);
    setToken(found);
    // keep the single-use token out of the address bar and the session history
    if (window.location.hash) history.replaceState(null, "", window.location.pathname);
  }, []);

  const mismatch = pw2.length > 0 && pw !== pw2;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!token || pw.length < 12 || pw !== pw2) return;
    setBusy(true);
    setError(null);
    try {
      await api("/auth/password-reset", { method: "POST", json: { token, new_password: pw } });
      setDone(true);
      setPw("");
      setPw2("");
    } catch (err) {
      setError(err instanceof ApiError ? f.error(err.code, err.message) : t.app.errorBody);
    } finally {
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
          <h1 className="text-xl font-semibold">{t.reset.title}</h1>
          {done ? (
            <>
              <Notice tone="neutral" className="mt-4">
                <span role="status">{t.reset.done}</span>
              </Notice>
              <Link href="/login" className="mt-5 inline-flex font-medium text-accent-text underline">
                {t.reset.signIn}
              </Link>
            </>
          ) : token === null ? (
            <Notice tone="warn" className="mt-4">
              {t.reset.missingToken}
            </Notice>
          ) : (
            <>
              <p className="mt-1 text-sm text-ink-3">{t.reset.intro}</p>
              <form onSubmit={submit} className="mt-5 flex flex-col gap-4" noValidate>
                <Field label={t.reset.newPassword} hint={t.reset.rules}>
                  <Input type="password" autoComplete="new-password" required value={pw} onChange={(e) => setPw(e.target.value)} />
                </Field>
                <Field label={t.reset.repeat} error={mismatch ? t.reset.mismatch : null}>
                  <Input type="password" autoComplete="new-password" required value={pw2} onChange={(e) => setPw2(e.target.value)} />
                </Field>
                {error && (
                  <p role="alert" className="text-sm font-medium text-danger">
                    {error}
                  </p>
                )}
                <Button type="submit" variant="primary" loading={busy} disabled={!token || pw.length < 12 || pw !== pw2}>
                  {busy ? t.reset.submitting : t.reset.submit}
                </Button>
              </form>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default function ResetPasswordPage() {
  const [lang, setLang] = usePublicLang();
  return (
    <I18nProvider lang={lang}>
      <ResetForm lang={lang} setLang={setLang} />
    </I18nProvider>
  );
}
