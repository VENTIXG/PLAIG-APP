"""Rabin–Karp rolling hashes over token identifiers and robust winnowing.

Rolling hash
    For token ids ``x_0 .. x_{n-1}`` (each reduced modulo ``P``), the hash of the k-gram starting
    at ``i`` is the polynomial ``H_i = sum_{j<k} x_{i+j} * B^(k-1-j)  (mod P)`` with the Mersenne
    prime ``P = 2^61 - 1`` and a fixed base ``B``. ``H_{i+1} = (H_i - x_i*B^(k-1)) * B + x_{i+k}``
    gives O(n) hashing. Values are in ``[0, 2^61 - 2]`` and fit a signed PostgreSQL BIGINT.
    The function is deterministic across processes and machines (no randomized ``hash()``).

    Hash equality is ONLY a candidate signal: different k-grams can collide. Every candidate
    is verified against the actual normalized tokens before it becomes evidence
    (see ``matching.verify_exact``).

Winnowing (Schleimer, Wilkerson & Aiken, SIGMOD 2003)
    From every window of ``w`` consecutive k-gram hashes select the minimum. *Robust winnowing*
    (their Definition 3) breaks ties by keeping the hash selected for the previous window if it
    is still a minimum, otherwise the rightmost minimum. Each distinct (hash, position) is
    recorded once. Guarantee threshold ``t = w + k - 1``: any token sequence of length >= t
    shared by two documents yields at least one common fingerprint (paper, §3). Expected
    density for random input is ``2/(w+1)`` (paper, Lemma 1).
"""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass

MERSENNE_61 = (1 << 61) - 1
DEFAULT_BASE = 1_000_003  # fixed odd base; any fixed value in [2, P-1] is valid


@dataclass(frozen=True)
class FingerprintConfig:
    """Versioned parameters. Changing any field produces a different ``config_version`` and
    therefore a separate index; fingerprints of different versions are never compared."""

    k: int = 5  # word k-gram length (noise threshold)
    w: int = 4  # winnowing window (in k-grams); guarantee threshold t = w + k - 1 = 8 words
    base: int = DEFAULT_BASE
    profile: str = "similarity_accent_folded"
    tokenizer: str = "simtok-1"
    algorithm: str = "rk61-robust-winnow-1"

    def __post_init__(self) -> None:
        if self.k < 1 or self.w < 1:
            raise ValueError("k and w must be >= 1")
        if not (2 <= self.base < MERSENNE_61):
            raise ValueError("base must be in [2, 2^61-1)")

    @property
    def guarantee_threshold(self) -> int:
        return self.w + self.k - 1

    @property
    def config_version(self) -> str:
        return f"{self.algorithm}:{self.tokenizer}:{self.profile}:k{self.k}:w{self.w}:b{self.base}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["guarantee_threshold"] = self.guarantee_threshold
        d["config_version"] = self.config_version
        return d


def kgram_hash(ids: list[int], base: int = DEFAULT_BASE) -> int:
    """Direct (non-rolling) polynomial hash of one k-gram; used to cross-check the rolling form."""
    h = 0
    for x in ids:
        h = (h * base + (x % MERSENNE_61)) % MERSENNE_61
    return h


def rolling_hashes(ids: list[int], k: int, base: int = DEFAULT_BASE) -> list[int]:
    """Hashes of every k-gram of ``ids`` (``len(ids) - k + 1`` values; empty if too short)."""
    n = len(ids)
    if k < 1:
        raise ValueError("k must be >= 1")
    if n < k:
        return []
    p = MERSENNE_61
    xs = [x % p for x in ids]
    top = pow(base, k - 1, p)
    h = 0
    for j in range(k):
        h = (h * base + xs[j]) % p
    out = [h]
    for i in range(1, n - k + 1):
        h = ((h - xs[i - 1] * top) * base + xs[i + k - 1]) % p
        out.append(h)
    return out


@dataclass(frozen=True, slots=True)
class Fingerprint:
    hash: int
    pos: int  # index of the k-gram (= index of its first token)


def winnow(hashes: list[int], w: int) -> list[Fingerprint]:
    """Robust winnowing. Deterministic; returns fingerprints in increasing position order.

    Short input (fewer than ``w`` hashes) is treated as a single window, so a document with at
    least ``k`` tokens always yields at least one fingerprint.
    """
    if w < 1:
        raise ValueError("w must be >= 1")
    n = len(hashes)
    if n == 0:
        return []
    if n <= w:
        m = min(hashes)
        pos = max(i for i, h in enumerate(hashes) if h == m)  # rightmost minimum
        return [Fingerprint(m, pos)]
    out: list[Fingerprint] = []
    # Monotonic deque of indices with STRICTLY increasing hash values: an arriving hash pops
    # every queued hash >= itself, so the front is the window minimum and, among equal minima,
    # the rightmost one.
    dq: deque[int] = deque()
    selected = -1
    for i in range(n):
        h = hashes[i]
        while dq and hashes[dq[-1]] >= h:
            dq.pop()
        dq.append(i)
        start = i - w + 1
        if start < 0:
            continue
        while dq[0] < start:
            dq.popleft()
        min_val = hashes[dq[0]]
        # robust tie-breaking: keep the previously selected position if it is still in the
        # window and still equal to the minimum
        if selected >= start and hashes[selected] == min_val:
            continue
        selected = dq[0]
        out.append(Fingerprint(min_val, selected))
    return out


def winnow_naive(hashes: list[int], w: int) -> list[Fingerprint]:
    """Reference O(n*w) implementation of robust winnowing used by the tests."""
    n = len(hashes)
    if n == 0:
        return []
    if n <= w:
        m = min(hashes)
        return [Fingerprint(m, max(i for i, h in enumerate(hashes) if h == m))]
    out: list[Fingerprint] = []
    selected = -1
    for start in range(0, n - w + 1):
        window = hashes[start:start + w]
        m = min(window)
        if selected >= start and hashes[selected] == m:
            continue
        selected = start + max(j for j, h in enumerate(window) if h == m)
        out.append(Fingerprint(m, selected))
    return out


def fingerprint_ids(ids: list[int], cfg: FingerprintConfig) -> tuple[list[int], list[Fingerprint]]:
    """Return (all k-gram hashes, winnowed fingerprints) for a token-id sequence."""
    hs = rolling_hashes(ids, cfg.k, cfg.base)
    return hs, winnow(hs, cfg.w)
