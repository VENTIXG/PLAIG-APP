"""Document ingestion, retrieval, permanent deletion and retention."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta

from ag_docproc import DocumentFormat, DocumentProcessingError, detect_format, sanitize_filename, validate_claims
from ag_docproc.sniff import CANONICAL_MIME
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import audit
from ..authz import Principal, classroom_role, document_scope, get_assignment, get_classroom, get_document
from ..config import get_settings
from ..db import session_scope, utcnow
from ..errors import Conflict, Forbidden, NotFound, UnsupportedMedia, ValidationFailed
from ..models import (
    AnalysisJob,
    Classroom,
    Document,
    DocumentPurpose,
    DocumentVersion,
    JobStatus,
    JobType,
    RetentionPolicy,
    StorageDeletion,
    Submission,
)
from ..storage import StagedFile, get_storage
from . import teaching
from .jobs import create_processing_job

log = logging.getLogger("academicguard.documents")


@dataclass
class IngestScope:
    institution_id: uuid.UUID | None = None
    classroom_id: uuid.UUID | None = None
    assignment_id: uuid.UUID | None = None
    student_id: uuid.UUID | None = None


@dataclass
class IngestResult:
    document: Document
    version: DocumentVersion
    job: AnalysisJob
    submission: Submission | None


def _resolve_scope(db: Session, p: Principal, scope: IngestScope) -> tuple[uuid.UUID, Classroom | None]:
    classroom = None
    if scope.assignment_id:
        assignment, classroom = get_assignment(db, p, scope.assignment_id)
        if scope.classroom_id and scope.classroom_id != classroom.id:
            raise ValidationFailed("assignment does not belong to the given classroom")
    elif scope.classroom_id:
        classroom = get_classroom(db, p, scope.classroom_id)
    if scope.student_id and not scope.assignment_id:
        raise ValidationFailed("student_id requires assignment_id")
    if classroom is not None:
        if scope.institution_id and scope.institution_id != classroom.institution_id:
            raise ValidationFailed("classroom does not belong to the given institution")
        return classroom.institution_id, classroom
    if scope.institution_id:
        if not p.is_member(scope.institution_id):
            raise NotFound("Institution not found")
        return scope.institution_id, None
    institutions = p.institutions()
    if len(institutions) == 1:
        return institutions[0], None
    if not institutions:
        raise Forbidden("You are not a member of any institution")
    raise ValidationFailed("institution_id is required because you belong to several institutions",
                           code="INSTITUTION_REQUIRED")


def _find_duplicate(db: Session, p: Principal, sha256: str, institution_id: uuid.UUID,
                    assignment_id: uuid.UUID | None, purpose: str = DocumentPurpose.SUBMISSION) -> Document | None:
    """Duplicates are detected only within scopes the uploader can already see (same assignment,
    or the uploader's own documents), so detection never discloses other users' uploads."""
    q = select(Document).join(DocumentVersion, DocumentVersion.document_id == Document.id).where(
        DocumentVersion.sha256 == sha256, Document.institution_id == institution_id,
        Document.purpose == purpose)
    if assignment_id:
        q = q.join(Submission, Submission.document_id == Document.id).where(Submission.assignment_id == assignment_id)
    else:
        q = q.where(Document.owner_user_id == p.id)
    return db.execute(q.limit(1)).scalar_one_or_none()


def ingest(db: Session, p: Principal, staged: StagedFile, *, filename: str | None, declared_mime: str | None,
           title: str | None, scope: IngestScope, source_type: str = "upload", allow_duplicate: bool = False,
           request_id: str | None = None, purpose: str = DocumentPurpose.SUBMISSION) -> IngestResult:
    """Validate a fully-staged upload, store the original and create the document records and
    processing job. The caller commits, then dispatches the job."""
    s = get_settings()
    institution_id, classroom = _resolve_scope(db, p, scope)
    if classroom is not None and classroom.status != "active":
        raise Conflict("Classroom is archived", code="CLASSROOM_ARCHIVED")
    if staged.size == 0:
        raise UnsupportedMedia("The file is empty", code="EMPTY_FILE")

    if source_type == "paste":
        fmt, mime = DocumentFormat.PASTE, CANONICAL_MIME[DocumentFormat.PASTE]
    else:
        try:
            detected = detect_format(staged.path)
            validate_claims(detected, filename, declared_mime)
        except DocumentProcessingError as exc:
            raise UnsupportedMedia(exc.message, code=exc.code, details=exc.detail) from None
        fmt, mime = detected.format, detected.mime

    student = None
    if scope.student_id:
        assert classroom is not None
        student = teaching.ensure_student_in_classroom(db, classroom, scope.student_id)

    duplicate = (_find_duplicate(db, p, staged.sha256, institution_id, scope.assignment_id)
                 if purpose == DocumentPurpose.SUBMISSION else None)  # source duplicates: see repositories
    if duplicate is not None and not allow_duplicate and s.duplicate_policy == "reject":
        raise Conflict("An identical file has already been submitted in this scope", code="DUPLICATE_DOCUMENT",
                       details={"existing_document_id": str(duplicate.id)})

    safe_name = sanitize_filename(filename or ("pasted-text.txt" if source_type == "paste" else None))
    storage = get_storage()
    key = storage.put_file(staged)
    try:
        retention_until = None
        if purpose == DocumentPurpose.SUBMISSION:
            from .preferences import retention_days_for
            days = retention_days_for(db, p.id)
            if days:
                retention_until = utcnow() + timedelta(days=days)
        doc = Document(institution_id=institution_id, owner_user_id=p.id,
                       classroom_id=classroom.id if classroom else None,
                       title=(title or "").strip()[:300] or safe_name, source_type=source_type, purpose=purpose,
                       duplicate_of_document_id=duplicate.id if duplicate else None, retention_until=retention_until)
        db.add(doc)
        db.flush()
        version = DocumentVersion(document_id=doc.id, version_number=1, storage_key=key, original_filename=safe_name,
                                  declared_mime=(declared_mime or None) and declared_mime[:150],
                                  detected_format=str(fmt), detected_mime=mime, size_bytes=staged.size,
                                  sha256=staged.sha256)
        db.add(version)
        db.flush()
        submission = None
        if scope.assignment_id:
            submission = Submission(assignment_id=scope.assignment_id, student_id=student.id if student else None,
                                    document_id=doc.id, submitted_by_user_id=p.id,
                                    attempt_number=teaching.next_attempt_number(db, scope.assignment_id,
                                                                                student.id if student else None))
            db.add(submission)
        job = create_processing_job(db, version, institution_id, p.id)
        audit.record(db, "document.create", actor_id=p.id, institution_id=institution_id, target_type="document",
                     target_id=doc.id, request_id=request_id,
                     details={"format": str(fmt), "size_bytes": staged.size, "source": source_type,
                              "duplicate": duplicate is not None, "purpose": purpose})
        db.flush()
    except Exception:
        storage.delete(key)  # never leave an orphaned original behind
        raise
    return IngestResult(doc, version, job, submission)


def list_documents(db: Session, p: Principal, *, classroom_id: uuid.UUID | None = None,
                   assignment_id: uuid.UUID | None = None, limit: int = 50,
                   offset: int = 0) -> tuple[list[Document], int]:
    q = document_scope(p).where(Document.purpose == DocumentPurpose.SUBMISSION)
    if classroom_id:
        q = q.where(Document.classroom_id == classroom_id)
    if assignment_id:
        q = q.where(Document.id.in_(select(Submission.document_id).where(Submission.assignment_id == assignment_id)))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.execute(q.order_by(Document.created_at.desc()).limit(min(limit, 200)).offset(offset)).scalars().all()
    return list(rows), int(total or 0)


def latest_version(db: Session, document_id: uuid.UUID) -> DocumentVersion:
    v = db.execute(select(DocumentVersion).where(DocumentVersion.document_id == document_id)
                   .order_by(DocumentVersion.version_number.desc()).limit(1)).scalar_one_or_none()
    if v is None:
        raise NotFound("Document has no versions")
    return v


def latest_job(db: Session, version_id: uuid.UUID) -> AnalysisJob | None:
    """The latest document-processing job of a version (similarity and indexing jobs are
    reported through their own resources)."""
    return db.execute(select(AnalysisJob).where(AnalysisJob.document_version_id == version_id,
                                                AnalysisJob.job_type == JobType.DOCUMENT_PROCESSING)
                      .order_by(AnalysisJob.queued_at.desc()).limit(1)).scalar_one_or_none()


def can_delete(db: Session, p: Principal, doc: Document) -> bool:
    if p.is_institution_admin(doc.institution_id) or doc.owner_user_id == p.id:
        return True
    if doc.classroom_id:
        classroom = db.get(Classroom, doc.classroom_id)
        return classroom is not None and classroom_role(db, p, classroom) == "owner"
    return False


def delete_document(db: Session, p: Principal | None, document_id: uuid.UUID, *, reason: str = "user_request",
                    request_id: str | None = None) -> list[str]:
    """Permanently delete a document and everything derived from it.

    Database rows (versions, extracted text, blocks, sentences, qualifying assessments, jobs,
    analysis runs, submissions) are removed by cascading deletes in one transaction; storage
    keys are written to the ``storage_deletions`` outbox in the same transaction and purged
    after commit (and retried by maintenance until gone). Returns the storage keys.
    """
    if p is not None:
        doc = get_document(db, p, document_id)
        if not can_delete(db, p, doc):
            raise Forbidden("Only the owner, the classroom owner or an institution admin can delete this document")
    else:
        doc = db.get(Document, document_id)
        if doc is None:
            raise NotFound("Document not found")
    versions = db.execute(select(DocumentVersion).where(DocumentVersion.document_id == doc.id)).scalars().all()
    keys = [v.storage_key for v in versions]
    version_ids = [v.id for v in versions]
    if version_ids:
        # signal any in-flight worker; its rows disappear with the cascade below
        for job in db.execute(select(AnalysisJob).where(AnalysisJob.document_version_id.in_(version_ids),
                                                        AnalysisJob.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]))
                              ).scalars():
            job.cancel_requested = True
    for key in keys:
        if db.execute(select(StorageDeletion).where(StorageDeletion.storage_key == key)).scalar_one_or_none() is None:
            db.add(StorageDeletion(storage_key=key))
    institution_id = doc.institution_id
    # Similarity evidence derived from this document (as an indexed source or as a compared
    # document) cascades away with it; the runs that relied on it are marked stale.
    from ..models import Source
    from .repositories import mark_runs_stale
    origin_sources = db.execute(select(Source.id, Source.repository_id).where(Source.origin_document_id == doc.id)
                                ).all()
    mark_runs_stale(db, source_ids=[sid for sid, _ in origin_sources], compared_version_ids=version_ids,
                    reason="evidence_deleted")
    db.execute(delete(Document).where(Document.id == doc.id))
    if origin_sources:
        from .indexing import refresh_repository_counts
        db.flush()
        for repo_id in {rid for _, rid in origin_sources}:
            refresh_repository_counts(db, repo_id)
    audit.record(db, "document.delete", actor_id=p.id if p else None, institution_id=institution_id,
                 target_type="document", target_id=document_id, request_id=request_id,
                 details={"reason": reason, "versions": len(version_ids)})
    return keys


def purge_storage(keys: list[str] | None = None, *, limit: int = 500) -> int:
    """Delete stored objects listed in the outbox. Safe to call repeatedly."""
    storage = get_storage()
    purged = 0
    with session_scope() as db:
        q = select(StorageDeletion).with_for_update(skip_locked=True).limit(limit)
        if keys is not None:
            q = q.where(StorageDeletion.storage_key.in_(keys))
        for item in db.execute(q).scalars().all():
            try:
                storage.delete(item.storage_key)
                db.delete(item)
                purged += 1
            except OSError as exc:
                item.attempts += 1
                item.last_error = type(exc).__name__
    return purged


def apply_retention(db: Session) -> list[uuid.UUID]:
    """Delete documents past their institution's active retention policy or their own
    ``retention_until`` date. Returns deleted document ids (caller commits, then purges)."""
    now = utcnow()
    deleted: list[uuid.UUID] = []
    candidates: set[uuid.UUID] = set(db.execute(select(Document.id).where(Document.retention_until.is_not(None),
                                                                            Document.retention_until <= now)).scalars())
    for policy in db.execute(select(RetentionPolicy).where(RetentionPolicy.is_active.is_(True),
                                                           RetentionPolicy.applies_to == "documents")).scalars():
        cutoff = now - timedelta(days=policy.retain_days)
        candidates.update(db.execute(select(Document.id).where(Document.institution_id == policy.institution_id,
                                                               Document.created_at <= cutoff)).scalars())
    for doc_id in sorted(candidates):
        delete_document(db, None, doc_id, reason="retention_policy")
        deleted.append(doc_id)
    return deleted
