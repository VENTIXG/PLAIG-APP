"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo } from "react";
import { api } from "./api";
import { I18nProvider, type Lang } from "./i18n";
import type { MeOut, PreferencesOut } from "./types";

export type Theme = "system" | "light" | "dark";
export const THEME_KEY = "ag-theme";
export const LANG_KEY = "ag-lang";

export interface Permissions {
  isPlatformAdmin: boolean;
  adminInstitutionIds: string[];
  institutionIds: string[];
  isAnyAdmin: boolean;
}

interface SessionValue {
  me: MeOut;
  prefs: PreferencesOut | undefined;
  perms: Permissions;
  lang: Lang;
  setLang: (l: Lang) => Promise<void>;
  setTheme: (t: Theme) => Promise<void>;
  logout: () => Promise<void>;
}

const Ctx = createContext<SessionValue | null>(null);

export function permissionsOf(me: MeOut): Permissions {
  const active = me.memberships.filter((m) => m.status === "active");
  const adminInstitutionIds = active.filter((m) => m.role === "institution_admin").map((m) => m.institution_id);
  return {
    isPlatformAdmin: me.user.is_platform_admin,
    adminInstitutionIds,
    institutionIds: active.map((m) => m.institution_id),
    isAnyAdmin: me.user.is_platform_admin || adminInstitutionIds.length > 0,
  };
}

/** Apply a theme preference to <html>. "system" follows prefers-color-scheme. */
export function applyTheme(theme: Theme) {
  if (typeof document === "undefined") return;
  const dark = theme === "dark" || (theme === "system" && window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    /* storage unavailable */
  }
}

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api<MeOut>("/me"), staleTime: 60_000 });
}

export function SessionProvider({ me, children }: { me: MeOut; children: React.ReactNode }) {
  const qc = useQueryClient();
  const prefs = useQuery({ queryKey: ["prefs"], queryFn: () => api<PreferencesOut>("/me/preferences") });
  const lang: Lang = me.user.preferred_language === "el" ? "el" : "en";

  useEffect(() => {
    document.documentElement.lang = lang;
    try {
      localStorage.setItem(LANG_KEY, lang);
    } catch {
      /* storage unavailable */
    }
  }, [lang]);

  useEffect(() => {
    const theme = (prefs.data?.theme ?? "system") as Theme;
    applyTheme(theme);
    if (theme !== "system") return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => applyTheme("system");
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [prefs.data?.theme]);

  const langMut = useMutation({
    mutationFn: (l: Lang) => api<MeOut>("/me", { method: "PATCH", json: { preferred_language: l } }),
    onSuccess: (m) => qc.setQueryData(["me"], m),
  });
  const themeMut = useMutation({
    mutationFn: (t: Theme) => api<PreferencesOut>("/me/preferences", { method: "PUT", json: { theme: t } }),
    onSuccess: (p) => qc.setQueryData(["prefs"], p),
  });

  const logout = useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } finally {
      qc.clear();
      window.location.assign("/login?signedout=1");
    }
  }, [qc]);

  const value = useMemo<SessionValue>(
    () => ({
      me,
      prefs: prefs.data,
      perms: permissionsOf(me),
      lang,
      setLang: async (l) => {
        await langMut.mutateAsync(l);
      },
      setTheme: async (t) => {
        applyTheme(t);
        await themeMut.mutateAsync(t);
      },
      logout,
    }),
    [me, prefs.data, lang, langMut, themeMut, logout],
  );

  return (
    <Ctx.Provider value={value}>
      <I18nProvider lang={lang}>{children}</I18nProvider>
    </Ctx.Provider>
  );
}

export function useSession(): SessionValue {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSession outside SessionProvider");
  return v;
}

/** Institution used for creates when the user belongs to exactly one; otherwise the first. */
export function useDefaultInstitution(): string | undefined {
  const { me } = useSession();
  return me.memberships.find((m) => m.status === "active")?.institution_id;
}
