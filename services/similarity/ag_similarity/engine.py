"""Pure comparison of one tokenized query against candidate sources.

Produces raw evidence with original (layer-B) character offsets on both sides. Persisting,
candidate retrieval from the index, authorization and exclusions are handled by the caller.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .approximate import Alignment, ApproxParams, find_approximate_matches
from .fingerprint import FingerprintConfig
from .matching import ExactStats, TokenRun, find_exact_matches
from .tokens import SimToken

ENGINE_VERSION = "ag-similarity-2.0"


@dataclass(frozen=True)
class EngineParams:
    fingerprint: FingerprintConfig = FingerprintConfig()
    raw_min_tokens: int | None = None  # defaults to fingerprint.k: shorter runs are not evidence
    approximate: ApproxParams = ApproxParams()
    approximate_enabled: bool = True

    @property
    def min_tokens(self) -> int:
        return max(self.fingerprint.k, self.raw_min_tokens or self.fingerprint.k)

    def to_dict(self) -> dict:
        return {"engine_version": ENGINE_VERSION, "fingerprint": self.fingerprint.to_dict(),
                "raw_min_tokens": self.min_tokens, "approximate_enabled": self.approximate_enabled,
                "approximate": self.approximate.__dict__}


@dataclass
class RawMatch:
    kind: str  # exact | approximate
    q_tok_start: int
    q_tok_end: int
    s_tok_start: int
    s_tok_end: int
    q_char_start: int
    q_char_end: int
    s_char_start: int
    s_char_end: int
    matched_words: int
    score: float | None = None  # approximate: identity in [0, 1]; exact: None
    alignment: dict | None = None
    matched_positions: list[int] | None = None


@dataclass
class SourceComparison:
    matches: list[RawMatch] = field(default_factory=list)
    exact_stats: ExactStats = field(default_factory=ExactStats)
    approximate_regions: int = 0


def _char_span(tokens: list[SimToken], a: int, b: int) -> tuple[int, int]:
    return tokens[a].start, tokens[b - 1].end


def compare_tokens(q: list[SimToken], s: list[SimToken], params: EngineParams = EngineParams()) -> SourceComparison:
    qn = [t.norm for t in q]
    sn = [t.norm for t in s]
    out = SourceComparison()
    runs, stats = find_exact_matches(qn, sn, params.fingerprint.k, min_tokens=params.min_tokens,
                                     base=params.fingerprint.base)
    out.exact_stats = stats
    for r in runs:
        out.matches.append(_exact(q, s, r))
    if params.approximate_enabled:
        aligns = find_approximate_matches(qn, sn, params.approximate)
        out.approximate_regions = len(aligns)
        for al in aligns:
            out.matches.append(_approx(q, s, al))
    return out


def _exact(q: list[SimToken], s: list[SimToken], r: TokenRun) -> RawMatch:
    qa, qb = _char_span(q, r.q_start, r.q_end)
    sa, sb = _char_span(s, r.s_start, r.s_end)
    return RawMatch("exact", r.q_start, r.q_end, r.s_start, r.s_end, qa, qb, sa, sb, r.length)


def _approx(q: list[SimToken], s: list[SimToken], al: Alignment) -> RawMatch:
    qa, qb = _char_span(q, al.q_start, al.q_end)
    sa, sb = _char_span(s, al.s_start, al.s_end)
    alignment = {
        "cigar": al.cigar, "score": al.score, "identity": round(al.identity, 4),
        "matched_q": al.matched_q, "substituted": [list(p) for p in al.substituted],
        "inserted_q": al.inserted_q, "deleted_s": al.deleted_s,
    }
    return RawMatch("approximate", al.q_start, al.q_end, al.s_start, al.s_end, qa, qb, sa, sb,
                    len(al.matched_q), round(al.identity, 4), alignment, list(al.matched_q))
