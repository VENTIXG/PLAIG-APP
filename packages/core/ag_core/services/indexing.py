"""Source indexing: fingerprint index, MinHash/LSH signatures and full-text search vectors.

A SOURCE_INDEXING job turns the processed text (layer B) of one source version into
* winnowed Rabin–Karp fingerprints in ``source_fingerprints`` (the inverted index),
* a MinHash signature and LSH band buckets (near-duplicate and candidate retrieval),
* a PostgreSQL ``tsvector`` for keyword/phrase search.

Everything is written in ONE transaction after deleting earlier rows for the same version,
so re-indexing is idempotent and a crash leaves either the old or the new index, never a mix.
Duplicate sources (identical normalized token stream already indexed in the same repository)
are marked ``duplicate`` and not indexed a second time.
"""

from __future__ import annotations

import hashlib
import logging
import uuid

from ag_similarity.fingerprint import FingerprintConfig, rolling_hashes, winnow
from ag_similarity.minhash import MinHashConfig, band_keys, estimate_jaccard, signature
from ag_similarity.tokens import similarity_tokens, token_ids
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import session_scope, utcnow
from ..models import (
    AnalysisJob,
    DocumentText,
    DocumentVersion,
    FingerprintConfigRow,
    IndexingStatus,
    JobStatus,
    JobType,
    Source,
    SourceFingerprint,
    SourceLshBand,
    SourceMinhash,
    SourceRepository,
    SourceVersion,
)
from .jobs import JobError, JobOutcome, StageRunner, claim_job, finish_job, handle_job_exception

log = logging.getLogger("academicguard.indexing")

INDEX_STAGES = ("LOAD_TEXT", "TOKENIZE", "FINGERPRINT", "MINHASH", "PERSIST_INDEX")
NEAR_DUPLICATE_THRESHOLD = 0.8
SEARCH_CONFIGS = {"el": "greek", "en": "english"}


def fingerprint_config() -> FingerprintConfig:
    s = get_settings()
    return FingerprintConfig(k=s.similarity_k, w=s.similarity_w)


MINHASH = MinHashConfig()


def ensure_config_row(db: Session, cfg: FingerprintConfig) -> int:
    db.execute(pg_insert(FingerprintConfigRow).values(config_version=cfg.config_version, params=cfg.to_dict())
               .on_conflict_do_nothing(index_elements=["config_version"]))
    return db.execute(select(FingerprintConfigRow.id).where(
        FingerprintConfigRow.config_version == cfg.config_version)).scalar_one()


def search_config_for(language: dict | None) -> str:
    primary = (language or {}).get("primary_language")
    return SEARCH_CONFIGS.get(primary or "", "simple")


def normalized_digest(norms: list[str]) -> str:
    return hashlib.sha256("\x1f".join(norms).encode("utf-8")).hexdigest()


def create_indexing_job(db: Session, sv: SourceVersion, institution_id: uuid.UUID,
                        requested_by: uuid.UUID | None) -> AnalysisJob:
    s = get_settings()
    if sv.document_version_id is None:
        raise ValueError("metadata-only source versions cannot be indexed")
    job = AnalysisJob(job_type=JobType.SOURCE_INDEXING, document_version_id=sv.document_version_id,
                      institution_id=institution_id, requested_by_user_id=requested_by,
                      idempotency_key=f"index:{sv.id}:{uuid.uuid4().hex[:12]}", status=JobStatus.QUEUED,
                      stages_total=len(INDEX_STAGES), stages_completed=0, max_attempts=s.job_max_attempts,
                      timeout_seconds=s.job_stale_after_seconds)
    db.add(job)
    sv.indexing_status = IndexingStatus.PENDING
    sv.indexing_error = None
    db.flush()
    return job


def source_version_id_of(idempotency_key: str | None) -> uuid.UUID | None:
    """Indexing jobs carry their source version in the idempotency key (``index:<sv id>:<nonce>``);
    one document version can back source versions in several repositories."""
    parts = (idempotency_key or "").split(":")
    if len(parts) >= 2 and parts[0] == "index":
        try:
            return uuid.UUID(parts[1])
        except ValueError:
            return None
    return None


def after_processing(processing_job_id: uuid.UUID) -> list[uuid.UUID]:
    """Called after a document-processing job finished successfully: source files proceed to
    indexing. Returns the indexing job ids to dispatch (after this transaction commits)."""
    created: list[uuid.UUID] = []
    with session_scope() as db:
        job = db.get(AnalysisJob, processing_job_id)
        if job is None:
            return created
        rows = db.execute(select(SourceVersion, Source).join(Source, Source.id == SourceVersion.source_id).where(
            SourceVersion.document_version_id == job.document_version_id,
            SourceVersion.indexing_status == IndexingStatus.PENDING)).all()
        for sv, src in rows:
            ij = create_indexing_job(db, sv, src.institution_id, job.requested_by_user_id)
            created.append(ij.id)
    return created


def mark_processing_failed(db: Session, version_id: uuid.UUID, code: str | None) -> None:
    for sv in db.execute(select(SourceVersion).where(SourceVersion.document_version_id == version_id)).scalars():
        sv.indexing_status = IndexingStatus.FAILED
        sv.indexing_error = code or "PROCESSING_FAILED"


def refresh_repository_counts(db: Session, repository_id: uuid.UUID) -> None:
    sources = db.scalar(select(func.count()).select_from(Source).where(Source.repository_id == repository_id))
    indexed = db.scalar(select(func.count(func.distinct(SourceVersion.source_id))).where(
        SourceVersion.repository_id == repository_id, SourceVersion.indexing_status == IndexingStatus.INDEXED))
    db.execute(update(SourceRepository).where(SourceRepository.id == repository_id).values(
        source_count=int(sources or 0), indexed_source_count=int(indexed or 0), updated_at=utcnow()))


def _copy_fingerprints(db: Session, rows: list[tuple]) -> None:
    """Bulk-load fingerprints with COPY (fast path); rows are plain values, no document text."""
    raw = db.connection().connection.dbapi_connection
    with raw.cursor() as cur, cur.copy(
            "COPY source_fingerprints (config_id, hash, source_version_id, repository_id, institution_id, token_pos, "
            "char_start, char_end) FROM STDIN") as cp:
        for r in rows:
            cp.write_row(r)


def run_indexing_job(job_id: uuid.UUID, worker_id: str = "local") -> JobOutcome:
    outcome, ctx = claim_job(job_id, worker_id, JobType.SOURCE_INDEXING, INDEX_STAGES[0])
    if outcome is not None:
        return outcome
    st = StageRunner(job_id, worker_id, INDEX_STAGES)
    cfg = fingerprint_config()
    try:
        st.begin("LOAD_TEXT")
        with session_scope() as db:
            sv_key = source_version_id_of(ctx.get("idempotency_key"))
            sv = db.get(SourceVersion, sv_key) if sv_key else None
            if sv is None or sv.document_version_id != ctx["version_id"]:
                raise JobError("SOURCE_VERSION_MISSING", "source version no longer exists")
            src = db.get(Source, sv.source_id)
            version = db.get(DocumentVersion, ctx["version_id"])
            dt = db.get(DocumentText, ctx["version_id"])
            if dt is None or version is None:
                raise JobError("SOURCE_TEXT_MISSING", "the source has no extracted text")
            raw_text = dt.raw_text
            sv_id, source_id, repo_id = sv.id, sv.source_id, sv.repository_id
            institution_id = src.institution_id
            language = version.language
            sv.indexing_status = IndexingStatus.INDEXING
        st.end({"chars": len(raw_text)})

        st.begin("TOKENIZE")
        tokens = similarity_tokens(raw_text, cfg.profile)
        norms = [t.norm for t in tokens]
        digest = normalized_digest(norms)
        st.end({"tokens": len(tokens), "profile": cfg.profile})

        st.begin("FINGERPRINT")
        ids = token_ids(tokens)
        hashes = rolling_hashes(ids, cfg.k, cfg.base)
        fps = winnow(hashes, cfg.w)
        st.end({"kgrams": len(hashes), "fingerprints": len(fps), "config_version": cfg.config_version})

        st.begin("MINHASH")
        sig = signature(set(hashes), MINHASH) if (hashes and get_settings().similarity_lsh_enabled) else None
        bands = band_keys(sig, MINHASH) if sig else []
        st.end({"signature": sig is not None, "bands": len(bands)}, status="completed" if sig else "skipped")

        st.begin("PERSIST_INDEX")
        with session_scope() as db:
            job = st.lock_for_persist(db)
            sv = db.execute(select(SourceVersion).where(SourceVersion.id == sv_id).with_for_update()
                            ).scalar_one_or_none()
            if sv is None:
                raise JobError("SOURCE_VERSION_MISSING", "source version was deleted during indexing")
            src = db.get(Source, source_id)
            db.execute(delete(SourceFingerprint).where(SourceFingerprint.source_version_id == sv_id))
            db.execute(delete(SourceLshBand).where(SourceLshBand.source_version_id == sv_id))
            db.execute(delete(SourceMinhash).where(SourceMinhash.source_version_id == sv_id))
            config_id = ensure_config_row(db, cfg)
            sv.fingerprint_config_id = config_id
            sv.token_count = len(tokens)
            sv.normalized_sha256 = digest
            sv.search_config = search_config_for(language)
            detail: dict = {"tokens": len(tokens)}
            duplicate = None
            if tokens:
                duplicate = db.execute(select(SourceVersion).where(
                    SourceVersion.repository_id == repo_id, SourceVersion.normalized_sha256 == digest,
                    SourceVersion.indexing_status == IndexingStatus.INDEXED, SourceVersion.id != sv_id).limit(1)
                ).scalar_one_or_none()
            if not tokens or len(tokens) < cfg.k:
                sv.indexing_status = IndexingStatus.NOT_INDEXABLE
                sv.indexing_error = "BELOW_SHINGLE_LENGTH" if tokens else "NO_TOKENS"
                sv.fingerprint_count = 0
            elif duplicate is not None:
                sv.indexing_status = IndexingStatus.DUPLICATE
                sv.indexing_error = None
                sv.fingerprint_count = 0
                src.duplicate_of_source_id = duplicate.source_id
                detail["duplicate_of_source_id"] = str(duplicate.source_id)
            else:
                _copy_fingerprints(db, [(config_id, f.hash, sv_id, repo_id, institution_id, f.pos,
                                         tokens[f.pos].start, tokens[f.pos + cfg.k - 1].end) for f in fps])
                if sig:
                    db.add(SourceMinhash(source_version_id=sv_id, config_version=MINHASH.version,
                                         repository_id=repo_id, signature=sig, shingle_count=len(set(hashes))))
                    db.flush()
                    if bands:
                        db.execute(SourceLshBand.__table__.insert(), [
                            {"source_version_id": sv_id, "repository_id": repo_id,
                             "config_version": MINHASH.version, "band": i, "bucket": b}
                            for i, b in enumerate(bands)])
                    near = _near_duplicates(db, sv_id, repo_id, sig, bands)
                    md = dict(src.extraction_metadata or {})
                    md["near_duplicates"] = near
                    src.extraction_metadata = md
                    detail["near_duplicates"] = len(near)
                db.execute(text("UPDATE source_versions SET search_vector = to_tsvector(CAST(:cfg AS regconfig), "
                                "t.raw_text) FROM document_texts t WHERE source_versions.id = :sv "
                                "AND t.version_id = source_versions.document_version_id"),
                           {"cfg": sv.search_config, "sv": sv_id})
                sv.indexing_status = IndexingStatus.INDEXED
                sv.indexing_error = None
                sv.fingerprint_count = len(fps)
                detail["fingerprints"] = len(fps)
            sv.indexed_at = utcnow()
            src.fulltext_available = sv.indexing_status in (IndexingStatus.INDEXED, IndexingStatus.DUPLICATE)
            if src.original_language is None and language:
                src.original_language = (language or {}).get("primary_language")
            db.flush()
            refresh_repository_counts(db, repo_id)
            db.execute(update(SourceRepository).where(SourceRepository.id == repo_id).values(
                last_indexed_at=utcnow()))
            st.end_in(db, job, detail)
            return finish_job(db, job, JobStatus.COMPLETED)
    except BaseException as exc:  # noqa: BLE001 - classified by handle_job_exception
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return handle_job_exception(job_id, worker_id, exc)


def _near_duplicates(db: Session, sv_id: uuid.UUID, repo_id: uuid.UUID, sig: list[int],
                     bands: list[int]) -> list[dict]:
    if not bands:
        return []
    cand = set(db.execute(select(SourceLshBand.source_version_id).where(
        SourceLshBand.config_version == MINHASH.version, SourceLshBand.repository_id == repo_id,
        SourceLshBand.source_version_id != sv_id,
        func.row(SourceLshBand.band, SourceLshBand.bucket).in_([func.row(i, b) for i, b in enumerate(bands)])
    )).scalars())
    out = []
    for other_id, other_sig, source_id in db.execute(
            select(SourceMinhash.source_version_id, SourceMinhash.signature, SourceVersion.source_id)
            .join(SourceVersion, SourceVersion.id == SourceMinhash.source_version_id)
            .where(SourceMinhash.source_version_id.in_(cand), SourceMinhash.config_version == MINHASH.version)):
        est = estimate_jaccard(sig, list(other_sig))
        if est >= NEAR_DUPLICATE_THRESHOLD:
            out.append({"source_id": str(source_id), "source_version_id": str(other_id),
                        "estimated_jaccard": round(est, 3), "method": MINHASH.version})
    out.sort(key=lambda d: -d["estimated_jaccard"])
    return out[:20]
