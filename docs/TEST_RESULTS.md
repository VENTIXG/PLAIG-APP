# Test results

The newest record comes first: version 0.9.0 (2026-12-11), then the Phase 5 final record (2026-12-10). The raw
output of every entry is in `docs/test-results/`. Nothing below is estimated; failed and skipped items are
listed as such.

## v0.9.0

Executed on 2026-12-11 in the development sandbox: Linux x86-64, 4 CPUs, PostgreSQL 16, Redis 7, Docker Engine
29.9.3 with Compose v5.7.1, Chromium through Playwright 1.63. The Docker images were built here with
`INSTALL_OCR=false`, because the Debian package mirrors are not reachable from this sandbox (see "Not executed").

### Baseline (unchanged tree, commit 3e0231e, before any change)

| Test | Command | Result | Raw output |
|---|---|---|---|
| Python suite | `.venv/bin/pytest -q -p no:cacheprovider -rs` | 393 passed, 1 warning (336.99 s) | `v0.9.0-baseline-pytest.txt` |
| Lint | `.venv/bin/ruff check .` | all checks passed | `v0.9.0-baseline-ruff.txt` |
| Web type check and unit tests | `npm run typecheck`; `npm test` | OK; 43 passed (7 files) | `v0.9.0-baseline-web.txt` |
| E2E | `scripts/e2e.sh` | 28 passed, 5 skipped (the audit specs run only with `E2E_AUDIT=1`) | `v0.9.0-baseline-e2e.txt` |

### Final results

| Test | Command | Expected | Actual | Pass/fail | Raw output |
|---|---|---|---|---|---|
| Python unit + integration (PostgreSQL, Redis, real Celery worker) | `.venv/bin/pytest -q -p no:cacheprovider -rs` | all pass | **412 passed**, 0 failed, 0 skipped, 2 library deprecation warnings (302.74 s) | PASS | `v0.9.0-pytest.txt` |
| Lint | `.venv/bin/ruff check .` | no findings | all checks passed | PASS | `v0.9.0-static-checks.txt` |
| Web type check | `cd apps/web && npm run typecheck` | exit 0 | exit 0 | PASS | `v0.9.0-static-checks.txt` |
| Web unit tests | `cd apps/web && npm test` | all pass | **54 passed** (10 files) | PASS | `v0.9.0-static-checks.txt` |
| Workflow files | `actionlint` 1.7.12 on `.github/workflows/*.yml` | no findings | exit 0 | PASS | `v0.9.0-static-checks.txt` |
| Shell scripts parse | `bash -n scripts/*.sh scripts/ci/*.sh` | exit 0 | exit 0 | PASS | `v0.9.0-static-checks.txt` |
| One version everywhere | `python3 scripts/release.py check` | consistent | "version 0.9.0: consistent" | PASS | `v0.9.0-static-checks.txt` |
| Release gate refuses an undated version | `python3 scripts/release.py check v0.9.0` | refused | refused: CHANGELOG section still "unreleased" (exit 1) | PASS | `v0.9.0-static-checks.txt` |
| Migrations | fresh database: `alembic upgrade head`, `check`, `downgrade 0003`, `upgrade head` | no drift, clean round trip | "No new upgrade operations detected."; 0005 → 0003 → 0005; head `0005` | PASS | `v0.9.0-migrations-config.txt` |
| Compose files and Caddyfile | `docker compose config -q` (both profiles); `caddy validate` | valid | exit 0; "Valid configuration" | PASS | `v0.9.0-migrations-config.txt` |
| E2E against the real stack (Chromium: desktop, mobile and tablet emulation) | `E2E_AUDIT=1 E2E_PG_ADMIN_URL=… scripts/e2e.sh` | all pass | **46 passed** (desktop 44, mobile 1, tablet 1) in 1.7 min | PASS | `v0.9.0-e2e.txt` |
| Accessibility (axe-core, WCAG 2.x A/AA rules) | part of the E2E run (`10-accessibility.spec.ts`) | 0 violations | 0 violations on 2 public pages and 10 signed-in pages, light and dark | PASS | `v0.9.0-e2e.txt` |
| Dependency vulnerabilities | `pip-audit` 2.9.0 on all 86 locked Python packages; `npm audit --omit=dev`; `npm audit` | none | "No known vulnerabilities found"; 0; 0 | PASS | `v0.9.0-dependency-audit.txt` |
| Clean Docker installation + 24-step acceptance test | `scripts/docker_acceptance.sh OUT` (the CI script) | every step passes | runs 1–3: **FAIL**. The script's own Python environment lacked `httpx`, then the project's packages (a defect in this work, fixed; BUGS_AND_FIXES.md). Run 4: health and readiness OK, security headers present, no build secrets in the image, all 22 records PASS. Runs 5–6 use the final script, which first runs a scanned page through OCR inside the backend image (this image has none): with `AG_REQUIRE_OCR=1` it stops with exit 1 before starting anything, as intended; without it, it reports OCR as unavailable and the 22 records PASS | PASS (runs 4 and 6; run 5 refused as intended) | `v0.9.0-docker-clean-acceptance.txt`, `v0.9.0-acceptance.json` |
| Upgrade Phase 5 → 0.9.0 with data | Phase 5 stack + acceptance data (`--keep`), then the 0.9.0 files | data kept, migration applied | `up -d` without `down`: **FAIL**, `migrate` exits 1 (B11, Compose behaviour, reproduced twice). With `down` then `up -d`: 0004 → 0005 applied, `/ready` OK, version 0.9.0, report, text, original file and export identical to before the upgrade | PASS with the documented procedure | `v0.9.0-docker-upgrade.txt` |
| Institutional profile (Caddy, TLS) | `docker compose -f docker-compose.yml -f docker-compose.institutional.yml up -d` | headers, hidden operational endpoints, B1, B2 | HSTS, CSP and the other headers present; `/ready` 404 through Caddy. The address recorded for a failed sign-in equals the one Caddy saw, also with a forged `X-Forwarded-For` (B2). A 17,332,626-byte PDF uploaded through Caddy and the web proxy: HTTP 201 in 2.1 s, processed (B1). Manifest, service worker, offline page and `version.json` served over HTTPS | PASS | `v0.9.0-docker-institutional.txt` |
| PWA update | open tab, then rebuild and replace the web container | notice, then the new build after Reload | notice shown; after Reload the notice is gone, the cache holds only the new build and the new service worker is active | PASS | `v0.9.0-pwa-update-flow.txt` |
| Release files of commit f97e3d1 | `python3 scripts/release.py assets f97e3d1 OUT`; `sha256sum -c SHA256SUMS` | source archive, two SBOMs, checksums that verify; refuses a non-empty output directory | 4,368,730-byte archive (536 entries, no `.env`, `var/`, `node_modules` or `.venv`); CycloneDX 1.5 SBOMs with 64 Python and 30 npm production components; all three checksums OK; non-empty directory refused | PASS | `v0.9.0-release-assets.txt` |
| Deployment from released images | local `registry:2`, `AG_BACKEND_IMAGE`/`AG_WEB_IMAGE`, `docker compose pull`, `up -d --no-build` | stack runs on the pulled images | all images pulled; `/ready` OK; every service on the registry images; login page 200 | PASS | `v0.9.0-docker-released-images.txt` |
| Secret scan of the git history | gitleaks v8.28.0, `gitleaks git --redact --config .gitleaks.toml .` (built here from its source module; CI runs its image) | no leaks | at commit 4120732: 1 finding, the same as in CI (a comment in `.gitleaksignore` quoted a flagged line). After the correction: 15 commits, then 16 commits, "no leaks found" | PASS after the fix | `v0.9.0-secret-scan.txt` |
| CI on GitHub | the five jobs of `.github/workflows/ci.yml` on each push (results read from GitHub's checks API) | all pass | `2293fb1`, `6331b45`, `4120732`: Python, Web, End-to-end and Docker passed; Security failed (findings that are not secrets, then a comment in the ignore list). `2abd684`: all five passed; in the Docker job the backend image read the scanned Greek and English page with OCR, and the 22 acceptance records passed | PASS at `2abd684` | `v0.9.0-ci-github.txt`; docs/FINAL_PROJECT_STATUS.md §8 |

The large PDF in the institutional test was processed as **partial**, with the warning `OCR_UNAVAILABLE` on page 2.
That page holds only an image; the image used here has no Tesseract. Reporting it, rather than skipping it
silently, is the intended behaviour.

Test counts grew from 393 Python, 43 web unit and 33 E2E tests (Phase 5) to 412, 54 and 46.

### Not executed in this record

* **OCR inside the Docker image** was not run here: the Debian mirrors are blocked, so the local images have no
  OCR. It was run in CI instead: the job *Docker* builds the backend image with OCR and reads a scanned Greek and
  English page in it (docs/FINAL_PROJECT_STATUS.md §8). Native OCR tests pass in the Python suite.
* **Firefox, Safari/WebKit, real phones and tablets**: not available here. The mobile and tablet results are
  Chromium viewport emulation, not devices (docs/CROSS_PLATFORM_INSTALLATION.md §C).
* **Installing the web app on real devices**, and screen readers: not tested.
* **The release workflow** (tag, image publishing, GitHub release): not run. Pushing a tag is the owner's
  decision (docs/GITHUB_RELEASE_GUIDE.md).
* The performance benchmark and the live provider checks were not repeated. The engines did not change; see the
  Phase 5 record below.

### Windows app (2026-12-11, development sandbox, Linux)

| Test | Command | Result | Raw output |
|---|---|---|---|
| Python suite after the Windows work (job queue in PostgreSQL, Windows sandbox, storage keys, OCR environment) | `.venv/bin/ruff check . && .venv/bin/pytest -q -p no:cacheprovider` | 423 passed, 5 skipped (the Windows-only tests of `test_winjob.py`) | `v0.9.0-windows-work-pytest.txt` |
| Desktop app unit tests | `cd desktop && npm test` | 9 passed (10 after the PostgreSQL version check was added) | `v0.9.0-desktop-e2e-linux.txt` |
| Desktop app end to end, one-PC mode (real Electron, bundled Python, PostgreSQL, worker, OCR, web) | `playwright test --config e2e/playwright.config.mjs` under Xvfb, as a non-root user | 3 passed: setup screen; first start in 5 s, first administrator, Greek sign-in, Secure/HttpOnly cookies, health ok with the PostgreSQL queue, scanned Greek and English page read by OCR (`OCR_APPLIED`), backup, clean exit; second start in 4 s with the data kept. On Linux, not Windows | `v0.9.0-desktop-e2e-linux.txt` |
| Desktop app npm audit | `npm audit --omit=dev`; `npm audit` | shipped dependencies: 0 vulnerabilities; build tools (electron-builder chain): 11 moderate, 1 high, no fix except a downgrade | `v0.9.0-desktop-npm-audit.txt` |
| Python unit tests on Windows (Job Object sandbox, OCR) | CI job *Windows*, commit `7b6ba2e` | 240 passed, 1 skipped (`test_sandbox_memory_limit`, POSIX only) | `v0.9.0-windows-ci.txt` |
| Windows installer, silent install, end to end on the installed app, uninstall | CI job *Windows*, commit `7b6ba2e` | installer built (unsigned, 264,958,451 bytes); 3 passed: setup screen; first start in 8 s, first administrator, Greek sign-in, Secure/HttpOnly cookies, health ok, scanned Greek and English page read by OCR (`OCR_APPLIED`, 28 words), backup, clean exit; second start in 6 s with the data kept; secrets encrypted with DPAPI; uninstalled | `v0.9.0-windows-ci.txt` |
| Desktop app end to end on Linux after the Windows fixes (OCR command, PostgreSQL start, bytecode) | as above, under Xvfb as a non-root user | 3 passed; first start 5 s, second 4 s; OCR read Greek and English | `v0.9.0-desktop-e2e-linux.txt` (second run) |

## Phase 5 final record (2026-12-10)

Every entry was executed on 2026-12-10 in the development sandbox (4 CPUs, 15.7 GB RAM, PostgreSQL 16,
Redis 7, Docker 29, Chromium via Playwright).

### Summary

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

### Acceptance test outcomes (final images)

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

### New Phase 5 test files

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

### Not executed

* OCR inside the Docker image (apt mirror blocked in the sandbox; native OCR tests pass).
* CORE, Europe PMC, arXiv, DOAJ: not implemented; hosts blocked from this environment (re-checked: proxy 403).
* Any test on real student documents (none are used, by design).
