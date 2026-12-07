"""Document integrity inspection boundary (later phase).

Phase 1 extraction already RECORDS raw signals (hidden-text spans, white-text spans, tracked
changes, unmapped glyphs, macros present) in block/version metadata. No judgement is made.
"""

from __future__ import annotations

from ag_contracts import EngineStatus, EngineStatusCode

ENGINE = "integrity"


def engine_status() -> EngineStatus:
    return EngineStatus(ENGINE, "INTEGRITY_INSPECTION_NOT_IMPLEMENTED", EngineStatusCode.NOT_IMPLEMENTED, False,
                        "Integrity flag analysis is not implemented; extraction records raw signals only.")
