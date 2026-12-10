"""Similarity score, reversible exclusions and primary-source attribution (pure functions).

Score definition (docs/SCORING_POLICY.md)

    similarity = |U| / |E| * 100

* positions are similarity-token (word) indices of the submitted document version;
* ``E`` (eligible positions) = all positions minus REGION exclusions (bibliography section);
* ``U`` = union of the matched positions of all matches that survive MATCH exclusions,
  intersected with ``E``. Exact matches contribute every position of their run; approximate
  matches contribute only identical aligned positions (substituted / inserted words never).
* half-open intervals and set union: overlapping matches from several sources are counted once
  (1000 words, A = [0,150), B = [100,200) -> 200 words = 20%, not 25%).

If ``|E| == 0`` the similarity is ``None`` with status ``NO_ELIGIBLE_WORDS`` — never 0%.
``0 <= |U| <= |E|`` holds by construction, so values are always within [0, 100].

Raw evidence is never modified here: exclusions only decide which matches are counted in a
given report revision, and every excluded match is listed with its reasons.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .intervals import Interval, intersect, subtract, union

SCORING_VERSION = "score-1"


@dataclass
class MatchEvidence:
    id: str
    source_id: str
    repository_id: str | None
    kind: str  # exact | approximate
    q_start: int  # token interval [q_start, q_end) of the passage in the document
    q_end: int
    matched_positions: list[int] | None = None  # approximate: identical aligned positions; exact: None
    group: int = 1
    quote_status: str = "not_quoted"
    citation_status: str = "not_detected"
    source_role: str = "reference"  # reference | template | teacher_material | previous_draft | submission
    repository_priority: int = 100  # lower ranks first when choosing a primary source

    def positions(self) -> list[Interval]:
        if self.kind == "exact" or self.matched_positions is None:
            return [(self.q_start, self.q_end)]
        return union((p, p + 1) for p in self.matched_positions)

    @property
    def matched_words(self) -> int:
        return sum(e - s for s, e in self.positions())


@dataclass
class ExclusionConfig:
    """Report filters. Each one is reversible: a new report revision is computed from the same
    raw evidence. ``changes`` documents what each filter affects."""

    exclude_bibliography: bool = False  # REGION: removes positions from numerator AND denominator
    exclude_quoted: bool = False  # MATCH: matches classified as quoted (numerator only)
    exclude_cited: bool = False  # MATCH: matches with a citation detected nearby (numerator only)
    min_match_words: int = 8  # MATCH: shorter matches are not counted (numerator only)
    min_source_words: int = 0  # SOURCE: sources contributing fewer words are not counted
    min_source_percent: float = 0.0  # SOURCE: sources contributing < this % of eligible words
    excluded_source_ids: list[str] = field(default_factory=list)  # SOURCE (numerator only)
    excluded_repository_ids: list[str] = field(default_factory=list)  # SOURCE (numerator only)
    excluded_match_ids: list[str] = field(default_factory=list)  # MATCH (numerator only)
    excluded_intervals: list[list[int]] = field(default_factory=list)  # token intervals (numerator only)
    exclude_templates: bool = False  # SOURCE role 'template' (numerator only)
    exclude_teacher_material: bool = False  # SOURCE role 'teacher_material' (numerator only)
    exclude_previous_drafts: bool = False  # SOURCE role 'previous_draft' (numerator only)
    include_approximate: bool = True  # count identical positions of approximate alignments

    @classmethod
    def from_dict(cls, d: dict | None) -> ExclusionConfig:
        d = dict(d or {})
        known = {k: d[k] for k in cls.__dataclass_fields__ if k in d}
        cfg = cls(**known)
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if self.min_match_words < 0 or self.min_source_words < 0:
            raise ValueError("minimums must be >= 0")
        if not (0.0 <= float(self.min_source_percent) <= 100.0):
            raise ValueError("min_source_percent must be within [0, 100]")
        for iv in self.excluded_intervals:
            if len(iv) != 2 or iv[0] < 0 or iv[1] < iv[0]:
                raise ValueError("excluded_intervals must be [start, end) pairs with 0 <= start <= end")

    def to_dict(self) -> dict:
        return asdict(self)


FILTER_EFFECTS = {
    "exclude_bibliography": "numerator_and_denominator",
    "exclude_quoted": "numerator",
    "exclude_cited": "numerator",
    "min_match_words": "numerator",
    "min_source_words": "numerator",
    "min_source_percent": "numerator",
    "excluded_source_ids": "numerator",
    "excluded_repository_ids": "numerator",
    "excluded_match_ids": "numerator",
    "excluded_intervals": "numerator",
    "exclude_templates": "numerator",
    "exclude_teacher_material": "numerator",
    "exclude_previous_drafts": "numerator",
    "include_approximate": "numerator",
}


def _count(intervals: list[Interval]) -> int:
    return sum(e - s for s, e in intervals)


def _clip(intervals: list[Interval], allowed: list[Interval]) -> list[Interval]:
    return intersect(intervals, allowed)


def _pct(num: int, den: int) -> float | None:
    """Percentage with two decimals. Rounding never changes the meaning of a figure (Phase 5 audit):
    a non-zero numerator is never shown as 0.00 % and an incomplete match never as 100.00 %."""
    if den <= 0:
        return None
    p = round(100.0 * num / den, 2)
    if num > 0 and p <= 0.0:
        p = 0.01
    if num < den and p >= 100.0:
        p = 99.99
    return p


def compute_report(n_words: int, matches: list[MatchEvidence], cfg: ExclusionConfig, *,
                   bibliography: list[Interval] | None = None) -> dict:
    """Compute one report revision from immutable evidence. Returns a JSON-serialisable dict."""
    cfg.validate()
    everything: list[Interval] = [(0, n_words)] if n_words > 0 else []
    bib = union(bibliography or [])
    region_excluded = bib if cfg.exclude_bibliography else []
    eligible = subtract(everything, region_excluded)
    eligible_words = _count(eligible)

    raw_union = _clip(union(iv for m in matches for iv in m.positions()), everything)

    excluded: dict[str, list[str]] = {}

    def drop(m: MatchEvidence, reason: str) -> None:
        excluded.setdefault(m.id, []).append(reason)

    roles = {"template": cfg.exclude_templates, "teacher_material": cfg.exclude_teacher_material,
             "previous_draft": cfg.exclude_previous_drafts}
    ex_sources = set(cfg.excluded_source_ids)
    ex_repos = set(cfg.excluded_repository_ids)
    ex_matches = set(cfg.excluded_match_ids)
    user_intervals = union((a, b) for a, b in cfg.excluded_intervals)
    for m in matches:
        if m.id in ex_matches:
            drop(m, "match_excluded")
        if m.source_id in ex_sources:
            drop(m, "source_excluded")
        if m.repository_id is not None and m.repository_id in ex_repos:
            drop(m, "repository_excluded")
        if roles.get(m.source_role):
            drop(m, f"{m.source_role}_excluded")
        if cfg.exclude_quoted and m.quote_status == "quoted":
            drop(m, "quoted")
        if cfg.exclude_cited and m.citation_status == "cited_nearby":
            drop(m, "cited")
        if m.kind == "approximate" and not cfg.include_approximate:
            drop(m, "approximate_not_included")
        if m.matched_words < cfg.min_match_words:
            drop(m, "below_min_match_words")

    def effective(m: MatchEvidence) -> list[Interval]:
        pos = _clip(m.positions(), eligible)
        if user_intervals:
            pos = subtract(pos, user_intervals)
        return pos

    live = [m for m in matches if m.id not in excluded]
    # source-size filters are evaluated on what each source contributes after match filters
    per_source: dict[str, list[Interval]] = {}
    for m in live:
        per_source.setdefault(m.source_id, []).extend(effective(m))
    small_sources = set()
    for sid, ivs in per_source.items():
        words = _count(union(ivs))
        pct = (100.0 * words / eligible_words) if eligible_words else 0.0
        if words < cfg.min_source_words or pct < float(cfg.min_source_percent):
            small_sources.add(sid)
    for m in live:
        if m.source_id in small_sources:
            drop(m, "below_min_source_size")
    live = [m for m in matches if m.id not in excluded]

    exact_u = union(iv for m in live if m.kind == "exact" for iv in effective(m))
    approx_u = union(iv for m in live if m.kind == "approximate" for iv in effective(m))
    total_u = union(exact_u + approx_u)
    approx_only = subtract(approx_u, exact_u)

    # ----- attribution clusters: connected components of the counted positions
    clusters = []
    spans = union((m.q_start, m.q_end) for m in live if effective(m))
    for cs, ce in spans:
        members = [m for m in live if m.q_start < ce and cs < m.q_end and effective(m)]
        by_source: dict[str, dict] = {}
        for m in members:
            info = by_source.setdefault(m.source_id, {"source_id": m.source_id, "repository_id": m.repository_id,
                                                      "intervals": [], "exact": [], "match_ids": [],
                                                      "priority": m.repository_priority})
            pos = _clip(effective(m), [(cs, ce)])
            info["intervals"].extend(pos)
            if m.kind == "exact":
                info["exact"].extend(pos)
            info["match_ids"].append(m.id)
            info["priority"] = min(info["priority"], m.repository_priority)
        ranked = []
        for info in by_source.values():
            words = _count(union(info["intervals"]))
            exact_words = _count(union(info["exact"]))
            ranked.append({"source_id": info["source_id"], "repository_id": info["repository_id"],
                           "matched_words": words, "exact_words": exact_words,
                           "match_ids": sorted(info["match_ids"]), "_priority": info["priority"]})
        ranked.sort(key=lambda r: (-r["matched_words"], -r["exact_words"], r["_priority"], r["source_id"]))
        for r in ranked:
            r.pop("_priority")
        cluster_words = _count(_clip(total_u, [(cs, ce)]))
        clusters.append({"token_start": cs, "token_end": ce, "matched_words": cluster_words,
                         "primary": ranked[0] if ranked else None, "alternates": ranked[1:]})

    sources_summary: dict[str, dict] = {}
    for c in clusters:
        for rank, r in enumerate([c["primary"], *c["alternates"]]):
            if r is None:
                continue
            s = sources_summary.setdefault(r["source_id"], {"source_id": r["source_id"],
                                                            "repository_id": r["repository_id"],
                                                            "primary_words": 0, "_iv": []})
            if rank == 0:
                s["primary_words"] += r["matched_words"]
    for m in live:
        if m.source_id in sources_summary:
            sources_summary[m.source_id]["_iv"].extend(effective(m))
    src_list = []
    for s in sources_summary.values():
        words = _count(union(s.pop("_iv")))
        s["matched_words"] = words
        s["matched_percent"] = _pct(words, eligible_words)
        s["primary_percent"] = _pct(s["primary_words"], eligible_words)
        src_list.append(s)
    src_list.sort(key=lambda s: (-s["primary_words"], -s["matched_words"], s["source_id"]))

    groups: dict[str, int] = {}
    for g in range(1, 6):
        ivs = union(iv for m in live if m.group == g for iv in effective(m))
        groups[str(g)] = _count(ivs)

    filtered_words = _count(total_u)
    return {
        "scoring_version": SCORING_VERSION,
        "status": "COMPLETED" if eligible_words > 0 else "NO_ELIGIBLE_WORDS",
        "document_word_count": n_words,
        "eligible_word_count": eligible_words,
        "region_excluded_word_count": n_words - eligible_words,
        "exact_matched_word_count": _count(exact_u),
        "approximate_matched_word_count": _count(approx_u),
        "approximate_only_word_count": _count(approx_only),
        "union_matched_word_count": filtered_words,
        "raw_matched_word_count": _count(raw_union),
        "raw_similarity": _pct(_count(raw_union), n_words),
        "filtered_similarity": _pct(filtered_words, eligible_words),
        "counted_match_count": len(live),
        "excluded_matches": [{"match_id": k, "reasons": v} for k, v in sorted(excluded.items())],
        "group_word_counts": groups,
        "clusters": clusters,
        "sources": src_list,
        "filters": cfg.to_dict(),
        "filter_effects": FILTER_EFFECTS,
        "primary_source_rule": ("most matched words in the cluster, then most exact words, then repository "
                                "priority, then source id; a ranking for display only — it does not determine "
                                "the original author or first publication"),
    }
