"""Truthful coverage status of the similarity subsystem's optional providers."""

from __future__ import annotations

from dataclasses import asdict

from ag_similarity.providers import (
    UNINVESTIGATED_ACADEMIC_PROVIDERS,
    CrossrefProvider,
    HttpSettings,
    OpenAlexProvider,
    internet_search_status,
    semantic_status,
    translation_status,
)

from ..config import get_settings


def provider_statuses() -> list[dict]:
    s = get_settings()
    enabled = set(s.academic_provider_list)
    http = HttpSettings(contact=s.academic_provider_contact)
    out = [asdict(internet_search_status(bool(s.internet_search_provider), s.external_transmission_enabled)),
           asdict(OpenAlexProvider("openalex" in enabled, http).status()),
           asdict(CrossrefProvider("crossref" in enabled, http).status())]
    for name, reason in UNINVESTIGATED_ACADEMIC_PROVIDERS.items():
        out.append({"provider": name, "kind": "academic_metadata", "code": "ACADEMIC_PROVIDER_NOT_IMPLEMENTED",
                    "available": False, "reason": reason})
    out.append(asdict(semantic_status()))
    out.append(asdict(translation_status()))
    return out


def coverage_status() -> dict:
    s = get_settings()
    return {
        "local_repositories": {"available": True, "detail": "matching covers only sources indexed in this "
                                                            "installation's repositories that the requester may use"},
        "url_ingestion": {"enabled": s.source_url_ingestion_enabled,
                          "code": "URL_INGESTION_ENABLED" if s.source_url_ingestion_enabled
                          else "URL_INGESTION_DISABLED"},
        "providers": provider_statuses(),
        "statement": ("No global internet, publisher or third-party submission corpus is searched. Coverage is "
                      "limited to the indexed sources listed in each run's coverage record."),
    }
