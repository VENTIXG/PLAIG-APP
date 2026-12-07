"""Lightweight, dependency-free language identification for the Phase 1 target languages.

Scope: distinguish Greek (``el``), English (``en``), Greeklish — Greek written in Latin
script (``el-Latn``) — and everything else (``und``). It combines Unicode script ratios with
function-word coverage profiles. It is NOT a general-purpose identifier: other Latin-script
languages are reported as ``und`` with ``script="Latin"``.

The returned ``confidence`` is a heuristic score in [0, 1] describing how strongly the
evidence supports the label. It is not a calibrated probability, and it is entirely
independent of any AI-writing-detection confidence.
"""

from __future__ import annotations

import unicodedata
from dataclasses import asdict, dataclass, field

import regex

from .segmentation import segment_sentences
from .tokenize import iter_words

METHOD = "script-ratio+function-words/v1"

MIN_LETTERS = 20
MIN_WORDS = 4
MIXED_SECONDARY_SHARE = 0.15

_GREEK = regex.compile(r"\p{Greek}")
_LATIN = regex.compile(r"\p{Latin}")
_LETTER = regex.compile(r"\p{L}")

ENGLISH_FUNCTION_WORDS = frozenset(
    """the of and to in a is that for it as was with be by on not he i this are or his from at which
    but have an they you were her she there been one all we their has would when if so no what can
    more will its also into only other than then these may such some our them about out should could
    who how do does did any between because over while those under through being each most both very
    where after before same must however therefore although""".split()
)
GREEK_FUNCTION_WORDS = frozenset(
    unicodedata.normalize("NFC", w)
    for w in """και να το η ο της του την των σε με για που από στο στη στην στον στα στις στους είναι
    δεν θα οι τα τις τον ένα μια ένας ως αλλά ότι όπως ή αν μας σας τους μου σου του επίσης όμως
    πολύ πιο κάθε μόνο ενώ όταν γιατί επειδή ήταν έχει έχουν μπορεί πρέπει αυτό αυτή αυτός αυτά
    οποίο οποία οποίος μεταξύ προς κατά μετά πριν χωρίς""".split()
)
GREEKLISH_WORDS = frozenset(
    """kai einai ta tou tis ton na den tha gia pou apo sto sti stin ston stous ena mia enas alla oti
    poly polu kati ego egw emeis eseis aftos autos auti afti afto auto mas sas tous otan giati
    epeidi omws omos dhladh dhladi diladi opws opos kala nai oxi ohi exei exw exo eimai eisai htan
    itan kanw kano thelw thelo mporw mporo prepei kalimera kalispera eyxaristw euxaristw efxaristo
    pws pos simera avrio xthes twra tora edw edo ekei mou sou""".split()
)


def _fold(word: str) -> str:
    decomposed = unicodedata.normalize("NFD", word.casefold())
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn")


_GREEK_FUNCTION_FOLDED = frozenset(_fold(w) for w in GREEK_FUNCTION_WORDS)


@dataclass
class LanguageResult:
    language: str  # "el" | "en" | "el-Latn" | "und"
    confidence: float
    script: str  # "Greek" | "Latin" | "Mixed" | "Other" | "None"
    insufficient_text: bool
    word_count: int
    letter_count: int
    evidence: dict[str, float] = field(default_factory=dict)
    method: str = METHOD

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LanguageProfile:
    """Document-level language summary aggregated over sentences."""

    primary_language: str
    confidence: float
    is_mixed: bool
    insufficient_text: bool
    distribution: dict[str, int]  # language -> word count
    script: str
    word_count: int
    method: str = METHOD

    def to_dict(self) -> dict:
        return asdict(self)


def identify_language(text: str) -> LanguageResult:
    words = [w for _, _, w in iter_words(text)]
    letters = _LETTER.findall(text)
    n_letters = len(letters)
    n_words = len(words)
    if n_letters < MIN_LETTERS or n_words < MIN_WORDS:
        return LanguageResult("und", 0.0, "None" if n_letters == 0 else "Other", True, n_words, n_letters)

    greek = sum(1 for c in letters if _GREEK.match(c))
    latin = sum(1 for c in letters if _LATIN.match(c))
    greek_ratio = greek / n_letters
    latin_ratio = latin / n_letters
    reliability = min(1.0, 0.5 + n_words / 60)
    evidence: dict[str, float] = {"greek_script_ratio": round(greek_ratio, 3),
                                  "latin_script_ratio": round(latin_ratio, 3)}

    if greek_ratio >= 0.6:
        folded = [_fold(w) for w in words if _GREEK.search(w)]
        coverage = sum(1 for w in folded if w in _GREEK_FUNCTION_FOLDED) / max(1, len(folded))
        evidence["greek_function_word_coverage"] = round(coverage, 3)
        conf = greek_ratio * reliability * (0.85 + min(0.15, coverage))
        return LanguageResult("el", round(min(conf, 1.0), 3), "Greek", False, n_words, n_letters, evidence)

    if latin_ratio >= 0.6:
        lowered = [w.casefold() for w in words if _LATIN.search(w)]
        en_cov = sum(1 for w in lowered if w in ENGLISH_FUNCTION_WORDS) / max(1, len(lowered))
        gl_cov = sum(1 for w in lowered if w in GREEKLISH_WORDS) / max(1, len(lowered))
        evidence["english_function_word_coverage"] = round(en_cov, 3)
        evidence["greeklish_word_coverage"] = round(gl_cov, 3)
        if gl_cov >= 0.08 and gl_cov > en_cov:
            conf = latin_ratio * reliability * min(1.0, gl_cov / 0.25)
            return LanguageResult("el-Latn", round(conf, 3), "Latin", False, n_words, n_letters, evidence)
        if en_cov >= 0.12:
            conf = latin_ratio * reliability * min(1.0, 0.6 + en_cov)
            return LanguageResult("en", round(min(conf, 1.0), 3), "Latin", False, n_words, n_letters, evidence)
        return LanguageResult("und", round(latin_ratio * 0.5, 3), "Latin", False, n_words, n_letters, evidence)

    if greek_ratio + latin_ratio >= 0.6:
        return LanguageResult("und", 0.0, "Mixed", False, n_words, n_letters, evidence)
    return LanguageResult("und", 0.0, "Other", False, n_words, n_letters, evidence)


def profile_language(text: str, mixed_threshold: float = MIXED_SECONDARY_SHARE) -> LanguageProfile:
    """Aggregate sentence-level identification into a document profile.

    Sentences too short to identify reliably are grouped with neighbours: their words are
    attributed to ``und`` only if the whole document is too short.
    """
    overall = identify_language(text)
    if overall.insufficient_text:
        return LanguageProfile("und", 0.0, False, True, {}, overall.script, overall.word_count)

    distribution: dict[str, int] = {}
    pending_short = 0
    for sent in segment_sentences(text):
        res = identify_language(sent.text)
        if res.insufficient_text:
            pending_short += res.word_count
            continue
        distribution[res.language] = distribution.get(res.language, 0) + res.word_count + pending_short
        pending_short = 0
    if pending_short:
        lang = overall.language
        distribution[lang] = distribution.get(lang, 0) + pending_short

    total = sum(distribution.values()) or 1
    ranked = sorted(distribution.items(), key=lambda kv: kv[1], reverse=True)
    primary = ranked[0][0] if ranked else overall.language
    is_mixed = len(ranked) > 1 and ranked[1][1] / total >= mixed_threshold
    share = (ranked[0][1] / total) if ranked else 0.0
    confidence = round(overall.confidence * share if primary == overall.language else share * 0.5, 3)
    return LanguageProfile(
        primary_language=primary,
        confidence=confidence,
        is_mixed=is_mixed,
        insufficient_text=False,
        distribution=distribution,
        script=overall.script,
        word_count=overall.word_count,
    )
