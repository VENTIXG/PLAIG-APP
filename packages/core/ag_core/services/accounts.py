"""Institutions, user accounts and memberships. There is no public self-registration:
platform admins are created with the CLI, everyone else by an administrator."""

from __future__ import annotations

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..authz import Principal, require_institution_admin, require_platform_admin
from ..db import utcnow
from ..errors import Conflict, NotFound, ValidationFailed
from ..models import Institution, InstitutionMembership, MembershipStatus, Role, RoleCode, User
from ..security import hash_password, validate_password_strength
from .auth import normalize_email, revoke_all_sessions

_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])?$")
_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")


def _role(db: Session, code: str) -> Role:
    role = db.execute(select(Role).where(Role.code == code)).scalar_one_or_none()
    if role is None:
        raise ValidationFailed(f"unknown role '{code}'", code="UNKNOWN_ROLE")
    return role


def create_institution(db: Session, name: str, slug: str, *, actor: Principal | None = None) -> Institution:
    if actor is not None:
        require_platform_admin(actor)
    slug = slug.strip().lower()
    if not _SLUG_RE.match(slug):
        raise ValidationFailed("slug must be lowercase letters, digits and hyphens", code="INVALID_SLUG")
    if db.execute(select(Institution).where(Institution.slug == slug)).scalar_one_or_none():
        raise Conflict("An institution with this slug already exists", code="INSTITUTION_EXISTS")
    inst = Institution(name=name.strip(), slug=slug)
    db.add(inst)
    db.flush()
    audit.record(db, "institution.create", actor_id=actor.id if actor else None, institution_id=inst.id,
                 target_type="institution", target_id=inst.id)
    return inst


def create_user(db: Session, email: str, display_name: str, password: str, *, is_platform_admin: bool = False,
                actor: Principal | None = None) -> User:
    email_n = normalize_email(email)
    if not _EMAIL_RE.match(email_n):
        raise ValidationFailed("invalid email address", code="INVALID_EMAIL")
    validate_password_strength(password, email=email_n)
    if db.execute(select(User).where(func.lower(User.email) == email_n)).scalar_one_or_none():
        raise Conflict("An account with this email already exists", code="ACCOUNT_EXISTS")
    user = User(email=email_n, display_name=display_name.strip()[:200] or email_n,
                password_hash=hash_password(password), is_platform_admin=is_platform_admin)
    db.add(user)
    db.flush()
    audit.record(db, "user.create", actor_id=actor.id if actor else None, target_type="user", target_id=user.id,
                 details={"platform_admin": is_platform_admin})
    return user


def add_membership(db: Session, user: User, institution_id: uuid.UUID, role_code: str, *,
                   actor: Principal | None = None) -> InstitutionMembership:
    if actor is not None and not actor.is_platform_admin:
        require_institution_admin(actor, institution_id)
    if db.get(Institution, institution_id) is None:
        raise NotFound("Institution not found")
    existing = db.execute(select(InstitutionMembership).where(
        InstitutionMembership.user_id == user.id, InstitutionMembership.institution_id == institution_id)
    ).scalar_one_or_none()
    if existing:
        raise Conflict("User is already a member of this institution", code="MEMBERSHIP_EXISTS")
    m = InstitutionMembership(user_id=user.id, institution_id=institution_id, role_id=_role(db, role_code).id)
    db.add(m)
    db.flush()
    audit.record(db, "membership.create", actor_id=actor.id if actor else None, institution_id=institution_id,
                 target_type="user", target_id=user.id, details={"role": role_code})
    return m


def create_member_account(db: Session, actor: Principal, institution_id: uuid.UUID, email: str, display_name: str,
                          password: str, role_code: str = RoleCode.TEACHER) -> User:
    """Institution admin (or platform admin) creates a teacher/admin account in an institution."""
    if not actor.is_platform_admin:
        require_institution_admin(actor, institution_id)
    if role_code not in (RoleCode.TEACHER, RoleCode.INSTITUTION_ADMIN):
        raise ValidationFailed("invalid role", code="UNKNOWN_ROLE")
    user = create_user(db, email, display_name, password, actor=actor)
    add_membership(db, user, institution_id, role_code, actor=actor)
    return user


def list_members(db: Session, actor: Principal, institution_id: uuid.UUID) -> list[InstitutionMembership]:
    if not actor.is_platform_admin:
        require_institution_admin(actor, institution_id)
    return list(db.execute(select(InstitutionMembership).where(
        InstitutionMembership.institution_id == institution_id)).scalars())


def get_membership(db: Session, actor: Principal, institution_id: uuid.UUID,
                   user_id: uuid.UUID) -> InstitutionMembership:
    """The membership of ``user_id`` in ``institution_id``, for an administrator of that institution (or a
    platform admin). Checked before any change, so nothing is modified for a user outside that institution."""
    if not actor.is_platform_admin:
        require_institution_admin(actor, institution_id)
    m = db.execute(select(InstitutionMembership).where(
        InstitutionMembership.institution_id == institution_id, InstitutionMembership.user_id == user_id)
    ).scalar_one_or_none()
    if m is None:
        raise NotFound("Membership not found")
    return m


def set_user_active(db: Session, actor: Principal, user_id: uuid.UUID, active: bool,
                    institution_id: uuid.UUID | None = None) -> User:
    """Deactivate/reactivate an account. Institution admins may only act on users whose
    memberships are all within institutions they administer."""
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    if not actor.is_platform_admin:
        inst_ids = {m.institution_id for m in user.memberships}
        if not inst_ids or not inst_ids.issubset(set(actor.admin_institutions())):
            raise NotFound("User not found")
        if user.is_platform_admin:
            raise NotFound("User not found")
    if user.id == actor.id and not active:
        raise ValidationFailed("You cannot deactivate your own account", code="SELF_DEACTIVATION")
    user.is_active = active
    user.deactivated_at = None if active else utcnow()
    if not active:
        revoke_all_sessions(db, user.id)
    audit.record(db, "user.activate" if active else "user.deactivate", actor_id=actor.id, target_type="user",
                 target_id=user.id, institution_id=institution_id)
    return user


def set_membership_status(db: Session, actor: Principal, institution_id: uuid.UUID, user_id: uuid.UUID,
                          status: str) -> InstitutionMembership:
    if not actor.is_platform_admin:
        require_institution_admin(actor, institution_id)
    if status not in (MembershipStatus.ACTIVE, MembershipStatus.SUSPENDED):
        raise ValidationFailed("invalid membership status")
    m = db.execute(select(InstitutionMembership).where(
        InstitutionMembership.institution_id == institution_id, InstitutionMembership.user_id == user_id)
    ).scalar_one_or_none()
    if m is None:
        raise NotFound("Membership not found")
    m.status = status
    if status == MembershipStatus.SUSPENDED:
        # a suspended member is signed out at once (the session would otherwise outlive the suspension)
        revoke_all_sessions(db, user_id)
    audit.record(db, "membership.status", actor_id=actor.id, institution_id=institution_id, target_type="user",
                 target_id=user_id, details={"status": status})
    return m
