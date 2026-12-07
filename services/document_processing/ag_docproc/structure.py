"""Sentence segmentation and language profiling over extracted blocks (layer C -> sentences)."""

from __future__ import annotations

from dataclasses import dataclass

from ag_language import count_words, identify_language, profile_language, segment_sentences

from .model import Block, BlockType


@dataclass
class SentenceRecord:
    block_index: int
    seq: int
    start: int  # offsets into the raw text layer
    end: int
    word_count: int
    language: str
    language_confidence: float


@dataclass
class BlockLanguage:
    language: str
    confidence: float
    insufficient_text: bool
    word_count: int
    script: str = ""


_SEGMENTABLE = {
    BlockType.PARAGRAPH, BlockType.LIST_ITEM, BlockType.TABLE_CELL, BlockType.CAPTION, BlockType.FOOTNOTE,
    BlockType.BIBLIOGRAPHY_ENTRY, BlockType.HEADING, BlockType.UNKNOWN,
}


def analyze_blocks(raw_text: str, blocks: list[Block]):
    """Return ``(language_profile, block_languages, sentences)``."""
    prose = "\n\n".join(b.text for b in blocks if b.block_type not in (BlockType.CODE_BLOCK, BlockType.MATH))
    doc_profile = profile_language(prose)
    block_langs: list[BlockLanguage] = []
    sentences: list[SentenceRecord] = []
    seq = 0
    for i, b in enumerate(blocks):
        if raw_text[b.start:b.end] != b.text:
            raise ValueError(f"block {i} offsets do not index the raw text layer")
        res = identify_language(b.text)
        lang = res.language if not res.insufficient_text else doc_profile.primary_language
        conf = res.confidence if not res.insufficient_text else 0.0
        block_langs.append(BlockLanguage(lang, conf, res.insufficient_text, count_words(b.text), res.script))
        if b.block_type not in _SEGMENTABLE:
            continue
        for s in segment_sentences(b.text, base_offset=b.start):
            sres = identify_language(s.text)
            s_lang = sres.language if not sres.insufficient_text else lang
            sentences.append(SentenceRecord(i, seq, s.start, s.end, count_words(s.text), s_lang,
                                            sres.confidence if not sres.insufficient_text else 0.0))
            seq += 1
    return doc_profile, block_langs, sentences
