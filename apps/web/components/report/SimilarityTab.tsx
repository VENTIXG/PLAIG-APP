"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, ChevronDown, ChevronRight, ExternalLink, RotateCcw } from "lucide-react";
import { Fragment, useMemo, useState } from "react";
import { Dialog, useToast } from "@/components/overlay";
import { Button, Checkbox, cx, Empty, ErrorNote, Facts, Field, Input, Loading, Notice, Panel, Pill, StatusPill, Table, td, th } from "@/components/ui";
import { api, safeExternalUrl } from "@/lib/api";
import { toneFor } from "@/lib/highlights";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { useCoverage, useRepositories, useRevisions } from "@/lib/queries";
import type { ExclusionFilters, SimCoverage, SimilarityRunOut, SimMatch, SimReport } from "@/lib/types";

export const srcKey = (m: Pick<SimMatch, "source_id" | "compared_version_id">) => m.source_id ?? m.compared_version_id ?? "";

export function SimilarityTab({
  docId,
  runs,
  run,
  onRunChange,
  matches,
  matchesLoading,
  text,
  onFocusMatch,
  compareId,
  onCompare,
}: {
  docId: string;
  runs: SimilarityRunOut[];
  run: SimilarityRunOut | undefined;
  onRunChange: (id: string) => void;
  matches: SimMatch[];
  matchesLoading: boolean;
  text: string;
  onFocusMatch: (m: SimMatch) => void;
  compareId: string | null;
  onCompare: (id: string | null) => void;
}) {
  const t = useT();
  const f = useFormat();
  const qc = useQueryClient();
  const toast = useToast();
  const coverage = useCoverage();
  const repos = useRepositories();
  const revisions = useRevisions(run?.completed_at ? run.id : undefined);
  const [open, setOpen] = useState<Set<string>>(new Set());

  const start = useMutation({
    mutationFn: () => api<SimilarityRunOut>(`/documents/${docId}/similarity`, { method: "POST", json: {} }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["sim-runs", docId] }),
  });
  const revise = useMutation({
    mutationFn: ({ filters, reason }: { filters: ExclusionFilters; reason: string }) =>
      api(`/similarity/runs/${run!.id}/revisions`, { method: "POST", json: { filters, reason } }),
    onSuccess: async () => {
      await Promise.all([qc.invalidateQueries({ queryKey: ["sim-runs", docId] }), qc.invalidateQueries({ queryKey: ["sim-revs", run!.id] })]);
      toast(t.exclusions.recalculated);
    },
  });

  const report = run?.report as SimReport | undefined | null;
  const byId = useMemo(() => new Map(matches.map((m) => [m.id, m])), [matches]);
  const excluded = useMemo(() => new Map((report?.excluded_matches ?? []).map((e) => [e.match_id, e.reasons])), [report]);
  const sourceOrder = useMemo(() => (report?.sources ?? []).map((s) => s.source_id), [report]);
  const meta = useMemo(() => {
    const out = new Map<string, SimMatch>();
    for (const m of matches) if (!out.has(srcKey(m))) out.set(srcKey(m), m);
    return out;
  }, [matches]);
  const repoName = useMemo(() => new Map((repos.data?.items ?? []).map((r) => [r.id, r.name])), [repos.data]);

  if (!runs.length) {
    return (
      <Empty
        title={t.sim.noRun}
        action={
          <Button variant="primary" loading={start.isPending} onClick={() => start.mutate()}>
            {t.sim.run}
          </Button>
        }
      >
        {start.isError && <ErrorNote error={start.error} />}
      </Empty>
    );
  }
  if (!run) return null;

  const busy = run.status === "QUEUED" || run.status === "RUNNING";
  const cov = run.coverage as SimCoverage;
  const filters = report?.filters;
  const unavailable = (coverage.data?.providers ?? []).filter((p) => !p.available);
  const revs = revisions.data ?? [];
  const original = revs[0];
  const compare = compareId ? byId.get(compareId) : undefined;

  // excluded sources are not part of the filtered report; keep them visible so they can be included again
  const hiddenExcluded = (filters?.excluded_source_ids ?? []).filter((id) => !report?.sources.some((s) => s.source_id === id));
  const apply = (patch: Partial<ExclusionFilters>, reason: string) => filters && revise.mutate({ filters: { ...filters, ...patch }, reason });
  const toggleIn = (list: string[], id: string) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-3">
        {runs.length > 1 && (
          <label className="flex items-center gap-2 text-sm">
            <span className="text-ink-3">{t.sim.runLabel}</span>
            <select className="h-8 rounded border border-line-strong bg-surface px-2 text-sm" value={run.id} onChange={(e) => onRunChange(e.target.value)}>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {f.date(r.created_at)} · {(t.status as Record<string, string>)[r.status] ?? r.status}
                </option>
              ))}
            </select>
          </label>
        )}
        <StatusPill status={run.status} />
        {run.revision != null && <span className="text-xs text-ink-3">{fmt(t.sim.revision, { n: run.revision })}</span>}
        <span className="text-xs text-ink-3">
          {t.modelTab.engineVersion}: <span className="font-mono">{run.engine_version}</span>
        </span>
        <Button size="sm" className="ml-auto" loading={start.isPending} disabled={busy} onClick={() => start.mutate()}>
          {t.sim.runAgain}
        </Button>
      </div>
      {start.isError && <ErrorNote error={start.error} />}
      {run.stale && <Notice tone="warn">{t.sim.stale}</Notice>}
      {busy && <Loading label={t.sim.running} />}
      {run.status === "FAILED" && <ErrorNote error={{ code: run.error_code ?? "SIMILARITY_FAILED", message: f.error(run.error_code) }} />}

      {report && (
        <>
          <section aria-labelledby="sim-figures">
            <h3 id="sim-figures" className="sr-only">
              {t.sim.title}
            </h3>
            <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-[var(--radius-panel)] border border-line bg-line sm:grid-cols-4 xl:grid-cols-2 2xl:grid-cols-4">
              {(
                [
                  [t.sim.filtered, f.pct(report.filtered_similarity), t.sim.filteredNote],
                  [t.sim.raw, f.pct(report.raw_similarity), t.sim.rawNote],
                  [t.sim.unique, f.int(report.union_matched_word_count), fmt(t.sim.ofEligible, { n: f.int(report.eligible_word_count) })],
                  [t.sim.sources, f.int(report.sources.length), fmt(t.sim.matchCount, { n: f.int(report.counted_match_count) })],
                ] as const
              ).map(([k, v, note]) => (
                <div key={k} className="bg-surface px-4 py-3">
                  <dt className="text-xs text-ink-3">{k}</dt>
                  <dd className="tabular mt-1 text-xl font-semibold">{v}</dd>
                  <dd className="mt-0.5 text-xs text-ink-3">{note}</dd>
                </div>
              ))}
            </dl>
            {original && run.revision != null && run.revision > 1 && (
              <p className="tabular mt-2 text-xs text-ink-3">
                {t.exclusions.original}: {f.pct(original.filtered_similarity)} → {t.exclusions.current}: {f.pct(report.filtered_similarity)}
              </p>
            )}
          </section>

          <Panel title={t.sim.coverage} bodyClassName="text-sm">
            <Facts
              items={[
                [t.sim.eligible, `${f.int(report.eligible_word_count)} / ${f.int(report.document_word_count)}`],
                [
                  t.sim.repositoryTypes,
                  cov.repositories?.length
                    ? cov.repositories.map((r) => `${r.name} (${(t.repos.types as Record<string, string>)[r.type] ?? r.type}, ${fmt(t.coverageTab.indexed, { n: f.int(r.indexed_sources) })})`).join(" · ")
                    : t.app.none,
                ],
                [t.sim.documentsCompared, f.int(cov.documents_compared ?? 0)],
                [t.sim.unavailableProviders, unavailable.length ? unavailable.map((p) => p.provider).join(", ") : t.app.none],
              ]}
            />
            {cov.statement && <p className="mt-3 text-xs text-ink-3">{cov.statement}</p>}
          </Panel>

          <Panel title={t.sim.groups} description={t.sim.groupsNote}>
            <Table caption={t.sim.groups}>
              <thead>
                <tr>
                  <th className={th}>{t.sim.group}</th>
                  <th className={`${th} text-right`}>{t.sim.wordsCol}</th>
                </tr>
              </thead>
              <tbody>
                {(["1", "2", "3", "4", "5"] as const).map((g) => (
                  <tr key={g}>
                    <td className={td}>
                      <span className="tabular mr-2 text-ink-3">{g}</span>
                      {t.sim.groupNames[g]}
                    </td>
                    <td className={`${td} tabular text-right`}>{f.int(report.group_word_counts?.[g] ?? 0)}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </Panel>

          <Panel title={t.sim.sourceList} description={t.sim.originalNote}>
            {report.sources.length === 0 ? (
              <p className="text-sm text-ink-3">{hiddenExcluded.length ? t.sim.allExcluded : t.sim.noSources}</p>
            ) : matchesLoading ? (
              <Loading />
            ) : (
              <Table caption={t.sim.sourceList}>
                <thead>
                  <tr>
                    <th className={th}>#</th>
                    <th className={th}>{t.sim.source}</th>
                    <th className={`${th} text-right`}>{t.sim.wordsCol}</th>
                    <th className={`${th} text-right`}>{t.sim.percentCol}</th>
                    <th className={th}>
                      <span className="sr-only">{t.app.actions}</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {report.sources.map((s, i) => {
                    const m = meta.get(s.source_id);
                    const sourceMatches = matches.filter((x) => srcKey(x) === s.source_id);
                    const isOpen = open.has(s.source_id);
                    const isExcluded = filters?.excluded_source_ids.includes(s.source_id);
                    const tone = toneFor(sourceOrder, s.source_id);
                    return (
                      <Fragment key={s.source_id}>
                        <tr className={cx(isExcluded && "text-ink-3")}>
                          <td className={`${td} tabular`}>
                            <span className="flex items-center gap-2">
                              <span aria-hidden className="inline-block size-3 rounded-sm" style={{ background: `var(--hl-${tone})` }} />
                              {i + 1}
                            </span>
                          </td>
                          <td className={`${td} max-w-[22rem]`}>
                            <button
                              type="button"
                              aria-expanded={isOpen}
                              className="flex items-start gap-1 text-left font-medium [overflow-wrap:anywhere] hover:underline"
                              onClick={() =>
                                setOpen((o) => {
                                  const n = new Set(o);
                                  if (n.has(s.source_id)) n.delete(s.source_id);
                                  else n.add(s.source_id);
                                  return n;
                                })
                              }
                            >
                              {isOpen ? <ChevronDown aria-hidden className="mt-0.5 size-4 shrink-0" /> : <ChevronRight aria-hidden className="mt-0.5 size-4 shrink-0" />}
                              {m?.source_title || (m?.target_type === "document" ? t.sim.submission : t.sim.untitled)}
                            </button>
                            <span className="ml-5 block text-xs text-ink-3">
                              {m?.target_type === "document"
                                ? t.sim.submission
                                : [(t.repos.types as Record<string, string>)[m?.repository_type ?? ""] ?? m?.repository_type, s.repository_id && repoName.get(s.repository_id)].filter(Boolean).join(" · ")}
                              {isExcluded && ` · ${t.sim.excludedLabel}`}
                            </span>
                          </td>
                          <td className={`${td} tabular text-right`}>{f.int(s.matched_words)}</td>
                          <td className={`${td} tabular text-right`}>{f.pct(s.matched_percent)}</td>
                          <td className={`${td} text-right whitespace-nowrap`}>
                            {sourceMatches[0] && (
                              <Button size="sm" variant="ghost" icon={<ArrowLeftRight aria-hidden className="size-4" />} onClick={() => onCompare(sourceMatches[0].id)}>
                                {t.sim.compare}
                              </Button>
                            )}
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={revise.isPending || !filters}
                              onClick={() => apply({ excluded_source_ids: toggleIn(filters!.excluded_source_ids, s.source_id) }, isExcluded ? "include_source" : "exclude_source")}
                            >
                              {isExcluded ? t.sim.includeSource : t.sim.excludeSource}
                            </Button>
                          </td>
                        </tr>
                        {isOpen && (
                          <tr>
                            <td colSpan={5} className="border-b border-line bg-surface-2 px-3 py-2">
                              <MatchTable
                                matches={sourceMatches}
                                excluded={excluded}
                                filters={filters}
                                busy={revise.isPending}
                                onCompare={onCompare}
                                onFocus={onFocusMatch}
                                onToggle={(id, ex) => filters && apply({ excluded_match_ids: toggleIn(filters.excluded_match_ids, id) }, ex ? "include_match" : "exclude_match")}
                              />
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </Table>
            )}
          </Panel>

          {filters && hiddenExcluded.length > 0 && (
            <Panel title={t.exclusions.sources} description={t.exclusions.intro}>
              <ul className="flex flex-col divide-y divide-line text-sm">
                {hiddenExcluded.map((id) => (
                  <li key={id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <span className="text-ink-3 [overflow-wrap:anywhere]">
                      {meta.get(id)?.source_title || (meta.get(id)?.target_type === "document" ? t.sim.submission : t.sim.untitled)} · {t.sim.excludedLabel}
                    </span>
                    <Button size="sm" variant="ghost" disabled={revise.isPending} onClick={() => apply({ excluded_source_ids: toggleIn(filters.excluded_source_ids, id) }, "include_source")}>
                      {t.sim.includeSource}
                    </Button>
                  </li>
                ))}
              </ul>
            </Panel>
          )}

          {filters && (
            <ExclusionsPanel
              filters={filters}
              repoNames={repoName}
              sourceTitle={(id) => meta.get(id)?.source_title ?? id.slice(0, 8)}
              busy={revise.isPending}
              error={revise.error}
              revisions={revs}
              current={run.revision ?? null}
              onApply={(fl, reason) => revise.mutate({ filters: fl, reason })}
            />
          )}
        </>
      )}

      {compare && report && (
        <CompareDialog
          match={compare}
          matches={matches}
          report={report}
          text={text}
          excluded={excluded.has(compare.id)}
          sourceExcluded={!!filters?.excluded_source_ids.includes(srcKey(compare))}
          busy={revise.isPending}
          onClose={() => onCompare(null)}
          onNavigate={(id) => onCompare(id)}
          onFocus={onFocusMatch}
          onToggleMatch={() => filters && apply({ excluded_match_ids: toggleIn(filters.excluded_match_ids, compare.id) }, excluded.has(compare.id) ? "include_match" : "exclude_match")}
          onToggleSource={() =>
            filters && apply({ excluded_source_ids: toggleIn(filters.excluded_source_ids, srcKey(compare)) }, filters.excluded_source_ids.includes(srcKey(compare)) ? "include_source" : "exclude_source")
          }
        />
      )}
    </div>
  );
}

function MatchTable({
  matches,
  excluded,
  filters,
  busy,
  onCompare,
  onFocus,
  onToggle,
}: {
  matches: SimMatch[];
  excluded: Map<string, string[]>;
  filters: ExclusionFilters | undefined;
  busy: boolean;
  onCompare: (id: string) => void;
  onFocus: (m: SimMatch) => void;
  onToggle: (id: string, isExcluded: boolean) => void;
}) {
  const t = useT();
  const f = useFormat();
  const reasons = t.exclusions.reasons as Record<string, string>;
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">{t.sim.matches}</caption>
      <thead>
        <tr>
          <th className={th}>{t.sim.position}</th>
          <th className={th}>{t.sim.matchMethod}</th>
          <th className={`${th} text-right`}>{t.sim.wordsCol}</th>
          <th className={th}>{t.sim.group}</th>
          <th className={th}>
            <span className="sr-only">{t.app.actions}</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {matches.map((m) => {
          const ex = excluded.get(m.id);
          const manual = !!filters?.excluded_match_ids.includes(m.id);
          return (
            <tr key={m.id} className={cx(ex && "text-ink-3")}>
              <td className={`${td} tabular`}>
                <button type="button" className="hover:underline" onClick={() => onFocus(m)}>
                  {f.int(m.document_offsets[0])}–{f.int(m.document_offsets[1])}
                </button>
              </td>
              <td className={td}>
                <Pill tone={m.kind === "exact" ? "info" : "neutral"}>{m.kind === "exact" ? t.sim.exact : t.sim.approximate}</Pill>
                {ex && <span className="ml-2 text-xs">{ex.map((r) => reasons[r] ?? r).join(", ")}</span>}
              </td>
              <td className={`${td} tabular text-right`}>{f.int(m.matched_words)}</td>
              <td className={td}>{t.sim.groupNames[String(m.match_group) as "1"]}</td>
              <td className={`${td} text-right whitespace-nowrap`}>
                <Button size="sm" variant="ghost" onClick={() => onCompare(m.id)}>
                  {t.sim.compare}
                </Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => onToggle(m.id, manual)}>
                  {manual ? t.sim.includeMatch : t.sim.excludeMatch}
                </Button>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function ExclusionsPanel({
  filters,
  repoNames,
  sourceTitle,
  busy,
  error,
  revisions,
  current,
  onApply,
}: {
  filters: ExclusionFilters;
  repoNames: Map<string, string>;
  sourceTitle: (id: string) => string;
  busy: boolean;
  error: unknown;
  revisions: { revision: number; reason: string; filters: Record<string, unknown>; filtered_similarity: number | null; raw_similarity: number | null; created_at: string }[];
  current: number | null;
  onApply: (f: ExclusionFilters, reason: string) => void;
}) {
  const t = useT();
  const f = useFormat();
  const [draft, setDraft] = useState<ExclusionFilters>(filters);
  const [base, setBase] = useState(filters);
  if (base !== filters) {
    setBase(filters);
    setDraft(filters);
  }
  const dirty = JSON.stringify(draft) !== JSON.stringify(filters);
  const set = <K extends keyof ExclusionFilters>(k: K, v: ExclusionFilters[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const num = (v: string) => Math.max(0, Number(v) || 0);
  const reasonLabel = (r: string) => (t.exclusions.revisionReasons as Record<string, string>)[r] ?? r;
  const original = revisions[0];

  return (
    <Panel title={t.exclusions.title} description={t.exclusions.intro}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          onApply(draft, "filters");
        }}
      >
        <div className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
          <Checkbox label={t.exclusions.bibliography} checked={draft.exclude_bibliography} onChange={(e) => set("exclude_bibliography", e.target.checked)} />
          <Checkbox label={t.exclusions.quotes} checked={draft.exclude_quoted} onChange={(e) => set("exclude_quoted", e.target.checked)} />
          <Checkbox label={t.exclusions.cited} checked={draft.exclude_cited} onChange={(e) => set("exclude_cited", e.target.checked)} />
          <Checkbox label={t.exclusions.templates} checked={draft.exclude_templates} onChange={(e) => set("exclude_templates", e.target.checked)} />
          <Checkbox label={t.exclusions.teacherMaterial} checked={draft.exclude_teacher_material} onChange={(e) => set("exclude_teacher_material", e.target.checked)} />
          <Checkbox label={t.exclusions.drafts} checked={draft.exclude_previous_drafts} onChange={(e) => set("exclude_previous_drafts", e.target.checked)} />
          <Checkbox label={t.exclusions.approximate} checked={draft.include_approximate} onChange={(e) => set("include_approximate", e.target.checked)} />
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label={t.exclusions.minMatch}>
            <Input type="number" min={0} value={draft.min_match_words} onChange={(e) => set("min_match_words", num(e.target.value))} />
          </Field>
          <Field label={t.exclusions.minSourceWords}>
            <Input type="number" min={0} value={draft.min_source_words} onChange={(e) => set("min_source_words", num(e.target.value))} />
          </Field>
          <Field label={t.exclusions.minSourcePercent}>
            <Input type="number" min={0} max={100} step={0.5} value={draft.min_source_percent} onChange={(e) => set("min_source_percent", Math.min(100, num(e.target.value)))} />
          </Field>
        </div>
        {(draft.excluded_repository_ids.length > 0 || repoNames.size > 0) && (
          <fieldset>
            <legend className="mb-1.5 text-[0.8125rem] font-medium text-ink-2">{t.exclusions.repositories}</legend>
            <div className="flex flex-col gap-1.5">
              {[...new Set([...repoNames.keys(), ...draft.excluded_repository_ids])].map((id) => (
                <Checkbox
                  key={id}
                  label={repoNames.get(id) ?? id.slice(0, 8)}
                  checked={draft.excluded_repository_ids.includes(id)}
                  onChange={(e) =>
                    set("excluded_repository_ids", e.target.checked ? [...draft.excluded_repository_ids, id] : draft.excluded_repository_ids.filter((x) => x !== id))
                  }
                />
              ))}
            </div>
          </fieldset>
        )}
        {draft.excluded_source_ids.length > 0 && (
          <div>
            <p className="mb-1 text-[0.8125rem] font-medium text-ink-2">{t.exclusions.sources}</p>
            <ul className="flex flex-wrap gap-2">
              {draft.excluded_source_ids.map((id) => (
                <li key={id}>
                  <Button size="sm" onClick={() => set("excluded_source_ids", draft.excluded_source_ids.filter((x) => x !== id))}>
                    {sourceTitle(id)} ✕<span className="sr-only">{t.sim.includeSource}</span>
                  </Button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {draft.excluded_match_ids.length > 0 && (
          <p className="text-sm text-ink-2">
            {t.exclusions.matchesExcluded}: <span className="tabular">{f.int(draft.excluded_match_ids.length)}</span>{" "}
            <Button size="sm" variant="quiet" onClick={() => set("excluded_match_ids", [])}>
              {t.exclusions.clearMatches}
            </Button>
          </p>
        )}
        {error != null && <ErrorNote error={error} />}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="primary" loading={busy} disabled={!dirty}>
            {busy ? t.exclusions.applying : t.exclusions.apply}
          </Button>
          <Button disabled={!dirty || busy} onClick={() => setDraft(filters)}>
            {t.exclusions.discard}
          </Button>
          {original && current != null && current > 1 && (
            <Button icon={<RotateCcw aria-hidden className="size-4" />} disabled={busy} onClick={() => onApply(original.filters as unknown as ExclusionFilters, "reset")}>
              {t.exclusions.reset}
            </Button>
          )}
        </div>
      </form>
      {revisions.length > 0 && (
        <div className="mt-6">
          <h3 className="mb-2 text-sm font-semibold">{t.exclusions.history}</h3>
          <Table caption={t.exclusions.history}>
            <thead>
              <tr>
                <th className={th}>#</th>
                <th className={th}>{t.exclusions.reason}</th>
                <th className={th}>{t.app.created}</th>
                <th className={`${th} text-right`}>{t.sim.filtered}</th>
                <th className={th}>
                  <span className="sr-only">{t.app.actions}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {[...revisions].reverse().map((r) => (
                <tr key={r.revision}>
                  <td className={`${td} tabular`}>{r.revision}</td>
                  <td className={td}>{reasonLabel(r.reason)}</td>
                  <td className={`${td} tabular whitespace-nowrap`}>{f.date(r.created_at)}</td>
                  <td className={`${td} tabular text-right`}>{f.pct(r.filtered_similarity)}</td>
                  <td className={`${td} text-right`}>
                    {r.revision === current ? (
                      <Pill tone="ok">{t.exclusions.active}</Pill>
                    ) : (
                      <Button size="sm" variant="ghost" disabled={busy} onClick={() => onApply(r.filters as unknown as ExclusionFilters, "restore")}>
                        {t.exclusions.restore}
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      )}
    </Panel>
  );
}

function CompareDialog({
  match,
  matches,
  report,
  text,
  excluded,
  sourceExcluded,
  busy,
  onClose,
  onNavigate,
  onFocus,
  onToggleMatch,
  onToggleSource,
}: {
  match: SimMatch;
  matches: SimMatch[];
  report: SimReport;
  text: string;
  excluded: boolean;
  sourceExcluded: boolean;
  busy: boolean;
  onClose: () => void;
  onNavigate: (id: string) => void;
  onFocus: (m: SimMatch) => void;
  onToggleMatch: () => void;
  onToggleSource: () => void;
}) {
  const t = useT();
  const f = useFormat();
  const sameSource = matches.filter((m) => srcKey(m) === srcKey(match));
  const idx = sameSource.findIndex((m) => m.id === match.id);
  const url = safeExternalUrl(match.source_url);
  const cluster = report.clusters.find(
    (c) => match.document_token_interval[0] < c.token_end && c.token_start < match.document_token_interval[1],
  );
  const others = cluster ? [cluster.primary, ...cluster.alternates].filter((r) => r && r.source_id !== srcKey(match)) : [];
  const titleOf = (sid: string) => matches.find((m) => srcKey(m) === sid)?.source_title ?? t.sim.untitled;
  // context is taken from the stored text by code-point offsets (same convention as the server)
  const cps = Array.from(text);
  const [a, b] = match.document_offsets;
  const ctx = 160;
  const before = cps.slice(Math.max(0, a - ctx), a).join("");
  const passage = match.document_passage ?? cps.slice(a, b).join("");
  const after = cps.slice(b, b + ctx).join("");

  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={
        <span className="[overflow-wrap:anywhere]">
          {t.sim.compareTitle}: {match.source_title || (match.target_type === "document" ? t.sim.submission : t.sim.untitled)}
        </span>
      }
      footer={
        <>
          <Button size="sm" disabled={idx <= 0} onClick={() => onNavigate(sameSource[idx - 1].id)}>
            {t.app.previous}
          </Button>
          <span className="tabular self-center text-xs text-ink-3">
            {idx + 1} / {sameSource.length}
          </span>
          <Button size="sm" disabled={idx >= sameSource.length - 1} onClick={() => onNavigate(sameSource[idx + 1].id)}>
            {t.app.next}
          </Button>
          <span className="flex-1" />
          <Button size="sm" disabled={busy} onClick={onToggleMatch}>
            {excluded ? t.sim.includeMatch : t.sim.excludeMatch}
          </Button>
          <Button size="sm" disabled={busy} onClick={onToggleSource}>
            {sourceExcluded ? t.sim.includeSource : t.sim.excludeSource}
          </Button>
          <Button
            size="sm"
            variant="primary"
            onClick={() => {
              onFocus(match);
              onClose();
            }}
          >
            {t.sim.showInDocument}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 md:grid-cols-2">
        <section>
          <h3 className="mb-1.5 text-xs font-medium text-ink-3">{t.sim.documentPassage}</h3>
          <p className="rounded-[var(--radius-ctl)] border border-line bg-surface-2 p-3 leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
            <span className="text-ink-3">…{before}</span>
            <mark className="hl" style={{ background: `var(--hl-${toneFor(report.sources.map((s) => s.source_id), srcKey(match))})` }}>
              {passage}
            </mark>
            <span className="text-ink-3">{after}…</span>
          </p>
        </section>
        <section>
          <h3 className="mb-1.5 text-xs font-medium text-ink-3">{t.sim.sourcePassage}</h3>
          {match.source_passage_redacted || match.source_passage == null ? (
            <Notice tone="neutral">{t.sim.redacted}</Notice>
          ) : (
            <p className="rounded-[var(--radius-ctl)] border border-line bg-surface-2 p-3 leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">
              <mark className="hl" style={{ background: "var(--hl-8)" }}>
                {match.source_passage}
              </mark>
            </p>
          )}
        </section>
      </div>
      <Facts
        className="mt-4"
        items={[
          [t.sim.sourceType, match.target_type === "document" ? t.sim.submission : ((t.repos.types as Record<string, string>)[match.repository_type ?? ""] ?? match.repository_type ?? "—")],
          ...(match.source_author ? ([[t.sim.author, match.source_author]] as [string, string][]) : []),
          [t.sim.matchMethod, match.kind === "exact" ? t.sim.exact : t.sim.approximate],
          [t.sim.verification, (t.sim.verifications as Record<string, string>)[match.verification] ?? match.verification],
          [t.sim.wordsCol, f.int(match.matched_words)],
          [t.sim.group, t.sim.groupNames[String(match.match_group) as "1"]],
          [t.sim.quote, (t.sim.quoteStatus as Record<string, string>)[match.quote_status] ?? match.quote_status],
          [t.sim.citation, (t.sim.citationStatus as Record<string, string>)[match.citation_status] ?? match.citation_status],
          [t.sim.position, `${f.int(a)}–${f.int(b)}`],
          ...(url
            ? ([
                [
                  t.sim.link,
                  <a key="u" href={url} target="_blank" rel="noopener noreferrer nofollow" className="inline-flex items-center gap-1 [overflow-wrap:anywhere]">
                    {url}
                    <ExternalLink aria-hidden className="size-3.5 shrink-0" />
                    <span className="sr-only">({t.sim.externalWarning})</span>
                  </a>,
                ],
              ] as [string, React.ReactNode][])
            : []),
        ]}
      />
      {others.length > 0 && (
        <div className="mt-4">
          <h3 className="mb-1.5 text-xs font-medium text-ink-3">{t.sim.alternates}</h3>
          <ul className="flex flex-col gap-1">
            {others.map((o) => {
              const first = matches.find((m) => srcKey(m) === o!.source_id && m.document_token_interval[0] < cluster!.token_end && cluster!.token_start < m.document_token_interval[1]);
              return (
                <li key={o!.source_id} className="flex flex-wrap items-center gap-2">
                  <span className="[overflow-wrap:anywhere]">{titleOf(o!.source_id)}</span>
                  <span className="tabular text-xs text-ink-3">{fmt(t.sim.words, { n: f.int(o!.matched_words) })}</span>
                  {first && (
                    <Button size="sm" variant="quiet" onClick={() => onNavigate(first.id)}>
                      {t.sim.compare}
                    </Button>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      <p className="mt-4 text-xs text-ink-3">{t.sim.originalNote}</p>
    </Dialog>
  );
}
