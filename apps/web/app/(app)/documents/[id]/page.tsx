"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileDown, RefreshCw, Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { JobStages } from "@/components/JobStages";
import { ConfirmDialog, Dialog, useToast } from "@/components/overlay";
import { AiTab, aiHeadline } from "@/components/report/AiTab";
import { DocumentViewer, type Selection } from "@/components/report/DocumentViewer";
import { IntegrityTab } from "@/components/report/IntegrityTab";
import { type NoteTarget, ReviewTab } from "@/components/report/ReviewTab";
import { SimilarityTab, srcKey } from "@/components/report/SimilarityTab";
import { TabPanel, Tabs } from "@/components/Tabs";
import { Button, Checkbox, ErrorNote, Facts, Field, Loading, Mono, Notice, Panel, Select, StatusPill, Table, td, th } from "@/components/ui";
import { api, ApiError, downloadFile } from "@/lib/api";
import { type Span, type SpanKind, toneFor, toUtf16Spans } from "@/lib/highlights";
import { fmt, useFormat, useI18n, useT } from "@/lib/i18n";
import {
  useAiResult,
  useAiResults,
  useBlocks,
  useCapabilities,
  useDocText,
  useDocument,
  useIntegrity,
  useModels,
  useReview,
  useSimilarityRuns,
  useSimMatches,
} from "@/lib/queries";
import type { AiModelInfo, AiWindow, IntegrityFlag, QualificationOut, SimCoverage, SimMatch, SimReport } from "@/lib/types";

const TAB_IDS = ["overview", "ai", "similarity", "translated", "integrity", "coverage", "model", "review"] as const;
type TabId = (typeof TAB_IDS)[number];

export default function DocumentReportPage() {
  const { id } = useParams<{ id: string }>();
  const t = useT();
  const f = useFormat();
  const router = useRouter();
  const doc = useDocument(id);
  const d = doc.data;
  const ready = !!d && ["processed", "partial"].includes(d.version.processing_status);

  const [tab, setTab] = useState<TabId>("overview");
  useEffect(() => {
    // the tab follows the URL fragment, including links such as #similarity followed from this page
    const sync = () => {
      const h = window.location.hash.slice(1) as TabId;
      if (TAB_IDS.includes(h)) setTab(h);
    };
    sync();
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const changeTab = (x: string) => {
    setTab(x as TabId);
    window.history.replaceState(null, "", `#${x}`);
  };

  const text = useDocText(id, ready);
  const blocks = useBlocks(id, ready);
  const runs = useSimilarityRuns(id, ready);
  const [runId, setRunId] = useState<string | null>(null);
  const run = runs.data?.items.find((r) => r.id === runId) ?? runs.data?.items[0];
  const matches = useSimMatches(run?.status === "COMPLETED" || run?.status === "PARTIAL" ? run.id : undefined);
  const ai = useAiResults(id, ready);
  const aiLatest = ai.data?.items[0];
  const aiOne = useAiResult(aiLatest?.id, !!aiLatest && ["available", "inconclusive"].includes(aiLatest.status));
  const integrity = useIntegrity(id, ready);
  const review = useReview(id);

  const [kinds, setKinds] = useState<Set<SpanKind>>(new Set(["similarity", "ai", "integrity"]));
  const [activeId, setActiveId] = useState<string | null>(null);
  const [compareId, setCompareId] = useState<string | null>(null);
  const [activeWindow, setActiveWindow] = useState<AiWindow | null>(null);
  const [activeFlag, setActiveFlag] = useState<string | null>(null);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [noteTarget, setNoteTarget] = useState<NoteTarget | null>(null);
  const [rerun, setRerun] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const report = run?.report as SimReport | null | undefined;
  const windows = useMemo(() => (aiOne.data?.windows ?? []) as AiWindow[], [aiOne.data]);
  const matchList = useMemo(() => matches.data?.items ?? [], [matches.data]);

  const serverSpans = useMemo(() => {
    const out: Span[] = [];
    const order = (report?.sources ?? []).map((s) => s.source_id);
    const excluded = new Set((report?.excluded_matches ?? []).map((e) => e.match_id));
    for (const m of matchList)
      out.push({
        id: `m:${m.id}`,
        kind: "similarity",
        start: m.document_offsets[0],
        end: m.document_offsets[1],
        tone: toneFor(order, srcKey(m)),
        excluded: excluded.has(m.id),
        label: m.source_title ?? undefined,
      });
    if (!aiOne.data?.suppressed)
      for (const w of windows) if (w.label === "ai_consistent") out.push({ id: `w:${w.seq}`, kind: "ai", start: w.start_offset, end: w.end_offset, label: t.ai.catFlagged });
    for (const fl of integrity.data?.flags ?? [])
      if (fl.start != null && fl.end != null) out.push({ id: `i:${fl.id}`, kind: "integrity", start: fl.start, end: fl.end, label: fl.code });
    return out;
  }, [matchList, report, windows, aiOne.data, integrity.data, t]);
  const spans = useMemo(() => (text.data ? toUtf16Spans(text.data.text, serverSpans) : []), [text.data, serverSpans]);
  const counts = useMemo(() => {
    const c: Partial<Record<SpanKind, number>> = {};
    for (const s of serverSpans) c[s.kind] = (c[s.kind] ?? 0) + 1;
    return c;
  }, [serverSpans]);

  function reveal(kind: SpanKind, id: string) {
    if (!kinds.has(kind)) setKinds(new Set([...kinds, kind]));
    setActiveId(id);
  }
  const focusMatch = (m: SimMatch) => reveal("similarity", `m:${m.id}`);
  const focusWindow = (w: AiWindow) => {
    setActiveWindow(w);
    reveal("ai", `w:${w.seq}`);
  };
  const focusFlag = (fl: IntegrityFlag) => {
    setActiveFlag(fl.id);
    reveal("integrity", `i:${fl.id}`);
  };

  function onActivate(list: Span[]) {
    const s = list[0];
    setActiveId(s.id);
    const [k, rid] = [s.id.slice(0, 1), s.id.slice(2)];
    if (k === "m") {
      changeTab("similarity");
      setCompareId(rid);
    } else if (k === "w") {
      const w = windows.find((x) => String(x.seq) === rid);
      if (w) setActiveWindow(w);
      changeTab("ai");
    } else if (k === "i") {
      setActiveFlag(rid);
      changeTab("integrity");
    }
  }

  if (doc.isPending) return <Loading />;
  if (doc.isError || !d) return <ErrorNote error={doc.error} onRetry={() => void doc.refetch()} />;
  const v = d.version;

  const tabs = [
    { id: "overview", label: t.report.tabs.overview },
    { id: "ai", label: t.report.tabs.ai },
    { id: "similarity", label: t.report.tabs.similarity },
    { id: "translated", label: t.report.tabs.translated },
    { id: "integrity", label: t.report.tabs.integrity },
    { id: "coverage", label: t.report.tabs.coverage },
    { id: "model", label: t.report.tabs.model },
    { id: "review", label: t.report.tabs.review },
  ];

  return (
    <>
      <header className="mb-5 flex flex-col gap-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h1 className="min-w-0 max-w-[60ch] text-[1.375rem] leading-tight font-semibold [overflow-wrap:anywhere]">{d.title}</h1>
          <div className="flex flex-wrap gap-2">
            <Button icon={<RefreshCw aria-hidden className="size-4" />} disabled={!ready} onClick={() => setRerun(true)}>
              {t.report.reanalyse}
            </Button>
            <Button variant="primary" icon={<FileDown aria-hidden className="size-4" />} disabled={!ready} onClick={() => setExportOpen(true)}>
              {t.report.export}
            </Button>
          </div>
        </div>
        <dl className="flex flex-wrap gap-x-6 gap-y-1.5 text-xs">
          {(
            [
              [t.report.documentId, <Mono key="id">{d.id}</Mono>],
              [t.report.submitted, f.date(d.created_at)],
              [t.report.processed, f.date(v.processed_at)],
              [t.report.language, f.language(v.language?.primary_language)],
              [t.report.words, f.int(v.word_count)],
              ...(v.page_count ? ([[t.report.pages, f.int(v.page_count)]] as [string, string][]) : []),
              [t.report.file, <span key="fn" className="[overflow-wrap:anywhere]">{`${v.original_filename} · ${v.detected_format.toUpperCase()} · ${f.bytes(v.size_bytes)}`}</span>],
              [t.app.status, <StatusPill key="st" status={v.processing_status} />],
            ] as [string, React.ReactNode][]
          ).map(([k, val]) => (
            <div key={k} className="flex min-w-0 items-center gap-1.5">
              <dt className="text-ink-3">{k}</dt>
              <dd className="tabular min-w-0 text-ink">{val}</dd>
            </div>
          ))}
        </dl>
      </header>

      {!ready && (
        <Panel className="mb-5">
          {v.processing_status === "failed" ? (
            <ErrorNote error={new ApiError(422, { code: d.job?.error?.code ?? "PROCESSING_FAILED", message: fmt(t.report.processingFailed, { reason: f.error(d.job?.error?.code) }) })} />
          ) : (
            <>
              <p className="text-sm text-ink-2">{t.report.notProcessed}</p>
              {d.job && <JobStages job={d.job} />}
            </>
          )}
        </Panel>
      )}

      {ready && (
        <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
          <section aria-label={t.viewer.title} className="flex max-h-[calc(100dvh-7rem)] flex-col overflow-hidden rounded-[var(--radius-panel)] border border-line bg-surface xl:sticky xl:top-20">
            {selection && (
              <div className="flex flex-wrap items-center gap-2 border-b border-line bg-accent-soft px-4 py-2 text-xs">
                <span className="tabular">{fmt(t.viewer.characters, { start: f.int(selection.start), end: f.int(selection.end) })}</span>
                <Button
                  size="sm"
                  onClick={() => {
                    setNoteTarget({ engine: null, target_ref: null, start: selection.start, end: selection.end, label: fmt(t.viewer.characters, { start: f.int(selection.start), end: f.int(selection.end) }) });
                    changeTab("review");
                  }}
                >
                  {t.review.addNoteForSelection}
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setSelection(null)}>
                  {t.app.close}
                </Button>
              </div>
            )}
            {text.isPending || blocks.isPending ? (
              <Loading className="p-5" />
            ) : text.isError ? (
              <ErrorNote className="m-4" error={text.error} />
            ) : (
              <DocumentViewer
                text={text.data.text}
                truncated={text.data.truncated}
                spans={spans}
                blocks={blocks.data ?? []}
                format={v.detected_format}
                language={v.language?.primary_language}
                activeId={activeId}
                onActivate={onActivate}
                onSelectText={setSelection}
                kinds={kinds}
                onKindsChange={setKinds}
                available={counts}
              />
            )}
          </section>

          <div className="min-w-0">
            <Tabs tabs={tabs} active={tab} onChange={changeTab} label={t.report.tabsLabel} />
            <div className="pt-5">
              <TabPanel id="overview" active={tab}>
                <OverviewTab
                  docId={id}
                  warnings={v.warnings}
                  simStatus={runs.isError ? "error" : run ? (report ? fmt(t.report.simSummary, { filtered: f.pct(report.filtered_similarity), raw: f.pct(report.raw_similarity) }) : ((t.status as Record<string, string>)[run.status] ?? run.status)) : t.report.notRequested}
                  aiStatus={ai.isError ? "error" : aiLatest ? aiHeadline(t, aiLatest) : t.report.notRequested}
                  integrityStatus={integrity.data ? fmt(t.report.integritySummary, { n: integrity.data.flag_count }) : t.report.notRequested}
                  onOpen={changeTab}
                />
              </TabPanel>
              <TabPanel id="ai" active={tab}>
                {ai.isPending ? (
                  <Loading />
                ) : ai.isError ? (
                  <ErrorNote error={ai.error} onRetry={() => void ai.refetch()} />
                ) : (
                  <AiTab
                    docId={id}
                    results={ai.data.items}
                    result={aiOne.data ?? aiLatest}
                    windows={windows}
                    windowsLoading={aiOne.isLoading}
                    activeWindow={activeWindow}
                    onFocusWindow={focusWindow}
                    onNote={(w) => {
                      setNoteTarget({ engine: "ai_writing", target_ref: String(w.seq), start: w.start_offset, end: w.end_offset, label: `${t.report.tabs.ai} · ${fmt(t.viewer.characters, { start: f.int(w.start_offset), end: f.int(w.end_offset) })}` });
                      changeTab("review");
                    }}
                  />
                )}
              </TabPanel>
              <TabPanel id="similarity" active={tab}>
                {runs.isPending ? (
                  <Loading />
                ) : runs.isError ? (
                  <ErrorNote error={runs.error} onRetry={() => void runs.refetch()} />
                ) : (
                  <>
                    {matches.isError && <ErrorNote className="mb-3" error={matches.error} onRetry={() => void matches.refetch()} />}
                    <SimilarityTab
                      docId={id}
                      runs={runs.data.items}
                      run={run}
                      onRunChange={setRunId}
                      matches={matchList}
                      matchesLoading={matches.isLoading}
                      text={text.data?.text ?? ""}
                      onFocusMatch={focusMatch}
                      compareId={compareId}
                      onCompare={setCompareId}
                    />
                  </>
                )}
              </TabPanel>
              <TabPanel id="translated" active={tab}>
                <TranslatedTab />
              </TabPanel>
              <TabPanel id="integrity" active={tab}>
                <IntegrityTab
                  docId={id}
                  report={integrity.data}
                  loading={integrity.isPending}
                  error={integrity.error}
                  entries={review.data?.entries ?? []}
                  activeId={activeFlag}
                  onFocus={focusFlag}
                  onNote={(fl) => {
                    setNoteTarget({
                      engine: "integrity",
                      target_ref: fl.id,
                      start: fl.start,
                      end: fl.end,
                      label: `${t.report.tabs.integrity} · ${(t.integrity.codes as Record<string, string>)[fl.code] ?? fl.code}`,
                    });
                    changeTab("review");
                  }}
                />
              </TabPanel>
              <TabPanel id="coverage" active={tab}>
                <CoverageTab docId={id} coverage={run?.coverage as SimCoverage | undefined} />
              </TabPanel>
              <TabPanel id="model" active={tab}>
                <ModelTab aiModels={((aiLatest?.model ?? []) as unknown as AiModelInfo[])} aiEngine={aiLatest?.engine_version} simEngine={run?.engine_version} integrityEngine={integrity.data?.inspector_version} />
              </TabPanel>
              <TabPanel id="review" active={tab}>
                <ReviewTab
                  docId={id}
                  title={d.title}
                  review={review.data}
                  loading={review.isPending}
                  error={review.error}
                  target={noteTarget}
                  onClearTarget={() => setNoteTarget(null)}
                  onFocusEntry={(e) => {
                    if (e.start_offset == null || e.end_offset == null) return;
                    setSelection({ start: e.start_offset, end: e.end_offset });
                    if (e.engine === "integrity" && e.target_ref) reveal("integrity", `i:${e.target_ref}`);
                    else if (e.engine === "ai_writing" && e.target_ref) reveal("ai", `w:${e.target_ref}`);
                  }}
                />
              </TabPanel>
            </div>
          </div>
        </div>
      )}

      <div className="mt-8 flex flex-wrap gap-2 border-t border-line pt-5">
        <Button icon={<Download aria-hidden className="size-4" />} onClick={() => void downloadFile(`/documents/${id}/original`, v.original_filename)}>
          {t.report.downloadOriginal}
        </Button>
        <Button variant="ghost" className="text-danger" icon={<Trash2 aria-hidden className="size-4" />} onClick={() => setConfirmDelete(true)}>
          {t.report.deleteDocument}
        </Button>
      </div>

      <RerunDialog open={rerun} docId={id} onClose={() => setRerun(false)} />
      <ExportDialog open={exportOpen} docId={id} title={d.title} onClose={() => setExportOpen(false)} />
      <DeleteDialog open={confirmDelete} docId={id} title={d.title} onClose={() => setConfirmDelete(false)} onDone={() => router.push("/documents")} />
    </>
  );
}

function OverviewTab({
  docId,
  warnings,
  simStatus,
  aiStatus,
  integrityStatus,
  onOpen,
}: {
  docId: string;
  warnings: { code: string; message: string }[];
  simStatus: string;
  aiStatus: string;
  integrityStatus: string;
  onOpen: (tab: string) => void;
}) {
  const t = useT();
  const caps = useCapabilities();
  const tr = caps.data?.find((c) => c.code.startsWith("TRANSLATED"));
  const rows: [string, string, string][] = [
    ["similarity", t.report.tabs.similarity, simStatus],
    ["ai", t.report.tabs.ai, aiStatus],
    ["translated", t.report.tabs.translated, tr?.available ? t.status.available : t.translated.unavailable],
    ["integrity", t.report.tabs.integrity, integrityStatus],
  ];
  return (
    <div className="flex flex-col gap-4" data-doc={docId}>
      <Notice tone="info">{t.report.separateNote}</Notice>
      <Table caption={t.report.tabs.overview}>
        <thead>
          <tr>
            <th className={th}>{t.report.engine}</th>
            <th className={th}>{t.report.result}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([id, name, status]) => (
            <tr key={id}>
              <td className={td}>
                <button type="button" className="font-medium text-accent-text hover:underline" onClick={() => onOpen(id)}>
                  {name}
                </button>
              </td>
              <td className={`${td} tabular`}>{status}</td>
            </tr>
          ))}
        </tbody>
      </Table>
      {warnings.length > 0 && (
        <Panel title={t.report.warnings}>
          <ul className="flex flex-col gap-1 text-sm">
            {warnings.map((w, i) => (
              <li key={i}>
                <span className="font-mono text-xs text-ink-3">{w.code}</span> {w.message}
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}

function TranslatedTab() {
  const t = useT();
  const caps = useCapabilities();
  const tr = caps.data?.find((c) => c.code.startsWith("TRANSLATED"));
  return (
    <div className="flex flex-col gap-3">
      <Notice tone="neutral" title={t.translated.title}>
        <p>{t.translated.unavailable}</p>
        <p className="mt-1">{t.translated.noPercent}</p>
      </Notice>
      {tr && (
        <Facts
          items={[
            [t.translated.code, <Mono key="c">{tr.code}</Mono>],
            [t.translated.reason, tr.detail || "—"],
          ]}
        />
      )}
    </div>
  );
}

function CoverageTab({ docId, coverage }: { docId: string; coverage: SimCoverage | undefined }) {
  const t = useT();
  const f = useFormat();
  const q = useQuery({ queryKey: ["qualification", docId], queryFn: () => api<QualificationOut>(`/documents/${docId}/qualification`) });
  const reasons = t.coverageTab.reasons as Record<string, string>;
  return (
    <div className="flex flex-col gap-5">
      <Panel title={t.coverageTab.qualification}>
        {q.isPending ? (
          <Loading />
        ) : q.isError ? (
          <ErrorNote error={q.error} />
        ) : (
          <>
            <Facts
              items={[
                [t.coverageTab.qualifying, f.int(q.data.qualifying_word_count)],
                [t.coverageTab.total, f.int(q.data.total_word_count)],
                [t.coverageTab.excludedWords, f.int(q.data.excluded_word_count)],
                [t.coverageTab.languageProfile, f.language(q.data.primary_language)],
                [t.coverageTab.eligible, q.data.eligible ? t.app.yes : t.app.no],
                [t.coverageTab.policy, <Mono key="p">{q.data.policy_version}</Mono>],
              ]}
            />
            {Object.keys(q.data.exclusion_summary).length > 0 && (
              <>
                <h3 className="mt-4 mb-1.5 text-sm font-semibold">{t.coverageTab.exclusionReasons}</h3>
                <ul className="text-sm">
                  {Object.entries(q.data.exclusion_summary).map(([k, n]) => (
                    <li key={k} className="flex justify-between gap-4 border-b border-line py-1">
                      <span>{reasons[k] ?? k.replaceAll("_", " ")}</span>
                      <span className="tabular">{f.int(n)}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}
            {q.data.note && <p className="mt-3 text-xs text-ink-3">{q.data.note}</p>}
          </>
        )}
      </Panel>
      <Panel title={t.coverageTab.repositories}>
        {!coverage ? (
          <p className="text-sm text-ink-3">{t.sim.noRun}</p>
        ) : (
          <>
            {coverage.repositories?.length ? (
              <ul className="flex flex-col gap-1 text-sm">
                {coverage.repositories.map((r) => (
                  <li key={r.repository_id} className="flex flex-wrap justify-between gap-2 border-b border-line py-1">
                    <span className="[overflow-wrap:anywhere]">
                      {r.name} <span className="text-xs text-ink-3">({(t.repos.types as Record<string, string>)[r.type] ?? r.type})</span>
                    </span>
                    <span className="tabular text-ink-3">{fmt(t.coverageTab.indexedOf, { n: f.int(r.indexed_sources), total: f.int(r.sources) })}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-ink-3">{t.app.none}</p>
            )}
            {coverage.optional_stages && Object.keys(coverage.optional_stages).length > 0 && (
              <>
                <h3 className="mt-4 mb-1.5 text-sm font-semibold">{t.coverageTab.optional}</h3>
                <ul className="flex flex-col gap-1 text-sm">
                  {Object.entries(coverage.optional_stages).map(([k, st]) => {
                    const s = st as { status?: string; code?: string; reason?: string };
                    return (
                      <li key={k}>
                        <span className="font-medium">{(t.stages as Record<string, string>)[k] ?? k}</span>: {s.code ?? s.status ?? "—"}
                        {s.reason && <span className="block text-xs text-ink-3">{s.reason}</span>}
                      </li>
                    );
                  })}
                </ul>
              </>
            )}
            {coverage.statement && (
              <p className="mt-3 text-xs text-ink-3">
                {t.coverageTab.statement}: {coverage.statement}
              </p>
            )}
          </>
        )}
      </Panel>
    </div>
  );
}

function ModelTab({ aiModels, aiEngine, simEngine, integrityEngine }: { aiModels: AiModelInfo[]; aiEngine?: string; simEngine?: string; integrityEngine?: string }) {
  const t = useT();
  const f = useFormat();
  const registry = useModels();
  return (
    <div className="flex flex-col gap-5">
      <Panel title={t.report.tabs.ai}>
        {aiModels.length === 0 ? (
          <p className="text-sm text-ink-3">{t.modelTab.none}</p>
        ) : (
          aiModels.map((m) => {
            const reg = registry.data?.find((r) => r.name === m.name && r.version === m.version);
            return (
              <Facts
                key={`${m.name}${m.version}`}
                className="mb-3"
                items={[
                  [t.models.name, m.name],
                  [t.models.version, m.version],
                  [t.models.languages, m.languages.map((l) => f.language(l)).join(", ")],
                  [t.models.status, reg ? <StatusPill key="s" status={reg.status} /> : "—"],
                  [t.models.validatedAt, f.date(reg?.validated_at)],
                  [t.models.evaluation, reg ? <a key="l" href={`/models/${reg.id}`}>{t.ai.evaluationLink}</a> : "—"],
                ]}
              />
            );
          })
        )}
        {aiEngine && (
          <p className="text-xs text-ink-3">
            {t.modelTab.engineVersion}: <Mono>{aiEngine}</Mono>
          </p>
        )}
      </Panel>
      <Panel title={t.modelTab.otherEngines}>
        <Facts
          items={[
            [t.report.tabs.similarity, simEngine ? <Mono key="s">{simEngine}</Mono> : t.report.notRequested],
            [t.report.tabs.integrity, integrityEngine ? <Mono key="i">{integrityEngine}</Mono> : t.report.notRequested],
          ]}
        />
        <p className="mt-3 text-xs text-ink-3">{t.modelTab.noModelNote}</p>
      </Panel>
    </div>
  );
}

function RerunDialog({ open, docId, onClose }: { open: boolean; docId: string; onClose: () => void }) {
  const t = useT();
  const qc = useQueryClient();
  const toast = useToast();
  const caps = useCapabilities();
  const ok = (pred: (c: { code: string; category: string }) => boolean) => !!caps.data?.find(pred)?.available;
  const avail = {
    similarity: ok((c) => c.code.startsWith("SIMILARITY")),
    ai: ok((c) => c.category === "ai_writing"),
    integrity: ok((c) => c.category === "integrity"),
  };
  const [sel, setSel] = useState({ similarity: true, ai: false, integrity: false });
  const go = useMutation({
    mutationFn: async () => {
      const jobs: Promise<unknown>[] = [];
      if (sel.similarity && avail.similarity) jobs.push(api(`/documents/${docId}/similarity`, { method: "POST", json: {} }));
      if (sel.ai) jobs.push(api(`/documents/${docId}/ai-writing`, { method: "POST" }));
      if (sel.integrity && avail.integrity) jobs.push(api(`/documents/${docId}/integrity`, { method: "POST" }));
      const res = await Promise.allSettled(jobs);
      const failed = res.find((r) => r.status === "rejected") as PromiseRejectedResult | undefined;
      if (failed) throw failed.reason;
    },
    onSettled: () => {
      for (const k of ["sim-runs", "ai-results", "integrity"]) void qc.invalidateQueries({ queryKey: [k, docId] });
    },
    onSuccess: () => {
      toast(t.wizard.done);
      onClose();
    },
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t.report.reanalyse}
      footer={
        <>
          <Button onClick={onClose}>{t.app.cancel}</Button>
          <Button variant="primary" loading={go.isPending} disabled={!sel.similarity && !sel.ai && !sel.integrity} onClick={() => go.mutate()}>
            {t.report.request}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <p className="text-ink-3">{t.report.rerunIntro}</p>
        <Checkbox label={t.wizard.simOption} disabled={!avail.similarity} checked={sel.similarity && avail.similarity} onChange={(e) => setSel({ ...sel, similarity: e.target.checked })} />
        <Checkbox
          label={t.wizard.aiOption}
          hint={avail.ai ? undefined : t.report.aiRerunUnavailable}
          checked={sel.ai}
          onChange={(e) => setSel({ ...sel, ai: e.target.checked })}
        />
        <Checkbox label={t.wizard.integrityOption} disabled={!avail.integrity} checked={sel.integrity && avail.integrity} onChange={(e) => setSel({ ...sel, integrity: e.target.checked })} />
        {go.isError && <ErrorNote error={go.error} />}
      </div>
    </Dialog>
  );
}

function ExportDialog({ open, docId, title, onClose }: { open: boolean; docId: string; title: string; onClose: () => void }) {
  const t = useT();
  const { lang } = useI18n();
  const [format, setFormat] = useState<"pdf" | "csv" | "json">("pdf");
  const [notes, setNotes] = useState(false);
  const [pdfLang, setPdfLang] = useState<string>(lang);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t.report.export}
      footer={
        <>
          <Button onClick={onClose}>{t.app.cancel}</Button>
          <Button
            variant="primary"
            loading={busy}
            icon={<Download aria-hidden className="size-4" />}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                await downloadFile(`/documents/${docId}/export?format=${format}&include_review=${notes}&language=${pdfLang}`, `${title}.${format}`);
                onClose();
              } catch (e) {
                setError(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            {t.app.download}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-[0.8125rem] font-medium text-ink-2">{t.report.exportFormat}</legend>
          {(
            [
              ["pdf", t.report.exportPdf, t.report.exportPdfHint],
              ["csv", t.report.exportCsv, t.report.exportCsvHint],
              ["json", t.report.exportJson, t.report.exportJsonHint],
            ] as const
          ).map(([k, label, hint]) => (
            <label key={k} className="flex items-start gap-2.5">
              <input type="radio" name="export-format" className="mt-1" checked={format === k} onChange={() => setFormat(k)} />
              <span>
                {label}
                <span className="block text-xs text-ink-3">{hint}</span>
              </span>
            </label>
          ))}
        </fieldset>
        {format === "pdf" && (
          <Field label={t.report.exportLanguageLabel}>
            <Select value={pdfLang} onChange={(e) => setPdfLang(e.target.value)}>
              <option value="en">English</option>
              <option value="el">Ελληνικά</option>
            </Select>
          </Field>
        )}
        <Checkbox label={t.report.includeNotes} hint={t.report.includeNotesHint} checked={notes} onChange={(e) => setNotes(e.target.checked)} />
        <p className="text-xs text-ink-3">{t.report.exportNote}</p>
        {error != null && <ErrorNote error={error} />}
      </div>
    </Dialog>
  );
}

function DeleteDialog({ open, docId, title, onClose, onDone }: { open: boolean; docId: string; title: string; onClose: () => void; onDone: () => void }) {
  const t = useT();
  const qc = useQueryClient();
  const toast = useToast();
  const del = useMutation({
    mutationFn: () => api(`/documents/${docId}`, { method: "DELETE" }),
    onSuccess: () => {
      toast(t.history.deleted);
      void qc.invalidateQueries({ queryKey: ["documents"] });
      onDone();
    },
  });
  return (
    <ConfirmDialog
      open={open}
      danger
      busy={del.isPending}
      title={t.history.deleteConfirmTitle}
      body={
        <>
          {fmt(t.history.deleteConfirmBody, { title })}
          {del.isError && <ErrorNote className="mt-3" error={del.error} />}
        </>
      }
      confirmLabel={t.app.delete}
      onClose={onClose}
      onConfirm={() => del.mutate()}
    />
  );
}

