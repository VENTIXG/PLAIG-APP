// GENERATED FILE — do not edit. Source: the backend OpenAPI document (apps/api).
// Regenerate with: npm run gen:api (see docs/FRONTEND.md). API version 0.9.0.

export interface AboutOut {
  version: string;
}

export interface AiWindowOut {
  seq: number;
  start_offset: number;
  end_offset: number;
  word_count: number;
  language: string;
  /** Calibrated probability of the model's AI-generated training class; null for excluded windows */
  probability: number | null;
  /** 'not_reported' replaces every analysed window's label when the low-range reporting policy hides the result from the viewer */
  label: "ai_consistent" | "inconclusive" | "not_flagged" | "excluded" | "not_reported";
  excluded_reason: string | null;
  text?: string | null;
}

export interface AiWritingResultList {
  items: Array<AiWritingResultOut>;
}

export interface AiWritingResultOut {
  id: string;
  document_version_id: string;
  job_id: string | null;
  analysis_run_id: string | null;
  status: "queued" | "running" | "available" | "inconclusive" | "unsupported_language" | "text_too_short" | "insufficient_data" | "model_unavailable" | "failed" | "cancelled";
  reason_code: string | null;
  engine_version: string;
  language: string | null;
  qualifying_words: number | null;
  analyzed_words: number | null;
  model: Array<Record<string, unknown>> | null;
  /** Only for status available / inconclusive */
  summary: Record<string, unknown> | null;
  explanation: string | null;
  limitations: Array<string>;
  error_code: string | null;
  created_at: string;
  completed_at: string | null;
  windows?: Array<AiWindowOut> | null;
  /** True when the low-range reporting policy hides this result's figures and passages from the viewer */
  suppressed?: boolean;
}

export interface AnalysesOut {
  engines: Array<EngineStatusOut>;
  runs: Array<AnalysisRunOut>;
  similarity_run_ids?: Array<string>;
  ai_writing_result_ids?: Array<string>;
}

export interface AnalysisRequest {
  engines: Array<"ai_writing" | "similarity" | "translated_similarity" | "integrity">;
}

export interface AnalysisRunOut {
  id: string;
  engine: string;
  status: string;
  status_reason: string | null;
  engine_version: string | null;
  result_summary: Record<string, unknown> | null;
  created_at: string;
}

export interface AssignmentCreate {
  title: string;
  description?: string | null;
  due_at?: string | null;
}

export interface AssignmentOut {
  id: string;
  classroom_id: string;
  title: string;
  description: string | null;
  due_at: string | null;
  status: string;
  created_at: string;
}

export interface AuditEventList {
  items: Array<AuditEventOut>;
  total: number;
  limit: number;
  offset: number;
}

export interface AuditEventOut {
  id: number;
  occurred_at: string;
  actor_user_id: string | null;
  institution_id: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  outcome: string;
  request_id: string | null;
  details: Record<string, unknown>;
}

export interface BatchRequest {
  compare_within_assignment?: boolean;
  search_repositories?: boolean;
}

export interface BlockList {
  items: Array<BlockOut>;
  total: number;
}

export interface BlockOut {
  id: string;
  seq: number;
  block_type: string;
  start_offset: number;
  end_offset: number;
  page_number: number | null;
  paragraph_index: number | null;
  section_path: Array<string>;
  bbox: Record<string, unknown> | null;
  extraction_method: string;
  quality: Record<string, unknown>;
  language: string | null;
  language_confidence: number | null;
  word_count: number;
  metadata: Record<string, unknown>;
  text: string;
}

export interface BulkExportRequest {
  document_ids: Array<string>;
  format?: "csv" | "json";
}

export interface CapabilityOut {
  code: string;
  available: boolean;
  category: string;
  detail: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface ClassroomCreate {
  institution_id?: string | null;
  name: string;
  code?: string | null;
  academic_term?: string | null;
}

export interface ClassroomOut {
  id: string;
  institution_id: string;
  name: string;
  code: string | null;
  academic_term: string | null;
  status: string;
  created_at: string;
}

export interface ClassroomTeacherAdd {
  user_id: string;
}

export interface ClassroomTeacherOut {
  classroom_id: string;
  user_id: string;
  role: string;
}

export interface ClassroomUpdate {
  name?: string | null;
  code?: string | null;
  academic_term?: string | null;
  status?: "active" | "archived" | null;
}

export interface DocumentList {
  items: Array<DocumentOut>;
  total: number;
  limit: number;
  offset: number;
}

export interface DocumentOut {
  id: string;
  institution_id: string;
  classroom_id: string | null;
  owner_user_id: string | null;
  title: string;
  source_type: string;
  duplicate_of_document_id: string | null;
  created_at: string;
  retention_until?: string | null;
  version: VersionOut;
  job: JobOut | null;
  submission?: SubmissionOut | null;
}

export interface EngineStatusOut {
  engine: string;
  code: string;
  available: boolean;
  reason: string;
}

export interface ErrorBody {
  code: string;
  message: string;
  details?: Record<string, unknown>;
  request_id?: string | null;
}

export interface ErrorResponse {
  error: ErrorBody;
}

export interface ExtractionWarningOut {
  code: string;
  message: string;
  page?: number | null;
  detail?: Record<string, unknown>;
}

export interface FiltersRequest {
  filters: Record<string, unknown>;
  reason?: string;
}

export interface HealthOut {
  status: "ok" | "degraded";
  components: Record<string, string>;
}

export interface HTTPValidationError {
  detail?: Array<ValidationError>;
}

export interface IndexSubmissionsRequest {
  authorization_basis: string;
  document_ids?: Array<string> | null;
  assignment_id?: string | null;
}

export interface InstitutionCreate {
  name: string;
  slug: string;
}

export interface InstitutionOut {
  id: string;
  name: string;
  slug: string;
  status: string;
  created_at: string;
}

export interface JobError {
  code: string;
  message?: string | null;
  retryable?: boolean | null;
}

export interface JobOut {
  id: string;
  job_type: string;
  document_version_id: string;
  status: string;
  progress: JobProgress;
  attempts: number;
  max_attempts: number;
  manual_retries: number;
  cancel_requested: boolean;
  error: JobError | null;
  queued_at: string;
  started_at: string | null;
  finished_at: string | null;
  stages: Array<JobStageOut>;
}

export interface JobProgress {
  stages_completed: number;
  stages_total: number;
  fraction: number | null;
  current_stage: string | null;
}

export interface JobRef {
  job_ids: Array<string>;
}

export interface JobStageOut {
  seq: number;
  stage: string;
  status: string;
  attempt: number;
  started_at: string | null;
  finished_at: string | null;
}

export interface LanguageOut {
  primary_language: string;
  confidence: number;
  is_mixed: boolean;
  insufficient_text: boolean;
  distribution: Record<string, number>;
  script: string;
  method: string;
}

export interface LimitsOut {
  max_upload_bytes: number;
  max_paste_chars: number;
  min_document_words: number;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  user: UserOut;
  memberships: Array<MembershipOut>;
  csrf_token: string;
  session_expires_at: string;
}

export interface MatchList {
  items: Array<Record<string, unknown>>;
  total: number;
  limit: number;
  offset: number;
}

export interface MemberCreate {
  email: string;
  display_name: string;
  password: string;
  role?: "teacher" | "institution_admin";
}

export interface MemberOut {
  user_id: string;
  email: string;
  display_name: string;
  role: string;
  status: string;
  is_active: boolean;
}

export interface MembershipOut {
  institution_id: string;
  institution_name: string;
  institution_slug: string;
  role: string;
  status: string;
}

export interface MemberUpdate {
  status?: "active" | "suspended" | null;
  account_active?: boolean | null;
}

export interface MeOut {
  user: UserOut;
  memberships: Array<MembershipOut>;
}

export interface ModelOut {
  id: string;
  task: string;
  name: string;
  version: string;
  languages: Array<string>;
  status: string;
  artifact_sha256: string | null;
  notes: string | null;
  created_at: string;
  validated_at: string | null;
  has_evaluation: boolean;
  evaluation?: Record<string, unknown> | null;
}

export interface ModelStatusUpdate {
  status: "withdrawn" | "deprecated";
}

export interface OverviewCapability {
  code: string;
  available: boolean;
  category: string;
}

export interface OverviewDocument {
  id: string;
  title: string;
  created_at: string;
  processing_status: string | null;
  word_count: number | null;
  language: string | null;
}

export interface OverviewOut {
  filters: Record<string, string | null>;
  documents: Record<string, number>;
  jobs: Record<string, number>;
  analyses: Record<string, number>;
  repositories: Record<string, number>;
  recent_documents: Array<OverviewDocument>;
  capabilities: Array<OverviewCapability>;
}

export interface PasswordResetLinkOut {
  token: string;
  expires_at: string;
}

export interface PasswordResetRequest {
  token: string;
  new_password: string;
}

export interface PasteRequest {
  text: string;
  title?: string | null;
  institution_id?: string | null;
  classroom_id?: string | null;
  assignment_id?: string | null;
  student_id?: string | null;
  allow_duplicate?: boolean;
}

export interface PermissionCreate {
  permission: "match" | "view";
  classroom_id?: string | null;
  user_id?: string | null;
}

export interface PermissionOut {
  id: string;
  repository_id: string;
  classroom_id: string | null;
  user_id: string | null;
  permission: string;
  created_at: string;
}

export interface PreferencesOut {
  theme: "system" | "light" | "dark";
  default_analyses: Array<"similarity" | "ai_writing" | "integrity">;
  default_repository_ids: Array<string>;
  default_retention_days: number | null;
  updated_at: string | null;
}

export interface PreferencesUpdate {
  theme?: "system" | "light" | "dark" | null;
  default_analyses?: Array<"similarity" | "ai_writing" | "integrity"> | null;
  default_repository_ids?: Array<string> | null;
  default_retention_days?: number | null;
}

export interface ProviderImportRequest {
  provider: "openalex" | "crossref";
  query: string;
  limit?: number;
}

export interface QualificationOut {
  status: string;
  eligible: boolean;
  policy_version: string;
  qualifying_word_count: number;
  total_word_count: number;
  excluded_word_count: number;
  primary_language: string;
  exclusion_summary: Record<string, number>;
  policy: Record<string, unknown>;
  segments: Array<QualifyingSegmentOut>;
  note?: string;
}

export interface QualifyingSegmentOut {
  block_id: string;
  start_offset: number;
  end_offset: number;
  word_count: number;
  qualifying: boolean;
  exclusion_reason: string | null;
}

export interface RepositoryCreate {
  name: string;
  repository_type: "teacher_reference" | "previous_submissions" | "institution_owned" | "open_access_research" | "public_domain" | "licensed_web";
  scope: "institution" | "classroom" | "owner";
  institution_id?: string | null;
  classroom_id?: string | null;
  description?: string | null;
  passage_visibility?: "full" | "match_only" | null;
  retention_days?: number | null;
}

export interface RepositoryList {
  items: Array<RepositoryOut>;
}

export interface RepositoryOut {
  id: string;
  institution_id: string | null;
  name: string;
  repository_type: string;
  scope: string;
  classroom_id: string | null;
  description: string | null;
  passage_visibility: string;
  retention_days: number | null;
  status: string;
  indexing_status: string;
  source_count: number;
  indexed_source_count: number;
  last_indexed_at: string | null;
  created_at: string;
  updated_at: string;
  can_manage?: boolean;
  can_view_passages?: boolean;
}

export interface RepositoryUpdate {
  name?: string | null;
  description?: string | null;
  passage_visibility?: "full" | "match_only" | null;
  retention_days?: number | null;
  status?: "active" | "archived" | null;
}

export interface RetentionOut {
  institution_id: string;
  installation_default_retention_days: number | null;
  external_transmission_enabled: boolean;
  policies: Array<RetentionPolicyOut>;
}

export interface RetentionPolicyOut {
  id: string;
  name: string;
  applies_to: string;
  retain_days: number;
  action: string;
  is_active: boolean;
  created_at: string;
}

export interface ReviewEntryCreate {
  kind: "note" | "clarification_request" | "student_explanation" | "correction" | "context";
  body: string;
  engine?: "similarity" | "ai_writing" | "integrity" | null;
  target_ref?: string | null;
  start_offset?: number | null;
  end_offset?: number | null;
}

export interface ReviewEntryOut {
  id: string;
  kind: "note" | "clarification_request" | "student_explanation" | "correction" | "context";
  body: string;
  engine: "similarity" | "ai_writing" | "integrity" | null;
  target_ref: string | null;
  start_offset: number | null;
  end_offset: number | null;
  created_at: string;
}

export interface ReviewOut {
  document_version_id: string;
  status: "not_reviewed" | "in_review" | "reviewed" | "clarification_requested" | "dismissed";
  updated_at: string | null;
  entries: Array<ReviewEntryOut>;
  /** Always true: a review is visible only to its author */
  private: boolean;
}

export interface ReviewStatusUpdate {
  status: "not_reviewed" | "in_review" | "reviewed" | "clarification_requested" | "dismissed";
}

export interface RevisionOut {
  run_id: string;
  revision: number;
  reason: string;
  filters: Record<string, unknown>;
  result: Record<string, unknown>;
  raw_similarity: number | null;
  filtered_similarity: number | null;
  created_at: string;
}

export interface SearchOut {
  items: Array<Record<string, unknown>>;
  total: number;
  limit: number;
  offset: number;
  ranking: string;
  mode: string;
}

export interface SentenceList {
  items: Array<SentenceOut>;
  total: number;
}

export interface SentenceOut {
  seq: number;
  block_id: string;
  start_offset: number;
  end_offset: number;
  word_count: number;
  language: string | null;
  language_confidence: number | null;
}

export interface SessionOut {
  user: UserOut;
  memberships: Array<MembershipOut>;
  session_expires_at: string;
}

export interface SimilarityRunList {
  items: Array<SimilarityRunOut>;
}

export interface SimilarityRunOut {
  id: string;
  document_version_id: string;
  job_id: string | null;
  analysis_run_id: string | null;
  mode: string;
  status: string;
  engine_version: string;
  params: Record<string, unknown>;
  scope: Record<string, unknown>;
  coverage: Record<string, unknown>;
  stats?: Record<string, unknown>;
  document_word_count: number | null;
  error_code: string | null;
  stale: boolean;
  stale_reason: string | null;
  created_at: string;
  completed_at: string | null;
  report?: Record<string, unknown> | null;
  revision?: number | null;
}

export interface SimilarityRunRequest {
  search_repositories?: boolean;
  repository_ids?: Array<string> | null;
  compare_document_ids?: Array<string> | null;
  compare_assignment_submissions?: boolean;
  compare_classroom_ids?: Array<string> | null;
  include_previous_drafts?: boolean;
  filters?: Record<string, unknown> | null;
}

export interface SourceList {
  items: Array<SourceOut>;
  total: number;
  limit: number;
  offset: number;
}

export interface SourceOut {
  id: string;
  repository_id: string;
  source_kind: string;
  title: string;
  author: string | null;
  url: string | null;
  doi: string | null;
  publication_date: string | null;
  retrieval_date: string | null;
  license: string | null;
  original_language: string | null;
  fulltext_available: boolean;
  content_hash: string | null;
  metadata_provenance: Record<string, unknown>;
  extraction_metadata: Record<string, unknown>;
  duplicate_of_source_id: string | null;
  origin_document_id?: string | null;
  created_at: string;
  latest_version?: SourceVersionOut | null;
  processing_job_id?: string | null;
  indexing_job_id?: string | null;
}

export interface SourceUpdate {
  title?: string | null;
  author?: string | null;
  url?: string | null;
  doi?: string | null;
  publication_date?: string | null;
  license?: string | null;
  original_language?: string | null;
  source_kind?: "reference" | "template" | "teacher_material" | "submission" | "web_page" | "publication" | null;
}

export interface SourceUrlCreate {
  title?: string | null;
  author?: string | null;
  url: string;
  doi?: string | null;
  publication_date?: string | null;
  license?: string | null;
  original_language?: string | null;
  source_kind?: "reference" | "template" | "teacher_material" | "submission" | "web_page" | "publication" | null;
}

export interface SourceVersionOut {
  id: string;
  version_number: number;
  document_version_id: string | null;
  indexing_status: string;
  indexing_error: string | null;
  token_count: number | null;
  fingerprint_count: number | null;
  search_config: string | null;
  indexed_at: string | null;
}

export interface StudentOut {
  id: string;
  pseudonym: string;
  created_at: string;
}

export interface StudentsCreate {
  count?: number;
  /** Optional institutional identifiers; only a keyed hash is stored, never the value. */
  external_refs?: Array<string> | null;
}

export interface SubmissionOut {
  id: string;
  assignment_id: string;
  student_id: string | null;
  document_id: string;
  attempt_number: number;
  submitted_at: string;
}

export interface TextOut {
  document_id: string;
  version_id: string;
  offset: number;
  length: number;
  total_chars: number;
  text: string;
  text_sha256: string;
  layer?: "raw_extracted";
}

export interface UpdateMeRequest {
  display_name?: string | null;
  preferred_language?: "en" | "el" | null;
}

export interface UserOut {
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
  is_platform_admin: boolean;
  preferred_language: string;
  created_at: string;
  last_login_at?: string | null;
}

export interface ValidationError {
  loc: Array<string | number>;
  msg: string;
  type: string;
  input?: unknown;
  ctx?: Record<string, unknown>;
}

export interface VersionOut {
  id: string;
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
  language: LanguageOut | null;
  warnings: Array<ExtractionWarningOut>;
  processed_at: string | null;
  created_at: string;
}

