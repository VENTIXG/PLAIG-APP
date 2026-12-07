"""Cross-service contracts shared by the API, worker and analysis engines.

Result schemas for engines that do not exist yet are defined here so later phases have a
fixed target. NOTHING in Phase 1 instantiates a result object: unavailable engines return
an ``EngineStatus`` with ``available=False`` and an explicit code, never a placeholder score.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class EngineStatusCode(StrEnum):
    AVAILABLE = "AVAILABLE"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"


@dataclass(frozen=True)
class EngineStatus:
    engine: str
    code: str  # capability code, e.g. "AI_MODEL_UNAVAILABLE"
    status: EngineStatusCode
    available: bool
    reason: str
    engine_version: str | None = None
    models: list[dict] = field(default_factory=list)


# ----------------------------------------------------------------------------- future contracts
# These describe what later phases must return. They intentionally carry no defaults for scores.


@dataclass(frozen=True)
class TextSpan:
    start: int  # offset into the raw extracted text (layer B)
    end: int


@dataclass(frozen=True)
class AiWritingSegmentResult:
    span: TextSpan
    label: str  # e.g. "ai_generated" | "ai_paraphrased" | "not_flagged" — taxonomy fixed in Phase 3
    score: float  # model output for this segment; calibration documented per model version


@dataclass(frozen=True)
class AiWritingResult:
    model_name: str
    model_version: str
    language: str
    qualifying_word_count: int
    flagged_word_count: int
    segments: list[AiWritingSegmentResult]


@dataclass(frozen=True)
class SimilarityMatch:
    span: TextSpan
    source_id: str
    source_span: TextSpan
    match_type: str  # "exact" | "near_exact" | "paraphrase" | "translated"


@dataclass(frozen=True)
class SimilarityResult:
    engine_version: str
    matched_word_count: int
    total_word_count: int
    matches: list[SimilarityMatch]
