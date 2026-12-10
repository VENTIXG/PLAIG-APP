"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { DocumentPicker } from "@/components/DocumentPicker";
import { Button, Checkbox, ErrorNote, LinkButton, Loading, Notice, PageHeader, Panel } from "@/components/ui";
import { api } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { useDocuments } from "@/lib/queries";
import type { SimilarityRunOut } from "@/lib/types";

export default function ComparePage() {
  const t = useT();
  const f = useFormat();
  const docs = useDocuments({ limit: 200 });
  const [target, setTarget] = useState("");
  const [others, setOthers] = useState<Set<string>>(new Set());
  const run = useMutation({
    mutationFn: () =>
      api<SimilarityRunOut>(`/documents/${target}/similarity`, {
        method: "POST",
        json: { search_repositories: false, compare_document_ids: [...others], include_previous_drafts: false },
      }),
  });
  const candidates = (docs.data?.items ?? []).filter((d) => d.id !== target && ["processed", "partial"].includes(d.version.processing_status));
  return (
    <>
      <PageHeader title={t.comparePage.title} intro={t.comparePage.intro} />
      <Panel className="max-w-3xl">
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (target && others.size) run.mutate();
          }}
        >
          <DocumentPicker
            label={t.comparePage.target}
            value={target}
            onChange={(v) => {
              setTarget(v);
              const n = new Set(others);
              n.delete(v);
              setOthers(n);
              run.reset();
            }}
          />
          <fieldset disabled={!target}>
            <legend className="mb-2 text-[0.8125rem] font-medium text-ink-2">
              {t.comparePage.against} <span className="tabular font-normal text-ink-3">({fmt(t.reports.selected, { n: others.size })})</span>
            </legend>
            {docs.isPending ? (
              <Loading />
            ) : candidates.length === 0 ? (
              <p className="text-sm text-ink-3">{t.wizard.noExisting}</p>
            ) : (
              <div className="flex max-h-80 flex-col gap-2 overflow-y-auto rounded-[var(--radius-ctl)] border border-line p-3">
                {candidates.map((d) => (
                  <Checkbox
                    key={d.id}
                    label={<span className="[overflow-wrap:anywhere]">{d.title}</span>}
                    hint={`${f.day(d.created_at)} · ${f.int(d.version.word_count)} ${t.app.words}`}
                    checked={others.has(d.id)}
                    onChange={(e) => {
                      const n = new Set(others);
                      if (e.target.checked) n.add(d.id);
                      else n.delete(d.id);
                      setOthers(n);
                    }}
                  />
                ))}
              </div>
            )}
          </fieldset>
          {run.isError && <ErrorNote error={run.error} />}
          {run.isSuccess ? (
            <Notice tone="info" title={t.comparePage.started}>
              <LinkButton size="sm" className="mt-2" href={`/documents/${target}#similarity`}>
                {t.wizard.openReport}
              </LinkButton>
            </Notice>
          ) : (
            <div>
              <Button type="submit" variant="primary" disabled={!target || !others.size} loading={run.isPending}>
                {t.comparePage.start}
              </Button>
            </div>
          )}
        </form>
      </Panel>
    </>
  );
}
