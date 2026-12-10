"""Private teacher review of a document (Phase 4). A review belongs to one reviewer and one
document version; only its author can read or change it. Reviews never change analysis results,
never compute anything and trigger no action (no discipline, no grades)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..authz import Principal, get_document
from ..db import utcnow
from ..errors import NotFound, ValidationFailed
from ..models import (
    REVIEW_ENTRY_KINDS,
    REVIEW_STATUSES,
    DocumentText,
    DocumentVersion,
    TeacherReview,
    TeacherReviewEntry,
)
from .documents import latest_version

MAX_ENTRIES_PER_REVIEW = 500


def _version(db: Session, p: Principal, document_id: uuid.UUID) -> tuple[uuid.UUID, DocumentVersion]:
    doc = get_document(db, p, document_id)
    return doc.institution_id, latest_version(db, doc.id)


def get_review(db: Session, p: Principal, document_id: uuid.UUID) -> tuple[DocumentVersion, TeacherReview | None]:
    _, version = _version(db, p, document_id)
    row = db.execute(select(TeacherReview).where(TeacherReview.document_version_id == version.id,
                                                 TeacherReview.reviewer_user_id == p.id)).scalar_one_or_none()
    return version, row


def _ensure(db: Session, p: Principal, document_id: uuid.UUID) -> TeacherReview:
    institution_id, version = _version(db, p, document_id)
    row = db.execute(select(TeacherReview).where(TeacherReview.document_version_id == version.id,
                                                 TeacherReview.reviewer_user_id == p.id)).scalar_one_or_none()
    if row is None:
        row = TeacherReview(document_version_id=version.id, institution_id=institution_id, reviewer_user_id=p.id,
                            status="not_reviewed")
        db.add(row)
        db.flush()
    return row


def set_status(db: Session, p: Principal, document_id: uuid.UUID, status: str,
               request_id: str | None = None) -> TeacherReview:
    if status not in REVIEW_STATUSES:
        raise ValidationFailed("unknown review status", code="INVALID_REVIEW_STATUS",
                               details={"allowed": list(REVIEW_STATUSES)})
    row = _ensure(db, p, document_id)
    row.status = status
    row.updated_at = utcnow()
    audit.record(db, "review.status", actor_id=p.id, institution_id=row.institution_id, target_type="document",
                 target_id=document_id, request_id=request_id, details={"status": status})
    return row


def add_entry(db: Session, p: Principal, document_id: uuid.UUID, *, kind: str, body: str, engine: str | None = None,
              target_ref: str | None = None, start_offset: int | None = None, end_offset: int | None = None,
              request_id: str | None = None) -> TeacherReviewEntry:
    if kind not in REVIEW_ENTRY_KINDS:
        raise ValidationFailed("unknown entry kind", code="INVALID_REVIEW_ENTRY",
                               details={"allowed": list(REVIEW_ENTRY_KINDS)})
    body = (body or "").strip()
    if not body or len(body) > 5000:
        raise ValidationFailed("the note must contain 1 to 5000 characters", code="INVALID_REVIEW_ENTRY")
    if engine is not None and engine not in ("similarity", "ai_writing", "integrity"):
        raise ValidationFailed("unknown engine", code="INVALID_REVIEW_ENTRY")
    row = _ensure(db, p, document_id)
    if (start_offset is None) != (end_offset is None):
        raise ValidationFailed("start_offset and end_offset go together", code="INVALID_REVIEW_ENTRY")
    if start_offset is not None:
        text = db.get(DocumentText, row.document_version_id)
        length = len(text.raw_text) if text else 0
        if not (0 <= start_offset < end_offset <= length):
            raise ValidationFailed("offsets are outside the document text", code="INVALID_REVIEW_ENTRY")
    count = db.scalar(select(func.count()).select_from(TeacherReviewEntry).where(
        TeacherReviewEntry.review_id == row.id))
    if (count or 0) >= MAX_ENTRIES_PER_REVIEW:
        raise ValidationFailed("this review has too many notes", code="REVIEW_ENTRY_LIMIT")
    entry = TeacherReviewEntry(review_id=row.id, kind=kind, body=body, engine=engine,
                               target_ref=(target_ref or None) and target_ref[:64], start_offset=start_offset,
                               end_offset=end_offset)
    db.add(entry)
    if row.status == "not_reviewed":
        row.status = "in_review"
    if kind == "clarification_request":
        row.status = "clarification_requested"
    row.updated_at = utcnow()
    db.flush()
    # the note body is never written to the audit trail
    audit.record(db, "review.entry.create", actor_id=p.id, institution_id=row.institution_id, target_type="document",
                 target_id=document_id, request_id=request_id, details={"kind": kind, "engine": engine})
    return entry


def delete_entry(db: Session, p: Principal, document_id: uuid.UUID, entry_id: uuid.UUID,
                 request_id: str | None = None) -> None:
    _, row = get_review(db, p, document_id)
    entry = db.get(TeacherReviewEntry, entry_id)
    if row is None or entry is None or entry.review_id != row.id:
        raise NotFound("Review note not found")
    db.delete(entry)
    row.updated_at = utcnow()
    audit.record(db, "review.entry.delete", actor_id=p.id, institution_id=row.institution_id, target_type="document",
                 target_id=document_id, request_id=request_id, details={"kind": entry.kind})


def entries_of(db: Session, review: TeacherReview | None) -> list[TeacherReviewEntry]:
    if review is None:
        return []
    return list(db.execute(select(TeacherReviewEntry).where(TeacherReviewEntry.review_id == review.id)
                           .order_by(TeacherReviewEntry.created_at, TeacherReviewEntry.id)).scalars())


def review_dict(db: Session, version: DocumentVersion, review: TeacherReview | None) -> dict:
    return {
        "document_version_id": str(version.id),
        "status": review.status if review else "not_reviewed",
        "updated_at": review.updated_at.isoformat() if review else None,
        "entries": [{"id": str(e.id), "kind": e.kind, "body": e.body, "engine": e.engine, "target_ref": e.target_ref,
                     "start_offset": e.start_offset, "end_offset": e.end_offset,
                     "created_at": e.created_at.isoformat()} for e in entries_of(db, review)],
        "private": True,
    }
