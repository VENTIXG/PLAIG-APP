"""Qualifying-text service: which text is eligible for AI-writing analysis.

This is an application policy, informed by published product requirements (minimum ~300
words of long-form prose, maximum 30,000 words) — NOT a scientific limit. It is versioned
so that stored assessments can be reproduced. Similarity analysis never depends on it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum

import regex
from ag_language import count_words

from .model import Block, BlockType, ExtractionStatus
from .structure import BlockLanguage

POLICY_VERSION = "qualifying-v1"


class QualificationStatus(StrEnum):
    QUALIFIES = "QUALIFIES"
    INSUFFICIENT_QUALIFYING_TEXT = "INSUFFICIENT_QUALIFYING_TEXT"
    EXCEEDS_MAXIMUM_LENGTH = "EXCEEDS_MAXIMUM_LENGTH"
    UNSUPPORTED_LANGUAGE = "UNSUPPORTED_LANGUAGE"
    POOR_EXTRACTION_QUALITY = "POOR_EXTRACTION_QUALITY"


@dataclass(frozen=True)
class QualifyingPolicy:
    min_words: int = 300
    max_words: int = 30_000
    supported_languages: tuple[str, ...] = ("en", "el")
    min_list_item_words: int = 10
    min_table_cell_words: int = 15
    min_footnote_words: int = 25
    min_paragraph_words: int = 5
    max_artifact_share: float = 0.5
    min_ocr_confidence: float = 60.0
    min_words_for_language_exclusion: int = 20
    version: str = POLICY_VERSION


@dataclass
class SegmentDecision:
    block_index: int
    start: int
    end: int
    word_count: int
    qualifying: bool
    reason: str | None  # exclusion reason, None when qualifying


@dataclass
class QualificationResult:
    status: QualificationStatus
    eligible: bool
    qualifying_word_count: int
    total_word_count: int
    excluded_word_count: int
    primary_language: str
    policy: dict
    segments: list[SegmentDecision] = field(default_factory=list)
    exclusion_summary: dict[str, int] = field(default_factory=dict)  # reason -> words

    def to_dict(self) -> dict:
        d = asdict(self)
        d["status"] = str(self.status)
        return d


_TERMINAL = regex.compile(r"[.!?;…;]['\"”’»)]*\s*$")
_LETTER = regex.compile(r"\p{L}")


def _artifact(text: str) -> bool:
    non_space = [c for c in text if not c.isspace()]
    if not non_space:
        return True
    letters = len(_LETTER.findall(text))
    bad = sum(1 for c in non_space if c == "�" or 0xE000 <= ord(c) <= 0xF8FF) + 6 * text.count("(cid:")
    return letters / len(non_space) < 0.5 or bad / len(non_space) > 0.02


def _block_reason(b: Block, words: int, lang: BlockLanguage | None, policy: QualifyingPolicy) -> str | None:
    t = b.block_type
    if t == BlockType.BIBLIOGRAPHY_ENTRY:
        return "bibliography"
    if t == BlockType.CODE_BLOCK:
        return "source_code"
    if t == BlockType.MATH:
        return "mathematical_content"
    if t == BlockType.HEADING:
        return "heading"
    if t == BlockType.CAPTION:
        return "caption"
    has_terminal = bool(_TERMINAL.search(b.text))
    # structural reasons first: they describe the content better than a generic artifact label
    if t == BlockType.LIST_ITEM and (words < policy.min_list_item_words or not has_terminal):
        return "fragmented_list"
    if t == BlockType.TABLE_CELL and (words < policy.min_table_cell_words or not has_terminal):
        return "non_prose_table_content"
    if t == BlockType.FOOTNOTE and words < policy.min_footnote_words:
        return "footnote"
    if b.metadata.get("artifact"):
        return "extraction_artifact"
    if _artifact(b.text):
        return "extraction_artifact"
    ocr_conf = b.quality.get("ocr_confidence")
    if ocr_conf is not None and ocr_conf < policy.min_ocr_confidence:
        return "low_ocr_confidence"
    if t in (BlockType.PARAGRAPH, BlockType.UNKNOWN) and words < policy.min_paragraph_words and not has_terminal:
        return "short_fragment"
    if lang is not None and not lang.insufficient_text:
        if lang.language == "el-Latn":
            return "greeklish_not_supported"
        if lang.language not in policy.supported_languages:
            # "und" means undetermined, not "identified as another language": only exclude when
            # there is enough single-script evidence (e.g. a long French or Cyrillic paragraph).
            undetermined = lang.language == "und" and (
                lang.word_count < policy.min_words_for_language_exclusion or lang.script == "Mixed")
            if not undetermined:
                return "unsupported_language"
    return None


def assess_qualifying_text(
    blocks: list[Block],
    block_languages: list[BlockLanguage],
    primary_language: str,
    extraction_status: ExtractionStatus,
    policy: QualifyingPolicy | None = None,
) -> QualificationResult:
    policy = policy or QualifyingPolicy()
    segments: list[SegmentDecision] = []
    summary: dict[str, int] = {}
    total = qualifying = artifact_words = 0
    for i, b in enumerate(blocks):
        words = count_words(b.text)
        total += words
        reason = _block_reason(b, words, block_languages[i] if i < len(block_languages) else None, policy)
        if reason is None:
            qualifying += words
        else:
            summary[reason] = summary.get(reason, 0) + words
            if reason in ("extraction_artifact", "low_ocr_confidence"):
                artifact_words += words
        segments.append(SegmentDecision(i, b.start, b.end, words, reason is None, reason))

    if extraction_status == ExtractionStatus.NO_TEXT or (total and artifact_words / total > policy.max_artifact_share):
        status = QualificationStatus.POOR_EXTRACTION_QUALITY
    elif primary_language not in policy.supported_languages:
        status = QualificationStatus.UNSUPPORTED_LANGUAGE
    elif qualifying < policy.min_words:
        status = QualificationStatus.INSUFFICIENT_QUALIFYING_TEXT
    elif qualifying > policy.max_words:
        status = QualificationStatus.EXCEEDS_MAXIMUM_LENGTH
    else:
        status = QualificationStatus.QUALIFIES
    return QualificationResult(
        status=status,
        eligible=status == QualificationStatus.QUALIFIES,
        qualifying_word_count=qualifying,
        total_word_count=total,
        excluded_word_count=total - qualifying,
        primary_language=primary_language,
        policy=asdict(policy),
        segments=segments,
        exclusion_summary=summary,
    )
