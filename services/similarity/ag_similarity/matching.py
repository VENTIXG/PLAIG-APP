"""Exact passage matching between a query token stream and ONE candidate source.

Steps
1. Hash every k-gram of both streams (Rabin–Karp, ``fingerprint.rolling_hashes``).
2. For each query k-gram whose hash occurs in the source, VERIFY that the k normalized tokens
   are identical. A hash hit whose tokens differ is a collision: it is counted and discarded,
   never reported as a match.
3. Extend each verified seed to the left and right while tokens remain identical.
4. Seeds already inside a match on the same diagonal (query_pos - source_pos) are skipped, so
   each maximal run is reported once. A query passage that occurs several times in a source
   yields several matches (different diagonals); coverage scoring later takes the union.

Complexity is O(n + m + verified seeds * k) for query length n and source length m. This is run
only on candidate sources selected by the fingerprint index, never on the whole corpus.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .fingerprint import DEFAULT_BASE, rolling_hashes
from .tokens import token_id


@dataclass(frozen=True, slots=True)
class TokenRun:
    q_start: int  # token index, inclusive
    q_end: int  # token index, exclusive
    s_start: int
    s_end: int

    @property
    def length(self) -> int:
        return self.q_end - self.q_start


@dataclass
class ExactStats:
    hash_hits: int = 0
    verified_seeds: int = 0
    collisions: int = 0
    skipped_on_diagonal: int = 0
    collision_examples: list[tuple[int, int]] = field(default_factory=list)  # (q_pos, s_pos), capped


def verify_exact(q: list[str], s: list[str], i: int, j: int, k: int) -> bool:
    if i < 0 or j < 0 or i + k > len(q) or j + k > len(s):
        return False
    return q[i:i + k] == s[j:j + k]


def find_exact_matches(q: list[str], s: list[str], k: int, *, min_tokens: int | None = None,
                       base: int = DEFAULT_BASE, max_positions_per_hash: int = 5000,
                       q_ids: list[int] | None = None, s_ids: list[int] | None = None,
                       hash_fn=None) -> tuple[list[TokenRun], ExactStats]:
    """Return maximal verified identical token runs of length >= max(k, min_tokens).

    ``hash_fn`` (tests only) replaces the rolling hash to force collisions.
    """
    stats = ExactStats()
    min_len = max(k, min_tokens or k)
    if len(q) < k or len(s) < k:
        return [], stats
    if hash_fn is not None:
        qh = [hash_fn(q[i:i + k]) for i in range(len(q) - k + 1)]
        sh = [hash_fn(s[j:j + k]) for j in range(len(s) - k + 1)]
    else:
        qh = rolling_hashes(q_ids if q_ids is not None else [token_id(t) for t in q], k, base)
        sh = rolling_hashes(s_ids if s_ids is not None else [token_id(t) for t in s], k, base)
    positions: dict[int, list[int]] = {}
    for j, h in enumerate(sh):
        lst = positions.setdefault(h, [])
        if len(lst) < max_positions_per_hash:
            lst.append(j)
    diag_end: dict[int, int] = {}  # diagonal -> query end of the last match on it
    runs: list[TokenRun] = []
    for i, h in enumerate(qh):
        cands = positions.get(h)
        if not cands:
            continue
        for j in cands:
            stats.hash_hits += 1
            d = i - j
            if diag_end.get(d, -1) > i:
                stats.skipped_on_diagonal += 1
                continue
            if not verify_exact(q, s, i, j, k):
                stats.collisions += 1
                if len(stats.collision_examples) < 20:
                    stats.collision_examples.append((i, j))
                continue
            stats.verified_seeds += 1
            a, b = i, j
            while a > 0 and b > 0 and q[a - 1] == s[b - 1]:
                a -= 1
                b -= 1
            e, f = i + k, j + k
            while e < len(q) and f < len(s) and q[e] == s[f]:
                e += 1
                f += 1
            diag_end[d] = e
            if e - a >= min_len:
                runs.append(TokenRun(a, e, b, f))
    runs.sort(key=lambda r: (r.q_start, r.s_start))
    return runs, stats
