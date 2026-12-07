"""Report generation boundary (Phase 4). Nothing is implemented in Phase 1."""

from __future__ import annotations

from ag_contracts import EngineStatus, EngineStatusCode


def engine_status() -> EngineStatus:
    return EngineStatus("reporting", "REPORTING_NOT_IMPLEMENTED", EngineStatusCode.NOT_IMPLEMENTED, False,
                        "Interactive reports are planned for a later phase.")
