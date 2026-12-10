"use client";

import { createContext, useContext, useMemo } from "react";
import { el } from "./el";
import { type Dict, en } from "./en";

export type Lang = "en" | "el";
export const LANGS: Lang[] = ["en", "el"];
const DICTS: Record<Lang, Dict> = { en, el };

export function dictFor(lang: string | null | undefined): Dict {
  return DICTS[(lang === "el" ? "el" : "en") as Lang];
}

/** Replace {name} placeholders. Values are inserted as text (React escapes them). */
export function fmt(template: string, vars: Record<string, string | number> = {}): string {
  return template.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m));
}

interface I18n {
  lang: Lang;
  t: Dict;
  locale: string;
}

const Ctx = createContext<I18n>({ lang: "en", t: en, locale: "en-GB" });

export function I18nProvider({ lang, children }: { lang: Lang; children: React.ReactNode }) {
  const value = useMemo(() => ({ lang, t: DICTS[lang], locale: lang === "el" ? "el-GR" : "en-GB" }), [lang]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useI18n(): I18n {
  return useContext(Ctx);
}

export function useT(): Dict {
  return useContext(Ctx).t;
}

/** Number / percent / date formatting in the interface locale. Values are never altered. */
export function useFormat() {
  const { locale, t } = useI18n();
  return useMemo(
    () => ({
      int: (n: number | null | undefined) => (n == null ? "—" : new Intl.NumberFormat(locale).format(n)),
      /** p is already a percentage (0–100) as stored by the server. */
      pct: (p: number | null | undefined, digits = 1) =>
        p == null || !Number.isFinite(p)
          ? "—"
          : `${new Intl.NumberFormat(locale, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(p)}%`,
      /** share is a fraction 0–1 as stored by the server. */
      share: (s: number | null | undefined, digits = 0) =>
        s == null || !Number.isFinite(s)
          ? "—"
          : new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: digits }).format(s),
      date: (iso: string | null | undefined) => {
        if (!iso) return "—";
        const d = new Date(iso);
        return Number.isNaN(d.getTime())
          ? "—"
          : new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(d);
      },
      day: (iso: string | null | undefined) => {
        if (!iso) return "—";
        const d = new Date(iso);
        return Number.isNaN(d.getTime()) ? "—" : new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(d);
      },
      bytes: (n: number | null | undefined) => {
        if (n == null || !Number.isFinite(n) || n < 0) return "—";
        const units = ["B", "KB", "MB", "GB"];
        let v = n;
        let i = 0;
        while (v >= 1024 && i < units.length - 1) {
          v /= 1024;
          i++;
        }
        return `${new Intl.NumberFormat(locale, { maximumFractionDigits: v < 10 && i > 0 ? 1 : 0 }).format(v)} ${units[i]}`;
      },
      language: (code: string | null | undefined) =>
        !code ? "—" : ((t.lang as Record<string, string>)[code] ?? code),
      error: (code: string | null | undefined, fallback?: string) =>
        (code && (t.errors as Record<string, string>)[code]) || fallback || t.app.errorBody,
    }),
    [locale, t],
  );
}
