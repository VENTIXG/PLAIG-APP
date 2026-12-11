"use client";

import { useEffect, useState } from "react";
import type { Lang } from "./i18n";
import { LANG_KEY } from "./session";

/** Language of the public pages: the last choice on this device, else English. Kept in localStorage only. */
export function usePublicLang(): [Lang, (l: Lang) => void] {
  const [lang, setLangState] = useState<Lang>("en");
  useEffect(() => {
    try {
      const saved = localStorage.getItem(LANG_KEY);
      if (saved === "el" || saved === "en") setLangState(saved);
    } catch {
      /* storage unavailable */
    }
  }, []);
  const setLang = (l: Lang) => {
    setLangState(l);
    document.documentElement.lang = l;
    try {
      localStorage.setItem(LANG_KEY, l);
    } catch {
      /* storage unavailable */
    }
  };
  return [lang, setLang];
}
