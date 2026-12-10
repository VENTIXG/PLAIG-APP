"""Approximate (near-verbatim) passage matching with local alignment.

Only CANDIDATE REGIONS are aligned: regions are built by chaining short verified seeds
(identical token n-grams, default n = 3) that lie close together in both texts. Each region
is aligned with Smith–Waterman local alignment over normalized tokens (linear gap penalty).

An alignment is reported when
* it spans at least ``min_tokens`` query tokens,
* its identity (identical aligned pairs / alignment columns) is >= ``min_identity``, and
* it contains at least one edit (otherwise it is already an exact match).

The result keeps every aligned position: identical pairs ("M"), substitutions ("S"), tokens
present only in the query ("I", inserted) and tokens present only in the source ("D",
deleted). Only identical pairs count as matched words; substituted/inserted words are never
counted as matched. Exact and approximate coverage are reported separately.

Costs: alignment is O(len_q * len_s) per region; regions are capped at ``max_region_tokens``
on each side (longer chains are split), so the worst case per region is bounded.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ApproxParams:
    seed_n: int = 3
    max_gap: int = 8  # max distance between consecutive seeds in a chain (each text)
    margin: int = 4  # extra tokens aligned around a chain
    min_tokens: int = 8
    min_identity: float = 0.8
    max_region_tokens: int = 400
    match_score: int = 2
    mismatch_score: int = -1
    gap_score: int = -1
    version: str = "sw-linear-1"


@dataclass
class Alignment:
    q_start: int
    q_end: int
    s_start: int
    s_end: int
    score: int
    cigar: str  # one char per column: M (identical), S (substitution), I (query only), D (source only)
    matched_q: list[int] = field(default_factory=list)  # query token indices of identical pairs
    substituted: list[tuple[int, int]] = field(default_factory=list)  # (q, s)
    inserted_q: list[int] = field(default_factory=list)
    deleted_s: list[int] = field(default_factory=list)

    @property
    def columns(self) -> int:
        return len(self.cigar)

    @property
    def identity(self) -> float:
        return len(self.matched_q) / self.columns if self.columns else 0.0


def smith_waterman(q: list[str], s: list[str], *, match: int = 2, mismatch: int = -1, gap: int = -1,
                   q_offset: int = 0, s_offset: int = 0) -> Alignment | None:
    """Best local alignment of two token lists (deterministic tie-breaking: diag > up > left)."""
    n, m = len(q), len(s)
    if n == 0 or m == 0:
        return None
    H = [[0] * (m + 1) for _ in range(n + 1)]
    best, bi, bj = 0, 0, 0
    for i in range(1, n + 1):
        qi = q[i - 1]
        row, prev = H[i], H[i - 1]
        for j in range(1, m + 1):
            d = prev[j - 1] + (match if qi == s[j - 1] else mismatch)
            u = prev[j] + gap
            left = row[j - 1] + gap
            v = d if d >= u and d >= left else (u if u >= left else left)
            if v < 0:
                v = 0
            row[j] = v
            if v > best:
                best, bi, bj = v, i, j
    if best == 0:
        return None
    ops: list[str] = []
    i, j = bi, bj
    while i > 0 and j > 0 and H[i][j] > 0:
        same = q[i - 1] == s[j - 1]
        if H[i][j] == H[i - 1][j - 1] + (match if same else mismatch):
            ops.append("M" if same else "S")
            i -= 1
            j -= 1
        elif H[i][j] == H[i - 1][j] + gap:
            ops.append("I")
            i -= 1
        else:
            ops.append("D")
            j -= 1
    ops.reverse()
    # trim leading/trailing non-identical columns (local alignment can end on a mismatch only
    # if its score is still positive; trimming keeps reported boundaries on identical tokens)
    qs, ss = i, j
    while ops and ops[0] != "M":
        op = ops.pop(0)
        if op in "MSI":
            qs += 1
        if op in "MSD":
            ss += 1
    while ops and ops[-1] != "M":
        ops.pop()
    if not ops:
        return None
    al = Alignment(q_offset + qs, 0, s_offset + ss, 0, best, "".join(ops))
    qi, sj = qs, ss
    for op in ops:
        if op == "M":
            al.matched_q.append(q_offset + qi)
            qi += 1
            sj += 1
        elif op == "S":
            al.substituted.append((q_offset + qi, s_offset + sj))
            qi += 1
            sj += 1
        elif op == "I":
            al.inserted_q.append(q_offset + qi)
            qi += 1
        else:
            al.deleted_s.append(s_offset + sj)
            sj += 1
    al.q_end = q_offset + qi
    al.s_end = s_offset + sj
    return al


def _seeds(q: list[str], s: list[str], n: int) -> list[tuple[int, int]]:
    if len(q) < n or len(s) < n:
        return []
    idx: dict[tuple[str, ...], list[int]] = {}
    for j in range(len(s) - n + 1):
        lst = idx.setdefault(tuple(s[j:j + n]), [])
        if len(lst) < 200:
            lst.append(j)
    out = []
    for i in range(len(q) - n + 1):
        for j in idx.get(tuple(q[i:i + n]), ()):
            out.append((i, j))  # tuple keys compare real tokens: no hash collisions possible
    return out


def _chains(seeds: list[tuple[int, int]], params: ApproxParams) -> list[list[tuple[int, int]]]:
    chains: list[list[tuple[int, int]]] = []
    open_chains: list[list[tuple[int, int]]] = []
    for i, j in sorted(seeds):
        placed = False
        for ch in open_chains:
            li, lj = ch[-1]
            if 0 <= i - li <= params.max_gap and -params.seed_n <= j - lj <= params.max_gap:
                ch.append((i, j))
                placed = True
                break
        if not placed:
            ch = [(i, j)]
            open_chains.append(ch)
            chains.append(ch)
        open_chains = [c for c in open_chains if i - c[-1][0] <= params.max_gap]
    return chains


def find_approximate_matches(q: list[str], s: list[str], params: ApproxParams = ApproxParams()) -> list[Alignment]:
    """Align candidate regions; return alignments that contain at least one edit."""
    out: list[Alignment] = []
    seen: set[tuple[int, int, int, int]] = set()
    for chain in _chains(_seeds(q, s, params.seed_n), params):
        q0 = chain[0][0]
        q1 = chain[-1][0] + params.seed_n
        if q1 - q0 < params.min_tokens // 2:
            continue
        # split very long chains into bounded windows
        step = params.max_region_tokens
        for qa in range(max(0, q0 - params.margin), min(len(q), q1 + params.margin), step):
            qb = min(len(q), q1 + params.margin, qa + step)
            # map the window to the source span of seeds inside it
            inside = [j for i, j in chain if qa <= i < qb]
            if not inside:
                continue
            sa = max(0, min(inside) - params.margin - params.max_gap)
            sb = min(len(s), max(inside) + params.seed_n + params.margin + params.max_gap)
            sb = min(sb, sa + step + 2 * params.max_gap)
            al = smith_waterman(q[qa:qb], s[sa:sb], match=params.match_score, mismatch=params.mismatch_score,
                                gap=params.gap_score, q_offset=qa, s_offset=sa)
            if al is None:
                continue
            key = (al.q_start, al.q_end, al.s_start, al.s_end)
            if key in seen:
                continue
            seen.add(key)
            if al.q_end - al.q_start < params.min_tokens:
                continue
            if al.identity < params.min_identity:
                continue
            if set(al.cigar) == {"M"}:
                continue  # pure identical run: already an exact match
            out.append(al)
    out.sort(key=lambda a: (a.q_start, a.s_start))
    return out
