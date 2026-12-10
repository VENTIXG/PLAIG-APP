"""Unicode-aware word tokenization with original offsets."""

from __future__ import annotations

from dataclasses import dataclass

import regex

# A word: letters / combining marks / digits, optionally joined by internal apostrophes
# or hyphens ("don't", "state-of-the-art", "Κ'σαι" are single tokens). A soft hyphen (U+00AD, an invisible
# hyphenation point common in PDF/DOCX exports) inside a word does not split it (Phase 5 audit finding).
_WORD_RE = regex.compile(
    r"\p{N}+(?:[.,]\p{N}+)+|[\p{L}\p{M}\p{N}]+(?:['’ʼ\-‐‑\u00AD][\p{L}\p{M}\p{N}]+)*",
    regex.UNICODE,
)
_LETTER_RE = regex.compile(r"\p{L}")
_TOKEN_RE = regex.compile(
    r"(?P<word>\p{N}+(?:[.,]\p{N}+)+|[\p{L}\p{M}\p{N}]+(?:['’ʼ\-‐‑\u00AD][\p{L}\p{M}\p{N}]+)*)"
    r"|(?P<space>\s+)"
    r"|(?P<punct>\p{P})"
    r"|(?P<symbol>.)",
    regex.UNICODE | regex.DOTALL,
)


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int
    kind: str  # "word" | "number" | "punct" | "symbol"


def iter_words(text: str):
    """Yield ``(start, end, word)`` for every word-like token."""
    for m in _WORD_RE.finditer(text):
        yield m.start(), m.end(), m.group()


def count_words(text: str) -> int:
    return sum(1 for _ in _WORD_RE.finditer(text))


def tokenize(text: str) -> list[Token]:
    """Tokenize into words, numbers, punctuation and symbols (whitespace dropped)."""
    tokens: list[Token] = []
    for m in _TOKEN_RE.finditer(text):
        kind = m.lastgroup
        if kind == "space":
            continue
        value = m.group()
        if kind == "word" and not _LETTER_RE.search(value):
            kind = "number"
        tokens.append(Token(value, m.start(), m.end(), kind or "symbol"))
    return tokens
