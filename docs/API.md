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

### Administration (no public registration)
| Method | Path | Who |
|--------|------|-----|
| GET / POST | `/admin/institutions` | Platform admin |
| GET / POST | `/institutions/{id}/members` | Institution admin of that institution (or platform admin). POST `{email, display_name, password, role}`. |
| PATCH | `/institutions/{id}/members/{user_id}` | `{status: active|suspended}` and/or `{account_active: bool}`. Deactivation revokes all of the user's sessions. |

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
| POST | `/documents/{id}/analyses` | `{engines: [ai_writing, similarity, translated_similarity, integrity]}`. Records runs with status `MODEL_UNAVAILABLE` / `NOT_IMPLEMENTED` and `result_summary: null`. **No score is ever returned.** |

### Jobs
| Method | Path | Notes |
|--------|------|-------|
| GET | `/jobs/{id}` | `JobOut`: status, progress `{stages_completed, stages_total, fraction, current_stage}`, attempts, error `{code, message, retryable}`, and the stages of the current attempt. |
| POST | `/jobs/{id}/cancel` | QUEUED → CANCELLED immediately; RUNNING → `cancel_requested=true` (honoured at the next stage boundary). 409 `JOB_NOT_CANCELLABLE` for terminal jobs. |
| POST | `/jobs/{id}/retry` | FAILED or CANCELLED only (409 `JOB_NOT_RETRYABLE`); limited by `AG_JOB_MAX_MANUAL_RETRIES` (409 `RETRY_LIMIT_REACHED`). |

Job statuses: `QUEUED, RUNNING, COMPLETED, PARTIAL, FAILED, CANCELLED`.
Stages: `VALIDATE, EXTRACT, STRUCTURE, QUALIFY, PERSIST`.
Job error codes include the document-processing codes (`MALFORMED_DOCUMENT`,
`PASSWORD_PROTECTED`, `RESOURCE_LIMIT_EXCEEDED`, `PAGE_LIMIT_EXCEEDED`, `EXTRACTION_TIMEOUT`,
`EXTRACTION_SANDBOX_FAILURE`, `TEXT_ENCODING_UNDETECTED`, …), plus `NO_EXTRACTABLE_TEXT`,
`WORKER_LOST` and `INTERNAL_ERROR`.

### System
| Method | Path | Notes |
|--------|------|-------|
| GET | `/system/health` | Public. `{status: ok|degraded, components: {database, broker, storage}}`; 503 when degraded. No versions or configuration are exposed. |
| GET | `/system/capabilities` | Authenticated. A list of `{code, available, category, detail}`. |

## 3. Capability codes

`PDF_SUPPORTED`, `DOCX_SUPPORTED`, `TXT_SUPPORTED`, `RTF_SUPPORTED`, `PASTED_TEXT_SUPPORTED`,
`GREEK_TOKENIZATION_AVAILABLE`, `ENGLISH_TOKENIZATION_AVAILABLE`,
`LANGUAGE_IDENTIFICATION_AVAILABLE`, one of `OCR_AVAILABLE` / `OCR_UNAVAILABLE` /
`OCR_LANGUAGE_UNAVAILABLE` / `OCR_DISABLED` (detected at runtime), `AI_MODEL_UNAVAILABLE`,
`SIMILARITY_ENGINE_NOT_IMPLEMENTED`, `TRANSLATED_MATCHING_NOT_IMPLEMENTED`,
`INTEGRITY_INSPECTION_NOT_IMPLEMENTED` and `EXTERNAL_TRANSMISSION_DISABLED`.
For status-style codes, `available` states whether the named condition is in effect.
For example, `EXTERNAL_TRANSMISSION_DISABLED` with `available: true` means the safeguard is active.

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
