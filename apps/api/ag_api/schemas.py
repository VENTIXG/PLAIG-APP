"""Request/response models (the public API contract; see docs/API.md)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


# ----------------------------------------------------------------------------- auth / users


class LoginRequest(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=1024)


class MembershipOut(BaseModel):
    institution_id: uuid.UUID
    institution_name: str
    institution_slug: str
    role: str
    status: str


class UserOut(ORM):
    id: uuid.UUID
    email: str
    display_name: str
    is_active: bool
    is_platform_admin: bool
    preferred_language: str
    created_at: datetime
    last_login_at: datetime | None = None


class MeOut(BaseModel):
    user: UserOut
    memberships: list[MembershipOut]


class LoginResponse(MeOut):
    csrf_token: str
    session_expires_at: datetime


class SessionOut(MeOut):
    session_expires_at: datetime


class UpdateMeRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=200)
    preferred_language: Literal["en", "el"] | None = None


class PasswordResetLinkOut(BaseModel):
    """Returned once to the issuing administrator. Build the link as <site>/reset-password#token=<token>."""
    token: str
    expires_at: datetime


class PasswordResetRequest(BaseModel):
    token: str = Field(min_length=16, max_length=128)
    new_password: str = Field(max_length=1024)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)


class InstitutionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=80)


class InstitutionOut(ORM):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    created_at: datetime


class MemberCreate(BaseModel):
    email: str = Field(max_length=320)
    display_name: str = Field(min_length=1, max_length=200)
    password: str = Field(max_length=1024)
    role: Literal["teacher", "institution_admin"] = "teacher"


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    role: str
    status: str
    is_active: bool


class MemberUpdate(BaseModel):
    status: Literal["active", "suspended"] | None = None
    account_active: bool | None = None


# ----------------------------------------------------------------------------- teaching


class ClassroomCreate(BaseModel):
    institution_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    code: str | None = Field(default=None, max_length=60)
    academic_term: str | None = Field(default=None, max_length=60)


class ClassroomUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    code: str | None = Field(default=None, max_length=60)
    academic_term: str | None = Field(default=None, max_length=60)
    status: Literal["active", "archived"] | None = None


class ClassroomOut(ORM):
    id: uuid.UUID
    institution_id: uuid.UUID
    name: str
    code: str | None
    academic_term: str | None
    status: str
    created_at: datetime


class ClassroomTeacherAdd(BaseModel):
    user_id: uuid.UUID


class ClassroomTeacherOut(ORM):
    classroom_id: uuid.UUID
    user_id: uuid.UUID
    role: str


class StudentsCreate(BaseModel):
    count: int = Field(default=1, ge=1, le=500)
    external_refs: list[str] | None = Field(
        default=None, max_length=2000,
        description="Optional institutional identifiers; only a keyed hash is stored, never the value.")


class StudentOut(ORM):
    id: uuid.UUID
    pseudonym: str
    created_at: datetime


class AssignmentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=10_000)
    due_at: datetime | None = None


class AssignmentOut(ORM):
    id: uuid.UUID
    classroom_id: uuid.UUID
    title: str
    description: str | None
    due_at: datetime | None
    status: str
    created_at: datetime


class SubmissionOut(ORM):
    id: uuid.UUID
    assignment_id: uuid.UUID
    student_id: uuid.UUID | None
    document_id: uuid.UUID
    attempt_number: int
    submitted_at: datetime


# ----------------------------------------------------------------------------- documents / jobs


class JobProgress(BaseModel):
    stages_completed: int
    stages_total: int
    fraction: float | None
    current_stage: str | None


class JobStageOut(ORM):
    seq: int
    stage: str
    status: str
    attempt: int
    started_at: datetime | None
    finished_at: datetime | None


class JobError(BaseModel):
    code: str
    message: str | None = None
    retryable: bool | None = None


class JobOut(BaseModel):
    id: uuid.UUID
    job_type: str
    document_version_id: uuid.UUID
    status: str
    progress: JobProgress
    attempts: int
    max_attempts: int
    manual_retries: int
    cancel_requested: bool
    error: JobError | None
    queued_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    stages: list[JobStageOut]


class ExtractionWarningOut(BaseModel):
    code: str
    message: str
    page: int | None = None
    detail: dict[str, Any] = {}


class LanguageOut(BaseModel):
    primary_language: str
    confidence: float
    is_mixed: bool
    insufficient_text: bool
    distribution: dict[str, int]
    script: str
    method: str


class VersionOut(BaseModel):
    id: uuid.UUID
    version_number: int
    original_filename: str
    detected_format: str
    detected_mime: str
    declared_mime: str | None
    size_bytes: int
    sha256: str
    processing_status: str
    extraction_status: str | None
    extractor: str | None
    page_count: int | None
    word_count: int | None
    char_count: int | None
    language: LanguageOut | None
    warnings: list[ExtractionWarningOut]
    processed_at: datetime | None
    created_at: datetime


class DocumentOut(BaseModel):
    id: uuid.UUID
    institution_id: uuid.UUID
    classroom_id: uuid.UUID | None
    owner_user_id: uuid.UUID | None
    title: str
    source_type: str
    duplicate_of_document_id: uuid.UUID | None
    created_at: datetime
    retention_until: datetime | None = None
    version: VersionOut
    job: JobOut | None
    submission: SubmissionOut | None = None


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int
    limit: int
    offset: int


class PasteRequest(BaseModel):
    text: str = Field(min_length=1)
    title: str | None = Field(default=None, max_length=300)
    institution_id: uuid.UUID | None = None
    classroom_id: uuid.UUID | None = None
    assignment_id: uuid.UUID | None = None
    student_id: uuid.UUID | None = None
    allow_duplicate: bool = False


class TextOut(BaseModel):
    document_id: uuid.UUID
    version_id: uuid.UUID
    offset: int
    length: int
    total_chars: int
    text: str
    text_sha256: str
    layer: Literal["raw_extracted"] = "raw_extracted"


class BlockOut(BaseModel):
    id: uuid.UUID
    seq: int
    block_type: str
    start_offset: int
    end_offset: int
    page_number: int | None
    paragraph_index: int | None
    section_path: list[str]
    bbox: dict[str, Any] | None
    extraction_method: str
    quality: dict[str, Any]
    language: str | None
    language_confidence: float | None
    word_count: int
    metadata: dict[str, Any]
    text: str


class BlockList(BaseModel):
    items: list[BlockOut]
    total: int


class SentenceOut(BaseModel):
    seq: int
    block_id: uuid.UUID
    start_offset: int
    end_offset: int
    word_count: int
    language: str | None
    language_confidence: float | None


class SentenceList(BaseModel):
    items: list[SentenceOut]
    total: int


class QualifyingSegmentOut(BaseModel):
    block_id: uuid.UUID
    start_offset: int
    end_offset: int
    word_count: int
    qualifying: bool
    exclusion_reason: str | None


class QualificationOut(BaseModel):
    status: str
    eligible: bool
    policy_version: str
    qualifying_word_count: int
    total_word_count: int
    excluded_word_count: int
    primary_language: str
    exclusion_summary: dict[str, int]
    policy: dict[str, Any]
    segments: list[QualifyingSegmentOut]
    note: str = ("Eligibility for AI-writing analysis is an application policy. It does not mean that an "
                 "AI-writing model is available or that any analysis has been performed.")


class EngineStatusOut(BaseModel):
    engine: str
    code: str
    available: bool
    reason: str


class AnalysisRunOut(ORM):
    id: uuid.UUID
    engine: str
    status: str
    status_reason: str | None
    engine_version: str | None
    result_summary: dict[str, Any] | None
    created_at: datetime


class AnalysesOut(BaseModel):
    engines: list[EngineStatusOut]
    runs: list[AnalysisRunOut]
    similarity_run_ids: list[uuid.UUID] = []
    ai_writing_result_ids: list[uuid.UUID] = []


class AnalysisRequest(BaseModel):
    engines: list[Literal["ai_writing", "similarity", "translated_similarity", "integrity"]] = Field(min_length=1)


class CapabilityOut(BaseModel):
    code: str
    available: bool
    category: str
    detail: str


class AboutOut(BaseModel):
    version: str


class LimitsOut(BaseModel):
    """Upload and input limits of this installation, so clients can refuse a file before sending it."""
    max_upload_bytes: int
    max_paste_chars: int
    min_document_words: int


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    components: dict[str, str]


# ----------------------------------------------------------------------------- Phase 2: repositories & sources

RepositoryTypeLit = Literal["teacher_reference", "previous_submissions", "institution_owned", "open_access_research",
                            "public_domain", "licensed_web"]


class RepositoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    repository_type: RepositoryTypeLit
    scope: Literal["institution", "classroom", "owner"]
    institution_id: uuid.UUID | None = None
    classroom_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=2000)
    passage_visibility: Literal["full", "match_only"] | None = None
    retention_days: int | None = Field(default=None, gt=0)


class RepositoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    passage_visibility: Literal["full", "match_only"] | None = None
    retention_days: int | None = Field(default=None, gt=0)
    status: Literal["active", "archived"] | None = None


class RepositoryOut(ORM):
    id: uuid.UUID
    institution_id: uuid.UUID | None
    name: str
    repository_type: str
    scope: str
    classroom_id: uuid.UUID | None
    description: str | None
    passage_visibility: str
    retention_days: int | None
    status: str
    indexing_status: str
    source_count: int
    indexed_source_count: int
    last_indexed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    can_manage: bool = False
    can_view_passages: bool = False


class RepositoryList(BaseModel):
    items: list[RepositoryOut]


class PermissionCreate(BaseModel):
    permission: Literal["match", "view"]
    classroom_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None


class PermissionOut(ORM):
    id: uuid.UUID
    repository_id: uuid.UUID
    classroom_id: uuid.UUID | None
    user_id: uuid.UUID | None
    permission: str
    created_at: datetime


class SourceVersionOut(ORM):
    id: uuid.UUID
    version_number: int
    document_version_id: uuid.UUID | None
    indexing_status: str
    indexing_error: str | None
    token_count: int | None
    fingerprint_count: int | None
    search_config: str | None
    indexed_at: datetime | None


class SourceOut(ORM):
    id: uuid.UUID
    repository_id: uuid.UUID
    source_kind: str
    title: str
    author: str | None
    url: str | None
    doi: str | None
    publication_date: str | None
    retrieval_date: datetime | None
    license: str | None
    original_language: str | None
    fulltext_available: bool
    content_hash: str | None
    metadata_provenance: dict[str, Any]
    extraction_metadata: dict[str, Any]
    duplicate_of_source_id: uuid.UUID | None
    origin_document_id: uuid.UUID | None = None
    created_at: datetime
    latest_version: SourceVersionOut | None = None
    processing_job_id: uuid.UUID | None = None
    indexing_job_id: uuid.UUID | None = None


class SourceList(BaseModel):
    items: list[SourceOut]
    total: int
    limit: int
    offset: int


class SourceUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=500)
    author: str | None = Field(default=None, max_length=2000)
    url: str | None = Field(default=None, max_length=2000)
    doi: str | None = Field(default=None, max_length=300)
    publication_date: str | None = Field(default=None, max_length=10)
    license: str | None = Field(default=None, max_length=300)
    original_language: str | None = Field(default=None, max_length=16)
    source_kind: Literal["reference", "template", "teacher_material", "submission", "web_page", "publication"] | None \
        = None


class SourceUrlCreate(SourceUpdate):
    url: str = Field(min_length=8, max_length=2000)


class IndexSubmissionsRequest(BaseModel):
    authorization_basis: str = Field(min_length=5, max_length=300)
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
    assignment_id: uuid.UUID | None = None


class ProviderImportRequest(BaseModel):
    provider: Literal["openalex", "crossref"]
    query: str = Field(min_length=2, max_length=300)
    limit: int = Field(default=10, ge=1, le=50)


class JobRef(BaseModel):
    job_ids: list[uuid.UUID]


# ----------------------------------------------------------------------------- Phase 2: similarity


class SimilarityRunRequest(BaseModel):
    search_repositories: bool = True
    repository_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    compare_document_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
    compare_assignment_submissions: bool = False
    compare_classroom_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    include_previous_drafts: bool = True
    filters: dict[str, Any] | None = None


class BatchRequest(BaseModel):
    compare_within_assignment: bool = True
    search_repositories: bool = True


class SimilarityRunOut(BaseModel):
    id: uuid.UUID
    document_version_id: uuid.UUID
    job_id: uuid.UUID | None
    analysis_run_id: uuid.UUID | None
    mode: str
    status: str
    engine_version: str
    params: dict[str, Any]
    scope: dict[str, Any]
    coverage: dict[str, Any]
    stats: dict[str, Any] = {}
    document_word_count: int | None
    error_code: str | None
    stale: bool
    stale_reason: str | None
    created_at: datetime
    completed_at: datetime | None
    report: dict[str, Any] | None = None
    revision: int | None = None


class SimilarityRunList(BaseModel):
    items: list[SimilarityRunOut]


class FiltersRequest(BaseModel):
    filters: dict[str, Any]
    reason: str = Field(default="filters", max_length=40)


class RevisionOut(BaseModel):
    run_id: uuid.UUID
    revision: int
    reason: str
    filters: dict[str, Any]
    result: dict[str, Any]
    raw_similarity: float | None
    filtered_similarity: float | None
    created_at: datetime


class MatchList(BaseModel):
    items: list[dict[str, Any]]
    total: int
    limit: int
    offset: int


class SearchOut(BaseModel):
    items: list[dict[str, Any]]
    total: int
    limit: int
    offset: int
    ranking: str
    mode: str


# ----------------------------------------------------------------------------- AI-writing (Phase 3)


class AiWindowOut(ORM):
    seq: int
    start_offset: int
    end_offset: int
    word_count: int
    language: str
    probability: float | None = Field(description="Calibrated probability of the model's AI-generated training "
                                                   "class; null for excluded windows")
    label: Literal["ai_consistent", "inconclusive", "not_flagged", "excluded", "not_reported"] = Field(
        description="'not_reported' replaces every analysed window's label when the low-range reporting policy "
                    "hides the result from the viewer")
    excluded_reason: str | None
    text: str | None = None  # the window's layer-B text, only when include_text=true


class AiWritingResultOut(BaseModel):
    id: uuid.UUID
    document_version_id: uuid.UUID
    job_id: uuid.UUID | None
    analysis_run_id: uuid.UUID | None
    status: Literal["queued", "running", "available", "inconclusive", "unsupported_language", "text_too_short",
                    "insufficient_data", "model_unavailable", "failed", "cancelled"]
    reason_code: str | None
    engine_version: str
    language: str | None
    qualifying_words: int | None
    analyzed_words: int | None
    model: list[dict[str, Any]] | None
    summary: dict[str, Any] | None = Field(description="Only for status available / inconclusive")
    explanation: str | None
    limitations: list[str]
    error_code: str | None
    created_at: datetime
    completed_at: datetime | None
    windows: list[AiWindowOut] | None = None
    suppressed: bool = Field(default=False, description="True when the low-range reporting policy hides this "
                                                         "result's figures and passages from the viewer")


class AiWritingResultList(BaseModel):
    items: list[AiWritingResultOut]


# --------------------------------------------------------------------------- Phase 4: reporting platform


class PreferencesOut(BaseModel):
    theme: Literal["system", "light", "dark"]
    default_analyses: list[Literal["similarity", "ai_writing", "integrity"]]
    default_repository_ids: list[uuid.UUID]
    default_retention_days: int | None
    updated_at: datetime | None


class PreferencesUpdate(BaseModel):
    theme: Literal["system", "light", "dark"] | None = None
    default_analyses: list[Literal["similarity", "ai_writing", "integrity"]] | None = None
    default_repository_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    default_retention_days: int | None = Field(default=None, ge=1, le=3650)


class ReviewEntryOut(BaseModel):
    id: uuid.UUID
    kind: Literal["note", "clarification_request", "student_explanation", "correction", "context"]
    body: str
    engine: Literal["similarity", "ai_writing", "integrity"] | None
    target_ref: str | None
    start_offset: int | None
    end_offset: int | None
    created_at: datetime


class ReviewOut(BaseModel):
    document_version_id: uuid.UUID
    status: Literal["not_reviewed", "in_review", "reviewed", "clarification_requested", "dismissed"]
    updated_at: datetime | None
    entries: list[ReviewEntryOut]
    private: bool = Field(description="Always true: a review is visible only to its author")


class ReviewStatusUpdate(BaseModel):
    status: Literal["not_reviewed", "in_review", "reviewed", "clarification_requested", "dismissed"]


class ReviewEntryCreate(BaseModel):
    kind: Literal["note", "clarification_request", "student_explanation", "correction", "context"]
    body: str = Field(min_length=1, max_length=5000)
    engine: Literal["similarity", "ai_writing", "integrity"] | None = None
    target_ref: str | None = Field(default=None, max_length=64)
    start_offset: int | None = Field(default=None, ge=0)
    end_offset: int | None = Field(default=None, ge=1)


class OverviewDocument(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    processing_status: str | None
    word_count: int | None
    language: str | None


class OverviewCapability(BaseModel):
    code: str
    available: bool
    category: str


class OverviewOut(BaseModel):
    filters: dict[str, str | None]
    documents: dict[str, int]
    jobs: dict[str, int]
    analyses: dict[str, int]
    repositories: dict[str, int]
    recent_documents: list[OverviewDocument]
    capabilities: list[OverviewCapability]


class AuditEventOut(BaseModel):
    id: int
    occurred_at: datetime
    actor_user_id: uuid.UUID | None
    institution_id: uuid.UUID | None
    action: str
    target_type: str | None
    target_id: str | None
    outcome: str
    request_id: str | None
    details: dict[str, Any]


class AuditEventList(BaseModel):
    items: list[AuditEventOut]
    total: int
    limit: int
    offset: int


class ModelOut(BaseModel):
    id: uuid.UUID
    task: str
    name: str
    version: str
    languages: list[str]
    status: str
    artifact_sha256: str | None
    notes: str | None
    created_at: datetime
    validated_at: datetime | None
    has_evaluation: bool
    evaluation: dict[str, Any] | None = None


class ModelStatusUpdate(BaseModel):
    status: Literal["withdrawn", "deprecated"]


class RetentionPolicyOut(BaseModel):
    id: uuid.UUID
    name: str
    applies_to: str
    retain_days: int
    action: str
    is_active: bool
    created_at: datetime


class RetentionOut(BaseModel):
    institution_id: uuid.UUID
    installation_default_retention_days: int | None
    external_transmission_enabled: bool
    policies: list[RetentionPolicyOut]


class BulkExportRequest(BaseModel):
    document_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    format: Literal["csv", "json"] = "csv"
