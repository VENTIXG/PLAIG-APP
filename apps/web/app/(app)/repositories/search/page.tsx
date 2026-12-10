"use client";

import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button, Empty, ErrorNote, Field, Input, Loading, PageHeader, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { qs, useRepositories } from "@/lib/queries";
import type { SearchOut } from "@/lib/types";

interface Hit {
  source_id: string;
  title: string;
  repository_id: string;
  rank: number;
  search_config: string | null;
  snippet: string | null;
  snippet_redacted: boolean;
}

export default function SourceSearchPage() {
  const t = useT();
  const f = useFormat();
  const repos = useRepositories();
  const [draft, setDraft] = useState({ q: "", mode: "keyword", language: "", repo: "" });
  const [params, setParams] = useState<typeof draft | null>(null);
  const res = useQuery({
    queryKey: ["source-search", params],
    enabled: !!params?.q.trim(),
    queryFn: () =>
      api<SearchOut>(`/search/sources${qs({ q: params!.q.trim(), mode: params!.mode, language: params!.language || undefined, repository_id: params!.repo || undefined, limit: 50 })}`),
  });
  const repoName = new Map((repos.data?.items ?? []).map((r) => [r.id, r.name]));
  const hits = (res.data?.items ?? []) as unknown as Hit[];
  return (
    <>
      <PageHeader title={t.repos.searchSources} intro={t.repos.searchIntro} />
      <form
        className="mb-5 grid items-end gap-3 sm:grid-cols-[minmax(0,1fr)_10rem_10rem_14rem_auto]"
        onSubmit={(e) => {
          e.preventDefault();
          setParams({ ...draft });
        }}
      >
        <Field label={t.app.search}>
          <Input type="search" value={draft.q} maxLength={300} onChange={(e) => setDraft({ ...draft, q: e.target.value })} />
        </Field>
        <Field label={t.repos.searchMode}>
          <Select value={draft.mode} onChange={(e) => setDraft({ ...draft, mode: e.target.value })}>
            <option value="keyword">{t.repos.keyword}</option>
            <option value="phrase">{t.repos.phrase}</option>
          </Select>
        </Field>
        <Field label={t.app.language}>
          <Select value={draft.language} onChange={(e) => setDraft({ ...draft, language: e.target.value })}>
            <option value="">{t.app.all}</option>
            <option value="el">{t.lang.el}</option>
            <option value="en">{t.lang.en}</option>
          </Select>
        </Field>
        <Field label={t.nav.repositories}>
          <Select value={draft.repo} onChange={(e) => setDraft({ ...draft, repo: e.target.value })}>
            <option value="">{t.app.all}</option>
            {repos.data?.items.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </Select>
        </Field>
        <Button type="submit" variant="primary" icon={<Search aria-hidden className="size-4" />} disabled={!draft.q.trim()}>
          {t.app.search}
        </Button>
      </form>
      {!params ? null : res.isPending ? (
        <Loading />
      ) : res.isError ? (
        <ErrorNote error={res.error} />
      ) : hits.length === 0 ? (
        <Empty title={t.viewer.noResults} />
      ) : (
        <>
          <p className="tabular mb-3 text-sm text-ink-3">{fmt(t.viewer.results, { n: f.int(res.data.total) })} · {t.repos.ranking}: <span className="font-mono">{res.data.ranking}</span></p>
          <ol className="flex flex-col gap-3">
            {hits.map((h) => (
              <li key={h.source_id} className="rounded-[var(--radius-panel)] border border-line bg-surface px-4 py-3">
                <p className="font-medium [overflow-wrap:anywhere]">{h.title}</p>
                <p className="text-xs text-ink-3">
                  <Link href={`/repositories/${h.repository_id}`}>{repoName.get(h.repository_id) ?? h.repository_id.slice(0, 8)}</Link>
                </p>
                {h.snippet_redacted ? (
                  <p className="mt-1.5 text-sm text-ink-3">{t.sim.redacted}</p>
                ) : h.snippet ? (
                  <p className="mt-1.5 text-sm whitespace-pre-wrap text-ink-2 [overflow-wrap:anywhere]">
                    {/* the server marks hits with [[ ]]; parts are rendered as text, never as HTML */}
                    {h.snippet.split(/\[\[|\]\]/).map((part, i) =>
                      i % 2 ? (
                        <mark key={i} className="hl hl-search">
                          {part}
                        </mark>
                      ) : (
                        <span key={i}>{part}</span>
                      ),
                    )}
                  </p>
                ) : null}
              </li>
            ))}
          </ol>
        </>
      )}
    </>
  );
}
