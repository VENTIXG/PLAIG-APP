"""Greek / English language-processing foundation (no ML models, CPU only)."""

from .langid import LanguageProfile, LanguageResult, identify_language, profile_language
from .normalization import (
    AI_INFERENCE,
    ORIGINAL_DISPLAY,
    PROFILES,
    SIMILARITY,
    SIMILARITY_ACCENT_FOLDED,
    NormalizationProfile,
    NormalizedText,
    normalize,
)
from .segmentation import SentenceSpan, segment_sentences
from .tokenize import Token, count_words, iter_words, tokenize

SUPPORTED_TOKENIZATION_LANGUAGES = ("el", "en")

__all__ = [
    "AI_INFERENCE",
    "ORIGINAL_DISPLAY",
    "PROFILES",
    "SIMILARITY",
    "SIMILARITY_ACCENT_FOLDED",
    "SUPPORTED_TOKENIZATION_LANGUAGES",
    "LanguageProfile",
    "LanguageResult",
    "NormalizationProfile",
    "NormalizedText",
    "SentenceSpan",
    "Token",
    "count_words",
    "identify_language",
    "iter_words",
    "normalize",
    "profile_language",
    "segment_sentences",
    "tokenize",
]
