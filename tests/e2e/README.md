# End-to-end tests

Automated in Phase 4. The Playwright specs live in `apps/web/e2e/`; this directory holds the seed
script for the throw-away E2E database (`seed.py`). Run everything with `scripts/e2e.sh` (see
docs/FRONTEND.md §6). The tests run against the real stack (Next.js, FastAPI, Celery, PostgreSQL,
Redis); no request is mocked. The only "validated" AI model in the E2E database is the clearly labelled
TEST FIXTURE from `tests/fixtures/ai_models.py`, which is not a detector.
