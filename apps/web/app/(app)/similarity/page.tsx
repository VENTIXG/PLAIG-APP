"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { DocumentPicker } from "@/components/DocumentPicker";
import { Button, Checkbox, ErrorNote, Facts, LinkButton, Loading, Notice, PageHeader, Panel, Pill } from "@/components/ui";
import { api } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { useCoverage, useRepositories } from "@/lib/queries";
import type { SimilarityRunOut } from "@/lib/types";

export default function SimilarityPage() {
  const t = useT();
  const f = useFormat();
  const repos = useRepositories();
  const coverage = useCoverage();
  const [doc, setDoc] = useState("");
  const [sel, setSel] = useState<Set<string> | null>(null);
  const [drafts, setDrafts] = useState(true);
  const active = repos.data?.items.filter((r) => r.status === "active") ?? [];
  const chosen = sel ?? new Set(active.map((r) => r.id));
  const run = useMutation({
    mutationFn: () =>
      api<SimilarityRunOut>(`/documents/${doc}/similarity`, {
        method: "POST",
        json: { search_repositories: chosen.size > 0, repository_ids: chosen.size ? [...chosen] : null, include_previous_drafts: drafts },
      }),
  });
  return (
    <>
      <PageHeader title={t.nav.similarity} intro={t.similarityPage.intro} />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,24rem)]">
        <Panel>
          <form
            className="flex flex-col gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              if (doc) run.mutate();
            }}
          >
            <DocumentPicker label={t.similarityPage.document} value={doc} onChange={(v) => (setDoc(v), run.reset())} />
            <fieldset>
              <legend className="mb-2 text-[0.8125rem] font-medium text-ink-2">{t.wizard.repositories}</legend>
              {repos.isPending ? (
                <Loading />
              ) : active.length === 0 ? (
                <p className="text-sm text-ink-3">{t.wizard.noRepositories}</p>
              ) : (
                <div className="flex flex-col gap-2">
                  {active.map((r) => (
                    <Checkbox
                      key={r.id}
                      label={r.name}
                      hint={fmt(t.coverageTab.indexed, { n: f.int(r.indexed_source_count) })}
                      checked={chosen.has(r.id)}
                      onChange={(e) => {
                        const n = new Set(chosen);
                        if (e.target.checked) n.add(r.id);
                        else n.delete(r.id);
                        setSel(n);
                      }}
                    />
                  ))}
                </div>
              )}
            </fieldset>
            <Checkbox label={t.similarityPage.drafts} checked={drafts} onChange={(e) => setDrafts(e.target.checked)} />
            {run.isError && <ErrorNote error={run.error} />}
            {run.isSuccess ? (
              <Notice tone="info" title={t.sim.running}>
                <LinkButton size="sm" className="mt-2" href={`/documents/${doc}#similarity`}>
                  {t.wizard.openReport}
                </LinkButton>
              </Notice>
            ) : (
              <div>
                <Button type="submit" variant="primary" disabled={!doc} loading={run.isPending}>
                  {t.sim.run}
                </Button>
              </div>
            )}
          </form>
        </Panel>
        <Panel title={t.similarityPage.coverageTitle}>
          {coverage.isPending ? (
            <Loading />
          ) : coverage.isError ? (
            <ErrorNote error={coverage.error} />
          ) : (
            <>
              <Facts
                items={[
                  [t.similarityPage.local, <Pill key="l" tone="ok">{t.status.available}</Pill>],
                  [t.similarityPage.urlFetch, <Pill key="u" tone={coverage.data.url_ingestion.enabled ? "ok" : "off"}>{coverage.data.url_ingestion.enabled ? t.status.available : t.status.unavailable}</Pill>],
                  ...coverage.data.providers.map(
                    (p) => [p.provider, <Pill key={p.provider} tone={p.available ? "ok" : "off"}>{p.available ? t.status.available : t.status.unavailable}</Pill>] as [string, React.ReactNode],
                  ),
                ]}
              />
              <p className="mt-3 text-xs text-ink-3">{coverage.data.statement}</p>
            </>
          )}
        </Panel>
      </div>
    </>
  );
}
