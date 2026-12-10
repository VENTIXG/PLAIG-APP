"""The 16 similarity pipeline stages as separately testable functions.

Database-free stages take and return plain values; the two database stages
(``retrieve_candidates``, ``load_target_tokens``) take a Session. ``services.similarity``
runs them in order inside a SIMILARITY_ANALYSIS job and records each stage.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field

from ag_similarity.approximate import ApproxParams
from ag_similarity.citations import Citation, Quotation, attribute, find_citations, find_quotations
from ag_similarity.engine import RawMatch, _approx, _exact
from ag_similarity.fingerprint import FingerprintConfig, rolling_hashes, winnow
from ag_similarity.matching import find_exact_matches
from ag_similarity.minhash import band_keys, signature
from ag_similarity.providers import semantic_status, translation_status
from ag_similarity.scoring import ExclusionConfig, MatchEvidence, compute_report
from ag_similarity.tokens import SimToken, similarity_tokens, token_ids
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    DocumentText,
    DocumentVersion,
    FingerprintConfigRow,
    IndexingStatus,
    Source,
    SourceFingerprint,
    SourceLshBand,
    SourceRepository,
    SourceVersion,
)

STAGES = (
    "RETRIEVE_TEXT", "SELECT_PROFILE", "TOKENIZE", "FINGERPRINT", "RETRIEVE_CANDIDATES", "VERIFY_EXACT",
    "VERIFY_APPROXIMATE", "SEMANTIC_CANDIDATES", "TRANSLATED_CANDIDATES", "CITATIONS", "RESOLVE_OVERLAPS",
    "RAW_SIMILARITY", "APPLY_EXCLUSIONS", "FILTERED_SIMILARITY", "PERSIST_EVIDENCE", "REPORT",
)


@dataclass
class Target:
    """A text compared against the document: an indexed source version or another document."""

    key: str  # "sv:<uuid>" or "dv:<uuid>"
    source_version_id: uuid.UUID | None = None
    source_id: uuid.UUID | None = None
    repository_id: uuid.UUID | None = None
    compared_version_id: uuid.UUID | None = None
    role: str = "reference"
    priority: int = 100
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    hits: int = 0  # distinct fingerprint hashes shared (index candidates)
    via: set[str] = field(default_factory=set)  # fingerprint | lsh | comparison
    tokens: list[SimToken] | None = None


@dataclass
class TargetMatch:
    target: Target
    raw: RawMatch
    attribution: dict | None = None
    group: int = 1
    quote_status: str = "not_quoted"
    citation_status: str = "not_detected"
    citation_association: str = "none"
    evidence_id: str = ""


# ----------------------------------------------------------------------------- stages 1-4


def bibliography_spans(blocks: list[tuple[str, int, int, dict]]) -> list[tuple[int, int]]:
    """Character spans of bibliography headings and entries (from Phase 1 block classification)."""
    return [(s, e) for btype, s, e, md in blocks
            if btype == "bibliography_entry" or (md or {}).get("bibliography_heading")]


def select_profile(cfg: FingerprintConfig) -> dict:
    return {"profile": cfg.profile, "tokenizer": cfg.tokenizer, "config_version": cfg.config_version}


def tokenize(raw_text: str, cfg: FingerprintConfig) -> list[SimToken]:
    return similarity_tokens(raw_text, cfg.profile)


def fingerprint(tokens: list[SimToken], cfg: FingerprintConfig) -> tuple[list[int], list]:
    hashes = rolling_hashes(token_ids(tokens), cfg.k, cfg.base)
    return hashes, winnow(hashes, cfg.w)


def token_intervals_for_chars(tokens: list[SimToken], spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Token index intervals whose tokens START inside any of the character spans."""
    out: list[tuple[int, int]] = []
    if not spans:
        return out
    spans = sorted(spans)
    for i, t in enumerate(tokens):
        if any(s <= t.start < e for s, e in spans):
            if out and out[-1][1] == i:
                out[-1] = (out[-1][0], i + 1)
            else:
                out.append((i, i + 1))
    return out


# ----------------------------------------------------------------------------- stage 5


@dataclass
class CandidateResult:
    targets: list[Target]
    query_hashes: int
    hashes_with_hits: int
    high_frequency_skipped: int
    lsh_only: int
    excluded_own: int
    truncated: int


def retrieve_candidates(db: Session, hashes: list[int], cfg: FingerprintConfig, repository_ids: list[uuid.UUID],
                        *, exclude_document_version_ids: list[uuid.UUID], exclude_document_id: uuid.UUID,
                        max_candidates: int, max_df: int, lsh_signature_cfg=None) -> CandidateResult:
    """Candidate source versions from the inverted index, restricted to ``repository_ids`` (the
    caller passes only repositories the requester may match against)."""
    empty = CandidateResult([], len(set(hashes)), 0, 0, 0, 0, 0)
    if not repository_ids:
        return empty
    config_id = db.execute(select(FingerprintConfigRow.id).where(
        FingerprintConfigRow.config_version == cfg.config_version)).scalar_one_or_none()
    hits: dict[uuid.UUID, set[int]] = defaultdict(set)
    df: dict[int, set[uuid.UUID]] = defaultdict(set)
    uniq = sorted(set(hashes))
    if config_id is not None and uniq:
        for chunk_start in range(0, len(uniq), 5000):
            chunk = uniq[chunk_start:chunk_start + 5000]
            for h, sv in db.execute(select(SourceFingerprint.hash, SourceFingerprint.source_version_id).where(
                    SourceFingerprint.config_id == config_id, SourceFingerprint.hash.in_(chunk),
                    SourceFingerprint.repository_id.in_(repository_ids))):
                df[h].add(sv)
    skipped = 0
    for h, svs in df.items():
        if len(svs) > max_df:
            skipped += 1
            continue
        for sv in svs:
            hits[sv].add(h)
    lsh_ids: set[uuid.UUID] = set()
    if lsh_signature_cfg is not None and hashes:
        sig = signature(set(hashes), lsh_signature_cfg)
        if sig:
            keys = band_keys(sig, lsh_signature_cfg)
            lsh_ids = set(db.execute(select(SourceLshBand.source_version_id).where(
                SourceLshBand.config_version == lsh_signature_cfg.version,
                SourceLshBand.repository_id.in_(repository_ids),
                func.row(SourceLshBand.band, SourceLshBand.bucket).in_(
                    [func.row(i, b) for i, b in enumerate(keys)]))).scalars())
    all_ids = set(hits) | lsh_ids
    if not all_ids:
        return CandidateResult([], len(uniq), len(df), skipped, 0, 0, 0)
    rows = db.execute(
        select(SourceVersion, Source, SourceRepository).join(Source, Source.id == SourceVersion.source_id)
        .join(SourceRepository, SourceRepository.id == SourceVersion.repository_id)
        .where(SourceVersion.id.in_(all_ids), SourceVersion.indexing_status == IndexingStatus.INDEXED)).all()
    from .repositories import REPOSITORY_PRIORITY
    targets: list[Target] = []
    excluded_own = 0
    for sv, src, repo in rows:
        if src.origin_document_id == exclude_document_id or sv.document_version_id in exclude_document_version_ids:
            excluded_own += 1  # never match a document against its own source record
            continue
        t = Target(key=f"sv:{sv.id}", source_version_id=sv.id, source_id=src.id, repository_id=repo.id,
                   role=src.source_kind, priority=REPOSITORY_PRIORITY.get(repo.repository_type, 100),
                   authors=[a.strip() for a in (src.author or "").split(";") if a.strip()],
                   year=int(src.publication_date[:4]) if src.publication_date and src.publication_date[:4].isdigit()
                   else None, hits=len(hits.get(sv.id, ())))
        if sv.id in hits:
            t.via.add("fingerprint")
        if sv.id in lsh_ids:
            t.via.add("lsh")
        targets.append(t)
    targets.sort(key=lambda t: (-t.hits, t.key))
    truncated = max(0, len(targets) - max_candidates)
    targets = targets[:max_candidates]
    lsh_only = sum(1 for t in targets if t.via == {"lsh"})
    return CandidateResult(targets, len(uniq), len(df), skipped, lsh_only, excluded_own, truncated)


def load_target_tokens(db: Session, targets: list[Target], cfg: FingerprintConfig) -> list[Target]:
    """Tokenize the stored layer-B text of each target. Targets whose text is missing are
    returned separately by the caller as failures (partial coverage)."""
    missing = []
    for t in targets:
        if t.tokens is not None:
            continue
        dv_id = t.compared_version_id
        if t.source_version_id is not None:
            dv_id = db.execute(select(SourceVersion.document_version_id).where(
                SourceVersion.id == t.source_version_id)).scalar_one_or_none()
        dt = db.get(DocumentText, dv_id) if dv_id else None
        if dt is None:
            missing.append(t)
            continue
        t.tokens = similarity_tokens(dt.raw_text, cfg.profile)
    return missing


# ----------------------------------------------------------------------------- stages 6-9


def verify_exact(q: list[SimToken], targets: list[Target], cfg: FingerprintConfig, min_tokens: int
                 ) -> tuple[list[TargetMatch], dict]:
    out: list[TargetMatch] = []
    stats = {"hash_hits": 0, "verified_seeds": 0, "collisions_rejected": 0}
    qn = [t.norm for t in q]
    for t in targets:
        if not t.tokens:
            continue
        runs, st = find_exact_matches(qn, [x.norm for x in t.tokens], cfg.k, min_tokens=min_tokens, base=cfg.base)
        stats["hash_hits"] += st.hash_hits
        stats["verified_seeds"] += st.verified_seeds
        stats["collisions_rejected"] += st.collisions
        out.extend(TargetMatch(t, _exact(q, t.tokens, r)) for r in runs)
    return out, stats


def verify_approximate(q: list[SimToken], targets: list[Target], params: ApproxParams, enabled: bool
                       ) -> tuple[list[TargetMatch], dict]:
    if not enabled:
        return [], {"status": "disabled"}
    from ag_similarity.approximate import find_approximate_matches
    qn = [t.norm for t in q]
    out: list[TargetMatch] = []
    for t in targets:
        if not t.tokens:
            continue
        for al in find_approximate_matches(qn, [x.norm for x in t.tokens], params):
            out.append(TargetMatch(t, _approx(q, t.tokens, al)))
    return out, {"status": "completed", "alignments": len(out), "params_version": params.version}


def semantic_candidates() -> dict:
    st = semantic_status()
    return {"status": "unavailable", "code": st.code, "reason": st.reason, "candidates": None}


def translated_candidates() -> dict:
    st = translation_status()
    return {"status": "unavailable", "code": st.code, "reason": st.reason, "candidates": None}


# ----------------------------------------------------------------------------- stage 10


def classify_citations(raw_text: str, matches: list[TargetMatch], block_quotes: list[tuple[int, int]],
                       footnote_positions: list[int]) -> tuple[list[Citation], list[Quotation]]:
    citations = find_citations(raw_text)
    quotations = find_quotations(raw_text, block_quotes)
    for m in matches:
        a = attribute(raw_text, m.raw.q_char_start, m.raw.q_char_end, citations, quotations,
                      source_authors=m.target.authors, source_year=m.target.year,
                      footnote_ref_positions=footnote_positions)
        m.group = a.group
        m.quote_status = a.quote_status
        m.citation_status = a.citation_status
        m.citation_association = a.citation_association
        m.attribution = {"citations": [citations[i].to_dict() for i in a.citation_indexes][:10],
                         "quotations": [quotations[i].to_dict() for i in a.quotation_indexes][:10],
                         "reasons": a.reasons}
    return citations, quotations


# ----------------------------------------------------------------------------- stages 11-14


def to_evidence(matches: list[TargetMatch]) -> list[MatchEvidence]:
    out = []
    for m in matches:
        t = m.target
        out.append(MatchEvidence(
            id=m.evidence_id, source_id=str(t.source_id or t.compared_version_id),
            repository_id=str(t.repository_id) if t.repository_id else None, kind=m.raw.kind,
            q_start=m.raw.q_tok_start, q_end=m.raw.q_tok_end, matched_positions=m.raw.matched_positions,
            group=m.group, quote_status=m.quote_status, citation_status=m.citation_status,
            source_role=t.role if t.role in ("template", "teacher_material", "previous_draft") else "reference",
            repository_priority=t.priority))
    return out


def resolve_overlaps(n_words: int, evidence: list[MatchEvidence], bib: list[tuple[int, int]]) -> dict:
    """Union and attribution clusters over ALL raw evidence (no filters)."""
    return compute_report(n_words, evidence, ExclusionConfig(min_match_words=0), bibliography=bib)


def raw_similarity(resolved: dict) -> dict:
    return {"raw_similarity": resolved["raw_similarity"], "raw_matched_word_count": resolved["raw_matched_word_count"],
            "document_word_count": resolved["document_word_count"]}


def apply_exclusions(n_words: int, evidence: list[MatchEvidence], cfg: ExclusionConfig,
                     bib: list[tuple[int, int]]) -> dict:
    return compute_report(n_words, evidence, cfg, bibliography=bib)


def filtered_similarity(report: dict) -> dict:
    return {"filtered_similarity": report["filtered_similarity"], "status": report["status"],
            "eligible_word_count": report["eligible_word_count"],
            "union_matched_word_count": report["union_matched_word_count"]}


def document_version_ids_of(db: Session, document_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.execute(select(DocumentVersion.id).where(DocumentVersion.document_id == document_id)).scalars())
