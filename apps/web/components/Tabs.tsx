"use client";

import { useRef } from "react";
import { cx } from "./ui";
import { useT } from "@/lib/i18n";
import { ErrorBoundary } from "@/components/ErrorBoundary";

export interface TabDef {
  id: string;
  label: React.ReactNode;
  badge?: React.ReactNode;
}

/** WAI-ARIA tabs with roving focus (arrow keys, Home, End). Panels are rendered by the caller
 * with id `tab-panel-{id}` and aria-labelledby `tab-{id}`. */
export function Tabs({ tabs, active, onChange, label }: { tabs: TabDef[]; active: string; onChange: (id: string) => void; label: string }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const move = (i: number) => {
    const tab = tabs[(i + tabs.length) % tabs.length];
    onChange(tab.id);
    refs.current[tab.id]?.focus();
  };
  return (
    <div role="tablist" aria-label={label} className="flex gap-1 overflow-x-auto border-b border-line">
      {tabs.map((tab, i) => {
        const selected = tab.id === active;
        return (
          <button
            key={tab.id}
            ref={(el) => {
              refs.current[tab.id] = el;
            }}
            id={`tab-${tab.id}`}
            role="tab"
            type="button"
            aria-selected={selected}
            aria-controls={`tab-panel-${tab.id}`}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(tab.id)}
            onKeyDown={(e) => {
              if (e.key === "ArrowRight") move(i + 1);
              else if (e.key === "ArrowLeft") move(i - 1);
              else if (e.key === "Home") move(0);
              else if (e.key === "End") move(tabs.length - 1);
              else return;
              e.preventDefault();
            }}
            className={cx(
              "-mb-px flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2.5 text-sm whitespace-nowrap transition-colors duration-150",
              selected ? "border-accent font-semibold text-ink" : "border-transparent text-ink-3 hover:text-ink",
            )}
          >
            {tab.label}
            {tab.badge}
          </button>
        );
      })}
    </div>
  );
}

export function TabPanel({ id, active, children }: { id: string; active: string; children: React.ReactNode }) {
  const t = useT();
  if (id !== active) return null;
  return (
    <div role="tabpanel" id={`tab-panel-${id}`} aria-labelledby={`tab-${id}`} tabIndex={0} className="pt-5 focus-visible:outline-offset-4">
      {/* a rendering error in one tab leaves the other tabs and the document viewer working */}
      <ErrorBoundary
        key={id}
        fallback={
          <div role="alert" className="rounded-[var(--radius-panel)] border border-line bg-surface p-5">
            <p className="font-medium">{t.app.errorTitle}</p>
            <p className="mt-1 text-sm text-ink-3">{t.app.errorBody}</p>
          </div>
        }
      >
        {children}
      </ErrorBoundary>
    </div>
  );
}
