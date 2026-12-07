"""Defensive inspection of ZIP-based (OOXML) containers before any XML is parsed."""

from __future__ import annotations

import zipfile
from dataclasses import dataclass, field

from .errors import ArchiveLimitError, MalformedDocumentError, PasswordProtectedError


@dataclass(frozen=True)
class ArchiveLimits:
    max_entries: int = 5_000
    max_total_uncompressed: int = 250 * 1024 * 1024
    max_entry_uncompressed: int = 100 * 1024 * 1024
    max_compression_ratio: float = 150.0
    ratio_check_min_size: int = 1 * 1024 * 1024


@dataclass
class ArchiveReport:
    entries: int
    total_uncompressed: int
    macros_present: bool
    embedded_objects: int
    notes: list[str] = field(default_factory=list)


def inspect_ooxml(path: str, limits: ArchiveLimits | None = None) -> ArchiveReport:
    limits = limits or ArchiveLimits()
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise MalformedDocumentError("DOCX container is not a valid ZIP archive") from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > limits.max_entries:
            raise ArchiveLimitError(f"archive has {len(infos)} entries (limit {limits.max_entries})")
        total = 0
        macros = False
        embedded = 0
        for info in infos:
            name = info.filename
            if name.startswith(("/", "\\")) or ".." in name.replace("\\", "/").split("/"):
                raise MalformedDocumentError("archive contains an unsafe entry path", detail={"entry": name[:200]})
            if info.flag_bits & 0x1:
                raise PasswordProtectedError("archive entries are encrypted")
            if info.file_size > limits.max_entry_uncompressed:
                raise ArchiveLimitError("archive entry exceeds the uncompressed size limit",
                                        detail={"entry": name[:200]})
            if info.file_size >= limits.ratio_check_min_size and info.compress_size > 0:
                ratio = info.file_size / info.compress_size
                if ratio > limits.max_compression_ratio:
                    raise ArchiveLimitError(
                        "archive entry compression ratio exceeds limit (possible decompression bomb)",
                        detail={"entry": name[:200], "ratio": round(ratio, 1)},
                    )
            total += info.file_size
            if total > limits.max_total_uncompressed:
                raise ArchiveLimitError("archive total uncompressed size exceeds limit")
            lower = name.lower()
            if lower.endswith("vbaproject.bin"):
                macros = True
            if lower.startswith("word/embeddings/"):
                embedded += 1
        if zf.testzip() is not None:
            raise MalformedDocumentError("archive contains a corrupt entry")
    notes = []
    if macros:
        notes.append("document contains a VBA macro project; macros are never executed")
    if embedded:
        notes.append(f"document contains {embedded} embedded object(s); they are not opened")
    return ArchiveReport(len(infos), total, macros, embedded, notes)
