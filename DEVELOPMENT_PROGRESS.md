# Development progress

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Architecture, backend, core infrastructure, minimal frontend | **Complete** (2026-12-07). See docs/PHASE_1_HANDOFF.md |
| 2 | Advanced plagiarism and document similarity engine | **Complete** (2026-12-10). See docs/PHASE_2_HANDOFF.md |
| 3 | AI-writing detection: datasets, models, evaluation | **Complete as an engine; no model validated** (2026-12-10). See docs/PHASE_3_HANDOFF.md |
| 4 | Teacher dashboards and interactive reports (proposed) | Not started. A Phase 4 prompt was received before Phase 1 existed; it was set aside because its backend prerequisites did not exist |
| 5 | Hardening and deployment (proposed) | Not started |

## Phase 1 checklist

- [x] Environment inspection (docs/ENVIRONMENT.md)
- [x] Research record; references inaccessible, limitation recorded (docs/RESEARCH.md)
- [x] Monorepo structure, uv and npm lockfiles
- [x] PostgreSQL schema (28 tables) via Alembic `0001`
- [x] Auth: Argon2id, sessions, CSRF, rate limiting, deactivation, admin CLI
- [x] Object-level authorization with IDOR tests
- [x] Ingestion: PDF/DOCX/TXT/RTF/paste, validation, limits, duplicates, storage abstraction
- [x] Sandboxed extraction, optional OCR
- [x] Canonical layers A–E with offset preservation
- [x] Greek/English NLP and normalization with offset mapping
- [x] Qualifying-text policy
- [x] Durable Celery jobs: cancel, retry, recovery, idempotency
- [x] REST API v1 and OpenAPI, capabilities, health
- [x] Privacy: no text in logs, deletion, retention, audit
- [x] Minimal web UI
- [x] Docker Compose and images (OCR layer not built in the sandbox; see handoff §7)
- [x] Tests: 132 Python + 14 web, all passing (executed)
- [x] Documentation set

## Phase 2 checklist

- [x] Research update, with the access status of every reference (docs/RESEARCH.md §5)
- [x] Pure algorithms in `services/similarity` (no `ag_core` import):
  - [x] simtok-1 tokens with layer-B offsets
  - [x] BLAKE2b token ids
  - [x] Rabin–Karp mod 2^61−1
  - [x] robust winnowing
  - [x] verified exact matching
  - [x] Smith–Waterman
  - [x] MinHash/LSH
  - [x] interval union
  - [x] citations/quotations (cite-1)
  - [x] scoring (score-1)
  - [x] SSRF-safe fetcher
  - [x] provider adapters
- [x] Integrity inspector (`services/integrity`, Unicode confusables 18.0.0)
- [x] Migration `0002`: 15 new tables, 43 in total; `alembic check` clean
- [x] Repositories:
  - [x] six types
  - [x] institution/classroom/owner scopes
  - [x] match/view grants
  - [x] passage redaction
  - [x] retention
- [x] Source ingestion:
  - [x] upload
  - [x] batch CLI
  - [x] URL (off by default)
  - [x] explicit submission indexing with an authorization basis
  - [x] metadata-only provider import (off by default)
  - [x] duplicates
  - [x] incremental indexing and reindex
- [x] 16-stage SIMILARITY_ANALYSIS job, with partial coverage recorded and the optional stages reported unavailable
- [x] Comparisons against repositories and against documents; never against the document's own source record; previous-draft exclusion; assignment batch runs
- [x] Union-of-words score with reversible filters (numerator/denominator documented) and report revisions
- [x] Attribution with primary and alternate sources; groups 1–5
- [x] Full-text source search (PostgreSQL `tsvector`)
- [x] Deletion propagation and stale-run marking
- [x] REST API: 24 new paths (57 in total), with object-level authorization and IDOR tests
- [x] Benchmark with ground truth by construction; measured results in docs/SIMILARITY_EVALUATION.md
- [x] Tests: 285 Python (153 new) and 14 web, all passing (executed 2026-12-10)
- [x] Documentation:
  - [x] new: SIMILARITY_ENGINE, FINGERPRINTING, SOURCE_PROVIDERS, SCORING_POLICY, SIMILARITY_EVALUATION, CITATION_RECOGNITION, PHASE_2_HANDOFF
  - [x] updated: API, DATABASE, FEATURE_PARITY, RESEARCH, SECURITY, PRIVACY
- [ ] Semantic and translated matching: **unavailable** (no validated local model)
- [ ] Internet search: **not implemented**
- [ ] CORE, Europe PMC, arXiv, DOAJ: **blocked**

## Open items carried forward

- Verify the research references with normal internet access (RESEARCH.md §1). The Turnitin guides still
  returned 403 in Phase 2 (RESEARCH.md §5).
- Legal review of US 6,757,675 and CA2810041C before Phase 4 report highlighting (RESEARCH.md §5).
- Audit event for reading source text; per-user rate limits on similarity runs and search (SECURITY.md §6.4).
- Build the backend image with `INSTALL_OCR=true` on an unrestricted machine.
- Sandbox namespace isolation; per-user API rate limits; dependency audit in CI; CI pipeline itself.
- Choose a project license.
