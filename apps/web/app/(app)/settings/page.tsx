"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState, useSyncExternalStore } from "react";
import { useToast } from "@/components/overlay";
import { useInstallState, useStandalone } from "@/components/Pwa";
import { Button, Checkbox, ErrorNote, Facts, Field, Input, Loading, Notice, PageHeader, Panel, Pill } from "@/components/ui";
import { api } from "@/lib/api";
import { type Lang, useT } from "@/lib/i18n";
import { APP_VERSION, installPlatform, installStore } from "@/lib/pwa";
import { useCapabilities, useCoverage, useRepositories, useServerAbout } from "@/lib/queries";
import { useSession } from "@/lib/session";
import type { MeOut, PreferencesOut } from "@/lib/types";

type Theme = "system" | "light" | "dark";

export default function SettingsPage() {
  const t = useT();
  const { me, prefs, lang, setLang, setTheme, perms } = useSession();
  return (
    <>
      <PageHeader title={t.settings.title} />
      <div className="grid max-w-5xl gap-5 lg:grid-cols-2">
        <Panel title={t.settings.appearance}>
          <div className="flex flex-col gap-5">
            <fieldset>
              <legend className="mb-2 text-[0.8125rem] font-medium text-ink-2">{t.app.theme}</legend>
              <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t.app.theme}>
                {(
                  [
                    ["system", t.settings.themeSystem],
                    ["light", t.settings.themeLight],
                    ["dark", t.settings.themeDark],
                  ] as [Theme, string][]
                ).map(([k, label]) => (
                  <Button key={k} size="sm" role="radio" aria-checked={(prefs?.theme ?? "system") === k} variant={(prefs?.theme ?? "system") === k ? "primary" : "secondary"} onClick={() => void setTheme(k)}>
                    {label}
                  </Button>
                ))}
              </div>
            </fieldset>
            <fieldset>
              <legend className="mb-2 text-[0.8125rem] font-medium text-ink-2">{t.app.language}</legend>
              <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t.app.language}>
                {(
                  [
                    ["en", "English"],
                    ["el", "Ελληνικά"],
                  ] as [Lang, string][]
                ).map(([k, label]) => (
                  <Button key={k} size="sm" role="radio" lang={k} aria-checked={lang === k} variant={lang === k ? "primary" : "secondary"} onClick={() => void setLang(k)}>
                    {label}
                  </Button>
                ))}
              </div>
              <p className="mt-2 text-xs text-ink-3">{t.settings.languageHelp}</p>
            </fieldset>
          </div>
        </Panel>
        <AccountPanel me={me} />
        {perms.institutionIds.length > 0 && (prefs ? <DefaultsPanel prefs={prefs} /> : <Loading />)}
        <PasswordPanel />
        <Panel title={t.settings.notifications}>
          <p className="text-sm text-ink-3">{t.settings.notificationsNone}</p>
        </Panel>
        <ProvidersPanel admin={perms.isAnyAdmin} />
        <AppPanel />
      </div>
    </>
  );
}

const noSubscribe = () => () => undefined;

/** Installing the interface as an app, the versions in use, and what is kept on this device. */
function AppPanel() {
  const t = useT();
  const about = useServerAbout();
  const standalone = useStandalone();
  const { canPrompt, installedNow } = useInstallState();
  const [outcome, setOutcome] = useState<"accepted" | "dismissed" | "unavailable" | null>(null);
  const platform = useSyncExternalStore(
    noSubscribe,
    () => installPlatform(navigator.userAgent, navigator.maxTouchPoints),
    () => "other" as const,
  );
  const how = {
    ios: t.pwa.howIos,
    "safari-mac": t.pwa.howSafariMac,
    chromium: t.pwa.howChromium,
    "firefox-desktop": t.pwa.howFirefoxDesktop,
    "firefox-android": t.pwa.howFirefoxAndroid,
    other: t.pwa.howOther,
  }[platform];
  return (
    <Panel title={t.pwa.panel} className="lg:col-span-2">
      <div className="grid gap-6 md:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="flex flex-col gap-3 text-sm">
          {standalone ? (
            <p className="text-ink">{t.pwa.installed}</p>
          ) : installedNow || outcome === "accepted" ? (
            <p role="status" className="text-ink">
              {t.pwa.installedNow}
            </p>
          ) : (
            <>
              <p className="max-w-[65ch] text-ink-2">{t.pwa.intro}</p>
              {canPrompt ? (
                <div>
                  <Button variant="primary" icon={<Download aria-hidden className="size-4" />} onClick={() => void installStore.prompt().then(setOutcome)}>
                    {t.pwa.install}
                  </Button>
                </div>
              ) : (
                <p className="max-w-[65ch] text-ink-2">{how}</p>
              )}
              {outcome === "dismissed" && (
                <p role="status" className="text-ink-3">
                  {t.pwa.dismissed}
                </p>
              )}
            </>
          )}
          <p className="max-w-[65ch] text-xs text-ink-3">{t.pwa.deviceData}</p>
        </div>
        <div>
          <h3 className="mb-2 text-[0.8125rem] font-medium text-ink-2">{t.pwa.versions}</h3>
          <Facts
            items={[
              [t.pwa.webVersion, APP_VERSION],
              [t.pwa.serverVersion, about.data?.version ?? (about.isError ? "—" : "…")],
            ]}
          />
        </div>
      </div>
    </Panel>
  );
}

function AccountPanel({ me }: { me: MeOut }) {
  const t = useT();
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(me.user.display_name);
  const save = useMutation({
    mutationFn: () => api<MeOut>("/me", { method: "PATCH", json: { display_name: name.trim() } }),
    onSuccess: (m) => {
      qc.setQueryData(["me"], m);
      toast(t.app.saved);
    },
  });
  return (
    <Panel title={t.settings.account}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) save.mutate();
        }}
      >
        <Facts items={[[t.settings.email, me.user.email]]} />
        <Field label={t.settings.displayName} error={!name.trim() ? t.app.required : null}>
          <Input value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
        </Field>
        {save.isError && <ErrorNote error={save.error} />}
        <div>
          <Button type="submit" variant="primary" disabled={!name.trim() || name.trim() === me.user.display_name} loading={save.isPending}>
            {t.app.save}
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function DefaultsPanel({ prefs }: { prefs: PreferencesOut }) {
  const t = useT();
  const qc = useQueryClient();
  const toast = useToast();
  const repos = useRepositories();
  const caps = useCapabilities();
  const [analyses, setAnalyses] = useState<Set<string>>(new Set(prefs.default_analyses));
  const [repoIds, setRepoIds] = useState<Set<string>>(new Set(prefs.default_repository_ids));
  const [keep, setKeep] = useState(prefs.default_retention_days == null);
  const [days, setDays] = useState(String(prefs.default_retention_days ?? 365));
  const daysNum = Number(days);
  const daysError = !keep && !(Number.isInteger(daysNum) && daysNum >= 1 && daysNum <= 3650) ? t.settings.retentionRange : null;
  const save = useMutation({
    mutationFn: () =>
      api<PreferencesOut>("/me/preferences", {
        method: "PUT",
        json: {
          default_analyses: [...analyses],
          default_repository_ids: [...repoIds],
          default_retention_days: keep ? null : daysNum,
        },
      }),
    onSuccess: (p) => {
      qc.setQueryData(["prefs"], p);
      toast(t.app.saved);
    },
  });
  const available = (k: string) =>
    k === "similarity"
      ? !!caps.data?.find((c) => c.code.startsWith("SIMILARITY"))?.available
      : k === "ai_writing"
        ? !!caps.data?.find((c) => c.category === "ai_writing")?.available
        : !!caps.data?.find((c) => c.category === "integrity")?.available;
  const toggle = (set: Set<string>, k: string, on: boolean) => {
    const n = new Set(set);
    if (on) n.add(k);
    else n.delete(k);
    return n;
  };
  return (
    <Panel title={t.settings.defaults} className="lg:col-span-2">
      <form
        className="grid gap-6 md:grid-cols-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (!daysError) save.mutate();
        }}
      >
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-[0.8125rem] font-medium text-ink-2">{t.settings.defaultAnalyses}</legend>
          {(
            [
              ["similarity", t.wizard.simOption],
              ["ai_writing", t.wizard.aiOption],
              ["integrity", t.wizard.integrityOption],
            ] as const
          ).map(([k, label]) => (
            <Checkbox
              key={k}
              label={label}
              hint={available(k) ? undefined : t.settings.notAvailableNow}
              checked={analyses.has(k)}
              onChange={(e) => setAnalyses(toggle(analyses, k, e.target.checked))}
            />
          ))}
        </fieldset>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-[0.8125rem] font-medium text-ink-2">{t.settings.defaultRepos}</legend>
          {repos.isPending ? (
            <Loading />
          ) : !repos.data?.items.length ? (
            <p className="text-sm text-ink-3">{t.wizard.noRepositories}</p>
          ) : (
            repos.data.items.map((r) => <Checkbox key={r.id} label={r.name} checked={repoIds.has(r.id)} onChange={(e) => setRepoIds(toggle(repoIds, r.id, e.target.checked))} />)
          )}
          <p className="text-xs text-ink-3">{t.settings.defaultReposHelp}</p>
        </fieldset>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-[0.8125rem] font-medium text-ink-2">{t.settings.retention}</legend>
          <Checkbox label={t.settings.retentionKeep} checked={keep} onChange={(e) => setKeep(e.target.checked)} />
          {!keep && (
            <Field label={t.settings.retentionDays} error={daysError}>
              <Input type="number" min={1} max={3650} value={days} onChange={(e) => setDays(e.target.value)} />
            </Field>
          )}
          <p className="text-xs text-ink-3">{t.settings.retentionHelp}</p>
        </fieldset>
        <div className="md:col-span-3">
          {save.isError && <ErrorNote className="mb-3" error={save.error} />}
          <Button type="submit" variant="primary" loading={save.isPending} disabled={!!daysError}>
            {t.app.save}
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function PasswordPanel() {
  const t = useT();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const tooShort = next.length > 0 && next.length < 12;
  const save = useMutation({
    mutationFn: () => api("/me/password", { method: "POST", json: { current_password: current, new_password: next } }),
    onSuccess: () => {
      setCurrent("");
      setNext("");
      toast(t.settings.passwordChanged);
    },
  });
  return (
    <Panel title={t.settings.password}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (current && next.length >= 12) save.mutate();
        }}
      >
        <Field label={t.settings.currentPassword}>
          <Input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
        </Field>
        <Field label={t.settings.newPassword} hint={t.settings.passwordHelp} error={tooShort ? t.settings.passwordHelp : null}>
          <Input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
        </Field>
        {save.isError && <ErrorNote error={save.error} />}
        <div>
          <Button type="submit" variant="primary" disabled={!current || next.length < 12} loading={save.isPending}>
            {t.settings.password}
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function ProvidersPanel({ admin }: { admin: boolean }) {
  const t = useT();
  const coverage = useCoverage();
  return (
    <Panel title={t.settings.providers}>
      {admin && <Notice tone="neutral" className="mb-3">{t.settings.providersAdmin}</Notice>}
      {coverage.isPending ? (
        <Loading />
      ) : coverage.isError ? (
        <ErrorNote error={coverage.error} />
      ) : (
        <Facts
          items={coverage.data.providers.map((p) => [
            p.provider,
            <span key={p.provider} className="flex flex-col gap-0.5">
              <Pill tone={p.available ? "ok" : "off"}>{p.available ? t.status.available : t.status.unavailable}</Pill>
              <span className="text-xs text-ink-3">{p.reason}</span>
            </span>,
          ])}
        />
      )}
    </Panel>
  );
}
