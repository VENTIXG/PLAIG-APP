// Mirrors apps/api/ag_api/schemas.py (the API contract). Keep in sync with docs/API.md.

export type Uuid = string;

export interface ErrorBody {
  code: string;
  message: string;
  details: Record<string, unknown>;
  request_id: string | null;
}

export interface Membership {
  institution_id: Uuid;
  institution_name: string;
  institution_slug: string;
  role: string;
  status: string;
}

export interface User {
  id: Uuid;
  email: string;
  display_name: string;
  is_active: boolean;
  is_platform_admin: boolean;
  preferred_language: string;
  created_at: string;
  last_login_at: string | null;
}

export interface Me {
  user: User;
  memberships: Membership[];
}

export interface LoginResponse extends Me {
  csrf_token: string;
  session_expires_at: string;
}

export type JobStatus = "QUEUED" | "RUNNING" | "COMPLETED" | "PARTIAL" | "FAILED" | "CANCELLED";

export interface JobProgress {
  stages_completed: number;
  stages_total: number;
  fraction: number;
  current_stage: string | null;
}

export interface JobStage {
  seq: number;
  stage: string;
  status: string;
  attempt: number;
  started_at: string | null;
  finished_at: string | null;
}

export interface Job {
  id: Uuid;
  job_type: string;
  document_version_id: Uuid;
  status: JobStatus;
  progress: JobProgress;
  attempts: number;
  max_attempts: number;
  manual_retries: number;
  cancel_requested: boolean;
  error: { code: string; message: string | null; retryable: boolean | null } | null;
  queued_at: string;
  started_at: string | null;
  finished_at: string | null;
  stages: JobStage[];
}

export interface ExtractionWarning {
  code: string;
  message: string;
  page: number | null;
  detail: Record<string, unknown>;
}

export interface LanguageProfile {
  primary_language: string;
  confidence: number;
  is_mixed: boolean;
  insufficient_text: boolean;
  distribution: Record<string, number>;
  script: string;
  method: string;
}

export interface Version {
  id: Uuid;
  version_number: number;
  original_filename: string;
  detected_format: string;
  detected_mime: string;
  declared_mime: string | null;
  size_bytes: number;
  sha256: string;
  processing_status: string;
  extraction_status: string | null;
  extractor: string | null;
  page_count: number | null;
  word_count: number | null;
  char_count: number | null;
  language: LanguageProfile | null;
  warnings: ExtractionWarning[];
  processed_at: string | null;
  created_at: string;
}

export interface DocumentSummary {
  id: Uuid;
  institution_id: Uuid;
  classroom_id: Uuid | null;
  owner_user_id: Uuid | null;
  title: string;
  source_type: "upload" | "paste";
  duplicate_of_document_id: Uuid | null;
  created_at: string;
  version: Version;
  job: Job | null;
}

export interface DocumentList {
  items: DocumentSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface TextSlice {
  document_id: Uuid;
  version_id: Uuid;
  offset: number;
  length: number;
  total_chars: number;
  text: string;
  text_sha256: string;
  layer: "raw_extracted";
}

export interface Qualification {
  status: string;
  eligible: boolean;
  policy_version: string;
  qualifying_word_count: number;
  total_word_count: number;
  excluded_word_count: number;
  primary_language: string;
  exclusion_summary: Record<string, number>;
  note: string;
}

export interface EngineStatus {
  engine: string;
  code: string;
  available: boolean;
  reason: string;
}

export interface Analyses {
  engines: EngineStatus[];
  runs: {
    id: Uuid;
    engine: string;
    status: string;
    status_reason: string | null;
    engine_version: string | null;
    result_summary: Record<string, unknown> | null;
    created_at: string;
  }[];
}

export interface Capability {
  code: string;
  available: boolean;
  category: string;
  detail: string;
}

// ---------------------------------------------------------------- AI-writing (Phase 3)

export type AiResultStatus =
  | "queued"
  | "running"
  | "available"
  | "inconclusive"
  | "unsupported_language"
  | "text_too_short"
  | "insufficient_data"
  | "model_unavailable"
  | "failed"
  | "cancelled";

export interface AiWindow {
  seq: number;
  start_offset: number;
  end_offset: number;
  word_count: number;
  language: string;
  probability: number | null;
  label: "ai_consistent" | "inconclusive" | "not_flagged" | "excluded";
  excluded_reason: string | null;
  text: string | null;
}

export interface AiWritingResult {
  id: Uuid;
  document_version_id: Uuid;
  job_id: Uuid | null;
  analysis_run_id: Uuid | null;
  status: AiResultStatus;
  reason_code: string | null;
  engine_version: string;
  language: string | null;
  qualifying_words: number | null;
  analyzed_words: number | null;
  model: { name: string; version: string; languages: string[] }[] | null;
  summary: {
    windows_analyzed: number;
    windows_excluded: number;
    ai_consistent_windows: number;
    ai_consistent_word_share: number;
    inconclusive_word_share: number;
    not_flagged_word_share: number;
    document_indication: "ai_consistent_passages_found" | "no_ai_consistent_passages" | null;
  } | null;
  explanation: string | null;
  limitations: string[];
  error_code: string | null;
  created_at: string;
  completed_at: string | null;
  windows: AiWindow[] | null;
}
