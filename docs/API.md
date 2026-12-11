# REST API (v1)

Base path: `/api/v1`. The live OpenAPI document is at `/api/v1/openapi.json`, with interactive docs
at `/api/v1/docs`. `/health` (unversioned) is a liveness probe.

## 1. Conventions

**Authentication.** `POST /auth/login` sets two cookies:
* `ag_session`: an opaque session token, `HttpOnly`, `SameSite=Lax`, `Secure` (unless
  `AG_COOKIE_SECURE=false`). Only its SHA-256 hash is stored server-side.
* `ag_csrf`: the CSRF token, readable by JavaScript. It is also returned in the login body as
  `csrf_token`.

Every non-safe request (POST/PATCH/PUT/DELETE) must send `X-CSRF-Token: <token>`, otherwise
403 `CSRF_FAILED`. Sessions expire after 60 minutes idle or 12 hours absolute (configurable).

**Errors.** Every error, including validation, 404 and 500, has the same shape:
```json
{"error": {"code": "DUPLICATE_DOCUMENT", "message": "…", "details": {"existing_document_id": "…"}, "request_id": "…"}}
```
Every response carries `X-Request-ID`. A 500 never includes stack traces or exception text.

**Authorization.** Objects outside the caller's scope return **404 `NOT_FOUND`**, not 403, so that
identifiers cannot be probed. A 403 `FORBIDDEN` means the object is visible but the action is not
allowed (e.g. a co-teacher deleting someone else's document).

**Security headers.** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, and on API
responses `Cache-Control: no-store` and `Content-Security-Policy: default-src 'none'`.

## 2. Endpoints

### Authentication and account
| Method | Path | Description |
|--------|------|-------------|
| POST | `/auth/login` | `{email, password}` → `LoginResponse` (user, memberships, csrf_token, session_expires_at). 401 `INVALID_CREDENTIALS` (identical for unknown users), 429 `LOGIN_RATE_LIMITED`. |
| POST | `/auth/logout` | Revokes the session server-side. 204. |
| GET | `/auth/session` | The current session and its expiry. |
| GET / PATCH | `/me` | Profile; PATCH accepts `display_name` and `preferred_language` (`en`/`el`). |
| POST | `/me/password` | `{current_password, new_password}`. Revokes all *other* sessions. 204. |
| POST | `/auth/password-reset` | v0.9.0. No session needed. `{token, new_password}` with a token from an administrator-issued link. Sets the password, marks the link used, revokes **all** of the user's sessions and clears failed sign-in attempts for the account. 204. 400 `PASSWORD_RESET_INVALID` (unknown, used, replaced or expired link, or a deactivated account; the same answer for each), 422 `WEAK_PASSWORD` (the link stays usable). |

### Administration (no public registration)
| Method | Path | Who |
|--------|------|-----|
| GET / POST | `/admin/institutions` | Platform admin |
| GET / POST | `/institutions/{id}/members` | Institution admin of that institution (or platform admin). POST `{email, display_name, password, role}`. |
| PATCH | `/institutions/{id}/members/{user_id}` | `{status: active|suspended}` and/or `{account_active: bool}`. Deactivation revokes all of the user's sessions. v0.9.0: the membership is checked before anything changes; a user who is not a member of `{id}` gets 404 and nothing is changed. |
| POST | `/institutions/{id}/members/{user_id}/password-reset` | v0.9.0. Institution admin of that institution (or platform admin). → 201 `{token, expires_at}`. The administrator hands the link `<site>/reset-password#token=<token>` to the user. Only a SHA-256 hash of the token is stored; it is valid for `AG_PASSWORD_RESET_TTL_HOURS` (default 24) and works once; a new link replaces an unused earlier one. The current password keeps working until the link is used. 404 when the user is not a member of `{id}`, or (institution admins) when the user is a platform admin or also belongs to an institution the caller does not administer; 422 `SELF_PASSWORD_RESET` for the caller's own account (use `/me/password`), 422 `ACCOUNT_INACTIVE` for a deactivated account. The CLI `academicguard reset-password --email … --base-url …` issues the same link on the host. |

### Teaching
| Method | Path | Notes |
|--------|------|-------|
| GET / POST | `/classrooms` | The creator becomes the owner. |
| GET / PATCH | `/classrooms/{id}` | |
| GET / POST | `/classrooms/{id}/teachers` | Add a co-teacher from the same institution (`{user_id}`). |
| GET / POST | `/classrooms/{id}/students` | POST `{count}` and/or `{external_refs: [...]}` creates pseudonymous students; external references are stored only as HMACs. |
| GET | `/students/{id}` | |
| GET / POST | `/classrooms/{id}/assignments` | |
| GET | `/assignments/{id}` | |
| GET | `/assignments/{id}/submissions` | |

### Documents
| Method | Path | Notes |
|--------|------|-------|
| POST | `/documents/upload` | `multipart/form-data`: exactly one `file` part, plus optional `title`, `institution_id`, `classroom_id`, `assignment_id`, `student_id`, `allow_duplicate`. Streamed to disk. **201** returns `DocumentOut` with the job. Errors: 413 `FILE_TOO_LARGE`; 415 `EMPTY_FILE`, `UNSUPPORTED_FORMAT`, `INVALID_FILE_SIGNATURE`, `EXTENSION_MISMATCH`, `MIME_MISMATCH`, `PASSWORD_PROTECTED`, `ARCHIVE_LIMIT_EXCEEDED`; 409 `DUPLICATE_DOCUMENT` (with `existing_document_id`). |
| POST | `/documents/paste` | JSON `{text, title?, …scope, allow_duplicate?}`. Max `AG_MAX_PASTE_CHARS`. |
| GET | `/documents?limit&offset&classroom_id&assignment_id` | Only documents visible to the caller. |
| GET | `/documents/{id}` | Metadata, latest version (format, sizes, SHA-256, language profile, warnings) and latest job. |
| DELETE | `/documents/{id}` | Owner, institution admin or classroom owner. Removes all derived data and the stored file. 204. |
| GET | `/documents/{id}/status` | The latest job (`JobOut`). |
| GET | `/documents/{id}/jobs` | All jobs for the latest version. |
| GET | `/documents/{id}/text?offset&length` | Layer B slice (`length` ≤ 200,000), with `total_chars` and `text_sha256`. Audited as `document.text_view`. 404 `TEXT_NOT_AVAILABLE` before processing. |
| GET | `/documents/{id}/blocks?offset&limit` | Layer C blocks with original offsets and text. |
| GET | `/documents/{id}/sentences?offset&limit` | Sentence spans. |
| GET | `/documents/{id}/qualification` | Layer E assessment and segments. Includes a `note` that eligibility is a policy, not an analysis. |
| GET | `/documents/{id}/original` | The unmodified original file (`Content-Disposition: attachment` with an RFC 5987 filename). Audited. |
| GET | `/documents/{id}/analyses` | Engine statuses and recorded runs. |
| POST | `/documents/{id}/analyses` | `{engines: [ai_writing, similarity, translated_similarity, integrity]}`. Since Phase 2: `similarity` queues a run with the default scope (every repository the caller may match against) and returns its id in `similarity_run_ids`; if it cannot run, a run with status `NOT_ELIGIBLE` and `status_reason` = the error code (e.g. `NO_COMPARISON_TARGETS`, `DOCUMENT_NOT_PROCESSED`) is recorded. `integrity` runs immediately. Since Phase 3: `ai_writing` queues an AI-writing analysis when a validated model exists (id in `ai_writing_result_ids`), otherwise it is recorded as `MODEL_UNAVAILABLE`; `translated_similarity` is recorded as `MODEL_UNAVAILABLE`, both with `result_summary: null`. **An unavailable engine never returns a score.** |

### Jobs
| Method | Path | Notes |
|--------|------|-------|
| GET | `/jobs/{id}` | `JobOut`: status, progress `{stages_completed, stages_total, fraction, current_stage}`, attempts, error `{code, message, retryable}`, and the stages of the current attempt. |
| POST | `/jobs/{id}/cancel` | QUEUED → CANCELLED immediately; RUNNING → `cancel_requested=true` (honoured at the next stage boundary). 409 `JOB_NOT_CANCELLABLE` for terminal jobs. |
| POST | `/jobs/{id}/retry` | FAILED or CANCELLED only (409 `JOB_NOT_RETRYABLE`); limited by `AG_JOB_MAX_MANUAL_RETRIES` (409 `RETRY_LIMIT_REACHED`). |

Job statuses: `QUEUED, RUNNING, COMPLETED, PARTIAL, FAILED, CANCELLED`.
Job types: `DOCUMENT_PROCESSING` (stages `VALIDATE, EXTRACT, STRUCTURE, QUALIFY, PERSIST`),
`SOURCE_INDEXING` (`LOAD_TEXT, TOKENIZE, FINGERPRINT, MINHASH, PERSIST_INDEX`) and
`SIMILARITY_ANALYSIS` (the 16 stages in SIMILARITY_ENGINE.md §2). Each stage is recorded with its real
status: `completed`, `skipped` or `unavailable`.
Job error codes include the document-processing codes (`MALFORMED_DOCUMENT`,
`PASSWORD_PROTECTED`, `RESOURCE_LIMIT_EXCEEDED`, `PAGE_LIMIT_EXCEEDED`, `EXTRACTION_TIMEOUT`,
`EXTRACTION_SANDBOX_FAILURE`, `TEXT_ENCODING_UNDETECTED`, …), plus `NO_EXTRACTABLE_TEXT`,
`WORKER_LOST` and `INTERNAL_ERROR`.

### Repositories and permissions (Phase 2)
| Method | Path | Notes |
|--------|------|-------|
| POST | `/repositories` | `{name, repository_type, scope, institution_id?, classroom_id?, description?, passage_visibility?, retention_days?}`. Types: `teacher_reference, previous_submissions, institution_owned, open_access_research, public_domain, licensed_web`. Scopes: `institution` (institution admin only, 403 otherwise), `classroom` (classroom owner or admin), `owner`. `previous_submissions` defaults to `passage_visibility=match_only`. |
| GET | `/repositories?institution_id` | Repositories the caller may match against, with `can_manage` and `can_view_passages`. |
| GET / PATCH / DELETE | `/repositories/{id}` | PATCH: name, description, passage_visibility, retention_days, status (`active`/`archived`). DELETE removes sources, stored files, fingerprints, LSH bands, search vectors and matches; affected runs become `stale`. |
| GET | `/repositories/{id}/stats` | Versions by indexing status, fingerprint rows, distinct hashes, most frequent hashes, high-frequency threshold. |
| POST | `/repositories/{id}/reindex` | 202 `{job_ids}`. |
| GET / POST | `/repositories/{id}/permissions` | Managers only (403). POST `{permission: match|view, classroom_id | user_id}`. |
| DELETE | `/repositories/{id}/permissions/{permission_id}` | 204. |

### Sources (Phase 2)
| Method | Path | Notes |
|--------|------|-------|
| POST | `/repositories/{id}/sources` | `multipart/form-data`: `file` + optional `title, author, url, doi, publication_date (YYYY[-MM[-DD]]), license, original_language, source_kind, allow_duplicate`. Processed in the extraction sandbox, then indexed. Metadata is stored only as supplied (`metadata_provenance`). 409 `DUPLICATE_SOURCE` for a byte-identical file in the repository. |
| POST | `/repositories/{id}/sources/url` | `{url, …metadata}`. 503 `URL_INGESTION_DISABLED` unless enabled. Fetch errors (422): `URL_INVALID`, `URL_SCHEME_NOT_ALLOWED`, `URL_CREDENTIALS_NOT_ALLOWED`, `URL_PORT_NOT_ALLOWED`, `URL_DNS_FAILED`, `URL_ADDRESS_NOT_ALLOWED` (private, loopback, link-local, CGNAT, ULA, mapped or documentation ranges, also after redirects), `URL_TOO_MANY_REDIRECTS`, `URL_RESPONSE_TOO_LARGE`, `URL_CONTENT_TYPE_NOT_ALLOWED`, `ACCESS_RESTRICTED` (401/402/403/407/451: never bypassed), `URL_FETCH_FAILED`, `NO_EXTRACTABLE_TEXT`. |
| POST | `/repositories/{id}/index-submissions` | `{authorization_basis, document_ids? | assignment_id?}`. Only into `previous_submissions` (422 `REPOSITORY_TYPE_MISMATCH`); 422 `AUTHORIZATION_BASIS_REQUIRED`. Submissions are never indexed automatically. |
| POST | `/repositories/{id}/imports` | `{provider: openalex|crossref, query, limit}` → metadata-only sources. 503 `ACADEMIC_PROVIDER_DISABLED` / `PROVIDER_UNAVAILABLE`; 502 `PROVIDER_HTTP_ERROR`, `PROVIDER_BAD_RESPONSE`, `PROVIDER_RESPONSE_TOO_LARGE`, `PROVIDER_URL_INVALID`. |
| GET | `/repositories/{id}/sources?limit&offset` | `SourceList` with the latest version's indexing status. |
| GET / PATCH / DELETE | `/sources/{id}` | DELETE removes the source, its stored file (if it was uploaded as a source) and all derived index data. |
| GET | `/sources/{id}/text` | Layer-B text, only where the caller may view passages; otherwise 404. |
| POST | `/sources/{id}/reindex` | 202 `{job_ids}`. |
| GET | `/search/sources?q&mode=keyword|phrase&language=el|en&repository_id&limit≤50&offset` | PostgreSQL full-text search over indexed full-text sources the caller can access; `ts_rank_cd` ranking; snippets only where passages may be viewed (`snippet_redacted`). |

### Similarity (Phase 2)
| Method | Path | Notes |
|--------|------|-------|
| POST | `/documents/{id}/similarity` | `{search_repositories=true, repository_ids?, compare_document_ids?, compare_assignment_submissions=false, compare_classroom_ids?, include_previous_drafts=true, filters?}` → 202 `SimilarityRunOut` (status `QUEUED` unless processed inline). 409 `DOCUMENT_NOT_PROCESSED`; 422 `NO_COMPARISON_TARGETS`, `TOO_MANY_COMPARISONS`, `NOT_A_SUBMISSION`, `INVALID_FILTERS`; 404 for any repository or document outside the caller's scope. |
| GET | `/documents/{id}/similarity` | Runs of all versions of the document. |
| GET | `/similarity/runs/{id}` | Run with params, scope, coverage, stats and the latest report revision. `stale=true` when evidence it relied on was deleted. |
| GET | `/similarity/runs/{id}/matches?limit≤500&offset&include_passages` | Raw evidence (unfiltered). Each match: kind (`exact`/`approximate`), both offsets and token intervals, matched words, method, verification, quote/citation status and association, group 1–5, source metadata. With `include_passages=true`: `document_passage` and `source_passage` (null + `source_passage_redacted=true` when the caller may not view it). |
| GET | `/similarity/runs/{id}/matches/{match_id}` | One match with passages (subject to redaction). |
| GET / POST | `/similarity/runs/{id}/revisions` | POST `{filters, reason?}` computes a new revision from the unchanged raw evidence (409 `RUN_NOT_COMPLETED`). |
| POST | `/assignments/{id}/similarity/batch` | `{compare_within_assignment=true, search_repositories=true}` → one run per processed submission. |
| GET / PUT | `/assignments/{id}/similarity/filters` | Default filters for new runs of the assignment's submissions (PUT: classroom managers). |
| GET | `/similarity/coverage` | Which providers are configured / unavailable, URL ingestion state and the coverage statement. |

### Citations and integrity (Phase 2)
| Method | Path | Notes |
|--------|------|-------|
| GET | `/documents/{id}/citations` | Rule-based citation, quotation and bibliography annotations with layer-B offsets and confidence. |
| POST / GET | `/documents/{id}/integrity` | Run / read the integrity inspection: flags with code, offsets, evidence, explanation and `legitimate_explanations`, plus per-check coverage. 409 `DOCUMENT_NOT_PROCESSED`; GET 404 `NO_INSPECTION`. |

### AI-writing (Phase 3, see AI_DETECTION.md)
| Method | Path | Notes |
|--------|------|-------|
| POST | `/documents/{id}/ai-writing` | → 202 `AiWritingResultOut`. Queues a job `AI_WRITING_ANALYSIS` when a validated model is registered; otherwise the result is returned at once with status `model_unavailable` (no job, no numbers). 409 `DOCUMENT_NOT_PROCESSED`; 422 `NOT_A_SUBMISSION`; 404 outside the caller's scope. |
| GET | `/documents/{id}/ai-writing` | Results for all versions of the document, newest first (no windows). |
| GET | `/ai-writing/results/{result_id}` | One result with its windows (`seq, start_offset, end_offset, word_count, language, probability, label, excluded_reason`); offsets are layer-B offsets of `document_version_id`. `include_text=true` adds each window's text. 404 outside the caller's scope. |

`AiWritingResultOut`: `status` (`queued`, `running`, `available`, `inconclusive`, `unsupported_language`,
`text_too_short`, `insufficient_data`, `model_unavailable`, `failed`, `cancelled`), `reason_code`,
`engine_version`, `language`, `qualifying_words`, `analyzed_words`, `model` (name, version, sha256,
languages, thresholds), `summary` (**null unless `available`/`inconclusive`**), `explanation`,
`limitations`, `error_code`, timestamps. `probability` is the calibrated probability of the model's
AI-generated training class; it is never an authorship verdict.

### System
| Method | Path | Notes |
|--------|------|-------|
| GET | `/system/health` | Public. `{status: ok|degraded, components: {database, broker, storage}}`; 503 when degraded. No versions or configuration are exposed. |
| GET | `/system/capabilities` | Authenticated. A list of `{code, available, category, detail}`. |
| GET | `/system/limits` | v0.9.0. Authenticated. `{max_upload_bytes, max_paste_chars, min_document_words}` as configured, so the interface can refuse a file that is too large before sending it. |
| GET | `/system/about` | v0.9.0. Authenticated. `{version}` of the server. The public `/system/health` still exposes no version. |
| GET | `/system/operations` | Phase 5. Platform admins only (403 otherwise). Readiness, queue depth, responding workers, jobs by type and status, stalled-job counts, last-24-hour finished/failed counts with p50/p95 durations and failure codes, model registry statuses, provider statuses, storage free space. Counts and identifiers only; never document content. |
| GET | `/ready` (outside `/api/v1`) | Phase 5. Unauthenticated readiness probe for the host: 200 when database, schema revision, broker and storage are ready, otherwise 503 with the failing component. Not exposed through the institutional reverse proxy. |

### Reporting platform (Phase 4, see REPORTING.md)
| Method | Path | Notes |
|--------|------|-------|
| GET | `/overview` | `?from=&to=&classroom_id=`. Counts of documents, jobs and analyses in the caller's scope, recent documents, engine availability. No scores, rankings or per-student figures. |
| GET / PUT | `/me/preferences` | `theme` (`system`/`light`/`dark`), `default_analyses`, `default_repository_ids` (≤50, must be accessible), `default_retention_days` (1–3650 or null = keep). 422 `INVALID_PREFERENCES`. The interface language stays on `PATCH /me preferred_language`. |
| GET | `/documents/{id}/review` | The caller's own private review of the latest version (status + entries). Never visible to anyone else, administrators included. |
| PUT | `/documents/{id}/review` | `{status}`: `not_reviewed`, `in_review`, `reviewed`, `clarification_requested`, `dismissed`. 422 `INVALID_REVIEW_STATUS`. |
| POST | `/documents/{id}/review/entries` | `{kind, body ≤5000, engine?, target_ref?, start_offset?, end_offset?}` (offsets: layer-B code points of the latest version). 422 `INVALID_REVIEW_ENTRY`, `REVIEW_ENTRY_LIMIT` (500 per review). |
| DELETE | `/documents/{id}/review/entries/{entry_id}` | 204. 404 for another user's entry. |
| GET | `/documents/{id}/export` | `?format=pdf|csv|json&include_review=false&language=en|el`. Stored results only; separate sections; passages follow passage permissions; `language` changes PDF labels only. Audited (format, notes flag). |
| POST | `/exports/documents` | `{document_ids (1–200), format: csv|json}`. One summary row per document; any inaccessible id → 404 for the whole request. |
| GET | `/admin/audit-events` | Institution or platform admins. `?institution_id=&action=&limit≤500&offset=`. Audit details never contain document text. |
| GET | `/models`, `/models/{id}` | Registered AI-writing models; the single-model view includes the stored evaluation report (never recomputed). |
| PATCH | `/admin/models/{id}` | Platform admins. `{status: withdrawn|deprecated}`; a model cannot be (re)validated here, only with the CLI and evidence. 422 `INVALID_MODEL_STATUS`. |
| GET | `/institutions/{id}/retention` | Institution admins: installation default, institution policies, external-transmission setting. |

AI-writing responses gained `suppressed` (Phase 4): when `AG_AI_REPORT_SUPPRESS_BELOW_PERCENT` is set,
an `available` result with a flagged share above 0 and below the threshold is returned to non-admin
viewers with `suppressed: true`, a summary of `{document_indication: "below_reporting_threshold"}`
and no window probabilities or labels. Institution admins receive the full result.

Behaviour change (Phase 4): suspending a membership (`PATCH /institutions/{id}/members/{user_id}
{status: suspended}`) now also revokes the member's sessions.

## 3. Capability codes

`PDF_SUPPORTED`, `DOCX_SUPPORTED`, `TXT_SUPPORTED`, `RTF_SUPPORTED`, `PASTED_TEXT_SUPPORTED`,
`GREEK_TOKENIZATION_AVAILABLE`, `ENGLISH_TOKENIZATION_AVAILABLE`,
`LANGUAGE_IDENTIFICATION_AVAILABLE`, one of `OCR_AVAILABLE` / `OCR_UNAVAILABLE` /
`OCR_LANGUAGE_UNAVAILABLE` / `OCR_DISABLED` (detected at runtime), `AI_MODEL_UNAVAILABLE` or (Phase 3, with a validated model) `AI_WRITING_AVAILABLE`,
`SIMILARITY_ENGINE_AVAILABLE` (Phase 2), `TRANSLATED_MATCHING_UNAVAILABLE`, `SEMANTIC_MODEL_UNAVAILABLE`,
`INTEGRITY_INSPECTION_AVAILABLE` (Phase 2), `INTERNET_SEARCH_NOT_CONFIGURED`, per academic provider
`OPENALEX_ACADEMIC_PROVIDER_DISABLED` / `…_ACADEMIC_METADATA_AVAILABLE` (likewise `CROSSREF_…`) and
`CORE_/EUROPE_PMC_/ARXIV_/DOAJ_/GREEK_REPOSITORIES_ACADEMIC_PROVIDER_NOT_IMPLEMENTED`,
`URL_INGESTION_DISABLED` / `URL_INGESTION_ENABLED` and `EXTERNAL_TRANSMISSION_DISABLED`.
For status-style codes, `available` states whether the named condition is in effect.
For example, `EXTERNAL_TRANSMISSION_DISABLED` with `available: true` means the safeguard is active.

### Phase 2 error codes

`DUPLICATE_SOURCE`, `REPOSITORY_ARCHIVED`, `INVALID_REPOSITORY_TYPE`, `INVALID_REPOSITORY_SCOPE`,
`INSTITUTION_REQUIRED`, `INVALID_SOURCE_KIND`, `REPOSITORY_TYPE_MISMATCH`, `AUTHORIZATION_BASIS_REQUIRED`,
`URL_INGESTION_DISABLED`, the fetch codes above, `ACADEMIC_PROVIDER_DISABLED`, `UNKNOWN_PROVIDER`,
the provider codes above, `NO_FULL_TEXT`,
`DOCUMENT_NOT_PROCESSED`, `NOT_A_SUBMISSION`, `NO_COMPARISON_TARGETS`, `TOO_MANY_COMPARISONS`,
`INVALID_FILTERS`, `RUN_NOT_COMPLETED`, `NO_INSPECTION`. Job error codes: `SIMILARITY_RUN_MISSING`,
`DOCUMENT_TEXT_MISSING`, `FINGERPRINT_CONFIG_CHANGED`, `SOURCE_VERSION_MISSING`, `SOURCE_TEXT_MISSING`.
Source-version `indexing_error`: `BELOW_SHINGLE_LENGTH`, `NO_TOKENS`, or the processing job's error code.

### Phase 3 codes

Result `reason_code`: `ANALYZED`, `MOSTLY_INCONCLUSIVE_WINDOWS`, `TOO_FEW_QUALIFYING_WORDS`,
`TOO_FEW_ANALYSABLE_WORDS`, `LANGUAGE_NOT_VALIDATED`, `UNSUPPORTED_LANGUAGE`, `POOR_EXTRACTION_QUALITY`,
`NO_VALIDATED_MODEL`, `MODEL_ARTIFACT_MISSING`, `MODEL_ARTIFACT_CHECKSUM_MISMATCH`, `MODEL_ARTIFACT_INVALID`.
Window `excluded_reason`: `language_not_validated`, `unsupported_language`, `window_below_minimum_length`.
Job error codes: `AI_RESULT_MISSING`, `DOCUMENT_TEXT_MISSING`, `AI_WINDOW_OFFSETS_INVALID`.
Registry (CLI `register-ai-model`): `MODEL_ARTIFACT_MISSING`, `EVALUATION_ARTIFACT_MISMATCH`,
`EVALUATION_CRITERIA_MISMATCH`.

### Phase 4 codes

`INVALID_PREFERENCES`, `INVALID_REVIEW_STATUS`, `INVALID_REVIEW_ENTRY`, `REVIEW_ENTRY_LIMIT`,
`INVALID_MODEL_STATUS`.

### Phase 5 codes

* `RATE_LIMITED` (429, with a `Retry-After` header in seconds): per signed-in user and minute, separate
  buckets for writes (any non-GET request), source search (`/search/sources`) and exports
  (`/documents/{id}/export`, `/exports/documents`). Defaults 120 / 60 / 30, set with
  `AG_API_RATE_LIMIT_{WRITE,SEARCH,EXPORT}_PER_MINUTE` (0 disables a bucket). If the broker is unreachable the
  limiter lets requests through (availability over throttling) and logs the condition.
* Registry (CLI `register-ai-model`): `MODEL_IS_TEST_FIXTURE` (a TEST FIXTURE artefact outside a
  non-production installation with `AG_ALLOW_TEST_FIXTURE_MODELS=true`), `EVALUATION_CRITERIA_NOT_MET` (the
  report's measured values fail the pre-registered gates even if its pass flags say otherwise).
  Model load: an already-registered fixture is refused at load time with `MODEL_IS_TEST_FIXTURE`, and the
  engine reports `model_unavailable`.

### v0.9.0 codes (production-readiness release)

* `PASSWORD_RESET_INVALID` (400): the reset link is unknown, already used, replaced by a newer link, expired, or the account was deactivated.
* `SELF_PASSWORD_RESET` (422): an administrator asked for a reset link for their own account.
* `ACCOUNT_INACTIVE` (422): a reset link was requested for a deactivated account.

Interactive API documentation (`/api/v1/docs`) and the OpenAPI schema (`/api/v1/openapi.json`) are off by default when
`AG_ENVIRONMENT=production`; set `AG_API_DOCS_ENABLED=true` to turn them on. In other environments they stay on.

## 4. Data contracts for later phases

`packages/shared/ag_contracts` defines `EngineStatus` and the (not yet instantiated) result
contracts `TextSpan`, `AiWritingSegmentResult`, `AiWritingResult`, `SimilarityMatch` and
`SimilarityResult`. Every span is expressed in original layer-B offsets of a specific
`version_id`. Engines in later phases must return these contracts and persist them as described in
DATABASE.md §4.

## 5. Example

```bash
curl -c jar -H 'Content-Type: application/json' \
     -d '{"email":"teacher@example.org","password":"…"}' http://localhost:8000/api/v1/auth/login
CSRF=$(awk '$6=="ag_csrf"{print $7}' jar)
curl -b jar -H "X-CSRF-Token: $CSRF" -F "file=@essay.docx" -F "title=Essay 1" \
     http://localhost:8000/api/v1/documents/upload
```
(`AG_COOKIE_SECURE=false` is needed for plain-HTTP testing with curl.)
