"""Reporting platform (Phase 4): overview counts, private teacher reviews, user preferences,
report exports, and read-only administrative views (audit events, model registry, retention)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal
from urllib.parse import quote

from ag_core.authz import Principal
from ag_core.services import admin_views
from ag_core.services import overview as overview_service
from ag_core.services import preferences as pref_service
from ag_core.services import reporting as report_service
from ag_core.services import reviews as review_service
from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import current_principal, get_db, request_id

router = APIRouter(tags=["reporting"])

ERR = {403: {"model": schemas.ErrorResponse}, 404: {"model": schemas.ErrorResponse},
       422: {"model": schemas.ErrorResponse}}


# --------------------------------------------------------------------------- overview


@router.get("/overview", response_model=schemas.OverviewOut, responses=ERR)
def get_overview(date_from: datetime | None = Query(None, alias="from"),
                 date_to: datetime | None = Query(None, alias="to"), classroom_id: uuid.UUID | None = None,
                 db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    """Counts of documents, jobs and analyses inside the caller's scope, plus engine availability.
    Contains no scores, rankings or per-student figures."""
    return overview_service.overview(db, principal, date_from=date_from, date_to=date_to, classroom_id=classroom_id)


# --------------------------------------------------------------------------- preferences


@router.get("/me/preferences", response_model=schemas.PreferencesOut)
def get_preferences(db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return pref_service.get_preferences(db, principal)


@router.put("/me/preferences", response_model=schemas.PreferencesOut, responses=ERR)
def put_preferences(body: schemas.PreferencesUpdate, request: Request, db: Session = Depends(get_db),
                    principal: Principal = Depends(current_principal)):
    changes = body.model_dump(exclude_unset=True, mode="json")
    out = pref_service.update_preferences(db, principal, changes, request_id=request_id(request))
    db.commit()
    return out


# --------------------------------------------------------------------------- teacher review


@router.get("/documents/{document_id}/review", response_model=schemas.ReviewOut, responses=ERR)
def get_review(document_id: uuid.UUID, db: Session = Depends(get_db),
               principal: Principal = Depends(current_principal)):
    """The caller's own private review of the document's latest version."""
    version, review = review_service.get_review(db, principal, document_id)
    return review_service.review_dict(db, version, review)


@router.put("/documents/{document_id}/review", response_model=schemas.ReviewOut, responses=ERR)
def put_review_status(document_id: uuid.UUID, body: schemas.ReviewStatusUpdate, request: Request,
                      db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    review_service.set_status(db, principal, document_id, body.status, request_id=request_id(request))
    db.commit()
    version, review = review_service.get_review(db, principal, document_id)
    return review_service.review_dict(db, version, review)


@router.post("/documents/{document_id}/review/entries", response_model=schemas.ReviewOut, status_code=201,
             responses=ERR)
def add_review_entry(document_id: uuid.UUID, body: schemas.ReviewEntryCreate, request: Request,
                     db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    review_service.add_entry(db, principal, document_id, **body.model_dump(), request_id=request_id(request))
    db.commit()
    version, review = review_service.get_review(db, principal, document_id)
    return review_service.review_dict(db, version, review)


@router.delete("/documents/{document_id}/review/entries/{entry_id}", status_code=204, responses=ERR)
def delete_review_entry(document_id: uuid.UUID, entry_id: uuid.UUID, request: Request,
                        db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    review_service.delete_entry(db, principal, document_id, entry_id, request_id=request_id(request))
    db.commit()
    return Response(status_code=204)


# --------------------------------------------------------------------------- exports


MEDIA = {"json": "application/json; charset=utf-8", "csv": "text/csv; charset=utf-8", "pdf": "application/pdf"}


def _attachment(name: str) -> str:
    safe = "".join(ch for ch in name if ch.isalnum() or ch in "-_.")[:80] or "report"
    return f"attachment; filename=\"{safe}\"; filename*=UTF-8''{quote(safe)}"


@router.get("/documents/{document_id}/export", responses={**ERR, 200: {"content": {
    "application/json": {}, "text/csv": {}, "application/pdf": {}}}})
def export_report(document_id: uuid.UUID, request: Request, format: Literal["json", "csv", "pdf"] = "pdf",
                  include_review: bool = False, language: Literal["en", "el"] = "en",
                  db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    """Export the stored results of the document's latest version. Similarity, AI-writing and
    integrity stay separate sections; source passages follow the caller's passage permissions;
    the caller's own review notes are included only with ``include_review=true``. ``language``
    sets the PDF labels only — it never changes any result."""
    bundle = report_service.build_report(db, principal, document_id, include_review=include_review)
    report_service.record_export(db, principal, document_id, format, include_review, request_id(request))
    db.commit()
    if format == "json":
        body: bytes | str = report_service.to_json(bundle)
    elif format == "csv":
        body = "﻿" + report_service.to_csv(bundle)  # BOM so spreadsheet tools read Greek as UTF-8
    else:
        body = report_service.to_pdf(bundle, language)
    return Response(content=body, media_type=MEDIA[format],
                    headers={"Content-Disposition": _attachment(f"report-{document_id}.{format}")})


@router.post("/exports/documents", responses={**ERR, 200: {"content": {"application/json": {}, "text/csv": {}}}})
def bulk_export(body: schemas.BulkExportRequest, request: Request, db: Session = Depends(get_db),
                principal: Principal = Depends(current_principal)):
    """One summary row per document (statuses and the stored similarity percentages, no combined
    score). Every id must be accessible to the caller, otherwise the whole request is 404."""
    content = report_service.bulk_export(db, principal, body.document_ids, body.format,
                                         request_id=request_id(request))
    db.commit()
    if body.format == "csv":
        content = "﻿" + content
    return Response(content=content, media_type=MEDIA[body.format],
                    headers={"Content-Disposition": _attachment(f"documents.{body.format}")})


# --------------------------------------------------------------------------- administration views


@router.get("/admin/audit-events", response_model=schemas.AuditEventList, responses=ERR)
def audit_events(institution_id: uuid.UUID | None = None, action: str | None = Query(None, max_length=80),
                 limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                 db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    rows, total = admin_views.list_audit_events(db, principal, institution_id=institution_id, action=action,
                                                limit=limit, offset=offset)
    return schemas.AuditEventList(items=[admin_views.audit_dict(r) for r in rows], total=total, limit=limit,
                                  offset=offset)


@router.get("/models", response_model=list[schemas.ModelOut])
def list_models(db: Session = Depends(get_db), _principal: Principal = Depends(current_principal)):
    """Every registered model with its status. Only ``validated`` models are ever used."""
    return [admin_views.model_dict(m) for m in admin_views.list_models(db)]


@router.get("/models/{model_id}", response_model=schemas.ModelOut, responses=ERR)
def get_model(model_id: uuid.UUID, db: Session = Depends(get_db), _principal: Principal = Depends(current_principal)):
    """A model card with its stored evaluation evidence (as registered; never recomputed here)."""
    return admin_views.model_dict(admin_views.get_model(db, model_id), evaluation=True)


@router.patch("/admin/models/{model_id}", response_model=schemas.ModelOut, responses=ERR)
def set_model_status(model_id: uuid.UUID, body: schemas.ModelStatusUpdate, request: Request,
                     db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    m = admin_views.set_model_status(db, principal, model_id, body.status, request_id=request_id(request))
    db.commit()
    return admin_views.model_dict(m, evaluation=True)


@router.get("/institutions/{institution_id}/retention", response_model=schemas.RetentionOut, responses=ERR)
def retention(institution_id: uuid.UUID, db: Session = Depends(get_db),
              principal: Principal = Depends(current_principal)):
    return admin_views.retention_view(db, principal, institution_id)
