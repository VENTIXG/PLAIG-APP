import os
import shutil
import sys
import zipfile

import pytest
from ag_docproc import (
    BlockType,
    DocumentFormat,
    ExtractionStatus,
    OcrConfig,
    QualificationStatus,
    QualifyingPolicy,
    SandboxLimits,
    analyze_blocks,
    assess_qualifying_text,
    detect_format,
    refine_blocks,
    run_extraction,
    sanitize_filename,
    validate_claims,
)
from ag_docproc.archive import ArchiveLimits, inspect_ooxml
from ag_docproc.errors import (
    ArchiveLimitError,
    ExtensionMismatchError,
    InvalidSignatureError,
    MalformedDocumentError,
    MimeMismatchError,
    PageLimitError,
    PasswordProtectedError,
    ResourceLimitError,
    UnsupportedFormatError,
)
from ag_docproc.extractors.txt import decode_text
from ag_docproc.model import Block
from ag_docproc.ocr import TesseractOcr
from ag_docproc.structure import BlockLanguage

from tests.fixtures import builders as B

HAS_TESSERACT = TesseractOcr().status().available


def extract(path, fmt=None, **kw):
    fmt = fmt or detect_format(str(path)).format
    return run_extraction(str(path), fmt, **kw)


def assert_offsets(result):
    for b in result.blocks:
        assert result.raw_text[b.start:b.end] == b.text


# ----------------------------------------------------------------------------- signatures & claims


def test_detect_formats(fx):
    assert detect_format(str(fx("greek_english.pdf"))).format == DocumentFormat.PDF
    assert detect_format(str(fx("rich.docx"))).format == DocumentFormat.DOCX
    assert detect_format(str(fx("greek.rtf"))).format == DocumentFormat.RTF
    assert detect_format(str(fx("english.txt"))).format == DocumentFormat.TXT
    assert detect_format(str(fx("greek_cp1253.txt"))).format == DocumentFormat.TXT


def test_extension_alone_is_not_trusted(fx):
    det = detect_format(str(fx("fake.pdf")))  # text content named .pdf
    assert det.format == DocumentFormat.TXT
    with pytest.raises(ExtensionMismatchError):
        validate_claims(det, "fake.pdf", "application/pdf")


def test_mime_mismatch_rejected(fx):
    det = detect_format(str(fx("greek_english.pdf")))
    with pytest.raises(MimeMismatchError):
        validate_claims(det, "paper.pdf", "image/png")
    assert validate_claims(det, "paper.pdf", "application/octet-stream") == []


def test_binary_signatures_rejected(fx, tmp_path):
    with pytest.raises(UnsupportedFormatError):
        detect_format(str(fx("image.png")))
    exe = tmp_path / "x.txt"
    exe.write_bytes(b"MZ\x90\x00" + b"\x00" * 100)
    with pytest.raises(UnsupportedFormatError):
        detect_format(str(exe))
    binary = tmp_path / "b.txt"
    binary.write_bytes(b"abc\x00\x01\x02" * 50)
    with pytest.raises(InvalidSignatureError):
        detect_format(str(binary))
    empty = tmp_path / "e.txt"
    empty.write_bytes(b"")
    with pytest.raises(InvalidSignatureError):
        detect_format(str(empty))


def test_zip_that_is_not_docx_rejected(tmp_path):
    p = tmp_path / "a.docx"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("hello.txt", "hi")
    with pytest.raises(UnsupportedFormatError):
        detect_format(str(p))


def test_encrypted_ooxml_container_detected(tmp_path):
    p = tmp_path / "enc.docx"
    p.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 200 + "EncryptedPackage".encode("utf-16-le"))
    with pytest.raises(PasswordProtectedError):
        detect_format(str(p))
    legacy = tmp_path / "old.doc"
    legacy.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 200)
    with pytest.raises(UnsupportedFormatError):
        detect_format(str(legacy))


def test_sanitize_filename_unicode_and_traversal():
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("C:\\Users\\x\\Εργασία τελική.docx") == "Εργασία τελική.docx"
    assert sanitize_filename("a\x00b<c>.pdf") == "a_b_c_.pdf"
    assert sanitize_filename("   ") == "document"
    long = sanitize_filename("α" * 400 + ".pdf")
    assert len(long) <= 200 and long.endswith(".pdf")


# ----------------------------------------------------------------------------- PDF


def test_pdf_greek_english_extraction(fx):
    r = extract(fx("greek_english.pdf"))
    assert r.status == ExtractionStatus.COMPLETE
    assert r.page_count == 1
    assert "Η τεχνητή νοημοσύνη επηρεάζει" in r.raw_text
    assert "Academic integrity depends on trust" in r.raw_text
    assert "ΣΥΜΠΕΡΑΣΜΑΤΑ" in r.raw_text and "«Η γνώση είναι δύναμη»" in r.raw_text
    assert r.blocks[0].block_type == BlockType.HEADING
    assert all(b.page_number == 1 and b.bbox and b.bbox["origin"] == "bottom-left" for b in r.blocks)
    assert_offsets(r)


def test_pdf_password_protected(fx):
    with pytest.raises(PasswordProtectedError):
        extract(fx("encrypted.pdf"))


def test_pdf_malformed(fx):
    with pytest.raises(MalformedDocumentError):
        extract(fx("truncated.pdf"))


def test_pdf_page_limit(tmp_path):
    p = B.build_pdf(tmp_path / "many.pdf", ["Short page."], pages=5)
    with pytest.raises(PageLimitError):
        run_extraction(str(p), DocumentFormat.PDF, max_pages=3)


def test_pdf_image_only_ocr_unavailable_is_reported_not_analysed(fx):
    r = extract(fx("scanned.pdf"), ocr=OcrConfig(command="/nonexistent/tesseract"))
    assert r.status == ExtractionStatus.NO_TEXT
    assert r.raw_text == "" and r.blocks == []
    assert r.pages[0].status == "image_only"
    codes = {w.code for w in r.warnings}
    assert "OCR_UNAVAILABLE" in codes
    assert r.metadata["unanalysed_pages"] == [1]


def test_pdf_partial_when_some_pages_need_ocr(fx):
    r = extract(fx("scanned_plus_text.pdf"), ocr=OcrConfig(enabled=False))
    assert r.status == ExtractionStatus.PARTIAL
    assert r.metadata["unanalysed_pages"] == [1]
    assert "Academic integrity depends" in r.raw_text
    assert {w.code for w in r.warnings} >= {"OCR_DISABLED"}


@pytest.mark.ocr
@pytest.mark.skipif(not HAS_TESSERACT, reason="Tesseract with ell+eng not installed")
def test_pdf_ocr_greek_when_available(fx):
    r = extract(fx("scanned.pdf"))
    assert r.status == ExtractionStatus.COMPLETE, [(w.code, w.message) for w in r.warnings]
    assert r.blocks and all(b.extraction_method == "ocr" for b in r.blocks)
    assert "Καλημέρα" in r.raw_text
    assert r.blocks[0].quality["ocr_confidence"] > 50
    assert_offsets(r)


@pytest.mark.ocr
@pytest.mark.skipif(not HAS_TESSERACT, reason="Tesseract with ell+eng not installed")
def test_pdf_ocr_with_a_language_folder_without_configs(fx, tmp_path, monkeypatch):
    """The Windows app bundles only the .traineddata files (no tessdata/configs): OCR must not need them."""
    import re
    import subprocess

    listing = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout
    system_dir = re.search(r'"(.+?)"', listing.splitlines()[0]).group(1)
    for lang in ("ell", "eng", "osd"):
        src = os.path.join(system_dir, f"{lang}.traineddata")
        if os.path.exists(src):
            shutil.copy(src, tmp_path / f"{lang}.traineddata")
    assert not (tmp_path / "configs").exists()
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    r = extract(fx("scanned.pdf"))
    assert r.status == ExtractionStatus.COMPLETE, [(w.code, w.message) for w in r.warnings]
    assert "Καλημέρα" in r.raw_text


def test_ocr_status_codes():
    assert TesseractOcr(command="/nonexistent/tesseract").status().code == "OCR_UNAVAILABLE"
    assert TesseractOcr(enabled=False).status().code == "OCR_DISABLED"
    if shutil.which("tesseract"):
        assert TesseractOcr(languages="zzz").status().code == "OCR_LANGUAGE_UNAVAILABLE"


# ----------------------------------------------------------------------------- DOCX


def test_docx_structure(fx):
    r = extract(fx("rich.docx"))
    assert r.status == ExtractionStatus.COMPLETE
    assert r.page_count is None and all(b.page_number is None for b in r.blocks)  # no fake pagination
    types = [b.block_type for b in r.blocks]
    assert types[0] == BlockType.HEADING and r.blocks[0].text == "Εισαγωγή"
    assert BlockType.LIST_ITEM in types and BlockType.TABLE_CELL in types and BlockType.FOOTNOTE in types
    assert BlockType.MATH in types and BlockType.CAPTION in types
    cells = [b for b in r.blocks if b.block_type == BlockType.TABLE_CELL]
    assert {(c.metadata["row"], c.metadata["col"]) for c in cells} == {(0, 0), (0, 1), (1, 0), (1, 1)}
    assert "DELETED-RUN" not in r.raw_text  # tracked deletion excluded
    linked = next(b for b in r.blocks if "example link" in b.text)
    assert linked.metadata["hyperlinks"][0]["url"] == "https://example.org/source"
    s, e = linked.metadata["hidden_text_spans"][0]
    assert linked.text[s:e] == "HIDDEN-RUN "
    assert {w.code for w in r.warnings} >= {"TRACKED_DELETIONS_EXCLUDED", "HIDDEN_TEXT_PRESENT"}
    assert r.blocks[4].section_path == ["Εισαγωγή", "Background"]
    assert_offsets(r)


def test_docx_bibliography_classification(fx):
    r = extract(fx("rich.docx"))
    refine_blocks(r.blocks)
    bib = [b for b in r.blocks if b.block_type == BlockType.BIBLIOGRAPHY_ENTRY]
    assert len(bib) == 2 and bib[0].text.startswith("Smith, J. (2020)")


def test_docx_zip_bomb_rejected(tmp_path):
    p = B.build_zip_bomb_docx(tmp_path / "bomb.docx", size=120 * 1024 * 1024)
    with pytest.raises(ArchiveLimitError):
        inspect_ooxml(str(p))
    with pytest.raises(ArchiveLimitError):
        extract(p)


def test_docx_entry_count_limit(fx):
    with pytest.raises(ArchiveLimitError):
        inspect_ooxml(str(fx("rich.docx")), ArchiveLimits(max_entries=3))


def test_docx_corrupt(fx):
    with pytest.raises(MalformedDocumentError):
        extract(fx("corrupt.docx"), DocumentFormat.DOCX)


def test_docx_macros_flagged_not_executed(tmp_path):
    p = B.build_docx(tmp_path / "m.docx", "<w:p><w:r><w:t>Body text.</w:t></w:r></w:p>",
                     extra_parts={"word/vbaProject.bin": b"\x00fake-macro-project"})
    r = extract(p)
    assert r.metadata["macros_present"] is True
    assert "MACROS_PRESENT_NOT_EXECUTED" in {w.code for w in r.warnings}


# ----------------------------------------------------------------------------- TXT / RTF


def test_txt_encodings(fx):
    cp = extract(fx("greek_cp1253.txt"))
    assert "Η τεχνητή νοημοσύνη" in cp.raw_text and cp.metadata["encoding"] in ("cp1253", "windows-1253")
    assert "ENCODING_GUESSED" in {w.code for w in cp.warnings}
    bom = extract(fx("greek_bom.txt"))
    assert bom.metadata["encoding"] == "utf-8-bom" and not bom.raw_text.startswith("\ufeff")
    utf8 = extract(fx("english.txt"))
    assert utf8.metadata["encoding"] == "utf-8" and len(utf8.blocks) == 2
    assert_offsets(cp)


def test_txt_utf16_and_crlf_preserved(tmp_path):
    p = tmp_path / "u16.txt"
    p.write_bytes(b"\xff\xfe" + "Πρώτη γραμμή.\r\n\r\nΔεύτερη παράγραφος.".encode("utf-16-le"))
    r = extract(p)
    assert r.raw_text == "Πρώτη γραμμή.\r\n\r\nΔεύτερη παράγραφος."  # original line endings kept
    assert [b.text for b in r.blocks] == ["Πρώτη γραμμή.", "Δεύτερη παράγραφος."]
    assert_offsets(r)


def test_decode_nul_bytes_are_offset_preserving():
    text, *_ = decode_text(b"a\x00b")
    assert text == "a\x00b"  # sanitisation to U+FFFD happens in the extractor, 1:1


def test_rtf_greek_codepage_unicode_table_footnote(fx):
    r = extract(fx("greek.rtf"))
    assert r.blocks[0].block_type == BlockType.HEADING and r.blocks[0].text == "Τίτλος"
    assert "Καλημέρα κόσμε. English sentence follows. Ελλάδα." in r.raw_text
    assert [b.text for b in r.blocks if b.block_type == BlockType.TABLE_CELL] == ["Cell one", "Cell two"]
    assert any(b.block_type == BlockType.FOOTNOTE and b.text == "Footnote text here." for b in r.blocks)
    assert "Should not appear" not in r.raw_text and "Hidden info title" not in r.raw_text
    assert "89504e47" not in r.raw_text
    assert_offsets(r)


def test_rtf_malformed(tmp_path):
    p = tmp_path / "bad.rtf"
    p.write_bytes(b"{\\rtf1 " + b"{" * 2000 + b"x")
    with pytest.raises(MalformedDocumentError):
        run_extraction(str(p), DocumentFormat.RTF)


# ----------------------------------------------------------------------------- sandbox


@pytest.mark.skipif(sys.platform == "win32", reason="RLIMIT_AS; the Windows job limits are tested in test_winjob.py")
def test_sandbox_memory_limit(fx):
    with pytest.raises(ResourceLimitError):
        run_extraction(str(fx("greek_english.pdf")), DocumentFormat.PDF,
                       limits=SandboxLimits(memory_bytes=64 * 1024 * 1024))


def test_text_length_limit(fx):
    with pytest.raises(ResourceLimitError):
        run_extraction(str(fx("english.txt")), DocumentFormat.TXT, max_text_chars=50)


# ----------------------------------------------------------------------------- structure & qualifying


def test_mixed_language_extraction(fx):
    r = extract(fx("greek_english.pdf"))
    refine_blocks(r.blocks)
    profile, block_langs, sentences = analyze_blocks(r.raw_text, r.blocks)
    assert profile.primary_language == "el" and profile.is_mixed
    assert {bl.language for bl in block_langs} >= {"el", "en"}
    for s in sentences:
        assert r.raw_text[s.start:s.end].strip()


def _qualify(n_words: int, **policy):
    text = B.prose_words(n_words)
    blocks = [Block(BlockType.PARAGRAPH, text, 0, len(text))]
    langs = [BlockLanguage("en", 0.9, False, n_words, "Latin")]
    return assess_qualifying_text(blocks, langs, "en", ExtractionStatus.COMPLETE, QualifyingPolicy(**policy))


@pytest.mark.parametrize("words,status", [
    (299, QualificationStatus.INSUFFICIENT_QUALIFYING_TEXT),
    (300, QualificationStatus.QUALIFIES),
    (30_000, QualificationStatus.QUALIFIES),
    (30_001, QualificationStatus.EXCEEDS_MAXIMUM_LENGTH),
])
def test_ai_eligibility_boundaries(words, status):
    q = _qualify(words)
    assert q.qualifying_word_count == words
    assert q.status == status
    assert q.eligible is (status == QualificationStatus.QUALIFIES)


def test_qualifying_exclusions_recorded_with_reasons():
    prose = B.prose_words(320)
    items = [
        Block(BlockType.PARAGRAPH, prose),
        Block(BlockType.HEADING, "References"),
        Block(BlockType.BIBLIOGRAPHY_ENTRY, "Smith, J. (2020). A book. Publisher."),
        Block(BlockType.CODE_BLOCK, "def f(x):\n    return x"),
        Block(BlockType.LIST_ITEM, "item one"),
        Block(BlockType.TABLE_CELL, "42"),
        Block(BlockType.TABLE_CELL, "This table cell contains a complete sentence of genuine long-form prose "
                                    "written by the student for the assignment."),
    ]
    pos = 0
    for b in items:
        b.start, b.end = pos, pos + len(b.text)
        pos = b.end + 2
    langs = [BlockLanguage("en", 0.9, False, 0, "Latin") for _ in items]
    q = assess_qualifying_text(items, langs, "en", ExtractionStatus.COMPLETE)
    reasons = {s.block_index: s.reason for s in q.segments}
    assert reasons[0] is None and reasons[6] is None  # prose and prose-like table cell qualify
    assert reasons[1] == "heading" and reasons[2] == "bibliography" and reasons[3] == "source_code"
    assert reasons[4] == "fragmented_list" and reasons[5] == "non_prose_table_content"
    assert q.status == QualificationStatus.QUALIFIES


def test_qualifying_unsupported_language_and_greeklish():
    gl = "Kalimera, ti kaneis? Egw eimai kala kai thelw na pame sto sinema avrio giati einai Savvato."
    blocks = [Block(BlockType.PARAGRAPH, gl, 0, len(gl))]
    q = assess_qualifying_text(blocks, [BlockLanguage("el-Latn", 0.8, False, 16, "Latin")], "el-Latn",
                               ExtractionStatus.COMPLETE)
    assert q.status == QualificationStatus.UNSUPPORTED_LANGUAGE
    assert q.segments[0].reason == "greeklish_not_supported"


def test_qualifying_poor_extraction():
    garbled = "(cid:12)(cid:44)(cid:13) " * 40
    blocks = [Block(BlockType.PARAGRAPH, garbled, 0, len(garbled))]
    q = assess_qualifying_text(blocks, [BlockLanguage("und", 0, True, 0, "None")], "en", ExtractionStatus.COMPLETE)
    assert q.status == QualificationStatus.POOR_EXTRACTION_QUALITY
    q2 = assess_qualifying_text([], [], "und", ExtractionStatus.NO_TEXT)
    assert q2.status == QualificationStatus.POOR_EXTRACTION_QUALITY and not q2.eligible
