"""Heuristic refinement of extracted block types.

Extractors assign structural types they can observe (headings, list items, table cells,
footnotes ...). This module adds content-based types that matter for downstream analysis:
bibliography entries, source code and mathematical content. Heuristics are deliberately
conservative and every reclassification is recorded in ``block.metadata["classified_by"]``.
"""

from __future__ import annotations

import unicodedata

import regex

from .model import Block, BlockType

BIBLIOGRAPHY_TITLES = {
    "references", "reference list", "bibliography", "works cited", "literature cited", "sources", "literature",
    "cited works", "βιβλιογραφία", "βιβλιογραφια", "αναφορές", "αναφορες", "βιβλιογραφικές αναφορές",
    "βιβλιογραφικες αναφορες", "πηγές", "πηγες", "παραπομπές", "παραπομπες", "ξενόγλωσση βιβλιογραφία",
    "ελληνική βιβλιογραφία",
}
_TITLE_CLEAN = regex.compile(r"^[\s\d.ivxIVX)]*|[\s:.]*$")
_CODE_KEYWORDS = regex.compile(
    r"\b(def|return|import|from|class|function|var|let|const|public|private|static|void|int|printf|"
    r"#include|elif|lambda|console\.log|System\.out)\b"
)
_CODE_CHARS = set("{}();=<>[]#$&|\\")
_MATH_CHARS = set("=+−-×÷±∓∑∏∫∮√∞≈≠≤≥∂∇∈∉⊂⊆∪∩∧∨¬∀∃^_/*|·")
_CITATION_ENTRY = regex.compile(
    r"(\(\d{4}[a-z]?\)|\b(19|20)\d{2}[a-z]?\b).{0,200}|(doi:|https?://|ISBN|pp\.|σσ\.|σελ\.)", regex.IGNORECASE
)


def _title_key(text: str) -> str:
    t = unicodedata.normalize("NFC", text.strip().split("\n")[0]).casefold()
    return _TITLE_CLEAN.sub("", t).strip()


def is_bibliography_title(text: str) -> bool:
    if len(text) > 80:
        return False
    return _title_key(text) in {unicodedata.normalize("NFC", t).casefold() for t in BIBLIOGRAPHY_TITLES}


def looks_like_code(text: str) -> bool:
    stripped = [ln for ln in text.splitlines() if ln.strip()]
    if not stripped:
        return False
    non_space = [c for c in text if not c.isspace()]
    code_ratio = sum(1 for c in non_space if c in _CODE_CHARS) / max(1, len(non_space))
    keyword_hits = len(_CODE_KEYWORDS.findall(text))
    line_end_syntax = sum(1 for ln in stripped if ln.rstrip().endswith((";", "{", "}", ":", ")")))
    indented = sum(1 for ln in stripped if ln.startswith(("    ", "\t")))
    score = 0
    score += code_ratio >= 0.08
    score += keyword_hits >= 2
    score += line_end_syntax / len(stripped) >= 0.5 and len(stripped) >= 2
    score += indented / len(stripped) >= 0.3 and len(stripped) >= 2
    return score >= 2


def looks_like_math(text: str) -> bool:
    non_space = [c for c in text if not c.isspace()]
    if len(non_space) < 3:
        return False
    math = sum(1 for c in non_space if c in _MATH_CHARS or unicodedata.category(c) == "Sm")
    digits = sum(1 for c in non_space if c.isdigit())
    letters = sum(1 for c in non_space if c.isalpha())
    words = regex.findall(r"\p{L}{3,}", text)
    return math / len(non_space) >= 0.15 and (math + digits) >= letters * 0.6 and len(words) <= 6


def refine_blocks(blocks: list[Block]) -> list[Block]:
    in_bibliography = False
    bib_level: int | None = None
    for b in blocks:
        if b.block_type == BlockType.HEADING:
            level = b.metadata.get("heading_level") or 1
            if is_bibliography_title(b.text):
                in_bibliography = True
                bib_level = level
                b.metadata["bibliography_heading"] = True
                continue
            if in_bibliography and (bib_level is None or level <= bib_level):
                in_bibliography = False
            continue
        # PDFs/TXT often have a plain short paragraph acting as the "References" heading
        if b.block_type in (BlockType.PARAGRAPH, BlockType.UNKNOWN) and is_bibliography_title(b.text):
            b.block_type = BlockType.HEADING
            b.metadata.update({"bibliography_heading": True, "classified_by": "bibliography_title"})
            in_bibliography = True
            bib_level = None
            continue
        if b.block_type in (BlockType.FOOTNOTE, BlockType.TABLE_CELL, BlockType.CAPTION):
            continue
        if in_bibliography and b.block_type in (BlockType.PARAGRAPH, BlockType.LIST_ITEM, BlockType.UNKNOWN):
            b.block_type = BlockType.BIBLIOGRAPHY_ENTRY
            b.metadata["classified_by"] = "bibliography_section"
            continue
        if b.block_type in (BlockType.PARAGRAPH, BlockType.UNKNOWN):
            if b.metadata.get("monospace") or looks_like_code(b.text):
                b.block_type = BlockType.CODE_BLOCK
                b.metadata["classified_by"] = "code_heuristic"
            elif looks_like_math(b.text):
                b.block_type = BlockType.MATH
                b.metadata["classified_by"] = "math_heuristic"
    return blocks
