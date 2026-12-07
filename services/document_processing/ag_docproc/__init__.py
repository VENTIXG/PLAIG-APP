"""Document ingestion: validation, safe extraction, structure, qualifying text."""

from .classify import refine_blocks
from .errors import DocumentProcessingError
from .extractors import ExtractionOptions, get_extractor, register_extractor, registered_formats
from .model import Block, BlockType, DocumentFormat, ExtractionResult, ExtractionStatus, ExtractionWarning
from .qualifying import QualificationResult, QualificationStatus, QualifyingPolicy, assess_qualifying_text
from .sandbox import OcrConfig, SandboxLimits, run_extraction
from .sniff import detect_format, sanitize_filename, validate_claims
from .structure import analyze_blocks

__all__ = [
    "Block",
    "BlockType",
    "DocumentFormat",
    "DocumentProcessingError",
    "ExtractionOptions",
    "ExtractionResult",
    "ExtractionStatus",
    "ExtractionWarning",
    "OcrConfig",
    "QualificationResult",
    "QualificationStatus",
    "QualifyingPolicy",
    "SandboxLimits",
    "analyze_blocks",
    "assess_qualifying_text",
    "detect_format",
    "get_extractor",
    "refine_blocks",
    "register_extractor",
    "registered_formats",
    "run_extraction",
    "sanitize_filename",
    "validate_claims",
]
