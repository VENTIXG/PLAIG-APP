"""Object-level authorization.

Rules (docs/SECURITY.md):
* Every document, classroom, student, assignment and job belongs to exactly one institution.
* A user acts in an institution only through an ACTIVE membership; deactivated users have no
  sessions at all.
* Institution admins may access all teaching data of their institution.
* Teachers may access classrooms they are members of, the students/assignments/submissions of
  those classrooms, and documents they own or that belong to those classrooms.
* Platform administrators manage institutions and accounts. They have NO implicit access to
  documents (privacy by default); they must hold an institution membership like anyone else.
* Objects outside a principal's scope are reported as NOT FOUND, never as FORBIDDEN, so that
  identifiers cannot be probed.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import Select, and_, exists, false, or_, select
from sqlalchemy.orm import Session

from .errors import Forbidden, NotFound
from .models import (
    AnalysisJob,
    Assignment,
    Classroom,
    ClassroomEnrollment,
    ClassroomMember,
    Document,
    DocumentVersion,
    InstitutionMembership,
    MembershipStatus,
    RepositoryPermission,
    RepositoryScope,
    RoleCode,
    SimilarityMatch,
    SimilarityRun,
    Source,
    SourceRepository,
    Student,
    User,
)


@dataclass
class Principal:
    user: User
    session_id: uuid.UUID | None = None
    roles: dict[uuid.UUID, str] = field(default_factory=dict)  # institution_id -> role code (active only)

    @property
    def id(self) -> uuid.UUID:
        return self.user.id

    @property
    def is_platform_admin(self) -> bool:
        return self.user.is_platform_admin

    def institutions(self) -> list[uuid.UUID]:
        return list(self.roles)

    def admin_institutions(self) -> list[uuid.UUID]:
        return [i for i, r in self.roles.items() if r == RoleCode.INSTITUTION_ADMIN]

    def is_member(self, institution_id: uuid.UUID) -> bool:
        return institution_id in self.roles

    def is_institution_admin(self, institution_id: uuid.UUID) -> bool:
        return self.roles.get(institution_id) == RoleCode.INSTITUTION_ADMIN


def load_principal(db: Session, user: User, session_id: uuid.UUID | None = None) -> Principal:
    rows = db.execute(
        select(InstitutionMembership).where(
            InstitutionMembership.user_id == user.id, InstitutionMembership.status == MembershipStatus.ACTIVE)
    ).scalars().all()
    return Principal(user=user, session_id=session_id, roles={m.institution_id: m.role.code for m in rows})


def require_member(p: Principal, institution_id: uuid.UUID) -> None:
    if not p.is_member(institution_id):
        raise NotFound()


def require_institution_admin(p: Principal, institution_id: uuid.UUID) -> None:
    if not p.is_member(institution_id):
        raise NotFound()
    if not p.is_institution_admin(institution_id):
        raise Forbidden()


def require_platform_admin(p: Principal) -> None:
    if not p.is_platform_admin:
        raise Forbidden()


# --------------------------------------------------------------------------- classrooms


def member_classroom_ids(p: Principal) -> Select:
    return select(ClassroomMember.classroom_id).where(ClassroomMember.user_id == p.id)


def classroom_scope(p: Principal) -> Select:
    """SELECT of classrooms the principal may access."""
    institutions = p.institutions()
    if not institutions:
        return select(Classroom).where(false())
    return select(Classroom).where(
        Classroom.institution_id.in_(institutions),
        or_(Classroom.institution_id.in_(p.admin_institutions() or [uuid.UUID(int=0)]),
            Classroom.id.in_(member_classroom_ids(p))),
    )


def get_classroom(db: Session, p: Principal, classroom_id: uuid.UUID) -> Classroom:
    c = db.execute(classroom_scope(p).where(Classroom.id == classroom_id)).scalar_one_or_none()
    if c is None:
        raise NotFound("Classroom not found")
    return c


def classroom_role(db: Session, p: Principal, classroom: Classroom) -> str | None:
    if p.is_institution_admin(classroom.institution_id):
        return "institution_admin"
    m = db.get(ClassroomMember, (classroom.id, p.id))
    return m.role if m else None


def require_classroom_manage(db: Session, p: Principal, classroom: Classroom) -> None:
    """Editing a classroom (settings, membership, archive) requires owner or institution admin."""
    if classroom_role(db, p, classroom) not in ("institution_admin", "owner"):
        raise Forbidden()


# --------------------------------------------------------------------------- students / assignments


def get_assignment(db: Session, p: Principal, assignment_id: uuid.UUID) -> tuple[Assignment, Classroom]:
    a = db.get(Assignment, assignment_id)
    if a is None:
        raise NotFound("Assignment not found")
    try:
        c = get_classroom(db, p, a.classroom_id)
    except NotFound:
        raise NotFound("Assignment not found") from None
    return a, c


def student_scope(p: Principal) -> Select:
    institutions = p.institutions()
    if not institutions:
        return select(Student).where(false())
    enrolled_in_my_classes = select(ClassroomEnrollment.student_id).where(
        ClassroomEnrollment.classroom_id.in_(member_classroom_ids(p)))
    return select(Student).where(
        Student.institution_id.in_(institutions),
        or_(Student.institution_id.in_(p.admin_institutions() or [uuid.UUID(int=0)]),
            Student.id.in_(enrolled_in_my_classes)),
    )


def get_student(db: Session, p: Principal, student_id: uuid.UUID) -> Student:
    s = db.execute(student_scope(p).where(Student.id == student_id)).scalar_one_or_none()
    if s is None:
        raise NotFound("Student not found")
    return s


# --------------------------------------------------------------------------- documents / jobs


def document_scope(p: Principal) -> Select:
    institutions = p.institutions()
    if not institutions:
        return select(Document).where(false())
    return select(Document).where(
        Document.institution_id.in_(institutions),
        or_(
            Document.institution_id.in_(p.admin_institutions() or [uuid.UUID(int=0)]),
            Document.owner_user_id == p.id,
            Document.classroom_id.in_(member_classroom_ids(p)),
        ),
    )


def get_document(db: Session, p: Principal, document_id: uuid.UUID) -> Document:
    d = db.execute(document_scope(p).where(Document.id == document_id)).scalar_one_or_none()
    if d is None:
        raise NotFound("Document not found")
    return d


def get_job(db: Session, p: Principal, job_id: uuid.UUID) -> AnalysisJob:
    job = db.get(AnalysisJob, job_id)
    if job is None:
        raise NotFound("Job not found")
    version = db.get(DocumentVersion, job.document_version_id)
    if version is None:
        raise NotFound("Job not found")
    try:
        get_document(db, p, version.document_id)
    except NotFound:
        raise NotFound("Job not found") from None
    return job


# --------------------------------------------------------------------------- source repositories
#
# Access levels (docs/SECURITY.md §Repositories):
# * access ("match"): see repository/source metadata and use its sources for matching —
#   institution admins; any member for institution-scoped repositories; classroom members for
#   classroom-scoped ones; the owner for owner-scoped ones; explicit grants (user or classroom).
# * view passages: access AND (passage_visibility = 'full', or admin/owner, or a 'view' grant).
# * manage (edit, add/delete sources, grants): institution admin, the repository owner, or the
#   owner of the repository's classroom.
# Repositories without an institution are never accessible.


def _grant_exists(p: Principal, permission: str | None = None) -> object:
    cond = [RepositoryPermission.repository_id == SourceRepository.id,
            or_(RepositoryPermission.user_id == p.id, RepositoryPermission.classroom_id.in_(member_classroom_ids(p)))]
    if permission:
        cond.append(RepositoryPermission.permission == permission)
    return exists().where(and_(*cond))


def repository_scope(p: Principal) -> Select:
    institutions = p.institutions()
    if not institutions:
        return select(SourceRepository).where(false())
    return select(SourceRepository).where(
        SourceRepository.institution_id.in_(institutions),
        or_(
            SourceRepository.institution_id.in_(p.admin_institutions() or [uuid.UUID(int=0)]),
            SourceRepository.scope == RepositoryScope.INSTITUTION,
            and_(SourceRepository.scope == RepositoryScope.CLASSROOM,
                 SourceRepository.classroom_id.in_(member_classroom_ids(p))),
            SourceRepository.owner_user_id == p.id,
            _grant_exists(p),
        ),
    )


def get_repository(db: Session, p: Principal, repository_id: uuid.UUID) -> SourceRepository:
    r = db.execute(repository_scope(p).where(SourceRepository.id == repository_id)).scalar_one_or_none()
    if r is None:
        raise NotFound("Repository not found")
    return r


def can_manage_repository(db: Session, p: Principal, repo: SourceRepository) -> bool:
    if repo.institution_id is None or not p.is_member(repo.institution_id):
        return False
    if p.is_institution_admin(repo.institution_id) or repo.owner_user_id == p.id:
        return True
    if repo.scope == RepositoryScope.CLASSROOM and repo.classroom_id is not None:
        c = db.get(Classroom, repo.classroom_id)
        return c is not None and classroom_role(db, p, c) == "owner"
    return False


def require_manage_repository(db: Session, p: Principal, repo: SourceRepository) -> None:
    if not can_manage_repository(db, p, repo):
        raise Forbidden("Only the repository owner or an institution admin can change this repository")


def can_view_passages(db: Session, p: Principal, repo: SourceRepository) -> bool:
    if repo.institution_id is None or not p.is_member(repo.institution_id):
        return False
    if can_manage_repository(db, p, repo):
        return True
    accessible = db.execute(repository_scope(p).where(SourceRepository.id == repo.id)).scalar_one_or_none()
    if accessible is None:
        return False
    if repo.passage_visibility == "full":
        return True
    return bool(db.execute(select(_grant_exists(p, "view")).select_from(SourceRepository)
                           .where(SourceRepository.id == repo.id)).scalar())


def matchable_repository_ids(db: Session, p: Principal, institution_id: uuid.UUID) -> list[uuid.UUID]:
    """Active repositories of one institution the principal may match against."""
    return list(db.execute(repository_scope(p).with_only_columns(SourceRepository.id).where(
        SourceRepository.institution_id == institution_id, SourceRepository.status == "active")).scalars())


def get_source(db: Session, p: Principal, source_id: uuid.UUID) -> tuple[Source, SourceRepository]:
    s = db.get(Source, source_id)
    if s is None:
        raise NotFound("Source not found")
    try:
        repo = get_repository(db, p, s.repository_id)
    except NotFound:
        raise NotFound("Source not found") from None
    return s, repo


def get_similarity_run(db: Session, p: Principal, run_id: uuid.UUID) -> SimilarityRun:
    run = db.get(SimilarityRun, run_id)
    if run is None:
        raise NotFound("Similarity run not found")
    version = db.get(DocumentVersion, run.document_version_id)
    try:
        if version is None:
            raise NotFound()
        get_document(db, p, version.document_id)
    except NotFound:
        raise NotFound("Similarity run not found") from None
    return run


def get_similarity_match(db: Session, p: Principal, run_id: uuid.UUID, match_id: uuid.UUID) -> SimilarityMatch:
    run = get_similarity_run(db, p, run_id)
    m = db.get(SimilarityMatch, match_id)
    if m is None or m.run_id != run.id:
        raise NotFound("Match not found")
    return m
