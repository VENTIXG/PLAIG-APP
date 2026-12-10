"""Rule-based sentence segmentation for Greek and English with original offsets.

Design notes
------------
* Greek uses ``;`` (U+003B, or the canonically-equivalent U+037E GREEK QUESTION MARK) as a
  question mark. A ``;`` is treated as sentence-final only when the preceding word is in
  Greek script, so English semicolons never split sentences.
* The Greek ano teleia (U+0387 / U+00B7) is a pause, never a sentence boundary.
* Abbreviations are matched case-insensitively per language list. Titles such as "Dr." or
  "κ." never end a sentence; "etc." / "κλπ." may end one when followed by an uppercase start.
* Single uppercase initials ("J. Smith", "Γ. Παπαδόπουλος") do not end a sentence.
* Blank lines are hard boundaries.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

import regex

_GREEK_RE = regex.compile(r"\p{Greek}")

ENGLISH_NON_TERMINAL_ABBREVIATIONS = frozenset(
    """mr mrs ms dr prof sr jr st mt vs v e.g i.e cf fig figs no nos p pp vol vols ed eds
    ch chap sec al approx dept est inc ltd co corp jan feb mar apr jun jul aug sep sept oct nov dec
    u.s u.k ph.d b.a m.a b.sc m.sc gen col capt lt rev hon""".split()
)
ENGLISH_TERMINAL_ABBREVIATIONS = frozenset("etc et al".split())

GREEK_NON_TERMINAL_ABBREVIATIONS = frozenset(
    """κ κα κκ δρ καθ π.χ δηλ βλ σελ σσ αρ παρ κεφ τ.μ χλμ εκ ό.π ο.π σημ αι π.χ μ.χ π.Χ μ.Χ
    υπ λ.χ τηλ οδ αγ ν περ τομ εκδ επιμ μτφρ""".split()
)
GREEK_TERMINAL_ABBREVIATIONS = frozenset("κλπ κ.λπ κ.λ.π κ.ά κ.α κ.τ.λ κτλ".split())

_ALL_NON_TERMINAL = frozenset(
    unicodedata.normalize("NFC", a).casefold()
    for a in ENGLISH_NON_TERMINAL_ABBREVIATIONS | GREEK_NON_TERMINAL_ABBREVIATIONS
)
_ALL_TERMINAL = frozenset(
    unicodedata.normalize("NFC", a).casefold()
    for a in ENGLISH_TERMINAL_ABBREVIATIONS | GREEK_TERMINAL_ABBREVIATIONS
)

_TERMINALS = ".!?…;;‼⁇⁈⁉"
_CLOSERS = "\"'”’»)]}›"
_OPENERS = "\"'“‘«([{‹¿¡"

# token immediately before a '.' : letters, marks and internal dots ("e.g", "π.χ")
_ABBREV_TOKEN_RE = regex.compile(r"([\p{L}\p{M}]+(?:\.[\p{L}\p{M}]+)*)$")
_PREV_WORD_RE = regex.compile(r"([\p{L}\p{M}]+)\W*$")
_BLANK_LINE_RE = regex.compile(r"\n[ \t\r\f\v]*\n")
# The two look-behind searches above are anchored at the punctuation mark but scan forward from their
# start position, so searching from 0 made segmentation quadratic (Phase 5 benchmark: 26 500 words took
# 105 s). They only need the token just before the mark, so they search a bounded window. Tokens longer
# than the window are never abbreviations; a non-word run longer than it only affects the Greek ';' test.
_LOOKBACK = 256


@dataclass(frozen=True)
class SentenceSpan:
    start: int
    end: int
    text: str


def _next_non_space(text: str, i: int) -> int:
    n = len(text)
    while i < n and text[i].isspace():
        i += 1
    return i


def _starts_sentence(ch: str) -> bool:
    return ch.isupper() or ch.isdigit() or ch in _OPENERS or unicodedata.category(ch) in ("Lt",)


def _is_boundary(text: str, i: int) -> tuple[bool, int]:
    """Decide whether terminal punctuation at ``i`` ends a sentence.

    Returns ``(is_boundary, end_index)`` where ``end_index`` includes trailing closers.
    """
    n = len(text)
    ch = text[i]
    j = i + 1
    # absorb repeated terminals ("?!", "...") and closing quotes/brackets
    while j < n and text[j] in _TERMINALS:
        j += 1
    while j < n and text[j] in _CLOSERS:
        j += 1
    if j < n and not text[j].isspace():
        return False, j  # "3.14", "e.g.x", "www.site.gr"
    nxt = _next_non_space(text, j)
    at_end = nxt >= n

    if ch == ";":
        m = _PREV_WORD_RE.search(text, max(0, i - _LOOKBACK), i)
        if not m or not _GREEK_RE.search(m.group(1)):
            return False, j
    if ch == ".":
        m = _ABBREV_TOKEN_RE.search(text, max(0, i - _LOOKBACK), i)
        if m:
            token = unicodedata.normalize("NFC", m.group(1)).casefold()
            if token in _ALL_NON_TERMINAL:
                return False, j
            if len(m.group(1)) == 1 and m.group(1).isupper() and not at_end:
                return False, j  # initial
            if token in _ALL_TERMINAL:
                return (at_end or _starts_sentence(text[nxt])), j
    if at_end:
        return True, j
    return _starts_sentence(text[nxt]) or text[nxt] in "-–—•", j


def segment_sentences(text: str, base_offset: int = 0) -> list[SentenceSpan]:
    """Split ``text`` into sentences. Offsets are relative to the original text plus
    ``base_offset``; leading/trailing whitespace is excluded from each span."""
    spans: list[SentenceSpan] = []
    n = len(text)
    hard_breaks = {m.start() for m in _BLANK_LINE_RE.finditer(text)}
    start = 0
    i = 0
    while i < n:
        ch = text[i]
        cut_at: int | None = None
        if ch in _TERMINALS:
            ok, end = _is_boundary(text, i)
            if ok:
                cut_at = end
            else:
                i = max(i + 1, end)
                continue
        elif i in hard_breaks:
            cut_at = i
        if cut_at is not None:
            _append(spans, text, start, cut_at, base_offset)
            start = cut_at
            i = max(cut_at, i + 1)  # always make progress
            continue
        i += 1
    _append(spans, text, start, n, base_offset)
    return spans


def _append(spans: list[SentenceSpan], text: str, s: int, e: int, base: int) -> None:
    while s < e and text[s].isspace():
        s += 1
    while e > s and text[e - 1].isspace():
        e -= 1
    if e > s:
        spans.append(SentenceSpan(s + base, e + base, text[s:e]))
