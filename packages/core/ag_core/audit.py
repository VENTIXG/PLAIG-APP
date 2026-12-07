"""Audit trail. Records who did what to which object — never document content."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from .models import AuditEvent

log = logging.getLogger("academicguard.audit")

_FORBIDDEN_DETAIL_KEYS = {"text", "raw_text", "content", "password", "token", "excerpt"}


def record(
    db: Session,
    action: str,
    *,
    actor_id: uuid.UUID | None = None,
    institution_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | str | None = None,
    outcome: str = "success",
    ip_hash: str | None = None,
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    details = dict(details or {})
    for key in list(details):
        if key.lower() in _FORBIDDEN_DETAIL_KEYS:
            raise ValueError(f"audit details must not contain '{key}'")
    db.add(AuditEvent(
        action=action, actor_user_id=actor_id, institution_id=institution_id, target_type=target_type,
        target_id=str(target_id) if target_id is not None else None, outcome=outcome, ip_hash=ip_hash,
        request_id=request_id, details=details,
    ))
    log.info("audit action=%s outcome=%s target=%s:%s", action, outcome, target_type, target_id)
