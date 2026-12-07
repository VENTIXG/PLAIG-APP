"""Classrooms, classroom membership, pseudonymous students and assignments."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import audit
from ..authz import (
    Principal,
    classroom_scope,
    get_classroom,
    require_classroom_manage,
    require_member,
    student_scope,
)
from ..db import utcnow
from ..errors import Conflict, NotFound, ValidationFailed
from ..models import (
    Assignment,
    Classroom,
    ClassroomEnrollment,
    ClassroomMember,
    InstitutionMembership,
    MembershipStatus,
    RecordStatus,
    Student,
)
from ..security import keyed_hash

_PSEUDONYM_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def create_classroom(db: Session, p: Principal, institution_id: uuid.UUID, name: str, code: str | None = None,
                     academic_term: str | None = None) -> Classroom:
    require_member(p, institution_id)
    name = name.strip()
    if not name:
        raise ValidationFailed("name is required")
    c = Classroom(institution_id=institution_id, name=name[:200], code=(code or None),
                  academic_term=academic_term, created_by_user_id=p.id)
    db.add(c)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("A classroom with this code already exists", code="CLASSROOM_CODE_EXISTS") from None
    db.add(ClassroomMember(classroom_id=c.id, user_id=p.id, role="owner"))
    audit.record(db, "classroom.create", actor_id=p.id, institution_id=institution_id, target_type="classroom",
                 target_id=c.id)
    return c


def list_classrooms(db: Session, p: Principal, include_archived: bool = False) -> list[Classroom]:
    q = classroom_scope(p).order_by(Classroom.created_at.desc())
    if not include_archived:
        q = q.where(Classroom.status == RecordStatus.ACTIVE)
    return list(db.execute(q).scalars())


def update_classroom(db: Session, p: Principal, classroom_id: uuid.UUID, changes: dict[str, Any]) -> Classroom:
    c = get_classroom(db, p, classroom_id)
    require_classroom_manage(db, p, c)
    for key in ("name", "code", "academic_term", "status"):
        if key in changes and changes[key] is not None:
            if key == "status" and changes[key] not in (RecordStatus.ACTIVE, RecordStatus.ARCHIVED):
                raise ValidationFailed("invalid status")
            setattr(c, key, changes[key])
    c.updated_at = utcnow()
    audit.record(db, "classroom.update", actor_id=p.id, institution_id=c.institution_id, target_type="classroom",
                 target_id=c.id, details={"fields": sorted(k for k, v in changes.items() if v is not None)})
    return c


def add_classroom_teacher(db: Session, p: Principal, classroom_id: uuid.UUID, user_id: uuid.UUID) -> ClassroomMember:
    c = get_classroom(db, p, classroom_id)
    require_classroom_manage(db, p, c)
    membership = db.execute(select(InstitutionMembership).where(
        InstitutionMembership.user_id == user_id, InstitutionMembership.institution_id == c.institution_id,
        InstitutionMembership.status == MembershipStatus.ACTIVE)).scalar_one_or_none()
    if membership is None:
        raise NotFound("User is not an active member of this institution")
    if db.get(ClassroomMember, (c.id, user_id)):
        raise Conflict("User already has access to this classroom", code="CLASSROOM_MEMBER_EXISTS")
    m = ClassroomMember(classroom_id=c.id, user_id=user_id, role="teacher")
    db.add(m)
    audit.record(db, "classroom.member_add", actor_id=p.id, institution_id=c.institution_id,
                 target_type="classroom", target_id=c.id, details={"user_id": str(user_id)})
    return m


def list_classroom_teachers(db: Session, p: Principal, classroom_id: uuid.UUID) -> list[ClassroomMember]:
    c = get_classroom(db, p, classroom_id)
    return list(db.execute(select(ClassroomMember).where(ClassroomMember.classroom_id == c.id)).scalars())


# --------------------------------------------------------------------------- students


def _new_pseudonym() -> str:
    return "S-" + "".join(secrets.choice(_PSEUDONYM_ALPHABET) for _ in range(8))


def create_students(db: Session, p: Principal, classroom_id: uuid.UUID, count: int = 1,
                    external_refs: list[str] | None = None) -> list[Student]:
    """Create pseudonymous students and enrol them. ``external_refs`` (e.g. institutional
    student numbers) are never stored: only an HMAC is kept, to recognise re-imports."""
    c = get_classroom(db, p, classroom_id)
    refs = [r.strip() for r in (external_refs or []) if r and r.strip()]
    if not refs and not (1 <= count <= 500):
        raise ValidationFailed("count must be between 1 and 500")
    if len(refs) > 2000:
        raise ValidationFailed("at most 2000 identifiers per import")
    created: list[Student] = []
    items: list[str | None] = refs if refs else [None] * count
    for ref in items:
        hmac_ref = keyed_hash(f"{c.institution_id}:{ref}", "student-ref") if ref else None
        student = None
        if hmac_ref:
            student = db.execute(select(Student).where(Student.institution_id == c.institution_id,
                                                       Student.external_ref_hmac == hmac_ref)).scalar_one_or_none()
        if student is None:
            for _ in range(5):
                pseudonym = _new_pseudonym()
                exists = db.execute(select(Student.id).where(Student.institution_id == c.institution_id,
                                                             Student.pseudonym == pseudonym)).first()
                if not exists:
                    break
            student = Student(institution_id=c.institution_id, pseudonym=pseudonym, external_ref_hmac=hmac_ref,
                              created_by_user_id=p.id)
            db.add(student)
            db.flush()
        if db.get(ClassroomEnrollment, (c.id, student.id)) is None:
            db.add(ClassroomEnrollment(classroom_id=c.id, student_id=student.id))
        created.append(student)
    db.flush()
    audit.record(db, "student.create", actor_id=p.id, institution_id=c.institution_id, target_type="classroom",
                 target_id=c.id, details={"count": len(created), "imported_refs": len(refs)})
    return created


def list_classroom_students(db: Session, p: Principal, classroom_id: uuid.UUID) -> list[Student]:
    c = get_classroom(db, p, classroom_id)
    q = student_scope(p).join(ClassroomEnrollment, ClassroomEnrollment.student_id == Student.id).where(
        ClassroomEnrollment.classroom_id == c.id).order_by(Student.pseudonym)
    return list(db.execute(q).scalars())


# --------------------------------------------------------------------------- assignments


def create_assignment(db: Session, p: Principal, classroom_id: uuid.UUID, title: str, description: str | None = None,
                      due_at: datetime | None = None, settings: dict | None = None) -> Assignment:
    c = get_classroom(db, p, classroom_id)
    if c.status != RecordStatus.ACTIVE:
        raise Conflict("Classroom is archived", code="CLASSROOM_ARCHIVED")
    if not title.strip():
        raise ValidationFailed("title is required")
    a = Assignment(classroom_id=c.id, title=title.strip()[:300], description=description, due_at=due_at,
                   settings=settings or {}, created_by_user_id=p.id)
    db.add(a)
    db.flush()
    audit.record(db, "assignment.create", actor_id=p.id, institution_id=c.institution_id, target_type="assignment",
                 target_id=a.id)
    return a


def list_assignments(db: Session, p: Principal, classroom_id: uuid.UUID) -> list[Assignment]:
    c = get_classroom(db, p, classroom_id)
    return list(db.execute(select(Assignment).where(Assignment.classroom_id == c.id)
                           .order_by(Assignment.created_at.desc())).scalars())


def next_attempt_number(db: Session, assignment_id: uuid.UUID, student_id: uuid.UUID | None) -> int:
    from ..models import Submission

    q = select(func.coalesce(func.max(Submission.attempt_number), 0)).where(Submission.assignment_id == assignment_id)
    q = q.where(Submission.student_id == student_id) if student_id else q.where(Submission.student_id.is_(None))
    return int(db.scalar(q) or 0) + 1


def ensure_student_in_classroom(db: Session, classroom: Classroom, student_id: uuid.UUID) -> Student:
    student = db.get(Student, student_id)
    if student is None or student.institution_id != classroom.institution_id or \
            db.get(ClassroomEnrollment, (classroom.id, student_id)) is None:
        raise NotFound("Student not found in this classroom")
    return student
