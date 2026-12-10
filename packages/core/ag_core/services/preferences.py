"""Per-user preferences (Phase 4). Every stored value has an effect:

* ``theme`` — applied by the web client on every page load (persisted here, not in the browser).
* ``default_analyses`` — pre-selects the analyses of the New Analysis wizard.
* ``default_repository_ids`` — pre-selects repositories; only repositories the user may match
  against can be stored, and ones that later become inaccessible are dropped when read.
* ``default_retention_days`` — documents the user uploads get ``retention_until`` = upload time +
  N days, after which the retention task deletes them (services/documents.apply_retention).
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..authz import Principal, repository_scope
from ..db import utcnow
from ..errors import ValidationFailed
from ..models import SourceRepository, UserPreference

ANALYSES = ("similarity", "ai_writing", "integrity")
THEMES = ("system", "light", "dark")


def _accessible_repo_ids(db: Session, p: Principal, ids: list[str]) -> list[str]:
    if not ids:
        return []
    try:
        wanted = [uuid.UUID(i) for i in ids]
    except ValueError:
        raise ValidationFailed("repository ids must be UUIDs", code="INVALID_PREFERENCES") from None
    ok = set(db.execute(repository_scope(p).with_only_columns(SourceRepository.id).where(
        SourceRepository.id.in_(wanted), SourceRepository.status == "active")).scalars())
    return [str(i) for i in wanted if i in ok]


def get_preferences(db: Session, p: Principal) -> dict:
    row = db.get(UserPreference, p.id)
    if row is None:
        return {"theme": "system", "default_analyses": ["similarity"], "default_repository_ids": [],
                "default_retention_days": None, "updated_at": None}
    return {"theme": row.theme, "default_analyses": list(row.default_analyses),
            "default_repository_ids": _accessible_repo_ids(db, p, list(row.default_repository_ids)),
            "default_retention_days": row.default_retention_days, "updated_at": row.updated_at.isoformat()}


def update_preferences(db: Session, p: Principal, changes: dict, request_id: str | None = None) -> dict:
    row = db.get(UserPreference, p.id)
    if row is None:
        row = UserPreference(user_id=p.id, theme="system", default_analyses=["similarity"],
                             default_repository_ids=[], default_retention_days=None)
        db.add(row)
    if "theme" in changes and changes["theme"] is not None:
        if changes["theme"] not in THEMES:
            raise ValidationFailed("unknown theme", code="INVALID_PREFERENCES")
        row.theme = changes["theme"]
    if "default_analyses" in changes and changes["default_analyses"] is not None:
        values = list(dict.fromkeys(changes["default_analyses"]))
        if any(v not in ANALYSES for v in values):
            raise ValidationFailed("unknown analysis", code="INVALID_PREFERENCES", details={"allowed": list(ANALYSES)})
        row.default_analyses = values
    if "default_repository_ids" in changes and changes["default_repository_ids"] is not None:
        ids = [str(i) for i in changes["default_repository_ids"]]
        ok = _accessible_repo_ids(db, p, ids)
        if len(ok) != len(set(ids)):
            raise ValidationFailed("one or more repositories are not available to you", code="INVALID_PREFERENCES")
        row.default_repository_ids = ok
    if "default_retention_days" in changes:
        days = changes["default_retention_days"]
        if days is not None and not (1 <= int(days) <= 3650):
            raise ValidationFailed("retention must be between 1 and 3650 days", code="INVALID_PREFERENCES")
        row.default_retention_days = days
    row.updated_at = utcnow()
    db.flush()
    audit.record(db, "preferences.update", actor_id=p.id, target_type="user", target_id=p.id, request_id=request_id,
                 details={"fields": sorted(k for k in changes if k in (
                     "theme", "default_analyses", "default_repository_ids", "default_retention_days"))})
    return get_preferences(db, p)


def retention_days_for(db: Session, user_id: uuid.UUID) -> int | None:
    row = db.execute(select(UserPreference.default_retention_days).where(UserPreference.user_id == user_id)
                     ).scalar_one_or_none()
    return row
