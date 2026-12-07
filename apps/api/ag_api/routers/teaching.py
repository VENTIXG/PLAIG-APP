"""Classrooms, students (pseudonymous), assignments and submissions."""

from __future__ import annotations

import uuid

from ag_core.authz import Principal, get_assignment, get_classroom, get_student
from ag_core.models import Submission
from ag_core.services import teaching
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..deps import current_principal, get_db

router = APIRouter(tags=["teaching"])


@router.get("/classrooms", response_model=list[schemas.ClassroomOut])
def list_classrooms(include_archived: bool = False, db: Session = Depends(get_db),
                    principal: Principal = Depends(current_principal)):
    return teaching.list_classrooms(db, principal, include_archived)


@router.post("/classrooms", response_model=schemas.ClassroomOut, status_code=201)
def create_classroom(body: schemas.ClassroomCreate, db: Session = Depends(get_db),
                     principal: Principal = Depends(current_principal)):
    institution_id = body.institution_id
    if institution_id is None:
        institutions = principal.institutions()
        if len(institutions) != 1:
            from ag_core.errors import ValidationFailed

            raise ValidationFailed("institution_id is required", code="INSTITUTION_REQUIRED")
        institution_id = institutions[0]
    c = teaching.create_classroom(db, principal, institution_id, body.name, body.code, body.academic_term)
    db.commit()
    return c


@router.get("/classrooms/{classroom_id}", response_model=schemas.ClassroomOut)
def get_classroom_route(classroom_id: uuid.UUID, db: Session = Depends(get_db),
                        principal: Principal = Depends(current_principal)):
    return get_classroom(db, principal, classroom_id)


@router.patch("/classrooms/{classroom_id}", response_model=schemas.ClassroomOut)
def update_classroom(classroom_id: uuid.UUID, body: schemas.ClassroomUpdate, db: Session = Depends(get_db),
                     principal: Principal = Depends(current_principal)):
    c = teaching.update_classroom(db, principal, classroom_id, body.model_dump(exclude_unset=True))
    db.commit()
    return c


@router.get("/classrooms/{classroom_id}/teachers", response_model=list[schemas.ClassroomTeacherOut])
def list_teachers(classroom_id: uuid.UUID, db: Session = Depends(get_db),
                  principal: Principal = Depends(current_principal)):
    return teaching.list_classroom_teachers(db, principal, classroom_id)


@router.post("/classrooms/{classroom_id}/teachers", response_model=schemas.ClassroomTeacherOut, status_code=201)
def add_teacher(classroom_id: uuid.UUID, body: schemas.ClassroomTeacherAdd, db: Session = Depends(get_db),
                principal: Principal = Depends(current_principal)):
    m = teaching.add_classroom_teacher(db, principal, classroom_id, body.user_id)
    db.commit()
    return m


@router.get("/classrooms/{classroom_id}/students", response_model=list[schemas.StudentOut])
def list_students(classroom_id: uuid.UUID, db: Session = Depends(get_db),
                  principal: Principal = Depends(current_principal)):
    return teaching.list_classroom_students(db, principal, classroom_id)


@router.post("/classrooms/{classroom_id}/students", response_model=list[schemas.StudentOut], status_code=201)
def create_students(classroom_id: uuid.UUID, body: schemas.StudentsCreate, db: Session = Depends(get_db),
                    principal: Principal = Depends(current_principal)):
    students = teaching.create_students(db, principal, classroom_id, body.count, body.external_refs)
    db.commit()
    return students


@router.get("/students/{student_id}", response_model=schemas.StudentOut)
def get_student_route(student_id: uuid.UUID, db: Session = Depends(get_db),
                      principal: Principal = Depends(current_principal)):
    return get_student(db, principal, student_id)


@router.get("/classrooms/{classroom_id}/assignments", response_model=list[schemas.AssignmentOut])
def list_assignments(classroom_id: uuid.UUID, db: Session = Depends(get_db),
                     principal: Principal = Depends(current_principal)):
    return teaching.list_assignments(db, principal, classroom_id)


@router.post("/classrooms/{classroom_id}/assignments", response_model=schemas.AssignmentOut, status_code=201)
def create_assignment(classroom_id: uuid.UUID, body: schemas.AssignmentCreate, db: Session = Depends(get_db),
                      principal: Principal = Depends(current_principal)):
    a = teaching.create_assignment(db, principal, classroom_id, body.title, body.description, body.due_at)
    db.commit()
    return a


@router.get("/assignments/{assignment_id}", response_model=schemas.AssignmentOut)
def get_assignment_route(assignment_id: uuid.UUID, db: Session = Depends(get_db),
                         principal: Principal = Depends(current_principal)):
    return get_assignment(db, principal, assignment_id)[0]


@router.get("/assignments/{assignment_id}/submissions", response_model=list[schemas.SubmissionOut])
def list_submissions(assignment_id: uuid.UUID, db: Session = Depends(get_db),
                     principal: Principal = Depends(current_principal)):
    a, _ = get_assignment(db, principal, assignment_id)
    return list(db.execute(select(Submission).where(Submission.assignment_id == a.id)
                           .order_by(Submission.submitted_at.desc())).scalars())
