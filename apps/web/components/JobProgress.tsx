import { stageProgress } from "@/lib/format";
import type { Job } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";

const STAGES = ["VALIDATE", "EXTRACT", "STRUCTURE", "QUALIFY", "PERSIST"];

/** Shows pipeline stages exactly as reported by the server; nothing is interpolated. */
export function JobProgress({ job }: { job: Job | null }) {
  if (!job) return <p className="text-sm text-slate-500">No processing job.</p>;
  const pct = Math.round(stageProgress(job) * 100);
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between text-sm">
        <StatusBadge status={job.status} />
        <span className="text-slate-600">
          {job.progress.stages_completed} of {job.progress.stages_total} stages complete
          {job.progress.current_stage && job.status === "RUNNING" ? ` · now: ${job.progress.current_stage}` : ""}
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full bg-indigo-600 transition-all" style={{ width: `${pct}%` }} />
      </div>
      <ol className="flex flex-wrap gap-2 text-xs">
        {STAGES.map((s, i) => {
          const done = i < job.progress.stages_completed;
          const current = job.status === "RUNNING" && job.progress.current_stage === s;
          return (
            <li
              key={s}
              className={`rounded px-2 py-0.5 ring-1 ${
                done ? "bg-indigo-50 text-indigo-800 ring-indigo-200" : current ? "bg-sky-50 text-sky-800 ring-sky-200" : "text-slate-500 ring-slate-200"
              }`}
            >
              {s.toLowerCase()}
            </li>
          );
        })}
      </ol>
      {job.error && (
        <p className="text-sm text-red-700">
          <span className="font-mono">{job.error.code}</span>
          {job.error.message ? ` — ${job.error.message}` : ""}
        </p>
      )}
      {job.cancel_requested && job.status === "RUNNING" && <p className="text-sm text-amber-700">Cancellation requested.</p>}
    </div>
  );
}
