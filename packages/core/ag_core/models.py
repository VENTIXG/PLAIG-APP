"""Relational schema. See docs/DATABASE.md for the entity diagram and future tables.

Conventions: UUID primary keys, timezone-aware UTC timestamps, every sensitive record is
scoped to an institution (directly or through its parent), original files live in the
storage service (only their storage keys are stored here).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    REAL,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _ts(nullable: bool = False, default_now: bool = True) -> Mapped[datetime]:
    if default_now:
        return mapped_column(DateTime(timezone=True), nullable=nullable, server_default=func.now())
    return mapped_column(DateTime(timezone=True), nullable=nullable)


# --------------------------------------------------------------------------- enums


class RoleCode(StrEnum):
    INSTITUTION_ADMIN = "institution_admin"
    TEACHER = "teacher"


class MembershipStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class RecordStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class ProcessingStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    PROCESSED = "processed"
    PARTIAL = "partial"
    FAILED = "failed"


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


TERMINAL_JOB_STATUSES = {JobStatus.COMPLETED, JobStatus.PARTIAL, JobStatus.FAILED, JobStatus.CANCELLED}


class JobType(StrEnum):
    DOCUMENT_PROCESSING = "DOCUMENT_PROCESSING"
    SOURCE_INDEXING = "SOURCE_INDEXING"
    SIMILARITY_ANALYSIS = "SIMILARITY_ANALYSIS"
    AI_WRITING_ANALYSIS = "AI_WRITING_ANALYSIS"  # Phase 3


class DocumentPurpose(StrEnum):
    SUBMISSION = "submission"  # a document under analysis (Phase 1 default)
    SOURCE = "source"  # the stored file of a repository source; listed and authorised through its repository


class RepositoryType(StrEnum):
    TEACHER_REFERENCE = "teacher_reference"
    PREVIOUS_SUBMISSIONS = "previous_submissions"
    INSTITUTION_OWNED = "institution_owned"
    OPEN_ACCESS_RESEARCH = "open_access_research"
    PUBLIC_DOMAIN = "public_domain"
    LICENSED_WEB = "licensed_web"


class RepositoryScope(StrEnum):
    INSTITUTION = "institution"  # every active member of the institution may match against it
    CLASSROOM = "classroom"  # members of one classroom (plus explicit grants)
    OWNER = "owner"  # the creating user (plus explicit grants)


class IndexingStatus(StrEnum):
    PENDING = "pending"
    INDEXING = "indexing"
    INDEXED = "indexed"
    FAILED = "failed"
    METADATA_ONLY = "metadata_only"  # no full text: never searchable or matchable
    DUPLICATE = "duplicate"  # identical normalized text already indexed in the repository
    NOT_INDEXABLE = "not_indexable"  # e.g. no extractable text, below k tokens


class AnalysisEngine(StrEnum):
    AI_WRITING = "ai_writing"
    SIMILARITY = "similarity"
    TRANSLATED_SIMILARITY = "translated_similarity"
    INTEGRITY = "integrity"


class AnalysisRunStatus(StrEnum):
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    NOT_ELIGIBLE = "NOT_ELIGIBLE"


# --------------------------------------------------------------------------- identity


class Institution(Base):
    __tablename__ = "institutions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=RecordStatus.ACTIVE)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _uuid_pk()
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    preferred_language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()
    password_changed_at: Mapped[datetime] = _ts()
    last_login_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    deactivated_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)

    memberships: Mapped[list[InstitutionMembership]] = relationship(back_populates="user", lazy="selectin")

    __table_args__ = (Index("uq_users_email_lower", func.lower(email), unique=True),)


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(String(200), nullable=False)


class InstitutionMembership(Base):
    __tablename__ = "institution_memberships"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=MembershipStatus.ACTIVE)
    created_at: Mapped[datetime] = _ts()

    user: Mapped[User] = relationship(back_populates="memberships")
    role: Mapped[Role] = relationship(lazy="joined")
    institution: Mapped[Institution] = relationship(lazy="joined")

    __table_args__ = (UniqueConstraint("user_id", "institution_id", name="uq_membership_user_institution"),)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    csrf_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = _ts()
    last_seen_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = _ts(default_now=False)
    revoked_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    ip_hash: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    email_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    ip_hash: Mapped[str | None] = mapped_column(String(64))
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False)
    attempted_at: Mapped[datetime] = _ts()

    __table_args__ = (
        Index("ix_login_attempts_email_time", "email_hash", "attempted_at"),
        Index("ix_login_attempts_ip_time", "ip_hash", "attempted_at"),
    )


class PasswordResetToken(Base):
    """A single-use password-reset link issued by an administrator or the operator CLI (no e-mail is sent).
    Only the SHA-256 hash of the token is stored; a new link replaces any unused one for the same user."""

    __tablename__ = "password_reset_tokens"
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = _ts(default_now=False)
    used_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)


# --------------------------------------------------------------------------- teaching structure


class Classroom(Base):
    __tablename__ = "classrooms"
    id: Mapped[uuid.UUID] = _uuid_pk()
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str | None] = mapped_column(String(60))
    academic_term: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=RecordStatus.ACTIVE)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()

    __table_args__ = (UniqueConstraint("institution_id", "code", name="uq_classroom_institution_code"),)


class ClassroomMember(Base):
    """Teacher access to a classroom (students are pseudonymous and never log in)."""

    __tablename__ = "classroom_members"
    classroom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classrooms.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True,
                                               index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="teacher")  # owner | teacher
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (CheckConstraint("role in ('owner','teacher')", name="role_valid"),)


class Student(Base):
    """Pseudonymous student identifier: no names or contact details are stored."""

    __tablename__ = "students"
    id: Mapped[uuid.UUID] = _uuid_pk()
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    pseudonym: Mapped[str] = mapped_column(String(64), nullable=False)
    external_ref_hmac: Mapped[str | None] = mapped_column(String(64))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (
        UniqueConstraint("institution_id", "pseudonym", name="uq_student_pseudonym"),
        UniqueConstraint("institution_id", "external_ref_hmac", name="uq_student_external_ref"),
    )


class ClassroomEnrollment(Base):
    __tablename__ = "classroom_enrollments"
    classroom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classrooms.id", ondelete="CASCADE"), primary_key=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), primary_key=True,
                                                  index=True)
    created_at: Mapped[datetime] = _ts()


class Assignment(Base):
    __tablename__ = "assignments"
    id: Mapped[uuid.UUID] = _uuid_pk()
    classroom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classrooms.id", ondelete="CASCADE"), nullable=False,
                                                    index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=RecordStatus.ACTIVE)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()


class Submission(Base):
    __tablename__ = "submissions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    assignment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"),
                                                     nullable=False, index=True)
    student_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("students.id", ondelete="SET NULL"), index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False,
                                                   unique=True)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    submitted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    submitted_at: Mapped[datetime] = _ts()

    __table_args__ = (
        UniqueConstraint("assignment_id", "student_id", "attempt_number", name="uq_submission_attempt"),
    )


# --------------------------------------------------------------------------- documents


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = _uuid_pk()
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    classroom_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("classrooms.id", ondelete="SET NULL"),
                                                           index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)  # upload | paste
    purpose: Mapped[str] = mapped_column(String(20), nullable=False, default=DocumentPurpose.SUBMISSION,
                                         server_default=DocumentPurpose.SUBMISSION)
    duplicate_of_document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"))
    retention_until: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()

    versions: Mapped[list[DocumentVersion]] = relationship(
        back_populates="document", order_by="DocumentVersion.version_number", cascade="all, delete-orphan",
        passive_deletes=True)

    __table_args__ = (CheckConstraint("source_type in ('upload','paste')", name="source_type_valid"),
                      CheckConstraint("purpose in ('submission','source')", name="purpose_valid"))


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    declared_mime: Mapped[str | None] = mapped_column(String(150))
    detected_format: Mapped[str] = mapped_column(String(20), nullable=False)
    detected_mime: Mapped[str] = mapped_column(String(150), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(20), nullable=False, default=ProcessingStatus.PENDING)
    extraction_status: Mapped[str | None] = mapped_column(String(20))
    extractor: Mapped[str | None] = mapped_column(String(60))
    page_count: Mapped[int | None] = mapped_column(Integer)
    word_count: Mapped[int | None] = mapped_column(Integer)
    char_count: Mapped[int | None] = mapped_column(Integer)
    language: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    extraction_warnings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    extraction_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    pages: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    processed_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    created_at: Mapped[datetime] = _ts()

    document: Mapped[Document] = relationship(back_populates="versions")

    __table_args__ = (
        UniqueConstraint("document_id", "version_number", name="uq_document_version_number"),
        Index("ix_document_versions_sha256", "sha256"),
    )


class DocumentText(Base):
    """Layer B: the raw extracted text, stored exactly as extracted."""

    __tablename__ = "document_texts"
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_versions.id", ondelete="CASCADE"),
                                                  primary_key=True)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    text_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = _ts()


class DocumentBlock(Base):
    """Layer C: structured blocks; ``[start_offset, end_offset)`` index the raw text."""

    __tablename__ = "document_blocks"
    id: Mapped[uuid.UUID] = _uuid_pk()
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_versions.id", ondelete="CASCADE"),
                                                  nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    block_type: Mapped[str] = mapped_column(String(30), nullable=False)
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer)
    paragraph_index: Mapped[int | None] = mapped_column(Integer)
    section_path: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    bbox: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    extraction_method: Mapped[str] = mapped_column(String(30), nullable=False)
    quality: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    language: Mapped[str | None] = mapped_column(String(16))
    language_confidence: Mapped[float | None] = mapped_column(Float)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    block_metadata: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, nullable=False, default=dict)

    __table_args__ = (
        UniqueConstraint("version_id", "seq", name="uq_block_version_seq"),
        CheckConstraint("start_offset >= 0 AND end_offset >= start_offset", name="offsets_valid"),
    )


class DocumentSentence(Base):
    __tablename__ = "document_sentences"
    id: Mapped[uuid.UUID] = _uuid_pk()
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_versions.id", ondelete="CASCADE"),
                                                  nullable=False)
    block_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_blocks.id", ondelete="CASCADE"), nullable=False,
                                                index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    language: Mapped[str | None] = mapped_column(String(16))
    language_confidence: Mapped[float | None] = mapped_column(Float)

    __table_args__ = (
        UniqueConstraint("version_id", "seq", name="uq_sentence_version_seq"),
        CheckConstraint("start_offset >= 0 AND end_offset > start_offset", name="offsets_valid"),
    )


class QualifyingAssessment(Base):
    """Layer E: AI-writing eligibility decision for a document version under a policy version."""

    __tablename__ = "qualifying_assessments"
    id: Mapped[uuid.UUID] = _uuid_pk()
    version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_versions.id", ondelete="CASCADE"),
                                                  nullable=False)
    policy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    eligible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    qualifying_word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    excluded_word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    primary_language: Mapped[str] = mapped_column(String(16), nullable=False)
    policy: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    exclusion_summary: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (UniqueConstraint("version_id", "policy_version", name="uq_qualifying_version_policy"),)


class QualifyingSegment(Base):
    __tablename__ = "qualifying_segments"
    id: Mapped[uuid.UUID] = _uuid_pk()
    assessment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("qualifying_assessments.id", ondelete="CASCADE"),
                                                     nullable=False, index=True)
    block_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document_blocks.id", ondelete="CASCADE"), nullable=False)
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    qualifying: Mapped[bool] = mapped_column(Boolean, nullable=False)
    exclusion_reason: Mapped[str | None] = mapped_column(String(60))


# --------------------------------------------------------------------------- jobs & analysis


class AnalysisJob(Base):
    __tablename__ = "analysis_jobs"
    id: Mapped[uuid.UUID] = _uuid_pk()
    job_type: Mapped[str] = mapped_column(String(40), nullable=False)
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=JobStatus.QUEUED, index=True)
    current_stage: Mapped[str | None] = mapped_column(String(40))
    stages_total: Mapped[int] = mapped_column(Integer, nullable=False)
    stages_completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    manual_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    lease_owner: Mapped[str | None] = mapped_column(String(120))
    heartbeat_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=900)
    error_code: Mapped[str | None] = mapped_column(String(60))
    error_detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    queued_at: Mapped[datetime] = _ts()
    started_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    finished_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    dispatched_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)

    stages: Mapped[list[AnalysisJobStage]] = relationship(order_by="AnalysisJobStage.seq", lazy="selectin",
                                                          cascade="all, delete-orphan", passive_deletes=True)

    __table_args__ = (
        CheckConstraint("status in ('QUEUED','RUNNING','COMPLETED','PARTIAL','FAILED','CANCELLED')",
                        name="status_valid"),
    )


class AnalysisJobStage(Base):
    __tablename__ = "analysis_job_stages"
    id: Mapped[uuid.UUID] = _uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_jobs.id", ondelete="CASCADE"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    stage: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # completed | failed | skipped
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    started_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    finished_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    __table_args__ = (UniqueConstraint("job_id", "attempt", "seq", name="uq_job_stage_attempt_seq"),)


class ModelRegistryEntry(Base):
    __tablename__ = "model_registry_entries"
    id: Mapped[uuid.UUID] = _uuid_pk()
    task: Mapped[str] = mapped_column(String(40), nullable=False)  # e.g. ai_writing_detection
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(60), nullable=False)
    languages: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="registered")
    artifact_uri: Mapped[str | None] = mapped_column(String(500))
    artifact_sha256: Mapped[str | None] = mapped_column(String(64))
    evaluation: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts()
    validated_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)

    __table_args__ = (
        UniqueConstraint("task", "name", "version", name="uq_model_task_name_version"),
        CheckConstraint("status in ('registered','validated','deprecated','withdrawn')", name="status_valid"),
    )


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    id: Mapped[uuid.UUID] = _uuid_pk()
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("analysis_jobs.id", ondelete="SET NULL"))
    engine: Mapped[str] = mapped_column(String(40), nullable=False)
    engine_version: Mapped[str | None] = mapped_column(String(60))
    model_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_registry_entries.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    status_reason: Mapped[str | None] = mapped_column(Text)
    result_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()


class SourceRepository(Base):
    __tablename__ = "source_repositories"
    id: Mapped[uuid.UUID] = _uuid_pk()
    institution_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                             index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    repository_type: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    indexing_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = _ts()
    # Phase 2
    scope: Mapped[str] = mapped_column(String(20), nullable=False, default=RepositoryScope.INSTITUTION,
                                       server_default=RepositoryScope.INSTITUTION)
    classroom_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("classrooms.id", ondelete="CASCADE"),
                                                           index=True)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    passage_visibility: Mapped[str] = mapped_column(String(20), nullable=False, default="full",
                                                    server_default="full")
    retention_days: Mapped[int | None] = mapped_column(Integer)
    source_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    indexed_source_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    indexing_status: Mapped[str] = mapped_column(String(20), nullable=False, default="idle", server_default="idle")
    last_indexed_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    updated_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint(
            "repository_type in ('teacher_reference','previous_submissions','institution_owned',"
            "'open_access_research','public_domain','licensed_web')", name="type_valid"),
        CheckConstraint("scope in ('institution','classroom','owner')", name="scope_valid"),
        CheckConstraint("scope <> 'classroom' OR classroom_id IS NOT NULL", name="classroom_scope_has_classroom"),
        CheckConstraint("passage_visibility in ('full','match_only')", name="passage_visibility_valid"),
        CheckConstraint("status in ('active','archived','inactive')", name="status_valid"),
        CheckConstraint("retention_days IS NULL OR retention_days > 0", name="retention_days_positive"),
    )


class RepositoryPermission(Base):
    """Explicit grant on a repository to a classroom's teachers or to one user.
    'match' = may use the repository's sources for matching; 'view' = may also read source passages."""

    __tablename__ = "repository_permissions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    repository_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_repositories.id", ondelete="CASCADE"),
                                                     nullable=False, index=True)
    classroom_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("classrooms.id", ondelete="CASCADE"),
                                                           index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    permission: Mapped[str] = mapped_column(String(10), nullable=False)
    granted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint("permission in ('match','view')", name="permission_valid"),
        CheckConstraint("(classroom_id IS NULL) <> (user_id IS NULL)", name="one_grantee"),
        UniqueConstraint("repository_id", "classroom_id", "user_id", name="uq_repository_grant"),
    )


class Source(Base):
    """A source document in a repository. Metadata is only what was supplied or extracted —
    never invented. ``fulltext_available`` is false for metadata-only records."""

    __tablename__ = "sources"
    id: Mapped[uuid.UUID] = _uuid_pk()
    repository_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_repositories.id", ondelete="CASCADE"),
                                                     nullable=False, index=True)
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    source_kind: Mapped[str] = mapped_column(String(30), nullable=False, default="reference")
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    author: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    doi: Mapped[str | None] = mapped_column(String(300))
    publication_date: Mapped[str | None] = mapped_column(String(10))  # ISO date or year as supplied
    retrieval_date: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    license: Mapped[str | None] = mapped_column(String(300))
    original_language: Mapped[str | None] = mapped_column(String(16))
    fulltext_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), index=True)  # sha256 of the stored file
    metadata_provenance: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    extraction_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    origin_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"),
                                                                 index=True)
    duplicate_of_source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint("source_kind in ('reference','template','teacher_material','submission','web_page',"
                        "'publication')", name="kind_valid"),
    )


class SourceVersion(Base):
    __tablename__ = "source_versions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), nullable=False,
                                                 index=True)
    repository_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_repositories.id", ondelete="CASCADE"),
                                                     nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    document_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), index=True)
    indexing_status: Mapped[str] = mapped_column(String(20), nullable=False, default=IndexingStatus.PENDING)
    indexing_error: Mapped[str | None] = mapped_column(String(60))
    fingerprint_config_id: Mapped[int | None] = mapped_column(ForeignKey("fingerprint_configs.id"))
    token_count: Mapped[int | None] = mapped_column(Integer)
    fingerprint_count: Mapped[int | None] = mapped_column(Integer)
    normalized_sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    search_config: Mapped[str | None] = mapped_column(String(20))  # PostgreSQL text-search configuration
    search_vector: Mapped[Any | None] = mapped_column(TSVECTOR)
    indexed_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (
        UniqueConstraint("source_id", "version_number", name="uq_source_version_number"),
        CheckConstraint("indexing_status in ('pending','indexing','indexed','failed','metadata_only','duplicate',"
                        "'not_indexable')", name="indexing_status_valid"),
        Index("ix_source_versions_search_vector", "search_vector", postgresql_using="gin"),
    )


class FingerprintConfigRow(Base):
    __tablename__ = "fingerprint_configs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    config_version: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _ts()


class SourceFingerprint(Base):
    """Inverted index entry: one winnowed fingerprint of one indexed source version."""

    __tablename__ = "source_fingerprints"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    config_id: Mapped[int] = mapped_column(ForeignKey("fingerprint_configs.id"), nullable=False)
    hash: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_versions.id", ondelete="CASCADE"),
                                                         nullable=False, index=True)
    repository_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_repositories.id", ondelete="CASCADE"),
                                                     nullable=False)
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False)
    token_pos: Mapped[int] = mapped_column(Integer, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = (Index("ix_source_fingerprints_lookup", "config_id", "hash", "repository_id"),)


class SourceMinhash(Base):
    __tablename__ = "source_minhash"
    source_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_versions.id", ondelete="CASCADE"),
                                                         primary_key=True)
    config_version: Mapped[str] = mapped_column(String(120), primary_key=True)
    repository_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_repositories.id", ondelete="CASCADE"),
                                                     nullable=False)
    signature: Mapped[list[int]] = mapped_column(ARRAY(BigInteger), nullable=False)
    shingle_count: Mapped[int] = mapped_column(Integer, nullable=False)


class SourceLshBand(Base):
    __tablename__ = "source_lsh_bands"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_versions.id", ondelete="CASCADE"),
                                                         nullable=False, index=True)
    repository_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_repositories.id", ondelete="CASCADE"),
                                                     nullable=False)
    config_version: Mapped[str] = mapped_column(String(120), nullable=False)
    band: Mapped[int] = mapped_column(Integer, nullable=False)
    bucket: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (Index("ix_source_lsh_lookup", "config_version", "band", "bucket"),)


class SourceEmbedding(Base):
    """Reserved for validated multilingual embedding models (none installed). Stored as REAL[];
    see docs/SIMILARITY_ENGINE.md for the pgvector migration path."""

    __tablename__ = "source_embeddings"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_versions.id", ondelete="CASCADE"),
                                                         nullable=False, index=True)
    model_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_registry_entries.id", ondelete="CASCADE"),
                                                nullable=False)
    chunk_start: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_end: Mapped[int] = mapped_column(Integer, nullable=False)
    vector: Mapped[list[float]] = mapped_column(ARRAY(REAL), nullable=False)


class SimilarityRun(Base):
    __tablename__ = "similarity_runs"
    id: Mapped[uuid.UUID] = _uuid_pk()
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("analysis_jobs.id", ondelete="SET NULL"))
    analysis_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("analysis_runs.id", ondelete="SET NULL"))
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    mode: Mapped[str] = mapped_column(String(30), nullable=False)  # repositories | documents
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="QUEUED")
    engine_version: Mapped[str] = mapped_column(String(60), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    scope: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    coverage: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    document_word_count: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(60))
    stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stale_reason: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = _ts()
    completed_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)

    __table_args__ = (
        CheckConstraint("status in ('QUEUED','RUNNING','COMPLETED','PARTIAL','FAILED','CANCELLED')",
                        name="status_valid"),
        CheckConstraint("mode in ('repositories','documents')", name="mode_valid"),
    )


class SimilarityMatch(Base):
    """Raw, immutable evidence: one verified passage match. Exactly one of ``source_version_id``
    (indexed source) or ``compared_version_id`` (direct document comparison) is set."""

    __tablename__ = "similarity_matches"
    id: Mapped[uuid.UUID] = _uuid_pk()
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("similarity_runs.id", ondelete="CASCADE"), nullable=False,
                                              index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"), index=True)
    source_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("source_versions.id", ondelete="CASCADE"), index=True)
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("source_repositories.id", ondelete="CASCADE"), index=True)
    compared_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), index=True)
    source_role: Mapped[str] = mapped_column(String(30), nullable=False, default="reference")
    q_tok_start: Mapped[int] = mapped_column(Integer, nullable=False)
    q_tok_end: Mapped[int] = mapped_column(Integer, nullable=False)
    q_char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    q_char_end: Mapped[int] = mapped_column(Integer, nullable=False)
    s_tok_start: Mapped[int] = mapped_column(Integer, nullable=False)
    s_tok_end: Mapped[int] = mapped_column(Integer, nullable=False)
    s_char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    s_char_end: Mapped[int] = mapped_column(Integer, nullable=False)
    matched_words: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[float | None] = mapped_column(Float)
    alignment: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    quote_status: Mapped[str] = mapped_column(String(20), nullable=False)
    citation_status: Mapped[str] = mapped_column(String(20), nullable=False)
    citation_association: Mapped[str] = mapped_column(String(20), nullable=False)
    match_group: Mapped[int] = mapped_column(Integer, nullable=False)
    attribution: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    __table_args__ = (
        CheckConstraint("kind in ('exact','approximate')", name="kind_valid"),
        CheckConstraint("(source_version_id IS NULL) <> (compared_version_id IS NULL)", name="one_target"),
        CheckConstraint("match_group between 1 and 5", name="group_valid"),
        CheckConstraint("q_char_start >= 0 AND q_char_end > q_char_start AND s_char_end > s_char_start",
                        name="offsets_valid"),
    )


class SimilarityReportRevision(Base):
    """A report computed from a run's immutable evidence under one filter configuration."""

    __tablename__ = "similarity_report_revisions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("similarity_runs.id", ondelete="CASCADE"), nullable=False,
                                              index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(40), nullable=False, default="initial")
    filters: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    filtered_similarity: Mapped[float | None] = mapped_column(Float)
    raw_similarity: Mapped[float | None] = mapped_column(Float)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (
        UniqueConstraint("run_id", "revision", name="uq_report_revision"),
        CheckConstraint("filtered_similarity IS NULL OR (filtered_similarity >= 0 AND filtered_similarity <= 100)",
                        name="filtered_range"),
        CheckConstraint("raw_similarity IS NULL OR (raw_similarity >= 0 AND raw_similarity <= 100)",
                        name="raw_range"),
    )


class SimilarityExclusionConfig(Base):
    """Default report filters for an assignment (or institution-wide when assignment is null)."""

    __tablename__ = "similarity_exclusion_configs"
    id: Mapped[uuid.UUID] = _uuid_pk()
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    assignment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"),
                                                            unique=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = _ts()


class CitationAnnotation(Base):
    __tablename__ = "citation_annotations"
    id: Mapped[uuid.UUID] = _uuid_pk()
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    recognizer_version: Mapped[str] = mapped_column(String(20), nullable=False)
    annotation_type: Mapped[str] = mapped_column(String(20), nullable=False)  # citation | quotation | bibliography
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence: Mapped[str] = mapped_column(String(10), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    __table_args__ = (
        CheckConstraint("annotation_type in ('citation','quotation','bibliography')", name="type_valid"),
        CheckConstraint("start_offset >= 0 AND end_offset >= start_offset", name="offsets_valid"),
    )


class IntegrityInspection(Base):
    __tablename__ = "integrity_inspections"
    id: Mapped[uuid.UUID] = _uuid_pk()
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    inspector_version: Mapped[str] = mapped_column(String(20), nullable=False)
    confusables_version: Mapped[str] = mapped_column(String(20), nullable=False)
    coverage: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    flag_count: Mapped[int] = mapped_column(Integer, nullable=False)
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()


class IntegrityFlag(Base):
    __tablename__ = "integrity_flags"
    id: Mapped[uuid.UUID] = _uuid_pk()
    inspection_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("integrity_inspections.id", ondelete="CASCADE"),
                                                     nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)
    start_offset: Mapped[int | None] = mapped_column(Integer)
    end_offset: Mapped[int | None] = mapped_column(Integer)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    legitimate_explanations: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    __table_args__ = (CheckConstraint("severity in ('info','review')", name="severity_valid"),)


# --------------------------------------------------------------------------- governance


class AuditEvent(Base):
    """Security/privacy audit trail. Never contains document text."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = _ts()
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    institution_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("institutions.id", ondelete="SET NULL"),
                                                             index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(20), nullable=False, default="success")
    ip_hash: Mapped[str | None] = mapped_column(String(64))
    request_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


class AppConfig(Base):
    __tablename__ = "app_config"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = _ts()
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class RetentionPolicy(Base):
    __tablename__ = "retention_policies"
    id: Mapped[uuid.UUID] = _uuid_pk()
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    applies_to: Mapped[str] = mapped_column(String(40), nullable=False, default="documents")
    retain_days: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False, default="delete")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint("retain_days > 0", name="retain_days_positive"),
        CheckConstraint("action in ('delete')", name="action_valid"),
    )


class StorageDeletion(Base):
    """Outbox of storage objects whose database records were deleted; purged after commit
    and retried by the maintenance task until the object is gone."""

    __tablename__ = "storage_deletions"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    requested_at: Mapped[datetime] = _ts()
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String(200))


# --------------------------------------------------------------------------- AI-writing analysis (Phase 3)


AI_RESULT_STATUSES = ("queued", "running", "available", "inconclusive", "unsupported_language", "text_too_short",
                      "insufficient_data", "model_unavailable", "failed", "cancelled")


class AiWritingResult(Base):
    """One AI-writing analysis of a document version. ``summary`` is non-null only for the
    statuses ``available`` and ``inconclusive``; every other status carries its reason code and
    explanation and no numbers. Kept separate from similarity results (no shared scores)."""

    __tablename__ = "ai_writing_results"
    id: Mapped[uuid.UUID] = _uuid_pk()
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("analysis_jobs.id", ondelete="SET NULL"))
    analysis_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("analysis_runs.id", ondelete="SET NULL"))
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    model_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_registry_entries.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="queued")
    reason_code: Mapped[str | None] = mapped_column(String(60))
    engine_version: Mapped[str] = mapped_column(String(60), nullable=False)
    language: Mapped[str | None] = mapped_column(String(16))
    qualifying_words: Mapped[int | None] = mapped_column(Integer)
    analyzed_words: Mapped[int | None] = mapped_column(Integer)
    model_info: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    explanation: Mapped[str | None] = mapped_column(Text)
    limitations: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    error_code: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = _ts()
    completed_at: Mapped[datetime | None] = _ts(nullable=True, default_now=False)

    __table_args__ = (
        CheckConstraint("status in (" + ",".join(f"'{s}'" for s in AI_RESULT_STATUSES) + ")", name="status_valid"),
        CheckConstraint("summary IS NULL OR status in ('available','inconclusive')", name="summary_only_when_analyzed"),
    )


class AiWindowPrediction(Base):
    """A window of a document version (layer-B offsets) and its calibrated probability of
    belonging to the model's AI-generated training class; null when the window was excluded."""

    __tablename__ = "ai_window_predictions"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    result_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ai_writing_results.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    probability: Mapped[float | None] = mapped_column(Float)
    label: Mapped[str] = mapped_column(String(20), nullable=False)
    excluded_reason: Mapped[str | None] = mapped_column(String(40))

    __table_args__ = (
        UniqueConstraint("result_id", "seq", name="uq_ai_window_result_seq"),
        CheckConstraint("start_offset >= 0 AND end_offset > start_offset", name="offsets_valid"),
        CheckConstraint("label in ('ai_consistent','inconclusive','not_flagged','excluded')", name="label_valid"),
        CheckConstraint("(label = 'excluded') = (probability IS NULL)", name="probability_iff_analyzed"),
        CheckConstraint("probability IS NULL OR (probability >= 0 AND probability <= 1)", name="probability_range"),
    )


# --------------------------------------------------------------------------- reporting platform (Phase 4)


REVIEW_STATUSES = ("not_reviewed", "in_review", "reviewed", "clarification_requested", "dismissed")
REVIEW_ENTRY_KINDS = ("note", "clarification_request", "student_explanation", "correction", "context")


class TeacherReview(Base):
    """A reviewer's private review state for one document version. Only its author can read it;
    it never changes any analysis result and triggers no action (docs/TEACHER_WORKFLOW.md)."""

    __tablename__ = "teacher_reviews"
    id: Mapped[uuid.UUID] = _uuid_pk()
    document_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    institution_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("institutions.id", ondelete="CASCADE"),
                                                      nullable=False, index=True)
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
                                                        index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="not_reviewed")
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()

    __table_args__ = (
        UniqueConstraint("document_version_id", "reviewer_user_id", name="uq_review_version_reviewer"),
        CheckConstraint("status in (" + ",".join(f"'{s}'" for s in REVIEW_STATUSES) + ")", name="status_valid"),
    )


class TeacherReviewEntry(Base):
    """One note of a review, optionally anchored to a passage (layer-B offsets of the review's
    document version) and to an engine's result."""

    __tablename__ = "teacher_review_entries"
    id: Mapped[uuid.UUID] = _uuid_pk()
    review_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teacher_reviews.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    engine: Mapped[str | None] = mapped_column(String(30))  # similarity | ai_writing | integrity
    target_ref: Mapped[str | None] = mapped_column(String(64))  # match id, window seq, flag id
    start_offset: Mapped[int | None] = mapped_column(Integer)
    end_offset: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint("kind in (" + ",".join(f"'{s}'" for s in REVIEW_ENTRY_KINDS) + ")", name="kind_valid"),
        CheckConstraint("engine IS NULL OR engine in ('similarity','ai_writing','integrity')", name="engine_valid"),
        CheckConstraint("(start_offset IS NULL) = (end_offset IS NULL)", name="offsets_paired"),
        CheckConstraint("start_offset IS NULL OR (start_offset >= 0 AND end_offset > start_offset)",
                        name="offsets_valid"),
        CheckConstraint("char_length(body) between 1 and 5000", name="body_length"),
    )


class UserPreference(Base):
    """Per-user interface and workflow defaults. Interface language lives on ``users``."""

    __tablename__ = "user_preferences"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    theme: Mapped[str] = mapped_column(String(10), nullable=False, default="system")
    default_analyses: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    default_repository_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    default_retention_days: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint("theme in ('system','light','dark')", name="theme_valid"),
        CheckConstraint("default_retention_days IS NULL OR default_retention_days between 1 and 3650",
                        name="retention_range"),
    )
