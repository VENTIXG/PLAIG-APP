"use client";

import { type Lang, useT } from "@/lib/i18n";

/** EN / ΕΛ switch for the public pages (sign-in, password reset), before a user preference exists. */
export function LanguageToggle({ lang, setLang }: { lang: Lang; setLang: (l: Lang) => void }) {
  const t = useT();
  return (
    <div role="group" aria-label={t.app.language} className="flex rounded-md border border-line p-0.5">
      {(["en", "el"] as Lang[]).map((l) => (
        <button
          key={l}
          type="button"
          lang={l}
          aria-pressed={lang === l}
          // the accessible name starts with the visible label (WCAG 2.5.3), then the full language name
          aria-label={l === "en" ? "EN (English)" : "ΕΛ (Ελληνικά)"}
          onClick={() => setLang(l)}
          className={`inline-flex min-h-6 min-w-6 items-center justify-center rounded px-2 text-xs font-semibold ${lang === l ? "bg-sunk text-ink" : "text-ink-3"}`}
        >
          {l === "en" ? "EN" : "ΕΛ"}
        </button>
      ))}
    </div>
  );
}
