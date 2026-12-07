"""Safe RTF text extraction.

A small, purpose-built tokenizer: it never interprets embedded objects, pictures, field
instructions or macros. Supported:

* ``\\uN`` Unicode escapes with ``\\ucN`` fallback skipping
* ``\\'hh`` byte escapes decoded with the active code page (``\\ansicpgN`` or the current
  font's ``\\fcharsetN``; e.g. 161 -> cp1253 for Greek)
* paragraphs (``\\par``), line breaks (``\\line``), tabs, table cells (``\\cell``/``\\row``)
* heading detection via stylesheet names ("heading N") or ``\\outlinelevelN``
* footnotes (``\\footnote``) captured as separate footnote blocks
"""

from __future__ import annotations

import codecs

import regex

from ..errors import MalformedDocumentError, ResourceLimitError
from ..model import (
    Block,
    BlockType,
    DocumentFormat,
    ExtractionResult,
    ExtractionStatus,
    ExtractionWarning,
    TextAssembler,
)
from .base import ExtractionOptions

_TOKEN = regex.compile(
    rb"\\([a-zA-Z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|([\r\n]+)|([^\\{}\r\n]+)",
    regex.DOTALL,
)
_SKIP_DESTINATIONS = {
    b"fonttbl", b"colortbl", b"stylesheet", b"info", b"pict", b"object", b"objdata", b"header", b"footer",
    b"headerl", b"headerr", b"headerf", b"footerl", b"footerr", b"footerf", b"fldinst", b"themedata",
    b"colorschememapping", b"datastore", b"latentstyles", b"listtable", b"listoverridetable", b"rsidtbl",
    b"generator", b"xmlnstbl", b"mmathPr", b"filetbl", b"revtbl", b"bkmkstart", b"bkmkend", b"pgdsctbl",
    b"listtext", b"pntext", b"pntxta", b"pntxtb", b"protusertbl", b"wgrffmtfilter", b"xmlopen", b"xmlclose",
    b"nonshppict", b"blipuid", b"panose", b"falt", b"atnauthor", b"annotation", b"atnid",
}
_CHARSET_CODEPAGE = {0: "cp1252", 1: "cp1252", 161: "cp1253", 162: "cp1254", 204: "cp1251", 238: "cp1250",
                     186: "cp1257", 177: "cp1255", 178: "cp1256", 163: "cp1258", 222: "cp874"}
MAX_GROUP_DEPTH = 512


class _State:
    __slots__ = ("skip", "uc", "font", "dest")

    def __init__(self, skip=False, uc=1, font=None, dest="body"):
        self.skip = skip
        self.uc = uc
        self.font = font
        self.dest = dest

    def copy(self) -> _State:
        return _State(self.skip, self.uc, self.font, self.dest)


class RtfExtractor:
    name = "rtf"
    version = "1"
    formats = (DocumentFormat.RTF,)

    def extract(self, path: str, options: ExtractionOptions) -> ExtractionResult:
        with open(path, "rb") as fh:
            data = fh.read()
        if not data.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"{\\rtf"):
            raise MalformedDocumentError("missing RTF header")
        paragraphs, footnotes, meta, warnings = parse_rtf(data, options.max_text_chars)
        asm = TextAssembler()
        para_index = 0
        section: list[str] = []
        for kind, text, info in paragraphs:
            btype = BlockType.PARAGRAPH
            md: dict = {}
            if kind == "cell":
                btype = BlockType.TABLE_CELL
                md = {"table_index": info.get("table"), "row": info.get("row"), "col": info.get("col")}
            elif info.get("heading_level"):
                btype = BlockType.HEADING
                lvl = info["heading_level"]
                section = section[: lvl - 1] + [text.strip()[:120]]
                md = {"heading_level": lvl}
            b = asm.add(Block(btype, text, paragraph_index=para_index, section_path=list(section),
                              extraction_method="rtf", metadata=md))
            if b is not None:
                para_index += 1
        for i, text in enumerate(footnotes, start=1):
            asm.add(Block(BlockType.FOOTNOTE, text, paragraph_index=para_index, extraction_method="rtf",
                          metadata={"footnote_number": i}))
            para_index += 1
        status = ExtractionStatus.COMPLETE if asm.blocks else ExtractionStatus.NO_TEXT
        return ExtractionResult(DocumentFormat.RTF, asm.text, asm.blocks, status, warnings=warnings,
                                metadata=meta, extractor=self.name, extractor_version=self.version)


def parse_rtf(data: bytes, max_chars: int = 5_000_000):
    """Return ``(paragraphs, footnotes, metadata, warnings)``.

    ``paragraphs`` is a list of ``(kind, text, info)`` with kind ``"para"`` or ``"cell"``.
    """
    warnings: list[ExtractionWarning] = []
    default_cp = "cp1252"
    fonts: dict[int, str] = {}  # font number -> codepage
    styles: dict[int, str] = {}  # style number -> name
    stack: list[_State] = []
    st = _State()
    paragraphs: list[tuple[str, str, dict]] = []
    footnotes: list[str] = []
    buf: list[str] = []
    foot_buf: list[str] = []
    pending_bytes = bytearray()
    uc_skip = 0
    total_chars = 0
    in_table = False
    table_idx = -1
    row = 0
    col = 0
    para_style: int | None = None
    outline: int | None = None
    # font table parsing helpers
    cur_font_num: int | None = None
    style_num: int | None = None
    style_text: list[str] = []
    skipped_objects = 0

    def codepage() -> str:
        cp = fonts.get(st.font, default_cp) if st.font is not None else default_cp
        if cp == "symbol":
            return "latin-1"
        try:
            codecs.lookup(cp)
        except LookupError:
            return "cp1252"
        return cp

    def flush_bytes() -> None:
        nonlocal pending_bytes
        if pending_bytes:
            emit(bytes(pending_bytes).decode(codepage(), errors="replace"))
            pending_bytes = bytearray()

    def emit(s: str) -> None:
        nonlocal total_chars
        if st.dest == "footnote":
            foot_buf.append(s)
        elif st.dest == "body":
            buf.append(s)
        total_chars += len(s)
        if total_chars > max_chars:
            raise ResourceLimitError("RTF text exceeds the maximum supported length")

    def heading_level() -> int | None:
        if outline is not None:
            return min(outline + 1, 9)
        if para_style is not None:
            name = styles.get(para_style, "").lower()
            m = regex.match(r"heading\s*(\d)", name)
            if m:
                return int(m.group(1))
            if name == "title":
                return 1
        return None

    def end_paragraph(kind: str = "para") -> None:
        text = "".join(buf)
        buf.clear()
        info: dict = {}
        if kind == "cell":
            info = {"table": table_idx, "row": row, "col": col}
        else:
            hl = heading_level()
            if hl:
                info["heading_level"] = hl
        if text.strip():
            paragraphs.append((kind, text.rstrip("\n"), info))

    pos = 0
    n = len(data)
    while pos < n:
        m = _TOKEN.match(data, pos)
        if m is None:
            pos += 1
            continue
        pos = m.end()
        word, param, hexbyte, sym, brace, newline, plain = m.groups()
        if hexbyte is None and pending_bytes:
            flush_bytes()
        if brace == b"{":
            if len(stack) >= MAX_GROUP_DEPTH:
                raise MalformedDocumentError("RTF group nesting exceeds safe limit")
            stack.append(st)
            st = st.copy()
            continue
        if brace == b"}":
            flush_bytes()
            if st.dest == "fonttbl_entry" and cur_font_num is not None:
                cur_font_num = None
            if st.dest == "style_entry" and style_num is not None:
                styles[style_num] = "".join(style_text).strip().rstrip(";")
                style_num = None
                style_text.clear()
            if st.dest == "footnote" and (not stack or stack[-1].dest != "footnote"):
                note = "".join(foot_buf).strip()
                foot_buf.clear()
                if note:
                    footnotes.append(note)
            if not stack:
                break  # end of document group
            st = stack.pop()
            continue
        if newline is not None:
            continue  # raw CR/LF in RTF source carry no meaning
        if plain is not None:
            if st.dest == "style_entry":
                style_text.append(plain.decode("latin-1"))
                continue
            if st.skip:
                continue
            text = plain.decode(codepage(), errors="replace")
            if uc_skip:
                drop = min(uc_skip, len(text))
                text = text[drop:]
                uc_skip -= drop
            if text:
                emit(text)
            continue
        if hexbyte is not None:
            if st.skip:
                continue
            if uc_skip:
                uc_skip -= 1
                continue
            pending_bytes.append(int(hexbyte, 16))
            continue
        if sym is not None:
            if sym == b"*":
                st.skip = True
                continue
            if st.skip:
                continue
            mapping = {b"~": "\u00a0", b"-": "\u00ad", b"_": "\u2011", b"\\": "\\", b"{": "{", b"}": "}",
                       b"\n": None, b"\r": None, b"\t": "\t"}
            if sym in (b"\n", b"\r"):
                end_paragraph()
                continue
            ch = mapping.get(sym)
            if ch:
                emit(ch)
            continue
        # control word
        p = int(param) if param is not None else None
        if word == b"rtf":
            continue
        if word in (b"ansicpg",) and p:
            default_cp = f"cp{p}"
            continue
        if word == b"fonttbl":
            st.dest = "fonttbl"
            st.skip = True
            continue
        if st.dest in ("fonttbl", "fonttbl_entry"):
            if word == b"f" and p is not None:
                cur_font_num = p
                fonts.setdefault(p, default_cp)
                st.dest = "fonttbl_entry"
            elif word == b"fcharset" and p is not None and cur_font_num is not None:
                if p == 2:
                    fonts[cur_font_num] = "symbol"
                else:
                    fonts[cur_font_num] = _CHARSET_CODEPAGE.get(p, default_cp)
            elif word == b"cpg" and p and cur_font_num is not None:
                fonts[cur_font_num] = f"cp{p}"
            continue
        if word == b"stylesheet":
            st.dest = "stylesheet"
            st.skip = True
            continue
        if st.dest in ("stylesheet", "style_entry"):
            if word == b"s" and p is not None:
                style_num = p
                st.dest = "style_entry"
            continue
        if word in (b"footnote",):
            st.dest = "footnote"
            st.skip = False
            continue
        if word in _SKIP_DESTINATIONS:
            if word in (b"object", b"pict", b"objdata"):
                skipped_objects += 1
            st.skip = True
            continue
        if word == b"bin" and p:
            pos += p  # skip binary payload
            continue
        if word == b"uc" and p is not None:
            st.uc = p
            continue
        if word == b"u" and p is not None:
            if not st.skip:
                emit(chr(p + 65536 if p < 0 else p) if (p + 65536 if p < 0 else p) <= 0x10FFFF else "\ufffd")
            uc_skip = st.uc
            continue
        if st.skip:
            continue
        if word == b"f" and p is not None:
            st.font = p
        elif word in (b"par", b"sect"):
            if in_table:
                buf.append("\n")
            else:
                end_paragraph()
                row = 0
                col = 0
        elif word == b"pard":
            para_style = None
            outline = None
            in_table = False
        elif word == b"s" and p is not None:
            para_style = p
        elif word == b"outlinelevel" and p is not None:
            outline = p
        elif word == b"intbl":
            in_table = True
        elif word == b"trowd":
            if row == 0 and col == 0:
                table_idx += 1
        elif word == b"cell":
            end_paragraph("cell")
            col += 1
        elif word == b"row":
            row += 1
            col = 0
            in_table = False
        elif word == b"line":
            emit("\n")
        elif word == b"tab":
            emit("\t")
        elif word in (b"emdash",):
            emit("\u2014")
        elif word in (b"endash",):
            emit("\u2013")
        elif word == b"lquote":
            emit("\u2018")
        elif word == b"rquote":
            emit("\u2019")
        elif word == b"ldblquote":
            emit("\u201c")
        elif word == b"rdblquote":
            emit("\u201d")
        elif word == b"bullet":
            emit("\u2022")
    flush_bytes()
    if buf:
        end_paragraph()
    if stack:
        warnings.append(ExtractionWarning("RTF_UNBALANCED_GROUPS", "RTF group braces are unbalanced; "
                                          "extraction used the content that could be read"))
    if skipped_objects:
        warnings.append(ExtractionWarning("EMBEDDED_OBJECTS_SKIPPED",
                                          f"{skipped_objects} embedded picture/object group(s) were not processed"))
    if "symbol" in fonts.values():
        warnings.append(ExtractionWarning("SYMBOL_FONT_PRESENT",
                                          "text in Symbol-encoded fonts may not map to the intended characters"))
    meta = {"default_codepage": default_cp, "font_codepages": sorted(set(fonts.values()))}
    return paragraphs, footnotes, meta, warnings
