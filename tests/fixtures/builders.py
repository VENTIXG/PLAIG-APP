"""Deterministic test-fixture builders.

All content here is synthetic, explicitly labelled test data. Builders write files into a
caller-supplied directory; ZIP containers use fixed timestamps and reportlab runs in
invariant mode so outputs are reproducible.
"""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

# DejaVu (Greek and Latin): the Debian/Ubuntu package by default; AG_TEST_FONT_DIR elsewhere (the Windows CI job)
FONT_DIR = os.environ.get("AG_TEST_FONT_DIR", "/usr/share/fonts/truetype/dejavu")
FONT_REGULAR = os.path.join(FONT_DIR, "DejaVuSans.ttf")
FONT_BOLD = os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")

GREEK_PARAGRAPHS = [
    "Η τεχνητή νοημοσύνη επηρεάζει σημαντικά την ανώτατη εκπαίδευση. Οι φοιτητές χρησιμοποιούν νέα εργαλεία "
    "για να οργανώσουν τη μελέτη τους, ενώ οι διδάσκοντες αναζητούν τρόπους αξιολόγησης που ενθαρρύνουν την "
    "κριτική σκέψη.",
    "Τι σημαίνει αυτό για την ακαδημαϊκή ακεραιότητα; Η απάντηση δεν είναι απλή. Ο κ. Παπαδόπουλος, π.χ., "
    "υποστηρίζει ότι η διαφάνεια είναι το κλειδί· άλλοι ερευνητές προτείνουν αυστηρότερους κανόνες.",
    "ΣΥΜΠΕΡΑΣΜΑΤΑ: Η ΈΡΕΥΝΑ ΣΥΝΕΧΊΖΕΤΑΙ. «Η γνώση είναι δύναμη», όπως λέει η γνωστή φράση, και η ευθύνη "
    "ανήκει σε όλους μας.",
]
ENGLISH_PARAGRAPHS = [
    "Academic integrity depends on trust between students and teachers. Dr. Smith argues that clear policies, "
    "e.g. on citation practice, reduce misunderstandings.",
    "Assessment design matters as much as detection. When tasks require personal reflection, students are "
    "more likely to produce original work.",
]
POLYTONIC = "Ἐν ἀρχῇ ἦν ὁ λόγος, καὶ ὁ λόγος ἦν πρὸς τὸν θεόν."


def prose_words(n: int, language: str = "en") -> str:
    """Exactly ``n`` words of synthetic prose arranged in 10-word sentences."""
    vocab_en = ("students write careful essays about history science and culture every term "
                "teachers read each draft with patience and attention").split()
    vocab_el = ("οι φοιτητές γράφουν προσεκτικά δοκίμια για την ιστορία την επιστήμη και τον πολιτισμό "
                "κάθε εξάμηνο με υπομονή και προσοχή").split()
    vocab = vocab_el if language == "el" else vocab_en
    words = [vocab[i % len(vocab)] for i in range(n)]
    out: list[str] = []
    for i, w in enumerate(words):
        if i % 10 == 0:
            w = w[:1].upper() + w[1:]
        out.append(w + ("." if (i % 10 == 9 or i == n - 1) else ""))
    return " ".join(out)


# ----------------------------------------------------------------------------- PDF


def _pdf_canvas(buf, **kw):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DejaVu", FONT_REGULAR))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", FONT_BOLD))
    return canvas.Canvas(buf, pagesize=A4, invariant=1, **kw), A4


def _wrap(text: str, width_chars: int = 85) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width_chars:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines


def _draw_paragraphs(c, size, title: str | None, paragraphs: list[str]) -> None:
    _, height = size
    y = height - 72
    if title:
        c.setFont("DejaVu-Bold", 18)
        c.drawString(72, y, title)
        y -= 36
    c.setFont("DejaVu", 11)
    for para in paragraphs:
        for line in _wrap(para):
            if y < 72:
                c.showPage()
                c.setFont("DejaVu", 11)
                y = height - 72
            c.drawString(72, y, line)
            y -= 14
        y -= 14


def build_pdf(path: Path, paragraphs: list[str], title: str | None = None, *, password: str | None = None,
              pages: int = 1) -> Path:
    buf = io.BytesIO()
    kw = {}
    if password:
        from reportlab.lib import pdfencrypt

        kw["encrypt"] = pdfencrypt.StandardEncryption(password, ownerPassword=password + "-owner", strength=128)
    c, size = _pdf_canvas(buf, **kw)
    for i in range(pages):
        _draw_paragraphs(c, size, title if i == 0 else None, paragraphs)
        c.showPage()
    c.save()
    path.write_bytes(buf.getvalue())
    return path


def build_image_only_pdf(path: Path, text_lines: list[str], *, extra_text_page: list[str] | None = None) -> Path:
    """A 'scanned' PDF: text rendered into a raster image with no text layer. Optionally a
    second page with a real text layer (to exercise PARTIAL extraction)."""
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader

    img = Image.new("L", (2480, 1200), 255)
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT_REGULAR, 64)
    y = 100
    for line in text_lines:
        draw.text((120, y), line, fill=0, font=font)
        y += 110
    png = io.BytesIO()
    img.save(png, format="PNG")
    png.seek(0)
    buf = io.BytesIO()
    c, (w, h) = _pdf_canvas(buf)
    c.drawImage(ImageReader(png), 0, h - (1200 * 72 / 300), width=w, height=1200 * 72 / 300)
    c.showPage()
    if extra_text_page:
        _draw_paragraphs(c, (w, h), None, extra_text_page)
        c.showPage()
    c.save()
    path.write_bytes(buf.getvalue())
    return path


# ----------------------------------------------------------------------------- DOCX

_FIXED_TIME = (2024, 1, 1, 0, 0, 0)
W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
R_NS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
M_NS = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _p(text: str, style: str | None = None, *, numbered: bool = False, runs: str | None = None) -> str:
    ppr = ""
    if style or numbered:
        ppr = "<w:pPr>" + (f'<w:pStyle w:val="{style}"/>' if style else "") + (
            '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>' if numbered else "") + "</w:pPr>"
    body = runs if runs is not None else f'<w:r><w:t xml:space="preserve">{_esc(text)}</w:t></w:r>'
    return f"<w:p>{ppr}{body}</w:p>"


def build_docx(path: Path, body_xml: str, *, footnotes_xml: str | None = None, extra_parts: dict | None = None,
               rels_extra: str = "", background: str | None = None) -> Path:
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        + ('<Override PartName="/word/footnotes.xml" '
           'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>'
           if footnotes_xml else "")
        + "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>'
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rIdStyles" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        + ('<Relationship Id="rIdFoot" '
           'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" '
           'Target="footnotes.xml"/>' if footnotes_xml else "")
        + rels_extra + "</Relationships>"
    )
    styles = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {W_NS}>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>'
        '<w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/>'
        '<w:pPr><w:outlineLvl w:val="1"/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="caption"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/></w:style>'
        "</w:styles>"
    )
    document = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W_NS} {R_NS} {M_NS}>'
        + (f'<w:background w:color="{background}"/>' if background else "")
        + f"<w:body>{body_xml}<w:sectPr/></w:body></w:document>"
    )
    parts = {
        "[Content_Types].xml": content_types,
        "_rels/.rels": root_rels,
        "word/_rels/document.xml.rels": doc_rels,
        "word/document.xml": document,
        "word/styles.xml": styles,
    }
    if footnotes_xml:
        parts["word/footnotes.xml"] = (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes {W_NS}>'
            '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
            f"{footnotes_xml}</w:footnotes>"
        )
    parts.update(extra_parts or {})
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in parts.items():
            info = zipfile.ZipInfo(name, date_time=_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data.encode("utf-8") if isinstance(data, str) else data)
    return path


def build_rich_docx(path: Path) -> Path:
    """Headings, Greek + English prose, a list, a table, a hyperlink, hidden text, a tracked
    deletion, OMML math, a footnote and a bibliography section."""
    body = "".join([
        _p("Εισαγωγή", "Heading1"),
        _p(GREEK_PARAGRAPHS[0]),
        _p("", runs=(
            '<w:r><w:t xml:space="preserve">Visible text </w:t></w:r>'
            '<w:r><w:rPr><w:vanish/></w:rPr><w:t xml:space="preserve">HIDDEN-RUN </w:t></w:r>'
            '<w:del w:id="1" w:author="t"><w:r><w:delText>DELETED-RUN</w:delText></w:r></w:del>'
            '<w:hyperlink r:id="rIdLink"><w:r><w:t>example link</w:t></w:r></w:hyperlink>'
            '<w:r><w:t xml:space="preserve"> ends here.</w:t></w:r>'
            '<w:r><w:footnoteReference w:id="1"/></w:r>'
        )),
        _p("Background", "Heading2"),
        _p(ENGLISH_PARAGRAPHS[0]),
        _p("First list item", "ListParagraph", numbered=True),
        _p("Second list item", "ListParagraph", numbered=True),
        "<w:tbl><w:tr>"
        f"<w:tc>{_p('Κελί Α1')}</w:tc><w:tc>{_p('Cell B1')}</w:tc>"
        "</w:tr><w:tr>"
        f"<w:tc>{_p('Κελί Α2')}</w:tc><w:tc>{_p(ENGLISH_PARAGRAPHS[1])}</w:tc>"
        "</w:tr></w:tbl>",
        _p("", runs='<m:oMath><m:r><m:t>x=∑i²+√y</m:t></m:r></m:oMath>'),
        _p("Figure 1: Sample caption", "Caption"),
        _p("Βιβλιογραφία", "Heading1"),
        _p("Smith, J. (2020). Integrity in practice. Journal of Education, 12(3), 45-67."),
        _p("Παπαδόπουλος, Γ. (2019). Ακαδημαϊκή δεοντολογία. Αθήνα: Εκδόσεις Πανεπιστημίου."),
    ])
    foot = ('<w:footnote w:id="1"><w:p><w:r><w:t xml:space="preserve">Υποσημείωση: δοκιμαστικό κείμενο '
            "υποσημείωσης.</w:t></w:r></w:p></w:footnote>")
    link = ('<Relationship Id="rIdLink" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
            'Target="https://example.org/source" TargetMode="External"/>')
    return build_docx(path, body, footnotes_xml=foot, rels_extra=link)


def build_formatting_docx(path: Path, *, background: str | None = None) -> Path:
    """Integrity-inspection fixture: white text with and without contrasting shading, tiny text,
    hidden text, a Latin letter inside a Greek word and a zero-width space."""
    body = "".join([
        _p("Η ακαδημαϊκή ακεραιότητα είναι θεμελιώδης αξία της εκπαίδευσης."),
        _p("", runs=(
            '<w:r><w:t xml:space="preserve">Normal start </w:t></w:r>'
            '<w:r><w:rPr><w:color w:val="FFFFFF"/></w:rPr><w:t xml:space="preserve">WHITE-INVISIBLE </w:t></w:r>'
            '<w:r><w:rPr><w:color w:val="FFFFFF"/><w:shd w:val="clear" w:fill="000000"/></w:rPr>'
            '<w:t xml:space="preserve">WHITE-ON-BLACK </w:t></w:r>'
            '<w:r><w:rPr><w:sz w:val="2"/></w:rPr><w:t xml:space="preserve">TINY-TEXT </w:t></w:r>'
            '<w:r><w:rPr><w:vanish/></w:rPr><w:t xml:space="preserve">HIDDEN-TEXT </w:t></w:r>'
            '<w:r><w:t xml:space="preserve">end.</w:t></w:r>'
        )),
        _p("Η γλώσσα εiναι ζωντανή και η λέξη pla\u200bgiarism είναι σπασμένη."),
    ])
    return build_docx(path, body, background=background)


def build_simple_docx(path: Path, paragraphs: list[str]) -> Path:
    return build_docx(path, "".join(_p(t) for t in paragraphs))


def build_zip_bomb_docx(path: Path, size: int = 120 * 1024 * 1024) -> Path:
    """A DOCX whose single entry decompresses to ``size`` bytes of zeros (ratio ~1000:1)."""
    build_simple_docx(path, ["placeholder"])
    with zipfile.ZipFile(path, "a", zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo("word/media/bomb.bin", date_time=_FIXED_TIME)
        info.compress_type = zipfile.ZIP_DEFLATED
        with zf.open(info, "w", force_zip64=True) as fh:
            chunk = b"\0" * (1024 * 1024)
            for _ in range(size // len(chunk)):
                fh.write(chunk)
    return path


# ----------------------------------------------------------------------------- RTF


def build_rtf_greek(path: Path) -> Path:
    """Greek via both \\ansicpg1253 byte escapes and \\u Unicode escapes, plus a heading
    style, a table and a footnote."""
    greek_cp1253 = "".join(f"\\'{b:02x}" for b in "Καλημέρα κόσμε".encode("cp1253"))
    unicode_word = "".join(f"\\u{ord(c)}?" for c in "Ελλάδα")
    rtf = (
        "{\\rtf1\\ansi\\ansicpg1253\\deff0"
        "{\\fonttbl{\\f0\\fcharset161 Times New Roman Greek;}{\\f1\\fcharset0 Arial;}}"
        "{\\stylesheet{\\s0 Normal;}{\\s1 heading 1;}}"
        "{\\info{\\author Test Author}{\\title Hidden info title}}"
        "\\pard\\s1\\f0 Τίτλος placeholder\\par"
        "\\pard\\s0\\f0 " + greek_cp1253 + ". \\f1 English sentence follows. \\f0 " + unicode_word + ".\\par"
        "\\pard Second paragraph with a footnote{\\footnote \\pard Footnote text here.}.\\par"
        "\\trowd\\cellx3000\\cellx6000\\pard\\intbl Cell one\\cell Cell two\\cell\\row"
        "\\pard After table.\\par"
        "{\\*\\generator Should not appear;}"
        "{\\pict\\pngblip 89504e47}"
        "}"
    )
    # replace the placeholder heading text with a cp1253-encoded Greek heading
    heading = "".join(f"\\'{b:02x}" for b in "Τίτλος".encode("cp1253"))
    rtf = rtf.replace("Τίτλος placeholder", heading)
    path.write_bytes(rtf.encode("ascii"))
    return path


def build_rtf_plain(path: Path, paragraphs: list[str]) -> Path:
    def enc(t: str) -> str:
        return "".join(c if ord(c) < 128 and c not in "\\{}" else f"\\u{ord(c)}?" for c in t)

    body = "".join(f"\\pard {enc(p)}\\par\n" for p in paragraphs)
    path.write_bytes(("{\\rtf1\\ansi\\deff0{\\fonttbl{\\f0 Arial;}}\n" + body + "}").encode("ascii"))
    return path
