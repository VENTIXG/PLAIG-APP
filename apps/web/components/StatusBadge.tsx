import { jobStatusLabel, statusTone } from "@/lib/format";
import type { JobStatus } from "@/lib/types";

const TONES = {
  neutral: "bg-slate-100 text-slate-700 ring-slate-200",
  busy: "bg-sky-50 text-sky-800 ring-sky-200",
  ok: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  warn: "bg-amber-50 text-amber-800 ring-amber-200",
  error: "bg-red-50 text-red-800 ring-red-200",
} as const;

export function StatusBadge({ status }: { status: JobStatus | null | undefined }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ${TONES[statusTone(status)]}`}>
      {jobStatusLabel(status)}
    </span>
  );
}
