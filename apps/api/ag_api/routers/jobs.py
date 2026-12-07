from __future__ import annotations

import uuid

from ag_core.authz import Principal, get_job
from ag_core.dispatch import dispatch_job
from ag_core.services import jobs as job_service
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import current_principal, get_db
from ..presenters import job_out

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=schemas.JobOut, responses={404: {"model": schemas.ErrorResponse}})
def get_job_route(job_id: uuid.UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    return job_out(get_job(db, principal, job_id))


@router.post("/{job_id}/cancel", response_model=schemas.JobOut, responses={409: {"model": schemas.ErrorResponse}})
def cancel(job_id: uuid.UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    job = job_service.cancel_job(db, principal, job_id)
    db.commit()
    db.refresh(job)
    return job_out(job)


@router.post("/{job_id}/retry", response_model=schemas.JobOut, responses={409: {"model": schemas.ErrorResponse}})
def retry(job_id: uuid.UUID, db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    job = job_service.retry_job(db, principal, job_id)
    db.commit()
    dispatch_job(job.id)
    db.expire_all()
    return job_out(get_job(db, principal, job_id))
