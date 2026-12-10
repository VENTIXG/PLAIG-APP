"""Citation and quotation recognition (rule-based, Greek and English) and match attribution.

Everything here operates on layer-B text and returns layer-B offsets. Recognition is
heuristic and deliberately conservative: every annotation carries a ``kind`` and a
``confidence`` label ("high" | "medium" | "low"), and the association between a match and a
nearby citation is reported as a state — never as proof that the citation refers to the
matched source.

Citation styles recognised
* Author–date parenthetical (APA / Harvard / Chicago author-date):
  ``(Smith, 2020)``, ``(Smith & Jones, 2019, p. 4)``, ``(Smith et al. 2018)``,
  ``(Παπαδόπουλος, 2018)``, ``(Παπαδόπουλος κ.ά., 2019, σ. 12)``, ``(Smith, 2020; Brown, 2019)``.
* Author–date narrative: ``Smith (2020)``, ``Smith and Jones (2019)``, ``Παπαδόπουλος (2018)``.
* MLA author–page: ``(Smith 45)``, ``(Smith 45-46)``.
* Numeric (IEEE / Vancouver): ``[1]``, ``[1, 3]``, ``[2–5]``; parenthetical ``(1)`` only with
  low confidence (enumerations look identical).
* Notes (Chicago notes–bibliography): superscript digits after a word (``text.¹²``) and DOCX
  footnote/endnote references recorded by extraction.
* DOI strings and doi.org URLs.

Quotations recognised: straight double quotes, curly “…” and ‘…’ (apostrophes inside words are
not treated as quote marks), Greek/French guillemets «…» with nested “…” or ‹…›, German-style
„…“, and block quotations supplied by the caller (e.g. indented blocks). Unclosed quotation
marks produce an ``unclosed`` annotation with low confidence.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

import regex

RECOGNIZER_VERSION = "cite-1"

# ----------------------------------------------------------------------------- citations

_NAME = r"(?:\p{Lu}[\p{L}\p{M}'’\-]+(?:\s+(?:van|von|de|der|du|da|di|le|la)\s+\p{Lu}[\p{L}\p{M}'’\-]+)?)"
_YEAR = r"(?:1[5-9]\d\d|20\d\d)[a-z]?|n\.d\.|χ\.χ\.|in press|υπό έκδοση"
_ETAL = r"(?:et\s+al\.?|κ\.ά\.?|κ\.\s?ά\.?|και\s+συν\.?)"
_AND = r"(?:&|and|και|\+)"
_AUTHORS = rf"{_NAME}(?:\s*,?\s*{_ETAL})?(?:\s*,?\s*{_AND}\s*{_NAME}|\s*,\s*{_NAME})*(?:\s*,?\s*{_ETAL})?"
_PAGE = r"(?:p{1,2}\.|σ{1,2}\.|σελ\.|para\.|chap\.|κεφ\.)\s*\d+(?:\s*[-–]\s*\d+)?"
_PREFIX = r"(?:see\s+|βλ\.\s+|cf\.\s+|πρβλ\.\s+)?"
_ONE_AD = rf"{_PREFIX}{_AUTHORS}\s*,?\s*(?:{_YEAR})(?:\s*,\s*(?:{_YEAR}))*(?:\s*,\s*{_PAGE})?"

PAREN_AUTHOR_DATE = regex.compile(rf"\(\s*{_ONE_AD}(?:\s*;\s*{_ONE_AD})*\s*\)", regex.V1)
NARRATIVE_AUTHOR_DATE = regex.compile(
    rf"\b{_AUTHORS}\s*\(\s*(?:{_YEAR})(?:\s*,\s*{_PAGE})?\s*\)", regex.V1)
MLA = regex.compile(rf"\(\s*{_NAME}(?:\s+{_AND}\s+{_NAME})?\s+\d+(?:\s*[-–]\s*\d+)?\s*\)", regex.V1)
NUMERIC_BRACKET = regex.compile(r"\[\s*\d{1,4}(?:\s*[-–,]\s*\d{1,4})*\s*\]")
NUMERIC_PAREN = regex.compile(r"(?<=\p{L}[\p{P}]?\s?)\(\s*\d{1,3}(?:\s*[-–,]\s*\d{1,3})*\s*\)", regex.V1)
SUPERSCRIPT_NOTE = regex.compile(r"(?<=[\p{L}\p{P}])[¹²³⁴⁵⁶⁷⁸⁹⁰]+", regex.V1)
DOI = regex.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?\b10\.\d{4,9}/[^\s\"<>]+", regex.IGNORECASE)

_YEAR_RE = regex.compile(r"(?:1[5-9]\d\d|20\d\d)")
_NAME_RE = regex.compile(_NAME, regex.V1)
_STOP_NAMES = {"see", "cf", "in", "the", "and", "και", "βλ", "πρβλ", "et", "al", "p", "pp", "σ", "σελ"}

BIBLIOGRAPHY_HEADINGS = {
    "references", "reference list", "bibliography", "works cited", "literature cited", "sources",
    "cited works", "sources cited", "βιβλιογραφία", "αναφορές", "βιβλιογραφικές αναφορές", "πηγές",
    "παραπομπές", "ελληνική βιβλιογραφία", "ξενόγλωσση βιβλιογραφία", "ξένη βιβλιογραφία",
}


def _fold(s: str) -> str:
    d = unicodedata.normalize("NFD", s.casefold())
    return unicodedata.normalize("NFC", "".join(c for c in d if unicodedata.category(c) != "Mn"))


def is_bibliography_heading(line: str) -> bool:
    key = _fold(line.strip().rstrip(":.").strip())
    return key in {_fold(h) for h in BIBLIOGRAPHY_HEADINGS}


@dataclass
class Citation:
    kind: str  # author_date | narrative | mla | numeric | numeric_paren | note | doi | footnote_ref
    start: int
    end: int
    confidence: str
    authors: list[str] = field(default_factory=list)
    years: list[str] = field(default_factory=list)
    numbers: list[str] = field(default_factory=list)
    doi: str | None = None

    def to_dict(self) -> dict:
        return {"kind": self.kind, "start": self.start, "end": self.end, "confidence": self.confidence,
                "authors": self.authors, "years": self.years, "numbers": self.numbers, "doi": self.doi}


def _authors_of(s: str) -> list[str]:
    out = []
    for m in _NAME_RE.finditer(s):
        n = m.group()
        if _fold(n).strip(".") in _STOP_NAMES:
            continue
        out.append(n)
    return out[:10]


def find_citations(text: str) -> list[Citation]:
    found: list[Citation] = []

    def taken(s: int, e: int) -> bool:
        return any(c.start < e and s < c.end for c in found)

    for m in PAREN_AUTHOR_DATE.finditer(text):
        found.append(Citation("author_date", m.start(), m.end(), "high", _authors_of(m.group()),
                              _YEAR_RE.findall(m.group())))
    for m in NARRATIVE_AUTHOR_DATE.finditer(text):
        if not taken(m.start(), m.end()):
            found.append(Citation("narrative", m.start(), m.end(), "high", _authors_of(m.group()),
                                  _YEAR_RE.findall(m.group())))
    for m in MLA.finditer(text):
        if not taken(m.start(), m.end()):
            found.append(Citation("mla", m.start(), m.end(), "medium", _authors_of(m.group()), [],
                                  regex.findall(r"\d+", m.group())))
    for m in NUMERIC_BRACKET.finditer(text):
        if not taken(m.start(), m.end()):
            found.append(Citation("numeric", m.start(), m.end(), "high", numbers=regex.findall(r"\d+", m.group())))
    for m in NUMERIC_PAREN.finditer(text):
        if not taken(m.start(), m.end()):
            found.append(Citation("numeric_paren", m.start(), m.end(), "low",
                                  numbers=regex.findall(r"\d+", m.group())))
    for m in SUPERSCRIPT_NOTE.finditer(text):
        if not taken(m.start(), m.end()):
            found.append(Citation("note", m.start(), m.end(), "medium"))
    for m in DOI.finditer(text):
        end = m.end()
        while end > m.start() and text[end - 1] in ".,;:)]":
            end -= 1
        if not taken(m.start(), end):
            doi = regex.search(r"10\.\d{4,9}/\S+", text[m.start():end])
            found.append(Citation("doi", m.start(), end, "high", doi=doi.group() if doi else None))
    found.sort(key=lambda c: (c.start, c.end))
    return found


# ----------------------------------------------------------------------------- quotations

_PAIRS = {"“": "”", "«": "»", "„": "“", "‹": "›", "‘": "’", "‚": "‘"}
_SYMMETRIC = {'"'}


@dataclass
class Quotation:
    start: int  # offset of the opening mark
    end: int  # offset just after the closing mark (or end of paragraph when unclosed)
    kind: str  # straight | curly_double | curly_single | guillemet | low9 | block | unclosed
    depth: int
    confidence: str

    @property
    def inner(self) -> tuple[int, int]:
        if self.kind == "block":
            return self.start, self.end
        return self.start + 1, (self.end - 1 if self.kind != "unclosed" else self.end)

    def to_dict(self) -> dict:
        return {"kind": self.kind, "start": self.start, "end": self.end, "depth": self.depth,
                "confidence": self.confidence}


def _in_word(text: str, i: int) -> bool:
    prev = text[i - 1] if i > 0 else " "
    nxt = text[i + 1] if i + 1 < len(text) else " "
    return prev.isalnum() and nxt.isalnum()


def find_quotations(text: str, block_quotes: list[tuple[int, int]] | None = None) -> list[Quotation]:
    """Stack-based quotation scanner. Paragraph breaks (blank lines) close nothing but reset
    unmatched openers into ``unclosed`` annotations ending at the paragraph break."""
    out: list[Quotation] = []
    kinds = {"“": "curly_double", "«": "guillemet", "„": "low9", "‹": "guillemet", "‘": "curly_single",
             "‚": "low9", '"': "straight"}
    stack: list[tuple[str, int]] = []

    def flush(at: int) -> None:
        while stack:
            ch, pos = stack.pop()
            out.append(Quotation(pos, at, "unclosed", len(stack), "low"))

    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "\n" and i + 1 < n and text[i + 1] == "\n":
            flush(i)
        elif ch in _SYMMETRIC:
            if stack and stack[-1][0] == ch:
                _, pos = stack.pop()
                out.append(Quotation(pos, i + 1, kinds[ch], len(stack), "high"))
            else:
                stack.append((ch, i))
        elif ch in ("’", "'") and _in_word(text, i):
            pass  # apostrophe inside a word (don't, Κ’σαι)
        elif ch == "'":
            pass  # straight single quotes are too ambiguous with apostrophes to pair reliably
        elif ch in _PAIRS.values() and any(_PAIRS.get(o) == ch for o, _ in stack):
            # close the innermost matching opener; anything opened after it is unclosed
            while stack:
                o, pos = stack.pop()
                if _PAIRS.get(o) == ch:
                    out.append(Quotation(pos, i + 1, kinds[o], len(stack), "high"))
                    break
                out.append(Quotation(pos, i, "unclosed", len(stack), "low"))
        elif ch in _PAIRS:
            stack.append((ch, i))
        i += 1
    flush(n)
    for s, e in block_quotes or []:
        out.append(Quotation(s, e, "block", 0, "medium"))
    out.sort(key=lambda q: (q.start, -q.end))
    return out


# ----------------------------------------------------------------------------- association


@dataclass
class Attribution:
    quote_status: str  # quoted | partially_quoted | not_quoted | uncertain
    citation_status: str  # cited_nearby | not_detected
    citation_association: str  # consistent | inconsistent | unverifiable | none
    group: int  # 1..5 (see MATCH_GROUPS)
    citation_indexes: list[int]
    quotation_indexes: list[int]
    reasons: list[str]


MATCH_GROUPS = {
    1: "citation and quotation not detected",
    2: "citation detected, quotation not detected",
    3: "quotation detected, citation not detected",
    4: "citation and quotation detected",
    5: "attribution uncertain",
}

CITATION_WINDOW_CHARS = 200


def _paragraph_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    ps = text.rfind("\n\n", 0, start)
    pe = text.find("\n\n", end)
    return (0 if ps < 0 else ps + 2), (len(text) if pe < 0 else pe)


def attribute(text: str, start: int, end: int, citations: list[Citation], quotations: list[Quotation], *,
              source_authors: list[str] | None = None, source_year: int | None = None,
              footnote_ref_positions: list[int] | None = None) -> Attribution:
    """Classify one matched passage ``text[start:end]`` into a match group.

    * Quoted: >= 90% of the passage's non-space characters lie inside closed quotations.
      Partially quoted (10–90%) or inside an unclosed quotation → uncertain.
    * Cited nearby: a citation in the same paragraph that starts inside the passage, or within
      ``CITATION_WINDOW_CHARS`` after it, or a narrative citation up to the same distance before
      it. Proximity does NOT prove the citation refers to the matched source.
    * Association with the matched source: author surname or year agree with the source's
      recorded metadata → consistent; both are known and neither agrees → inconsistent
      (group 5); numeric/note citations or missing metadata → unverifiable.
    """
    reasons: list[str] = []
    span_chars = [i for i in range(start, end) if not text[i].isspace()]
    total = len(span_chars) or 1
    closed = [q for q in quotations if q.kind != "unclosed"]
    q_idx: list[int] = []
    inside = 0
    unclosed_overlap = False
    for idx, q in enumerate(quotations):
        a, b = q.inner
        if a < end and start < b:
            q_idx.append(idx)
            if q.kind == "unclosed":
                unclosed_overlap = True
    if closed:
        covered = [False] * (end - start)
        for q in closed:
            a, b = q.inner
            for i in range(max(a, start), min(b, end)):
                covered[i - start] = True
        inside = sum(1 for i in span_chars if covered[i - start])
    frac = inside / total
    if frac >= 0.9:
        quote_status = "quoted"
    elif unclosed_overlap:
        quote_status = "uncertain"
        reasons.append("unclosed_quotation")
    elif frac > 0.1:
        quote_status = "partially_quoted"
        reasons.append("partially_quoted")
    else:
        quote_status = "not_quoted"

    pa, pb = _paragraph_bounds(text, start, end)
    c_idx: list[int] = []
    for idx, c in enumerate(citations):
        if c.start < pa or c.start >= pb:
            continue
        if start <= c.start <= end + CITATION_WINDOW_CHARS:
            c_idx.append(idx)
        elif c.kind == "narrative" and start - CITATION_WINDOW_CHARS <= c.end <= start + 1:
            c_idx.append(idx)
    for pos in footnote_ref_positions or []:
        if pa <= pos < pb and start <= pos <= end + CITATION_WINDOW_CHARS:
            reasons.append("footnote_reference_nearby")
    cited = bool(c_idx) or "footnote_reference_nearby" in reasons
    citation_status = "cited_nearby" if cited else "not_detected"

    association = "none"
    if cited:
        association = "unverifiable"
        known_authors = [_fold(a) for a in (source_authors or []) if a]
        consistent = inconsistent = False
        for idx in c_idx:
            c = citations[idx]
            if c.authors and known_authors:
                cited_names = {_fold(a) for a in c.authors}
                if any(any(n in a.split() or a.endswith(n) for a in known_authors) for n in cited_names):
                    consistent = True
                else:
                    inconsistent = True
            if c.years and source_year:
                if str(source_year) in [y[:4] for y in c.years]:
                    consistent = True
                elif not c.authors:
                    inconsistent = True
        if consistent:
            association = "consistent"
        elif inconsistent:
            association = "inconsistent"
            reasons.append("citation_does_not_match_source_metadata")
        if any(citations[i].confidence == "low" for i in c_idx) and association != "consistent":
            reasons.append("low_confidence_citation")

    if quote_status in ("uncertain", "partially_quoted") or association == "inconsistent" or \
            (cited and "low_confidence_citation" in reasons):
        group = 5
    elif quote_status == "quoted" and cited:
        group = 4
    elif quote_status == "quoted":
        group = 3
    elif cited:
        group = 2
    else:
        group = 1
    return Attribution(quote_status, citation_status, association, group, c_idx, q_idx, reasons)
