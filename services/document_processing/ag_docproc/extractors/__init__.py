from .base import ExtractionOptions, Extractor, get_extractor, register_extractor, registered_formats


def load_builtin_extractors() -> None:
    from .docx import DocxExtractor
    from .pdf import PdfExtractor
    from .rtf import RtfExtractor
    from .txt import TxtExtractor

    for ext in (PdfExtractor(), DocxExtractor(), TxtExtractor(), RtfExtractor()):
        register_extractor(ext)


__all__ = [
    "ExtractionOptions",
    "Extractor",
    "get_extractor",
    "load_builtin_extractors",
    "register_extractor",
    "registered_formats",
]
