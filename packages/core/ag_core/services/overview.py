"""Overview metrics (Phase 4). Every number is a COUNT over database rows inside the caller's
authorization scope (documents they own, documents of their classrooms, or their institution
when they are an institution admin). No score is aggregated, ranked or combined: the overview
reports workload and system state, never suspicion."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..authz import Principal, document_scope, get_classroom, repository_scope
from ..models import (
    AiWritingResult,
    AnalysisJob,
    Document,
    DocumentPurpose,
    DocumentVersion,
    JobStatus,
    SimilarityRun,
    SourceRepository,
)
from .capabilities import list_capabilities


def _count(db: Session, q) -> int:
    return int(db.scalar(select(func.count()).select_from(q.subquery())) or 0)


def overview(db: Session, p: Principal, *, date_from: datetime | None = None, date_to: datetime | None = None,
             classroom_id: uuid.UUID | None = None) -> dict:
    docs = document_scope(p).where(Document.purpose == DocumentPurpose.SUBMISSION)
    if classroom_id is not None:
        get_classroom(db, p, classroom_id)  # 404 when out of scope
        docs = docs.where(Document.classroom_id == classroom_id)
    if date_from is not None:
        docs = docs.where(Document.created_at >= date_from)
    if date_to is not None:
        docs = docs.where(Document.created_at < date_to)
    doc_ids = docs.with_only_columns(Document.id)
    versions = select(DocumentVersion.id).where(DocumentVersion.document_id.in_(doc_ids))

    def by_status(statuses) -> int:
        return _count(db, select(DocumentVersion.id).where(DocumentVersion.document_id.in_(doc_ids),
                                                          DocumentVersion.processing_status.in_(statuses)))

    jobs = select(AnalysisJob.id).where(AnalysisJob.document_version_id.in_(versions))
    sim = select(SimilarityRun.id).where(SimilarityRun.document_version_id.in_(versions))
    ai = select(AiWritingResult.id).where(AiWritingResult.document_version_id.in_(versions))

    recent = db.execute(docs.order_by(Document.created_at.desc()).limit(8)).scalars().all()
    recent_out = []
    for d in recent:
        v = db.execute(select(DocumentVersion).where(DocumentVersion.document_id == d.id)
                       .order_by(DocumentVersion.version_number.desc()).limit(1)).scalar_one_or_none()
        recent_out.append({"id": str(d.id), "title": d.title, "created_at": d.created_at.isoformat(),
                           "processing_status": v.processing_status if v else None,
                           "word_count": v.word_count if v else None,
                           "language": (v.language or {}).get("primary_language") if v and v.language else None})

    repos = repository_scope(p).where(SourceRepository.status == "active")
    caps = list_capabilities(db)
    return {
        "filters": {"from": date_from.isoformat() if date_from else None,
                    "to": date_to.isoformat() if date_to else None,
                    "classroom_id": str(classroom_id) if classroom_id else None},
        "documents": {
            "total": _count(db, docs),
            "processed": by_status(["processed", "partial"]),
            "processing": by_status(["pending", "processing"]),
            "failed": by_status(["failed"]),
        },
        "jobs": {
            "queued": _count(db, jobs.where(AnalysisJob.status == JobStatus.QUEUED)),
            "running": _count(db, jobs.where(AnalysisJob.status == JobStatus.RUNNING)),
            "failed": _count(db, jobs.where(AnalysisJob.status == JobStatus.FAILED)),
        },
        "analyses": {
            "similarity_completed": _count(db, sim.where(SimilarityRun.status.in_(["COMPLETED", "PARTIAL"]))),
            "similarity_failed": _count(db, sim.where(SimilarityRun.status == "FAILED")),
            "ai_writing_available": _count(db, ai.where(AiWritingResult.status == "available")),
            "ai_writing_inconclusive": _count(db, ai.where(AiWritingResult.status == "inconclusive")),
            "ai_writing_not_analysed": _count(db, ai.where(AiWritingResult.status.in_(
                ["model_unavailable", "insufficient_data", "unsupported_language", "text_too_short"]))),
        },
        "repositories": {"available": _count(db, repos)},
        "recent_documents": recent_out,
        "capabilities": [{"code": c.code, "available": c.available, "category": c.category} for c in caps
                         if c.category in ("ai_writing", "similarity", "integrity", "ocr")],
    }
