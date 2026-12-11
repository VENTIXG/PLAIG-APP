"""Celery application (producer + worker configuration).

The database is the source of truth for job state; Celery only carries job IDs. Messages are
acknowledged late and re-queued if a worker dies, and job execution is idempotent.
"""

from __future__ import annotations

from celery import Celery

from .config import get_settings

_settings = get_settings()

celery_app = Celery("academicguard", broker=_settings.broker_url_effective)
celery_app.conf.update(
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_serializer="json",
    accept_content=["json"],
    task_default_queue="academicguard",
    # hard limit above the sandbox wall-clock limit; the job lease expires after job_stale_after_seconds
    task_time_limit=_settings.extraction_wall_seconds + 180,
    task_soft_time_limit=_settings.extraction_wall_seconds + 120,
    # Redis: unacknowledged messages come back after the visibility timeout. The SQLAlchemy transport passes its
    # transport options to create_engine, so it gets engine options instead (the job rows stay the source of
    # truth either way: recover-stale-jobs re-dispatches what a dead worker left behind).
    broker_transport_options=(
        {"visibility_timeout": max(3600, _settings.job_stale_after_seconds * 2)} if _settings.broker_is_redis
        else {"pool_pre_ping": True}),
    broker_connection_retry_on_startup=True,
    worker_hijack_root_logger=False,
    beat_schedule={
        "recover-stale-jobs": {"task": "ag.recover_jobs", "schedule": 60.0},
        "purge-storage": {"task": "ag.purge_storage", "schedule": 300.0},
        "apply-retention": {"task": "ag.apply_retention", "schedule": 3600.0},
    },
)
