from __future__ import annotations

import redis
from ag_core import __version__
from ag_core.authz import Principal, require_platform_admin
from ag_core.config import get_settings
from ag_core.services import operations
from ag_core.services.capabilities import capabilities_dict
from ag_core.storage import get_storage
from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import current_principal, get_db

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health", response_model=schemas.HealthOut)
def health(response: Response, db: Session = Depends(get_db)):
    """Readiness of the database, broker and storage. Contains no versions or configuration."""
    components: dict[str, str] = {}
    try:
        db.execute(text("SELECT 1"))
        components["database"] = "ok"
    except Exception:  # noqa: BLE001
        components["database"] = "unavailable"
    try:
        client = redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=2, socket_timeout=2)
        client.ping()
        components["broker"] = "ok"
    except Exception:  # noqa: BLE001
        components["broker"] = "unavailable"
    try:
        storage = get_storage()
        components["storage"] = "ok" if storage.staging_dir() else "unavailable"
    except Exception:  # noqa: BLE001
        components["storage"] = "unavailable"
    ok = all(v == "ok" for v in components.values())
    if not ok:
        response.status_code = 503
    return schemas.HealthOut(status="ok" if ok else "degraded", components=components)


@router.get("/capabilities", response_model=list[schemas.CapabilityOut])
def capabilities(db: Session = Depends(get_db), _principal: Principal = Depends(current_principal)):
    """What this installation can actually do. Unavailable engines are reported explicitly."""
    return capabilities_dict(db)


@router.get("/about", response_model=schemas.AboutOut)
def about(_principal: Principal = Depends(current_principal)):
    """Server version, for signed-in users (support and update checks). The public health check has none."""
    return schemas.AboutOut(version=__version__)


@router.get("/limits", response_model=schemas.LimitsOut)
def limits(_principal: Principal = Depends(current_principal)):
    """Upload and input limits, so the web client can refuse an oversized file before uploading it."""
    s = get_settings()
    return schemas.LimitsOut(max_upload_bytes=s.max_upload_bytes, max_paste_chars=s.max_paste_chars,
                             min_document_words=s.min_document_words)


@router.get("/operations")
def operations_status(db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    """Installation-wide operational status for platform administrators: readiness, queue depth, responding
    workers, job counts and 24-hour processing metrics, model registry states, provider states, free storage.
    Numbers and states only; no document content, titles or personal data."""
    require_platform_admin(principal)
    return operations.operational_status(db)
