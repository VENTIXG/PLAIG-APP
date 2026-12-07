# Development progress

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Architecture, backend, core infrastructure, minimal frontend | **Complete** (2026-12-07). See docs/PHASE_1_HANDOFF.md |
| 2 | Similarity and cross-document matching (proposed) | Not started |
| 3 | AI-writing detection: datasets, models, evaluation (proposed) | Not started |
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

## Open items carried forward

- Verify the research references with normal internet access (RESEARCH.md §1).
- Build the backend image with `INSTALL_OCR=true` on an unrestricted machine.
- Sandbox namespace isolation; per-user API rate limits; dependency audit in CI; CI pipeline itself.
- Choose a project license.
