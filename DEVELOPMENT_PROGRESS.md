# Development progress

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Architecture, backend, core infrastructure, minimal frontend | **Complete** (2026-12-07). See docs/PHASE_1_HANDOFF.md |
| 2 | Advanced plagiarism and document similarity engine | **Complete** (2026-12-10). See docs/PHASE_2_HANDOFF.md |
| 3 | AI-writing detection: datasets, models, evaluation | **Complete as an engine; no model validated** (2026-12-10). See docs/PHASE_3_HANDOFF.md |
| 4 | Premium frontend and academic reporting platform | **Complete** (2026-12-10). See docs/PHASE_4_HANDOFF.md. AI writing still shows "no validated model" |
| 5 | Final integration, scientific validation, security and production QA | **Complete** (2026-12-10). See docs/PHASE_5_HANDOFF.md and docs/FINAL_AUDIT.md. No AI-writing model validated |
| 0.9.0 | Production readiness: audit and fixes, installable web app, CI/CD and releases, deployment documentation | **Complete in the repository** (2026-12-11). See docs/FINAL_PROJECT_STATUS.md. Not deployed; no release published yet |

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

## Phase 4 checklist

- [x] Migration `0004` (teacher reviews, preferences); `alembic check` clean; downgrade/upgrade round trip
- [x] Backend: overview counts, private reviews, preferences, PDF/CSV/JSON exports (Greek fonts), bulk
      exports, administration views, low-range AI suppression; API.md, DATABASE.md, PRIVACY.md updated
- [x] Web application (Next.js 16, typed client from OpenAPI): route protection, error boundaries,
      accessible dialogs, toasts only for real actions, loading/empty/error states, permission-based navigation
- [x] Overview, five-step wizard, batch analysis, history, report tabs, document viewer
- [x] Similarity report: server-side exclusions with revision history, restore and reset; translated
      similarity shown as unavailable
- [x] AI report never shows a figure for an unavailable result; model cards from stored evidence only
- [x] Integrity, classrooms, repositories, comparison, private teacher review (no automatic consequences)
- [x] English/Greek interface with key parity; settings; accessibility practices (no conformance claim)
- [x] Defects found by E2E and fixed: session revocation on membership suspension; search 500 with no
      repository; batch file selection; repository scope options; tab hash navigation; excluded sources
      hidden after exclusion
- [x] Tests (executed 2026-12-10): 341 Python, 40 web unit, 27 Playwright E2E against the real stack
- [x] UI audit screenshots (docs/ui-audit, UI_AUDIT.md)
- [x] Documentation: FRONTEND, DESIGN_SYSTEM, TEACHER_WORKFLOW, REPORTING, ACCESSIBILITY, UI_AUDIT,
      PHASE_4_HANDOFF; DESIGN.md; FEATURE_PARITY updated
- [ ] Validated AI-writing model: **none** (Phase 3 result unchanged)
- [ ] Automated accessibility scan (axe) and specialist audit: **not done**

## Open items carried forward

- Verify the research references with normal internet access (RESEARCH.md §1). The Turnitin guides still
  returned 403 in Phase 2 (RESEARCH.md §5).
- Legal review of US 6,757,675 and CA2810041C (RESEARCH.md §5): still outstanding. Phase 4 report highlighting
  is an independent design and needs this review before any release.
- Audit event for reading source text; per-user rate limits on similarity runs and search (SECURITY.md §6.4).
- Build the backend image with `INSTALL_OCR=true` on an unrestricted machine.
- Sandbox namespace isolation; per-user API rate limits; dependency audit in CI; CI pipeline itself.
- Choose a project license.
- Server-side "analyse after processing" so analyses do not depend on an open browser page (Phase 4 handoff §5).
- PDF page rendering with highlight overlay; tagged PDF exports; automated accessibility checks in CI.

## Phase 5 checklist

- [x] Capability inventory with classifications (docs/FINAL_AUDIT.md)
- [x] Clean Docker installation from the final files; institutional profile with TLS
- [x] Full regression: 393 pytest, 43 vitest, typecheck, ruff, migration round trip, 33 E2E (executed)
- [x] Independent validation: document processing (8), similarity English/Greek (18)
- [x] Providers validated live (OpenAlex, Crossref); others blocked and documented
- [x] Model audit and release enforcement (8 tests); model and dataset cards
- [x] Security review (OWASP-informed), rate limits, CSP, open-redirect fix, dependency and licence audit
- [x] Tenant-isolation sweep (68 operations)
- [x] Privacy, retention and backup review; backup/restore scripts with a verified restore
- [x] Performance benchmarks and the quadratic-segmentation fix; query plans
- [x] Reliability: revision race fixed; failure-recovery tests
- [x] Observability: `/ready`, operations endpoint and panel
- [x] Frontend audit incl. tablet; 24-step acceptance test on the final images (all PASS)
- [x] Documentation set and final readiness per subsystem

## Version 0.9.0 checklist

- [x] Baseline on the unchanged tree; full audit (docs/FULL_CODEBASE_AUDIT.md)
- [x] Eleven findings: ten fixed with tests, B11 documented with a verified recovery (docs/BUGS_AND_FIXES.md)
- [x] Security review (docs/SECURITY_AUDIT.md); dependency audits clean
- [x] Installable web app: manifest, icons, service worker without private data, offline and update notices
- [x] Password recovery by administrator-issued links; start-up validation of production settings
- [x] GitHub automation: CI (5 jobs), release workflow, Dependabot, release tooling, CHANGELOG
- [x] Regression: 412 pytest, 54 vitest, 46 E2E, axe-core with 0 violations (executed)
- [x] Docker: clean installation and acceptance test, institutional profile, upgrade from Phase 5 with data, deployment
      from registry images (executed in the sandbox)
- [x] Deliverables: FULL_CODEBASE_AUDIT, BUGS_AND_FIXES, SECURITY_AUDIT, TEST_RESULTS, CROSS_PLATFORM_INSTALLATION,
      GITHUB_RELEASE_GUIDE, PRODUCTION_DEPLOYMENT, FINAL_PROJECT_STATUS
- [x] CI on GitHub: all five jobs pass, including OCR inside the image and the secret scan (docs/FINAL_PROJECT_STATUS.md §8)
- [ ] Owner steps: licence, repository settings, first release tag, deployment (docs/FINAL_PROJECT_STATUS.md §7)
- [ ] Validated AI-writing model: **none**; Firefox, Safari and real-device testing: **not done**
