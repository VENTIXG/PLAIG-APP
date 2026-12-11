"""Password recovery without e-mail (production-readiness audit B3).

An institution administrator, or the operator with the CLI, issues a single-use reset link and gives it to the
person through a channel the institution trusts. The administrator never sees or sets the new password.

* Only the SHA-256 hash of the 256-bit token is stored; the token is returned once and never logged or audited.
* A new link replaces any unused link of the same user; links expire after AG_PASSWORD_RESET_TTL_HOURS.
* Using a link sets the password (strength rules apply), marks the link used, signs the account out on every
  device and clears earlier failed sign-in attempts of the account.
* Unknown, used, replaced and expired links, and links of deactivated accounts, all get the same answer.
* Scope: an institution admin may issue links only for members of an institution they administer whose
  memberships all lie in institutions they administer, never for a platform admin (otherwise 404).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import audit
from ..authz import Principal, require_institution_admin
from ..config import get_settings
from ..db import utcnow
from ..errors import NotFound, PasswordResetInvalid, ValidationFailed
from ..models import InstitutionMembership, LoginAttempt, PasswordResetToken, User
from ..security import hash_password, keyed_hash, new_token, token_hash, validate_password_strength
from .auth import normalize_email, revoke_all_sessions

RESET_PATH = "/reset-password"


@dataclass(frozen=True)
class IssuedLink:
    token: str
    expires_at: datetime

    @property
    def path(self) -> str:
        """Relative link. The token is in the fragment, which browsers never send to the server or in Referer."""
        return f"{RESET_PATH}#token={self.token}"


def _issue(db: Session, user: User, *, actor_id: uuid.UUID | None, institution_id: uuid.UUID | None,
           request_id: str | None) -> IssuedLink:
    ttl = get_settings().password_reset_ttl_hours
    now = utcnow()
    db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id,
                                                PasswordResetToken.used_at.is_(None)))
    token = new_token()
    expires = now + timedelta(hours=ttl)
    db.add(PasswordResetToken(user_id=user.id, token_hash=token_hash(token), created_by=actor_id, created_at=now,
                              expires_at=expires))
    audit.record(db, "auth.password_reset_issued", actor_id=actor_id, institution_id=institution_id,
                 target_type="user", target_id=user.id, request_id=request_id, details={"valid_hours": ttl})
    return IssuedLink(token, expires)


def issue_for_member(db: Session, actor: Principal, institution_id: uuid.UUID, user_id: uuid.UUID, *,
                     request_id: str | None = None) -> IssuedLink:
    if not actor.is_platform_admin:
        require_institution_admin(actor, institution_id)
    member = db.execute(select(InstitutionMembership).where(
        InstitutionMembership.institution_id == institution_id, InstitutionMembership.user_id == user_id)
    ).scalar_one_or_none()
    user = db.get(User, user_id) if member is not None else None
    if user is None:
        raise NotFound("Membership not found")
    if not actor.is_platform_admin:
        institutions = {m.institution_id for m in user.memberships}
        if user.is_platform_admin or not institutions.issubset(set(actor.admin_institutions())):
            raise NotFound("Membership not found")
    if user.id == actor.id:
        raise ValidationFailed("Use 'Change password' in Settings for your own account", code="SELF_PASSWORD_RESET")
    if not user.is_active:
        raise ValidationFailed("The account is deactivated; reactivate it first", code="ACCOUNT_INACTIVE")
    return _issue(db, user, actor_id=actor.id, institution_id=institution_id, request_id=request_id)


def issue_for_email(db: Session, email: str) -> IssuedLink:
    """Operator CLI (shell access to the server): any active account, platform administrators included."""
    user = db.execute(select(User).where(func.lower(User.email) == normalize_email(email))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise NotFound("No active account with this e-mail address")
    return _issue(db, user, actor_id=None, institution_id=None, request_id=None)


def complete(db: Session, token: str, new_password: str, *, request_id: str | None = None) -> None:
    row = db.execute(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash(token))
                     .with_for_update()).scalar_one_or_none()
    now = utcnow()
    user = db.get(User, row.user_id) if row is not None else None
    if row is None or row.used_at is not None or row.expires_at <= now or user is None or not user.is_active:
        raise PasswordResetInvalid()
    validate_password_strength(new_password, email=user.email)  # the link stays usable if this fails
    user.password_hash = hash_password(new_password)
    user.password_changed_at = now
    row.used_at = now
    revoke_all_sessions(db, user.id)
    db.execute(delete(LoginAttempt).where(
        LoginAttempt.email_hash == keyed_hash(normalize_email(user.email), "login-email"),
        LoginAttempt.succeeded.is_(False)))
    audit.record(db, "auth.password_reset", actor_id=user.id, target_type="user", target_id=user.id,
                 request_id=request_id)
    db.commit()
