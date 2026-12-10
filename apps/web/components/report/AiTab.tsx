"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { Button, Empty, ErrorNote, Facts, Loading, Notice, Panel, Pill, Table, td, th } from "@/components/ui";
import { api } from "@/lib/api";
import { aiResultFinal, aiShowsNumbers } from "@/lib/aiWriting";
import { fmt, useFormat, useT } from "@/lib/i18n";
import type { AiModelInfo, AiSummary, AiWindow, AiWritingResultOut } from "@/lib/types";

export function aiHeadline(t: ReturnType<typeof useT>, r: AiWritingResultOut): string {
  const h = t.ai.headline;
  if (r.suppressed) return h.below_threshold;
  if (r.status === "available") {
    return (r.summary as AiSummary | null)?.document_indication === "ai_consistent_passages_found" ? h.available_found : h.available_none;
  }
  return (h as Record<string, string>)[r.status] ?? r.status;
}

export function windowLabel(t: ReturnType<typeof useT>, w: Pick<AiWindow, "label" | "excluded_reason">) {
  const m: Record<AiWindow["label"], string> = {
    ai_consistent: t.ai.catFlagged,
    inconclusive: t.ai.catInconclusive,
    not_flagged: t.ai.catNotFlagged,
    excluded: t.ai.catExcluded,
    not_reported: t.ai.catNotReported,
  };
  const base = m[w.label];
  return w.label === "excluded" && w.excluded_reason ? `${base} (${(t.ai.excludedReasons as Record<string, string>)[w.excluded_reason] ?? w.excluded_reason})` : base;
}

export function AiTab({
  docId,
  results,
  result,
  windows,
  windowsLoading,
  activeWindow,
  onFocusWindow,
  onNote,
}: {
  docId: string;
  results: AiWritingResultOut[];
  result: AiWritingResultOut | undefined;
  windows: AiWindow[];
  windowsLoading: boolean;
  activeWindow: AiWindow | null;
  onFocusWindow: (w: AiWindow) => void;
  onNote: (w: AiWindow) => void;
}) {
  const t = useT();
  const f = useFormat();
  const qc = useQueryClient();
  const run = useMutation({
    mutationFn: () => api<AiWritingResultOut>(`/documents/${docId}/ai-writing`, { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["ai-results", docId] }),
  });

  if (!result) {
    return (
      <Empty
        title={t.ai.notRun}
        action={
          <Button variant="primary" loading={run.isPending} onClick={() => run.mutate()}>
            {t.ai.request}
          </Button>
        }
      >
        {run.isError && <ErrorNote error={run.error} />}
      </Empty>
    );
  }

  const s = (result.summary ?? {}) as AiSummary;
  const models = (result.model ?? []) as unknown as AiModelInfo[];
  const numbers = aiShowsNumbers(result.status) && !result.suppressed;
  const flagged = windows.filter((w) => w.label === "ai_consistent");
  const final = aiResultFinal(result.status);

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-3">
        <Pill tone={!final ? "busy" : result.status === "available" ? "info" : result.status === "failed" ? "error" : "off"}>{aiHeadline(t, result)}</Pill>
        <span className="text-xs text-ink-3">{f.date(result.created_at)}</span>
        {results.length > 1 && <span className="text-xs text-ink-3">{fmt(t.ai.previousResults, { n: results.length - 1 })}</span>}
        <Button size="sm" className="ml-auto" disabled={!final} loading={run.isPending} onClick={() => run.mutate()}>
          {t.ai.requestAgain}
        </Button>
      </div>
      {run.isError && <ErrorNote error={run.error} />}
      {!final && <Loading label={t.ai.inProgress} />}

      {final && !numbers && (
        <Notice tone="neutral" title={aiHeadline(t, result)}>
          <p>{result.explanation ?? t.ai.noFigure}</p>
          {result.reason_code && (
            <p className="mt-1 text-xs text-ink-3">
              {t.ai.reasonCode}: <span className="font-mono">{result.reason_code}</span>
            </p>
          )}
          <p className="mt-2 text-xs text-ink-3">{t.ai.noZero}</p>
        </Notice>
      )}

      {numbers && (
        <>
          <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-[var(--radius-panel)] border border-line bg-line sm:grid-cols-4">
            {(
              [
                [t.ai.flaggedCoverage, f.share(s.ai_consistent_word_share, 1)],
                [t.ai.qualifying, f.int(result.qualifying_words)],
                [t.ai.analysed, f.int(result.analyzed_words)],
                [t.ai.analysedCoverage, f.share(s.analyzed_word_share_of_qualifying, 0)],
              ] as const
            ).map(([k, v]) => (
              <div key={k} className="bg-surface px-4 py-3">
                <dt className="text-xs text-ink-3">{k}</dt>
                <dd className="tabular mt-1 text-xl font-semibold">{v}</dd>
              </div>
            ))}
          </dl>
          {result.explanation && <p className="text-sm text-ink-2">{result.explanation}</p>}
          <Panel title={t.ai.categories} description={t.ai.rewritingUnsupported}>
            <Table caption={t.ai.categories}>
              <thead>
                <tr>
                  <th className={th}>{t.ai.category}</th>
                  <th className={`${th} text-right`}>{t.ai.shareOfAnalysed}</th>
                </tr>
              </thead>
              <tbody>
                {(
                  [
                    [t.ai.catFlagged, s.ai_consistent_word_share],
                    [t.ai.catInconclusive, s.inconclusive_word_share],
                    [t.ai.catNotFlagged, s.not_flagged_word_share],
                  ] as const
                ).map(([k, v]) => (
                  <tr key={k}>
                    <td className={td}>{k}</td>
                    <td className={`${td} tabular text-right`}>{f.share(v, 1)}</td>
                  </tr>
                ))}
                <tr>
                  <td className={td}>{t.ai.excluded}</td>
                  <td className={`${td} tabular text-right`}>
                    {f.int(s.windows_excluded)} / {f.int(s.windows_total)}
                  </td>
                </tr>
              </tbody>
            </Table>
          </Panel>
        </>
      )}

      {result.suppressed && (
        <Notice tone="neutral" title={t.ai.suppressedTitle}>
          {result.explanation}
        </Notice>
      )}

      {(result.status === "available" || result.status === "inconclusive") && !result.suppressed && (
        <Panel title={t.ai.passages}>
          {windowsLoading ? (
            <Loading />
          ) : flagged.length === 0 ? (
            <p className="text-sm text-ink-3">{t.ai.noFlagged}</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {flagged.map((w) => (
                <li key={w.seq}>
                  <button
                    type="button"
                    aria-pressed={activeWindow?.seq === w.seq}
                    onClick={() => onFocusWindow(w)}
                    className="tabular w-full rounded-[var(--radius-ctl)] border border-line px-3 py-2 text-left text-sm hover:bg-surface-2 aria-pressed:border-accent"
                  >
                    {fmt(t.viewer.characters, { start: f.int(w.start_offset), end: f.int(w.end_offset) })} · {fmt(t.sim.words, { n: f.int(w.word_count) })}
                    {w.probability != null && ` · ${t.ai.probability} ${f.share(w.probability, 2)}`}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      )}

      {activeWindow && (
        <Panel title={t.ai.windowDetails}>
          <Facts
            items={[
              [t.ai.position, fmt(t.viewer.characters, { start: f.int(activeWindow.start_offset), end: f.int(activeWindow.end_offset) })],
              [t.ai.category, windowLabel(t, activeWindow)],
              [t.sim.wordsCol, f.int(activeWindow.word_count)],
              ...(activeWindow.probability != null ? ([[t.ai.probability, f.share(activeWindow.probability, 2)]] as [string, string][]) : []),
              [t.ai.model, models.map((m) => `${m.name} ${m.version}`).join(", ") || "—"],
              [t.ai.language, f.language(activeWindow.language)],
            ]}
          />
          <p className="mt-3 text-xs text-ink-3">{t.ai.noReasoning}</p>
          <Button size="sm" className="mt-3" onClick={() => onNote(activeWindow)}>
            {t.review.addNoteForPassage}
          </Button>
        </Panel>
      )}

      <Panel title={t.ai.evaluationContext}>
        <Facts
          items={[
            [t.ai.model, models.length ? models.map((m) => `${m.name} ${m.version}`).join(", ") : t.modelTab.none],
            [t.ai.language, f.language(result.language)],
            [t.modelTab.engineVersion, <span key="e" className="font-mono">{result.engine_version}</span>],
          ]}
        />
        {models.length > 0 && (
          <Link href="/models" className="mt-2 inline-block text-sm">
            {t.ai.evaluationLink}
          </Link>
        )}
        {result.limitations.length > 0 && (
          <>
            <h3 className="mt-4 mb-1.5 text-sm font-semibold">{t.ai.limitations}</h3>
            <ul className="list-disc pl-5 text-sm text-ink-2">
              {result.limitations.map((l, i) => (
                <li key={i}>{l}</li>
              ))}
            </ul>
          </>
        )}
      </Panel>
    </div>
  );
}
