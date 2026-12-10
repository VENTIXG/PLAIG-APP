"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, Empty, ErrorNote, Facts, Loading, Notice, Pill } from "@/components/ui";
import { api } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import type { IntegrityFlag, IntegrityReport, ReviewEntryOut } from "@/lib/types";

export function IntegrityTab({
  docId,
  report,
  loading,
  error,
  entries,
  activeId,
  onFocus,
  onNote,
}: {
  docId: string;
  report: IntegrityReport | null | undefined;
  loading: boolean;
  error: unknown;
  entries: ReviewEntryOut[];
  activeId: string | null;
  onFocus: (f: IntegrityFlag) => void;
  onNote: (f: IntegrityFlag) => void;
}) {
  const t = useT();
  const f = useFormat();
  const qc = useQueryClient();
  const run = useMutation({
    mutationFn: () => api<IntegrityReport>(`/documents/${docId}/integrity`, { method: "POST" }),
    onSuccess: (r) => qc.setQueryData(["integrity", docId], r),
  });
  const codes = t.integrity.codes as Record<string, string>;

  if (loading) return <Loading />;
  if (error) return <ErrorNote error={error} />;
  if (!report)
    return (
      <Empty
        title={t.integrity.notRun}
        action={
          <Button variant="primary" loading={run.isPending} onClick={() => run.mutate()}>
            {t.integrity.run}
          </Button>
        }
      >
        <p className="mb-3">{t.integrity.intro}</p>
        {run.isError && <ErrorNote error={run.error} />}
      </Empty>
    );

  return (
    <div className="flex flex-col gap-4">
      <Notice tone="neutral">{t.integrity.intro}</Notice>
      <div className="flex flex-wrap items-center gap-3 text-xs text-ink-3">
        <span>
          {t.integrity.inspector}: <span className="font-mono">{report.inspector_version}</span>
        </span>
        <span>{f.date(report.created_at)}</span>
        <Button size="sm" className="ml-auto" loading={run.isPending} onClick={() => run.mutate()}>
          {t.integrity.runAgain}
        </Button>
      </div>
      {run.isError && <ErrorNote error={run.error} />}
      {report.flags.length === 0 ? (
        <p className="text-sm text-ink-3">{t.integrity.none}</p>
      ) : (
        <ol className="flex flex-col gap-3">
          {report.flags.map((fl) => {
            const notes = entries.filter((e) => e.engine === "integrity" && e.target_ref === fl.id);
            return (
              <li key={fl.id} className={`rounded-[var(--radius-panel)] border bg-surface px-4 py-3 ${activeId === fl.id ? "border-accent" : "border-line"}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-semibold">{codes[fl.code] ?? fl.code}</h3>
                  <Pill tone={fl.severity === "review" ? "warn" : "neutral"}>{t.integrity.severity[fl.severity]}</Pill>
                  <span className="ml-auto text-xs text-ink-3">
                    {t.integrity.reviewStatus}: {notes.length ? fmt(t.integrity.notesCount, { n: notes.length }) : t.review.statuses.not_reviewed}
                  </span>
                </div>
                <p className="mt-1.5 text-sm text-ink-2">{fl.explanation}</p>
                <Facts
                  className="mt-3"
                  items={[
                    [t.integrity.type, <span key="c" className="font-mono text-xs">{fl.code}</span>],
                    [
                      t.integrity.location,
                      fl.start != null && fl.end != null ? fmt(t.viewer.characters, { start: f.int(fl.start), end: f.int(fl.end) }) : t.integrity.wholeFile,
                    ],
                    [t.integrity.count, f.int(fl.count)],
                    [t.integrity.evidence, <EvidenceList key="e" evidence={fl.evidence} />],
                  ]}
                />
                {fl.legitimate_explanations.length > 0 && (
                  <>
                    <p className="mt-3 text-xs font-medium text-ink-3">{t.integrity.legitimate}</p>
                    <ul className="mt-1 list-disc pl-5 text-sm text-ink-2">
                      {fl.legitimate_explanations.map((x, i) => (
                        <li key={i}>{x}</li>
                      ))}
                    </ul>
                  </>
                )}
                <div className="mt-3 flex flex-wrap gap-2">
                  {fl.start != null && (
                    <Button size="sm" variant="ghost" onClick={() => onFocus(fl)}>
                      {t.sim.showInDocument}
                    </Button>
                  )}
                  <Button size="sm" variant="ghost" onClick={() => onNote(fl)}>
                    {t.review.addNoteForPassage}
                  </Button>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

/** Evidence values are shown as plain text (never as HTML). Code points are shown as U+XXXX. */
function EvidenceList({ evidence }: { evidence: Record<string, unknown> }) {
  const entries = Object.entries(evidence ?? {});
  if (!entries.length) return <>—</>;
  return (
    <ul className="flex flex-col gap-0.5 text-xs">
      {entries.slice(0, 12).map(([k, v]) => (
        <li key={k} className="[overflow-wrap:anywhere]">
          <span className="text-ink-3">{k.replaceAll("_", " ")}:</span> <span className="font-mono">{typeof v === "string" ? v : JSON.stringify(v)}</span>
        </li>
      ))}
    </ul>
  );
}
