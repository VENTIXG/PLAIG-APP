"""File type detection from content signatures. Filename extensions and client-declared MIME
types are treated as untrusted claims that must agree with the detected content."""

from __future__ import annotations

import os
import unicodedata
import zipfile
from dataclasses import dataclass

from .errors import (
    ExtensionMismatchError,
    InvalidSignatureError,
    MimeMismatchError,
    PasswordProtectedError,
    UnsupportedFormatError,
)
from .model import DocumentFormat

CANONICAL_MIME = {
    DocumentFormat.PDF: "application/pdf",
    DocumentFormat.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    DocumentFormat.TXT: "text/plain",
    DocumentFormat.RTF: "application/rtf",
    DocumentFormat.PASTE: "text/plain",
}
ACCEPTED_MIME = {
    DocumentFormat.PDF: {"application/pdf", "application/x-pdf"},
    DocumentFormat.DOCX: {CANONICAL_MIME[DocumentFormat.DOCX], "application/zip", "application/x-zip-compressed"},
    DocumentFormat.TXT: {"text/plain", "text/markdown", "text/x-markdown"},
    DocumentFormat.RTF: {"application/rtf", "text/rtf", "text/richtext", "application/x-rtf"},
}
GENERIC_MIME = {"", "application/octet-stream", "binary/octet-stream", "application/unknown"}
EXTENSIONS = {
    DocumentFormat.PDF: {".pdf"},
    DocumentFormat.DOCX: {".docx"},
    DocumentFormat.TXT: {".txt", ".text", ".md"},
    DocumentFormat.RTF: {".rtf"},
}

_CFB = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_KNOWN_BINARY = {
    b"\x89PNG": "PNG image",
    b"\xff\xd8\xff": "JPEG image",
    b"GIF8": "GIF image",
    b"\x7fELF": "ELF executable",
    b"MZ": "Windows executable",
    b"\x1f\x8b": "gzip archive",
    b"Rar!": "RAR archive",
    b"7z\xbc\xaf": "7z archive",
    b"%!PS": "PostScript",
}
_SNIFF_BYTES = 8192


@dataclass(frozen=True)
class DetectedType:
    format: DocumentFormat
    mime: str
    detail: str = ""


def _read_head(path: str, n: int = _SNIFF_BYTES) -> bytes:
    with open(path, "rb") as fh:
        return fh.read(n)


def detect_format(path: str) -> DetectedType:
    head = _read_head(path)
    if not head:
        raise InvalidSignatureError("file is empty")
    if b"%PDF-" in head[:1024]:
        return DetectedType(DocumentFormat.PDF, CANONICAL_MIME[DocumentFormat.PDF])
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as zf:
                names = set(zf.namelist())
        except zipfile.BadZipFile as exc:
            raise InvalidSignatureError("ZIP signature present but archive is unreadable") from exc
        if "word/document.xml" in names and "[Content_Types].xml" in names:
            return DetectedType(DocumentFormat.DOCX, CANONICAL_MIME[DocumentFormat.DOCX])
        raise UnsupportedFormatError("ZIP archive is not a Word (DOCX) document")
    if head.startswith(_CFB):
        # Office "Agile"/"Standard" encryption stores the OOXML package in an OLE container
        # with an "EncryptedPackage" stream (directory names are UTF-16LE).
        with open(path, "rb") as fh:
            blob = fh.read(4 * 1024 * 1024)
        if "EncryptedPackage".encode("utf-16-le") in blob:
            raise PasswordProtectedError("document is encrypted with a password")
        raise UnsupportedFormatError("legacy binary Office documents (.doc) are not supported; save as DOCX")
    stripped = head.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped.startswith(b"{\\rtf"):
        return DetectedType(DocumentFormat.RTF, CANONICAL_MIME[DocumentFormat.RTF])
    for sig, name in _KNOWN_BINARY.items():
        if head.startswith(sig):
            raise UnsupportedFormatError(f"unsupported file type ({name})")
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return DetectedType(DocumentFormat.TXT, "text/plain", "utf-16-bom")
    if b"\x00" in head:
        raise InvalidSignatureError("binary content is not a supported document format")
    if not _looks_textual(head):
        raise InvalidSignatureError("content is not recognisable as text or a supported document")
    return DetectedType(DocumentFormat.TXT, "text/plain")


def _looks_textual(head: bytes) -> bool:
    controls = sum(1 for b in head if b < 32 and b not in (9, 10, 12, 13))
    return controls / max(1, len(head)) < 0.01


def validate_claims(detected: DetectedType, filename: str | None, declared_mime: str | None) -> list[str]:
    """Check the client's filename extension and declared MIME against detected content.

    Returns non-fatal notes; raises on contradictions.
    """
    notes: list[str] = []
    ext = os.path.splitext(filename or "")[1].lower()
    if ext:
        if ext not in EXTENSIONS.get(detected.format, set()):
            raise ExtensionMismatchError(
                f"file extension '{ext}' does not match detected content type '{detected.format}'",
                detail={"extension": ext, "detected_format": str(detected.format)},
            )
    else:
        notes.append("no filename extension supplied; type determined from content")
    mime = (declared_mime or "").split(";")[0].strip().lower()
    if mime not in GENERIC_MIME and mime not in ACCEPTED_MIME.get(detected.format, set()):
        raise MimeMismatchError(
            f"declared MIME type '{mime}' does not match detected content type '{detected.format}'",
            detail={"declared_mime": mime, "detected_format": str(detected.format)},
        )
    return notes


_FORBIDDEN_FILENAME_CHARS = set('<>:"/\\|?*')


def sanitize_filename(name: str | None, max_length: int = 200) -> str:
    """Return a display-safe filename: basename only, NFC, no control or reserved characters.
    Unicode letters (e.g. Greek) are preserved. Stored files never use this name on disk."""
    if not name:
        return "document"
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = unicodedata.normalize("NFC", name)
    cleaned = "".join(
        "_" if (c in _FORBIDDEN_FILENAME_CHARS or unicodedata.category(c)[0] == "C") else c for c in name
    )
    cleaned = " ".join(cleaned.split()).strip(" .")
    if not cleaned:
        return "document"
    if len(cleaned) > max_length:
        stem, ext = os.path.splitext(cleaned)
        ext = ext[:16]
        cleaned = stem[: max_length - len(ext)] + ext
    return cleaned
