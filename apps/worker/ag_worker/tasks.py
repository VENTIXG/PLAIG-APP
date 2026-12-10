"""Celery tasks. All business logic lives in ag_core.services; tasks only adapt it."""

from __future__ import annotations

import logging
import uuid

from ag_core.db import session_scope
from ag_core.dispatch import dispatch_job
from ag_core.queue import celery_app
from ag_core.services import documents as document_service
from ag_core.services.jobs import recover_stale_jobs, run_job
from celery.signals import worker_ready

log = logging.getLogger("academicguard.worker")

RETRY_BACKOFF_SECONDS = 30


@celery_app.task(name="ag.process_document", bind=True, acks_late=True)
def process_document(self, job_id: str) -> str:
    # The lease owner is the Celery task id: a redelivery of the same message (after a worker
    # crash) carries the same id and may take over immediately.
    outcome = run_job(uuid.UUID(job_id), worker_id=f"celery:{self.request.id}")
    if outcome.status == "RETRY":
        # attempts are bounded by the job's max_attempts (stored in the database)
        dispatch_job(uuid.UUID(job_id), countdown=RETRY_BACKOFF_SECONDS)
    for follow in outcome.followups:
        dispatch_job(follow)
    return outcome.status


@celery_app.task(name="ag.recover_jobs")
def recover_jobs() -> dict:
    with session_scope() as db:
        result = recover_stale_jobs(db)
    to_dispatch = list(dict.fromkeys(result["requeued"] + result["redispatch"]))
    for job_id in to_dispatch:
        dispatch_job(job_id)
    if result["requeued"] or result["failed"]:
        log.warning("recovery: requeued=%d failed=%d", len(result["requeued"]), len(result["failed"]))
    return {k: [str(x) for x in v] for k, v in result.items()}


@celery_app.task(name="ag.purge_storage")
def purge_storage() -> int:
    return document_service.purge_storage()


@celery_app.task(name="ag.apply_retention")
def apply_retention() -> int:
    from ag_core.services.repositories import apply_repository_retention

    with session_scope() as db:
        deleted = document_service.apply_retention(db)
    with session_scope() as db:
        sources = apply_repository_retention(db)
    document_service.purge_storage()
    return len(deleted) + len(sources)


@worker_ready.connect
def _recover_on_start(**_kwargs) -> None:
    # A restarted worker immediately re-queues jobs orphaned by a previous crash.
    try:
        recover_jobs.delay()
    except Exception:  # noqa: BLE001
        log.warning("could not schedule startup recovery")
