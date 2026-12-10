"""DOCX extraction via python-docx plus a direct, ordered walk of the WordprocessingML XML.

* No page numbers are produced: DOCX has no stable pagination without a rendering engine.
  Blocks are addressed by paragraph index, table/row/column and heading path instead.
* Macros (vbaProject.bin) and embedded objects are never opened or executed.
* Tracked deletions (w:del) are excluded from text; insertions are included.
* Hidden (w:vanish) and white-coloured runs are INCLUDED in the raw text (they are part of
  the document) and their positions are recorded in block metadata for later integrity
  inspection. Phase 1 makes no judgement about them.
"""

from __future__ import annotations

import docx
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from lxml import etree

from ..archive import ArchiveLimits, inspect_ooxml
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

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"w": W, "m": M, "r": R}


def _q(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


_W_P, _W_R, _W_T, _W_TAB, _W_BR, _W_CR = (_q(W, t) for t in ("p", "r", "t", "tab", "br", "cr"))
_W_DEL, _W_INS, _W_HYPER, _W_SDT, _W_SDTCONTENT = (_q(W, t) for t in ("del", "ins", "hyperlink", "sdt", "sdtContent"))
_W_SMART, _W_FLDSIMPLE, _W_TBL, _W_TR, _W_TC = (_q(W, t) for t in ("smartTag", "fldSimple", "tbl", "tr", "tc"))
_W_NBHYPH, _W_SOFTHYPH, _W_SYM, _W_INSTR = (_q(W, t) for t in ("noBreakHyphen", "softHyphen", "sym", "instrText"))
_W_DELTEXT, _W_FOOTREF, _W_ENDREF = (_q(W, t) for t in ("delText", "footnoteReference", "endnoteReference"))
_M_OMATH, _M_OMATHPARA, _M_T = _q(M, "oMath"), _q(M, "oMathPara"), _q(M, "t")

_SAFE_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_blank_text=False)
_MONO_FONTS = ("courier", "consolas", "monaco", "menlo", "lucida console", "source code", "dejavu sans mono")


class _ParaWalker:
    """Collect visible text of a ``w:p`` element in document order."""

    def __init__(self, rels) -> None:
        self.rels = rels
        self.parts: list[str] = []
        self.len = 0
        self.hidden_spans: list[list[int]] = []
        self.white_spans: list[list[int]] = []
        self.white_evidence: list[dict] = []  # rendering attributes of white-coloured runs
        self.tiny_spans: list[list[int]] = []  # runs with font size < 2 pt
        self.tiny_evidence: list[dict] = []
        self.hyperlinks: list[dict] = []
        self.math_chars = 0
        self.deleted_runs = 0
        self.inserted_runs = 0
        self.fonts: set[str] = set()
        self.bold_chars = 0
        self.italic_chars = 0
        self.footnote_refs: list[str] = []

    def _add(self, s: str) -> tuple[int, int]:
        start = self.len
        self.parts.append(s)
        self.len += len(s)
        return start, self.len

    def walk(self, el) -> None:
        for child in el:
            tag = child.tag
            if tag == _W_R:
                self._run(child)
            elif tag == _W_HYPER:
                start = self.len
                self.walk(child)
                rid = child.get(_q(R, "id"))
                url = None
                if rid and rid in self.rels and self.rels[rid].is_external:
                    url = self.rels[rid].target_ref
                anchor = child.get(_q(W, "anchor"))
                self.hyperlinks.append({"start": start, "end": self.len, "url": url, "anchor": anchor})
            elif tag == _W_INS:
                self.inserted_runs += 1
                self.walk(child)
            elif tag == _W_DEL:
                self.deleted_runs += 1
            elif tag in (_W_SMART, _W_FLDSIMPLE):
                self.walk(child)
            elif tag == _W_SDT:
                content = child.find(_W_SDTCONTENT)
                if content is not None:
                    self.walk(content)
            elif tag in (_M_OMATH, _M_OMATHPARA):
                text = "".join(t.text or "" for t in child.iter(_M_T))
                if text:
                    self.math_chars += len(text)
                    self._add(text)

    def _run(self, r) -> None:
        rpr = r.find(_q(W, "rPr"))
        hidden = white = bold = italic = False
        shading = highlight = None
        size_half_points = None
        if rpr is not None:
            v = rpr.find(_q(W, "vanish"))
            hidden = v is not None and v.get(_q(W, "val"), "true") not in ("0", "false")
            c = rpr.find(_q(W, "color"))
            white = c is not None and (c.get(_q(W, "val")) or "").upper() in ("FFFFFF",)
            shd = rpr.find(_q(W, "shd"))
            if shd is not None:
                shading = (shd.get(_q(W, "fill")) or "").upper()[:16] or None
            hl = rpr.find(_q(W, "highlight"))
            if hl is not None:
                highlight = (hl.get(_q(W, "val")) or "")[:16] or None
            sz = rpr.find(_q(W, "sz"))
            if sz is not None:
                try:
                    size_half_points = int(sz.get(_q(W, "val")) or "")
                except ValueError:
                    size_half_points = None
            b = rpr.find(_q(W, "b"))
            bold = b is not None and b.get(_q(W, "val"), "true") not in ("0", "false")
            i = rpr.find(_q(W, "i"))
            italic = i is not None and i.get(_q(W, "val"), "true") not in ("0", "false")
            f = rpr.find(_q(W, "rFonts"))
            if f is not None:
                for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
                    val = f.get(_q(W, attr))
                    if val:
                        self.fonts.add(val[:64])
        start = self.len
        for child in r:
            tag = child.tag
            if tag == _W_T:
                self._add(child.text or "")
            elif tag == _W_TAB:
                self._add("\t")
            elif tag in (_W_BR, _W_CR):
                self._add("\n")
            elif tag == _W_NBHYPH:
                self._add("‑")
            elif tag == _W_SOFTHYPH:
                self._add("­")
            elif tag == _W_SYM:
                code = child.get(_q(W, "char"))
                try:
                    self._add(chr(int(code, 16)) if code else "")
                except ValueError:
                    pass
            elif tag in (_W_FOOTREF, _W_ENDREF):
                self.footnote_refs.append(child.get(_q(W, "id")) or "")
            # w:instrText (field codes), w:delText, drawings and objects are intentionally skipped
        end = self.len
        if end > start:
            if hidden:
                self.hidden_spans.append([start, end])
            if white:
                self.white_spans.append([start, end])
                self.white_evidence.append({"start": start, "end": end, "color": "FFFFFF",
                                            "run_shading_fill": shading, "run_highlight": highlight})
            if size_half_points is not None and size_half_points < 4:
                self.tiny_spans.append([start, end])
                self.tiny_evidence.append({"start": start, "end": end, "size_pt": size_half_points / 2})
            if bold:
                self.bold_chars += end - start
            if italic:
                self.italic_chars += end - start

    @property
    def text(self) -> str:
        return "".join(self.parts)


class DocxExtractor:
    name = "docx"
    version = "1"
    formats = (DocumentFormat.DOCX,)

    def __init__(self, archive_limits: ArchiveLimits | None = None) -> None:
        self.archive_limits = archive_limits or ArchiveLimits()

    @staticmethod
    def _background(document) -> dict | None:
        """Document page background (w:background), needed to judge white-text visibility."""
        bg = document.element.find(_q(W, "background"))
        if bg is None:
            return None
        return {"color": (bg.get(_q(W, "color")) or "")[:16] or None}

    def extract(self, path: str, options: ExtractionOptions) -> ExtractionResult:
        report = inspect_ooxml(path, self.archive_limits)
        warnings = [ExtractionWarning("ARCHIVE_NOTE", note) for note in report.notes]
        if report.macros_present:
            warnings.append(ExtractionWarning("MACROS_PRESENT_NOT_EXECUTED",
                                              "VBA macros are present; they were not executed"))
        try:
            document = docx.Document(path)
        except Exception as exc:  # python-docx raises a variety of errors for broken packages
            raise MalformedDocumentError("DOCX package could not be parsed",
                                         detail={"error": type(exc).__name__}) from exc

        rels = document.part.rels
        asm = TextAssembler()
        state = {"para": 0, "table": -1, "section": [], "chars": 0, "tracked_deletions": 0, "hidden": 0}

        def style_info(p_el) -> tuple[str, int | None, bool]:
            ppr = p_el.find(_q(W, "pPr"))
            style_id = None
            outline = None
            numbered = False
            if ppr is not None:
                ps = ppr.find(_q(W, "pStyle"))
                style_id = ps.get(_q(W, "val")) if ps is not None else None
                ol = ppr.find(_q(W, "outlineLvl"))
                if ol is not None:
                    try:
                        outline = int(ol.get(_q(W, "val")))
                    except (TypeError, ValueError):
                        outline = None
                numbered = ppr.find(_q(W, "numPr")) is not None
            name = ""
            if style_id:
                try:
                    st = document.styles.element.get_by_id(style_id)
                    name = (st.name_val or "") if st is not None else ""
                    if outline is None and st is not None:
                        sppr = st.find(_q(W, "pPr"))
                        if sppr is not None:
                            ol = sppr.find(_q(W, "outlineLvl"))
                            if ol is not None:
                                outline = int(ol.get(_q(W, "val")))
                            if sppr.find(_q(W, "numPr")) is not None:
                                numbered = True
                except Exception:  # noqa: BLE001 - unknown styles are non-fatal
                    name = style_id
            return name, outline, numbered

        def add_paragraph(p_el, *, table_ctx: dict | None = None) -> None:
            walker = _ParaWalker(rels)
            walker.walk(p_el)
            text = walker.text
            state["tracked_deletions"] += walker.deleted_runs
            state["hidden"] += sum(e - s for s, e in walker.hidden_spans)
            if not text.strip():
                return
            style_name, outline, numbered = style_info(p_el)
            lname = style_name.lower()
            btype = BlockType.PARAGRAPH
            md: dict = {"style": style_name or None}
            level = None
            if lname.startswith("heading") or lname == "title" or (outline is not None and outline < 9):
                btype = BlockType.HEADING
                digits = "".join(ch for ch in lname if ch.isdigit())
                level = int(digits) if digits else ((outline + 1) if outline is not None else 1)
                md["heading_level"] = level
            elif lname.startswith("caption"):
                btype = BlockType.CAPTION
            elif numbered or lname.startswith("list"):
                btype = BlockType.LIST_ITEM
            if walker.math_chars and walker.math_chars >= 0.6 * len(text.strip()):
                btype = BlockType.MATH
            if walker.fonts and all(any(m in f.lower() for m in _MONO_FONTS) for f in walker.fonts) \
                    and btype == BlockType.PARAGRAPH:
                md["monospace"] = True
            if table_ctx is not None:
                btype = BlockType.TABLE_CELL if btype == BlockType.PARAGRAPH else btype
                md.update(table_ctx)
            if walker.hyperlinks:
                md["hyperlinks"] = walker.hyperlinks[:50]
            if walker.hidden_spans:
                md["hidden_text_spans"] = walker.hidden_spans
            if walker.white_spans:
                md["white_text_spans"] = walker.white_spans
                md["white_text_evidence"] = walker.white_evidence[:200]
            if walker.tiny_spans:
                md["tiny_text_spans"] = walker.tiny_spans
                md["tiny_text_evidence"] = walker.tiny_evidence[:200]
            if walker.inserted_runs or walker.deleted_runs:
                md["tracked_changes"] = {"insertions": walker.inserted_runs, "deletions": walker.deleted_runs}
            if walker.math_chars:
                md["math_chars"] = walker.math_chars
            if walker.footnote_refs:
                md["footnote_refs"] = walker.footnote_refs
            n = max(1, len(text))
            md["formatting"] = {"bold_ratio": round(walker.bold_chars / n, 3),
                                "italic_ratio": round(walker.italic_chars / n, 3),
                                "fonts": sorted(walker.fonts)[:8]}
            if btype == BlockType.HEADING:
                sec = state["section"][: (level or 1) - 1]
                state["section"] = sec + [text.strip()[:120]]
            block = Block(btype, text, paragraph_index=state["para"], section_path=list(state["section"]),
                          extraction_method="docx_xml", metadata=md)
            if asm.add(block) is not None:
                state["para"] += 1
                state["chars"] += len(text)
                if state["chars"] > options.max_text_chars:
                    raise ResourceLimitError("document text exceeds the maximum supported length")

        def add_table(tbl_el, depth: int = 0) -> None:
            if depth > 8:
                return
            state["table"] += 1
            t_index = state["table"]
            for r_i, tr in enumerate(tbl_el.iterchildren(_W_TR)):
                for c_i, tc in enumerate(tr.iterchildren(_W_TC)):
                    ctx = {"table_index": t_index, "row": r_i, "col": c_i}
                    # a cell may hold several paragraphs: merge them into one cell block
                    cell_paras = [el for el in tc if el.tag == _W_P]
                    if cell_paras:
                        merged = etree.Element(_W_P)
                        for k, p in enumerate(cell_paras):
                            if k:
                                br_r = etree.SubElement(merged, _W_R)
                                etree.SubElement(br_r, _W_BR)
                            for child in p:
                                if child.tag != _q(W, "pPr"):
                                    merged.append(_copy(child))
                        add_paragraph(merged, table_ctx=ctx)
                    for nested in tc.iterchildren(_W_TBL):
                        add_table(nested, depth + 1)

        body = document.element.body
        for el in body.iterchildren():
            if el.tag == _W_P:
                add_paragraph(el)
            elif el.tag == _W_TBL:
                add_table(el)
            elif el.tag == _W_SDT:
                content = el.find(_W_SDTCONTENT)
                if content is not None:
                    for sub in content.iterchildren():
                        if sub.tag == _W_P:
                            add_paragraph(sub)
                        elif sub.tag == _W_TBL:
                            add_table(sub)

        notes = self._notes(document, warnings)
        for kind, note_id, text in notes:
            asm.add(Block(BlockType.FOOTNOTE, text, paragraph_index=state["para"], extraction_method="docx_xml",
                          metadata={"note_type": kind, "note_id": note_id}))
            state["para"] += 1

        if state["tracked_deletions"]:
            warnings.append(ExtractionWarning("TRACKED_DELETIONS_EXCLUDED",
                                              "tracked deletions are not part of the extracted text",
                                              detail={"count": state["tracked_deletions"]}))
        if state["hidden"]:
            warnings.append(ExtractionWarning("HIDDEN_TEXT_PRESENT",
                                              "the document contains hidden-formatted text; it is included in the "
                                              "extracted text and its position is recorded",
                                              detail={"chars": state["hidden"]}))
        props = document.core_properties
        meta = {
            "macros_present": report.macros_present,
            "embedded_objects": report.embedded_objects,
            "archive_entries": report.entries,
            "core_properties": {
                "language": props.language or None,
                "created": props.created.isoformat() if props.created else None,
                "modified": props.modified.isoformat() if props.modified else None,
                "revision": props.revision,
            },
            "pagination": "not_available_without_rendering",
            "page_background": self._background(document),
        }
        status = ExtractionStatus.COMPLETE if asm.blocks else ExtractionStatus.NO_TEXT
        return ExtractionResult(DocumentFormat.DOCX, asm.text, asm.blocks, status, warnings=warnings,
                                metadata=meta, extractor=self.name, extractor_version=self.version)

    def _notes(self, document, warnings: list[ExtractionWarning]) -> list[tuple[str, str, str]]:
        out: list[tuple[str, str, str]] = []
        for reltype, kind, tag in ((RT.FOOTNOTES, "footnote", "footnote"), (RT.ENDNOTES, "endnote", "endnote")):
            try:
                part = document.part.part_related_by(reltype)
            except KeyError:
                continue
            try:
                root = etree.fromstring(part.blob, _SAFE_PARSER)
            except etree.XMLSyntaxError:
                warnings.append(ExtractionWarning("NOTES_UNREADABLE", f"{kind}s part could not be parsed"))
                continue
            for note in root.iterchildren(_q(W, tag)):
                if note.get(_q(W, "type")) in ("separator", "continuationSeparator", "continuationNotice"):
                    continue
                texts = []
                for p in note.iter(_W_P):
                    w = _ParaWalker(document.part.rels)
                    w.walk(p)
                    if w.text.strip():
                        texts.append(w.text.strip())
                if texts:
                    out.append((kind, note.get(_q(W, "id")) or "", "\n".join(texts)))
        return out


def _copy(el):
    return etree.fromstring(etree.tostring(el), _SAFE_PARSER)
