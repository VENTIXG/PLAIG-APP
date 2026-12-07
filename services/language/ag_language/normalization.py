"""Text normalization profiles with exact offset mapping back to the original text.

Every normalized character records the half-open span ``[start, end)`` of the original
characters that produced it. This supports:

* many-to-one transformations ("e" + U+0301 -> "é", "\\r\\n" -> "\\n", whitespace runs -> " ")
* one-to-many transformations ("ﬁ" -> "fi", "ß" -> "ss" under case folding)
* deletions (zero-width / format characters, soft hyphens)

Normalization is applied per extended grapheme cluster, so combining marks are never
separated from their base character and no output character is attributed to the wrong
original character. Normalized offsets are NEVER assumed to equal original offsets.
"""

from __future__ import annotations

import bisect
import unicodedata
from dataclasses import dataclass, field

import regex

_CLUSTER_RE = regex.compile(r"\X", regex.UNICODE)

# Characters removed by profiles with ``remove_format_chars``: zero-width space/joiners,
# word joiner, BOM, soft hyphen, bidi controls. All are General_Category Cf except SHY.
_SOFT_HYPHEN = "­"


def _is_format_cluster(cluster: str) -> bool:
    return all(ch == _SOFT_HYPHEN or unicodedata.category(ch) == "Cf" for ch in cluster)


def _is_space_cluster(cluster: str) -> bool:
    return cluster.isspace()


@dataclass(frozen=True)
class NormalizationProfile:
    """A named, versioned set of normalization rules."""

    name: str
    version: str
    unicode_form: str | None  # None = no Unicode normalization ("NFC" / "NFKC")
    casefold: bool = False
    strip_accents: bool = False
    collapse_whitespace: bool = False
    unify_whitespace_chars: bool = False  # NBSP, thin space ... -> " " ; CRLF/CR -> "\n"
    remove_format_chars: bool = False
    description: str = ""


ORIGINAL_DISPLAY = NormalizationProfile(
    name="original_display",
    version="1",
    unicode_form=None,
    description="Exact extracted characters; identity mapping.",
)

AI_INFERENCE = NormalizationProfile(
    name="ai_inference",
    version="1",
    unicode_form="NFC",
    unify_whitespace_chars=True,
    remove_format_chars=True,
    description=(
        "Non-destructive: canonical composition (NFC), exotic spaces unified, invisible format "
        "characters removed. Case, accents and punctuation are preserved."
    ),
)

SIMILARITY = NormalizationProfile(
    name="similarity",
    version="1",
    unicode_form="NFKC",
    casefold=True,
    collapse_whitespace=True,
    unify_whitespace_chars=True,
    remove_format_chars=True,
    description="Compatibility composition (NFKC), case folding, whitespace collapsing. Accents kept.",
)

SIMILARITY_ACCENT_FOLDED = NormalizationProfile(
    name="similarity_accent_folded",
    version="1",
    unicode_form="NFKC",
    casefold=True,
    strip_accents=True,
    collapse_whitespace=True,
    unify_whitespace_chars=True,
    remove_format_chars=True,
    description="As 'similarity' plus removal of combining accents (e.g. Greek tonos/dialytika).",
)

PROFILES: dict[str, NormalizationProfile] = {
    p.name: p for p in (ORIGINAL_DISPLAY, AI_INFERENCE, SIMILARITY, SIMILARITY_ACCENT_FOLDED)
}


@dataclass
class NormalizedText:
    """Normalized text plus a per-character map to original offsets."""

    text: str
    profile: NormalizationProfile
    orig_starts: list[int] = field(repr=False)
    orig_ends: list[int] = field(repr=False)
    original_length: int = 0

    def to_original(self, start: int, end: int) -> tuple[int, int]:
        """Map a normalized half-open span to the covering original span."""
        if not (0 <= start <= end <= len(self.text)):
            raise IndexError(f"span [{start}, {end}) outside normalized text of length {len(self.text)}")
        if start == end:
            pos = self.orig_starts[start] if start < len(self.text) else self.original_length
            return pos, pos
        return self.orig_starts[start], self.orig_ends[end - 1]

    def from_original(self, start: int, end: int) -> tuple[int, int]:
        """Map an original span to the normalized span of every character derived from it."""
        if not (0 <= start <= end <= self.original_length):
            raise IndexError("span outside original text")
        # first normalized char whose source ends after `start`
        lo = bisect.bisect_right(self.orig_ends, start)
        # first normalized char whose source starts at/after `end`
        hi = bisect.bisect_left(self.orig_starts, end)
        if hi < lo:
            hi = lo
        return lo, hi


def _strip_accents(s: str) -> str:
    decomposed = unicodedata.normalize("NFD", s)
    kept = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", kept)


def _transform_cluster(cluster: str, profile: NormalizationProfile) -> str:
    out = cluster
    if profile.unicode_form:
        out = unicodedata.normalize(profile.unicode_form, out)
    # Strip accents BEFORE case folding: casefold() turns the Greek ypogegrammeni (iota
    # subscript, a combining mark) into a full "ι" (e.g. "ῇ" -> "ηι").
    if profile.strip_accents:
        out = _strip_accents(out)
    if profile.casefold:
        out = out.casefold()
    if profile.strip_accents:
        out = _strip_accents(out)  # casefold can introduce marks (e.g. "İ" -> "i̇")
    if profile.unicode_form and (profile.casefold or profile.strip_accents):
        out = unicodedata.normalize(profile.unicode_form, out)
    return out


def normalize(text: str, profile: NormalizationProfile | str) -> NormalizedText:
    """Normalize ``text`` according to ``profile`` while recording offset provenance."""
    if isinstance(profile, str):
        try:
            profile = PROFILES[profile]
        except KeyError as exc:
            raise ValueError(f"unknown normalization profile: {profile}") from exc

    out: list[str] = []
    starts: list[int] = []
    ends: list[int] = []

    if profile.unicode_form is None and not (
        profile.casefold
        or profile.strip_accents
        or profile.collapse_whitespace
        or profile.unify_whitespace_chars
        or profile.remove_format_chars
    ):
        n = len(text)
        return NormalizedText(text, profile, list(range(n)), list(range(1, n + 1)), n)

    last_was_space = False
    for m in _CLUSTER_RE.finditer(text):
        cluster = m.group()
        s, e = m.start(), m.end()
        if profile.remove_format_chars and _is_format_cluster(cluster):
            continue
        if _is_space_cluster(cluster):
            if profile.collapse_whitespace:
                if last_was_space:
                    ends[-1] = e  # extend the existing single space over this run
                else:
                    out.append(" ")
                    starts.append(s)
                    ends.append(e)
                    last_was_space = True
                continue
            if profile.unify_whitespace_chars:
                rep = "\n" if any(c in "\r\n  \x0b\x0c\x85" for c in cluster) else (
                    "\t" if cluster == "\t" else " "
                )
                out.append(rep)
                starts.append(s)
                ends.append(e)
                continue
        last_was_space = False
        transformed = _transform_cluster(cluster, profile)
        for ch in transformed:
            out.append(ch)
            starts.append(s)
            ends.append(e)

    return NormalizedText("".join(out), profile, starts, ends, len(text))
