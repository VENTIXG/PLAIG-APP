# Test results (Phase 5 final record)

Every entry was executed on 2026-12-10 in the development sandbox (4 CPUs, 15.7 GB RAM, PostgreSQL 16,
Redis 7, Docker 29, Chromium via Playwright). The raw output is in `docs/test-results/`. Nothing below is
estimated; a failing or skipped item would be listed as such.

## Summary

| Suite | Command | Result | Raw output |
|---|---|---|---|
| Python unit + integration (incl. real Celery worker tests) | `.venv/bin/pytest -q -p no:cacheprovider -rs` | **393 passed, 0 failed, 0 skipped** (5 min 07 s, final run after the provider-title fix) | `phase5-pytest.txt` |
| Lint | `.venv/bin/ruff check .` | All checks passed | `phase5-lint-migrations.txt` |
| Migrations | fresh database: `alembic upgrade head`, `alembic check`, `downgrade 0003`, `upgrade head` | No new upgrade operations; round trip OK; head `0004` | `phase5-lint-migrations.txt` |
| Web unit tests | `cd apps/web && npm test` | **43 passed** (7 files) | `phase5-vitest.txt` |
| Web type check | `npm run typecheck` | OK | `phase5-vitest.txt` |
| E2E against the real stack | `E2E_AUDIT=1 E2E_ENV_FILE=… scripts/e2e.sh` | **33 passed** (desktop 31, mobile 1, tablet 1) | `phase5-e2e.txt` |
| Clean Docker installation (final code) | `docker compose up -d` from a copy of exactly the committed files | All services healthy, `/ready` 200, web 200, CSP header present | `phase5-clean-install.txt` |
| Acceptance test (§29, 24 steps) | `scripts/acceptance_test.py --base http://localhost:3000 --cli … --restart …` | **All steps PASS** (steps 15–16 and 18–19 are checked together; 22 records) | `phase5-acceptance.json` |
| Backup and restore into an isolated stack | `backup.sh --compose --quiesce`, `restore.sh --compose --project agrestore`, `acceptance_test.py --verify-state` | report, text, original file and export identical | `phase5-backup-restore.txt`, `phase5-restore-verify.json` |
| Institutional profile | `docker compose -f docker-compose.yml -f docker-compose.institutional.yml up -d` | HTTPS 200 with HSTS and CSP, HTTP→HTTPS 308, `/ready` not exposed (404), restart policy and log rotation applied, 4 GiB worker limit | `phase5-institutional.txt` |
| Log privacy on the Docker stack | grep of container logs for phrases of the acceptance documents | 0 matches | `phase5-institutional.txt` |
| Performance benchmark | `scripts/benchmark.sh` (400 sources, 1.0 M words) | see PERFORMANCE_BENCHMARKS.md | `phase5-benchmark.json` |
| Query plans | `EXPLAIN (ANALYZE, BUFFERS)` on the benchmark database | see PERFORMANCE_BENCHMARKS.md §5 | `phase5-query-plans.txt` |
| Academic providers, live | the application's OpenAlex and Crossref adapters, English and Greek queries | 4 of 4 queries returned parsed records with titles and DOIs; one bug found and fixed (HTML entity in a Crossref title) | `phase5-providers-live.txt` |
| Dependency vulnerabilities | `pip-audit` (prod 64, all 86), `npm audit` (prod, all) | No known vulnerabilities / 0 | `phase5-dependency-audit.txt` |

Test counts grew from Phase 4 (341 Python, 40 web unit, 27 E2E) to 393 / 43 / 33.

## Acceptance test outcomes (final images)

| Step | Outcome | Key values |
|---|---|---|
| 1 Start and health | PASS | database, broker, storage ok |
| 2–5 Admin, teacher, classroom, assignment | PASS | Greek classroom "Ιστορία Γ1", assignment "Τοπική ιστορία" |
| 6–7 Reference documents, indexing | PASS | 2 sources indexed by the worker |
| 8–9 Greek submission, extraction | PASS | text identical to the input, 81 words, language `el` |
| 10–11 Similarity, intervals | PASS | 42 / 81 words = 51.85 %; offsets [83, 208] and [286, 406] — expected values computed independently by construction |
| 12 Source inspection | PASS | the source passage equals the matched text |
| 13–14 Exclusion, recalculation | PASS | revision 2; 28.4 % after excluding one source (raw stays 51.85 %) |
| 15–16 AI analysis | PASS | `model_unavailable`, `NO_VALIDATED_MODEL`, summary null — no number |
| 17 Integrity | PASS | the inserted zero-width space is reported |
| 18–19 Exports | PASS | JSON, CSV and PDF values equal the stored values; Greek title in the PDF |
| 20–21 Restart, persistence | PASS | report and text identical; session survived |
| 22 Unauthorised access | PASS | anonymous 401; other institution 404 on every object; search total 0 |
| 23–24 Deletion | PASS | 204; document, report and export 404 afterwards; not listed |

## New Phase 5 test files

| File | Tests | Covers |
|---|---|---|
| `tests/integration/test_independent_similarity_validation.py` | 18 | Independent English and Greek similarity cases (§6, §8) |
| `tests/integration/test_document_processing_validation.py` | 8 | Hand-counted document processing (§5) |
| `tests/integration/test_model_release_policy.py` | 8 | Release enforcement and fixtures (§11–12) |
| `tests/integration/test_tenant_isolation_sweep.py` | 3 | 68 operations × 2 outsiders (§16) |
| `tests/integration/test_failure_recovery.py` | 4 | Concurrency, storage failure, crashed stage, interrupted indexing (§20) |
| `tests/integration/test_rate_limits.py` | 3 | Per-user limits, `Retry-After` (§15) |
| `tests/integration/test_operations.py` | 4 | `/ready`, operations endpoint and its authorisation (§26) |
| `tests/unit/test_language.py` (+2) | – | Soft hyphen; bounded segmentation equals the reference and is linear |
| `tests/unit/test_similarity_policy.py` (+1) | – | Rounding never hides a match or overstates coverage |
| `apps/web/tests/format.test.ts`, `security-helpers.test.ts` (+) | – | "<0.1 %"/">99.9 %" display; login redirect guard |
| `apps/web/e2e/phase5.spec.ts`, `tablet.spec.ts` | 6 | CSP, keyboard, redirect, operations panel, tablet layout |

## Not executed

* OCR inside the Docker image (apt mirror blocked in the sandbox; native OCR tests pass).
* CORE, Europe PMC, arXiv, DOAJ: not implemented; hosts blocked from this environment (re-checked: proxy 403).
* Any test on real student documents (none are used, by design).
