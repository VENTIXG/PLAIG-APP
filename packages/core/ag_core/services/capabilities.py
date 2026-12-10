"""System capability reporting: what this installation can genuinely do right now."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from ag_ai_detection import engine_status as ai_status
from ag_docproc import registered_formats
from ag_docproc.ocr import TesseractOcr
from ag_integrity import engine_status as integrity_status
from ag_language import SUPPORTED_TOKENIZATION_LANGUAGES
from ag_similarity import engine_status as similarity_status
from ag_similarity import semantic_engine_status, translated_engine_status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import ModelRegistryEntry


@dataclass
class Capability:
    code: str
    available: bool
    category: str
    detail: str = ""


def list_capabilities(db: Session | None) -> list[Capability]:
    s = get_settings()
    caps: list[Capability] = []
    formats = {str(f) for f in registered_formats()}
    for fmt in ("pdf", "docx", "txt", "rtf"):
        ok = fmt in formats
        caps.append(Capability(f"{fmt.upper()}_SUPPORTED" if ok else f"{fmt.upper()}_UNSUPPORTED", ok, "ingestion"))
    caps.append(Capability("PASTED_TEXT_SUPPORTED", True, "ingestion"))
    for lang in SUPPORTED_TOKENIZATION_LANGUAGES:
        name = {"el": "GREEK", "en": "ENGLISH"}[lang]
        caps.append(Capability(f"{name}_TOKENIZATION_AVAILABLE", True, "language",
                               "rule-based sentence segmentation and Unicode word tokenization"))
    caps.append(Capability("LANGUAGE_IDENTIFICATION_AVAILABLE", True, "language",
                           "script + function-word heuristic for el / en / Greeklish; "
                           "other languages reported as 'und'"))
    ocr = TesseractOcr(command=s.ocr_command, languages=s.ocr_languages, enabled=s.ocr_enabled).status()
    caps.append(Capability(ocr.code, ocr.available, "ocr", ocr.detail or f"{ocr.engine} {ocr.version or ''}".strip()))

    models = []
    if db is not None:
        models = [{"name": m.name, "version": m.version, "languages": m.languages, "status": m.status}
                  for m in db.execute(select(ModelRegistryEntry).where(
                      ModelRegistryEntry.task == "ai_writing_detection")).scalars()]
    ai = ai_status(models, languages=("en", "el"))
    caps.append(Capability(ai.code, ai.available, "ai_writing", ai.reason))
    sim = similarity_status()
    caps.append(Capability(sim.code, sim.available, "similarity", sim.reason))
    tr = translated_engine_status()
    caps.append(Capability(tr.code, tr.available, "similarity", tr.reason))
    sem = semantic_engine_status()
    caps.append(Capability(sem.code, sem.available, "similarity", sem.reason))
    from .provider_status import provider_statuses
    for ps in provider_statuses():
        if ps["kind"] == "academic_metadata":
            caps.append(Capability(f"{ps['provider'].upper()}_{ps['code']}", ps["available"], "sources",
                                   ps["reason"]))
        elif ps["kind"] == "internet_search":
            caps.append(Capability(ps["code"], ps["available"], "sources", ps["reason"]))
    caps.append(Capability("URL_INGESTION_ENABLED" if s.source_url_ingestion_enabled else "URL_INGESTION_DISABLED",
                           s.source_url_ingestion_enabled, "sources",
                           "operator-enabled fetching of single public web pages into a repository"))
    integ = integrity_status()
    caps.append(Capability(integ.code, integ.available, "integrity", integ.reason))
    caps.append(Capability("EXTERNAL_TRANSMISSION_DISABLED" if not s.external_transmission_enabled
                           else "EXTERNAL_TRANSMISSION_ENABLED", True, "privacy",
                           "documents are processed locally and are not sent to external services"))
    return caps


def capabilities_dict(db: Session | None) -> list[dict]:
    return [asdict(c) for c in list_capabilities(db)]
