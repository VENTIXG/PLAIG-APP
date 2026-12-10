"""Hand jobs to the execution backend AFTER the creating transaction has committed.

Modes (AG_JOB_DISPATCH):
* ``celery`` — publish the job id to Redis for a Celery worker (default)
* ``inline`` — run synchronously in the calling process (development / tests)
* ``none``   — do nothing (tests drive the runner explicitly; recovery sweep would dispatch)
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import update

from .config import get_settings
from .db import session_scope, utcnow
from .models import AnalysisJob

log = logging.getLogger("academicguard.dispatch")

PROCESS_TASK = "ag.process_document"  # executes any job type (name kept for compatibility)


def dispatch_job(job_id: uuid.UUID, *, countdown: int | None = None) -> bool:
    mode = get_settings().job_dispatch
    if mode == "none":
        return False
    if mode == "inline":
        from .services.jobs import run_job

        _mark_dispatched(job_id)
        for _ in range(get_settings().job_max_attempts):
            outcome = run_job(job_id, worker_id=f"inline:{job_id}")
            if outcome.status != "RETRY":
                break
        for follow in outcome.followups:
            dispatch_job(follow)
        return True
    from .queue import celery_app

    try:
        celery_app.send_task(PROCESS_TASK, args=[str(job_id)], countdown=countdown,
                             task_id=f"{job_id}:{uuid.uuid4().hex[:8]}")
    except Exception as exc:  # noqa: BLE001 - broker outage: the job stays QUEUED; recovery re-dispatches
        log.warning("could not publish job %s to the broker (%s); it remains queued", job_id, type(exc).__name__)
        return False
    _mark_dispatched(job_id)
    return True


def _mark_dispatched(job_id: uuid.UUID) -> None:
    with session_scope() as db:
        db.execute(update(AnalysisJob).where(AnalysisJob.id == job_id).values(dispatched_at=utcnow()))
