"""Source repositories and sources: creation, permissions, ingestion, deletion, search.

Sources are ingested through the Phase 1 pipeline: a stored file becomes a Document with
``purpose='source'`` and a DOCUMENT_PROCESSING job; when processing succeeds the source version
is indexed by a SOURCE_INDEXING job (services/indexing.py). Student submissions are NEVER
indexed automatically: ``index_submissions`` must be called explicitly by someone who manages a
``previous_submissions`` repository and can access the submissions, and it records the stated
authorization basis in the audit log.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import timedelta

from ag_similarity.providers import CrossrefProvider, HttpSettings, OpenAlexProvider, ProviderError
from ag_similarity.safe_fetch import FetchError, fetch, html_to_text
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from .. import audit
from ..authz import (
    Principal,
    can_manage_repository,
    can_view_passages,
    get_classroom,
    get_document,
    get_repository,
    get_source,
    repository_scope,
    require_manage_repository,
)
from ..config import get_settings
from ..db import utcnow
from ..errors import AppError, Conflict, Forbidden, NotFound, ServiceUnavailable, ValidationFailed
from ..models import (
    AnalysisJob,
    Assignment,
    Document,
    DocumentPurpose,
    DocumentVersion,
    IndexingStatus,
    InstitutionMembership,
    MembershipStatus,
    ProcessingStatus,
    RepositoryPermission,
    RepositoryScope,
    RepositoryType,
    SimilarityMatch,
    SimilarityRun,
    Source,
    SourceFingerprint,
    SourceRepository,
    SourceVersion,
    Submission,
)
from ..storage import StagedFile, get_storage
from . import documents as document_service
from .indexing import create_indexing_job, refresh_repository_counts

log = logging.getLogger("academicguard.repositories")

SOURCE_KINDS = ("reference", "template", "teacher_material", "submission", "web_page", "publication")
REPOSITORY_PRIORITY = {
    RepositoryType.TEACHER_REFERENCE: 10, RepositoryType.INSTITUTION_OWNED: 20,
    RepositoryType.OPEN_ACCESS_RESEARCH: 30, RepositoryType.PUBLIC_DOMAIN: 40, RepositoryType.LICENSED_WEB: 50,
    RepositoryType.PREVIOUS_SUBMISSIONS: 60,
}


class BadGateway(AppError):
    """An external provider returned an error."""

    status_code = 502
    code = "PROVIDER_ERROR"


# --------------------------------------------------------------------------- repositories


def create_repository(db: Session, p: Principal, *, name: str, repository_type: str, scope: str,
                      institution_id: uuid.UUID | None = None, classroom_id: uuid.UUID | None = None,
                      description: str | None = None, passage_visibility: str | None = None,
                      retention_days: int | None = None, request_id: str | None = None) -> SourceRepository:
    if repository_type not in {t.value for t in RepositoryType}:
        raise ValidationFailed("unknown repository_type", code="INVALID_REPOSITORY_TYPE")
    if scope not in {s.value for s in RepositoryScope}:
        raise ValidationFailed("unknown scope", code="INVALID_REPOSITORY_SCOPE")
    classroom = None
    if scope == RepositoryScope.CLASSROOM:
        if classroom_id is None:
            raise ValidationFailed("classroom scope requires classroom_id")
        classroom = get_classroom(db, p, classroom_id)
        from ..authz import classroom_role
        if classroom_role(db, p, classroom) not in ("institution_admin", "owner"):
            raise Forbidden("Only the classroom owner or an institution admin can create a classroom repository")
        institution_id = classroom.institution_id
    else:
        if classroom_id is not None:
            raise ValidationFailed("classroom_id is only valid with classroom scope")
        if institution_id is None:
            insts = p.institutions()
            if len(insts) != 1:
                raise ValidationFailed("institution_id is required", code="INSTITUTION_REQUIRED")
            institution_id = insts[0]
        if not p.is_member(institution_id):
            raise NotFound("Institution not found")
        if scope == RepositoryScope.INSTITUTION and not p.is_institution_admin(institution_id):
            raise Forbidden("Only an institution admin can create an institution-wide repository")
    if passage_visibility is None:
        passage_visibility = "match_only" if repository_type == RepositoryType.PREVIOUS_SUBMISSIONS else "full"
    if passage_visibility not in ("full", "match_only"):
        raise ValidationFailed("passage_visibility must be 'full' or 'match_only'")
    if retention_days is not None and retention_days <= 0:
        raise ValidationFailed("retention_days must be positive")
    repo = SourceRepository(institution_id=institution_id, name=name.strip()[:200], repository_type=repository_type,
                            scope=scope, classroom_id=classroom.id if classroom else None, owner_user_id=p.id,
                            description=description, passage_visibility=passage_visibility,
                            retention_days=retention_days, status="active", indexing_enabled=True, config={})
    db.add(repo)
    db.flush()
    audit.record(db, "repository.create", actor_id=p.id, institution_id=institution_id, target_type="repository",
                 target_id=repo.id, request_id=request_id,
                 details={"type": repository_type, "scope": scope, "passage_visibility": passage_visibility})
    return repo


def list_repositories(db: Session, p: Principal, *, institution_id: uuid.UUID | None = None) -> list[SourceRepository]:
    q = repository_scope(p)
    if institution_id:
        q = q.where(SourceRepository.institution_id == institution_id)
    return list(db.execute(q.order_by(SourceRepository.created_at)).scalars())


def update_repository(db: Session, p: Principal, repository_id: uuid.UUID, changes: dict,
                      request_id: str | None = None) -> SourceRepository:
    repo = get_repository(db, p, repository_id)
    require_manage_repository(db, p, repo)
    allowed = {"name", "description", "passage_visibility", "retention_days", "status"}
    for k, v in changes.items():
        if k not in allowed or v is None and k in ("name", "status", "passage_visibility"):
            continue
        if k == "status" and v not in ("active", "archived"):
            raise ValidationFailed("status must be 'active' or 'archived'")
        if k == "passage_visibility" and v not in ("full", "match_only"):
            raise ValidationFailed("passage_visibility must be 'full' or 'match_only'")
        if k == "retention_days" and v is not None and v <= 0:
            raise ValidationFailed("retention_days must be positive")
        setattr(repo, k, v)
    repo.updated_at = utcnow()
    audit.record(db, "repository.update", actor_id=p.id, institution_id=repo.institution_id,
                 target_type="repository", target_id=repo.id, request_id=request_id,
                 details={"fields": sorted(k for k in changes if k in allowed)})
    return repo


def mark_runs_stale(db: Session, *, source_ids: list[uuid.UUID] | None = None,
                    repository_id: uuid.UUID | None = None, compared_version_ids: list[uuid.UUID] | None = None,
                    reason: str) -> int:
    """Flag completed runs whose evidence is about to be deleted (their matches cascade away)."""
    conds = []
    if source_ids:
        conds.append(SimilarityMatch.source_id.in_(source_ids))
    if repository_id:
        conds.append(SimilarityMatch.repository_id == repository_id)
    if compared_version_ids:
        conds.append(SimilarityMatch.compared_version_id.in_(compared_version_ids))
    if not conds:
        return 0
    from sqlalchemy import or_
    run_ids = select(SimilarityMatch.run_id).where(or_(*conds)).distinct()
    res = db.execute(update(SimilarityRun).where(SimilarityRun.id.in_(run_ids), SimilarityRun.stale.is_(False))
                     .values(stale=True, stale_reason=reason))  # the first (most specific) reason is kept
    return res.rowcount or 0


def _delete_source_rows(db: Session, sources: list[Source], reason: str) -> list[str]:
    """Delete sources and everything derived from them. A source's own stored file (a
    ``purpose='source'`` document) is deleted with it; an indexed student submission is NOT
    deleted — only its index entries and source record are."""
    keys: list[str] = []
    if not sources:
        return keys
    mark_runs_stale(db, source_ids=[s.id for s in sources],
                    reason="repository_deleted" if reason == "repository_deleted" else "source_deleted")
    for s in sources:
        doc = db.get(Document, s.origin_document_id) if s.origin_document_id else None
        if doc is not None and doc.purpose == DocumentPurpose.SOURCE:
            keys.extend(document_service.delete_document(db, None, doc.id, reason=reason))  # cascades the source
        else:
            db.execute(delete(Source).where(Source.id == s.id))
    return keys


def delete_repository(db: Session, p: Principal, repository_id: uuid.UUID, request_id: str | None = None
                      ) -> list[str]:
    repo = get_repository(db, p, repository_id)
    require_manage_repository(db, p, repo)
    sources = list(db.execute(select(Source).where(Source.repository_id == repo.id)).scalars())
    keys = _delete_source_rows(db, sources, "repository_deleted")
    mark_runs_stale(db, repository_id=repo.id, reason="repository_deleted")
    db.execute(delete(SourceRepository).where(SourceRepository.id == repo.id))
    audit.record(db, "repository.delete", actor_id=p.id, institution_id=repo.institution_id,
                 target_type="repository", target_id=repository_id, request_id=request_id,
                 details={"sources": len(sources)})
    return keys


# --------------------------------------------------------------------------- permissions


def add_permission(db: Session, p: Principal, repository_id: uuid.UUID, *, permission: str,
                   classroom_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None,
                   request_id: str | None = None) -> RepositoryPermission:
    repo = get_repository(db, p, repository_id)
    require_manage_repository(db, p, repo)
    if permission not in ("match", "view"):
        raise ValidationFailed("permission must be 'match' or 'view'")
    if (classroom_id is None) == (user_id is None):
        raise ValidationFailed("exactly one of classroom_id or user_id is required")
    if classroom_id is not None:
        c = get_classroom(db, p, classroom_id)
        if c.institution_id != repo.institution_id:
            raise NotFound("Classroom not found")
    else:
        m = db.execute(select(InstitutionMembership).where(
            InstitutionMembership.user_id == user_id, InstitutionMembership.institution_id == repo.institution_id,
            InstitutionMembership.status == MembershipStatus.ACTIVE)).scalar_one_or_none()
        if m is None:
            raise NotFound("User not found")
    existing = db.execute(select(RepositoryPermission).where(
        RepositoryPermission.repository_id == repo.id, RepositoryPermission.classroom_id.is_(classroom_id)
        if classroom_id is None else RepositoryPermission.classroom_id == classroom_id,
        RepositoryPermission.user_id.is_(None) if user_id is None else RepositoryPermission.user_id == user_id,
    )).scalar_one_or_none()
    if existing is not None:
        existing.permission = permission
        grant = existing
    else:
        grant = RepositoryPermission(repository_id=repo.id, classroom_id=classroom_id, user_id=user_id,
                                     permission=permission, granted_by_user_id=p.id)
        db.add(grant)
    db.flush()
    audit.record(db, "repository.grant", actor_id=p.id, institution_id=repo.institution_id,
                 target_type="repository", target_id=repo.id, request_id=request_id,
                 details={"permission": permission, "grantee": "classroom" if classroom_id else "user"})
    return grant


def list_permissions(db: Session, p: Principal, repository_id: uuid.UUID) -> list[RepositoryPermission]:
    repo = get_repository(db, p, repository_id)
    require_manage_repository(db, p, repo)
    return list(db.execute(select(RepositoryPermission).where(RepositoryPermission.repository_id == repo.id)
                           .order_by(RepositoryPermission.created_at)).scalars())


def remove_permission(db: Session, p: Principal, repository_id: uuid.UUID, permission_id: uuid.UUID,
                      request_id: str | None = None) -> None:
    repo = get_repository(db, p, repository_id)
    require_manage_repository(db, p, repo)
    grant = db.get(RepositoryPermission, permission_id)
    if grant is None or grant.repository_id != repo.id:
        raise NotFound("Permission not found")
    db.delete(grant)
    audit.record(db, "repository.revoke", actor_id=p.id, institution_id=repo.institution_id,
                 target_type="repository", target_id=repo.id, request_id=request_id, details={})


# --------------------------------------------------------------------------- sources


@dataclass
class SourceMetadata:
    """Only what the uploader states (or an extractor/provider reports). Nothing is inferred."""

    title: str | None = None
    author: str | None = None
    url: str | None = None
    doi: str | None = None
    publication_date: str | None = None
    license: str | None = None
    original_language: str | None = None
    source_kind: str = "reference"
    provenance: dict = field(default_factory=dict)

    def validate(self) -> None:
        if self.source_kind not in SOURCE_KINDS:
            raise ValidationFailed("unknown source_kind", code="INVALID_SOURCE_KIND")
        if self.publication_date is not None:
            d = self.publication_date.strip()
            ok = len(d) in (4, 7, 10) and d[:4].isdigit() and all(c.isdigit() or c == "-" for c in d)
            if not ok:
                raise ValidationFailed("publication_date must be YYYY, YYYY-MM or YYYY-MM-DD")
        if self.url is not None and not self.url.lower().startswith(("http://", "https://")):
            raise ValidationFailed("url must be an http(s) URL")


@dataclass
class SourceIngestResult:
    source: Source
    version: SourceVersion
    job: AnalysisJob | None


def _require_active(repo: SourceRepository) -> None:
    if repo.status != "active":
        raise Conflict("Repository is archived", code="REPOSITORY_ARCHIVED")


def _new_source(db: Session, p: Principal | None, repo: SourceRepository, meta: SourceMetadata, *,
                content_hash: str | None, origin_document_id: uuid.UUID | None, document_version_id: uuid.UUID | None,
                fulltext: bool, status: str, default_title: str) -> tuple[Source, SourceVersion]:
    meta.validate()
    provenance = dict(meta.provenance)
    for f in ("title", "author", "url", "doi", "publication_date", "license", "original_language"):
        if getattr(meta, f) and f not in provenance:
            provenance[f] = "user_supplied"
    title = (meta.title or "").strip()[:500]
    if not title:
        title = default_title[:500]
        provenance["title"] = "system_label"
    src = Source(repository_id=repo.id, institution_id=repo.institution_id, source_kind=meta.source_kind, title=title,
                 author=meta.author, url=meta.url, doi=meta.doi, publication_date=meta.publication_date,
                 license=meta.license, original_language=meta.original_language, fulltext_available=fulltext,
                 content_hash=content_hash, metadata_provenance=provenance, extraction_metadata={},
                 origin_document_id=origin_document_id, created_by_user_id=p.id if p else None)
    db.add(src)
    db.flush()
    sv = SourceVersion(source_id=src.id, repository_id=repo.id, version_number=1,
                       document_version_id=document_version_id, indexing_status=status)
    db.add(sv)
    db.flush()
    return src, sv


def add_source_file(db: Session, p: Principal, repository_id: uuid.UUID, staged: StagedFile, *,
                    filename: str | None, declared_mime: str | None, meta: SourceMetadata,
                    source_type: str = "upload", allow_duplicate: bool = False,
                    request_id: str | None = None) -> SourceIngestResult:
    repo = get_repository(db, p, repository_id)
    require_manage_repository(db, p, repo)
    _require_active(repo)
    meta.validate()
    dup = db.execute(select(Source).where(Source.repository_id == repo.id, Source.content_hash == staged.sha256)
                     .limit(1)).scalar_one_or_none()
    if dup is not None and not allow_duplicate:
        raise Conflict("An identical file is already a source in this repository", code="DUPLICATE_SOURCE",
                       details={"existing_source_id": str(dup.id)})
    res = document_service.ingest(
        db, p, staged, filename=filename, declared_mime=declared_mime, title=meta.title,
        scope=document_service.IngestScope(institution_id=repo.institution_id), source_type=source_type,
        allow_duplicate=True, request_id=request_id, purpose=DocumentPurpose.SOURCE)
    src, sv = _new_source(db, p, repo, meta, content_hash=staged.sha256, origin_document_id=res.document.id,
                          document_version_id=res.version.id, fulltext=False, status=IndexingStatus.PENDING,
                          default_title=res.document.title)
    if dup is not None:
        src.duplicate_of_source_id = dup.id
    refresh_repository_counts(db, repo.id)
    audit.record(db, "source.create", actor_id=p.id, institution_id=repo.institution_id, target_type="source",
                 target_id=src.id, request_id=request_id,
                 details={"repository_id": str(repo.id), "origin": source_type, "size_bytes": staged.size})
    return SourceIngestResult(src, sv, res.job)


def add_source_url(db: Session, p: Principal, repository_id: uuid.UUID, url: str, meta: SourceMetadata, *,
                   request_id: str | None = None, fetcher=fetch) -> SourceIngestResult:
    s = get_settings()
    if not s.source_url_ingestion_enabled:
        raise ServiceUnavailable("Public URL ingestion is disabled on this installation",
                                 code="URL_INGESTION_DISABLED")
    repo = get_repository(db, p, repository_id)
    require_manage_repository(db, p, repo)
    _require_active(repo)
    try:
        page = fetcher(url)
    except FetchError as exc:
        raise ValidationFailed(exc.message, code=exc.code, details=exc.detail) from None
    if page.content_type in ("text/html", "application/xhtml+xml"):
        body, html_meta = html_to_text(page.body, page.charset)
    else:
        body, html_meta = page.body.decode(page.charset or "utf-8", errors="replace"), {}
    if not body.strip():
        raise ValidationFailed("the page contains no extractable text", code="NO_EXTRACTABLE_TEXT")
    meta.url = page.url
    meta.provenance.setdefault("url", "fetched_final_url")
    if not meta.title and html_meta.get("html_title"):
        meta.title = html_meta["html_title"]
        meta.provenance["title"] = "html_title"
    data = body.encode("utf-8")
    with get_storage().stage_stream(iter([data]), max_bytes=len(data) + 1) as staged:
        res = add_source_file(db, p, repo.id, staged, filename="web-page.txt", declared_mime="text/plain",
                              meta=meta, source_type="paste", request_id=request_id)
    res.source.retrieval_date = utcnow()
    res.source.extraction_metadata = {"fetch": {"requested_url": page.requested_url, "final_url": page.url,
                                                "redirects": page.redirects, "content_type": page.content_type,
                                                "bytes": len(page.body), **html_meta}}
    return res


def index_submissions(db: Session, p: Principal, repository_id: uuid.UUID, *, authorization_basis: str,
                      document_ids: list[uuid.UUID] | None = None, assignment_id: uuid.UUID | None = None,
                      request_id: str | None = None) -> list[SourceIngestResult]:
    """Explicitly add processed student submissions to a previous-submissions repository."""
    repo = get_repository(db, p, repository_id)
    require_manage_repository(db, p, repo)
    _require_active(repo)
    if repo.repository_type != RepositoryType.PREVIOUS_SUBMISSIONS:
        raise ValidationFailed("submissions can only be indexed into a previous_submissions repository",
                               code="REPOSITORY_TYPE_MISMATCH")
    if not authorization_basis or len(authorization_basis.strip()) < 5:
        raise ValidationFailed("authorization_basis is required (e.g. the institutional policy permitting it)",
                               code="AUTHORIZATION_BASIS_REQUIRED")
    ids = list(document_ids or [])
    if assignment_id:
        from ..authz import get_assignment
        get_assignment(db, p, assignment_id)
        ids += list(db.execute(select(Submission.document_id).where(Submission.assignment_id == assignment_id)
                               ).scalars())
    if not ids:
        raise ValidationFailed("no documents selected")
    results = []
    for doc_id in dict.fromkeys(ids):
        doc = get_document(db, p, doc_id)
        if doc.institution_id != repo.institution_id or doc.purpose != DocumentPurpose.SUBMISSION:
            raise NotFound("Document not found")
        v = document_service.latest_version(db, doc.id)
        if v.processing_status not in (ProcessingStatus.PROCESSED, ProcessingStatus.PARTIAL):
            raise Conflict("Document has not been processed", code="DOCUMENT_NOT_PROCESSED",
                           details={"document_id": str(doc.id)})
        existing = db.execute(select(Source).where(Source.repository_id == repo.id,
                                                   Source.origin_document_id == doc.id)).scalar_one_or_none()
        if existing is not None:
            continue
        sub = db.execute(select(Submission).where(Submission.document_id == doc.id)).scalar_one_or_none()
        label = "Indexed submission"
        if sub is not None:
            a = db.get(Assignment, sub.assignment_id)
            label = f"Submission to: {a.title}" if a else label
        src, sv = _new_source(db, p, repo, SourceMetadata(source_kind="submission"), content_hash=v.sha256,
                              origin_document_id=doc.id, document_version_id=v.id, fulltext=False,
                              status=IndexingStatus.PENDING, default_title=label)
        job = create_indexing_job(db, sv, repo.institution_id, p.id)
        results.append(SourceIngestResult(src, sv, job))
    refresh_repository_counts(db, repo.id)
    audit.record(db, "repository.index_submissions", actor_id=p.id, institution_id=repo.institution_id,
                 target_type="repository", target_id=repo.id, request_id=request_id,
                 details={"documents": len(results), "authorization_basis": authorization_basis.strip()[:300]})
    return results


def _provider(name: str):
    s = get_settings()
    if name not in s.academic_provider_list:
        raise ServiceUnavailable(f"Academic provider '{name}' is not enabled", code="ACADEMIC_PROVIDER_DISABLED")
    http = HttpSettings(contact=s.academic_provider_contact)
    if name == "openalex":
        key = s.openalex_api_key.get_secret_value() if s.openalex_api_key else None
        return OpenAlexProvider(True, http, api_key=key)
    if name == "crossref":
        return CrossrefProvider(True, http)
    raise ValidationFailed("unknown provider", code="UNKNOWN_PROVIDER")


def import_from_provider(db: Session, p: Principal, repository_id: uuid.UUID, *, provider: str, query: str,
                         limit: int = 10, request_id: str | None = None, provider_obj=None) -> dict:
    """Repository import job: create METADATA-ONLY sources from an academic metadata provider.
    Such sources are listed and searchable by metadata but never matched (no full text)."""
    repo = get_repository(db, p, repository_id)
    require_manage_repository(db, p, repo)
    _require_active(repo)
    prov = provider_obj or _provider(provider)
    try:
        records = prov.search(query, limit=limit)
    except ProviderError as exc:
        status = 503 if exc.code in ("PROVIDER_UNAVAILABLE", "ACADEMIC_PROVIDER_DISABLED") else 502
        raise AppError(exc.message, code=exc.code, details=exc.detail, status_code=status) from None
    created, skipped = [], 0
    for r in records:
        if r.doi and db.execute(select(Source.id).where(Source.repository_id == repo.id, Source.doi == r.doi)
                                ).first():
            skipped += 1
            continue
        meta = SourceMetadata(title=r.title, author="; ".join(r.authors) or None, url=r.url, doi=r.doi,
                              publication_date=str(r.publication_year) if r.publication_year else None,
                              license=r.license, original_language=r.language, source_kind="publication",
                              provenance={k: r.provider for k in ("title", "author", "url", "doi",
                                                                   "publication_date", "license",
                                                                   "original_language")})
        src, _ = _new_source(db, p, repo, meta, content_hash=None, origin_document_id=None, document_version_id=None,
                             fulltext=False, status=IndexingStatus.METADATA_ONLY,
                             default_title=f"Untitled record ({r.provider})")
        src.retrieval_date = utcnow()
        src.extraction_metadata = {"provider_record": {"provider": r.provider, "provider_id": r.provider_id,
                                                       "fulltext_status": r.fulltext_status,
                                                       "fulltext_url": r.fulltext_url, "type": r.raw_type,
                                                       "retrieved_at": r.retrieved_at}}
        created.append(src)
    refresh_repository_counts(db, repo.id)
    audit.record(db, "repository.import", actor_id=p.id, institution_id=repo.institution_id,
                 target_type="repository", target_id=repo.id, request_id=request_id,
                 details={"provider": provider, "created": len(created), "skipped_existing_doi": skipped})
    return {"provider": provider, "created": [str(s.id) for s in created], "skipped_existing_doi": skipped,
            "note": "metadata-only records: not searchable as full text and never used for matching"}


def list_sources(db: Session, p: Principal, repository_id: uuid.UUID, *, limit: int = 50, offset: int = 0
                 ) -> tuple[list[tuple[Source, SourceVersion | None]], int]:
    repo = get_repository(db, p, repository_id)
    total = db.scalar(select(func.count()).select_from(Source).where(Source.repository_id == repo.id))
    rows = db.execute(select(Source).where(Source.repository_id == repo.id).order_by(Source.created_at)
                      .limit(min(limit, 200)).offset(offset)).scalars().all()
    return [(s, latest_source_version(db, s.id)) for s in rows], int(total or 0)


def latest_source_version(db: Session, source_id: uuid.UUID) -> SourceVersion | None:
    return db.execute(select(SourceVersion).where(SourceVersion.source_id == source_id)
                      .order_by(SourceVersion.version_number.desc()).limit(1)).scalar_one_or_none()


def update_source(db: Session, p: Principal, source_id: uuid.UUID, changes: dict,
                  request_id: str | None = None) -> Source:
    src, repo = get_source(db, p, source_id)
    require_manage_repository(db, p, repo)
    meta = SourceMetadata(**{k: changes.get(k, getattr(src, k)) for k in (
        "title", "author", "url", "doi", "publication_date", "license", "original_language", "source_kind")})
    meta.validate()
    prov = dict(src.metadata_provenance or {})
    for k in ("title", "author", "url", "doi", "publication_date", "license", "original_language", "source_kind"):
        if k in changes:
            setattr(src, k, changes[k])
            prov[k] = "user_supplied"
    src.metadata_provenance = prov
    src.updated_at = utcnow()
    audit.record(db, "source.update", actor_id=p.id, institution_id=repo.institution_id, target_type="source",
                 target_id=src.id, request_id=request_id, details={"fields": sorted(changes)})
    return src


def delete_source(db: Session, p: Principal | None, source_id: uuid.UUID, *, reason: str = "user_request",
                  request_id: str | None = None) -> list[str]:
    if p is not None:
        src, repo = get_source(db, p, source_id)
        require_manage_repository(db, p, repo)
    else:
        src = db.get(Source, source_id)
        if src is None:
            raise NotFound("Source not found")
        repo = db.get(SourceRepository, src.repository_id)
    keys = _delete_source_rows(db, [src], reason)
    refresh_repository_counts(db, repo.id)
    audit.record(db, "source.delete", actor_id=p.id if p else None, institution_id=repo.institution_id,
                 target_type="source", target_id=source_id, request_id=request_id, details={"reason": reason})
    return keys


def reindex(db: Session, p: Principal, *, repository_id: uuid.UUID | None = None, source_id: uuid.UUID | None = None,
            request_id: str | None = None) -> list[AnalysisJob]:
    if source_id is not None:
        src, repo = get_source(db, p, source_id)
        sources = [src]
    else:
        repo = get_repository(db, p, repository_id)
        sources = list(db.execute(select(Source).where(Source.repository_id == repo.id)).scalars())
    require_manage_repository(db, p, repo)
    _require_active(repo)
    jobs = []
    for s in sources:
        sv = latest_source_version(db, s.id)
        if sv is None or sv.document_version_id is None:
            continue  # metadata-only: nothing to index
        v = db.get(DocumentVersion, sv.document_version_id)
        if v is None or v.processing_status not in (ProcessingStatus.PROCESSED, ProcessingStatus.PARTIAL):
            continue
        jobs.append(create_indexing_job(db, sv, repo.institution_id, p.id))
    audit.record(db, "repository.reindex", actor_id=p.id, institution_id=repo.institution_id,
                 target_type="repository", target_id=repo.id, request_id=request_id, details={"jobs": len(jobs)})
    return jobs


# --------------------------------------------------------------------------- search & stats

SEARCH_MAX_LIMIT = 50
SEARCH_CONFIGS = ("greek", "english", "simple")


def search_sources(db: Session, p: Principal, query: str, *, repository_ids: list[uuid.UUID] | None = None,
                   mode: str = "keyword", language: str | None = None, limit: int = 20, offset: int = 0) -> dict:
    """PostgreSQL full-text search (tsvector + ts_rank_cd) over INDEXED full-text sources.

    Each source version is stored with the text-search configuration of its primary language
    (greek / english / simple); the query is parsed with every configuration and matched only
    against rows of the same configuration, so the GIN index is usable. Ranking is ts_rank_cd
    (cover density), which is NOT BM25 — see docs/SIMILARITY_ENGINE.md."""
    q = (query or "").strip()
    if not q:
        raise ValidationFailed("query is empty")
    if len(q) > 300:
        raise ValidationFailed("query is too long (max 300 characters)")
    if mode not in ("keyword", "phrase"):
        raise ValidationFailed("mode must be 'keyword' or 'phrase'")
    limit = max(1, min(limit, SEARCH_MAX_LIMIT))
    configs = SEARCH_CONFIGS
    if language:
        lang_map = {"el": "greek", "en": "english"}
        if language not in lang_map:
            raise ValidationFailed("language must be 'el' or 'en'")
        configs = (lang_map[language],)
    accessible = {r.id: r for r in list_repositories(db, p)}
    repos = [accessible[r] for r in (repository_ids or list(accessible)) if r in accessible]
    if repository_ids and len(repos) != len(set(repository_ids)):
        raise NotFound("Repository not found")
    if not repos:
        return {"items": [], "total": 0, "limit": limit, "offset": offset, "ranking": "ts_rank_cd",
                "mode": mode}
    fn = "websearch_to_tsquery" if mode == "keyword" else "phraseto_tsquery"
    parts = []
    params: dict = {"repos": [r.id for r in repos], "q": q, "limit": limit, "offset": offset}
    for i, cfg in enumerate(configs):
        params[f"c{i}"] = cfg
        parts.append(f"(sv.search_config = :c{i} AND sv.search_vector @@ {fn}(CAST(:c{i} AS regconfig), :q))")
    rank_cases = " ".join(f"WHEN sv.search_config = :c{i} THEN ts_rank_cd(sv.search_vector, "
                          f"{fn}(CAST(:c{i} AS regconfig), :q))" for i in range(len(configs)))
    where = " OR ".join(parts)
    base = (f"FROM source_versions sv JOIN sources s ON s.id = sv.source_id "
            f"WHERE sv.repository_id = ANY(:repos) AND sv.indexing_status = 'indexed' AND ({where})")
    total = db.execute(text(f"SELECT count(*) {base}"), params).scalar_one()
    rows = db.execute(text(f"SELECT s.id, s.title, s.repository_id, sv.id AS sv_id, sv.search_config, "
                           f"CASE {rank_cases} ELSE 0 END AS rank {base} ORDER BY rank DESC, s.id "
                           f"LIMIT :limit OFFSET :offset"), params).all()
    items = []
    for r in rows:
        repo = accessible[r.repository_id]
        item = {"source_id": str(r.id), "title": r.title, "repository_id": str(r.repository_id),
                "rank": float(r.rank), "search_config": r.search_config, "snippet": None,
                "snippet_redacted": False}
        if can_view_passages(db, p, repo):
            cfg_idx = configs.index(r.search_config)
            # ``fn`` is one of two fixed function names chosen above; all values are bound parameters.
            item["snippet"] = db.execute(text(
                f"SELECT ts_headline(CAST(:c AS regconfig), t.raw_text, {fn}(CAST(:c AS regconfig), :q), "  # noqa: S608
                "'MaxFragments=2, MaxWords=25, MinWords=8, StartSel=[[, StopSel=]]') "
                "FROM source_versions sv JOIN document_texts t ON t.version_id = sv.document_version_id "
                "WHERE sv.id = :sv"), {"c": configs[cfg_idx], "q": q, "sv": r.sv_id}).scalar_one_or_none()
        else:
            item["snippet_redacted"] = True
        items.append(item)
    return {"items": items, "total": int(total), "limit": limit, "offset": offset, "ranking": "ts_rank_cd",
            "mode": mode}


def repository_stats(db: Session, p: Principal, repository_id: uuid.UUID, top: int = 20) -> dict:
    repo = get_repository(db, p, repository_id)
    by_status = dict(db.execute(select(SourceVersion.indexing_status, func.count()).where(
        SourceVersion.repository_id == repo.id).group_by(SourceVersion.indexing_status)).all())
    fp_rows = db.scalar(select(func.count()).select_from(SourceFingerprint).where(
        SourceFingerprint.repository_id == repo.id))
    distinct = db.scalar(select(func.count(func.distinct(SourceFingerprint.hash))).where(
        SourceFingerprint.repository_id == repo.id))
    frequent = db.execute(select(SourceFingerprint.hash, func.count(func.distinct(SourceFingerprint.source_version_id))
                                 .label("df")).where(SourceFingerprint.repository_id == repo.id)
                          .group_by(SourceFingerprint.hash).order_by(text("df DESC"), SourceFingerprint.hash)
                          .limit(min(top, 100))).all()
    return {"repository_id": str(repo.id), "source_count": repo.source_count,
            "indexed_source_count": repo.indexed_source_count, "versions_by_status": by_status,
            "fingerprints": int(fp_rows or 0), "distinct_hashes": int(distinct or 0),
            "high_frequency_threshold": get_settings().similarity_max_hash_df,
            "most_frequent_hashes": [{"hash": h, "source_versions": int(df)} for h, df in frequent],
            "last_indexed_at": repo.last_indexed_at.isoformat() if repo.last_indexed_at else None}


def apply_repository_retention(db: Session) -> list[uuid.UUID]:
    """Delete sources older than their repository's retention_days. Returns deleted source ids."""
    now = utcnow()
    deleted = []
    for repo in db.execute(select(SourceRepository).where(SourceRepository.retention_days.is_not(None))).scalars():
        cutoff = now - timedelta(days=repo.retention_days)
        for src in db.execute(select(Source).where(Source.repository_id == repo.id, Source.created_at <= cutoff)
                              ).scalars().all():
            delete_source(db, None, src.id, reason="repository_retention")
            deleted.append(src.id)
    return deleted


def can_manage(db: Session, p: Principal, repo: SourceRepository) -> bool:
    return can_manage_repository(db, p, repo)
