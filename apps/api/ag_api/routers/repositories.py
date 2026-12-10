"""Source repositories, permissions, sources (file / URL / indexed submissions / provider
imports), reindexing, statistics and full-text search. Every object lookup goes through
``ag_core.authz``; objects outside the caller's scope are reported as 404."""

from __future__ import annotations

import uuid

from ag_core.authz import (
    Principal,
    can_manage_repository,
    can_view_passages,
    get_repository,
    get_source,
)
from ag_core.config import get_settings
from ag_core.dispatch import dispatch_job
from ag_core.errors import NotFound, ValidationFailed
from ag_core.models import DocumentText
from ag_core.services import documents as document_service
from ag_core.services import repositories as repo_service
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import current_principal, get_db, request_id
from ..upload import receive_upload

router = APIRouter(tags=["repositories"])

ERR = {403: {"model": schemas.ErrorResponse}, 404: {"model": schemas.ErrorResponse},
       409: {"model": schemas.ErrorResponse}, 422: {"model": schemas.ErrorResponse}}


def repository_out(db: Session, p: Principal, repo) -> schemas.RepositoryOut:
    out = schemas.RepositoryOut.model_validate(repo)
    out.can_manage = can_manage_repository(db, p, repo)
    out.can_view_passages = can_view_passages(db, p, repo)
    return out


def source_out(db: Session, src, sv=None, *, processing_job_id=None, indexing_job_id=None) -> schemas.SourceOut:
    out = schemas.SourceOut.model_validate(src)
    sv = sv if sv is not None else repo_service.latest_source_version(db, src.id)
    out.latest_version = schemas.SourceVersionOut.model_validate(sv) if sv is not None else None
    out.processing_job_id = processing_job_id
    out.indexing_job_id = indexing_job_id
    return out


# ----------------------------------------------------------------------------- repositories


@router.post("/repositories", response_model=schemas.RepositoryOut, status_code=201, responses=ERR)
def create_repository(body: schemas.RepositoryCreate, request: Request, db: Session = Depends(get_db),
                      principal: Principal = Depends(current_principal)):
    repo = repo_service.create_repository(db, principal, **body.model_dump(), request_id=request_id(request))
    db.commit()
    return repository_out(db, principal, repo)


@router.get("/repositories", response_model=schemas.RepositoryList)
def list_repositories(institution_id: uuid.UUID | None = None, db: Session = Depends(get_db),
                      principal: Principal = Depends(current_principal)):
    """Repositories the caller may match against (institution-wide, own classrooms, own, granted)."""
    return schemas.RepositoryList(items=[repository_out(db, principal, r) for r in repo_service.list_repositories(
        db, principal, institution_id=institution_id)])


@router.get("/repositories/{repository_id}", response_model=schemas.RepositoryOut, responses=ERR)
def get_repository_ep(repository_id: uuid.UUID, db: Session = Depends(get_db),
                      principal: Principal = Depends(current_principal)):
    return repository_out(db, principal, get_repository(db, principal, repository_id))


@router.patch("/repositories/{repository_id}", response_model=schemas.RepositoryOut, responses=ERR)
def update_repository(repository_id: uuid.UUID, body: schemas.RepositoryUpdate, request: Request,
                      db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    repo = repo_service.update_repository(db, principal, repository_id, body.model_dump(exclude_unset=True),
                                          request_id=request_id(request))
    db.commit()
    return repository_out(db, principal, repo)


@router.delete("/repositories/{repository_id}", status_code=204, responses=ERR)
def delete_repository(repository_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                      principal: Principal = Depends(current_principal)):
    """Delete the repository, its sources, their stored files, fingerprints, LSH bands, search
    vectors and every similarity match that referenced them (affected runs are marked stale)."""
    keys = repo_service.delete_repository(db, principal, repository_id, request_id=request_id(request))
    db.commit()
    document_service.purge_storage(keys)
    return Response(status_code=204)


@router.get("/repositories/{repository_id}/stats", responses=ERR)
def repository_stats(repository_id: uuid.UUID, db: Session = Depends(get_db),
                     principal: Principal = Depends(current_principal)) -> dict:
    return repo_service.repository_stats(db, principal, repository_id)


@router.post("/repositories/{repository_id}/reindex", response_model=schemas.JobRef, status_code=202, responses=ERR)
def reindex_repository(repository_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                       principal: Principal = Depends(current_principal)):
    jobs = repo_service.reindex(db, principal, repository_id=repository_id, request_id=request_id(request))
    db.commit()
    for j in jobs:
        dispatch_job(j.id)
    return schemas.JobRef(job_ids=[j.id for j in jobs])


# ----------------------------------------------------------------------------- permissions


@router.get("/repositories/{repository_id}/permissions", response_model=list[schemas.PermissionOut], responses=ERR)
def list_permissions(repository_id: uuid.UUID, db: Session = Depends(get_db),
                     principal: Principal = Depends(current_principal)):
    return [schemas.PermissionOut.model_validate(g) for g in repo_service.list_permissions(db, principal,
                                                                                           repository_id)]


@router.post("/repositories/{repository_id}/permissions", response_model=schemas.PermissionOut, status_code=201,
             responses=ERR)
def add_permission(repository_id: uuid.UUID, body: schemas.PermissionCreate, request: Request,
                   db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    g = repo_service.add_permission(db, principal, repository_id, **body.model_dump(), request_id=request_id(request))
    db.commit()
    return schemas.PermissionOut.model_validate(g)


@router.delete("/repositories/{repository_id}/permissions/{permission_id}", status_code=204, responses=ERR)
def remove_permission(repository_id: uuid.UUID, permission_id: uuid.UUID, request: Request,
                      db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    repo_service.remove_permission(db, principal, repository_id, permission_id, request_id=request_id(request))
    db.commit()
    return Response(status_code=204)


# ----------------------------------------------------------------------------- sources


def _meta_from_fields(f: dict[str, str]) -> repo_service.SourceMetadata:
    def val(k):
        v = (f.get(k) or "").strip()
        return v or None

    return repo_service.SourceMetadata(
        title=val("title"), author=val("author"), url=val("url"), doi=val("doi"),
        publication_date=val("publication_date"), license=val("license"), original_language=val("original_language"),
        source_kind=val("source_kind") or "reference")


def _add_file(db, principal, repository_id, staged, *, filename, declared_mime, meta, allow_duplicate, rid):
    res = repo_service.add_source_file(db, principal, repository_id, staged, filename=filename,
                                       declared_mime=declared_mime, meta=meta, allow_duplicate=allow_duplicate,
                                       request_id=rid)
    db.commit()
    if res.job is not None:
        dispatch_job(res.job.id)  # processing; indexing follows automatically on success
    db.expire_all()
    return source_out(db, res.source, processing_job_id=res.job.id if res.job else None)


_SOURCE_FIELDS = {k: {"type": "string"} for k in ("title", "author", "url", "doi", "publication_date", "license",
                                                    "original_language", "source_kind")}


@router.post("/repositories/{repository_id}/sources", response_model=schemas.SourceOut, status_code=201,
             responses={**ERR, 413: {"model": schemas.ErrorResponse}, 415: {"model": schemas.ErrorResponse}},
             openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
                 "type": "object", "required": ["file"], "properties": {
                     "file": {"type": "string", "format": "binary"}, "allow_duplicate": {"type": "boolean"},
                     **_SOURCE_FIELDS}}}}}})
async def upload_source(repository_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                        principal: Principal = Depends(current_principal)):
    """Add a source file (PDF, DOCX, TXT, RTF). It is processed in the extraction sandbox like any
    upload and then fingerprinted and indexed. Metadata is stored exactly as supplied; nothing is
    inferred. Batch import of many files: ``academicguard import-sources`` (docs/SOURCE_PROVIDERS.md)."""
    upload = await receive_upload(request, get_settings().max_upload_bytes)
    try:
        f = upload.fields
        return await run_in_threadpool(
            _add_file, db, principal, repository_id, upload.staged, filename=upload.filename,
            declared_mime=upload.content_type, meta=_meta_from_fields(f),
            allow_duplicate=f.get("allow_duplicate", "").lower() in ("1", "true", "yes"), rid=request_id(request))
    finally:
        upload.discard()


@router.post("/repositories/{repository_id}/sources/url", response_model=schemas.SourceOut, status_code=201,
             responses={**ERR, 503: {"model": schemas.ErrorResponse}})
def add_source_url(repository_id: uuid.UUID, body: schemas.SourceUrlCreate, request: Request,
                   db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    """Fetch ONE public web page (disabled unless AG_SOURCE_URL_INGESTION_ENABLED). The fetcher blocks
    private/loopback/link-local addresses, re-validates redirects, pins the resolved address and caps
    the response size; pages behind authentication or paywalls are rejected, never bypassed."""
    meta = repo_service.SourceMetadata(**{k: v for k, v in body.model_dump().items() if k != "url" and v is not None})
    res = repo_service.add_source_url(db, principal, repository_id, body.url, meta, request_id=request_id(request))
    db.commit()
    if res.job is not None:
        dispatch_job(res.job.id)
    db.expire_all()
    return source_out(db, res.source, processing_job_id=res.job.id if res.job else None)


@router.post("/repositories/{repository_id}/index-submissions", response_model=schemas.JobRef, status_code=202,
             responses=ERR)
def index_submissions(repository_id: uuid.UUID, body: schemas.IndexSubmissionsRequest, request: Request,
                      db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    """Explicitly add processed submissions to a previous-submissions repository. Submissions are
    never indexed automatically; an authorization basis must be recorded."""
    results = repo_service.index_submissions(db, principal, repository_id, **body.model_dump(),
                                             request_id=request_id(request))
    db.commit()
    for r in results:
        if r.job is not None:
            dispatch_job(r.job.id)
    return schemas.JobRef(job_ids=[r.job.id for r in results if r.job is not None])


@router.post("/repositories/{repository_id}/imports", responses={**ERR, 502: {"model": schemas.ErrorResponse},
                                                                  503: {"model": schemas.ErrorResponse}})
def import_from_provider(repository_id: uuid.UUID, body: schemas.ProviderImportRequest, request: Request,
                         db: Session = Depends(get_db), principal: Principal = Depends(current_principal)) -> dict:
    """Import METADATA-ONLY records from an enabled academic metadata provider (OpenAlex,
    Crossref). These records are never used as full text for matching."""
    out = repo_service.import_from_provider(db, principal, repository_id, **body.model_dump(),
                                            request_id=request_id(request))
    db.commit()
    return out


@router.get("/repositories/{repository_id}/sources", response_model=schemas.SourceList, responses=ERR)
def list_sources(repository_id: uuid.UUID, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                 db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    rows, total = repo_service.list_sources(db, principal, repository_id, limit=limit, offset=offset)
    return schemas.SourceList(items=[source_out(db, s, sv) for s, sv in rows], total=total, limit=limit,
                              offset=offset)


@router.get("/sources/{source_id}", response_model=schemas.SourceOut, responses=ERR)
def get_source_ep(source_id: uuid.UUID, db: Session = Depends(get_db),
                  principal: Principal = Depends(current_principal)):
    src, _repo = get_source(db, principal, source_id)
    return source_out(db, src)


@router.get("/sources/{source_id}/text", responses=ERR)
def get_source_text(source_id: uuid.UUID, db: Session = Depends(get_db),
                    principal: Principal = Depends(current_principal)) -> dict:
    """The stored layer-B text of a full-text source, only for callers allowed to view passages
    of its repository (``passage_visibility='full'`` or an explicit view grant)."""
    src, repo = get_source(db, principal, source_id)
    if not can_view_passages(db, principal, repo):
        raise NotFound("Source text not available")
    sv = repo_service.latest_source_version(db, src.id)
    dt = db.get(DocumentText, sv.document_version_id) if sv and sv.document_version_id else None
    if dt is None:
        raise NotFound("Source text not available", code="NO_FULL_TEXT")
    return {"source_id": str(src.id), "version_id": str(sv.document_version_id), "text": dt.raw_text}


@router.patch("/sources/{source_id}", response_model=schemas.SourceOut, responses=ERR)
def update_source(source_id: uuid.UUID, body: schemas.SourceUpdate, request: Request, db: Session = Depends(get_db),
                  principal: Principal = Depends(current_principal)):
    src = repo_service.update_source(db, principal, source_id, body.model_dump(exclude_unset=True),
                                     request_id=request_id(request))
    db.commit()
    return source_out(db, src)


@router.delete("/sources/{source_id}", status_code=204, responses=ERR)
def delete_source(source_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                  principal: Principal = Depends(current_principal)):
    keys = repo_service.delete_source(db, principal, source_id, request_id=request_id(request))
    db.commit()
    document_service.purge_storage(keys)
    return Response(status_code=204)


@router.post("/sources/{source_id}/reindex", response_model=schemas.JobRef, status_code=202, responses=ERR)
def reindex_source(source_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                   principal: Principal = Depends(current_principal)):
    jobs = repo_service.reindex(db, principal, source_id=source_id, request_id=request_id(request))
    db.commit()
    for j in jobs:
        dispatch_job(j.id)
    return schemas.JobRef(job_ids=[j.id for j in jobs])


# ----------------------------------------------------------------------------- search


@router.get("/search/sources", response_model=schemas.SearchOut, responses=ERR)
def search_sources(q: str = Query(min_length=1, max_length=300), mode: str = Query("keyword"),
                   language: str | None = Query(None, pattern="^(el|en)$"),
                   repository_id: list[uuid.UUID] | None = Query(None), limit: int = Query(20, ge=1, le=50),
                   offset: int = Query(0, ge=0, le=10_000), db: Session = Depends(get_db),
                   principal: Principal = Depends(current_principal)):
    """Keyword or phrase search over INDEXED full-text sources in repositories the caller can
    access (PostgreSQL full-text search, ``ts_rank_cd``). Snippets only where passages may be viewed."""
    if mode not in ("keyword", "phrase"):
        raise ValidationFailed("mode must be 'keyword' or 'phrase'")
    return repo_service.search_sources(db, principal, q, repository_ids=repository_id, mode=mode,
                                       language=language, limit=limit, offset=offset)
