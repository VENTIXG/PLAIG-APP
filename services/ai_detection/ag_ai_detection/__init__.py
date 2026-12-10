"""AI-writing detection engine (Phase 3).

Availability is derived ONLY from validated entries in the model registry. A registry entry is
``validated`` only after its held-out evaluation met the pre-registered criteria for the
languages it lists (ml/evaluation/criteria-aidetect-1.json). With no validated model the engine
reports MODEL_UNAVAILABLE and never emits a score; a language without a validated model yields
the per-document status ``insufficient_data`` (in-scope language) or ``unsupported_language``.
"""

from __future__ import annotations

from collections.abc import Iterable

from ag_contracts import EngineStatus, EngineStatusCode

from .engine import ENGINE_VERSION, IN_SCOPE_LANGUAGES

ENGINE = "ai_writing"
TASK = "ai_writing_detection"

__all__ = ["ENGINE", "ENGINE_VERSION", "IN_SCOPE_LANGUAGES", "TASK", "engine_status", "validated_languages"]


def validated_languages(models: Iterable[dict]) -> list[str]:
    return sorted({lang for m in models if m.get("status") == "validated" for lang in m.get("languages", [])})


def engine_status(models: Iterable[dict], languages: Iterable[str] = IN_SCOPE_LANGUAGES) -> EngineStatus:
    models = list(models)
    wanted = list(languages)
    covered = [lang for lang in wanted if lang in validated_languages(models)]
    if not covered:
        return EngineStatus(ENGINE, "AI_MODEL_UNAVAILABLE", EngineStatusCode.MODEL_UNAVAILABLE, False,
                            "No validated AI-writing detection model is registered. No AI-writing results are "
                            "produced.", engine_version=ENGINE_VERSION, models=models)
    missing = [lang for lang in wanted if lang not in covered]
    reason = (f"Validated model for: {', '.join(covered)}. Results are probabilistic indications for human "
              "review, never a determination of authorship")
    if missing:
        reason += (f"; no validated model for: {', '.join(missing)} (insufficient evaluation data) — text in "
                   "these languages is reported as insufficient_data, without a score")
    return EngineStatus(ENGINE, "AI_WRITING_AVAILABLE", EngineStatusCode.AVAILABLE, True, reason + ".",
                        engine_version=ENGINE_VERSION, models=models)
