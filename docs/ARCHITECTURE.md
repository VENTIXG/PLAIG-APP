# Architecture (Phase 1)

AcademicGuard is a self-hostable system for ingesting student documents and, in later phases,
analysing them for AI-writing indications, similarity and integrity issues in Greek and English.
Phase 1 provides the foundation: accounts and authorization, durable ingestion, sandboxed text
extraction, a canonical document representation with exact offsets, Greek/English language
processing, the qualifying-text policy, background jobs and a minimal web UI.
**No analysis engine exists yet.** The engines report `AI_MODEL_UNAVAILABLE` / `*_NOT_IMPLEMENTED`
and never produce a number.

This design was proposed independently for this project (see RESEARCH.md §4).

## 1. Components

```
 Browser ──► web (Next.js, :3000) ──/api/* rewrite──► api (FastAPI, :8000) ──► PostgreSQL
                                                         │  │                     ▲
                                                         │  └─► storage (local FS; │
                                                         │      object storage later)
                                                         ▼                         │
                                                 Redis/Valkey (job ids only)       │
                                                         │                         │
                                                         ▼                         │
                                            worker (Celery) ──► sandboxed extractor │
                                                 + beat (recovery, purge, retention)┘
```

| Unit | Path | Responsibility |
|------|------|----------------|
| Web | `apps/web` | Login, document list, upload (with real byte progress), paste, job progress, extracted-text preview, deletion, capability status. Talks only to its own origin; `/api/*` is proxied to the API. |
| API | `apps/api/ag_api` | Versioned REST API (`/api/v1`), OpenAPI, structured errors, cookie sessions with CSRF, streaming multipart upload. A thin adapter over `ag_core.services`. |
| Worker | `apps/worker/ag_worker` | Celery tasks: `ag.process_document`, `ag.recover_jobs`, `ag.purge_storage`, `ag.apply_retention`. A thin adapter over `ag_core.services`. |
| Core | `packages/core/ag_core` | Settings, DB models, security, authorization, storage abstraction, audit, job engine, ingestion, deletion/retention, CLI. |
| Contracts | `packages/shared/ag_contracts` | Engine status codes and the future result data contracts shared by all engines. |
| Document processing | `services/document_processing/ag_docproc` | Type sniffing and validation, archive inspection, PDF/DOCX/TXT/RTF extractors, OCR adapter, block classification, structure analysis, qualifying-text policy, process sandbox. No DB access. |
| Language | `services/language/ag_language` | Normalization profiles with offset mapping, tokenization, sentence segmentation and language identification for Greek/English. Pure Python, no models. |
| Similarity / AI detection / Integrity / Reporting | `services/*` | Similarity and integrity: Phase 2. AI detection (`ag_ai_detection`): Phase 3 engine — features, windows, model runtime, `analyze` (AI_DETECTION.md); runs only validated models. Reporting: Phase 4. |
| ML | `ml/` | Dataset manifests, data/training/evaluation pipeline, pre-registered criteria, reports, packaged artefacts (Phase 3, ml/README.md). |

Dependency rule: `services/*` depend on nothing in `apps/` or `ag_core`. `ag_core` depends on
`services/*`, and `apps/*` depend on `ag_core`. Document processing and language code can be
reused and tested without a database.

## 2. Ingestion and processing flow

1. **Receive** (`ag_api/upload.py`): the multipart body is streamed straight into a staging file
   while its SHA-256 is computed. The request fails with 413 as soon as the size limit is exceeded,
   and the partial file is deleted. The request may contain only one file part and a few small fields.
2. **Validate** (`ag_docproc/sniff.py`, `services/documents.ingest`): the type is detected from the
   file's *content* (signature and structure), never from its extension. The extension and declared
   MIME type must be consistent with the detected type. OOXML archives are inspected for path
   traversal, encryption, entry counts, sizes, compression ratios and macros (`archive.py`).
   Encrypted Office files and legacy `.doc` are rejected explicitly. Unicode filenames are kept after
   sanitization.
3. **Duplicate check**: the SHA-256 is compared only within the uploader's visible scope (same
   assignment, or the uploader's own documents). A duplicate returns 409 with the existing ID unless
   `allow_duplicate=true`. Duplicates are never revealed across users.
4. **Store** (`ag_core/storage.py`): the original is moved atomically to content-independent storage
   (`originals/xx/<uuid>`) as read-only. Layer A is never modified.
5. **Persist and queue**: `Document`, `DocumentVersion`, an optional `Submission` and an `AnalysisJob`
   (QUEUED, idempotency key `process:<version>:1`) are created in one transaction. The job is
   dispatched to Celery **after** the commit, so the broker never references uncommitted rows.
   If the broker is down, the job stays QUEUED and the recovery sweep dispatches it later.
6. **Process** (`services/jobs.run_processing_job`): the worker takes a lease (`lease_owner` and
   heartbeat) and runs five stages, recording each one:
   `VALIDATE` (stored original exists and its checksum matches) → `EXTRACT` (sandboxed subprocess) →
   `STRUCTURE` (language profile, per-block language, sentences) → `QUALIFY` (qualifying-text policy) →
   `PERSIST` (one transaction replacing all derived rows). Progress is the number of completed
   stages and is never estimated.
7. **Outcome**: COMPLETED, PARTIAL (e.g. image-only pages without OCR), or FAILED with a structured
   error code. Retryable errors (timeouts, sandbox failures) are re-queued while attempts remain.

## 3. Canonical document representation (layers A–E)

| Layer | What | Where | Mutability |
|-------|------|-------|-----------|
| **A** Original file | Uploaded bytes | Storage `originals/…`, `document_versions.sha256` | Never modified, read-only file |
| **B** Raw extracted text | Text exactly as extracted (CRLF, accents, case preserved; C0 control characters replaced 1:1 with U+FFFD so offsets stay valid) | `document_texts.raw_text` | Replaced only by reprocessing the same version |
| **C** Structured blocks | Typed blocks with `[start_offset, end_offset)` into layer B, page (PDF only), paragraph index, section path, bbox, extraction method and quality, language | `document_blocks` (+ `document_sentences`) | Derived |
| **D** Normalized text for matching | Profile `similarity` (NFKC, casefold, which also folds final sigma, whitespace collapse, format-character removal); `similarity_accent_folded` additionally strips diacritics. Both keep per-character maps back to layer B | Computed on demand by `ag_language.normalize()`; **not persisted in Phase 1** | Derived, deterministic, versioned profile |
| **E** Qualifying text for AI analysis | Per-block qualifying/excluded segments with reasons, under policy `qualifying-v1` | `qualifying_assessments`, `qualifying_segments` | Derived |

Invariants (enforced in code and tests):
* For every block: `raw_text[start:end] == block.text`. `TextAssembler` builds layer B and the block
  offsets together, and `analyze_blocks` raises an error if they disagree.
* Every normalized span maps back to an exact original span (`NormalizedText.to_original`).
  This covers many-to-one (whitespace runs, CRLF, combining sequences) and one-to-many
  (e.g. the ligature `ﬁ` → `fi` under NFKC) mappings.
* DOCX blocks have `page_number = null`. Page numbers do not exist without rendering, so DOCX uses
  paragraph indices and the heading `section_path` instead.

Block types: `heading, paragraph, list_item, table_cell, caption, footnote, bibliography_entry,
code_block, math, unknown`.

## 4. Extraction

| Format | Library / method | Notes |
|--------|------------------|-------|
| PDF | pdfminer.six (layout analysis, `boxes_flow=0.5`); pypdfium2 for preflight (password and page count) and page rendering for OCR | Headings by relative font size or bold; page-number artifacts flagged; garbled text layers (`(cid:N)`, U+FFFD, PUA > 5%) flagged; image-only pages use OCR when available, otherwise get an `OCR_UNAVAILABLE` warning, a `PARTIAL` status and **no text claimed**. Bounding boxes are in PDF points with a bottom-left origin. |
| DOCX | python-docx plus a direct ordered XML walk | Paragraphs, headings (style and outline level), lists, tables per cell (including nested), hyperlinks with URL, footnotes/endnotes, OMML math text, formatting ratios. Tracked deletions are excluded and recorded; hidden and white text are recorded as signals. Macros are detected and **never executed**. |
| TXT / paste | BOM detection, strict UTF-8, then charset detection limited to cp1253/ISO-8859-7/cp1252/… | `ENCODING_GUESSED` warning when the encoding had to be guessed. |
| RTF | Own tokenizer | `\ansicpg`, `\fcharsetN` (161 → cp1253), `\uN` / `\ucN`, tables, footnotes; embedded objects are skipped with a warning; nesting is limited. |
| OCR | Tesseract adapter (`ell+eng`) | Optional. The status is reported as `OCR_AVAILABLE` / `OCR_UNAVAILABLE` / `OCR_LANGUAGE_UNAVAILABLE` / `OCR_DISABLED`. |

Extractors are registered in a registry (`register_extractor`), so a new format is one class
implementing `Extractor.extract(path, options) -> ExtractionResult`.

**Sandbox** (`ag_docproc/sandbox.py`): every extraction runs in a separate `python -I` process with
`RLIMIT_AS` (memory), `RLIMIT_CPU`, `RLIMIT_FSIZE` and `RLIMIT_CORE=0`, its own process group, a
wall-clock timeout that kills the whole group, a minimal environment and a private working
directory. A parser crash, memory exhaustion or a timeout becomes a structured error and cannot
take down the worker. Limitation: there is **no network or filesystem namespace isolation** (see
SECURITY.md).

## 5. Language processing

* **Normalization** (`normalization.py`): grapheme-cluster based. Profiles: `original_display`,
  `ai_inference`, `similarity` and `similarity_accent_folded`. Accents are stripped before *and*
  after casefolding, so polytonic Greek (e.g. ypogegrammeni) folds correctly.
* **Tokenization**: Unicode word regex supporting Greek and Latin letters with combining marks,
  internal apostrophes and hyphens, and decimal numbers (`3,14` / `3.14`).
* **Sentence segmentation**: rule-based with abbreviation lists for both languages. The Greek
  question mark (`;` after a Greek word, and U+037E) ends a sentence; the ano teleia (`·`) does not.
  Initials and decimals are handled, and blank lines are hard breaks.
* **Language identification**: script ratios plus function-word evidence. Labels: `el`, `en`,
  `el-Latn` (Greeklish, never treated as Greek), `und`. The confidence is a **heuristic**, is not a
  probability, and is stored separately from any future AI-writing confidence.
  Documents and blocks are flagged as mixed-language or insufficient-text.

## 6. Qualifying text policy (`qualifying-v1`)

An application policy, not a model. A document is `QUALIFIES` for future AI-writing analysis when it
has 300–30,000 qualifying words in a supported language (`en`, `el`) and acceptable extraction
quality. Blocks are excluded with an explicit reason: `bibliography`, `source_code`,
`mathematical_content`, `heading`, `caption`, `fragmented_list`, `non_prose_table_content`,
`footnote`, `extraction_artifact`, `low_ocr_confidence`, `short_fragment`, `greeklish_not_supported`
or `unsupported_language`. Tables are judged per cell, so prose cells still qualify.
Other statuses: `INSUFFICIENT_QUALIFYING_TEXT`, `EXCEEDS_MAXIMUM_LENGTH`, `UNSUPPORTED_LANGUAGE`,
`POOR_EXTRACTION_QUALITY`. Similarity analysis will **not** use this policy.

## 7. Jobs

* The database is the source of truth. Celery messages carry only a job ID. `acks_late` and
  `reject_on_worker_lost` cause redelivery after a crash.
* Lease: `lease_owner` + `heartbeat_at`. A second worker gets `BUSY` while the lease is fresh.
* Cancellation: QUEUED jobs are cancelled immediately; RUNNING jobs set `cancel_requested`, which is
  checked at every stage boundary.
* Retry: automatic retries for retryable errors up to `max_attempts`; manual retry of
  FAILED/CANCELLED jobs up to `job_max_manual_retries`. Attempt numbers are cumulative, so the stage
  history of every attempt is kept.
* Recovery (beat, every 60 s, and at worker start): RUNNING jobs with a stale heartbeat are
  re-queued (`WORKER_LOST`) or failed when their attempts are exhausted. QUEUED jobs that were never
  dispatched are re-dispatched.
* Idempotency: unique `idempotency_key`; PERSIST deletes and re-inserts derived rows in one
  transaction, so re-running never duplicates rows.
* Dispatch modes: `celery` (production), `inline` (development and tests) and `none` (tests).

## 8. Engine contract

`ag_contracts.EngineStatus(engine, code, status, available, reason, …)`. While unavailable:
* `GET /documents/{id}/analyses` lists the engines with their codes and reasons.
* `POST /documents/{id}/analyses` records an `analysis_runs` row with status `MODEL_UNAVAILABLE` or
  `NOT_IMPLEMENTED` and `result_summary = null`.
* An AI-writing model can only become available through a `model_registry_entries` row with
  status `validated`, evaluation evidence and a runtime. Phase 1 has neither.

## 9. Key decisions

| Decision | Rationale |
|----------|-----------|
| pdfminer.six + pypdfium2 instead of PyMuPDF | PyMuPDF is AGPL-3.0 (or commercial), which would impose AGPL obligations on a network service. pdfminer.six (MIT) gives layout and font information; pypdfium2 (Apache-2.0/BSD-3) gives robust preflight and rendering. |
| Own RTF parser | Existing RTF-to-text libraries lose offsets and Greek codepage handling. A small tokenizer handles `\ansicpg`/`\fcharset`/`\u` correctly and is fully tested. |
| Own language ID heuristic | Only `el`/`en`/Greeklish need distinguishing. A transparent, dependency-free heuristic avoids downloading models and is honest about its confidence. |
| Synchronous SQLAlchemy 2 + psycopg 3 | Simple transactions and row locking (`FOR UPDATE SKIP LOCKED`). The API runs blocking work in a threadpool. |
| Server-side sessions (opaque token cookie) instead of JWT | Immediate revocation on logout, deactivation and password change. |
| Celery + Redis-protocol broker | Mature, durable with `acks_late`. The DB-backed job state makes broker loss recoverable. Compose uses Valkey (BSD-3) because Redis ≥ 7.4 is not BSD-licensed. |
| 404 for out-of-scope objects | Prevents probing identifiers across institutions (IDOR). |
| uv workspace with a single lockfile; npm lockfile for the web app | Reproducible installs. |

## 10. Licensing of runtime dependencies

Taken from installed package metadata (2026-12-07). The complete Phase 5 inventory, with the items that need
legal review, is docs/DEPENDENCIES.md.

| Package | Version | License |
|---------|---------|---------|
| fastapi / starlette / uvicorn | 0.165.2 / 1.10.0 / 0.55.0 | MIT / BSD-3 / BSD-3 |
| pydantic / pydantic-settings | 2.14.4 / 2.16.4 | MIT |
| SQLAlchemy / Alembic | 2.1.10 / 1.20.1 | MIT |
| psycopg (+ binary) | 3.3.9 | **LGPL-3.0** (used unmodified as a dynamically loaded library) |
| celery / kombu | 5.7.0 | BSD-3 |
| redis (client) | 8.2.0 | MIT |
| argon2-cffi | 25.1.0 | MIT |
| pdfminer.six | 20260107 | MIT |
| pypdfium2 (bundles PDFium) | 5.15.2 | BSD-3 / Apache-2.0, plus licenses of the bundled PDFium dependencies |
| python-docx / lxml | 1.2.0 / 6.2.1 | MIT / BSD-3 |
| regex | 2026.12.6 | Apache-2.0 AND CNRI-Python |
| charset-normalizer | 3.5.3 | MIT |
| Pillow | 13.0.0 | MIT-CMU (HPND) |
| typer / python-multipart | 0.29.3 / 0.0.34 | MIT / Apache-2.0 |
| Tesseract OCR (optional, system package) | 5.x | Apache-2.0 |
| PostgreSQL / pgvector image | 16 | PostgreSQL License / PostgreSQL License |
| Valkey (broker in Compose) | 8 | BSD-3 |
| next / react / react-dom | 16.5.1 / 19.3.1 | MIT |
| tailwindcss / vitest / typescript (build and dev) | 4.3.5 / 5.1.2 / 6.0.3 | MIT / MIT / Apache-2.0 |
| reportlab (tests only) | 5.1.3 | BSD |

No AGPL/GPL component is linked. A legal review of the final distribution is still required
(PRIVACY.md §6).

## 11. Phase 5 additions

| Component | Where | Purpose |
|---|---|---|
| Per-user rate limiter | `packages/core/ag_core/ratelimit.py`, called from `ag_api.deps.current_principal` | Fixed one-minute windows in Redis per user for writes, search and exports; fails open if Redis is down |
| Readiness and operations | `ag_core/services/operations.py`; `GET /ready`; `GET /api/v1/system/operations`; admin page "System health → Operations" | Readiness of database, schema revision, broker, storage; queue depth, workers, stalled jobs, 24 h metrics. Counts only |
| Model release gate | `ag_core/services/ai_writing.py` (`CRITERIA_GATES`, `is_test_fixture`, `fixtures_allowed`) | Validation from measured values; fixtures blocked in production |
| Institutional profile | `docker-compose.institutional.yml`, `infrastructure/caddy/Caddyfile` | TLS reverse proxy, restart policies, log rotation, resource limits |
| Backup / restore | `scripts/backup.sh`, `scripts/restore.sh` | Consistent (`--quiesce`) backups without secrets; verified restore |
| Acceptance and benchmark harnesses | `scripts/acceptance_test.py`, `scripts/benchmark.sh`, `scripts/benchmark_performance.py` | Reproducible end-to-end checks and measurements against a running stack |
| Build behind TLS proxies | `infrastructure/docker/*.Dockerfile` | Optional BuildKit secret `extra_ca`, never stored in the image |
