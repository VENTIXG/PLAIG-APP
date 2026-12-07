# Security

This document describes the controls implemented in Phase 1, how each is tested, and the known gaps.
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

Report security issues privately to the project maintainers, not in public issues.
