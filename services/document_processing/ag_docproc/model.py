"""Canonical document representation produced by extraction.

Layers (see docs/ARCHITECTURE.md):
  A. original file        -> stored untouched by the storage service
  B. raw extracted text   -> ``ExtractionResult.raw_text`` (never modified afterwards)
  C. structured blocks    -> ``ExtractionResult.blocks`` (spans into B)
  D. normalized text      -> derived on demand by ``ag_language.normalize`` with offset maps
  E. qualifying text      -> ``ag_docproc.qualifying`` decisions over C
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class DocumentFormat(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"
    RTF = "rtf"
    PASTE = "paste"  # pasted text; stored and extracted like UTF-8 TXT


class BlockType(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    TABLE_CELL = "table_cell"
    CAPTION = "caption"
    FOOTNOTE = "footnote"
    BIBLIOGRAPHY_ENTRY = "bibliography_entry"
    CODE_BLOCK = "code_block"
    MATH = "math"
    UNKNOWN = "unknown"


class ExtractionStatus(StrEnum):
    COMPLETE = "complete"  # all content extracted
    PARTIAL = "partial"  # some pages / parts could not be extracted (e.g. image-only, OCR unavailable)
    NO_TEXT = "no_text"  # nothing extractable


@dataclass
class ExtractionWarning:
    code: str
    message: str
    page: int | None = None
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class Block:
    block_type: BlockType
    text: str
    start: int = 0
    end: int = 0
    page_number: int | None = None  # 1-based; None when the format has no stable pages (DOCX/TXT/RTF)
    paragraph_index: int | None = None
    section_path: list[str] = field(default_factory=list)
    bbox: dict[str, float] | None = None
    extraction_method: str = "text_layer"  # "text_layer" | "ocr" | "plain_text" | "rtf" | "docx_xml"
    quality: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class PageInfo:
    page_number: int
    char_count: int
    has_images: bool
    status: str  # "text" | "image_only" | "empty" | "ocr" | "ocr_failed" | "garbled"
    width: float | None = None
    height: float | None = None


@dataclass
class ExtractionResult:
    format: DocumentFormat
    raw_text: str
    blocks: list[Block]
    status: ExtractionStatus
    page_count: int | None = None
    pages: list[PageInfo] = field(default_factory=list)
    warnings: list[ExtractionWarning] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    extractor: str = ""
    extractor_version: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["format"] = str(self.format)
        d["status"] = str(self.status)
        for b in d["blocks"]:
            b["block_type"] = str(b["block_type"])
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ExtractionResult:
        return cls(
            format=DocumentFormat(d["format"]),
            raw_text=d["raw_text"],
            blocks=[Block(**{**b, "block_type": BlockType(b["block_type"])}) for b in d["blocks"]],
            status=ExtractionStatus(d["status"]),
            page_count=d.get("page_count"),
            pages=[PageInfo(**p) for p in d.get("pages", [])],
            warnings=[ExtractionWarning(**w) for w in d.get("warnings", [])],
            metadata=d.get("metadata", {}),
            extractor=d.get("extractor", ""),
            extractor_version=d.get("extractor_version", ""),
        )


class TextAssembler:
    """Concatenate block texts into the raw text layer, assigning exact offsets.

    Blocks are separated by a blank line. Block text is stored verbatim, so
    ``raw_text[b.start:b.end] == b.text`` always holds.
    """

    SEPARATOR = "\n\n"

    def __init__(self) -> None:
        self._parts: list[str] = []
        self._pos = 0
        self.blocks: list[Block] = []

    def add(self, block: Block) -> Block | None:
        text = sanitize_extracted_text(block.text)
        if not text.strip():
            return None
        if self._parts:
            self._parts.append(self.SEPARATOR)
            self._pos += len(self.SEPARATOR)
        block.text = text
        block.start = self._pos
        block.end = self._pos + len(text)
        self._parts.append(text)
        self._pos = block.end
        self.blocks.append(block)
        return block

    @property
    def text(self) -> str:
        return "".join(self._parts)


def sanitize_extracted_text(text: str) -> str:
    """Offset-preserving cleanup required for storage: NUL and other C0 controls (except
    tab / LF / CR / FF) cannot be stored in PostgreSQL text columns and are replaced 1:1 with
    U+FFFD so offsets remain valid."""
    if not any(ord(c) < 32 and c not in "\t\n\r\f" for c in text):
        return text
    return "".join("�" if (ord(c) < 32 and c not in "\t\n\r\f") else c for c in text)
