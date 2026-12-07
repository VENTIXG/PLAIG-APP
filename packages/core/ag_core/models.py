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
from sqlalchemy.dialects.postgresql import JSONB, UUID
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
    duplicate_of_document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"))
    retention_until: Mapped[datetime | None] = _ts(nullable=True, default_now=False)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = _ts()

    versions: Mapped[list[DocumentVersion]] = relationship(
        back_populates="document", order_by="DocumentVersion.version_number", cascade="all, delete-orphan",
        passive_deletes=True)

    __table_args__ = (CheckConstraint("source_type in ('upload','paste')", name="source_type_valid"),)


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
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="inactive")
    indexing_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = _ts()

    __table_args__ = (
        CheckConstraint(
            "repository_type in ('institutional_submissions','reference_corpus','web','publications')",
            name="type_valid"),
    )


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
