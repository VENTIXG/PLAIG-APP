"""Similarity / plagiarism matching engine boundary (Phase 2)."""

from __future__ import annotations

from ag_contracts import EngineStatus, EngineStatusCode

ENGINE = "similarity"


def engine_status() -> EngineStatus:
    return EngineStatus(ENGINE, "SIMILARITY_ENGINE_NOT_IMPLEMENTED", EngineStatusCode.NOT_IMPLEMENTED, False,
                        "Similarity matching is not implemented in this build; no similarity scores are produced.")


def translated_engine_status() -> EngineStatus:
    return EngineStatus("translated_similarity", "TRANSLATED_MATCHING_NOT_IMPLEMENTED",
                        EngineStatusCode.NOT_IMPLEMENTED, False,
                        "Cross-language (translated) matching is not implemented in this build.")
