"""Durable document-processing jobs.

State machine: QUEUED -> RUNNING -> COMPLETED | PARTIAL | FAILED | CANCELLED
(RUNNING -> QUEUED on a retryable failure while attempts remain).

Guarantees
* Idempotent execution: terminal jobs are never re-run; derived rows are written in ONE
  transaction (PERSIST stage) that also marks the job terminal, after deleting any rows left
  by an earlier attempt. A crash before that commit leaves no partial results; a crash after
  it leaves a terminal job that is not re-processed.
* Leases: the executing task id is recorded as ``lease_owner`` with a heartbeat. A
  redelivered message for the same task id takes over; a different executor backs off while
  the heartbeat is fresh. ``recover_stale_jobs`` re-queues or fails jobs whose heartbeat
  expired (worker lost).
* Progress is ``stages_completed / stages_total`` from recorded stages — never estimated.
* Cancellation is checked before every stage and inside the PERSIST transaction.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from ag_docproc import (
    DocumentFormat,
    DocumentProcessingError,
    ExtractionStatus,
    OcrConfig,
    QualifyingPolicy,
    SandboxLimits,
    analyze_blocks,
    assess_qualifying_text,
    refine_blocks,
    run_extraction,
)
from ag_language import count_words
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from .. import audit
from ..authz import Principal, get_job
from ..config import get_settings
from ..db import session_scope, utcnow
from ..errors import Conflict
from ..models import (
    TERMINAL_JOB_STATUSES,
    AnalysisJob,
    AnalysisJobStage,
    DocumentBlock,
    DocumentSentence,
    DocumentText,
    DocumentVersion,
    JobStatus,
    JobType,
    ProcessingStatus,
    QualifyingAssessment,
    QualifyingSegment,
)
from ..storage import file_sha256, get_storage

log = logging.getLogger("academicguard.jobs")

STAGES = ("VALIDATE", "EXTRACT", "STRUCTURE", "QUALIFY", "PERSIST")


class _Cancelled(Exception):
    pass


class _Vanished(Exception):
    """The job or its document was deleted while running."""


class _LeaseLost(Exception):
    pass


@dataclass
class JobOutcome:
    status: str  # a JobStatus value, or "RETRY", "MISSING", "BUSY"
    error_code: str | None = None
    followups: list[uuid.UUID] = field(default_factory=list)  # jobs to dispatch after this one


# --------------------------------------------------------------------------- creation / control


def create_processing_job(db: Session, version: DocumentVersion, institution_id: uuid.UUID,
                          requested_by: uuid.UUID | None, *, key_suffix: str = "1") -> AnalysisJob:
    s = get_settings()
    job = AnalysisJob(
        job_type=JobType.DOCUMENT_PROCESSING, document_version_id=version.id, institution_id=institution_id,
        requested_by_user_id=requested_by, idempotency_key=f"process:{version.id}:{key_suffix}",
        status=JobStatus.QUEUED, stages_total=len(STAGES), stages_completed=0, max_attempts=s.job_max_attempts,
        timeout_seconds=s.job_stale_after_seconds,
    )
    db.add(job)
    db.flush()
    return job


def progress(job: AnalysisJob) -> dict[str, Any]:
    return {
        "stages_completed": job.stages_completed,
        "stages_total": job.stages_total,
        "fraction": round(job.stages_completed / job.stages_total, 4) if job.stages_total else None,
        "current_stage": job.current_stage if job.status == JobStatus.RUNNING else None,
    }


def cancel_job(db: Session, p: Principal, job_id: uuid.UUID) -> AnalysisJob:
    job = get_job(db, p, job_id)
    job = db.execute(select(AnalysisJob).where(AnalysisJob.id == job.id).with_for_update()).scalar_one()
    if job.status in TERMINAL_JOB_STATUSES:
        raise Conflict(f"Job is already {job.status}", code="JOB_NOT_CANCELLABLE")
    if job.status == JobStatus.QUEUED:
        _finish_cancelled(db, job)
    else:
        job.cancel_requested = True
    audit.record(db, "job.cancel", actor_id=p.id, institution_id=job.institution_id, target_type="job",
                 target_id=job.id, details={"status_at_request": job.status})
    return job


def retry_job(db: Session, p: Principal, job_id: uuid.UUID) -> AnalysisJob:
    s = get_settings()
    job = get_job(db, p, job_id)
    job = db.execute(select(AnalysisJob).where(AnalysisJob.id == job.id).with_for_update()).scalar_one()
    if job.status not in (JobStatus.FAILED, JobStatus.CANCELLED):
        raise Conflict("Only failed or cancelled jobs can be retried", code="JOB_NOT_RETRYABLE")
    if job.manual_retries >= s.job_max_manual_retries:
        raise Conflict("Manual retry limit reached", code="RETRY_LIMIT_REACHED",
                       details={"limit": s.job_max_manual_retries})
    job.manual_retries += 1
    job.status = JobStatus.QUEUED
    # Attempt numbers stay cumulative so stage history of earlier attempts is preserved;
    # the manual retry grants a fresh automatic-retry budget on top of what was used.
    job.max_attempts = job.attempts + s.job_max_attempts
    job.cancel_requested = False
    job.error_code = None
    job.error_detail = None
    job.stages_completed = 0
    job.current_stage = None
    job.lease_owner = None
    job.finished_at = None
    job.queued_at = utcnow()
    job.dispatched_at = None
    if job.job_type == JobType.DOCUMENT_PROCESSING:
        version = db.get(DocumentVersion, job.document_version_id)
        if version is not None:
            version.processing_status = ProcessingStatus.PENDING
    else:
        _requeue_dependents(db, job)
    audit.record(db, "job.retry", actor_id=p.id, institution_id=job.institution_id, target_type="job",
                 target_id=job.id, details={"manual_retries": job.manual_retries})
    return job


def _finish_cancelled(db: Session, job: AnalysisJob) -> None:
    job.status = JobStatus.CANCELLED
    job.finished_at = utcnow()
    job.lease_owner = None
    job.current_stage = None
    _sync_dependents(db, job, JobStatus.CANCELLED)
    if job.job_type != JobType.DOCUMENT_PROCESSING:
        return
    version = db.get(DocumentVersion, job.document_version_id)
    if version is not None and version.processing_status in (ProcessingStatus.PENDING, ProcessingStatus.PROCESSING):
        version.processing_status = ProcessingStatus.PENDING


# --------------------------------------------------------------------------- execution


def _lock(db: Session, job_id: uuid.UUID) -> AnalysisJob:
    job = db.execute(select(AnalysisJob).where(AnalysisJob.id == job_id).with_for_update()).scalar_one_or_none()
    if job is None:
        raise _Vanished()
    return job


def _begin_stage(job_id: uuid.UUID, seq: int, worker_id: str, stages: tuple[str, ...] = STAGES) -> None:
    with session_scope() as db:
        job = _lock(db, job_id)
        if job.lease_owner != worker_id or job.status != JobStatus.RUNNING:
            raise _LeaseLost()
        if job.cancel_requested:
            raise _Cancelled()
        job.current_stage = stages[seq]
        job.heartbeat_at = utcnow()


def _end_stage(db: Session, job: AnalysisJob, seq: int, started, detail: dict | None = None,
               stages: tuple[str, ...] = STAGES, status: str = "completed") -> None:
    db.add(AnalysisJobStage(job_id=job.id, seq=seq, stage=stages[seq], status=status, attempt=job.attempts,
                            started_at=started, finished_at=utcnow(), detail=detail))
    job.stages_completed = seq + 1
    job.heartbeat_at = utcnow()


def _complete_stage(job_id: uuid.UUID, seq: int, worker_id: str, started, detail: dict | None = None,
                    stages: tuple[str, ...] = STAGES, status: str = "completed") -> None:
    with session_scope() as db:
        job = _lock(db, job_id)
        if job.lease_owner != worker_id:
            raise _LeaseLost()
        _end_stage(db, job, seq, started, detail, stages, status)


class StageRunner:
    """Stage bookkeeping for job types other than document processing. Each stage is recorded
    with its real status (completed | skipped | unavailable) and detail; progress is the number
    of recorded stages."""

    def __init__(self, job_id: uuid.UUID, worker_id: str, stages: tuple[str, ...]) -> None:
        self.job_id = job_id
        self.worker_id = worker_id
        self.stages = stages
        self.seq = 0
        self._t0 = None

    def begin(self, name: str) -> None:
        if self.stages[self.seq] != name:
            raise RuntimeError(f"stage order violated: expected {self.stages[self.seq]}, got {name}")
        self._t0 = utcnow()
        _begin_stage(self.job_id, self.seq, self.worker_id, self.stages)

    def end(self, detail: dict | None = None, status: str = "completed") -> None:
        _complete_stage(self.job_id, self.seq, self.worker_id, self._t0, detail, self.stages, status)
        self.seq += 1

    def begin_in(self, job: AnalysisJob, name: str) -> None:
        """Start a stage inside the caller's transaction (the job row is already locked)."""
        if self.stages[self.seq] != name:
            raise RuntimeError(f"stage order violated: expected {self.stages[self.seq]}, got {name}")
        self._t0 = utcnow()
        job.current_stage = name
        job.heartbeat_at = self._t0

    def end_in(self, db: Session, job: AnalysisJob, detail: dict | None = None, status: str = "completed") -> None:
        """Record the final stage inside the caller's (persisting) transaction."""
        _end_stage(db, job, self.seq, self._t0, detail, self.stages, status)
        self.seq += 1

    def lock_for_persist(self, db: Session) -> AnalysisJob:
        job = _lock(db, self.job_id)
        if job.lease_owner != self.worker_id:
            raise _LeaseLost()
        if job.cancel_requested:
            raise _Cancelled()
        return job


def claim_job(job_id: uuid.UUID, worker_id: str, job_type: str, first_stage: str) -> tuple[JobOutcome | None, dict]:
    """Take the lease on a QUEUED/expired job of ``job_type``. Returns (outcome, ctx): an outcome
    when the job must not run (terminal, missing, busy, cancelled), otherwise None and context."""
    now = utcnow()
    with session_scope() as db:
        job = db.execute(select(AnalysisJob).where(AnalysisJob.id == job_id).with_for_update()).scalar_one_or_none()
        if job is None or job.job_type != job_type:
            return JobOutcome("MISSING"), {}
        if job.status in TERMINAL_JOB_STATUSES:
            return JobOutcome(job.status, job.error_code), {}
        if job.cancel_requested:
            _finish_cancelled(db, job)
            return JobOutcome(JobStatus.CANCELLED), {}
        if (job.status == JobStatus.RUNNING and job.lease_owner != worker_id and job.heartbeat_at is not None
                and job.heartbeat_at > now - timedelta(seconds=job.timeout_seconds)):
            return JobOutcome("BUSY"), {}
        job.status = JobStatus.RUNNING
        job.attempts += 1
        job.started_at = job.started_at or now
        job.lease_owner = worker_id
        job.heartbeat_at = now
        job.stages_completed = 0
        job.current_stage = first_stage
        job.error_code = None
        job.error_detail = None
        return None, {"version_id": job.document_version_id, "institution_id": job.institution_id,
                      "requested_by": job.requested_by_user_id, "attempt": job.attempts,
                      "idempotency_key": job.idempotency_key}


def finish_job(db: Session, job: AnalysisJob, status: str, error_code: str | None = None,
               error_detail: dict | None = None) -> JobOutcome:
    job.status = status
    job.error_code = error_code
    job.error_detail = error_detail
    job.finished_at = utcnow()
    job.current_stage = None
    job.lease_owner = None
    return JobOutcome(status, error_code)


def handle_job_exception(job_id: uuid.UUID, worker_id: str, exc: BaseException) -> JobOutcome:
    """Shared failure handling for stage-based jobs (cancellation, lost lease, errors)."""
    if isinstance(exc, _Cancelled):
        with session_scope() as db:
            try:
                job = _lock(db, job_id)
            except _Vanished:
                return JobOutcome("MISSING")
            _finish_cancelled(db, job)
        return JobOutcome(JobStatus.CANCELLED)
    if isinstance(exc, (_Vanished, _LeaseLost)):
        return JobOutcome("MISSING")
    code = getattr(exc, "code", None)
    if isinstance(code, str) and getattr(exc, "job_error", False):
        return _fail(job_id, worker_id, code, getattr(exc, "message", code), getattr(exc, "detail", None),
                     retryable=bool(getattr(exc, "retryable", False)))
    log.exception("job %s failed unexpectedly (%s)", job_id, type(exc).__name__)
    return _fail(job_id, worker_id, "INTERNAL_ERROR", "unexpected processing error",
                 {"exception": type(exc).__name__}, retryable=True)


class JobError(Exception):
    """A classified, content-free failure of a non-processing job."""

    job_error = True

    def __init__(self, code: str, message: str, detail: dict | None = None, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail or {}
        self.retryable = retryable


def run_job(job_id: uuid.UUID, worker_id: str = "local") -> JobOutcome:
    """Execute any job type; follow-up jobs (e.g. indexing after a source file is processed) are
    created by the runners and dispatched by the caller after commit."""
    with session_scope() as db:
        job_type = db.execute(select(AnalysisJob.job_type).where(AnalysisJob.id == job_id)).scalar_one_or_none()
    if job_type is None:
        return JobOutcome("MISSING")
    if job_type == JobType.DOCUMENT_PROCESSING:
        outcome = run_processing_job(job_id, worker_id)
        from .indexing import after_processing, mark_processing_failed  # local import: avoids a module cycle
        if outcome.status in (JobStatus.COMPLETED, JobStatus.PARTIAL):
            outcome.followups = after_processing(job_id)
        elif outcome.status == JobStatus.FAILED:
            with session_scope() as db:
                job = db.get(AnalysisJob, job_id)
                if job is not None:
                    mark_processing_failed(db, job.document_version_id, outcome.error_code)
        return outcome
    if job_type == JobType.SOURCE_INDEXING:
        from .indexing import run_indexing_job
        return run_indexing_job(job_id, worker_id)
    if job_type == JobType.SIMILARITY_ANALYSIS:
        from .similarity import run_similarity_job
        return run_similarity_job(job_id, worker_id)
    if job_type == JobType.AI_WRITING_ANALYSIS:
        from .ai_writing import run_ai_writing_job
        return run_ai_writing_job(job_id, worker_id)
    return JobOutcome("MISSING")


def run_processing_job(job_id: uuid.UUID, worker_id: str = "local") -> JobOutcome:
    s = get_settings()
    now = utcnow()
    with session_scope() as db:
        job = db.execute(select(AnalysisJob).where(AnalysisJob.id == job_id).with_for_update()).scalar_one_or_none()
        if job is None or job.job_type != JobType.DOCUMENT_PROCESSING:
            return JobOutcome("MISSING")
        if job.status in TERMINAL_JOB_STATUSES:
            return JobOutcome(job.status, job.error_code)
        if job.cancel_requested:
            _finish_cancelled(db, job)
            return JobOutcome(JobStatus.CANCELLED)
        if (job.status == JobStatus.RUNNING and job.lease_owner != worker_id and job.heartbeat_at is not None
                and job.heartbeat_at > now - timedelta(seconds=job.timeout_seconds)):
            return JobOutcome("BUSY")
        version = db.get(DocumentVersion, job.document_version_id)
        if version is None:
            return JobOutcome("MISSING")
        job.status = JobStatus.RUNNING
        job.attempts += 1
        job.started_at = job.started_at or now
        job.lease_owner = worker_id
        job.heartbeat_at = now
        job.stages_completed = 0
        job.current_stage = STAGES[0]
        job.error_code = None
        job.error_detail = None
        version.processing_status = ProcessingStatus.PROCESSING
        ctx = {"version_id": version.id, "storage_key": version.storage_key, "sha256": version.sha256,
               "format": version.detected_format}

    try:
        # VALIDATE: the stored original must exist and be unmodified
        t0 = utcnow()
        _begin_stage(job_id, 0, worker_id)
        storage = get_storage()
        path = storage.local_path(ctx["storage_key"])
        if not storage.exists(ctx["storage_key"]):
            raise DocumentProcessingError("stored original file is missing", detail={"stage": "VALIDATE"})
        if file_sha256(path) != ctx["sha256"]:
            raise DocumentProcessingError("stored original failed checksum verification", detail={"stage": "VALIDATE"})
        _complete_stage(job_id, 0, worker_id, t0)

        # EXTRACT (sandboxed)
        t0 = utcnow()
        _begin_stage(job_id, 1, worker_id)
        result = run_extraction(
            path, DocumentFormat(ctx["format"]), max_pages=s.max_pages, max_text_chars=s.max_text_chars,
            ocr=OcrConfig(enabled=s.ocr_enabled, command=s.ocr_command, languages=s.ocr_languages, dpi=s.ocr_dpi),
            limits=SandboxLimits(memory_bytes=s.extraction_memory_mb * 1024 * 1024,
                                 cpu_seconds=s.extraction_cpu_seconds,
                                 wall_seconds=s.extraction_wall_seconds),
            isolate=s.extraction_isolation,
        )
        _complete_stage(job_id, 1, worker_id, t0, {"extraction_status": str(result.status),
                                                   "blocks": len(result.blocks), "pages": result.page_count})

        # STRUCTURE
        t0 = utcnow()
        _begin_stage(job_id, 2, worker_id)
        refine_blocks(result.blocks)
        lang_profile, block_langs, sentences = analyze_blocks(result.raw_text, result.blocks)
        _complete_stage(job_id, 2, worker_id, t0, {"sentences": len(sentences)})

        # QUALIFY
        t0 = utcnow()
        _begin_stage(job_id, 3, worker_id)
        policy = QualifyingPolicy(min_words=s.ai_min_qualifying_words, max_words=s.ai_max_qualifying_words,
                                  supported_languages=s.ai_languages)
        qualification = assess_qualifying_text(result.blocks, block_langs, lang_profile.primary_language,
                                               result.status, policy)
        _complete_stage(job_id, 3, worker_id, t0, {"status": str(qualification.status)})

        # PERSIST (single transaction)
        _begin_stage(job_id, 4, worker_id)
        return _persist(job_id, worker_id, ctx["version_id"], result, lang_profile, block_langs, sentences,
                        qualification)
    except _Cancelled:
        with session_scope() as db:
            try:
                job = _lock(db, job_id)
            except _Vanished:
                return JobOutcome("MISSING")
            _finish_cancelled(db, job)
        return JobOutcome(JobStatus.CANCELLED)
    except (_Vanished, _LeaseLost):
        return JobOutcome("MISSING")
    except DocumentProcessingError as exc:
        return _fail(job_id, worker_id, exc.code, exc.message, exc.detail, retryable=exc.retryable)
    except Exception as exc:  # noqa: BLE001 - unexpected: record without content, allow bounded retry
        log.exception("job %s failed unexpectedly (%s)", job_id, type(exc).__name__)
        return _fail(job_id, worker_id, "INTERNAL_ERROR", "unexpected processing error",
                     {"exception": type(exc).__name__}, retryable=True)


def _persist(job_id, worker_id, version_id, result, lang_profile, block_langs, sentences, qualification) -> JobOutcome:
    t0 = utcnow()
    with session_scope() as db:
        job = _lock(db, job_id)
        if job.lease_owner != worker_id:
            raise _LeaseLost()
        if job.cancel_requested:
            raise _Cancelled()
        version = db.get(DocumentVersion, version_id, with_for_update=True)
        if version is None:
            raise _Vanished()
        # remove anything an earlier, interrupted attempt may have committed (defensive: by design
        # nothing is committed before this transaction)
        old_assessments = select(QualifyingAssessment.id).where(QualifyingAssessment.version_id == version_id)
        db.execute(delete(QualifyingSegment).where(QualifyingSegment.assessment_id.in_(old_assessments)))
        db.execute(delete(QualifyingAssessment).where(QualifyingAssessment.version_id == version_id))
        db.execute(delete(DocumentSentence).where(DocumentSentence.version_id == version_id))
        db.execute(delete(DocumentBlock).where(DocumentBlock.version_id == version_id))
        db.execute(delete(DocumentText).where(DocumentText.version_id == version_id))

        db.add(DocumentText(version_id=version_id, raw_text=result.raw_text,
                            text_sha256=hashlib.sha256(result.raw_text.encode("utf-8")).hexdigest()))
        block_ids = [uuid.uuid4() for _ in result.blocks]
        if result.blocks:
            db.execute(insert(DocumentBlock), [
                {"id": block_ids[i], "version_id": version_id, "seq": i, "block_type": str(b.block_type),
                 "start_offset": b.start, "end_offset": b.end, "page_number": b.page_number,
                 "paragraph_index": b.paragraph_index, "section_path": b.section_path, "bbox": b.bbox,
                 "extraction_method": b.extraction_method, "quality": b.quality,
                 "language": block_langs[i].language, "language_confidence": block_langs[i].confidence,
                 "word_count": block_langs[i].word_count, "block_metadata": b.metadata}
                for i, b in enumerate(result.blocks)])
        if sentences:
            db.execute(insert(DocumentSentence), [
                {"id": uuid.uuid4(), "version_id": version_id, "block_id": block_ids[sn.block_index], "seq": sn.seq,
                 "start_offset": sn.start, "end_offset": sn.end, "word_count": sn.word_count,
                 "language": sn.language, "language_confidence": sn.language_confidence}
                for sn in sentences])
        assessment = QualifyingAssessment(
            version_id=version_id, policy_version=qualification.policy["version"], status=str(qualification.status),
            eligible=qualification.eligible, qualifying_word_count=qualification.qualifying_word_count,
            total_word_count=qualification.total_word_count, excluded_word_count=qualification.excluded_word_count,
            primary_language=qualification.primary_language, policy=qualification.policy,
            exclusion_summary=qualification.exclusion_summary)
        db.add(assessment)
        db.flush()
        if qualification.segments:
            db.execute(insert(QualifyingSegment), [
                {"id": uuid.uuid4(), "assessment_id": assessment.id, "block_id": block_ids[sg.block_index],
                 "start_offset": sg.start, "end_offset": sg.end, "word_count": sg.word_count,
                 "qualifying": sg.qualifying, "exclusion_reason": sg.reason}
                for sg in qualification.segments])

        s = get_settings()
        warnings = [w.__dict__ for w in result.warnings]
        words = count_words(result.raw_text)
        if 0 < words < s.min_document_words:
            warnings.append({"code": "BELOW_MINIMUM_WORDS", "message":
                             f"document has {words} words; similarity matching will require at least "
                             f"{s.min_document_words}", "page": None, "detail": {}})
        version.extraction_status = str(result.status)
        version.extractor = f"{result.extractor}/{result.extractor_version}"
        version.page_count = result.page_count
        version.word_count = words
        version.char_count = len(result.raw_text)
        version.language = lang_profile.to_dict()
        version.extraction_warnings = warnings
        version.extraction_metadata = result.metadata
        version.pages = [p.__dict__ for p in result.pages]
        version.processed_at = utcnow()

        if result.status == ExtractionStatus.NO_TEXT:
            final = JobStatus.FAILED
            job.error_code = "NO_EXTRACTABLE_TEXT"
            job.error_detail = {"message": "no text could be extracted from the document",
                                "warnings": sorted({w["code"] for w in warnings})}
            version.processing_status = ProcessingStatus.FAILED
        elif result.status == ExtractionStatus.PARTIAL:
            final = JobStatus.PARTIAL
            version.processing_status = ProcessingStatus.PARTIAL
        else:
            final = JobStatus.COMPLETED
            version.processing_status = ProcessingStatus.PROCESSED
        _end_stage(db, job, 4, t0, {"blocks": len(result.blocks), "sentences": len(sentences)})
        job.status = final
        job.finished_at = utcnow()
        job.current_stage = None
        job.lease_owner = None
    return JobOutcome(final, job.error_code)


def _fail(job_id, worker_id, code: str, message: str, detail: dict | None, *, retryable: bool) -> JobOutcome:
    with session_scope() as db:
        try:
            job = _lock(db, job_id)
        except _Vanished:
            return JobOutcome("MISSING")
        if job.lease_owner != worker_id or job.status != JobStatus.RUNNING:
            return JobOutcome("MISSING")
        db.add(AnalysisJobStage(job_id=job.id, seq=job.stages_completed, stage=job.current_stage or "UNKNOWN",
                                status="failed", attempt=job.attempts, finished_at=utcnow(),
                                detail={"error_code": code}))
        job.error_code = code
        job.error_detail = {"message": message, **(detail or {}), "retryable": retryable}
        job.lease_owner = None
        job.current_stage = None
        is_processing = job.job_type == JobType.DOCUMENT_PROCESSING
        version = db.get(DocumentVersion, job.document_version_id) if is_processing else None
        if retryable and job.attempts < job.max_attempts and not job.cancel_requested:
            job.status = JobStatus.QUEUED
            job.dispatched_at = None
            if version is not None:
                version.processing_status = ProcessingStatus.PENDING
            log.warning("job %s attempt %s failed with %s; will retry", job_id, job.attempts, code)
            return JobOutcome("RETRY", code)
        job.status = JobStatus.FAILED
        job.finished_at = utcnow()
        _sync_dependents(db, job, JobStatus.FAILED)
        if version is not None:
            version.processing_status = ProcessingStatus.FAILED
        log.warning("job %s failed with %s", job_id, code)
        return JobOutcome(JobStatus.FAILED, code)


def _sync_dependents(db: Session, job: AnalysisJob, status: str) -> None:
    """Mirror a terminal failure/cancellation onto rows owned by the job (similarity runs,
    source versions being indexed) so they never stay 'running' forever."""
    if job.job_type == JobType.SIMILARITY_ANALYSIS:
        from ..models import SimilarityRun
        for run in db.execute(select(SimilarityRun).where(SimilarityRun.job_id == job.id)).scalars():
            if run.status in ("QUEUED", "RUNNING"):
                run.status = status
                run.error_code = job.error_code
    elif job.job_type == JobType.AI_WRITING_ANALYSIS:
        from ..models import AiWritingResult
        for row in db.execute(select(AiWritingResult).where(AiWritingResult.job_id == job.id)).scalars():
            if row.status in ("queued", "running"):
                row.status = "cancelled" if status == JobStatus.CANCELLED else "failed"
                row.error_code = job.error_code
                row.summary = None
    elif job.job_type == JobType.SOURCE_INDEXING:
        from ..models import IndexingStatus, SourceVersion
        from .indexing import source_version_id_of
        for sv in db.execute(select(SourceVersion).where(
                SourceVersion.id == source_version_id_of(job.idempotency_key))).scalars():
            if sv.indexing_status in (IndexingStatus.PENDING, IndexingStatus.INDEXING):
                sv.indexing_status = IndexingStatus.FAILED if status == JobStatus.FAILED else IndexingStatus.PENDING
                sv.indexing_error = job.error_code


def _requeue_dependents(db: Session, job: AnalysisJob) -> None:
    if job.job_type == JobType.SIMILARITY_ANALYSIS:
        from ..models import SimilarityRun
        for run in db.execute(select(SimilarityRun).where(SimilarityRun.job_id == job.id)).scalars():
            run.status = "QUEUED"
            run.error_code = None
    elif job.job_type == JobType.AI_WRITING_ANALYSIS:
        from ..models import AiWritingResult
        for row in db.execute(select(AiWritingResult).where(AiWritingResult.job_id == job.id)).scalars():
            if row.status in ("failed", "cancelled", "running"):
                row.status = "queued"
                row.error_code = None
    elif job.job_type == JobType.SOURCE_INDEXING:
        from ..models import IndexingStatus, SourceVersion
        from .indexing import source_version_id_of
        for sv in db.execute(select(SourceVersion).where(
                SourceVersion.id == source_version_id_of(job.idempotency_key))).scalars():
            if sv.indexing_status == IndexingStatus.FAILED:
                sv.indexing_status = IndexingStatus.PENDING
                sv.indexing_error = None


# --------------------------------------------------------------------------- recovery


def recover_stale_jobs(db: Session) -> dict[str, list[uuid.UUID]]:
    """Re-queue jobs whose worker vanished; return job ids needing dispatch."""
    s = get_settings()
    now = utcnow()
    requeued: list[uuid.UUID] = []
    failed: list[uuid.UUID] = []
    redispatch: list[uuid.UUID] = []
    running = db.execute(select(AnalysisJob).where(AnalysisJob.status == JobStatus.RUNNING).with_for_update(
        skip_locked=True)).scalars().all()
    for job in running:
        if job.heartbeat_at is not None and job.heartbeat_at > now - timedelta(seconds=job.timeout_seconds):
            continue
        job.lease_owner = None
        job.current_stage = None
        version = (db.get(DocumentVersion, job.document_version_id)
                   if job.job_type == JobType.DOCUMENT_PROCESSING else None)
        if job.cancel_requested:
            _finish_cancelled(db, job)
        elif job.attempts < job.max_attempts:
            job.status = JobStatus.QUEUED
            job.error_code = "WORKER_LOST"
            job.dispatched_at = None
            if version is not None:
                version.processing_status = ProcessingStatus.PENDING
            requeued.append(job.id)
        else:
            job.status = JobStatus.FAILED
            job.error_code = "WORKER_LOST"
            job.error_detail = {"message": "worker stopped responding and retry limit was reached"}
            job.finished_at = now
            _sync_dependents(db, job, JobStatus.FAILED)
            if version is not None:
                version.processing_status = ProcessingStatus.FAILED
            failed.append(job.id)
    queued = db.execute(select(AnalysisJob).where(AnalysisJob.status == JobStatus.QUEUED).with_for_update(
        skip_locked=True)).scalars().all()
    cutoff = now - timedelta(seconds=s.job_requeue_queued_after_seconds)
    for job in queued:
        if job.dispatched_at is None or job.dispatched_at < cutoff:
            redispatch.append(job.id)
    return {"requeued": requeued, "failed": failed, "redispatch": redispatch}
