"""Source-discovery providers: interfaces, status reporting and academic metadata adapters.

Provider results are METADATA or search hits with provenance. They are never matches:
* a search snippet or an abstract is not verified full text and is never counted in a score;
* a metadata-only record is never treated as a searchable full-text source;
* URLs come only from provider responses — nothing is constructed or guessed.

Student text is never sent to a provider by these adapters: academic adapters send only the
query string the operator supplies (e.g. a title or DOI). Internet search with document text is
disabled unless an operator configures a provider AND enables external transmission.
"""

from __future__ import annotations

import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

PROVIDER_INTERFACE_VERSION = "providers-1"


@dataclass(frozen=True)
class ProviderStatus:
    provider: str
    kind: str  # internet_search | academic_metadata | semantic | translation
    code: str
    available: bool
    reason: str


@dataclass
class SourceRecord:
    """One record returned by a provider. ``fulltext_status`` distinguishes what exists:
    metadata_only | abstract_only | open_access_fulltext_location | unknown."""

    provider: str
    provider_id: str
    title: str | None
    authors: list[str]
    publication_year: int | None
    doi: str | None
    url: str | None  # as returned by the provider
    fulltext_status: str
    fulltext_url: str | None  # only when the provider reports an open-access location
    license: str | None
    language: str | None
    retrieved_at: str
    raw_type: str | None = None
    provenance: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return dict(self.__dict__)


class AcademicProvider(Protocol):
    name: str

    def status(self) -> ProviderStatus: ...

    def search(self, query: str, *, limit: int = 10) -> list[SourceRecord]: ...


class ProviderError(Exception):
    def __init__(self, code: str, message: str, detail: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail or {}


@dataclass
class HttpSettings:
    timeout_seconds: float = 15.0
    retries: int = 2
    backoff_seconds: float = 1.0
    min_interval_seconds: float = 0.2  # simple client-side rate limit
    max_bytes: int = 2 * 1024 * 1024
    contact: str | None = None  # operator-configured contact for "polite" API pools (never user data)


class _JsonClient:
    def __init__(self, settings: HttpSettings) -> None:
        self.settings = settings
        self._last = 0.0

    def get(self, url: str, headers: dict | None = None) -> tuple[dict, dict]:
        s = self.settings
        last_exc: Exception | None = None
        for attempt in range(s.retries + 1):
            wait = s.min_interval_seconds - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            if not url.startswith("https://"):
                raise ProviderError("PROVIDER_URL_INVALID", "provider URLs must use https")
            req = urllib.request.Request(url, headers={"Accept": "application/json",  # noqa: S310
                                                       "User-Agent": "AcademicGuard/2 (metadata lookup)",
                                                       **(headers or {})})
            try:
                with urllib.request.urlopen(req, timeout=s.timeout_seconds) as resp:  # noqa: S310 - https checked
                    body = resp.read(s.max_bytes + 1)
                    if len(body) > s.max_bytes:
                        raise ProviderError("PROVIDER_RESPONSE_TOO_LARGE", "provider response too large")
                    hdrs = {k.lower(): v for k, v in resp.headers.items() if k.lower().startswith("x-ratelimit")}
                    return json.loads(body.decode("utf-8")), hdrs
            except urllib.error.HTTPError as exc:
                if exc.code == 429 or exc.code >= 500:
                    last_exc = exc
                    time.sleep(s.backoff_seconds * (2 ** attempt))
                    continue
                raise ProviderError("PROVIDER_HTTP_ERROR", "provider returned an error", {"status": exc.code}) from None
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_exc = exc
                time.sleep(s.backoff_seconds * (2 ** attempt))
            except json.JSONDecodeError:
                raise ProviderError("PROVIDER_BAD_RESPONSE", "provider returned invalid JSON") from None
        raise ProviderError("PROVIDER_UNAVAILABLE", "provider could not be reached",
                            {"error": type(last_exc).__name__ if last_exc else None})


def _now() -> str:
    return datetime.now(UTC).isoformat()


_MARKUP_RE = re.compile(r"<[^<>]{1,40}>")


def clean_title(title: str | None) -> str | None:
    """Plain-text title: providers return JATS/HTML markup (``<i>``, ``<sub>``) and entities (``&amp;``)
    in titles (seen live from Crossref in Phase 5). Stored and displayed values must be plain text."""
    if title is None:
        return None
    t = html.unescape(_MARKUP_RE.sub("", title))
    return " ".join(t.split()) or None


def parse_openalex(payload: dict) -> list[SourceRecord]:
    out = []
    for r in payload.get("results", []):
        oa = r.get("open_access") or {}
        best = r.get("best_oa_location") or {}
        primary = r.get("primary_location") or {}
        fulltext_url = best.get("pdf_url") or best.get("landing_page_url") if oa.get("is_oa") else None
        status = "open_access_fulltext_location" if (oa.get("is_oa") and fulltext_url) else "metadata_only"
        doi = r.get("doi")
        if doi and doi.startswith("https://doi.org/"):
            doi = doi[len("https://doi.org/"):]
        out.append(SourceRecord(
            provider="openalex", provider_id=r.get("id") or "", title=clean_title(r.get("title")),
            authors=[(a.get("author") or {}).get("display_name") for a in r.get("authorships", [])
                     if (a.get("author") or {}).get("display_name")],
            publication_year=r.get("publication_year"), doi=doi,
            url=primary.get("landing_page_url"), fulltext_status=status, fulltext_url=fulltext_url,
            license=best.get("license") if oa.get("is_oa") else primary.get("license"),
            language=r.get("language"), retrieved_at=_now(), raw_type=r.get("type"),
            provenance={"oa_status": oa.get("oa_status")}))
    return out


def parse_crossref(payload: dict) -> list[SourceRecord]:
    out = []
    for r in (payload.get("message") or {}).get("items", []):
        authors = [" ".join(x for x in (a.get("given"), a.get("family")) if x) for a in r.get("author", [])]
        issued = ((r.get("issued") or {}).get("date-parts") or [[None]])[0]
        licenses = [lic.get("URL") for lic in r.get("license", []) if lic.get("URL")]
        out.append(SourceRecord(
            provider="crossref", provider_id=r.get("DOI") or "", title=clean_title((r.get("title") or [None])[0]),
            authors=[a for a in authors if a], publication_year=issued[0] if issued else None, doi=r.get("DOI"),
            url=r.get("URL"), fulltext_status="metadata_only", fulltext_url=None,
            license=licenses[0] if licenses else None, language=r.get("language"), retrieved_at=_now(),
            raw_type=r.get("type"),
            provenance={"note": "Crossref links/licences describe publisher resources; full text is not "
                                "retrieved and is not assumed to be accessible"}))
    return out


class OpenAlexProvider:
    name = "openalex"
    BASE = "https://api.openalex.org/works"

    def __init__(self, enabled: bool, settings: HttpSettings | None = None, api_key: str | None = None) -> None:
        self.enabled = enabled
        self.client = _JsonClient(settings or HttpSettings())
        self.api_key = api_key

    def status(self) -> ProviderStatus:
        if not self.enabled:
            return ProviderStatus(self.name, "academic_metadata", "ACADEMIC_PROVIDER_DISABLED", False,
                                  "OpenAlex metadata lookup is disabled by configuration.")
        return ProviderStatus(self.name, "academic_metadata", "ACADEMIC_METADATA_AVAILABLE", True,
                              "Metadata and open-access location lookup only; no full text is indexed automatically.")

    def search(self, query: str, *, limit: int = 10) -> list[SourceRecord]:
        if not self.enabled:
            raise ProviderError("ACADEMIC_PROVIDER_DISABLED", "OpenAlex lookup is disabled")
        params = {"search": query[:300], "per-page": str(max(1, min(limit, 25))),
                  "select": "id,doi,title,publication_year,authorships,open_access,primary_location,"
                            "best_oa_location,language,type"}
        if self.api_key:
            params["api_key"] = self.api_key
        if self.client.settings.contact:
            params["mailto"] = self.client.settings.contact
        payload, hdrs = self.client.get(f"{self.BASE}?{urllib.parse.urlencode(params)}")
        records = parse_openalex(payload)
        for r in records:
            r.provenance["rate_limit_headers"] = hdrs
        return records


class CrossrefProvider:
    name = "crossref"
    BASE = "https://api.crossref.org/works"

    def __init__(self, enabled: bool, settings: HttpSettings | None = None) -> None:
        self.enabled = enabled
        self.client = _JsonClient(settings or HttpSettings())

    def status(self) -> ProviderStatus:
        if not self.enabled:
            return ProviderStatus(self.name, "academic_metadata", "ACADEMIC_PROVIDER_DISABLED", False,
                                  "Crossref metadata lookup is disabled by configuration.")
        return ProviderStatus(self.name, "academic_metadata", "ACADEMIC_METADATA_AVAILABLE", True,
                              "Bibliographic metadata only (DOI, title, authors, licence links); no full text.")

    def search(self, query: str, *, limit: int = 10) -> list[SourceRecord]:
        if not self.enabled:
            raise ProviderError("ACADEMIC_PROVIDER_DISABLED", "Crossref lookup is disabled")
        params = {"query.bibliographic": query[:300], "rows": str(max(1, min(limit, 25))),
                  "select": "DOI,title,author,issued,license,link,type,container-title,URL"}
        if self.client.settings.contact:
            params["mailto"] = self.client.settings.contact
        payload, _ = self.client.get(f"{self.BASE}?{urllib.parse.urlencode(params)}")
        return parse_crossref(payload)


UNINVESTIGATED_ACADEMIC_PROVIDERS = {
    "core": "CORE — not reachable from the development environment; adapter not implemented.",
    "europe_pmc": "Europe PMC — not reachable from the development environment; adapter not implemented.",
    "arxiv": "arXiv — not reachable from the development environment; adapter not implemented.",
    "doaj": "DOAJ — not reachable from the development environment; adapter not implemented.",
    "greek_repositories": "Greek institutional repositories (e.g. OAI-PMH endpoints) — not investigated; "
                          "adapter not implemented.",
}


def internet_search_status(configured: bool, external_transmission_enabled: bool) -> ProviderStatus:
    if not configured:
        return ProviderStatus("internet_search", "internet_search", "INTERNET_SEARCH_NOT_CONFIGURED", False,
                              "No internet search provider is configured; internet sources are not covered.")
    if not external_transmission_enabled:
        return ProviderStatus("internet_search", "internet_search", "EXTERNAL_TRANSMISSION_DISABLED", False,
                              "An internet search provider would receive document text; external transmission is "
                              "disabled, so internet coverage is unavailable.")
    return ProviderStatus("internet_search", "internet_search", "INTERNET_SEARCH_NOT_IMPLEMENTED", False,
                          "No internet search provider adapter is implemented in this build.")


def semantic_status() -> ProviderStatus:
    return ProviderStatus("semantic", "semantic", "SEMANTIC_MODEL_UNAVAILABLE", False,
                          "No multilingual embedding model is installed and validated; semantic (paraphrase) "
                          "candidate retrieval is unavailable. Exact and approximate matching are unaffected.")


def translation_status() -> ProviderStatus:
    return ProviderStatus("translation", "translation", "TRANSLATED_MATCHING_UNAVAILABLE", False,
                          "Cross-language (el↔en) matching needs a local embedding or translation model; none is "
                          "installed. Document text is never sent to external translation services.")
