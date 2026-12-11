"use client";

import {
  Activity,
  BarChart3,
  BookOpen,
  Building2,
  ClipboardList,
  Cpu,
  FileClock,
  FilePlus2,
  Files,
  FileStack,
  GitCompareArrows,
  GraduationCap,
  Library,
  LogOut,
  Menu,
  Monitor,
  Moon,
  ScrollText,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  Sun,
  Users,
  UsersRound,
  Webhook,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { fmt, type Lang, useT } from "@/lib/i18n";
import { type Permissions, type Theme, useSession } from "@/lib/session";
import { ConnectionNotices } from "./Pwa";
import { cx } from "./ui";

export function Logo({ className }: { className?: string }) {
  // Two offset passages, the second partly overlapping the first: the product compares text.
  return (
    <svg viewBox="0 0 28 28" aria-hidden className={className}>
      <rect x="1" y="1" width="26" height="26" rx="6" fill="var(--accent)" />
      <rect x="6" y="7.5" width="11" height="2.2" rx="1.1" fill="var(--accent-ink)" />
      <rect x="6" y="12" width="8" height="2.2" rx="1.1" fill="var(--accent-ink)" opacity="0.85" />
      <rect x="11" y="16.5" width="11" height="2.2" rx="1.1" fill="var(--accent-ink)" opacity="0.65" />
      <rect x="11" y="21" width="7" height="2.2" rx="1.1" fill="var(--accent-ink)" opacity="0.5" />
      <rect x="11" y="12" width="3" height="2.2" rx="1.1" fill="var(--hl-1)" />
    </svg>
  );
}

type Item = { href: string; label: string; icon: React.ComponentType<{ className?: string }>; show?: (p: Permissions) => boolean };

function useNav(): { label: string; items: Item[] }[] {
  const t = useT();
  const member = (p: Permissions) => p.institutionIds.length > 0;
  const instAdmin = (p: Permissions) => p.adminInstitutionIds.length > 0;
  return [
    {
      label: t.nav.workspace,
      items: [
        { href: "/", label: t.nav.overview, icon: BarChart3 },
        { href: "/analyses/new", label: t.nav.newAnalysis, icon: FilePlus2, show: member },
        { href: "/analyses/batch", label: t.nav.batch, icon: FileStack, show: member },
        { href: "/documents", label: t.nav.history, icon: FileClock, show: member },
      ],
    },
    {
      label: t.nav.teaching,
      items: [
        { href: "/classrooms", label: t.nav.classrooms, icon: GraduationCap, show: member },
        { href: "/students", label: t.nav.students, icon: UsersRound, show: member },
        { href: "/assignments", label: t.nav.assignments, icon: ClipboardList, show: member },
      ],
    },
    {
      label: t.nav.analysis,
      items: [
        { href: "/similarity", label: t.nav.similarity, icon: Search, show: member },
        { href: "/ai-writing", label: t.nav.aiWriting, icon: Sparkles, show: member },
        { href: "/repositories", label: t.nav.repositories, icon: Library, show: member },
        { href: "/compare", label: t.nav.comparison, icon: GitCompareArrows, show: member },
      ],
    },
    {
      label: t.nav.reporting,
      items: [
        { href: "/reports", label: t.nav.reports, icon: Files, show: member },
        { href: "/models", label: t.nav.models, icon: BookOpen },
        { href: "/settings", label: t.nav.settings, icon: Settings },
      ],
    },
    {
      label: t.nav.administration,
      items: [
        { href: "/admin/users", label: t.nav.users, icon: Users, show: instAdmin },
        { href: "/admin/institutions", label: t.nav.institutions, icon: Building2, show: (p) => p.isPlatformAdmin },
        { href: "/admin/models", label: t.nav.modelManagement, icon: Cpu, show: (p) => p.isAnyAdmin },
        { href: "/admin/evaluation", label: t.nav.evaluation, icon: ScrollText, show: (p) => p.isAnyAdmin },
        { href: "/admin/providers", label: t.nav.providers, icon: Webhook, show: (p) => p.isAnyAdmin },
        { href: "/admin/health", label: t.nav.health, icon: Activity, show: (p) => p.isAnyAdmin },
        { href: "/admin/audit", label: t.nav.audit, icon: ShieldCheck, show: (p) => p.isAnyAdmin },
        { href: "/admin/privacy", label: t.nav.privacy, icon: ShieldCheck, show: instAdmin },
      ],
    },
  ];
}

function isActive(path: string, href: string) {
  return href === "/" ? path === "/" : path === href || path.startsWith(`${href}/`);
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const groups = useNav();
  const { perms } = useSession();
  const path = usePathname();
  const t = useT();
  return (
    <nav aria-label={t.nav.main} className="flex flex-col gap-5 px-3 py-4">
      {groups.map((g) => {
        const items = g.items.filter((i) => !i.show || i.show(perms));
        if (!items.length) return null;
        return (
          <div key={g.label}>
            <p className="px-2 pb-1 text-2xs font-semibold text-ink-3">{g.label}</p>
            <ul className="flex flex-col gap-px">
              {items.map((i) => {
                const active = isActive(path, i.href);
                const Icon = i.icon;
                return (
                  <li key={i.href}>
                    <Link
                      href={i.href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={cx(
                        "flex items-center gap-2.5 rounded-[var(--radius-ctl)] px-2 py-1.5 text-sm no-underline transition-colors duration-150",
                        active ? "bg-accent-soft font-medium text-accent-text" : "text-ink-2 hover:bg-sunk hover:text-ink",
                      )}
                    >
                      <Icon aria-hidden className="size-4 shrink-0" />
                      <span className="truncate">{i.label}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

function LangSwitch() {
  const { lang, setLang } = useSession();
  const t = useT();
  const opts: { v: Lang; l: string }[] = [
    { v: "en", l: "EN" },
    { v: "el", l: "ΕΛ" },
  ];
  return (
    <div role="group" aria-label={t.app.language} className="flex rounded-[var(--radius-ctl)] border border-line p-0.5">
      {opts.map((o) => (
        <button
          key={o.v}
          type="button"
          aria-pressed={lang === o.v}
          // the accessible name starts with the visible label (WCAG 2.5.3), then the full language name
          aria-label={o.v === "en" ? "EN (English)" : "ΕΛ (Ελληνικά)"}
          lang={o.v}
          onClick={() => lang !== o.v && void setLang(o.v)}
          className={cx("inline-flex min-h-6 min-w-6 items-center justify-center rounded px-2 text-xs font-semibold", lang === o.v ? "bg-sunk text-ink" : "text-ink-3 hover:text-ink")}
        >
          {o.l}
        </button>
      ))}
    </div>
  );
}

function ThemeSwitch() {
  const { prefs, setTheme } = useSession();
  const t = useT();
  const theme = (prefs?.theme ?? "system") as Theme;
  const opts: { v: Theme; icon: React.ComponentType<{ className?: string }>; l: string }[] = [
    { v: "light", icon: Sun, l: t.settings.themeLight },
    { v: "dark", icon: Moon, l: t.settings.themeDark },
    { v: "system", icon: Monitor, l: t.settings.themeSystem },
  ];
  return (
    <div role="group" aria-label={t.app.theme} className="flex rounded-[var(--radius-ctl)] border border-line p-0.5">
      {opts.map((o) => (
        <button
          key={o.v}
          type="button"
          aria-pressed={theme === o.v}
          title={o.l}
          aria-label={o.l}
          onClick={() => theme !== o.v && void setTheme(o.v)}
          className={cx("inline-flex size-6 items-center justify-center rounded", theme === o.v ? "bg-sunk text-ink" : "text-ink-3 hover:text-ink")}
        >
          <o.icon aria-hidden className="size-3.5" />
        </button>
      ))}
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { me, logout } = useSession();
  const t = useT();
  const [open, setOpen] = useState(false);
  const path = usePathname();
  useEffect(() => setOpen(false), [path]);
  const inst = me.memberships.find((m) => m.status === "active");
  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only z-50 rounded bg-surface px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
        {t.app.skip}
      </a>
      <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-surface/95 px-4 backdrop-blur-sm lg:ml-[17rem] lg:px-6">
        <button
          type="button"
          className="rounded p-1.5 text-ink-2 hover:bg-sunk lg:hidden"
          aria-label={t.app.menu}
          aria-expanded={open}
          aria-controls="sidebar"
          onClick={() => setOpen((v) => !v)}
        >
          {open ? <X aria-hidden className="size-5" /> : <Menu aria-hidden className="size-5" />}
        </button>
        <Link href="/" className="flex items-center gap-2 no-underline lg:hidden">
          <Logo className="size-6" />
          <span className="font-semibold text-ink">{t.app.name}</span>
        </Link>
        <p className="hidden min-w-0 truncate text-sm text-ink-3 lg:block">{inst?.institution_name}</p>
        <div className="ml-auto flex items-center gap-2">
          <LangSwitch />
          {/* on narrow screens the theme switch moves into the navigation drawer */}
          <div className="hidden sm:block">
            <ThemeSwitch />
          </div>
          <div className="hidden h-6 w-px bg-line sm:block" />
          <span className="hidden max-w-[14rem] truncate text-sm text-ink-2 sm:block" title={fmt(t.nav.signedInAs, { name: me.user.display_name })}>
            {me.user.display_name}
          </span>
          <button
            type="button"
            onClick={() => void logout()}
            className="flex items-center gap-1.5 rounded px-2 py-1.5 text-sm text-ink-2 hover:bg-sunk hover:text-ink"
          >
            <LogOut aria-hidden className="size-4" />
            <span className="hidden md:inline">{t.nav.signOut}</span>
            <span className="sr-only md:hidden">{t.nav.signOut}</span>
          </button>
        </div>
      </header>
      <ConnectionNotices />
      <aside
        id="sidebar"
        className={cx(
          "fixed inset-y-0 left-0 z-40 w-[17rem] overflow-y-auto border-r border-line bg-surface lg:z-20 lg:block",
          open ? "block shadow-overlay" : "hidden",
        )}
      >
        <Link href="/" className="flex h-14 items-center gap-2.5 border-b border-line px-5 no-underline">
          <Logo className="size-7" />
          <span className="text-[0.9375rem] font-semibold text-ink">{t.app.name}</span>
        </Link>
        <Sidebar onNavigate={() => setOpen(false)} />
        <div className="flex items-center justify-between gap-3 border-t border-line px-5 py-4 sm:hidden">
          <span className="text-xs text-ink-3">{t.app.theme}</span>
          <ThemeSwitch />
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-black/30 lg:hidden" aria-hidden onClick={() => setOpen(false)} />}
      <main id="main" tabIndex={-1} className="px-4 py-6 sm:px-6 lg:ml-[17rem] lg:px-10 lg:py-8">
        <div className="mx-auto max-w-[88rem]">{children}</div>
      </main>
    </div>
  );
}
