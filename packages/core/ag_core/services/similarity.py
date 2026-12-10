"""Similarity runs: creation (repository search, document comparisons, batch), the job that
executes the 16-stage pipeline, report revisions (reversible filters) and match inspection.

Authorization
* A run is visible to whoever can access its document (``authz.get_similarity_run``).
* Repository search uses ONLY repositories the requester may match against, fixed at request
  time and recorded in ``scope``. Comparison targets are documents the requester can access.
* Source passages are returned only when the viewer may view that repository's passages (or
  can access the compared document); otherwise the passage text is redacted, never leaked.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import asdict

from ag_similarity.approximate import ApproxParams
from ag_similarity.engine import ENGINE_VERSION
from ag_similarity.scoring import ExclusionConfig, MatchEvidence, compute_report
from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from .. import audit
from ..authz import (
    Principal,
    can_view_passages,
    get_assignment,
    get_classroom,
    get_document,
    get_similarity_match,
    get_similarity_run,
    matchable_repository_ids,
)
from ..config import get_settings
from ..db import session_scope, utcnow
from ..errors import Conflict, NotFound, ValidationFailed
from ..models import (
    AnalysisEngine,
    AnalysisJob,
    AnalysisRun,
    AnalysisRunStatus,
    CitationAnnotation,
    Document,
    DocumentBlock,
    DocumentPurpose,
    DocumentText,
    DocumentVersion,
    JobStatus,
    JobType,
    ProcessingStatus,
    SimilarityExclusionConfig,
    SimilarityMatch,
    SimilarityReportRevision,
    SimilarityRun,
    Source,
    SourceRepository,
    SourceVersion,
    Submission,
)
from . import similarity_pipeline as pl
from .indexing import MINHASH, fingerprint_config
from .jobs import JobError, JobOutcome, StageRunner, claim_job, finish_job, handle_job_exception

log = logging.getLogger("academicguard.similarity")

COVERAGE_STATEMENT = ("Matches can only come from the repositories and documents listed in this coverage record. "
                      "Absence of a match is not evidence of originality with respect to any other source.")


def default_filters(db: Session, institution_id: uuid.UUID, assignment_id: uuid.UUID | None) -> ExclusionConfig:
    row = None
    if assignment_id:
        row = db.execute(select(SimilarityExclusionConfig).where(
            SimilarityExclusionConfig.assignment_id == assignment_id)).scalar_one_or_none()
    if row is None:
        row = db.execute(select(SimilarityExclusionConfig).where(
            SimilarityExclusionConfig.institution_id == institution_id,
            SimilarityExclusionConfig.assignment_id.is_(None))).scalar_one_or_none()
    if row is not None:
        return ExclusionConfig.from_dict(row.config)
    return ExclusionConfig(min_match_words=get_settings().similarity_report_min_match_words)


def _submission(db: Session, document_id: uuid.UUID) -> Submission | None:
    return db.execute(select(Submission).where(Submission.document_id == document_id)).scalar_one_or_none()


def _processed_version(db: Session, doc: Document) -> DocumentVersion:
    from .documents import latest_version
    v = latest_version(db, doc.id)
    if v.processing_status not in (ProcessingStatus.PROCESSED, ProcessingStatus.PARTIAL):
        raise Conflict("The document has not been processed yet", code="DOCUMENT_NOT_PROCESSED",
                       details={"processing_status": v.processing_status})
    return v


def previous_draft_document_ids(db: Session, document_id: uuid.UUID) -> set[uuid.UUID]:
    """Earlier attempts by the same (pseudonymous) student for the same assignment."""
    sub = _submission(db, document_id)
    if sub is None or sub.student_id is None:
        return set()
    return set(db.execute(select(Submission.document_id).where(
        Submission.assignment_id == sub.assignment_id, Submission.student_id == sub.student_id,
        Submission.attempt_number < sub.attempt_number)).scalars())


def create_run(db: Session, p: Principal, document_id: uuid.UUID, *, search_repositories: bool = True,
               repository_ids: list[uuid.UUID] | None = None, compare_document_ids: list[uuid.UUID] | None = None,
               compare_assignment_submissions: bool = False, compare_classroom_ids: list[uuid.UUID] | None = None,
               include_previous_drafts: bool = True, filters: dict | None = None,
               request_id: str | None = None) -> tuple[SimilarityRun, AnalysisJob]:
    s = get_settings()
    doc = get_document(db, p, document_id)
    if doc.purpose != DocumentPurpose.SUBMISSION:
        raise ValidationFailed("similarity analysis applies to submitted documents", code="NOT_A_SUBMISSION")
    version = _processed_version(db, doc)
    sub = _submission(db, doc.id)

    repos: list[uuid.UUID] = []
    if search_repositories:
        allowed = matchable_repository_ids(db, p, doc.institution_id)
        if repository_ids is None:
            repos = allowed
        else:
            if any(r not in allowed for r in repository_ids):
                raise NotFound("Repository not found")
            repos = list(dict.fromkeys(repository_ids))

    drafts = previous_draft_document_ids(db, doc.id)
    targets: dict[uuid.UUID, str] = {}  # document id -> role
    for d in compare_document_ids or []:
        targets[d] = "submission"
    if compare_assignment_submissions:
        if sub is None:
            raise ValidationFailed("the document is not an assignment submission")
        get_assignment(db, p, sub.assignment_id)
        for d in db.execute(select(Submission.document_id).where(Submission.assignment_id == sub.assignment_id)
                            ).scalars():
            targets.setdefault(d, "submission")
    for cid in compare_classroom_ids or []:
        c = get_classroom(db, p, cid)
        for d in db.execute(select(Document.id).where(Document.classroom_id == c.id,
                                                      Document.purpose == DocumentPurpose.SUBMISSION)).scalars():
            targets.setdefault(d, "submission")
    if include_previous_drafts:
        for d in drafts:
            targets[d] = "previous_draft"
    else:
        for d in drafts:
            targets.pop(d, None)
    targets.pop(doc.id, None)  # never compare a document with itself
    compared: list[dict] = []
    for d_id, role in targets.items():
        other = get_document(db, p, d_id)  # 404 if not accessible
        if other.institution_id != doc.institution_id:
            raise NotFound("Document not found")
        ov = db.execute(select(DocumentVersion).where(DocumentVersion.document_id == other.id)
                        .order_by(DocumentVersion.version_number.desc()).limit(1)).scalar_one()
        if ov.processing_status not in (ProcessingStatus.PROCESSED, ProcessingStatus.PARTIAL):
            continue
        if d_id in drafts:
            role = "previous_draft"
        compared.append({"document_id": str(other.id), "version_id": str(ov.id), "role": role,
                         "identical_file": ov.sha256 == version.sha256})
    if len(compared) > s.similarity_max_comparison_documents:
        raise ValidationFailed("too many documents to compare", code="TOO_MANY_COMPARISONS",
                               details={"max": s.similarity_max_comparison_documents})
    if not repos and not compared:
        raise ValidationFailed("nothing to compare against: no accessible repositories or documents selected",
                               code="NO_COMPARISON_TARGETS")
    cfg = ExclusionConfig.from_dict(filters) if filters is not None else default_filters(
        db, doc.institution_id, sub.assignment_id if sub else None)
    fp = fingerprint_config()
    approx = ApproxParams()
    run = SimilarityRun(
        document_version_id=version.id, institution_id=doc.institution_id, requested_by_user_id=p.id,
        mode="repositories" if repos else "documents", status="QUEUED", engine_version=ENGINE_VERSION,
        params={"fingerprint": fp.to_dict(), "approximate": asdict(approx),
                "approximate_enabled": s.similarity_approximate_enabled, "raw_min_tokens": fp.k,
                "max_candidates": s.similarity_max_candidates, "max_hash_df": s.similarity_max_hash_df,
                "lsh": MINHASH.version if s.similarity_lsh_enabled else None},
        scope={"repository_ids": [str(r) for r in repos], "documents": compared,
               "include_previous_drafts": include_previous_drafts, "filters": cfg.to_dict()},
        coverage={}, stats={})
    db.add(run)
    db.flush()
    job = AnalysisJob(job_type=JobType.SIMILARITY_ANALYSIS, document_version_id=version.id,
                      institution_id=doc.institution_id, requested_by_user_id=p.id,
                      idempotency_key=f"similarity:{run.id}", status=JobStatus.QUEUED,
                      stages_total=len(pl.STAGES), stages_completed=0, max_attempts=s.job_max_attempts,
                      timeout_seconds=s.job_stale_after_seconds)
    db.add(job)
    db.flush()
    run.job_id = job.id
    audit.record(db, "similarity.request", actor_id=p.id, institution_id=doc.institution_id,
                 target_type="document", target_id=doc.id, request_id=request_id,
                 details={"run_id": str(run.id), "repositories": len(repos), "documents": len(compared)})
    return run, job


def create_batch(db: Session, p: Principal, assignment_id: uuid.UUID, *, compare_within_assignment: bool = True,
                 search_repositories: bool = True, request_id: str | None = None
                 ) -> list[tuple[SimilarityRun, AnalysisJob]]:
    assignment, _ = get_assignment(db, p, assignment_id)
    out = []
    for doc_id in db.execute(select(Submission.document_id).where(Submission.assignment_id == assignment.id)
                             .order_by(Submission.submitted_at)).scalars():
        try:
            out.append(create_run(db, p, doc_id, search_repositories=search_repositories,
                                  compare_assignment_submissions=compare_within_assignment, request_id=request_id))
        except Conflict:
            continue  # unprocessed submissions are skipped (reported by count)
        except ValidationFailed as exc:
            if exc.code == "NO_COMPARISON_TARGETS":
                continue
            raise
    return out


# --------------------------------------------------------------------------- job execution


def run_similarity_job(job_id: uuid.UUID, worker_id: str = "local") -> JobOutcome:
    outcome, ctx = claim_job(job_id, worker_id, JobType.SIMILARITY_ANALYSIS, pl.STAGES[0])
    if outcome is not None:
        return outcome
    st = StageRunner(job_id, worker_id, pl.STAGES)
    timings: dict[str, float] = {}

    def timed(name, t0):
        timings[name] = round(time.perf_counter() - t0, 4)

    try:
        # 1 RETRIEVE_TEXT
        st.begin("RETRIEVE_TEXT")
        t0 = time.perf_counter()
        with session_scope() as db:
            run = db.execute(select(SimilarityRun).where(SimilarityRun.job_id == job_id)).scalar_one_or_none()
            if run is None:
                raise JobError("SIMILARITY_RUN_MISSING", "similarity run no longer exists")
            run.status = "RUNNING"
            run_id = run.id
            version = db.get(DocumentVersion, run.document_version_id)
            dt = db.get(DocumentText, run.document_version_id)
            if version is None or dt is None:
                raise JobError("DOCUMENT_TEXT_MISSING", "the document has no extracted text")
            raw_text = dt.raw_text
            document_id = version.document_id
            blocks = [(b.block_type, b.start_offset, b.end_offset, b.block_metadata) for b in db.execute(
                select(DocumentBlock).where(DocumentBlock.version_id == version.id).order_by(DocumentBlock.seq)
            ).scalars()]
            scope = dict(run.scope)
            params = dict(run.params)
            own_versions = pl.document_version_ids_of(db, document_id)
            drafts = previous_draft_document_ids(db, document_id)
        bib_chars = pl.bibliography_spans(blocks)
        # DOCX footnote references carry no in-block offset: the end of the block is used as the
        # (conservative) reference position for "a note marker follows the passage".
        footnotes = [e for _t, _s, e, md in blocks if (md or {}).get("footnote_refs")]
        timed("retrieve_text", t0)
        st.end({"chars": len(raw_text), "blocks": len(blocks)})

        # 2 SELECT_PROFILE
        st.begin("SELECT_PROFILE")
        fp_params = params["fingerprint"]
        cfg = fingerprint_config()
        if cfg.config_version != fp_params["config_version"]:
            raise JobError("FINGERPRINT_CONFIG_CHANGED", "the fingerprint configuration changed since the request",
                           {"requested": fp_params["config_version"], "current": cfg.config_version})
        st.end(pl.select_profile(cfg))

        # 3 TOKENIZE
        st.begin("TOKENIZE")
        t0 = time.perf_counter()
        tokens = pl.tokenize(raw_text, cfg)
        n_words = len(tokens)
        bib_tokens = pl.token_intervals_for_chars(tokens, bib_chars)
        timed("tokenize", t0)
        st.end({"tokens": n_words, "bibliography_tokens": sum(e - a for a, e in bib_tokens)})

        # 4 FINGERPRINT
        st.begin("FINGERPRINT")
        hashes, fps = pl.fingerprint(tokens, cfg)
        st.end({"kgrams": len(hashes), "winnowed": len(fps)})

        # 5 RETRIEVE_CANDIDATES
        st.begin("RETRIEVE_CANDIDATES")
        t0 = time.perf_counter()
        repo_ids = [uuid.UUID(x) for x in scope.get("repository_ids", [])]
        failures: list[dict] = []
        with session_scope() as db:
            cand = pl.retrieve_candidates(
                db, hashes, cfg, repo_ids, exclude_document_version_ids=own_versions,
                exclude_document_id=document_id, max_candidates=params["max_candidates"],
                max_df=params["max_hash_df"], lsh_signature_cfg=MINHASH if params.get("lsh") else None)
            targets = cand.targets
            for t in targets:
                if t.role == "submission" and t.source_id is not None:
                    origin = db.execute(select(Source.origin_document_id).where(Source.id == t.source_id)
                                        ).scalar_one_or_none()
                    if origin in drafts:
                        t.role = "previous_draft"
            for d in scope.get("documents", []):
                targets.append(pl.Target(key=f"dv:{d['version_id']}", compared_version_id=uuid.UUID(d["version_id"]),
                                         role=d["role"], priority=70, via={"comparison"}))
            missing = pl.load_target_tokens(db, targets, cfg)
            repo_info = [{"repository_id": str(r.id), "name": r.name, "type": r.repository_type,
                          "indexed_sources": r.indexed_source_count, "sources": r.source_count}
                         for r in db.execute(select(SourceRepository).where(SourceRepository.id.in_(repo_ids)))
                         .scalars()] if repo_ids else []
            not_searchable = db.scalar(select(func.count()).select_from(SourceVersion).where(
                SourceVersion.repository_id.in_(repo_ids), SourceVersion.indexing_status != "indexed")) if repo_ids \
                else 0
        for t in missing:
            failures.append({"target": t.key, "code": "TARGET_TEXT_MISSING"})
        targets = [t for t in targets if t.tokens is not None]
        timed("candidates", t0)
        st.end({"candidates": len(targets), "query_hashes": cand.query_hashes,
                "hashes_with_hits": cand.hashes_with_hits,
                "high_frequency_skipped": cand.high_frequency_skipped, "lsh_only": cand.lsh_only,
                "own_source_records_excluded": cand.excluded_own, "truncated": cand.truncated,
                "failures": len(failures)})

        # 6 VERIFY_EXACT
        st.begin("VERIFY_EXACT")
        t0 = time.perf_counter()
        exact, exact_stats = pl.verify_exact(tokens, targets, cfg, params["raw_min_tokens"])
        timed("exact", t0)
        st.end({"matches": len(exact), **exact_stats})

        # 7 VERIFY_APPROXIMATE
        st.begin("VERIFY_APPROXIMATE")
        t0 = time.perf_counter()
        approx, approx_stats = pl.verify_approximate(tokens, targets, ApproxParams(**params["approximate"]),
                                                     params["approximate_enabled"])
        timed("approximate", t0)
        st.end(approx_stats, status="completed" if params["approximate_enabled"] else "skipped")

        # 8 / 9 optional providers: their unavailability never invalidates verified matches
        st.begin("SEMANTIC_CANDIDATES")
        semantic = pl.semantic_candidates()
        st.end(semantic, status="unavailable")
        st.begin("TRANSLATED_CANDIDATES")
        translated = pl.translated_candidates()
        st.end(translated, status="unavailable")

        matches = exact + approx
        for i, m in enumerate(matches):
            m.evidence_id = str(uuid.uuid4())
            del i

        # 10 CITATIONS
        st.begin("CITATIONS")
        block_quotes = [(s_, e) for btype, s_, e, md in blocks if (md or {}).get("block_quote")]
        citations, quotations = pl.classify_citations(raw_text, matches, block_quotes, footnotes)
        st.end({"citations": len(citations), "quotations": len(quotations)})

        evidence = pl.to_evidence(matches)
        # 11 RESOLVE_OVERLAPS
        st.begin("RESOLVE_OVERLAPS")
        resolved = pl.resolve_overlaps(n_words, evidence, bib_tokens)
        st.end({"clusters": len(resolved["clusters"])})
        # 12 RAW_SIMILARITY
        st.begin("RAW_SIMILARITY")
        raw = pl.raw_similarity(resolved)
        st.end(raw)
        # 13 APPLY_EXCLUSIONS
        st.begin("APPLY_EXCLUSIONS")
        filters = ExclusionConfig.from_dict(scope.get("filters"))
        report = pl.apply_exclusions(n_words, evidence, filters, bib_tokens)
        st.end({"excluded_matches": len(report["excluded_matches"])})
        # 14 FILTERED_SIMILARITY
        st.begin("FILTERED_SIMILARITY")
        st.end(pl.filtered_similarity(report))

        coverage = {
            "repositories": repo_info,
            "documents_compared": len(scope.get("documents", [])),
            "indexed_candidates_verified": sum(1 for t in targets if t.source_version_id),
            "not_searchable_source_versions": int(not_searchable or 0),
            "optional_stages": {"semantic": semantic, "translated": translated,
                                "internet": {"status": "not_configured", "code": "INTERNET_SEARCH_NOT_CONFIGURED"}},
            "failures": failures,
            "partial": bool(failures),
            "partial_reasons": (["target_text_missing"] if failures else [])
            + ["semantic_unavailable", "translated_unavailable", "internet_not_configured"],
            "statement": COVERAGE_STATEMENT,
        }

        # 15 PERSIST_EVIDENCE + 16 REPORT (one transaction)
        st.begin("PERSIST_EVIDENCE")
        with session_scope() as db:
            job = st.lock_for_persist(db)
            run = db.execute(select(SimilarityRun).where(SimilarityRun.id == run_id).with_for_update()
                             ).scalar_one_or_none()
            if run is None:
                raise JobError("SIMILARITY_RUN_MISSING", "similarity run was deleted")
            db.execute(delete(SimilarityReportRevision).where(SimilarityReportRevision.run_id == run_id))
            db.execute(delete(SimilarityMatch).where(SimilarityMatch.run_id == run_id))
            if matches:
                db.execute(insert(SimilarityMatch), [_match_row(run_id, m) for m in matches])
            db.execute(delete(CitationAnnotation).where(CitationAnnotation.document_version_id ==
                                                        run.document_version_id))
            ann = [{"id": uuid.uuid4(), "document_version_id": run.document_version_id,
                    "recognizer_version": "cite-1", "annotation_type": "citation", "kind": c.kind,
                    "start_offset": c.start, "end_offset": c.end, "confidence": c.confidence,
                    "details": {"authors": c.authors, "years": c.years, "numbers": c.numbers, "doi": c.doi}}
                   for c in citations]
            ann += [{"id": uuid.uuid4(), "document_version_id": run.document_version_id,
                     "recognizer_version": "cite-1", "annotation_type": "quotation", "kind": q.kind,
                     "start_offset": q.start, "end_offset": q.end, "confidence": q.confidence,
                     "details": {"depth": q.depth}} for q in quotations]
            ann += [{"id": uuid.uuid4(), "document_version_id": run.document_version_id,
                     "recognizer_version": "cite-1", "annotation_type": "bibliography", "kind": "block",
                     "start_offset": a, "end_offset": b, "confidence": "medium", "details": {}} for a, b in bib_chars]
            if ann:
                db.execute(insert(CitationAnnotation), ann)
            st.end_in(db, job, {"matches": len(matches), "annotations": len(ann)})
            st.begin_in(job, "REPORT")
            rev = SimilarityReportRevision(run_id=run_id, revision=1, reason="initial", filters=filters.to_dict(),
                                           result=report, filtered_similarity=report["filtered_similarity"],
                                           raw_similarity=report["raw_similarity"],
                                           created_by_user_id=ctx.get("requested_by"))
            db.add(rev)
            run.status = "PARTIAL" if failures else "COMPLETED"
            run.coverage = coverage
            run.document_word_count = n_words
            run.stats = {"bibliography_token_intervals": [list(x) for x in bib_tokens], "timings_seconds": timings,
                         "exact": exact_stats, "approximate": approx_stats,
                         "candidates": {"count": len(targets), "high_frequency_skipped": cand.high_frequency_skipped,
                                        "lsh_only": cand.lsh_only, "truncated": cand.truncated}}
            run.completed_at = utcnow()
            run.stale = False
            run.stale_reason = None
            ar = AnalysisRun(document_version_id=run.document_version_id, job_id=job.id,
                             engine=AnalysisEngine.SIMILARITY, engine_version=ENGINE_VERSION,
                             status=AnalysisRunStatus.COMPLETED,
                             status_reason="partial coverage" if failures else None,
                             result_summary=_summary(run, report), requested_by_user_id=ctx.get("requested_by"))
            db.add(ar)
            db.flush()
            run.analysis_run_id = ar.id
            st.end_in(db, job, {"revision": 1, "filtered_similarity": report["filtered_similarity"]})
            return finish_job(db, job, JobStatus.PARTIAL if failures else JobStatus.COMPLETED)
    except BaseException as exc:  # noqa: BLE001 - classified by handle_job_exception
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return handle_job_exception(job_id, worker_id, exc)


def _summary(run: SimilarityRun, report: dict) -> dict:
    return {"similarity_run_id": str(run.id), "raw_similarity": report["raw_similarity"],
            "filtered_similarity": report["filtered_similarity"], "status": report["status"],
            "document_word_count": report["document_word_count"],
            "eligible_word_count": report["eligible_word_count"],
            "union_matched_word_count": report["union_matched_word_count"],
            "exact_matched_word_count": report["exact_matched_word_count"],
            "approximate_matched_word_count": report["approximate_matched_word_count"],
            "translated_candidate_coverage": None, "semantic_candidate_count": None}


def _match_row(run_id: uuid.UUID, m: pl.TargetMatch) -> dict:
    t, r = m.target, m.raw
    return {"id": uuid.UUID(m.evidence_id), "run_id": run_id, "kind": r.kind, "source_id": t.source_id,
            "source_version_id": t.source_version_id, "repository_id": t.repository_id,
            "compared_version_id": t.compared_version_id, "source_role": t.role,
            "q_tok_start": r.q_tok_start, "q_tok_end": r.q_tok_end, "q_char_start": r.q_char_start,
            "q_char_end": r.q_char_end, "s_tok_start": r.s_tok_start, "s_tok_end": r.s_tok_end,
            "s_char_start": r.s_char_start, "s_char_end": r.s_char_end, "matched_words": r.matched_words,
            "score": r.score, "alignment": r.alignment, "quote_status": m.quote_status,
            "citation_status": m.citation_status, "citation_association": m.citation_association,
            "match_group": m.group, "attribution": {**(m.attribution or {}), "via": sorted(t.via),
                                                    "priority": t.priority}}


# --------------------------------------------------------------------------- reports & revisions


def evidence_of(db: Session, run: SimilarityRun) -> list[MatchEvidence]:
    rows = db.execute(select(SimilarityMatch).where(SimilarityMatch.run_id == run.id)).scalars()
    out = []
    for m in rows:
        out.append(MatchEvidence(
            id=str(m.id), source_id=str(m.source_id or m.compared_version_id),
            repository_id=str(m.repository_id) if m.repository_id else None, kind=m.kind, q_start=m.q_tok_start,
            q_end=m.q_tok_end, matched_positions=(m.alignment or {}).get("matched_q") if m.kind == "approximate"
            else None, group=m.match_group, quote_status=m.quote_status, citation_status=m.citation_status,
            source_role=m.source_role if m.source_role in ("template", "teacher_material", "previous_draft")
            else "reference", repository_priority=int((m.attribution or {}).get("priority", 100))))
    return out


def latest_revision(db: Session, run_id: uuid.UUID) -> SimilarityReportRevision | None:
    return db.execute(select(SimilarityReportRevision).where(SimilarityReportRevision.run_id == run_id)
                      .order_by(SimilarityReportRevision.revision.desc()).limit(1)).scalar_one_or_none()


def create_revision(db: Session, p: Principal | None, run_id: uuid.UUID, filters: dict, *, reason: str = "filters",
                    request_id: str | None = None) -> SimilarityReportRevision:
    run = get_similarity_run(db, p, run_id) if p is not None else db.get(SimilarityRun, run_id)
    if run is None:
        raise NotFound("Similarity run not found")
    if run.status not in ("COMPLETED", "PARTIAL"):
        raise Conflict("The run has not completed", code="RUN_NOT_COMPLETED")
    try:
        cfg = ExclusionConfig.from_dict(filters)
    except (TypeError, ValueError) as exc:
        raise ValidationFailed(str(exc), code="INVALID_FILTERS") from None
    bib = [tuple(x) for x in (run.stats or {}).get("bibliography_token_intervals", [])]
    report = compute_report(run.document_word_count or 0, evidence_of(db, run), cfg, bibliography=bib)
    # Serialise revision numbering per run: concurrent exclusion changes on the same report used to race
    # for the same number and fail on uq_report_revision (Phase 5 reliability test).
    db.execute(select(SimilarityRun.id).where(SimilarityRun.id == run.id).with_for_update())
    n = (db.scalar(select(func.max(SimilarityReportRevision.revision)).where(
        SimilarityReportRevision.run_id == run.id)) or 0) + 1
    rev = SimilarityReportRevision(run_id=run.id, revision=n, reason=reason, filters=cfg.to_dict(), result=report,
                                   filtered_similarity=report["filtered_similarity"],
                                   raw_similarity=report["raw_similarity"],
                                   created_by_user_id=p.id if p else None)
    db.add(rev)
    db.flush()
    audit.record(db, "similarity.revision", actor_id=p.id if p else None, institution_id=run.institution_id,
                 target_type="similarity_run", target_id=run.id, request_id=request_id,
                 details={"revision": n, "reason": reason})
    return rev


def list_runs(db: Session, p: Principal, document_id: uuid.UUID) -> list[SimilarityRun]:
    doc = get_document(db, p, document_id)
    vids = pl.document_version_ids_of(db, doc.id)
    return list(db.execute(select(SimilarityRun).where(SimilarityRun.document_version_id.in_(vids))
                           .order_by(SimilarityRun.created_at.desc())).scalars())


def _target_meta(db: Session, p: Principal, m: SimilarityMatch, cache: dict) -> dict:
    key = (m.source_id, m.compared_version_id)
    if key in cache:
        return cache[key]
    if m.source_id is not None:
        src = db.get(Source, m.source_id)
        repo = db.get(SourceRepository, m.repository_id) if m.repository_id else None
        view = bool(repo is not None and can_view_passages(db, p, repo))
        meta = {"target_type": "source", "source_id": str(m.source_id), "source_title": src.title if src else None,
                "source_url": src.url if src else None, "source_kind": src.source_kind if src else None,
                "source_author": src.author if src else None,
                "repository_id": str(m.repository_id) if m.repository_id else None,
                "repository_type": repo.repository_type if repo else None, "_view": view,
                "_dv": db.execute(select(SourceVersion.document_version_id).where(
                    SourceVersion.id == m.source_version_id)).scalar_one_or_none()}
    else:
        v = db.get(DocumentVersion, m.compared_version_id)
        view = False
        title = None
        if v is not None:
            try:
                d = get_document(db, p, v.document_id)
                view, title = True, d.title
            except NotFound:
                view = False
        meta = {"target_type": "document", "compared_document_id": str(v.document_id) if (v and view) else None,
                "compared_version_id": str(m.compared_version_id), "source_title": title, "source_url": None,
                "source_kind": "submission", "source_author": None, "repository_id": None,
                "repository_type": None, "_view": view, "_dv": m.compared_version_id}
    cache[key] = meta
    return meta


def match_out(db: Session, p: Principal, m: SimilarityMatch, *, doc_text: str | None, cache: dict,
              include_passages: bool) -> dict:
    meta = _target_meta(db, p, m, cache)
    out = {"id": str(m.id), "kind": m.kind, "matched_words": m.matched_words, "score": m.score,
           "document_offsets": [m.q_char_start, m.q_char_end], "document_token_interval": [m.q_tok_start, m.q_tok_end],
           "source_offsets": [m.s_char_start, m.s_char_end], "source_token_interval": [m.s_tok_start, m.s_tok_end],
           "source_role": m.source_role, "match_group": m.match_group, "quote_status": m.quote_status,
           "citation_status": m.citation_status, "citation_association": m.citation_association,
           "verification": "verified_identical_tokens" if m.kind == "exact" else "verified_alignment",
           "methodology": ("rolling-hash candidate + token-by-token verification + maximal extension"
                           if m.kind == "exact" else "Smith-Waterman alignment over candidate region; only "
                                                      "identical aligned tokens counted"),
           **{k: v for k, v in meta.items() if not k.startswith("_")}}
    if m.kind == "approximate":
        out["alignment"] = m.alignment
    if include_passages:
        out["document_passage"] = doc_text[m.q_char_start:m.q_char_end] if doc_text is not None else None
        if meta["_view"] and meta["_dv"]:
            st = db.get(DocumentText, meta["_dv"])
            out["source_passage"] = st.raw_text[m.s_char_start:m.s_char_end] if st else None
            out["source_passage_redacted"] = False
        else:
            out["source_passage"] = None
            out["source_passage_redacted"] = True
    return out


def list_matches(db: Session, p: Principal, run_id: uuid.UUID, *, limit: int = 100, offset: int = 0,
                 include_passages: bool = False) -> tuple[list[dict], int]:
    run = get_similarity_run(db, p, run_id)
    total = db.scalar(select(func.count()).select_from(SimilarityMatch).where(SimilarityMatch.run_id == run.id))
    rows = db.execute(select(SimilarityMatch).where(SimilarityMatch.run_id == run.id)
                      .order_by(SimilarityMatch.q_char_start, SimilarityMatch.id).limit(min(limit, 500))
                      .offset(offset)).scalars().all()
    doc_text = None
    if include_passages:
        dt = db.get(DocumentText, run.document_version_id)
        doc_text = dt.raw_text if dt else None
    cache: dict = {}
    return [match_out(db, p, m, doc_text=doc_text, cache=cache, include_passages=include_passages)
            for m in rows], int(total or 0)


def get_match(db: Session, p: Principal, run_id: uuid.UUID, match_id: uuid.UUID) -> dict:
    m = get_similarity_match(db, p, run_id, match_id)
    run = db.get(SimilarityRun, m.run_id)
    dt = db.get(DocumentText, run.document_version_id)
    return match_out(db, p, m, doc_text=dt.raw_text if dt else None, cache={}, include_passages=True)


def set_assignment_filters(db: Session, p: Principal, assignment_id: uuid.UUID, filters: dict,
                           request_id: str | None = None) -> SimilarityExclusionConfig:
    from ..authz import require_classroom_manage
    assignment, classroom = get_assignment(db, p, assignment_id)
    require_classroom_manage(db, p, classroom)
    try:
        cfg = ExclusionConfig.from_dict(filters)
    except (TypeError, ValueError) as exc:
        raise ValidationFailed(str(exc), code="INVALID_FILTERS") from None
    row = db.execute(select(SimilarityExclusionConfig).where(
        SimilarityExclusionConfig.assignment_id == assignment.id)).scalar_one_or_none()
    if row is None:
        row = SimilarityExclusionConfig(institution_id=classroom.institution_id, assignment_id=assignment.id,
                                        config=cfg.to_dict(), updated_by_user_id=p.id)
        db.add(row)
    else:
        row.config = cfg.to_dict()
        row.updated_by_user_id = p.id
        row.updated_at = utcnow()
    db.flush()
    audit.record(db, "similarity.assignment_filters", actor_id=p.id, institution_id=classroom.institution_id,
                 target_type="assignment", target_id=assignment.id, request_id=request_id, details={})
    return row


def get_assignment_filters(db: Session, p: Principal, assignment_id: uuid.UUID) -> dict:
    assignment, classroom = get_assignment(db, p, assignment_id)
    return default_filters(db, classroom.institution_id, assignment.id).to_dict()


def document_citations(db: Session, p: Principal, document_id: uuid.UUID) -> dict:
    """Citation/quotation/bibliography annotations, recognised on demand from layer B."""
    from ag_similarity.citations import RECOGNIZER_VERSION, find_citations, find_quotations

    from .documents import latest_version
    doc = get_document(db, p, document_id)
    v = latest_version(db, doc.id)
    dt = db.get(DocumentText, v.id)
    if dt is None:
        raise NotFound("No extracted text yet")
    blocks = [(b.block_type, b.start_offset, b.end_offset, b.block_metadata) for b in db.execute(
        select(DocumentBlock).where(DocumentBlock.version_id == v.id)).scalars()]
    return {"recognizer_version": RECOGNIZER_VERSION, "version_id": str(v.id),
            "citations": [c.to_dict() for c in find_citations(dt.raw_text)],
            "quotations": [q.to_dict() for q in find_quotations(dt.raw_text)],
            "bibliography": [{"start": a, "end": b} for a, b in pl.bibliography_spans(blocks)],
            "note": "rule-based recognition; a missing annotation does not prove a missing citation"}
