"""AI-writing analysis (Phase 3): request, job execution and result access.

Independent of the similarity engine: separate tables, job type, model registry task and API.
Models run only from ``validated`` registry entries whose artifact checksum matches. A result's
``summary`` is non-null only for ``available`` / ``inconclusive``; every other status carries a
reason code and an explanation and no number.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from ag_ai_detection import ENGINE_VERSION, TASK, engine_status
from ag_ai_detection.engine import LIMITATIONS, AnalysisResult, analyze, not_analyzable
from ag_ai_detection.model import LinearModel, ModelLoadError, get_model
from ag_ai_detection.windows import Unit
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from .. import audit
from ..authz import Principal, get_document
from ..config import get_settings
from ..db import session_scope, utcnow
from ..errors import NotFound, ValidationFailed
from ..models import (
    AiWindowPrediction,
    AiWritingResult,
    AnalysisEngine,
    AnalysisJob,
    AnalysisRun,
    AnalysisRunStatus,
    DocumentPurpose,
    DocumentSentence,
    DocumentText,
    DocumentVersion,
    JobStatus,
    JobType,
    ModelRegistryEntry,
    QualifyingAssessment,
    QualifyingSegment,
)
from .jobs import JobError, JobOutcome, StageRunner, claim_job, finish_job, handle_job_exception

STAGES = ("RETRIEVE_TEXT", "SELECT_UNITS", "LOAD_MODELS", "ANALYZE", "PERSIST")

# engine status -> AnalysisRun status (the cross-engine run list)
_RUN_STATUS = {
    "available": AnalysisRunStatus.COMPLETED,
    "inconclusive": AnalysisRunStatus.COMPLETED,
    "text_too_short": AnalysisRunStatus.NOT_ELIGIBLE,
    "unsupported_language": AnalysisRunStatus.NOT_ELIGIBLE,
    "insufficient_data": AnalysisRunStatus.NOT_ELIGIBLE,
    "model_unavailable": AnalysisRunStatus.MODEL_UNAVAILABLE,
}


def registry_models(db: Session) -> list[dict]:
    return [{"id": str(m.id), "name": m.name, "version": m.version, "languages": m.languages, "status": m.status}
            for m in db.execute(select(ModelRegistryEntry).where(ModelRegistryEntry.task == TASK)
                                .order_by(ModelRegistryEntry.created_at)).scalars()]


def status(db: Session):
    return engine_status(registry_models(db))


def artifact_path(uri: str) -> Path:
    """Registry ``artifact_uri`` is a bare file name inside ``AG_AI_MODEL_DIR`` (no paths, no URLs)."""
    if not uri or "/" in uri or "\\" in uri or uri.startswith(".") or ":" in uri:
        raise ModelLoadError("MODEL_ARTIFACT_INVALID", "artifact_uri must be a file name inside the model directory")
    return Path(get_settings().ai_model_dir) / uri


# ----------------------------------------------------------------------------- request


def create_analysis(db: Session, p: Principal, document_id: uuid.UUID, *,
                    request_id: str | None = None) -> tuple[AiWritingResult, AnalysisJob | None]:
    """Queue an AI-writing analysis of the latest processed version. With no validated model the
    result is recorded immediately as ``model_unavailable`` (no job, no number)."""
    from .similarity import _processed_version  # same "processed" rule as Phase 2

    doc = get_document(db, p, document_id)
    if doc.purpose != DocumentPurpose.SUBMISSION:
        raise ValidationFailed("AI-writing analysis applies to submitted documents", code="NOT_A_SUBMISSION")
    version = _processed_version(db, doc)
    st = status(db)
    result = AiWritingResult(document_version_id=version.id, institution_id=doc.institution_id,
                             requested_by_user_id=p.id, engine_version=ENGINE_VERSION, status="queued",
                             limitations=list(LIMITATIONS))
    db.add(result)
    db.flush()
    job = None
    if not st.available:
        _apply(result, analyze("", [], {}))  # -> model_unavailable / NO_VALIDATED_MODEL
        result.qualifying_words = None  # not assessed
        result.completed_at = utcnow()
        db.add(_run_row(result, None, p.id))
    else:
        s = get_settings()
        job = AnalysisJob(job_type=JobType.AI_WRITING_ANALYSIS, document_version_id=version.id,
                          institution_id=doc.institution_id, requested_by_user_id=p.id,
                          idempotency_key=f"ai_writing:{result.id}", status=JobStatus.QUEUED,
                          stages_total=len(STAGES), stages_completed=0, max_attempts=s.job_max_attempts,
                          timeout_seconds=s.job_stale_after_seconds)
        db.add(job)
        db.flush()
        result.job_id = job.id
    audit.record(db, "ai_writing.request", actor_id=p.id, institution_id=doc.institution_id,
                 target_type="document", target_id=doc.id, request_id=request_id,
                 details={"result_id": str(result.id), "status": result.status})
    db.flush()
    return result, job


def _apply(row: AiWritingResult, r: AnalysisResult) -> None:
    row.status = r.status
    row.reason_code = r.reason_code
    row.engine_version = r.engine_version
    row.language = r.language
    row.qualifying_words = r.qualifying_words
    row.analyzed_words = r.analyzed_words
    row.model_info = r.model
    row.summary = r.summary if r.status in ("available", "inconclusive") else None
    row.explanation = r.explanation
    row.limitations = list(r.limitations)


def _run_row(row: AiWritingResult, job_id: uuid.UUID | None, requested_by: uuid.UUID | None) -> AnalysisRun:
    run_status = _RUN_STATUS[row.status]
    summary = None
    if run_status == AnalysisRunStatus.COMPLETED:
        summary = {"ai_writing_result_id": str(row.id), "status": row.status, "language": row.language,
                   **(row.summary or {})}
    return AnalysisRun(document_version_id=row.document_version_id, job_id=job_id, engine=AnalysisEngine.AI_WRITING,
                       engine_version=row.engine_version, model_id=row.model_id, status=run_status,
                       status_reason=row.reason_code, result_summary=summary, requested_by_user_id=requested_by)


# ----------------------------------------------------------------------------- job


def eligible_units(sentences: list[tuple[int, int, int, str | None]],
                   segments: list[tuple[int, int]]) -> list[Unit]:
    """Sentences lying entirely inside a qualifying segment (layer-B offsets), in text order."""
    segs = sorted(segments)
    out: list[Unit] = []
    j = 0
    for start, end, words, lang in sorted(sentences):
        while j < len(segs) and segs[j][1] <= start:
            j += 1
        if j < len(segs) and segs[j][0] <= start and end <= segs[j][1] and words > 0:
            out.append(Unit(start, end, words, lang or "und"))
    return out


def truncate_units(units: list[Unit], max_words: int) -> tuple[list[Unit], bool]:
    total = 0
    for i, u in enumerate(units):
        total += u.words
        if total > max_words:
            return units[:i], True
    return units, False


def load_validated_models(db: Session) -> tuple[dict[str, LinearModel], dict[str, uuid.UUID], str | None]:
    """language -> model for every validated entry (newest validation wins per language)."""
    entries = db.execute(select(ModelRegistryEntry).where(ModelRegistryEntry.task == TASK,
                                                          ModelRegistryEntry.status == "validated")
                         .order_by(ModelRegistryEntry.validated_at.asc().nulls_first())).scalars().all()
    models: dict[str, LinearModel] = {}
    ids: dict[str, uuid.UUID] = {}
    for e in entries:
        try:
            if not e.artifact_uri or not e.artifact_sha256:
                raise ModelLoadError("MODEL_ARTIFACT_MISSING", "validated entry without artifact")
            m = get_model(artifact_path(e.artifact_uri), e.artifact_sha256)
            if is_test_fixture(m) and not fixtures_allowed():
                raise ModelLoadError("MODEL_IS_TEST_FIXTURE", "test fixture model refused in this deployment")
        except ModelLoadError as exc:
            return {}, {}, exc.code
        for lang in e.languages:
            if lang in m.languages:  # a registry entry cannot widen what the artifact was built for
                models[lang] = m
                ids[lang] = e.id
    return models, ids, None


def run_ai_writing_job(job_id: uuid.UUID, worker_id: str = "local") -> JobOutcome:
    outcome, ctx = claim_job(job_id, worker_id, JobType.AI_WRITING_ANALYSIS, STAGES[0])
    if outcome is not None:
        return outcome
    st = StageRunner(job_id, worker_id, STAGES)
    s = get_settings()
    try:
        st.begin("RETRIEVE_TEXT")
        with session_scope() as db:
            row = db.execute(select(AiWritingResult).where(AiWritingResult.job_id == job_id)).scalar_one_or_none()
            if row is None:
                raise JobError("AI_RESULT_MISSING", "AI-writing result no longer exists")
            row.status = "running"
            result_id = row.id
            dt = db.get(DocumentText, ctx["version_id"])
            if dt is None:
                raise JobError("DOCUMENT_TEXT_MISSING", "the document has no extracted text")
            text = dt.raw_text
            qa = db.execute(select(QualifyingAssessment).where(QualifyingAssessment.version_id == ctx["version_id"])
                            .order_by(QualifyingAssessment.created_at.desc()).limit(1)).scalar_one_or_none()
            qa_status = qa.status if qa else None
            qa_lang = qa.primary_language if qa else None
            segments = [] if qa is None else [(a, b) for a, b in db.execute(
                select(QualifyingSegment.start_offset, QualifyingSegment.end_offset).where(
                    QualifyingSegment.assessment_id == qa.id, QualifyingSegment.qualifying.is_(True)))]
            sentences = [tuple(r) for r in db.execute(
                select(DocumentSentence.start_offset, DocumentSentence.end_offset, DocumentSentence.word_count,
                       DocumentSentence.language).where(DocumentSentence.version_id == ctx["version_id"]))]
        st.end({"chars": len(text), "sentences": len(sentences)})

        st.begin("SELECT_UNITS")
        units = eligible_units(sentences, segments)
        units, truncated = truncate_units(units, s.ai_max_qualifying_words)
        st.end({"units": len(units), "qualifying_words": sum(u.words for u in units), "truncated": truncated,
                "qualification": qa_status})

        st.begin("LOAD_MODELS")
        with session_scope() as db:
            models, model_ids, load_error = load_validated_models(db)
        st.end({"languages": sorted(models), "load_error": load_error},
               status="completed" if not load_error else "unavailable")

        st.begin("ANALYZE")
        t0 = time.perf_counter()
        qualifying = sum(u.words for u in units)
        if qa_status == "UNSUPPORTED_LANGUAGE":
            res = not_analyzable("unsupported_language", "UNSUPPORTED_LANGUAGE", language=qa_lang,
                                 qualifying_words=qualifying)
        elif qa_status == "POOR_EXTRACTION_QUALITY":
            res = not_analyzable("insufficient_data", "POOR_EXTRACTION_QUALITY", language=qa_lang,
                                 qualifying_words=qualifying)
        else:
            res = analyze(text, units, models, min_words=s.ai_min_qualifying_words, model_error=load_error)
        if truncated and res.summary is not None:
            res.summary["truncated_at_words"] = s.ai_max_qualifying_words
        st.end({"status": res.status, "reason_code": res.reason_code, "windows": len(res.windows),
                "seconds": round(time.perf_counter() - t0, 4)})

        with session_scope() as db:
            job = st.lock_for_persist(db)
            st.begin_in(job, "PERSIST")
            row = db.get(AiWritingResult, result_id)
            if row is None:
                raise JobError("AI_RESULT_MISSING", "AI-writing result no longer exists")
            _apply(row, res)
            row.model_id = model_ids.get(res.language) if res.model else None
            if res.windows:
                if any(not 0 <= w.start < w.end <= len(text) for w in res.windows):  # layer-B offsets
                    raise JobError("AI_WINDOW_OFFSETS_INVALID", "window offsets outside the document text")
                db.execute(insert(AiWindowPrediction), [
                    {"result_id": result_id, "document_version_id": row.document_version_id, "seq": w.seq,
                     "start_offset": w.start, "end_offset": w.end, "word_count": w.words, "language": w.language,
                     "probability": w.probability, "label": w.label, "excluded_reason": w.excluded_reason}
                    for w in res.windows])
            row.completed_at = utcnow()
            run = _run_row(row, job.id, ctx.get("requested_by"))
            db.add(run)
            db.flush()
            row.analysis_run_id = run.id
            st.end_in(db, job, {"status": row.status, "windows": len(res.windows)})
            return finish_job(db, job, JobStatus.COMPLETED)
    except BaseException as exc:  # noqa: BLE001 - classified by handle_job_exception
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return handle_job_exception(job_id, worker_id, exc)


# ----------------------------------------------------------------------------- access


def get_result(db: Session, p: Principal, result_id: uuid.UUID) -> AiWritingResult:
    row = db.get(AiWritingResult, result_id)
    if row is None:
        raise NotFound("AI-writing result not found")
    version = db.get(DocumentVersion, row.document_version_id)
    try:
        if version is None:
            raise NotFound()
        get_document(db, p, version.document_id)
    except NotFound:
        raise NotFound("AI-writing result not found") from None
    return row


def list_results(db: Session, p: Principal, document_id: uuid.UUID) -> list[AiWritingResult]:
    doc = get_document(db, p, document_id)
    versions = select(DocumentVersion.id).where(DocumentVersion.document_id == doc.id)
    return list(db.execute(select(AiWritingResult).where(AiWritingResult.document_version_id.in_(versions))
                           .order_by(AiWritingResult.created_at.desc())).scalars())


def windows_of(db: Session, result_id: uuid.UUID) -> list[AiWindowPrediction]:
    return list(db.execute(select(AiWindowPrediction).where(AiWindowPrediction.result_id == result_id)
                           .order_by(AiWindowPrediction.seq)).scalars())


# ----------------------------------------------------------------------------- model registry

CRITERIA_ID = "criteria-aidetect-1"
# The gating thresholds of ml/evaluation/criteria-aidetect-1.json (a test asserts that both agree).
# register_model re-checks the reported values against them instead of trusting the report's own
# pass flags, so a hand-edited report with "pass": true cannot validate a model.
CRITERIA_GATES: dict[str, tuple[str, float]] = {
    "min_human_test_windows": (">=", 1000),
    "min_ai_test_windows": (">=", 1000),
    "in_distribution_fpr": ("<=", 0.01),
    "in_distribution_fpr_wilson_upper": ("<=", 0.02),
    "roc_auc": (">=", 0.9),
    "ece": ("<=", 0.05),
    "ood_human_fpr": ("<=", 0.05),
    "pseudo_document_fpr": ("<=", 0.05),
}


def is_test_fixture(model: LinearModel) -> bool:
    """A model artefact built by tests/fixtures/ai_models.py (or anything that declares itself a fixture)."""
    meta = " ".join(str(v) for v in (model.metadata or {}).values()).lower()
    return "fixture" in model.name.lower() or "fixture" in model.version.lower() or "test fixture" in meta


def fixtures_allowed() -> bool:
    s = get_settings()
    return s.allow_test_fixture_models and s.environment != "production"


def failed_criteria(checks: dict) -> list[str]:
    """Names of the pre-registered gates that the reported values do not meet (missing = failed)."""
    failed = []
    for name, (op, limit) in CRITERIA_GATES.items():
        value = (checks.get(name) or {}).get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            failed.append(name)
            continue
        ok = value >= limit if op == ">=" else value <= limit
        if not ok:
            failed.append(name)
    return failed


def register_model(db: Session, artifact_file: str, evaluation_report: dict) -> ModelRegistryEntry:
    """Register a packaged model with its held-out evaluation report (ml/pipeline/evaluate.py).

    The entry becomes ``validated`` only for the languages for which the report states that every
    pre-registered criterion passed, and only if the report was produced for exactly this artifact
    (sha256). Otherwise it is stored as ``registered`` and never runs."""
    from ag_ai_detection.model import file_sha256, load_artifact

    path = artifact_path(artifact_file)
    if not path.is_file():
        raise ValidationFailed("model artifact not found in the model directory", code="MODEL_ARTIFACT_MISSING")
    sha = file_sha256(path)
    model = load_artifact(path, sha)
    fixture = is_test_fixture(model)
    if fixture and not fixtures_allowed():
        raise ValidationFailed("test fixture models cannot be registered in this deployment",
                               code="MODEL_IS_TEST_FIXTURE")
    rep_model = evaluation_report.get("model") or {}
    if rep_model.get("sha256") != sha or rep_model.get("name") != model.name or \
            rep_model.get("version") != model.version:
        raise ValidationFailed("the evaluation report was not produced for this artifact",
                               code="EVALUATION_ARTIFACT_MISMATCH")
    if evaluation_report.get("criteria") != CRITERIA_ID:
        raise ValidationFailed("the evaluation report does not use the pre-registered criteria",
                               code="EVALUATION_CRITERIA_MISMATCH")
    checks = evaluation_report.get("criteria_checks") or {}
    passed = bool(checks) and all(c.get("pass") is True for c in checks.values()) and \
        evaluation_report.get("validated") is True
    if passed and not fixture and failed_criteria(checks):
        # the report claims success but its own values do not meet the gates: refuse, do not register
        raise ValidationFailed("the evaluation report's values do not meet the pre-registered criteria",
                               code="EVALUATION_CRITERIA_NOT_MET")
    langs = [lang for lang in evaluation_report.get("validated_languages", []) if lang in model.languages] \
        if passed else []
    entry = db.execute(select(ModelRegistryEntry).where(
        ModelRegistryEntry.task == TASK, ModelRegistryEntry.name == model.name,
        ModelRegistryEntry.version == model.version)).scalar_one_or_none()
    if entry is None:
        entry = ModelRegistryEntry(task=TASK, name=model.name, version=model.version)
        db.add(entry)
    entry.languages = langs or list(model.languages)
    entry.artifact_uri = artifact_file
    entry.artifact_sha256 = sha
    entry.evaluation = evaluation_report
    entry.status = "validated" if langs else "registered"
    entry.validated_at = utcnow() if langs else None
    entry.notes = ("validated against " + CRITERIA_ID) if langs else "criteria not met: not used for inference"
    db.flush()
    return entry


def withdraw_model(db: Session, name: str, version: str) -> ModelRegistryEntry:
    entry = db.execute(select(ModelRegistryEntry).where(
        ModelRegistryEntry.task == TASK, ModelRegistryEntry.name == name,
        ModelRegistryEntry.version == version)).scalar_one_or_none()
    if entry is None:
        raise NotFound("Model not found")
    entry.status = "withdrawn"
    db.flush()
    return entry


# --------------------------------------------------------------------------- reporting policy (Phase 4)


def is_suppressed(row: AiWritingResult, p: Principal) -> bool:
    """True when the configured low-range policy hides this result's numbers from ``p``."""
    threshold = get_settings().ai_report_suppress_below_percent
    if threshold is None or row.status != "available" or not row.summary:
        return False
    if p.is_institution_admin(row.institution_id):
        return False
    share = float(row.summary.get("ai_consistent_word_share") or 0.0) * 100.0
    return 0.0 < share < float(threshold)


SUPPRESSED_EXPLANATION = ("Some analysed passages reached the model's threshold, but their share of the analysed "
                          "text is below the reporting threshold configured by your institution, so no figures or "
                          "passages are shown. An institution administrator can see the full result.")


def suppressed_summary(row: AiWritingResult) -> dict:
    s = row.summary or {}
    return {"document_indication": "below_reporting_threshold", "suppressed": True,
            "suppress_below_percent": get_settings().ai_report_suppress_below_percent,
            "windows_total": s.get("windows_total"), "windows_analyzed": s.get("windows_analyzed"),
            "windows_excluded": s.get("windows_excluded"),
            "analyzed_word_share_of_qualifying": s.get("analyzed_word_share_of_qualifying")}
