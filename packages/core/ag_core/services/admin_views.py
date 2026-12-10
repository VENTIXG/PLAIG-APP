"""Read-only administrative views (Phase 4): audit events, the model registry and retention.

* Audit events: platform administrators see every event; institution administrators see the
  events of their institutions; nobody else sees any. Audit rows never contain document text.
* Model registry: readable by every signed-in user (model cards are not sensitive and teachers
  need them to interpret results). Changing a model's status is limited to platform
  administrators, and only towards withdrawal/deprecation — validation requires evaluation
  evidence and stays a CLI operation (``academicguard register-ai-model``).
* Retention: institution policies are readable by members; the installation default is shown.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import audit
from ..authz import Principal, require_member, require_platform_admin
from ..config import get_settings
from ..db import utcnow
from ..errors import Forbidden, NotFound, ValidationFailed
from ..models import AuditEvent, ModelRegistryEntry, RetentionPolicy


def list_audit_events(db: Session, p: Principal, *, institution_id: uuid.UUID | None = None,
                      action: str | None = None, limit: int = 100, offset: int = 0) -> tuple[list[AuditEvent], int]:
    q = select(AuditEvent)
    if not p.is_platform_admin:
        admin_of = p.admin_institutions()
        if not admin_of:
            raise Forbidden("Only administrators can read audit events")
        if institution_id is not None and institution_id not in admin_of:
            raise NotFound("Institution not found")
        q = q.where(AuditEvent.institution_id.in_([institution_id] if institution_id else admin_of))
    elif institution_id is not None:
        q = q.where(AuditEvent.institution_id == institution_id)
    if action:
        q = q.where(or_(AuditEvent.action == action, AuditEvent.action.startswith(action.rstrip(".") + ".")))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.execute(q.order_by(AuditEvent.id.desc()).limit(min(limit, 500)).offset(offset)).scalars().all()
    return list(rows), int(total or 0)


def audit_dict(e: AuditEvent) -> dict:
    return {"id": e.id, "occurred_at": e.occurred_at.isoformat(), "actor_user_id": e.actor_user_id and str(
        e.actor_user_id), "institution_id": e.institution_id and str(e.institution_id), "action": e.action,
        "target_type": e.target_type, "target_id": e.target_id, "outcome": e.outcome, "request_id": e.request_id,
        "details": e.details or {}}


def model_dict(m: ModelRegistryEntry, *, evaluation: bool = False) -> dict:
    ev = m.evaluation or {}
    out = {"id": str(m.id), "task": m.task, "name": m.name, "version": m.version, "languages": list(m.languages or []),
           "status": m.status, "artifact_sha256": m.artifact_sha256, "notes": m.notes,
           "created_at": m.created_at.isoformat(), "validated_at": m.validated_at.isoformat() if m.validated_at
           else None, "has_evaluation": bool(ev)}
    if evaluation:
        out["evaluation"] = ev
    return out


def list_models(db: Session) -> list[ModelRegistryEntry]:
    return list(db.execute(select(ModelRegistryEntry).order_by(ModelRegistryEntry.task, ModelRegistryEntry.name,
                                                                ModelRegistryEntry.created_at.desc())).scalars())


def get_model(db: Session, model_id: uuid.UUID) -> ModelRegistryEntry:
    m = db.get(ModelRegistryEntry, model_id)
    if m is None:
        raise NotFound("Model not found")
    return m


def set_model_status(db: Session, p: Principal, model_id: uuid.UUID, status: str,
                     request_id: str | None = None) -> ModelRegistryEntry:
    require_platform_admin(p)
    if status not in ("withdrawn", "deprecated"):
        raise ValidationFailed("only 'withdrawn' or 'deprecated' can be set here; validation requires evaluation "
                               "evidence and is done with the register-ai-model command", code="INVALID_MODEL_STATUS")
    m = get_model(db, model_id)
    if m.status == "withdrawn":
        raise ValidationFailed("the model is already withdrawn", code="INVALID_MODEL_STATUS")
    previous = m.status
    m.status = status
    audit.record(db, "model.status", actor_id=p.id, target_type="model", target_id=m.id, request_id=request_id,
                 details={"from": previous, "to": status, "name": m.name, "version": m.version,
                          "at": utcnow().isoformat()})
    return m


def retention_view(db: Session, p: Principal, institution_id: uuid.UUID) -> dict:
    require_member(p, institution_id)
    s = get_settings()
    policies = db.execute(select(RetentionPolicy).where(RetentionPolicy.institution_id == institution_id)
                          .order_by(RetentionPolicy.created_at)).scalars().all()
    return {"institution_id": str(institution_id),
            "installation_default_retention_days": s.default_retention_days,
            "external_transmission_enabled": s.external_transmission_enabled,
            "policies": [{"id": str(r.id), "name": r.name, "applies_to": r.applies_to, "retain_days": r.retain_days,
                          "action": r.action, "is_active": r.is_active, "created_at": r.created_at.isoformat()}
                         for r in policies]}
