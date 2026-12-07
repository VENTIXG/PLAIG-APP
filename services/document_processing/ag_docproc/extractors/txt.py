"""Plain-text extraction with encoding detection. The decoded text IS the raw text layer:
blocks are spans of it (no re-assembly), so original line endings are preserved."""

from __future__ import annotations

import codecs

import regex
from charset_normalizer import from_bytes

from ..errors import EncodingError, ResourceLimitError
from ..model import (
    Block,
    BlockType,
    DocumentFormat,
    ExtractionResult,
    ExtractionStatus,
    ExtractionWarning,
    sanitize_extracted_text,
)
from .base import ExtractionOptions

_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)
# candidate legacy encodings commonly met for Greek / Western European text
_CANDIDATES = ["cp1253", "iso8859_7", "cp1252", "iso8859_1", "mac_greek", "cp737", "iso8859_15"]
_PARA_SPLIT = regex.compile(r"(?:\r?\n|\r)[ \t]*(?:\r?\n|\r)+")
_MD_HEADING = regex.compile(r"^\s{0,3}#{1,6}\s+\S")


def decode_text(data: bytes) -> tuple[str, str, float, list[ExtractionWarning]]:
    """Return ``(text, encoding, confidence, warnings)``."""
    for bom, enc in _BOMS:
        if data.startswith(bom):
            try:
                return data[len(bom):].decode(enc), enc + "-bom", 1.0, []
            except UnicodeDecodeError as exc:
                raise EncodingError(f"invalid {enc} content after byte-order mark") from exc
    try:
        return data.decode("utf-8"), "utf-8", 1.0, []
    except UnicodeDecodeError:
        pass
    result = from_bytes(data, cp_isolation=_CANDIDATES).best()
    if result is None:
        raise EncodingError("could not determine the text encoding")
    text = str(result)
    enc = result.encoding
    # charset-normalizer reports "chaos" (0 = clean); convert to a coarse confidence
    confidence = round(max(0.0, 1.0 - float(result.chaos)), 3)
    warn = ExtractionWarning(
        "ENCODING_GUESSED",
        f"text was not valid UTF-8; decoded as {enc} (statistical detection)",
        detail={"encoding": enc, "confidence": confidence},
    )
    return text, enc, confidence, [warn]


class TxtExtractor:
    name = "txt"
    version = "1"
    formats = (DocumentFormat.TXT, DocumentFormat.PASTE)

    def extract(self, path: str, options: ExtractionOptions) -> ExtractionResult:
        with open(path, "rb") as fh:
            data = fh.read(options.max_text_chars * 4 + 4)
        text, enc, conf, warnings = decode_text(data)
        if len(text) > options.max_text_chars:
            raise ResourceLimitError("text exceeds the maximum supported length")
        text = sanitize_extracted_text(text)
        blocks = split_plain_text_blocks(text)
        status = ExtractionStatus.COMPLETE if blocks else ExtractionStatus.NO_TEXT
        return ExtractionResult(
            format=DocumentFormat.TXT,
            raw_text=text,
            blocks=blocks,
            status=status,
            warnings=warnings,
            metadata={"encoding": enc, "encoding_confidence": conf},
            extractor=self.name,
            extractor_version=self.version,
        )


def split_plain_text_blocks(text: str) -> list[Block]:
    blocks: list[Block] = []
    pos = 0
    para = 0
    pieces = [(m.start(), m.end()) for m in _PARA_SPLIT.finditer(text)] + [(len(text), len(text))]
    for sep_start, sep_end in pieces:
        s, e = pos, sep_start
        pos = sep_end
        while s < e and text[s].isspace():
            s += 1
        while e > s and text[e - 1].isspace():
            e -= 1
        if e <= s:
            continue
        chunk = text[s:e]
        btype = BlockType.HEADING if _MD_HEADING.match(chunk) and "\n" not in chunk else BlockType.PARAGRAPH
        blocks.append(Block(btype, chunk, s, e, paragraph_index=para, extraction_method="plain_text"))
        para += 1
    return blocks
