"""AI-writing analysis (Phase 3). Separate from similarity: own results, job type and endpoints.

Results are probabilistic indications about linguistic characteristics for human review. They
never state that a text was written by AI or by a person and never trigger any action."""

from __future__ import annotations

import uuid

from ag_core.authz import Principal
from ag_core.dispatch import dispatch_job
from ag_core.models import AiWritingResult, DocumentText
from ag_core.services import ai_writing as ai_service
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import current_principal, get_db, request_id

router = APIRouter(tags=["ai-writing"])

ERR = {403: {"model": schemas.ErrorResponse}, 404: {"model": schemas.ErrorResponse},
       409: {"model": schemas.ErrorResponse}, 422: {"model": schemas.ErrorResponse}}


def result_out(db: Session, row: AiWritingResult, *, windows: bool = False,
               include_text: bool = False) -> schemas.AiWritingResultOut:
    out = schemas.AiWritingResultOut(
        id=row.id, document_version_id=row.document_version_id, job_id=row.job_id,
        analysis_run_id=row.analysis_run_id, status=row.status, reason_code=row.reason_code,
        engine_version=row.engine_version, language=row.language, qualifying_words=row.qualifying_words,
        analyzed_words=row.analyzed_words, model=row.model_info, summary=row.summary, explanation=row.explanation,
        limitations=row.limitations or [], error_code=row.error_code, created_at=row.created_at,
        completed_at=row.completed_at)
    if windows:
        text = None
        if include_text:
            dt = db.get(DocumentText, row.document_version_id)
            text = dt.raw_text if dt else None
        out.windows = [schemas.AiWindowOut(
            seq=w.seq, start_offset=w.start_offset, end_offset=w.end_offset, word_count=w.word_count,
            language=w.language, probability=w.probability, label=w.label, excluded_reason=w.excluded_reason,
            text=text[w.start_offset:w.end_offset] if text is not None else None)
            for w in ai_service.windows_of(db, row.id)]
    return out


@router.post("/documents/{document_id}/ai-writing", response_model=schemas.AiWritingResultOut, status_code=202,
             responses=ERR)
def request_ai_writing(document_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                       principal: Principal = Depends(current_principal)):
    """Queue an AI-writing analysis of the latest processed version. Without a validated model the
    result is returned immediately with status ``model_unavailable`` and no numbers."""
    row, job = ai_service.create_analysis(db, principal, document_id, request_id=request_id(request))
    db.commit()
    if job is not None:
        dispatch_job(job.id)
    db.expire_all()
    return result_out(db, db.get(AiWritingResult, row.id))


@router.get("/documents/{document_id}/ai-writing", response_model=schemas.AiWritingResultList, responses=ERR)
def list_ai_writing(document_id: uuid.UUID, db: Session = Depends(get_db),
                    principal: Principal = Depends(current_principal)):
    return schemas.AiWritingResultList(items=[result_out(db, r) for r in ai_service.list_results(db, principal,
                                                                                                 document_id)])


@router.get("/ai-writing/results/{result_id}", response_model=schemas.AiWritingResultOut, responses=ERR)
def get_ai_writing(result_id: uuid.UUID, include_text: bool = False, db: Session = Depends(get_db),
                   principal: Principal = Depends(current_principal)):
    """One result with its windows (layer-B offsets of the analysed version). ``include_text``
    adds each window's text, for display next to the document."""
    return result_out(db, ai_service.get_result(db, principal, result_id), windows=True, include_text=include_text)
