"""PDF extraction.

* Preflight (page count, encryption, structural validity) with pypdfium2 (Apache-2.0/BSD).
* Text, reading order and bounding boxes with pdfminer.six (MIT) layout analysis.
* Image-only pages are detected and, only when a local OCR engine is available, rendered
  with pypdfium2 and recognised. Otherwise the page is reported as not analysed.

Bounding boxes use PDF user-space points with a bottom-left origin.
"""

from __future__ import annotations

import os
import statistics
import tempfile

import pypdfium2 as pdfium
import regex
from pdfminer.high_level import extract_pages
from pdfminer.layout import LAParams, LTChar, LTFigure, LTImage, LTPage, LTTextBox, LTTextLine
from pdfminer.pdfdocument import PDFEncryptionError, PDFPasswordIncorrect
from pdfminer.pdfparser import PDFSyntaxError
from pdfminer.psparser import PSException

from ..errors import MalformedDocumentError, PageLimitError, PasswordProtectedError, ResourceLimitError
from ..model import (
    Block,
    BlockType,
    DocumentFormat,
    ExtractionResult,
    ExtractionStatus,
    ExtractionWarning,
    PageInfo,
    TextAssembler,
)
from .base import ExtractionOptions

_CID_RE = regex.compile(r"\(cid:\d+\)")
_PAGE_NUM_RE = regex.compile(r"^\s*(?:(?:page|σελίδα|σελ\.)\s*)?\d{1,4}(?:\s*(?:/|of|από)\s*\d{1,4})?\s*$",
                             regex.IGNORECASE)
_WORD_RE = regex.compile(r"[\p{L}\p{N}]+")


def _has_images(obj) -> bool:
    if isinstance(obj, LTImage):
        return True
    if isinstance(obj, LTFigure):
        return any(_has_images(o) for o in obj)
    return False


def _box_stats(box: LTTextBox) -> tuple[float, float, set[str], int]:
    sizes: list[float] = []
    bold = 0
    fonts: set[str] = set()
    lines = 0
    for line in box:
        if not isinstance(line, LTTextLine):
            continue
        lines += 1
        for ch in line:
            if isinstance(ch, LTChar):
                sizes.append(ch.size)
                fn = ch.fontname or ""
                fonts.add(fn[:64])
                if "bold" in fn.lower():
                    bold += 1
    avg = statistics.fmean(sizes) if sizes else 0.0
    return avg, (bold / len(sizes) if sizes else 0.0), fonts, lines


def _garble_ratio(text: str) -> float:
    if not text:
        return 0.0
    cid = sum(len(m) for m in _CID_RE.findall(text))
    bad = sum(1 for c in text if c == "�" or 0xE000 <= ord(c) <= 0xF8FF)
    return (cid + bad) / len(text)


class PdfExtractor:
    name = "pdf"
    version = "1"
    formats = (DocumentFormat.PDF,)

    def extract(self, path: str, options: ExtractionOptions) -> ExtractionResult:
        page_count, sizes = self._preflight(path, options)
        warnings: list[ExtractionWarning] = []
        laparams = LAParams(line_margin=0.5, boxes_flow=0.5, detect_vertical=False, all_texts=False)

        raw_pages: list[dict] = []
        try:
            for idx, page in enumerate(extract_pages(path, password="", laparams=laparams)):
                raw_pages.append(self._read_page(idx + 1, page))
                if idx + 1 >= page_count:
                    break
        except (PDFPasswordIncorrect, PDFEncryptionError) as exc:
            raise PasswordProtectedError("PDF requires a password to open") from exc
        except (PDFSyntaxError, PSException) as exc:
            raise MalformedDocumentError("PDF structure could not be parsed",
                                         detail={"error": type(exc).__name__}) from exc
        except (ValueError, KeyError, TypeError, AssertionError, IndexError) as exc:
            raise MalformedDocumentError("PDF content could not be interpreted",
                                         detail={"error": type(exc).__name__}) from exc

        all_sizes = [b["size"] for p in raw_pages for b in p["boxes"] for _ in range(max(1, len(b["text"]) // 20))
                     if b["size"] > 0]
        body_size = statistics.median(all_sizes) if all_sizes else 0.0

        asm = TextAssembler()
        pages: list[PageInfo] = []
        para = 0
        section: list[str] = []
        total_chars = 0
        unanalysed_pages: list[int] = []
        ocr_status = options.ocr.status() if options.ocr is not None else None

        for p in raw_pages:
            pno = p["page"]
            width, height = sizes.get(pno, (p["width"], p["height"]))
            char_count = sum(len(b["text"].strip()) for b in p["boxes"])
            status = "text"
            if char_count == 0:
                if p["has_images"]:
                    status = "image_only"
                else:
                    status = "empty"
                    warnings.append(ExtractionWarning("EMPTY_PAGE", "page contains no text or images", page=pno))
            else:
                garble = _garble_ratio("".join(b["text"] for b in p["boxes"]))
                if garble > 0.05:
                    status = "garbled"
                    warnings.append(ExtractionWarning(
                        "TEXT_LAYER_GARBLED",
                        "the text layer contains unmapped glyphs; extracted text may be unreliable",
                        page=pno, detail={"unmapped_ratio": round(garble, 3)}))

            if status == "image_only":
                ocr_blocks = None
                if ocr_status is not None and ocr_status.available:
                    ocr_blocks = self._ocr_page(path, pno, width, height, options, warnings)
                    status = "ocr" if ocr_blocks else "ocr_failed"
                else:
                    code = ocr_status.code if ocr_status is not None else "OCR_UNAVAILABLE"
                    warnings.append(ExtractionWarning(
                        code, "page has no text layer (image only) and was NOT analysed because OCR is unavailable",
                        page=pno))
                if not ocr_blocks:
                    unanalysed_pages.append(pno)
                for b in ocr_blocks or []:
                    b.paragraph_index = para
                    b.section_path = list(section)
                    if asm.add(b) is not None:
                        para += 1
                pages.append(PageInfo(pno, sum(len(b.text) for b in ocr_blocks or []), True, status, width, height))
                continue

            for b in p["boxes"]:
                text = b["text"]
                words = len(_WORD_RE.findall(text))
                btype = BlockType.PARAGRAPH
                md: dict = {"font_size": round(b["size"], 2), "bold_ratio": round(b["bold"], 2), "lines": b["lines"]}
                if _PAGE_NUM_RE.match(text):
                    btype = BlockType.UNKNOWN
                    md["artifact"] = "page_number_candidate"
                elif body_size and words <= 20 and b["lines"] <= 3 and (
                    b["size"] >= body_size * 1.2
                    or (b["bold"] >= 0.9 and b["lines"] == 1 and not text.rstrip().endswith((".", ";", ",")))
                ):
                    btype = BlockType.HEADING
                    section = [text.strip().replace("\n", " ")[:120]]
                garble = _garble_ratio(text)
                block = Block(
                    btype, text, page_number=pno, paragraph_index=para, section_path=list(section),
                    bbox={"x0": round(b["bbox"][0], 2), "y0": round(b["bbox"][1], 2), "x1": round(b["bbox"][2], 2),
                          "y1": round(b["bbox"][3], 2), "page_width": round(width, 2), "page_height": round(height, 2),
                          "origin": "bottom-left", "unit": "pt"},
                    extraction_method="text_layer",
                    quality={"unmapped_glyph_ratio": round(garble, 4)} if garble else {},
                    metadata=md,
                )
                if asm.add(block) is not None:
                    para += 1
                    total_chars += len(text)
                    if total_chars > options.max_text_chars:
                        raise ResourceLimitError("document text exceeds the maximum supported length")
            pages.append(PageInfo(pno, char_count, p["has_images"], status, width, height))

        if not asm.blocks:
            status = ExtractionStatus.NO_TEXT
        elif unanalysed_pages:
            status = ExtractionStatus.PARTIAL
        else:
            status = ExtractionStatus.COMPLETE
        meta = {"unanalysed_pages": unanalysed_pages, "body_font_size": round(body_size, 2),
                "ocr": {"code": ocr_status.code, "engine": ocr_status.engine, "version": ocr_status.version}
                if ocr_status else None}
        return ExtractionResult(DocumentFormat.PDF, asm.text, asm.blocks, status, page_count=page_count, pages=pages,
                                warnings=warnings, metadata=meta, extractor=self.name, extractor_version=self.version)

    def _preflight(self, path: str, options: ExtractionOptions) -> tuple[int, dict[int, tuple[float, float]]]:
        try:
            pdf = pdfium.PdfDocument(path)
        except pdfium.PdfiumError as exc:
            if getattr(exc, "err_code", None) == pdfium.raw.FPDF_ERR_PASSWORD:
                raise PasswordProtectedError("PDF requires a password to open") from exc
            raise MalformedDocumentError("PDF could not be opened", detail={"pdfium": str(exc)[:200]}) from exc
        try:
            count = len(pdf)
            if count > options.max_pages:
                raise PageLimitError(f"PDF has {count} pages (limit {options.max_pages})",
                                     detail={"pages": count, "limit": options.max_pages})
            if count == 0:
                raise MalformedDocumentError("PDF contains no pages")
            sizes = {}
            for i in range(count):
                w, h = pdf.get_page_size(i)
                sizes[i + 1] = (w, h)
            return count, sizes
        finally:
            pdf.close()

    def _read_page(self, pno: int, page: LTPage) -> dict:
        boxes = []
        has_images = False
        for obj in page:
            if isinstance(obj, LTTextBox):
                text = obj.get_text().rstrip("\n")
                if not text.strip():
                    continue
                size, bold, fonts, lines = _box_stats(obj)
                boxes.append({"text": text, "bbox": obj.bbox, "size": size, "bold": bold, "lines": lines})
            elif _has_images(obj):
                has_images = True
        return {"page": pno, "boxes": boxes, "has_images": has_images, "width": page.width, "height": page.height}

    def _ocr_page(self, path: str, pno: int, width: float, height: float, options: ExtractionOptions,
                  warnings: list[ExtractionWarning]) -> list[Block]:
        work = options.work_dir or tempfile.gettempdir()
        img_path = os.path.join(work, f"ocr-page-{pno}.png")
        pdf = pdfium.PdfDocument(path)
        try:
            page = pdf[pno - 1]
            scale = options.ocr_dpi / 72
            bitmap = page.render(scale=scale)
            bitmap.to_pil().save(img_path)
            page.close()
        finally:
            pdf.close()
        try:
            result = options.ocr.recognize(img_path)
        except Exception as exc:  # noqa: BLE001 - OCR failures are reported, never fatal
            # RuntimeError comes from the OCR adapter (an OCR status code or Tesseract's exit status), so its
            # message is safe to keep; anything else is reported by type only
            reason = f"{type(exc).__name__}: {exc}" if type(exc) is RuntimeError else type(exc).__name__
            warnings.append(ExtractionWarning("OCR_FAILED", f"OCR failed for page: {reason}", page=pno))
            return []
        finally:
            try:
                os.remove(img_path)
            except OSError:
                pass
        px_to_pt = 72 / options.ocr_dpi
        blocks: list[Block] = []
        for para_lines in result.paragraphs:
            text = "\n".join(line.text for line in para_lines)
            l0 = min(ln.bbox[0] for ln in para_lines)
            t0 = min(ln.bbox[1] for ln in para_lines)
            r0 = max(ln.bbox[2] for ln in para_lines)
            b0 = max(ln.bbox[3] for ln in para_lines)
            conf = sum(ln.confidence for ln in para_lines) / len(para_lines)
            blocks.append(Block(
                BlockType.PARAGRAPH, text, page_number=pno,
                bbox={"x0": round(l0 * px_to_pt, 2), "y0": round(height - b0 * px_to_pt, 2),
                      "x1": round(r0 * px_to_pt, 2), "y1": round(height - t0 * px_to_pt, 2),
                      "page_width": round(width, 2), "page_height": round(height, 2), "origin": "bottom-left",
                      "unit": "pt"},
                extraction_method="ocr",
                quality={"ocr_confidence": round(conf, 1)},
            ))
        if blocks:
            warnings.append(ExtractionWarning("OCR_APPLIED", "page text was produced by OCR", page=pno,
                                              detail={"mean_confidence": round(result.mean_confidence or 0, 1)}))
        return blocks
