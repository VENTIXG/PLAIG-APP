"""Similarity / plagiarism matching engine (Phase 2).

Pure algorithms (no database, no web framework): similarity tokenization with original offsets,
Rabin–Karp rolling hashes, robust winnowing, verified exact matching, Smith–Waterman approximate
matching, interval unions, MinHash/LSH candidate retrieval, citation/quotation recognition and
the scoring policy. Persistence, authorization and the indexed corpus live in ``ag_core``.
"""

from __future__ import annotations

from ag_contracts import EngineStatus, EngineStatusCode

from .engine import ENGINE_VERSION, EngineParams, RawMatch, compare_tokens
from .fingerprint import FingerprintConfig, rolling_hashes, winnow
from .providers import semantic_status, translation_status
from .scoring import ExclusionConfig, MatchEvidence, compute_report
from .tokens import SimToken, similarity_tokens

ENGINE = "similarity"


def engine_status() -> EngineStatus:
    return EngineStatus(ENGINE, "SIMILARITY_ENGINE_AVAILABLE", EngineStatusCode.AVAILABLE, True,
                        "Verified exact and approximate matching against sources indexed in this installation's "
                        "authorized repositories. Coverage is limited to those indexed sources; there is no "
                        "internet or publisher-corpus coverage unless such sources were indexed.",
                        engine_version=ENGINE_VERSION)


def translated_engine_status() -> EngineStatus:
    st = translation_status()
    return EngineStatus("translated_similarity", st.code, EngineStatusCode.MODEL_UNAVAILABLE, False, st.reason)


def semantic_engine_status() -> EngineStatus:
    st = semantic_status()
    return EngineStatus("semantic_similarity", st.code, EngineStatusCode.MODEL_UNAVAILABLE, False, st.reason)


__all__ = [
    "ENGINE_VERSION",
    "EngineParams",
    "ExclusionConfig",
    "FingerprintConfig",
    "MatchEvidence",
    "RawMatch",
    "SimToken",
    "compare_tokens",
    "compute_report",
    "engine_status",
    "rolling_hashes",
    "semantic_engine_status",
    "similarity_tokens",
    "translated_engine_status",
    "winnow",
]
