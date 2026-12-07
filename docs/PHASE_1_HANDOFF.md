# Phase 1 handoff

**Status: Phase 1 complete.** Every item of the completion gate (§8) was verified by executed
tests or runs. Phase 2 has **not** been started.

Date: 2026-12-07 · Branch: `claude/eloquent-ride-hp76as`

## 1. Implemented functionality

* **Accounts and access**: institutions, staff users (Argon2id), roles (institution admin,
  teacher), memberships, a platform-admin flag, server-side cookie sessions with idle and absolute
  expiry, logout, CSRF protection, login rate limiting, deactivation, password change, an admin CLI
  with no hard-coded credentials, and object-level authorization returning 404 outside scope.
* **Teaching structure**: classrooms (owner and co-teachers), pseudonymous students (HMAC external
  references), assignments, and submissions with attempt numbers.
* **Ingestion**: PDF, DOCX, TXT, RTF and pasted text. Streaming upload with a size limit; type
  detection from content; extension and MIME consistency checks; OOXML archive limits; detection of
  encrypted and legacy formats; Unicode-safe filenames; SHA-256; scoped duplicate detection; atomic
  read-only original storage behind a storage abstraction.
* **Extraction** in a resource-limited subprocess sandbox. PDF (layout, headings, bboxes, garbled
  and image-only detection, OCR), DOCX (headings, lists, tables, footnotes, hyperlinks, math, tracked
  changes, hidden/white-text signals, macros never executed), TXT (encoding detection incl.
  cp1253/ISO-8859-7), RTF (codepages, Unicode escapes, tables, footnotes) and an optional Tesseract
  OCR adapter.
* **Canonical representation**: layers A–E with exact original offsets (ARCHITECTURE.md §3).
* **Greek/English NLP**: normalization profiles with bidirectional offset mapping, tokenization,
  sentence segmentation, heuristic language identification (`el`, `en`, `el-Latn` Greeklish, `und`),
  and mixed-language and insufficient-text detection.
* **Qualifying-text policy** `qualifying-v1` (300–30,000 words, en/el, per-block exclusion reasons).
* **Durable background jobs**: Celery + Redis; DB-backed state machine
  (QUEUED/RUNNING/COMPLETED/PARTIAL/FAILED/CANCELLED); stage-based progress; leases and heartbeats;
  cancellation; automatic and manual retry; stale-worker recovery; idempotent persistence;
  dispatch after commit.
* **Engine contracts**: AI writing → `AI_MODEL_UNAVAILABLE`; similarity, translated matching and
  integrity → `*_NOT_IMPLEMENTED`. Requested runs are recorded with null results. **No scores exist.**
* **Privacy**: no document text in logs, no external transmission, complete deletion with a storage
  outbox, retention policies, and audit events without content.
* **REST API v1** with OpenAPI and structured errors (43 operations), plus health and capabilities.
* **Minimal web UI** (Next.js 16): login, document list, upload with real byte progress, paste,
  stage-based job progress, extracted-text preview, language/warnings/qualification panels, explicit
  engine statuses, deletion, and capability status.
* **Deployment**: Dockerfiles (backend with optional OCR, web standalone) and Docker Compose
  (Postgres with pgvector image, Valkey, migrate, api, worker, beat, web).

## 2. Repository structure

```
apps/
  api/ag_api/            FastAPI app (routers, upload streaming, schemas, presenters)
  worker/ag_worker/      Celery tasks and entry point
  web/                   Next.js + TypeScript + Tailwind UI, Vitest tests (package-lock.json)
packages/
  core/ag_core/          settings, models, db, security, authz, storage, audit, dispatch, queue, CLI,
                         services/{auth, accounts, teaching, documents, jobs, capabilities}
  shared/ag_contracts/   engine status + future result contracts
services/
  document_processing/ag_docproc/   sniffing, archive checks, extractors, OCR, sandbox, structure, qualifying
  language/ag_language/             normalization, tokenization, segmentation, language ID
  similarity/ ai_detection/ integrity/ reporting/   status-only boundaries for later phases
ml/{datasets,training,evaluation,inference,models}  empty, documented (ml/README.md)
migrations/              Alembic (revision 0001)
infrastructure/docker/   Dockerfiles
tests/{unit,integration,fixtures,e2e}
docs/                    this documentation, test-results/
pyproject.toml + uv.lock, docker-compose.yml, .env.example, CLAUDE.md, DEVELOPMENT_PROGRESS.md
```

## 3. APIs, schema and data contracts

* API: docs/API.md (all 43 operations; live OpenAPI at `/api/v1/openapi.json`).
* Database: docs/DATABASE.md (28 tables, planned tables for phases 2–4).
* Data contracts: `packages/shared/ag_contracts` (`EngineStatus`, `TextSpan`, `AiWritingResult`,
  `SimilarityResult`, …) and the extraction contract `ag_docproc.model.ExtractionResult`
  (blocks with `[start, end)` offsets into `raw_text`, page info, warnings, metadata).
  Invariant: `raw_text[b.start:b.end] == b.text`.

## 4. Installation

Local (CPU-only), see ENVIRONMENT.md §3:
```bash
uv sync
export AG_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/academicguard
export AG_SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
.venv/bin/academicguard migrate
.venv/bin/academicguard create-institution --name "My University" --slug my-uni
.venv/bin/academicguard create-admin --email admin@example.org --institution my-uni --platform-admin
.venv/bin/uvicorn ag_api.main:create_app --factory --port 8000
.venv/bin/celery -A ag_worker.main worker --loglevel INFO
.venv/bin/celery -A ag_worker.main beat --loglevel INFO
cd apps/web && npm ci && npm run dev
```
Docker: `cp .env.example .env` (fill in `POSTGRES_PASSWORD` and `AG_SECRET_KEY`), then `docker compose up --build`.

Tests:
```bash
createdb academicguard_test       # or set AG_TEST_DATABASE_URL; Redis on localhost for the Celery test
.venv/bin/pytest -q
cd apps/web && npm test && npm run typecheck
```

## 5. Actual test results (executed 2026-12-07)

Python: `.venv/bin/pytest -q -rA` → **132 passed, 0 failed, 0 skipped**, 1 warning (Starlette
deprecation of `httpx` in `TestClient`) in 41.9 s. Raw output: `docs/test-results/phase1-pytest.txt`.

| Suite | Tests | Result | Covers |
|-------|-------|--------|--------|
| unit/test_language | 27 | 27 passed | Greek/English tokenization, segmentation, normalization, polytonic text, offset mapping (many-to-one, one-to-many), Greeklish, mixed language |
| unit/test_docproc | 36 | 36 passed | PDF/DOCX/TXT/RTF extraction, Greek encodings, signatures, malformed, encrypted, ZIP bomb, sandbox memory limit, OCR unavailable **and real Greek OCR with Tesseract**, qualifying boundaries 299/300/30,000/30,001 |
| unit/test_config | 1 | passed | Server secret fails closed |
| integration/test_migrations | 3 | 3 passed | Upgrade, models equal migrations, downgrade/re-upgrade |
| integration/test_auth | 15 | 15 passed | Argon2id, login/logout, bad credentials, rate limiting, CSRF, expiry, deactivation, password change, no registration, CLI admin, audit |
| integration/test_authz | 10 | 10 passed | Cross-institution reads and writes (404), same-institution isolation, admin scopes, IDs |
| integration/test_documents_api | 23 | 23 passed | Each format end to end, Greek/mixed detection, byte-exact originals, Unicode filenames, paste, 415/413/empty, malformed/encrypted jobs, scanned PDF without OCR, duplicates, qualification, deletion, permissions, assignments, retention, no text in logs |
| integration/test_jobs | 16 | 16 passed | Queued state, cancel (queued/running), retry and limits, idempotency, leases, stale recovery, broker outage, engine contracts, capabilities, health, error format |
| integration/test_celery_worker | 1 | passed | Real Celery worker subprocess over Redis processes a PDF and a malformed file |

Web: `npx vitest run` → **14 passed** (2 files); `tsc --noEmit` clean; `next build` succeeded.
Raw output: `docs/test-results/phase1-vitest.txt`. Lint: `ruff check .` clean.

Additional executed checks (not automated):
* **Browser smoke test** (Playwright/Chromium) against local servers *and* the Docker Compose stack:
  bad login shows an error, then login, upload of a Greek/English PDF, processing to COMPLETED via the Celery
  worker (Compose), Greek text preview, four engines shown as unavailable, paste, delete and sign-out.
  All steps passed. The only console errors were the two expected 401s (pre-login session check and
  the deliberate bad password).
* **Docker**: backend and web images built; `docker compose up` ran all services healthy; the admin
  was created with the CLI inside a container; 0 occurrences of document text in the container logs.

## 6. Known limitations

* No AI-writing, similarity, translated-matching or integrity engine (by design for Phase 1).
* Language identification is a heuristic (el/en/Greeklish/und only); other languages are `und`.
* Sentence segmentation is rule-based; unusual abbreviations can split sentences.
* PDF reading order follows pdfminer's layout analysis; complex multi-column or rotated layouts may
  be ordered imperfectly. Tables in PDFs are extracted as text blocks, not cells.
* DOCX has no page numbers (no rendering), by design. Headers/footers, comments and SmartArt are
  not extracted; text boxes are not handled as separate blocks.
* RTF: embedded objects/pictures are skipped (with a warning); complex nested tables are flattened.
* Layer D (normalized text) is computed on demand, not persisted; no token table.
* The sandbox has no network or filesystem namespace isolation (SECURITY.md §5).
* The UI is minimal: no classroom/assignment management screens, and the language is English only.
* Duplicate detection is exact (SHA-256 of the file or pasted text), not near-duplicate.

## 7. Unresolved blockers (environmental)

| Blocker | Impact | Action needed |
|---------|--------|---------------|
| The 10 research references were blocked by the development environment's network policy | RESEARCH.md contains no verified claims | Read the pages with normal internet access and update RESEARCH.md |
| Debian package mirrors blocked inside `docker build` | The OCR (Tesseract) layer of the backend image was not built; the image was verified with `INSTALL_OCR=false` | Run `docker compose build` once on a normal machine |
| Docker Hub anonymous rate limit (429) | None after using `mirror.gcr.io` | None for normal use |

No test was skipped because of an environmental blocker.

## 8. Completion gate

| Gate item | Evidence |
|-----------|----------|
| Backend starts successfully | uvicorn (local) and the `api` container (healthy); `/api/v1/system/health` → ok |
| Database migrations execute successfully | `test_migrations` (3), `academicguard migrate`, `migrate` container exit 0 |
| Authentication functions | `test_auth` (15) + browser smoke test |
| Real files can be uploaded | `test_upload_each_format_end_to_end` (PDF, DOCX, TXT ×2, RTF) + browser smoke test |
| Greek and English text extraction functions | Format tests, `test_greek_pdf_language_and_mixed_detection`, real Greek OCR test |
| Background processing functions | `test_celery_worker` (real worker) + Compose run |
| Original document offsets are preserved | Every block and sentence offset checked against layer B in API tests; offset-mapping unit tests |
| Documents are persisted correctly | Byte-exact original download; reprocessing idempotency test |
| Unauthorized document access is rejected | `test_authz` (10) |
| Deletion functions | `test_document_deletion_removes_everything`, retention test, UI delete |
| Core automated tests pass | 132/132 Python, 14/14 web |

## 9. Requirements for Phase 2 (similarity), proposed

1. Read the research references (§7) and update RESEARCH.md before designing the matching behaviour.
2. Add `source_documents`, `source_fingerprints` and `similarity_matches` (DATABASE.md §4) via new
   Alembic migrations. Never edit `0001`.
3. Fingerprint from the `similarity` / `similarity_accent_folded` profiles and map every match
   back with `NormalizedText.to_original`. Persist the profile name and version with each fingerprint.
4. Institution-scoped repositories (`source_repositories`), with cross-institution matching only by
   explicit policy. Internet/publication matching requires the external-transmission opt-in and a
   privacy review.
5. Use block types to support exclusions (bibliography, quotes once detected, small matches) as
   **report-time filters** that never alter engine output.
6. Return the `SimilarityResult` contract; keep `SIMILARITY_ENGINE_NOT_IMPLEMENTED` until the engine
   is complete and tested; never emit a percentage from a partial engine.
7. Add a sandbox hardening task (namespaces/seccomp) and per-user API rate limits before any
   production pilot.
