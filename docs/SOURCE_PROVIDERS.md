# Source repositories and providers (Phase 2)

This document describes **where comparison sources come from**, what each provider can and cannot do, and
what is deliberately switched off. Matching only ever covers sources that are actually indexed in this
installation. **No global internet, publisher or third-party submission corpus is searched**, and the
product must not be described as offering such coverage.

Status vocabulary: **implemented** (code and tests in this repository), **experimental** (implemented,
tested against recorded fixtures only, disabled by default), **not implemented**, **blocked** (could not be
investigated or reached in the development environment).

## 1. Repository types

| `repository_type` | Intended content | Match priority¹ | Default `passage_visibility` |
|---|---|---|---|
| `teacher_reference` | Reference texts a teacher supplies for one course | 10 | `full` |
| `institution_owned` | Material the institution owns or is licensed to store | 20 | `full` |
| `open_access_research` | Open-access publications that the operator ingested as full text | 30 | `full` |
| `public_domain` | Public-domain works | 40 | `full` |
| `licensed_web` | Web pages the operator fetched and may store | 50 | `full` |
| `previous_submissions` | Student submissions that were **explicitly** indexed (§3.4) | 60 | `match_only` |

¹ This number only breaks ties when one passage matches several sources equally well (docs/SCORING_POLICY.md
§4). It makes no claim about which source is the original.

**Scope.**
* `institution`: every member of the institution may match against the repository.
* `classroom`: only members of that classroom may match against it.
* `owner`: only the owning user may match against it.
* In addition, explicit `repository_permissions` grants give a classroom or a user `match` or `view`.

**Who may manage a repository.** Managing means editing it, adding sources, deleting sources and granting
permissions. This is allowed for:
* institution admins;
* the repository owner;
* the owning teacher of a classroom-scoped repository.

**Passage visibility.** `passage_visibility = match_only` means a run may report that a match exists and give
the source's metadata, but the source passage itself is redacted. A user sees the passage only with a `view`
grant or management rights (`authz.can_view_passages`). Repositories that are out of scope always return 404.

**Repository fields.** Besides type, scope and visibility, a repository records:
* `description`;
* `retention_days`: sources older than this are deleted by `academicguard apply-retention`, which cascades to
  their fingerprints;
* status (`active` | `archived` | `inactive`) and `indexing_enabled`;
* maintained counters: `source_count`, `indexed_source_count`, `indexing_status`, `last_indexed_at`.

## 2. Source fields

A source is a `sources` row plus one or more `source_versions`. Each version points to a normal
`document_versions` row with `documents.purpose = 'source'`, so sources go through the same sandboxed
extraction and the same layer-A/B storage as submissions.

**Metadata fields.** `title`, `author`, `url`, `doi`, `publication_date` (YYYY, YYYY-MM or YYYY-MM-DD as
supplied), `retrieval_date`, `license`, `original_language` and `source_kind`. The possible `source_kind`
values are `reference`, `template`, `teacher_material`, `submission`, `web_page` and `publication`.

**Where metadata comes from.** Metadata is **only what the uploader states, or what an extractor or provider
reports**. Nothing is inferred or invented. `metadata_provenance` records where each field came from, for
example `{"title": "html_title"}` or `{"doi": "openalex"}`.

**Full-text status.**
* `fulltext_available` is false for metadata-only records.
* A metadata-only record has the version status `metadata_only`. It is never fingerprinted, never
  candidate-retrieved and never counted in a score.
* It can still be listed (`GET /repositories/{id}/sources`) and read (`GET /sources/{id}`). It is not returned
  by full-text search (`/search/sources`), because it has no text.

**Duplicates.**
* `content_hash` is the sha256 of the stored file. An identical file uploaded again to the same repository is
  rejected with `409 DUPLICATE_SOURCE`.
* `source_versions.normalized_sha256` detects the same normalized text arriving in a different file in the same
  repository. Such a version gets the status `duplicate`, and `duplicate_of_source_id` points to the first source.

**Version indexing statuses.** `pending`, `indexing`, `indexed`, `failed`, `metadata_only`, `duplicate`,
`not_indexable` (text too short or empty). `indexing_error` holds a stable code, never document text.

## 3. Ingestion paths

| Path | Status | Entry point |
|---|---|---|
| Single file upload (PDF/DOCX/TXT/RTF) | implemented | `POST /repositories/{id}/sources` (multipart) |
| Batch import from a directory | implemented | `academicguard import-sources --repository-id … --directory … --as-user … [--manifest file.jsonl]` |
| Public URL | implemented, **disabled by default** | `POST /repositories/{id}/sources/url` |
| Explicit indexing of student submissions | implemented | `POST /repositories/{id}/index-submissions` |
| Academic metadata import (OpenAlex, Crossref) | experimental, **disabled by default**, metadata only | `POST /repositories/{id}/imports` |
| Reindex (repository or source) | implemented | `POST /repositories/{id}/reindex`, `POST /sources/{id}/reindex` |

Every path creates a `SOURCE_INDEXING` job after the database commit. Indexing is incremental: one job per
source version, so adding a source never re-fingerprints the others. A reindex creates new jobs for the
current `fingerprint_configs` row and replaces the version's fingerprints, MinHash signature and LSH bands
in one transaction.

### 3.1 File upload and batch import

The file goes through the same validation as Phase 1 submissions:
* size limit;
* magic-byte sniffing;
* macro and encryption detection;
* sandboxed extraction.

**Batch import.** `import-sources` reads one directory (not recursively) and calls the same service function
for each file, so authorization, duplicate detection and audit records are identical to an upload.
* The optional manifest is JSON lines (`{"file": …, "title": …, "author": …, "url": …, "doi": …,
  "publication_date": …, "license": …, "original_language": …, "source_kind": …}`). It is the only source of
  metadata. A file with no manifest title gets the document's system title (derived from the file name), and the
  provenance records `title: system_label`. Any field that the caller supplies is recorded as `user_supplied`.
* A file that fails with an application error (validation, duplicate, …) is reported as `skipped <name>: <code>`
  and the rest of the batch continues. Each file is committed in its own transaction.

### 3.2 Public URL ingestion (`AG_SOURCE_URL_INGESTION_ENABLED`, default `false`)

When the setting is off, the endpoint returns `503 URL_INGESTION_DISABLED`. When it is on,
`ag_similarity.safe_fetch.fetch` (version `safe-fetch-1`) enforces the following:

**URL validation**
* `http`/`https` only.
* No credentials in the URL.
* Ports 80 and 443 only.

**SSRF protection**
* The host is resolved **once**, and **every** resolved address must be public. These are rejected:
  * private, loopback, link-local, multicast, reserved and unspecified addresses;
  * CGNAT 100.64/10;
  * IPv6 ULA fc00::/7 and NAT64 64:ff9b::/96;
  * the documentation and benchmark ranges;
  * IPv4-mapped forms of all of the above.
* The connection is made to the vetted address, while TLS still verifies the certificate for the host name.
  A DNS answer that changes between the check and the connection (DNS rebinding) therefore cannot redirect
  it.

**Redirects**
* Redirects are followed manually, at most 3.
* Each hop is validated again.

**Limits**
* Responses are capped at 5 MiB while streaming.
* Timeout is 15 s.
* Content types are allow-listed: `text/html`, `text/plain` and `application/xhtml+xml`.

**Access controls**
* No cookies and no authentication are sent.
* Paywalls and access controls are never bypassed: 401/402/403 responses fail with `ACCESS_RESTRICTED`.

**HTML conversion**
* Scripts, styles, `noscript`, templates, iframes, objects, SVG, `head`, `[hidden]` and `aria-hidden` elements
  are dropped, along with comments.
* Page content is data. Instructions found in a page are never followed.
* The stored source is the converted plain text. The fetch record is kept in `extraction_metadata.fetch`:
  requested URL, final URL, redirect chain, content type and byte count.
* The page `<title>` is used only when the caller supplied no title, and the provenance says `html_title`.

**Known gap.** The fetcher connects directly. In a deployment whose egress must go through an HTTP proxy,
fetches fail with `URL_FETCH_FAILED`; they do not bypass the proxy. This is documented, not solved.

**Legal note.** Whether a page may be stored and used as a comparison source depends on its licence and on
local law. The operator has to decide that. The system records the URL, licence (if supplied) and retrieval
date, but it does not decide.

### 3.3 Deduplication across paths

The file hash and the normalized-text hash (§2) apply to every path, URL ingestion included, because a
fetched page is stored as a text file.

### 3.4 Student submissions are **not** indexed automatically

Uploading a submission never adds it to any repository. Submissions are indexed only through an explicit
`POST /repositories/{id}/index-submissions` request, and only when all of the following hold:
* the caller can manage the target repository;
* the repository's type is `previous_submissions` (otherwise `REPOSITORY_TYPE_MISMATCH`);
* the request carries an `authorization_basis` text of at least 5 characters, for example a policy reference
  (otherwise `AUTHORIZATION_BASIS_REQUIRED`). The text is stored in the audit record. **Whether a basis is
  legally sufficient is for the institution to decide** (docs/PRIVACY.md);
* each document belongs to the repository's institution, is a submission, is visible to the caller and has
  been processed.

**What the indexed source contains.** The new source has `origin_document_id` set and a default title
derived from the assignment title. It stores no student name. Its passages are `match_only` by default.

**Deleting the original.** Deleting the original document deletes the indexed source, its fingerprints and
its MinHash/LSH rows (`ON DELETE CASCADE` through `origin_document_id` and `document_versions`). Similarity
runs that had matched it are marked stale with reason `evidence_deleted` (docs/DATABASE.md, deletion semantics).

## 4. Provider interface (`ag_similarity.providers`, `providers-1`)

```text
AcademicProvider.status() -> ProviderStatus(provider, kind, code, available, reason)
AcademicProvider.search(query, *, limit) -> list[SourceRecord]
SourceRecord: provider, provider_id, title, authors, publication_year, doi, url, fulltext_status,
              fulltext_url, license, language, retrieved_at, raw_type, provenance
fulltext_status ∈ metadata_only | abstract_only | open_access_fulltext_location | unknown
```

**What every adapter must follow**
* **Credentials.** They come from settings only, for example `AG_OPENALEX_API_KEY` as a `SecretStr`. They are
  never logged, and they are never part of a stored record.
* **Contact address.** `AG_ACADEMIC_PROVIDER_CONTACT` is an operator address for providers' "polite" pools.
  It is never a user's address.
* **Transport.** https only.
* **Timeout.** 15 s.
* **Response limit.** 2 MiB; larger responses fail with `PROVIDER_RESPONSE_TOO_LARGE`.
* **Rate limiting.** At least 0.2 s between requests on the client side.
* **Retries.** Up to 2 retries with exponential back-off (1 s, 2 s), only on 429, 5xx or network errors.
  Other HTTP errors fail at once with `PROVIDER_HTTP_ERROR`, plus the status code.
* **Provenance.** Each record carries `retrieved_at` and the provider id. OpenAlex records also keep the
  `x-ratelimit-*` response headers.
* **URLs.** URLs come **only from provider responses**. Nothing is constructed or guessed.
* **Snippets and abstracts.** These are never counted as verified full-text matches.
* **What is sent out.** No student text is sent to a provider. The query is the string the operator typed,
  truncated to 300 characters.

**Errors.**
* `PROVIDER_UNAVAILABLE` and `ACADEMIC_PROVIDER_DISABLED` → 503.
* Other provider errors → 502.
* A failed import changes nothing; no partial rows are written.

**Optional providers and the match pipeline.** In the match pipeline, an optional provider that is
unavailable is recorded in the run's `coverage.unavailable` list. Local matches stay valid
(docs/SIMILARITY_ENGINE.md §3).

## 5. Status of each provider

| Provider | Kind | Status | Default | What it gives | Notes |
|---|---|---|---|---|---|
| Local repositories | full text | **implemented** | on | Exact and approximate matches with offsets | Coverage = indexed sources the requester may use |
| OpenAlex (`api.openalex.org/works`) | academic metadata | **experimental** | off (`AG_ACADEMIC_PROVIDERS=openalex`) | Metadata; OA location URL if OpenAlex reports `is_oa` | Parser tested against a recorded response fixture (`tests/fixtures/providers/openalex_works_search_2026-12-09.json`). An OA location is **recorded, not fetched**: a person must ingest it explicitly via §3.2 after checking the licence. OpenAlex reports a per-request cost header (`x-ratelimit-cost-usd`), and the operator should review its terms and pricing. |
| Crossref (`api.crossref.org/works`) | academic metadata | **experimental** | off (`AG_ACADEMIC_PROVIDERS=crossref`) | DOI, title, authors, licence links | Always `metadata_only`. Licence/link fields describe publisher resources, and full text is not assumed to be accessible. Tested with a recorded fixture. |
| CORE | academic | **blocked / not implemented** | — | — | Host not reachable from the development environment; not investigated further |
| Europe PMC | academic | **blocked / not implemented** | — | — | Same |
| arXiv | academic | **blocked / not implemented** | — | — | Same |
| DOAJ | academic | **blocked / not implemented** | — | — | Same |
| Greek institutional repositories (OAI-PMH) | academic | **not implemented** | — | — | Not investigated |
| Internet search | full text | **not implemented** | — | — | `INTERNET_SEARCH_NOT_CONFIGURED`. If a provider were configured while `AG_EXTERNAL_TRANSMISSION_ENABLED=false`, the status would be `EXTERNAL_TRANSMISSION_DISABLED`, because such a provider would receive document text. If both were set, the status would still be `INTERNET_SEARCH_NOT_IMPLEMENTED`: no adapter exists. Internet search is never enabled for student submissions by default. |
| Semantic (embeddings) | candidate retrieval | **unavailable** | — | — | `SEMANTIC_MODEL_UNAVAILABLE`: no validated multilingual embedding model. `source_embeddings` table exists but is empty. |
| Translated matching (el↔en) | matching | **unavailable** | — | — | `TRANSLATED_MATCHING_UNAVAILABLE`: needs a local model. Document text is never sent to external translation services. |
| Publisher / subscription content, other vendors' private corpora | — | **not available** | — | — | No access is claimed or attempted |

**Live endpoints.** `GET /similarity/coverage` returns this table as live status codes for the running
configuration. Every similarity run also stores its own coverage record: the repositories searched, the
indexed versions considered and the unavailable providers.

**Testing against the live APIs.** The OpenAlex and Crossref adapters were **not** exercised against the live
APIs in the automated tests. The parsers are unit-tested against the recorded responses. The integration test
`test_metadata_only_imports_are_never_matched_and_provider_failures_are_reported` uses a test double that returns
records parsed from the recorded OpenAlex fixture. It checks three things:
* the import creates `metadata_only` sources with `fulltext_available = false` and provider provenance;
* those sources do not appear in full-text search;
* a provider failure surfaces as an error (502), not as an empty result.

Skipping records whose DOI is already in the repository is implemented but has **no dedicated test**.

## 6. Licence and legal notes (need legal review)

* **Storing third-party texts.** Storing a third-party text as a comparison source copies it. The operator is
  responsible for the right to store and compare each source. The `license` field and the repository type
  record this; they do not prove it.
* **Indexing student submissions.** This processes personal data and possibly copyrighted student work. The
  explicit authorization basis (§3.4) is a procedural control, not a legal determination.
* **Visibility of indexed submissions.** `match_only` on `previous_submissions` limits who can read another
  student's text in a report. Whether further limits are needed (for example cross-institution sharing,
  which is **not implemented**) is a policy question.
* **Patents.** Winnowing is described in a paper whose method is also covered by US patent 6,757,675.
  CA2810041C covers a specific highlighting approach. Both are recorded in docs/RESEARCH.md for legal review.
  No patent clearance has been done.
