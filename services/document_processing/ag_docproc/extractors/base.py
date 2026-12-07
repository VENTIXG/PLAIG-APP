"""Extractor extension interface.

To add a format: implement ``Extractor`` and register it with ``register_extractor``. The
format must also be recognised by ``ag_docproc.sniff.detect_format``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ..model import DocumentFormat, ExtractionResult
from ..ocr import OcrEngine


@dataclass
class ExtractionOptions:
    max_pages: int = 800
    max_text_chars: int = 5_000_000
    ocr: OcrEngine | None = None
    ocr_dpi: int = 300
    work_dir: str | None = None  # scratch directory for OCR page renders
    extra: dict = field(default_factory=dict)


class Extractor(Protocol):
    name: str
    version: str
    formats: tuple[DocumentFormat, ...]

    def extract(self, path: str, options: ExtractionOptions) -> ExtractionResult: ...


_REGISTRY: dict[DocumentFormat, Extractor] = {}


def register_extractor(extractor: Extractor) -> None:
    for fmt in extractor.formats:
        _REGISTRY[fmt] = extractor


def get_extractor(fmt: DocumentFormat) -> Extractor:
    from ..errors import UnsupportedFormatError

    if not _REGISTRY:
        from . import load_builtin_extractors

        load_builtin_extractors()
    try:
        return _REGISTRY[fmt]
    except KeyError as exc:
        raise UnsupportedFormatError(f"no extractor registered for format '{fmt}'") from exc


def registered_formats() -> list[DocumentFormat]:
    if not _REGISTRY:
        from . import load_builtin_extractors

        load_builtin_extractors()
    return sorted(_REGISTRY, key=str)
