"""Document integrity inspection: observable text and formatting signals, with evidence.

Every flag records WHAT was observed (offsets into layer-B text, code points, formatting
attributes) and lists common legitimate explanations. Flags are signals for a human reviewer:
they are never interpreted as intent, misconduct or evasion, and they are completely
independent of similarity and AI-writing scores.

Checks
* ZERO_WIDTH_CHARACTERS       U+200B/200C/200D/2060/FEFF (not at text start)/00AD/180E.
* BIDI_CONTROL_CHARACTERS     U+202A–202E, U+2066–2069, U+200E/200F.
* UNUSUAL_WHITESPACE          whitespace other than space/tab/newline (NBSP is reported separately
                              and only when it is a large share of all spaces).
* REPLACEMENT_CHARACTERS      U+FFFD and Private Use Area code points (usually extraction or font
                              mapping problems, also produced by storage sanitisation).
* CONFUSABLE_CHARACTERS       a word written mainly in one script containing a character of
                              another script that is visually confusable with a character of the
                              main script, per Unicode UTS #39 confusables.txt (bundled, v18.0.0).
* MIXED_SCRIPT_WORD           a word mixing scripts without a confusable explanation (informational).
* HIDDEN_TEXT                 DOCX runs formatted as hidden (w:vanish) — present in the extracted
                              text but not displayed.
* WHITE_TEXT                  DOCX runs coloured white; evidence states run shading/highlight and
                              page background so the reviewer can judge visibility.
* TINY_TEXT                   DOCX runs with font size below 2 pt.
* TRACKED_CHANGES             DOCX revision marks (informational).

Not implemented (reported in ``coverage``): rendering-based comparison of visible and extracted
text for PDF (text render modes, clipping, overlapping glyphs) and image-based checks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import regex

INSPECTOR_VERSION = "integrity-1"
CONFUSABLES_PATH = Path(__file__).parent / "data" / "confusables.txt"

_ZERO_WIDTH = {0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x00AD, 0x180E}
_BIDI = set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A)) | {0x200E, 0x200F}
_ORDINARY_SPACE = {" ", "\t", "\n", "\r", "\f"}
_WORD_RE = regex.compile(r"[\p{L}\p{M}]+")
_SCRIPTS = ("Latin", "Greek", "Cyrillic")
_SCRIPT_RE = {s: regex.compile(rf"\p{{Script={s}}}") for s in _SCRIPTS}


@dataclass
class Flag:
    code: str
    severity: str  # info | review
    start: int | None
    end: int | None
    count: int
    evidence: dict
    explanation: str
    legitimate_explanations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class BlockInfo:
    start: int
    end: int
    block_type: str
    metadata: dict


@lru_cache(maxsize=1)
def confusables() -> dict[str, str]:
    """Map from a single source character to its UTS #39 prototype (skeleton) string."""
    out: dict[str, str] = {}
    for line in CONFUSABLES_PATH.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(";")]
        src = "".join(chr(int(x, 16)) for x in parts[0].split())
        if len(src) == 1:
            out[src] = "".join(chr(int(x, 16)) for x in parts[1].split())
    return out


@lru_cache(maxsize=1)
def confusables_version() -> str:
    for line in CONFUSABLES_PATH.read_text(encoding="utf-8").splitlines()[:12]:
        if line.startswith("# Version:"):
            return line.split(":", 1)[1].strip()
    return "unknown"


@lru_cache(maxsize=1)
def _skeleton_scripts() -> dict[str, set[str]]:
    """prototype -> scripts having a character with that prototype (including the prototype itself)."""
    table: dict[str, set[str]] = {}
    for src, proto in confusables().items():
        sc = script_of(src)
        if sc:
            table.setdefault(proto, set()).add(sc)
        if len(proto) == 1:
            psc = script_of(proto)
            if psc:
                table.setdefault(proto, set()).add(psc)
    return table


def script_of(ch: str) -> str | None:
    for name, rx in _SCRIPT_RE.items():
        if rx.match(ch):
            return name
    return None


def _runs(positions: list[int]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for p in positions:
        if out and out[-1][1] == p:
            out[-1] = (out[-1][0], p + 1)
        else:
            out.append((p, p + 1))
    return out


def _codepoints(text: str, positions: list[int], limit: int = 50) -> dict[str, int]:
    counts: dict[str, int] = {}
    for p in positions:
        key = f"U+{ord(text[p]):04X}"
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1])[:limit])


def _span_flag(code, severity, text, positions, explanation, legit, extra=None) -> Flag:
    runs = _runs(positions)
    ev = {"code_points": _codepoints(text, positions), "spans": [list(r) for r in runs[:200]],
          "span_count": len(runs)}
    if extra:
        ev.update(extra)
    return Flag(code, severity, runs[0][0], runs[-1][1], len(positions), ev, explanation, legit)


def inspect_text(text: str) -> list[Flag]:
    flags: list[Flag] = []
    zw, bidi, ws, nbsp, repl = [], [], [], [], []
    ordinary_spaces = 0
    for i, ch in enumerate(text):
        cp = ord(ch)
        if cp in _ZERO_WIDTH and not (cp == 0xFEFF and i == 0):
            zw.append(i)
        elif cp in _BIDI:
            bidi.append(i)
        elif ch == " ":
            ordinary_spaces += 1
        elif ch == " ":
            nbsp.append(i)
        elif ch.isspace() and ch not in _ORDINARY_SPACE:
            ws.append(i)
        elif cp == 0xFFFD or 0xE000 <= cp <= 0xF8FF or 0xF0000 <= cp <= 0x10FFFD:
            repl.append(i)
    if zw:
        flags.append(_span_flag(
            "ZERO_WIDTH_CHARACTERS", "review", text, zw,
            "Invisible zero-width or soft-hyphen characters are present. They do not change the visible text "
            "but split words for naive text comparison (normalization removes them before matching).",
            ["soft hyphens inserted by word processors for hyphenation", "joiners required by some scripts",
             "text copied from web pages or PDFs"]))
    if bidi:
        flags.append(_span_flag(
            "BIDI_CONTROL_CHARACTERS", "review", text, bidi,
            "Bidirectional formatting controls are present; they can change the displayed order of characters.",
            ["text containing right-to-left scripts (Arabic, Hebrew)", "copied web content"]))
    if ws:
        flags.append(_span_flag(
            "UNUSUAL_WHITESPACE", "info", text, ws,
            "Whitespace characters other than ordinary spaces, tabs and line breaks are present.",
            ["typographic spacing (thin / em / en spaces)", "line or paragraph separators from conversions",
             "text pasted from typeset documents"]))
    total_spaces = ordinary_spaces + len(nbsp)
    if nbsp and total_spaces and len(nbsp) / total_spaces >= 0.2:
        flags.append(_span_flag(
            "NON_BREAKING_SPACE_SHARE", "info", text, nbsp,
            "A large share of spaces are non-breaking spaces.",
            ["typographic conventions (e.g. before units or after short words)", "word-processor auto-format"],
            {"share_of_spaces": round(len(nbsp) / total_spaces, 3)}))
    if repl:
        flags.append(_span_flag(
            "REPLACEMENT_CHARACTERS", "info", text, repl,
            "Unicode replacement characters or private-use code points are present; the extracted text may not "
            "match what is displayed.",
            ["fonts without a Unicode mapping (symbols, equations)", "OCR or PDF extraction errors",
             "control characters replaced during storage"]))
    flags.extend(_script_checks(text))
    return flags


def _script_checks(text: str) -> list[Flag]:
    conf = confusables()
    table = _skeleton_scripts()
    conf_pos: list[int] = []
    conf_detail: list[dict] = []
    mixed_pos: list[int] = []
    mixed_words = 0
    skipped_short = 0
    for m in _WORD_RE.finditer(text):
        word = m.group()
        letters = [(m.start() + i, ch, script_of(ch)) for i, ch in enumerate(word) if ch.isalpha()]
        scripts = {sc for _, _, sc in letters if sc}
        if len(scripts) < 2:
            continue
        counts = {sc: sum(1 for _, _, s in letters if s == sc) for sc in scripts}
        main = max(sorted(scripts), key=lambda s: counts[s])
        minority = [(p, ch, sc) for p, ch, sc in letters if sc and sc != main]
        suspicious = []
        for p, ch, sc in minority:
            proto = conf.get(ch, ch)
            if main in table.get(proto, set()) or (len(proto) == 1 and script_of(proto) == main):
                suspicious.append((p, ch, sc, proto))
        if suspicious and len(suspicious) == len(minority):
            for p, ch, sc, proto in suspicious:
                conf_pos.append(p)
                if len(conf_detail) < 100:
                    conf_detail.append({"offset": p, "code_point": f"U+{ord(ch):04X}", "script": sc,
                                        "word_script": main, "prototype": [f"U+{ord(c):04X}" for c in proto]})
        else:
            # units and symbols such as "μm", "kΩ", single Greek letters in formulas
            if len(minority) == 1 and len(word) <= 4:
                skipped_short += 1
                continue
            mixed_words += 1
            mixed_pos.extend(p for p, _, _ in minority)
    flags: list[Flag] = []
    if conf_pos:
        flags.append(_span_flag(
            "CONFUSABLE_CHARACTERS", "review", text, sorted(conf_pos),
            "Words written mainly in one script contain characters from another script that look the same "
            "(Unicode UTS #39 confusables). Text comparison is affected; the visible text looks unchanged.",
            ["keyboard layout switching while typing Greek and English", "OCR misrecognition",
             "copy-paste from sources using different encodings"],
            {"characters": conf_detail, "confusables_version": confusables_version()}))
    if mixed_pos:
        flags.append(_span_flag(
            "MIXED_SCRIPT_WORD", "info", text, sorted(mixed_pos),
            "Words combine letters from different scripts without a confusable-character explanation.",
            ["scientific notation and units", "brand names and transliterations", "Greeklish"],
            {"words": mixed_words, "short_symbol_words_skipped": skipped_short}))
    return flags


def inspect_blocks(blocks: list[BlockInfo], version_metadata: dict | None = None) -> list[Flag]:
    """Formatting checks from extraction metadata (DOCX). Block-relative spans are converted to
    layer-B offsets."""
    flags: list[Flag] = []
    hidden: list[list[int]] = []
    white: list[dict] = []
    tiny: list[dict] = []
    tracked = {"insertions": 0, "deletions": 0}
    for b in blocks:
        md = b.metadata or {}
        for s, e in md.get("hidden_text_spans", []):
            hidden.append([b.start + s, b.start + e])
        ev_by_span = {(ev["start"], ev["end"]): ev for ev in md.get("white_text_evidence", [])}
        for s, e in md.get("white_text_spans", []):
            ev = ev_by_span.get((s, e), {})
            white.append({"start": b.start + s, "end": b.start + e, "color": "FFFFFF",
                          "run_shading_fill": ev.get("run_shading_fill"), "run_highlight": ev.get("run_highlight"),
                          "rendering_attributes_recorded": bool(ev)})
        for ev in md.get("tiny_text_evidence", []):
            tiny.append({"start": b.start + ev["start"], "end": b.start + ev["end"], "size_pt": ev.get("size_pt")})
        tc = md.get("tracked_changes") or {}
        tracked["insertions"] += int(tc.get("insertions", 0))
        tracked["deletions"] += int(tc.get("deletions", 0))
    background = (version_metadata or {}).get("page_background")
    if hidden:
        flags.append(Flag(
            "HIDDEN_TEXT", "review", hidden[0][0], hidden[-1][1], sum(e - s for s, e in hidden),
            {"spans": hidden[:200], "span_count": len(hidden), "formatting": "w:vanish"},
            "Text formatted as hidden is part of the extracted text but is not displayed or printed by default.",
            ["notes or instructions hidden by the author", "template placeholders", "accessibility metadata"]))
    if white:
        bg = (background or {}).get("color")
        visible_on = []
        for w in white:
            fill = w["run_shading_fill"]
            hl = w["run_highlight"]
            has_contrast = (fill not in (None, "", "AUTO", "FFFFFF")) or (hl not in (None, "", "none", "white"))
            w["contrasting_run_background"] = has_contrast
            if not has_contrast:
                visible_on.append(w)
        if visible_on:
            flags.append(Flag(
                "WHITE_TEXT", "review", visible_on[0]["start"], visible_on[-1]["end"],
                sum(w["end"] - w["start"] for w in visible_on),
                {"runs": visible_on[:200], "run_count": len(visible_on), "page_background": background,
                 "page_background_color": bg,
                 "rendering_note": ("white text without contrasting run shading/highlight; visible only if the page "
                                    "or table-cell background is dark (table-cell shading is not evaluated)")},
                "Text is coloured white with no contrasting run background recorded; on a white page it would not "
                "be visible.",
                ["text on dark table cells or shapes", "design elements in templates"]))
    if tiny:
        flags.append(Flag(
            "TINY_TEXT", "review", tiny[0]["start"], tiny[-1]["end"], sum(t["end"] - t["start"] for t in tiny),
            {"runs": tiny[:200], "run_count": len(tiny), "threshold_pt": 2},
            "Text is formatted with a font size below 2 pt and would be practically invisible.",
            ["spacing characters sized down for layout", "template artifacts"]))
    if tracked["insertions"] or tracked["deletions"]:
        flags.append(Flag(
            "TRACKED_CHANGES", "info", None, None, tracked["insertions"] + tracked["deletions"], tracked,
            "The document contains tracked revisions. Insertions are part of the extracted text; deletions are not.",
            ["normal collaborative editing", "teacher or peer feedback"]))
    return flags


COVERAGE = {
    "text_characters": "implemented",
    "confusables_uts39": "implemented",
    "docx_hidden_white_tiny_text": "implemented",
    "docx_table_cell_and_shape_backgrounds": "not_implemented",
    "pdf_render_mode_and_visibility_comparison": "not_implemented",
    "image_and_ocr_comparison": "not_implemented",
}


def inspect(text: str, blocks: list[BlockInfo], version_metadata: dict | None = None,
            source_format: str | None = None) -> dict:
    flags = inspect_text(text) + inspect_blocks(blocks, version_metadata)
    coverage = dict(COVERAGE)
    if source_format != "docx":
        coverage["docx_hidden_white_tiny_text"] = "not_applicable"
        coverage["docx_table_cell_and_shape_backgrounds"] = "not_applicable"
    if source_format != "pdf":
        coverage["pdf_render_mode_and_visibility_comparison"] = "not_applicable"
    return {"inspector_version": INSPECTOR_VERSION, "confusables_version": confusables_version(),
            "flags": [f.to_dict() for f in flags], "coverage": coverage,
            "interpretation": ("Flags are observations for human review. They do not establish intent or "
                               "misconduct and do not affect similarity or AI-writing results.")}
