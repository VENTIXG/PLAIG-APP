"""Document upload, pasted text, metadata, extracted layers, download, deletion and the
(future) analysis contracts."""

from __future__ import annotations

import uuid
from urllib.parse import quote

from ag_ai_detection import engine_status as ai_engine_status
from ag_core import audit
from ag_core.authz import Principal, get_document
from ag_core.config import get_settings
from ag_core.dispatch import dispatch_job
from ag_core.errors import NotFound, ValidationFailed
from ag_core.models import (
    AnalysisEngine,
    AnalysisRun,
    AnalysisRunStatus,
    DocumentBlock,
    DocumentSentence,
    DocumentText,
    ModelRegistryEntry,
    QualifyingAssessment,
    QualifyingSegment,
)
from ag_core.services import documents as document_service
from ag_core.storage import get_storage
from ag_integrity import engine_status as integrity_status
from ag_similarity import engine_status as similarity_status
from ag_similarity import translated_engine_status
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import current_principal, get_db, request_id
from ..presenters import document_out
from ..upload import receive_upload

router = APIRouter(prefix="/documents", tags=["documents"])


def _uuid_field(fields: dict[str, str], name: str) -> uuid.UUID | None:
    value = (fields.get(name) or "").strip()
    if not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        raise ValidationFailed(f"{name} must be a UUID", details={"field": name}) from None


def _ingest_and_dispatch(db: Session, principal: Principal, staged, *, filename, declared_mime, title, scope,
                         source_type, allow_duplicate, rid) -> schemas.DocumentOut:
    result = document_service.ingest(db, principal, staged, filename=filename, declared_mime=declared_mime,
                                     title=title, scope=scope, source_type=source_type,
                                     allow_duplicate=allow_duplicate, request_id=rid)
    db.commit()
    dispatch_job(result.job.id)
    db.expire_all()
    return document_out(db, result.document)


@router.post("/upload", response_model=schemas.DocumentOut, status_code=201,
             responses={409: {"model": schemas.ErrorResponse}, 413: {"model": schemas.ErrorResponse},
                        415: {"model": schemas.ErrorResponse}},
             openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
                 "type": "object", "required": ["file"], "properties": {
                     "file": {"type": "string", "format": "binary"},
                     "title": {"type": "string"}, "institution_id": {"type": "string", "format": "uuid"},
                     "classroom_id": {"type": "string", "format": "uuid"},
                     "assignment_id": {"type": "string", "format": "uuid"},
                     "student_id": {"type": "string", "format": "uuid"},
                     "allow_duplicate": {"type": "boolean"}}}}}}})
async def upload_document(request: Request, db: Session = Depends(get_db),
                          principal: Principal = Depends(current_principal)):
    """Stream a PDF, DOCX, TXT or RTF file. The type is determined from the file content; the
    extension and declared MIME type must agree with it."""
    upload = await receive_upload(request, get_settings().max_upload_bytes)
    try:
        f = upload.fields
        scope = document_service.IngestScope(
            institution_id=_uuid_field(f, "institution_id"), classroom_id=_uuid_field(f, "classroom_id"),
            assignment_id=_uuid_field(f, "assignment_id"), student_id=_uuid_field(f, "student_id"))
        return await run_in_threadpool(
            _ingest_and_dispatch, db, principal, upload.staged, filename=upload.filename,
            declared_mime=upload.content_type, title=f.get("title"), scope=scope, source_type="upload",
            allow_duplicate=f.get("allow_duplicate", "").lower() in ("1", "true", "yes"), rid=request_id(request))
    finally:
        upload.discard()


@router.post("/paste", response_model=schemas.DocumentOut, status_code=201,
             responses={409: {"model": schemas.ErrorResponse}, 413: {"model": schemas.ErrorResponse}})
def paste_text(body: schemas.PasteRequest, request: Request, db: Session = Depends(get_db),
               principal: Principal = Depends(current_principal)):
    s = get_settings()
    if len(body.text) > s.max_paste_chars:
        from ag_core.errors import PayloadTooLarge

        raise PayloadTooLarge("Pasted text exceeds the maximum length", code="TEXT_TOO_LONG",
                              details={"max_chars": s.max_paste_chars})
    if not body.text.strip():
        raise ValidationFailed("text is empty")
    data = body.text.encode("utf-8")
    with get_storage().stage_stream(iter([data]), max_bytes=len(data) + 1) as staged:
        scope = document_service.IngestScope(body.institution_id, body.classroom_id, body.assignment_id,
                                             body.student_id)
        return _ingest_and_dispatch(db, principal, staged, filename="pasted-text.txt", declared_mime="text/plain",
                                    title=body.title or "Pasted text", scope=scope, source_type="paste",
                                    allow_duplicate=body.allow_duplicate, rid=request_id(request))


@router.get("", response_model=schemas.DocumentList)
def list_documents(classroom_id: uuid.UUID | None = None, assignment_id: uuid.UUID | None = None,
                   limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                   db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    docs, total = document_service.list_documents(db, principal, classroom_id=classroom_id,
                                                  assignment_id=assignment_id, limit=limit, offset=offset)
    return schemas.DocumentList(items=[document_out(db, d) for d in docs], total=total, limit=limit, offset=offset)


@router.get("/{document_id}", response_model=schemas.DocumentOut, responses={404: {"model": schemas.ErrorResponse}})
def get_document_route(document_id: uuid.UUID, db: Session = Depends(get_db),
                       principal: Principal = Depends(current_principal)):
    return document_out(db, get_document(db, principal, document_id))


@router.get("/{document_id}/status", response_model=schemas.JobOut)
def document_status(document_id: uuid.UUID, db: Session = Depends(get_db),
                    principal: Principal = Depends(current_principal)):
    doc = get_document(db, principal, document_id)
    out = document_out(db, doc)
    if out.job is None:
        raise NotFound("No processing job for this document")
    return out.job


@router.get("/{document_id}/jobs", response_model=list[schemas.JobOut])
def document_jobs(document_id: uuid.UUID, db: Session = Depends(get_db),
                  principal: Principal = Depends(current_principal)):
    from ag_core.models import AnalysisJob

    from ..presenters import job_out

    doc = get_document(db, principal, document_id)
    v = document_service.latest_version(db, doc.id)
    jobs = db.execute(select(AnalysisJob).where(AnalysisJob.document_version_id == v.id)
                      .order_by(AnalysisJob.queued_at.desc())).scalars()
    return [job_out(j) for j in jobs]


def _text_row(db: Session, principal: Principal, document_id: uuid.UUID):
    doc = get_document(db, principal, document_id)
    v = document_service.latest_version(db, doc.id)
    text = db.get(DocumentText, v.id)
    if text is None:
        raise NotFound("Extracted text is not available yet", code="TEXT_NOT_AVAILABLE",
                       details={"processing_status": v.processing_status})
    return doc, v, text


@router.get("/{document_id}/text", response_model=schemas.TextOut)
def extracted_text(document_id: uuid.UUID, request: Request, offset: int = Query(0, ge=0),
                   length: int = Query(20_000, ge=1, le=200_000), db: Session = Depends(get_db),
                   principal: Principal = Depends(current_principal)):
    """Raw extracted text (layer B), exactly as extracted. Offsets used by blocks, sentences and
    qualifying segments index this text."""
    doc, v, text = _text_row(db, principal, document_id)
    audit.record(db, "document.text_view", actor_id=principal.id, institution_id=doc.institution_id,
                 target_type="document", target_id=doc.id, request_id=request_id(request))
    db.commit()
    chunk = text.raw_text[offset:offset + length]
    return schemas.TextOut(document_id=doc.id, version_id=v.id, offset=offset, length=len(chunk),
                           total_chars=len(text.raw_text), text=chunk, text_sha256=text.text_sha256)


@router.get("/{document_id}/blocks", response_model=schemas.BlockList)
def blocks(document_id: uuid.UUID, offset: int = Query(0, ge=0), limit: int = Query(500, ge=1, le=2000),
           db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    _, v, text = _text_row(db, principal, document_id)
    total = db.scalar(select(func.count()).select_from(DocumentBlock).where(DocumentBlock.version_id == v.id))
    rows = db.execute(select(DocumentBlock).where(DocumentBlock.version_id == v.id).order_by(DocumentBlock.seq)
                      .offset(offset).limit(limit)).scalars()
    items = [schemas.BlockOut(
        id=b.id, seq=b.seq, block_type=b.block_type, start_offset=b.start_offset, end_offset=b.end_offset,
        page_number=b.page_number, paragraph_index=b.paragraph_index, section_path=b.section_path, bbox=b.bbox,
        extraction_method=b.extraction_method, quality=b.quality, language=b.language,
        language_confidence=b.language_confidence, word_count=b.word_count, metadata=b.block_metadata,
        text=text.raw_text[b.start_offset:b.end_offset]) for b in rows]
    return schemas.BlockList(items=items, total=int(total or 0))


@router.get("/{document_id}/sentences", response_model=schemas.SentenceList)
def sentences(document_id: uuid.UUID, offset: int = Query(0, ge=0), limit: int = Query(1000, ge=1, le=5000),
              db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    _, v, _ = _text_row(db, principal, document_id)
    total = db.scalar(select(func.count()).select_from(DocumentSentence).where(DocumentSentence.version_id == v.id))
    rows = db.execute(select(DocumentSentence).where(DocumentSentence.version_id == v.id)
                      .order_by(DocumentSentence.seq).offset(offset).limit(limit)).scalars()
    return schemas.SentenceList(items=[schemas.SentenceOut(
        seq=s.seq, block_id=s.block_id, start_offset=s.start_offset, end_offset=s.end_offset,
        word_count=s.word_count, language=s.language, language_confidence=s.language_confidence) for s in rows],
        total=int(total or 0))


@router.get("/{document_id}/qualification", response_model=schemas.QualificationOut)
def qualification(document_id: uuid.UUID, db: Session = Depends(get_db),
                  principal: Principal = Depends(current_principal)):
    """AI-writing eligibility of the document under the qualifying-text policy."""
    _, v, _ = _text_row(db, principal, document_id)
    a = db.execute(select(QualifyingAssessment).where(QualifyingAssessment.version_id == v.id)
                   .order_by(QualifyingAssessment.created_at.desc()).limit(1)).scalar_one_or_none()
    if a is None:
        raise NotFound("No qualifying-text assessment yet")
    segs = db.execute(select(QualifyingSegment).where(QualifyingSegment.assessment_id == a.id)
                      .order_by(QualifyingSegment.start_offset)).scalars()
    return schemas.QualificationOut(
        status=a.status, eligible=a.eligible, policy_version=a.policy_version,
        qualifying_word_count=a.qualifying_word_count, total_word_count=a.total_word_count,
        excluded_word_count=a.excluded_word_count, primary_language=a.primary_language,
        exclusion_summary=a.exclusion_summary, policy=a.policy,
        segments=[schemas.QualifyingSegmentOut(block_id=s.block_id, start_offset=s.start_offset,
                                               end_offset=s.end_offset, word_count=s.word_count,
                                               qualifying=s.qualifying, exclusion_reason=s.exclusion_reason)
                  for s in segs])


@router.get("/{document_id}/original", response_class=FileResponse)
def download_original(document_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                      principal: Principal = Depends(current_principal)):
    """Download the original file exactly as uploaded."""
    doc = get_document(db, principal, document_id)
    v = document_service.latest_version(db, doc.id)
    storage = get_storage()
    if not storage.exists(v.storage_key):
        raise NotFound("Original file is not available")
    audit.record(db, "document.download", actor_id=principal.id, institution_id=doc.institution_id,
                 target_type="document", target_id=doc.id, request_id=request_id(request))
    db.commit()
    ascii_name = v.original_filename.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
    return FileResponse(
        storage.local_path(v.storage_key), media_type=v.detected_mime,
        headers={"Content-Disposition": f"attachment; filename=\"{ascii_name}\"; "
                                        f"filename*=UTF-8''{quote(v.original_filename)}",
                 "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.delete("/{document_id}", status_code=204, responses={403: {"model": schemas.ErrorResponse},
                                                             404: {"model": schemas.ErrorResponse}})
def delete_document(document_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                    principal: Principal = Depends(current_principal)):
    """Permanently delete the document, its original file and all derived data."""
    keys = document_service.delete_document(db, principal, document_id, request_id=request_id(request))
    db.commit()
    document_service.purge_storage(keys)
    return Response(status_code=204)


# ----------------------------------------------------------------------------- analysis contracts


def _engine_statuses(db: Session) -> dict[str, object]:
    models = [{"name": m.name, "version": m.version, "languages": m.languages, "status": m.status}
              for m in db.execute(select(ModelRegistryEntry).where(
                  ModelRegistryEntry.task == "ai_writing_detection")).scalars()]
    return {
        AnalysisEngine.AI_WRITING: ai_engine_status(models),
        AnalysisEngine.SIMILARITY: similarity_status(),
        AnalysisEngine.TRANSLATED_SIMILARITY: translated_engine_status(),
        AnalysisEngine.INTEGRITY: integrity_status(),
    }


@router.get("/{document_id}/analyses", response_model=schemas.AnalysesOut)
def get_analyses(document_id: uuid.UUID, db: Session = Depends(get_db),
                 principal: Principal = Depends(current_principal)):
    """Analysis engine availability and recorded analysis runs for this document. While an
    engine is unavailable no result is produced — there are no placeholder scores."""
    doc = get_document(db, principal, document_id)
    v = document_service.latest_version(db, doc.id)
    runs = db.execute(select(AnalysisRun).where(AnalysisRun.document_version_id == v.id)
                      .order_by(AnalysisRun.created_at.desc())).scalars()
    return schemas.AnalysesOut(
        engines=[schemas.EngineStatusOut(engine=str(k), code=st.code, available=st.available, reason=st.reason)
                 for k, st in _engine_statuses(db).items()],
        runs=[schemas.AnalysisRunOut.model_validate(r) for r in runs])


@router.post("/{document_id}/analyses", response_model=schemas.AnalysesOut)
def request_analyses(document_id: uuid.UUID, body: schemas.AnalysisRequest, request: Request,
                     db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    """Request analyses. Available engines run (similarity is queued as a job with default scope:
    every repository the caller may match against; integrity runs immediately). Unavailable
    engines are recorded as runs whose status states the real outcome (MODEL_UNAVAILABLE, ...)
    with ``result_summary`` null. Similarity that cannot run (e.g. no accessible repository) is
    recorded as NOT_ELIGIBLE with the reason code — never as 0%."""
    from ag_core.errors import Conflict
    from ag_core.services import integrity as integrity_service
    from ag_core.services import similarity as sim_service

    doc = get_document(db, principal, document_id)
    v = document_service.latest_version(db, doc.id)
    statuses = _engine_statuses(db)
    rid = request_id(request)
    jobs = []
    sim_runs = []
    ai_results = []
    for engine in dict.fromkeys(body.engines):
        st = statuses[AnalysisEngine(engine)]
        if st.available and engine == AnalysisEngine.SIMILARITY:
            try:
                run, job = sim_service.create_run(db, principal, doc.id, request_id=rid)
                jobs.append(job.id)
                sim_runs.append(run.id)
            except (Conflict, ValidationFailed) as exc:
                db.add(AnalysisRun(document_version_id=v.id, engine=engine, engine_version=st.engine_version,
                                   status=AnalysisRunStatus.NOT_ELIGIBLE, status_reason=exc.code,
                                   result_summary=None, requested_by_user_id=principal.id))
            continue
        if st.available and engine == AnalysisEngine.AI_WRITING:
            from ag_core.services import ai_writing as ai_service
            ai_row, ai_job = ai_service.create_analysis(db, principal, doc.id, request_id=rid)
            ai_results.append(ai_row.id)
            if ai_job is not None:
                jobs.append(ai_job.id)
            continue
        if st.available and engine == AnalysisEngine.INTEGRITY:
            try:
                integrity_service.run_inspection(db, principal, doc.id, request_id=rid)
            except Conflict as exc:
                db.add(AnalysisRun(document_version_id=v.id, engine=engine, engine_version=st.engine_version,
                                   status=AnalysisRunStatus.NOT_ELIGIBLE, status_reason=exc.code,
                                   result_summary=None, requested_by_user_id=principal.id))
            continue
        status = (AnalysisRunStatus.MODEL_UNAVAILABLE if st.status == "MODEL_UNAVAILABLE"
                  else AnalysisRunStatus.NOT_IMPLEMENTED)
        db.add(AnalysisRun(document_version_id=v.id, engine=engine, status=status, status_reason=st.reason,
                           result_summary=None, requested_by_user_id=principal.id))
    audit.record(db, "analysis.request", actor_id=principal.id, institution_id=doc.institution_id,
                 target_type="document", target_id=doc.id, request_id=rid,
                 details={"engines": list(dict.fromkeys(body.engines))})
    db.commit()
    for job_id in jobs:
        dispatch_job(job_id)
    db.expire_all()
    out = get_analyses(document_id, db, principal)
    out.similarity_run_ids = sim_runs
    out.ai_writing_result_ids = ai_results
    return out
