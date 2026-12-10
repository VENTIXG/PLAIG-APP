"""Document integrity inspection (Phase 2): observable signals with evidence, no judgement."""

from __future__ import annotations

from ag_contracts import EngineStatus, EngineStatusCode

from .inspector import INSPECTOR_VERSION, BlockInfo, Flag, confusables_version, inspect, inspect_blocks, inspect_text

ENGINE = "integrity"


def engine_status() -> EngineStatus:
    return EngineStatus(ENGINE, "INTEGRITY_INSPECTION_AVAILABLE", EngineStatusCode.AVAILABLE, True,
                        "Character-level checks (zero-width, bidi, unusual whitespace, replacement characters, "
                        "UTS #39 confusables, mixed scripts) and DOCX formatting checks (hidden, white, tiny text). "
                        "PDF rendering comparison is not implemented. Flags are observations, not findings.",
                        engine_version=INSPECTOR_VERSION)


__all__ = ["INSPECTOR_VERSION", "BlockInfo", "Flag", "confusables_version", "engine_status", "inspect",
           "inspect_blocks", "inspect_text"]
