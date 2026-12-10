"""Similarity tokenization: normalized word tokens that keep their ORIGINAL (layer-B) offsets.

The comparison text is produced with a versioned normalization profile from ``ag_language``
(default ``similarity_accent_folded``: NFKC, case folding, accent stripping, whitespace
collapsing, removal of invisible format characters). Words are found in the normalized text
and every token records the half-open span of the original characters it came from, so

    original[token.start:token.end]

is always the exact source passage of that token. Punctuation is not part of the token
stream, so changes in punctuation (including Greek ``;`` question marks and ``·`` ano teleia)
do not break matches.

Stable token identifiers are 64-bit BLAKE2b digests of the normalized token text. Python's
built-in ``hash()`` is randomized per process and is NEVER used.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from ag_language import normalize
from ag_language.tokenize import iter_words

DEFAULT_PROFILE = "similarity_accent_folded"
TOKENIZER_VERSION = "simtok-1"


@dataclass(frozen=True, slots=True)
class SimToken:
    norm: str  # normalized token text (comparison key)
    start: int  # original (layer B) offset, inclusive
    end: int  # original offset, exclusive


def token_id(norm: str) -> int:
    """Deterministic, process-independent 64-bit identifier (unsigned) of a normalized token."""
    return int.from_bytes(hashlib.blake2b(norm.encode("utf-8"), digest_size=8, person=b"ag-tok-1").digest(), "big")


def similarity_tokens(text: str, profile: str = DEFAULT_PROFILE) -> list[SimToken]:
    """Tokenize ``text`` for matching. Offsets refer to ``text`` itself (layer B)."""
    nt = normalize(text, profile)
    out: list[SimToken] = []
    for s, e, word in iter_words(nt.text):
        os_, oe = nt.to_original(s, e)
        out.append(SimToken(word, os_, oe))
    return out


def token_ids(tokens: list[SimToken]) -> list[int]:
    return [token_id(t.norm) for t in tokens]


@dataclass(frozen=True, slots=True)
class CharShingle:
    hash: int
    start: int  # original offsets of the shingle
    end: int


def char_shingles(text: str, k: int, profile: str = DEFAULT_PROFILE) -> list[CharShingle]:
    """Character k-grams over the normalized text with whitespace collapsed to single spaces.

    Used for short texts (below the word k-gram length) and for languages without reliable
    word boundaries. Hashes are deterministic BLAKE2b-64 digests of the normalized k-gram.
    """
    if k < 1:
        raise ValueError("k must be >= 1")
    nt = normalize(text, profile)
    t = nt.text
    out: list[CharShingle] = []
    for i in range(0, max(0, len(t) - k + 1)):
        gram = t[i:i + k]
        if gram.strip() == "":
            continue
        h = int.from_bytes(hashlib.blake2b(gram.encode("utf-8"), digest_size=8, person=b"ag-chr-1").digest(), "big")
        s, e = nt.to_original(i, i + k)
        out.append(CharShingle(h, s, e))
    return out
