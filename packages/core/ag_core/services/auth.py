"""Session authentication.

* Opaque random session tokens in an HttpOnly cookie; only SHA-256 hashes are stored.
* Synchronizer CSRF token per session (hash stored) required on state-changing requests.
* Absolute and idle expiry; logout and deactivation revoke sessions server-side.
* Login rate limiting per account (email hash) and per client (IP hash), stored in the DB.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import audit
from ..authz import Principal, load_principal
from ..config import get_settings
from ..db import utcnow
from ..errors import AuthenticationRequired, CsrfFailed, InvalidCredentials, RateLimited, SessionExpired
from ..models import AuthSession, LoginAttempt, User
from ..security import (
    constant_time_equals,
    dummy_hash,
    hash_password,
    keyed_hash,
    needs_rehash,
    new_token,
    token_hash,
    validate_password_strength,
    verify_password,
)


@dataclass
class LoginResult:
    user: User
    session: AuthSession
    session_token: str
    csrf_token: str


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _check_rate_limit(db: Session, email_h: str, ip_h: str | None) -> None:
    s = get_settings()
    since = utcnow() - timedelta(minutes=s.login_failure_window_minutes)
    account_failures = db.scalar(
        select(func.count()).select_from(LoginAttempt).where(
            LoginAttempt.email_hash == email_h, LoginAttempt.succeeded.is_(False), LoginAttempt.attempted_at >= since))
    if account_failures >= s.login_max_failures_per_account:
        raise RateLimited("Too many failed sign-in attempts for this account; try again later",
                          code="LOGIN_RATE_LIMITED", details={"retry_after_minutes": s.login_failure_window_minutes})
    if ip_h:
        ip_failures = db.scalar(
            select(func.count()).select_from(LoginAttempt).where(
                LoginAttempt.ip_hash == ip_h, LoginAttempt.succeeded.is_(False), LoginAttempt.attempted_at >= since))
        if ip_failures >= s.login_max_failures_per_ip:
            raise RateLimited("Too many failed sign-in attempts; try again later", code="LOGIN_RATE_LIMITED",
                              details={"retry_after_minutes": s.login_failure_window_minutes})


def login(db: Session, email: str, password: str, *, ip: str | None = None, user_agent: str | None = None,
          request_id: str | None = None) -> LoginResult:
    s = get_settings()
    email_n = normalize_email(email)
    email_h = keyed_hash(email_n, "login-email")
    ip_h = keyed_hash(ip, "client-ip") if ip else None
    _check_rate_limit(db, email_h, ip_h)

    user = db.execute(select(User).where(func.lower(User.email) == email_n)).scalar_one_or_none()
    ok = verify_password(user.password_hash if user else dummy_hash(), password)
    if not ok or user is None or not user.is_active:
        db.add(LoginAttempt(email_hash=email_h, ip_hash=ip_h, succeeded=False))
        audit.record(db, "auth.login", actor_id=user.id if user else None, outcome="failure", ip_hash=ip_h,
                     request_id=request_id,
                     details={"reason": "inactive" if (user and ok and not user.is_active) else "bad_credentials"})
        db.commit()
        raise InvalidCredentials()

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    token, csrf = new_token(), new_token()
    now = utcnow()
    sess = AuthSession(user_id=user.id, token_hash=token_hash(token), csrf_token_hash=token_hash(csrf),
                       created_at=now, last_seen_at=now, expires_at=now + timedelta(hours=s.session_absolute_hours),
                       ip_hash=ip_h, user_agent=(user_agent or "")[:300] or None)
    db.add(sess)
    db.add(LoginAttempt(email_hash=email_h, ip_hash=ip_h, succeeded=True))
    db.flush()  # assigns the session id recorded in the audit event
    user.last_login_at = now
    audit.record(db, "auth.login", actor_id=user.id, ip_hash=ip_h, request_id=request_id, target_type="session",
                 target_id=sess.id)
    db.commit()
    return LoginResult(user, sess, token, csrf)


def authenticate(db: Session, token: str | None, *, touch: bool = True) -> Principal:
    if not token:
        raise AuthenticationRequired()
    s = get_settings()
    sess = db.execute(select(AuthSession).where(AuthSession.token_hash == token_hash(token))).scalar_one_or_none()
    if sess is None or sess.revoked_at is not None:
        raise AuthenticationRequired()
    now = utcnow()
    if sess.expires_at <= now or sess.last_seen_at <= now - timedelta(minutes=s.session_idle_minutes):
        sess.revoked_at = now
        db.commit()
        raise SessionExpired()
    user = db.get(User, sess.user_id)
    if user is None or not user.is_active:
        sess.revoked_at = now
        db.commit()
        raise AuthenticationRequired()
    if touch and (now - sess.last_seen_at).total_seconds() > 30:
        sess.last_seen_at = now
        db.commit()
    return load_principal(db, user, sess.id)


def verify_csrf(db: Session, principal: Principal, csrf_header: str | None) -> None:
    if not csrf_header or principal.session_id is None:
        raise CsrfFailed()
    sess = db.get(AuthSession, principal.session_id)
    if sess is None or not constant_time_equals(sess.csrf_token_hash, token_hash(csrf_header)):
        raise CsrfFailed()


def logout(db: Session, principal: Principal, *, request_id: str | None = None) -> None:
    if principal.session_id is not None:
        db.execute(update(AuthSession).where(AuthSession.id == principal.session_id).values(revoked_at=utcnow()))
    audit.record(db, "auth.logout", actor_id=principal.id, request_id=request_id, target_type="session",
                 target_id=principal.session_id)
    db.commit()


def revoke_all_sessions(db: Session, user_id: uuid.UUID, *, except_session: uuid.UUID | None = None) -> int:
    stmt = update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    if except_session is not None:
        stmt = stmt.where(AuthSession.id != except_session)
    return db.execute(stmt.values(revoked_at=utcnow())).rowcount or 0


def change_password(db: Session, principal: Principal, current: str, new: str, *,
                    request_id: str | None = None) -> None:
    user = principal.user
    if not verify_password(user.password_hash, current):
        audit.record(db, "auth.password_change", actor_id=user.id, outcome="failure", request_id=request_id)
        db.commit()
        raise InvalidCredentials("Current password is incorrect")
    validate_password_strength(new, email=user.email)
    user.password_hash = hash_password(new)
    user.password_changed_at = utcnow()
    revoke_all_sessions(db, user.id, except_session=principal.session_id)
    audit.record(db, "auth.password_change", actor_id=user.id, request_id=request_id)
    db.commit()
