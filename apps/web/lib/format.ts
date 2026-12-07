import type { Job, JobStatus } from "./types";

export const TERMINAL_STATUSES: ReadonlySet<JobStatus> = new Set(["COMPLETED", "PARTIAL", "FAILED", "CANCELLED"]);

export function isTerminal(status: JobStatus | undefined | null): boolean {
  return !!status && TERMINAL_STATUSES.has(status);
}

/** Progress derived only from completed pipeline stages reported by the server. */
export function stageProgress(job: Pick<Job, "progress"> | null | undefined): number {
  if (!job || job.progress.stages_total <= 0) return 0;
  const f = job.progress.stages_completed / job.progress.stages_total;
  return Math.max(0, Math.min(1, f));
}

export function formatBytes(n: number): string {
  if (!Number.isFinite(n) || n < 0) return "—";
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB"];
  let v = n / 1024;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`;
}

const LANGUAGE_NAMES: Record<string, string> = {
  el: "Greek",
  en: "English",
  "el-Latn": "Greeklish (Greek in Latin script)",
  und: "Undetermined",
};

export function languageName(code: string | null | undefined): string {
  if (!code) return "—";
  return LANGUAGE_NAMES[code] ?? code;
}

const STATUS_LABELS: Record<JobStatus, string> = {
  QUEUED: "Queued",
  RUNNING: "Processing",
  COMPLETED: "Processed",
  PARTIAL: "Partially processed",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
};

export function jobStatusLabel(status: JobStatus | undefined | null): string {
  return status ? STATUS_LABELS[status] ?? status : "No job";
}

export function statusTone(status: JobStatus | undefined | null): "neutral" | "busy" | "ok" | "warn" | "error" {
  switch (status) {
    case "COMPLETED":
      return "ok";
    case "PARTIAL":
      return "warn";
    case "FAILED":
      return "error";
    case "QUEUED":
    case "RUNNING":
      return "busy";
    default:
      return "neutral";
  }
}

/** Human-readable text for error codes returned by the API; unknown codes are shown verbatim. */
const ERROR_MESSAGES: Record<string, string> = {
  INVALID_CREDENTIALS: "Email or password is incorrect.",
  LOGIN_RATE_LIMITED: "Too many failed sign-in attempts. Please wait and try again.",
  SESSION_EXPIRED: "Your session has expired. Please sign in again.",
  AUTHENTICATION_REQUIRED: "Please sign in.",
  CSRF_FAILED: "Your session security token is missing or stale. Reload the page and try again.",
  FILE_TOO_LARGE: "The file exceeds the maximum upload size.",
  EMPTY_FILE: "The file is empty.",
  UNSUPPORTED_FORMAT: "This file type is not supported. Upload PDF, DOCX, TXT or RTF.",
  EXTENSION_MISMATCH: "The file's contents do not match its extension.",
  MIME_MISMATCH: "The file's contents do not match its declared type.",
  INVALID_FILE_SIGNATURE: "The file's contents could not be recognised as a supported document.",
  PASSWORD_PROTECTED: "The document is password-protected and cannot be processed.",
  DUPLICATE_DOCUMENT: "An identical document has already been uploaded.",
  NETWORK_ERROR: "The server could not be reached.",
};

export function errorMessage(code: string, fallback?: string): string {
  return ERROR_MESSAGES[code] ?? fallback ?? code;
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString();
}
