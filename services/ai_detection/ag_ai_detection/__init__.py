"""AI-writing detection engine boundary (Phase 3 will provide models).

Availability is derived ONLY from validated entries in the model registry. With no validated
model for a language the engine reports MODEL_UNAVAILABLE; it never emits a score.
"""

from __future__ import annotations

from collections.abc import Iterable

from ag_contracts import EngineStatus, EngineStatusCode

ENGINE = "ai_writing"
TASK = "ai_writing_detection"


def engine_status(models: Iterable[dict], languages: Iterable[str] = ("en", "el")) -> EngineStatus:
    models = list(models)
    validated = [m for m in models if m.get("status") == "validated"]
    wanted = list(languages)
    covered = sorted({lang for m in validated for lang in m.get("languages", []) if lang in wanted})
    if not validated:
        return EngineStatus(ENGINE, "AI_MODEL_UNAVAILABLE", EngineStatusCode.MODEL_UNAVAILABLE, False,
                            "No validated AI-writing detection model is registered. No AI-writing results are "
                            "produced.", models=models)
    missing = [lang for lang in wanted if lang not in covered]
    # A validated model existing does not mean inference is implemented in this build.
    return EngineStatus(ENGINE, "AI_MODEL_UNAVAILABLE", EngineStatusCode.MODEL_UNAVAILABLE, False,
                        "Validated model(s) are registered but no inference runtime is implemented in this build"
                        + (f"; languages without a validated model: {', '.join(missing)}" if missing else ""),
                        models=models)
