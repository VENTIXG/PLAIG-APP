"use client";

import { fmt, useT } from "@/lib/i18n";
import type { Job, JobOut } from "@/lib/types";
import { StatusPill } from "./ui";

/** Real job progress as reported by the server: completed stages over total stages. Never estimated. */
export function JobStages({ job, compact = false }: { job: JobOut | Job; compact?: boolean }) {
  const t = useT();
  const names = t.stages as Record<string, string>;
  const p = job.progress;
  const label = p.current_stage ? (names[p.current_stage] ?? p.current_stage) : null;
  return (
    <div className="mt-1.5 flex flex-col gap-1.5">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill status={job.status} />
        <span className="tabular text-xs text-ink-3">
          {fmt(t.stages.stageOf, { n: p.stages_completed, total: p.stages_total })}
          {label && !["COMPLETED", "FAILED", "CANCELLED", "PARTIAL"].includes(job.status) ? ` · ${label}` : ""}
          {job.attempts > 1 ? ` · ${fmt(t.stages.attempt, { n: job.attempts })}` : ""}
        </span>
      </div>
      <progress
        className="h-1.5 w-full max-w-md accent-[var(--accent)]"
        value={p.stages_completed}
        max={Math.max(p.stages_total, 1)}
        aria-label={fmt(t.stages.stageOf, { n: p.stages_completed, total: p.stages_total })}
      />
      {!compact && job.stages.length > 0 && (
        <ol className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-ink-3">
          {job.stages.map((s) => (
            <li key={`${s.seq}-${s.attempt}`}>
              {names[s.stage] ?? s.stage}: {(t.status as Record<string, string>)[s.status] ?? s.status}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
