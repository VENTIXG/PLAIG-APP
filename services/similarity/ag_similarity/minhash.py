"""Deterministic MinHash signatures and LSH banding — a CANDIDATE RETRIEVAL method only.

For a set of shingle hashes S, MinHash uses ``num_perm`` hash functions
``h_i(x) = (a_i * x + b_i) mod P`` (P = 2^61 - 1) and keeps ``min_{x in S} h_i(x)``. The fraction
of equal signature components is an unbiased estimate of the Jaccard similarity of two
shingle SETS (Broder 1997). LSH splits the signature into ``bands`` of ``rows`` rows; two sets
become candidates if any band is identical, which happens with probability
``1 - (1 - J^rows)^bands``; the S-curve threshold is approximately ``(1/bands)^(1/rows)``.

What this is NOT: a Jaccard estimate over shingle sets says nothing about which words were
copied, ignores order and repetition, and is never converted into a "percentage of copied
words". It is used to find near-duplicate sources and whole-document candidates; reported
matches always come from verified token alignment.

Coefficients are derived from BLAKE2b of a versioned seed string, so signatures are identical
across processes and machines.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .fingerprint import MERSENNE_61


@dataclass(frozen=True)
class MinHashConfig:
    num_perm: int = 128
    bands: int = 32
    seed: str = "ag-minhash-1"

    def __post_init__(self) -> None:
        if self.num_perm < 1 or self.bands < 1 or self.num_perm % self.bands:
            raise ValueError("num_perm must be a positive multiple of bands")

    @property
    def rows(self) -> int:
        return self.num_perm // self.bands

    @property
    def threshold(self) -> float:
        return (1.0 / self.bands) ** (1.0 / self.rows)

    @property
    def version(self) -> str:
        return f"minhash-1:{self.seed}:p{self.num_perm}:b{self.bands}"


def _coeffs(cfg: MinHashConfig) -> list[tuple[int, int]]:
    out = []
    for i in range(cfg.num_perm):
        d = hashlib.blake2b(f"{cfg.seed}:{i}".encode(), digest_size=16).digest()
        a = int.from_bytes(d[:8], "big") % (MERSENNE_61 - 1) + 1
        b = int.from_bytes(d[8:], "big") % MERSENNE_61
        out.append((a, b))
    return out


_COEFF_CACHE: dict[MinHashConfig, list[tuple[int, int]]] = {}


def signature(shingles: set[int] | list[int], cfg: MinHashConfig = MinHashConfig()) -> list[int] | None:
    """MinHash signature, or None for an empty set (no meaningful signature exists)."""
    items = {x % MERSENNE_61 for x in shingles}
    if not items:
        return None
    coeffs = _COEFF_CACHE.get(cfg)
    if coeffs is None:
        coeffs = _COEFF_CACHE[cfg] = _coeffs(cfg)
    p = MERSENNE_61
    return [min((a * x + b) % p for x in items) for a, b in coeffs]


def estimate_jaccard(sig_a: list[int], sig_b: list[int]) -> float:
    if len(sig_a) != len(sig_b) or not sig_a:
        raise ValueError("signatures must be non-empty and of equal length")
    return sum(1 for x, y in zip(sig_a, sig_b, strict=True) if x == y) / len(sig_a)


def exact_jaccard(a: set[int], b: set[int]) -> float:
    if not a and not b:
        raise ValueError("Jaccard similarity of two empty sets is undefined")
    return len(a & b) / len(a | b)


def band_keys(sig: list[int], cfg: MinHashConfig = MinHashConfig()) -> list[int]:
    """One signed-64-bit bucket key per band (band index is mixed in)."""
    keys = []
    r = cfg.rows
    for band in range(cfg.bands):
        chunk = sig[band * r:(band + 1) * r]
        h = hashlib.blake2b(f"{band}:".encode() + b",".join(str(x).encode() for x in chunk), digest_size=8)
        keys.append(int.from_bytes(h.digest(), "big", signed=True))
    return keys


def candidate_probability(jaccard: float, cfg: MinHashConfig = MinHashConfig()) -> float:
    return 1.0 - (1.0 - jaccard ** cfg.rows) ** cfg.bands
