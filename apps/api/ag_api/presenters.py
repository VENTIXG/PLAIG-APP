"""ORM -> API model conversion."""

from __future__ import annotations

from ag_core.models import AnalysisJob, AuthSession, Document, DocumentVersion, Submission, User
from ag_core.services.jobs import progress
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import schemas


def me_out(user: User) -> dict:
    return {
        "user": schemas.UserOut.model_validate(user),
        "memberships": [
            schemas.MembershipOut(institution_id=m.institution_id, institution_name=m.institution.name,
                                  institution_slug=m.institution.slug, role=m.role.code, status=m.status)
            for m in user.memberships
        ],
    }


def session_expiry(db: Session, session_id) -> object:
    sess = db.get(AuthSession, session_id)
    return sess.expires_at if sess else None


def job_out(job: AnalysisJob) -> schemas.JobOut:
    err = None
    if job.error_code:
        detail = job.error_detail or {}
        err = schemas.JobError(code=job.error_code, message=detail.get("message"), retryable=detail.get("retryable"))
    return schemas.JobOut(
        id=job.id, job_type=job.job_type, document_version_id=job.document_version_id, status=job.status,
        progress=schemas.JobProgress(**progress(job)), attempts=job.attempts, max_attempts=job.max_attempts,
        manual_retries=job.manual_retries, cancel_requested=job.cancel_requested, error=err,
        queued_at=job.queued_at, started_at=job.started_at, finished_at=job.finished_at,
        stages=[schemas.JobStageOut.model_validate(s) for s in job.stages
                if s.attempt == job.attempts and job.status != "QUEUED"],
    )


def version_out(v: DocumentVersion) -> schemas.VersionOut:
    lang = None
    if v.language:
        lang = schemas.LanguageOut(**{k: v.language[k] for k in schemas.LanguageOut.model_fields if k in v.language})
    return schemas.VersionOut(
        id=v.id, version_number=v.version_number, original_filename=v.original_filename,
        detected_format=v.detected_format, detected_mime=v.detected_mime, declared_mime=v.declared_mime,
        size_bytes=v.size_bytes, sha256=v.sha256, processing_status=v.processing_status,
        extraction_status=v.extraction_status, extractor=v.extractor, page_count=v.page_count,
        word_count=v.word_count, char_count=v.char_count, language=lang,
        warnings=[schemas.ExtractionWarningOut(**w) for w in (v.extraction_warnings or [])],
        processed_at=v.processed_at, created_at=v.created_at,
    )


def document_out(db: Session, doc: Document) -> schemas.DocumentOut:
    from ag_core.services.documents import latest_job, latest_version

    v = latest_version(db, doc.id)
    job = latest_job(db, v.id)
    sub = db.execute(select(Submission).where(Submission.document_id == doc.id)).scalar_one_or_none()
    return schemas.DocumentOut(
        id=doc.id, institution_id=doc.institution_id, classroom_id=doc.classroom_id, owner_user_id=doc.owner_user_id,
        title=doc.title, source_type=doc.source_type, duplicate_of_document_id=doc.duplicate_of_document_id,
        created_at=doc.created_at, retention_until=doc.retention_until, version=version_out(v),
        job=job_out(job) if job else None,
        submission=schemas.SubmissionOut.model_validate(sub) if sub else None,
    )
