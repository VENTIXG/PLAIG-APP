"""Similarity runs (repository search, document comparisons, batch), matches with evidence,
report revisions (reversible filters), citation annotations, integrity inspection and provider
coverage status."""

from __future__ import annotations

import uuid

from ag_core.authz import Principal, get_similarity_run
from ag_core.dispatch import dispatch_job
from ag_core.errors import NotFound
from ag_core.models import SimilarityReportRevision, SimilarityRun
from ag_core.services import integrity as integrity_service
from ag_core.services import similarity as sim_service
from ag_core.services.provider_status import coverage_status
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import current_principal, get_db, request_id

router = APIRouter(tags=["similarity"])

ERR = {403: {"model": schemas.ErrorResponse}, 404: {"model": schemas.ErrorResponse},
       409: {"model": schemas.ErrorResponse}, 422: {"model": schemas.ErrorResponse}}


def run_out(db: Session, run: SimilarityRun) -> schemas.SimilarityRunOut:
    rev = sim_service.latest_revision(db, run.id)
    return schemas.SimilarityRunOut(
        id=run.id, document_version_id=run.document_version_id, job_id=run.job_id,
        analysis_run_id=run.analysis_run_id, mode=run.mode, status=run.status, engine_version=run.engine_version,
        params=run.params, scope=run.scope, coverage=run.coverage, stats=run.stats or {},
        document_word_count=run.document_word_count,
        error_code=run.error_code, stale=run.stale, stale_reason=run.stale_reason, created_at=run.created_at,
        completed_at=run.completed_at, report=rev.result if rev else None, revision=rev.revision if rev else None)


def revision_out(rev) -> schemas.RevisionOut:
    return schemas.RevisionOut(run_id=rev.run_id, revision=rev.revision, reason=rev.reason, filters=rev.filters,
                               result=rev.result, raw_similarity=rev.raw_similarity,
                               filtered_similarity=rev.filtered_similarity, created_at=rev.created_at)


@router.post("/documents/{document_id}/similarity", response_model=schemas.SimilarityRunOut, status_code=202,
             responses=ERR)
def request_similarity(document_id: uuid.UUID, body: schemas.SimilarityRunRequest, request: Request,
                       db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    """Queue a similarity run. Repositories default to every repository the caller may match
    against; comparison documents must be accessible to the caller. Previous drafts of the same
    student are compared (and labelled) unless ``include_previous_drafts`` is false."""
    run, job = sim_service.create_run(db, principal, document_id, **body.model_dump(), request_id=request_id(request))
    db.commit()
    dispatch_job(job.id)
    db.expire_all()
    return run_out(db, db.get(SimilarityRun, run.id))


@router.get("/documents/{document_id}/similarity", response_model=schemas.SimilarityRunList, responses=ERR)
def list_similarity_runs(document_id: uuid.UUID, db: Session = Depends(get_db),
                         principal: Principal = Depends(current_principal)):
    return schemas.SimilarityRunList(items=[run_out(db, r) for r in sim_service.list_runs(db, principal,
                                                                                           document_id)])


@router.get("/similarity/runs/{run_id}", response_model=schemas.SimilarityRunOut, responses=ERR)
def get_run(run_id: uuid.UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return run_out(db, get_similarity_run(db, principal, run_id))


@router.get("/similarity/runs/{run_id}/matches", response_model=schemas.MatchList, responses=ERR)
def list_matches(run_id: uuid.UUID, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                 include_passages: bool = False, db: Session = Depends(get_db),
                 principal: Principal = Depends(current_principal)):
    """Raw verified evidence (exact and approximate, unfiltered). Source passages are redacted
    unless the caller may view that repository's passages or can access the compared document."""
    items, total = sim_service.list_matches(db, principal, run_id, limit=limit, offset=offset,
                                            include_passages=include_passages)
    return schemas.MatchList(items=items, total=total, limit=limit, offset=offset)


@router.get("/similarity/runs/{run_id}/matches/{match_id}", responses=ERR)
def get_match(run_id: uuid.UUID, match_id: uuid.UUID, db: Session = Depends(get_db),
              principal: Principal = Depends(current_principal)) -> dict:
    return sim_service.get_match(db, principal, run_id, match_id)


@router.get("/similarity/runs/{run_id}/revisions", response_model=list[schemas.RevisionOut], responses=ERR)
def list_revisions(run_id: uuid.UUID, db: Session = Depends(get_db),
                   principal: Principal = Depends(current_principal)):
    run = get_similarity_run(db, principal, run_id)
    return [revision_out(r) for r in db.execute(select(SimilarityReportRevision).where(
        SimilarityReportRevision.run_id == run.id).order_by(SimilarityReportRevision.revision)).scalars()]


@router.post("/similarity/runs/{run_id}/revisions", response_model=schemas.RevisionOut, status_code=201,
             responses=ERR)
def create_revision(run_id: uuid.UUID, body: schemas.FiltersRequest, request: Request, db: Session = Depends(get_db),
                    principal: Principal = Depends(current_principal)):
    """Recompute the filtered report with new exclusions. Raw evidence and earlier revisions are
    unchanged, so every exclusion is reversible."""
    rev = sim_service.create_revision(db, principal, run_id, body.filters, reason=body.reason,
                                      request_id=request_id(request))
    db.commit()
    return revision_out(rev)


@router.post("/assignments/{assignment_id}/similarity/batch", response_model=schemas.SimilarityRunList,
             status_code=202, responses=ERR)
def batch(assignment_id: uuid.UUID, body: schemas.BatchRequest, request: Request, db: Session = Depends(get_db),
          principal: Principal = Depends(current_principal)):
    """One run per processed submission of the assignment (optionally compared with each other)."""
    pairs = sim_service.create_batch(db, principal, assignment_id, **body.model_dump(),
                                     request_id=request_id(request))
    db.commit()
    for _run, job in pairs:
        dispatch_job(job.id)
    db.expire_all()
    return schemas.SimilarityRunList(items=[run_out(db, db.get(SimilarityRun, r.id)) for r, _ in pairs])


@router.get("/assignments/{assignment_id}/similarity/filters", responses=ERR)
def get_filters(assignment_id: uuid.UUID, db: Session = Depends(get_db),
                principal: Principal = Depends(current_principal)) -> dict:
    return sim_service.get_assignment_filters(db, principal, assignment_id)


@router.put("/assignments/{assignment_id}/similarity/filters", responses=ERR)
def put_filters(assignment_id: uuid.UUID, body: schemas.FiltersRequest, request: Request,
                db: Session = Depends(get_db), principal: Principal = Depends(current_principal)) -> dict:
    row = sim_service.set_assignment_filters(db, principal, assignment_id, body.filters,
                                             request_id=request_id(request))
    db.commit()
    return row.config


@router.get("/documents/{document_id}/citations", responses=ERR)
def citations(document_id: uuid.UUID, db: Session = Depends(get_db),
              principal: Principal = Depends(current_principal)) -> dict:
    return sim_service.document_citations(db, principal, document_id)


@router.post("/documents/{document_id}/integrity", status_code=201, responses=ERR)
def inspect_integrity(document_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                      principal: Principal = Depends(current_principal)) -> dict:
    """Run the integrity inspector on the latest processed version. Flags are observations with
    evidence and possible legitimate explanations; they are not findings of misconduct."""
    insp = integrity_service.run_inspection(db, principal, document_id, request_id=request_id(request))
    db.commit()
    _, flags = integrity_service.latest_inspection(db, principal, document_id)
    return integrity_service.inspection_out(insp, flags)


@router.get("/documents/{document_id}/integrity", responses=ERR)
def get_integrity(document_id: uuid.UUID, db: Session = Depends(get_db),
                  principal: Principal = Depends(current_principal)) -> dict:
    insp, flags = integrity_service.latest_inspection(db, principal, document_id)
    if insp is None:
        raise NotFound("No integrity inspection yet", code="NO_INSPECTION")
    return integrity_service.inspection_out(insp, flags)


@router.get("/similarity/coverage")
def coverage(principal: Principal = Depends(current_principal)) -> dict:
    """What the similarity subsystem can and cannot search on this installation."""
    return coverage_status()
