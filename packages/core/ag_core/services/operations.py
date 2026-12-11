"""Operational status for administrators (Phase 5, observability).

Numbers and component states only: no document text, titles, user names or institution names. The
installation-wide view is for platform administrators; readiness exposes component states only."""

from __future__ import annotations

import shutil
from datetime import timedelta

import redis
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import utcnow
from ..models import AnalysisJob, JobStatus, ModelRegistryEntry
from ..storage import get_storage

# The Alembic head this code expects (tests/unit/test_operations.py checks it against migrations/).
EXPECTED_SCHEMA_REVISION = "0005"
QUEUE = "academicguard"


def _broker() -> redis.Redis:
    return redis.Redis.from_url(get_settings().broker_url_effective, socket_connect_timeout=2, socket_timeout=2)


def broker_ok() -> bool:
    """Whether the job queue answers: a Redis PING, or a connection through kombu for the database transport."""
    try:
        if get_settings().broker_is_redis:
            _broker().ping()
        else:
            from ..queue import celery_app

            with celery_app.connection_for_write() as conn:
                conn.ensure_connection(max_retries=1, timeout=2)
        return True
    except Exception:  # noqa: BLE001
        return False


def queue_depth() -> int:
    if get_settings().broker_is_redis:
        return int(_broker().llen(QUEUE))
    from ..queue import celery_app

    with celery_app.connection_for_read() as conn:
        return int(conn.default_channel.queue_declare(QUEUE, passive=True).message_count)


def readiness(db: Session) -> dict:
    comp: dict[str, str] = {}
    try:
        rev = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        comp["database"] = "ok"
        comp["schema"] = "ok" if rev == EXPECTED_SCHEMA_REVISION else "migration_required"
    except Exception:  # noqa: BLE001
        comp["database"] = "unavailable"
        comp["schema"] = "unknown"
    comp["broker"] = "ok" if broker_ok() else "unavailable"
    try:
        comp["storage"] = "ok" if get_storage().staging_dir() else "unavailable"
    except Exception:  # noqa: BLE001
        comp["storage"] = "unavailable"
    return {"ready": all(v == "ok" for v in comp.values()), "components": comp}


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    return round(v[min(len(v) - 1, int(q * (len(v) - 1) + 0.5))], 3)


def operational_status(db: Session, *, ping_workers: bool = True) -> dict:
    s = get_settings()
    out: dict = {"readiness": readiness(db)}
    try:
        out["queue"] = {"name": QUEUE, "depth": queue_depth()}
    except Exception:  # noqa: BLE001
        out["queue"] = {"name": QUEUE, "depth": None, "status": "broker_unavailable"}
    workers: dict = {"responding": None}
    if ping_workers:
        try:
            from ..queue import celery_app

            replies = celery_app.control.ping(timeout=1.0) or []
            workers = {"responding": len(replies)}
        except Exception:  # noqa: BLE001
            workers = {"responding": None, "status": "broker_unavailable"}
    out["workers"] = workers
    rows = db.execute(select(AnalysisJob.job_type, AnalysisJob.status, func.count())
                      .group_by(AnalysisJob.job_type, AnalysisJob.status)).all()
    by: dict[str, dict[str, int]] = {}
    for jt, st, n in rows:
        by.setdefault(str(jt), {})[str(st)] = int(n)
    stale_before = utcnow() - timedelta(seconds=s.job_stale_after_seconds)
    out["jobs"] = {
        "by_type_and_status": by,
        "running_with_stale_heartbeat": int(db.scalar(select(func.count()).select_from(AnalysisJob).where(
            AnalysisJob.status == JobStatus.RUNNING, AnalysisJob.heartbeat_at < stale_before)) or 0),
        "queued_older_than_requeue_window": int(db.scalar(select(func.count()).select_from(AnalysisJob).where(
            AnalysisJob.status == JobStatus.QUEUED,
            AnalysisJob.queued_at < utcnow() - timedelta(seconds=s.job_requeue_queued_after_seconds))) or 0),
    }
    since = utcnow() - timedelta(hours=24)
    recent = db.execute(select(AnalysisJob.job_type, AnalysisJob.status, AnalysisJob.error_code,
                               func.extract("epoch", AnalysisJob.finished_at - AnalysisJob.started_at))
                        .where(AnalysisJob.finished_at >= since)).all()
    metrics: dict[str, dict] = {}
    for jt, st, code, dur in recent:
        m = metrics.setdefault(str(jt), {"finished": 0, "failed": 0, "failure_codes": {}, "_d": []})
        m["finished"] += 1
        if st == JobStatus.FAILED:
            m["failed"] += 1
            m["failure_codes"][code or "UNKNOWN"] = m["failure_codes"].get(code or "UNKNOWN", 0) + 1
        if dur is not None and st == JobStatus.COMPLETED:
            m["_d"].append(float(dur))
    for m in metrics.values():
        d = m.pop("_d")
        m["duration_s_p50"], m["duration_s_p95"] = _pct(d, 0.5), _pct(d, 0.95)
    out["processing_last_24h"] = metrics
    out["models"] = [{"task": e.task, "name": e.name, "version": e.version, "status": e.status,
                      "languages": list(e.languages or [])}
                     for e in db.execute(select(ModelRegistryEntry).order_by(ModelRegistryEntry.name)).scalars()]
    from .provider_status import provider_statuses

    out["providers"] = provider_statuses()
    try:
        du = shutil.disk_usage(s.storage_root)
        out["storage"] = {"free_bytes": du.free, "total_bytes": du.total}
    except OSError:
        out["storage"] = {"free_bytes": None, "total_bytes": None}
    return out
