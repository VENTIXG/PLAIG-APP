"""Structured document-processing errors. ``code`` values are stable API contract values."""

from __future__ import annotations

from typing import Any


class DocumentProcessingError(Exception):
    code = "DOCUMENT_PROCESSING_ERROR"
    retryable = False

    def __init__(self, message: str, *, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "detail": self.detail}


class UnsupportedFormatError(DocumentProcessingError):
    code = "UNSUPPORTED_FORMAT"


class InvalidSignatureError(DocumentProcessingError):
    code = "INVALID_FILE_SIGNATURE"


class ExtensionMismatchError(DocumentProcessingError):
    code = "EXTENSION_MISMATCH"


class MimeMismatchError(DocumentProcessingError):
    code = "MIME_MISMATCH"


class PasswordProtectedError(DocumentProcessingError):
    code = "PASSWORD_PROTECTED"


class MalformedDocumentError(DocumentProcessingError):
    code = "MALFORMED_DOCUMENT"


class ResourceLimitError(DocumentProcessingError):
    code = "RESOURCE_LIMIT_EXCEEDED"


class ArchiveLimitError(DocumentProcessingError):
    code = "ARCHIVE_LIMIT_EXCEEDED"


class PageLimitError(DocumentProcessingError):
    code = "PAGE_LIMIT_EXCEEDED"


class EncodingError(DocumentProcessingError):
    code = "TEXT_ENCODING_UNDETECTED"


class ExtractionTimeoutError(DocumentProcessingError):
    code = "EXTRACTION_TIMEOUT"
    retryable = True


class SandboxError(DocumentProcessingError):
    code = "EXTRACTION_SANDBOX_FAILURE"
    retryable = True


ERRORS_BY_CODE: dict[str, type[DocumentProcessingError]] = {
    cls.code: cls
    for cls in (
        DocumentProcessingError,
        UnsupportedFormatError,
        InvalidSignatureError,
        ExtensionMismatchError,
        MimeMismatchError,
        PasswordProtectedError,
        MalformedDocumentError,
        ResourceLimitError,
        ArchiveLimitError,
        PageLimitError,
        EncodingError,
        ExtractionTimeoutError,
        SandboxError,
    )
}


def error_from_dict(d: dict[str, Any]) -> DocumentProcessingError:
    cls = ERRORS_BY_CODE.get(d.get("code", ""), DocumentProcessingError)
    return cls(d.get("message", "document processing failed"), detail=d.get("detail") or {})
