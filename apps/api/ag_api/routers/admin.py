"""Institution and account administration (no public registration exists)."""

from __future__ import annotations

import uuid

from ag_core.authz import Principal, require_platform_admin
from ag_core.models import Institution, InstitutionMembership, User
from ag_core.services import accounts
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import current_principal, get_db

router = APIRouter(tags=["administration"])


def _member_out(m: InstitutionMembership, user: User) -> schemas.MemberOut:
    return schemas.MemberOut(user_id=user.id, email=user.email, display_name=user.display_name, role=m.role.code,
                             status=m.status, is_active=user.is_active)


@router.get("/admin/institutions", response_model=list[schemas.InstitutionOut])
def list_institutions(db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    require_platform_admin(principal)
    return list(db.execute(select(Institution).order_by(Institution.name)).scalars())


@router.post("/admin/institutions", response_model=schemas.InstitutionOut, status_code=201)
def create_institution(body: schemas.InstitutionCreate, db: Session = Depends(get_db),
                       principal: Principal = Depends(current_principal)):
    inst = accounts.create_institution(db, body.name, body.slug, actor=principal)
    db.commit()
    return inst


@router.get("/institutions/{institution_id}/members", response_model=list[schemas.MemberOut])
def list_members(institution_id: uuid.UUID, db: Session = Depends(get_db),
                 principal: Principal = Depends(current_principal)):
    return [_member_out(m, m.user) for m in accounts.list_members(db, principal, institution_id)]


@router.post("/institutions/{institution_id}/members", response_model=schemas.MemberOut, status_code=201)
def create_member(institution_id: uuid.UUID, body: schemas.MemberCreate, db: Session = Depends(get_db),
                  principal: Principal = Depends(current_principal)):
    user = accounts.create_member_account(db, principal, institution_id, body.email, body.display_name,
                                          body.password, body.role)
    db.commit()
    m = db.execute(select(InstitutionMembership).where(InstitutionMembership.user_id == user.id,
                                                       InstitutionMembership.institution_id == institution_id)
                   ).scalar_one()
    return _member_out(m, user)


@router.patch("/institutions/{institution_id}/members/{user_id}", response_model=schemas.MemberOut)
def update_member(institution_id: uuid.UUID, user_id: uuid.UUID, body: schemas.MemberUpdate,
                  db: Session = Depends(get_db), principal: Principal = Depends(current_principal)):
    m = None
    if body.status is not None:
        m = accounts.set_membership_status(db, principal, institution_id, user_id, body.status)
    if body.account_active is not None:
        accounts.set_user_active(db, principal, user_id, body.account_active, institution_id=institution_id)
    db.commit()
    if m is None:
        m = next((x for x in accounts.list_members(db, principal, institution_id) if x.user_id == user_id), None)
        if m is None:
            from ag_core.errors import NotFound

            raise NotFound("Membership not found")
    db.refresh(m)
    return _member_out(m, db.get(User, user_id))
