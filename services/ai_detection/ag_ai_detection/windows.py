"""Analysis windows (``win-1``): consecutive sentences grouped into passages of a bounded length.

The classifier is trained and applied on windows built by this same function, so the length
distribution at inference matches the one the model was evaluated on. Every window keeps the
layer-B character offsets of its first and last sentence, so ``raw_text[start:end]`` is the exact
passage a result refers to.
"""

from __future__ import annotations

from dataclasses import dataclass

from ag_language import count_words

WINDOWS_VERSION = "win-1"


@dataclass(frozen=True)
class WindowConfig:
    target_words: int = 200
    max_words: int = 300
    min_words: int = 100
    version: str = WINDOWS_VERSION

    def to_dict(self) -> dict:
        return {"target_words": self.target_words, "max_words": self.max_words, "min_words": self.min_words,
                "version": self.version}

    @classmethod
    def from_dict(cls, d: dict) -> WindowConfig:
        if d.get("version") != WINDOWS_VERSION:
            raise ValueError(f"unsupported window version {d.get('version')!r}")
        return cls(target_words=int(d["target_words"]), max_words=int(d["max_words"]),
                   min_words=int(d["min_words"]))


@dataclass(frozen=True)
class Unit:
    """A sentence (or other contiguous passage) eligible for analysis, in layer-B offsets."""

    start: int
    end: int
    words: int
    language: str = "und"


@dataclass(frozen=True)
class Window:
    seq: int
    start: int
    end: int
    words: int
    unit_from: int  # index of the first unit
    unit_to: int  # index after the last unit
    language: str  # majority language of the units, by words


def _majority(units: list[Unit]) -> str:
    by: dict[str, int] = {}
    for u in units:
        by[u.language] = by.get(u.language, 0) + u.words
    return max(by.items(), key=lambda kv: (kv[1], kv[0]))[0] if by else "und"


def build_windows(units: list[Unit], config: WindowConfig = WindowConfig()) -> list[Window]:
    """Greedy grouping of consecutive units. A window closes when adding the next unit would exceed
    ``max_words`` or the target has been reached. A trailing group below ``min_words`` is merged into
    the previous window when the result stays within ``max_words + min_words``; otherwise it is
    returned as its own (short) window and the caller decides whether it is analysable."""
    groups: list[list[int]] = []
    cur: list[int] = []
    cur_words = 0
    for i, u in enumerate(units):
        if cur and (cur_words + u.words > config.max_words or cur_words >= config.target_words):
            groups.append(cur)
            cur, cur_words = [], 0
        cur.append(i)
        cur_words += u.words
    if cur:
        groups.append(cur)
    if len(groups) >= 2:
        last_words = sum(units[i].words for i in groups[-1])
        prev_words = sum(units[i].words for i in groups[-2])
        if last_words < config.min_words and prev_words + last_words <= config.max_words + config.min_words:
            groups[-2].extend(groups.pop())
    out = []
    for seq, g in enumerate(groups):
        us = [units[i] for i in g]
        out.append(Window(seq=seq, start=us[0].start, end=us[-1].end, words=sum(u.words for u in us),
                          unit_from=g[0], unit_to=g[-1] + 1, language=_majority(us)))
    return out


def units_from_text(text: str, language: str = "und") -> list[Unit]:
    """Sentence units of a plain text (used by the training pipeline and tests)."""
    from ag_language import segment_sentences

    return [Unit(s.start, s.end, count_words(s.text), language) for s in segment_sentences(text)
            if count_words(s.text) > 0]
