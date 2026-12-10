"""Deterministic text features for the AI-writing classifier (``aifeat-1``).

The SAME function is used for training (``ml/pipeline``) and for inference in the application, so a
model is always applied to the features it was trained on. Pure Python, no third-party packages.

Features are hashed character and word n-grams:

* the text is normalized with the Phase 1 ``ai_inference`` profile (NFC, exotic spaces unified,
  invisible format characters removed), then case-folded, digits mapped to ``0``, and spacing
  around punctuation canonicalised. The last two steps remove formatting artefacts of particular
  corpora (e.g. ``it 's`` tokenisation in some human-written datasets) that a classifier could
  otherwise learn as a shortcut instead of linguistic characteristics;
* character n-grams (n = 3, 4, 5) over the canonical text, word unigrams and word bigrams;
* each n-gram is hashed with CRC-32 (deterministic across processes and machines; Python's
  randomized ``hash()`` is never used) into ``2**bits`` buckets; counts are sub-linearly scaled
  (1 + ln count) and the vector is L2-normalised.

What the features are NOT: they do not identify an author or a specific model. They capture
surface statistics of character and word sequences, which also differ between genres, topics and
writing conventions — see docs/AI_DETECTION_EVALUATION.md for what this means for validity.
"""

from __future__ import annotations

import math
import re
import zlib
from collections import Counter
from dataclasses import dataclass

from ag_language import AI_INFERENCE, normalize

FEATURES_VERSION = "aifeat-1"

_SPACE_BEFORE_PUNCT = re.compile(r"\s+([.,;:!?%)\]}»”’'·;])")
_SPACE_AFTER_OPEN = re.compile(r"([(\[{«“‘])\s+")
_DIGITS = re.compile(r"\d")
_WS = re.compile(r"\s+")
_WORD = re.compile(r"\w+|[^\w\s]", re.UNICODE)


@dataclass(frozen=True)
class FeatureConfig:
    bits: int = 19
    char_ns: tuple[int, ...] = (3, 4, 5)
    word_ns: tuple[int, ...] = (1, 2)
    version: str = FEATURES_VERSION

    @property
    def dim(self) -> int:
        return 1 << self.bits

    def to_dict(self) -> dict:
        return {"bits": self.bits, "char_ns": list(self.char_ns), "word_ns": list(self.word_ns),
                "version": self.version}

    @classmethod
    def from_dict(cls, d: dict) -> FeatureConfig:
        if d.get("version") != FEATURES_VERSION:
            raise ValueError(f"unsupported feature version {d.get('version')!r}")
        return cls(bits=int(d["bits"]), char_ns=tuple(d["char_ns"]), word_ns=tuple(d["word_ns"]))


def canonical_text(text: str) -> str:
    """Canonical form used for feature extraction (never stored, never shown)."""
    t = normalize(text, AI_INFERENCE).text.casefold()
    t = _DIGITS.sub("0", t)
    t = _WS.sub(" ", t)
    t = _SPACE_BEFORE_PUNCT.sub(r"\1", t)
    t = _SPACE_AFTER_OPEN.sub(r"\1", t)
    return t.strip()


def extract(text: str, config: FeatureConfig = FeatureConfig()) -> dict[int, float]:
    """Sparse, L2-normalised feature vector {bucket: value}. Empty text → {}."""
    t = canonical_text(text)
    if not t:
        return {}
    mask = config.dim - 1
    counts: Counter[int] = Counter()
    padded = f" {t} "
    for n in config.char_ns:
        seed = zlib.crc32(f"c{n}:".encode())
        for i in range(len(padded) - n + 1):
            counts[zlib.crc32(padded[i:i + n].encode("utf-8"), seed) & mask] += 1
    words = _WORD.findall(t)
    for n in config.word_ns:
        seed = zlib.crc32(f"w{n}:".encode())
        for i in range(len(words) - n + 1):
            counts[zlib.crc32("\x1f".join(words[i:i + n]).encode("utf-8"), seed) & mask] += 1
    vec = {k: 1.0 + math.log(c) for k, c in counts.items()}
    norm = math.sqrt(sum(v * v for v in vec.values()))
    return {k: v / norm for k, v in vec.items()} if norm else {}
