// API types. Response models are GENERATED from the backend OpenAPI document (lib/api-schema.ts);
// endpoints that return free-form dictionaries are typed here by hand against
// packages/core/ag_core/services (similarity.match_out, integrity.inspection_out, scoring.compute_report).
export type * from "./api-schema";
import type { AiWindowOut, AiWritingResultOut, JobOut } from "./api-schema";

export type Uuid = string;
export type JobStatus = "QUEUED" | "RUNNING" | "COMPLETED" | "PARTIAL" | "FAILED" | "CANCELLED";
export type Job = JobOut & { status: JobStatus };
export type AiResultStatus = AiWritingResultOut["status"];
export type AiWindow = AiWindowOut;
export type AiWritingResult = AiWritingResultOut;

export interface AiSummary {
  windows_total?: number;
  windows_analyzed?: number;
  windows_excluded?: number;
  ai_consistent_windows?: number;
  ai_consistent_word_share?: number;
  inconclusive_word_share?: number;
  not_flagged_word_share?: number;
  analyzed_word_share_of_qualifying?: number | null;
  document_indication?: "ai_consistent_passages_found" | "no_ai_consistent_passages" | "below_reporting_threshold" | null;
  suppressed?: boolean;
  suppress_below_percent?: number | null;
}

export interface AiModelInfo {
  name: string;
  version: string;
  sha256?: string;
  languages: string[];
  thresholds?: { ai: number; low: number };
}

/** similarity.match_out */
export interface SimMatch {
  id: Uuid;
  kind: "exact" | "approximate";
  matched_words: number;
  score: number | null;
  document_offsets: [number, number];
  document_token_interval: [number, number];
  source_offsets: [number, number];
  source_token_interval: [number, number];
  source_role: string;
  match_group: 1 | 2 | 3 | 4 | 5;
  quote_status: string;
  citation_status: string;
  citation_association: string;
  verification: string;
  methodology: string;
  target_type: "source" | "document";
  source_id?: Uuid;
  compared_document_id?: Uuid | null;
  compared_version_id?: Uuid;
  source_title: string | null;
  source_url: string | null;
  source_kind: string | null;
  source_author: string | null;
  repository_id: Uuid | null;
  repository_type: string | null;
  document_passage?: string | null;
  source_passage?: string | null;
  source_passage_redacted?: boolean;
}

export interface SimSourceRank {
  source_id: string;
  repository_id: string | null;
  matched_words: number;
  exact_words: number;
  match_ids: string[];
}

/** scoring.compute_report */
export interface SimReport {
  scoring_version: string;
  status: string;
  document_word_count: number;
  eligible_word_count: number;
  region_excluded_word_count: number;
  exact_matched_word_count: number;
  approximate_matched_word_count: number;
  union_matched_word_count: number;
  raw_matched_word_count: number;
  raw_similarity: number | null;
  filtered_similarity: number | null;
  counted_match_count: number;
  excluded_matches: { match_id: string; reasons: string[] }[];
  group_word_counts: Record<string, number>;
  clusters: { token_start: number; token_end: number; matched_words: number; primary: SimSourceRank | null; alternates: SimSourceRank[] }[];
  sources: { source_id: string; repository_id: string | null; primary_words: number; matched_words: number; matched_percent: number | null; primary_percent: number | null }[];
  filters: ExclusionFilters;
  primary_source_rule: string;
}

export interface ExclusionFilters {
  exclude_bibliography: boolean;
  exclude_quoted: boolean;
  exclude_cited: boolean;
  min_match_words: number;
  min_source_words: number;
  min_source_percent: number;
  excluded_source_ids: string[];
  excluded_repository_ids: string[];
  excluded_match_ids: string[];
  excluded_intervals: number[][];
  exclude_templates: boolean;
  exclude_teacher_material: boolean;
  exclude_previous_drafts: boolean;
  include_approximate: boolean;
}

export interface SimCoverage {
  repositories?: { repository_id: string; name: string; type: string; indexed_sources: number; sources: number }[];
  documents_compared?: number;
  optional_stages?: Record<string, { status?: string; code?: string; reason?: string } | unknown>;
  partial?: boolean;
  statement?: string;
}

/** integrity.inspection_out */
export interface IntegrityFlag {
  id: Uuid;
  code: string;
  severity: "info" | "review";
  start: number | null;
  end: number | null;
  count: number;
  evidence: Record<string, unknown>;
  explanation: string;
  legitimate_explanations: string[];
}

export interface IntegrityReport {
  id: Uuid;
  version_id: Uuid;
  inspector_version: string;
  coverage: Record<string, unknown>;
  flag_count: number;
  created_at: string;
  interpretation: string;
  flags: IntegrityFlag[];
}

export interface ProviderStatus {
  provider: string;
  kind: string;
  code: string;
  available: boolean;
  reason: string;
}

export interface CoverageStatus {
  local_repositories: { available: boolean; detail: string };
  url_ingestion: { enabled: boolean; code: string };
  providers: ProviderStatus[];
  statement: string;
}
