# Security

This document describes the controls implemented in Phases 1 and 2 (Phase 2: §6), how each is tested, and the known gaps.
"Tested" means a test in `tests/` exercises the behaviour and passed in the run recorded in
PHASE_1_HANDOFF.md.

## 1. Authentication

| Control | Implementation | Tested |
|---------|----------------|--------|
| Password hashing | Argon2id (`argon2-cffi`): time cost 3, 64 MiB memory, parallelism 4 (configurable). Hashes are upgraded on login when the parameters change. | ✔ `test_account_creation_hashes_with_argon2id` |
| Password policy | Minimum 12 characters (`WEAK_PASSWORD`) | ✔ |
| Sessions | 256-bit random opaque token in an `HttpOnly` cookie; only its SHA-256 is stored. 60 min idle and 12 h absolute expiry. Revoked server-side on logout, on deactivation, and (for other sessions) on password change. | ✔ logout replay, expiry, deactivation, password change |
| Cookies | `Secure` (default on), `SameSite=Lax`, `Path=/` | ✔ cookie attributes |
| CSRF | Synchronizer token: a random token whose hash is stored with the session, sent by the client in `X-CSRF-Token` and compared in constant time. Required on every non-safe method. | ✔ missing and forged token → 403 |
| Login rate limiting | Database-backed: 5 failures per account and 30 per IP in 15 min → 429, even with the correct password. Email and IP are stored as HMACs. | ✔ |
| Account enumeration | Unknown users take the same Argon2 verification path (dummy hash) and get the same error. | ✔ identical 401 |
| No public registration | No registration endpoint exists. Accounts are created by an institution admin (API) or via the CLI. | ✔ register/signup URLs → 404/405 |
| Admin bootstrap | `academicguard create-admin` prompts for the password or reads it from stdin. No default or hard-coded credentials exist anywhere. | ✔ CLI test |
| Server secret | `AG_SECRET_KEY` (used for HMACs of student references, emails and IPs) is required in every environment except `test`, and must be ≥ 32 characters in production. The API and worker refuse to start without it, so there is no shared default secret. | ✔ `test_server_secret_fails_closed` |

## 2. Authorization

* Every object lookup goes through `ag_core/authz.py` (`get_document`, `get_classroom`, `get_job`,
  `get_student`, `get_assignment`), which filters by the principal's **active** memberships.
* Teachers see classrooms they are members of and documents they own or that belong to those
  classrooms. Institution admins see everything in their own institution only. Platform admins manage
  institutions but have **no implicit access to documents**.
* Out-of-scope objects return 404 (IDOR-resistant). Deletion is limited to the owner, an institution
  admin or the classroom owner.
* Tested (`tests/integration/test_authz.py`, 10 tests): reads and writes across institutions for
  17 object endpoints, cross-institution member management, a same-institution teacher without
  classroom access, admin scope, platform admin without document access, random IDs, and loss of
  access when a membership is suspended.

## 3. Upload and document handling

| Threat | Control | Tested |
|--------|---------|--------|
| Oversized uploads / disk exhaustion | Streaming parser with a byte limit (default 100 MB); `Content-Length` pre-check; partial staging files deleted | ✔ 413 and staging directory empty afterwards |
| Spoofed extensions / MIME | Type is detected from the content; extension and declared MIME must agree | ✔ `EXTENSION_MISMATCH`, `UNSUPPORTED_FORMAT`, `MIME_MISMATCH` |
| Path traversal in filenames | `sanitize_filename` (basename, Unicode NFC, control characters removed, length limit); storage keys never derive from user input | ✔ `../../x.txt` → `x.txt` |
| ZIP bombs / malicious OOXML | Entry count, total and per-entry uncompressed size, compression ratio, path traversal, encrypted entries and `testzip` checks before parsing | ✔ zip-bomb fixture |
| XML attacks (XXE, billion laughs) | lxml parser with `resolve_entities=False`, `no_network=True` and `huge_tree=False` for parts parsed directly | Unit-tested indirectly through DOCX extraction |
| Macros / embedded scripts | Detected (`vbaProject.bin`) and recorded as a warning; **never executed**. Embedded objects in RTF are skipped. No document content is ever interpreted as an instruction. | ✔ |
| Encrypted documents | Detected (PDF via PDFium, OOXML via the CFB `EncryptedPackage`) → `PASSWORD_PROTECTED` | ✔ |
| Parser exploits / resource exhaustion | Extraction runs in a **separate process** with `RLIMIT_AS`, `RLIMIT_CPU`, `RLIMIT_FSIZE`, `RLIMIT_CORE=0`, a wall-clock timeout with process-group kill, a minimal environment, `python -I`, and page and character limits | ✔ memory-limit test, malformed and truncated files |
| Tampering with stored originals | Files are read-only, stored under opaque keys, and the SHA-256 is re-verified before processing | ✔ missing-original test |
| Download content sniffing | `Content-Disposition: attachment`, `nosniff`, CSP `default-src 'none'` | ✔ headers checked |

## 4. Logging and audit

* Access logs record method, path template, status, duration and request ID, but **no bodies, no
  query strings with text, and no document content**. A test captures all log records during a paste
  and asserts the text does not appear. A Docker Compose run was also checked: 0 occurrences of
  document text in 196 log lines.
* Parser libraries (pdfminer, PIL, docx) log at ERROR level only, to avoid echoing content.
* `audit_events` records security-relevant actions (login success/failure, user and membership
  changes, document create/view-text/download/delete, job cancel/retry, analysis requests). The
  audit writer rejects detail keys that could hold content or secrets.

## 5. Known gaps and risks (open)

| Gap | Risk | Recommended mitigation (later phase / deployment) |
|-----|------|----------------------------------------------------|
| The sandbox has **no network or filesystem namespace isolation** | A parser RCE could read files readable by the worker user or open network connections | Run workers in a container with no network access to anything except Postgres/Redis, a read-only root filesystem and seccomp; or wrap extraction in `bubblewrap`/`nsjail` |
| No antivirus scanning | Malware is stored (never executed or served inline) | Optional ClamAV stage before EXTRACT |
| Rate limiting covers login only | API abuse by authenticated users | Per-user rate limits at the reverse proxy or in middleware |
| No MFA / SSO | Password-only accounts | SAML/OIDC for institutions (later phase) |
| Session tokens are bearer cookies | Theft via a compromised browser | Short idle timeout (60 min) is in place; consider binding sessions to a device |
| Celery broker without authentication in Compose | The broker is reachable from containers on the same network | It is not published to the host; use Redis/Valkey ACLs and TLS in production |
| No TLS in the Compose stack | Cookies are `Secure`, so plain HTTP only works on localhost | Terminate TLS at a reverse proxy |
| Dependency vulnerabilities | Supply chain | Lockfiles are pinned; add `pip-audit` / `npm audit` to CI |
| The OCR (Tesseract) layer of the Docker image was not built in the development sandbox | Unverified packaging of that layer | Build once on a machine with Debian mirror access (see ENVIRONMENT.md) |

## 6. Phase 2: similarity, sources and providers

### 6.1 Authorization of repositories, sources and runs

**Object lookups.** All lookups go through `ag_core/authz.py`: `get_repository`, `get_source`,
`repository_scope`, `matchable_repository_ids` and `can_view_passages`. Similarity runs are scoped through the
document they belong to. Anything out of scope returns **404**.

**Which repositories a principal can reach.** `repository_scope` returns:
* repositories of the principal's active institutions where the principal is an admin;
* institution-scoped repositories;
* classroom-scoped repositories of the principal's classrooms;
* repositories the principal owns;
* repositories with an explicit grant.

**Management.** Changing a repository requires the institution admin, the owner, or the owning teacher of a
classroom repository. Otherwise the request fails with 403 (the repository itself is visible).

**Matching scope.** Matching uses only active repositories of the document's own institution that the
*requesting* user may use. A run never reads another institution's index; the SQL lookup filters by
repository id. The run's `scope` records exactly which repositories and versions were used.

**Passage redaction.** For `match_only` repositories, a user without a `view` grant gets the match offsets on
their own document and the source metadata. The source passage and source offsets are replaced with
`redacted: true`. `/sources/{id}/text` returns 403 for such users.

**Document-to-document comparison.** Only documents the requester can already see can be compared.

**Tests.**
* `test_no_cross_institution_leakage_and_idor` runs reads and writes across institutions on every new object
  endpoint: repositories, permissions, sources, source text, runs, matches, revisions, assignment filters,
  batch, citations and integrity. It also checks that institution B's run never contains A's evidence.
* `test_owner_scope_grants_and_passage_redaction` covers owner scope, explicit grants and redaction.
* The benchmark repeats the cross-institution check on 20 runs (19 for institution A, 1 for B) and finds 0 leaks (SIMILARITY_EVALUATION.md §9).

### 6.2 Outbound requests (SSRF)

URL ingestion is **off by default** (`AG_SOURCE_URL_INGESTION_ENABLED=false`). When it is enabled,
`ag_similarity.safe_fetch` applies the following controls (details in SOURCE_PROVIDERS.md §3.2).

**Controls**
* http/https only, no URL credentials, ports 80/443 only.
* The host is resolved once, and every address must be public. The connection is pinned to the vetted
  address, which defeats DNS rebinding.
* Redirects are followed manually and validated again on every hop (at most 3).
* Streaming size cap, connect/read timeout and a content-type allow-list.
* No cookies, no authentication; 401/402/403 → `ACCESS_RESTRICTED`.
* Fetched HTML is parsed with lxml (`no_network`), and active content is dropped. Page text is treated as data
  only.

**Tested in `tests/unit/test_integrity_and_providers.py`**
* the public-address policy, with a parameterised list of private, reserved, mapped and documentation
  addresses;
* URL validation;
* a redirect from a public URL to a private address being refused;
* the redirect limit;
* oversized, paywalled and wrong-type responses;
* removal of scripts, templates and hidden content.

The tests use a local HTTP server, with the address policy substituted so the test server counts as
"public".

**Academic providers.** Provider adapters call fixed https endpoints of OpenAlex and Crossref only. They take
only an operator query, apply size, time and retry limits, and are disabled unless `AG_ACADEMIC_PROVIDERS`
lists them.

### 6.3 Untrusted content in sources

Sources go through the same validation and sandboxed extraction as submissions. Matching operates on
tokens and never interprets text. Integrity inspection reports invisible characters, bidi controls,
confusables and hidden/white/tiny text as **review indicators** (`severity` `info`/`review`). It never acts on
them.

### 6.4 Phase 2 gaps (open)

| Gap | Risk | Mitigation |
|-----|------|------------|
| URL fetcher connects directly; no egress proxy support | In proxied deployments URL ingestion fails (it does not bypass the proxy) | Add proxy support with the same address checks at the proxy |
| Reading source text (`/sources/{id}/text`) is not audited | Lower accountability for access to `full` repositories | Add a `source.view_text` audit event |
| No per-user rate limit on similarity runs or search | Resource exhaustion by an authenticated user | Rate limits (Phase 5) |
| Candidate caps (200 candidates, df ≤ 100, 500 comparison documents) are global settings | Large repositories may produce partial coverage, which is recorded in `stats` | Tune per installation after measurement |

Report security issues privately to the project maintainers, not in public issues.
