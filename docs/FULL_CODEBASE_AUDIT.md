# Full codebase audit (production readiness, version 0.9.0)

Audit of the repository after the five development phases (base commit `3e0231e`, "Phase 5: final Docker
verification on the committed code"), carried out on 2026-12-11 before version 0.9.0. It records what the
codebase contains, how each area was examined, what was found, and where the fixes and evidence are.

Companion documents: docs/BUGS_AND_FIXES.md (each finding in detail), docs/SECURITY_AUDIT.md,
docs/TEST_RESULTS.md §v0.9.0 (every command and result), docs/FINAL_PROJECT_STATUS.md (what is and is not ready).

## 1. Method

1. **Baseline** on the unchanged tree, so that later results can be compared (§3).
2. **Review** of every area in §4: reading the code paths end to end, comparing the documentation with the
   code, and listing user-visible states.
3. **Probes against a running stack** where reading was not enough: uploads of growing size through each hop,
   an echo server behind the web proxy to see the forwarded headers, `docker compose config` with a real
   `.env`, production start-up with unsafe settings, Chromium's installability check, axe-core on every page.
4. **Fix with a test**: every finding has a regression test that fails on the old code where a test can
   express it (docs/BUGS_AND_FIXES.md).
5. **Final verification** of the whole system: all test suites, the end-to-end suite, clean Docker
   installation, upgrade from the Phase 5 installation with existing data, the institutional TLS profile, and
   the released-image deployment path.

Severity scale: Critical, High, Medium, Low (defined in docs/BUGS_AND_FIXES.md).

## 2. What the codebase contains

| Area | Path | Size (files / lines) | Contents |
|---|---|---|---|
| REST API | `apps/api` | 18 Python / 2,713 | FastAPI application, routers per resource, schemas, error mapping |
| Worker | `apps/worker` | 3 / 81 | Celery application (queues, schedule) |
| Core | `packages/core` | 35 / 7,719 | settings, models (49 tables), authorization (`authz.py`), services, storage, jobs, CLI |
| Shared contracts | `packages/shared` | — | `ag_contracts`: types shared by core and services |
| Engines | `services/*` | 42 / 6,009 | `language`, `document_processing` (sandboxed extraction, OCR), `similarity`, `integrity`, `ai_detection`, `reporting`; no dependency on `ag_core` |
| Machine learning | `ml/` | 7 / 890 | dataset manifests, training and evaluation scripts (no validated model) |
| Database migrations | `migrations/` | 6 / 1,240 | Alembic revisions `0001`–`0005` |
| Web app | `apps/web` | 96 TypeScript / 13,750 (without generated API types) | Next.js 16, React 19, Tailwind 4: 29 pages, components, i18n (English, Greek), PWA |
| Python tests | `tests/` | 38 / 6,426 | 27 test modules: unit, integration (PostgreSQL, Redis, Celery), E2E seed |
| Web tests | `apps/web/tests`, `apps/web/e2e` | 10 Vitest files, 15 Playwright specs | unit tests; end-to-end against the real stack |
| Deployment | `infrastructure/`, `docker-compose*.yml`, `scripts/` | — | Dockerfiles, Caddy, Compose profiles, backup/restore, acceptance test, release tooling |
| Automation | `.github/` | — | CI, release workflow, Dependabot (added in this audit) |
| Documentation | `docs/` | 47 Markdown files | architecture, operations, evaluation, phase handoffs, this audit |

## 3. Baseline (unchanged tree, before any change)

| Check | Result |
|---|---|
| `ruff check .` | All checks passed |
| `npm run typecheck`, Vitest | passed; 43 tests |
| `pytest` (unit + integration) | 393 passed in 5 min 37 s |
| `next build` | passed |
| Playwright E2E (real stack) | 28 passed, 5 skipped (audit-only specs) |

Files: `docs/test-results/v0.9.0-baseline-*.txt`. Everything was green: the findings below are defects that
the existing tests did not cover.

## 4. Findings by area

### 4.1 Web app (Next.js)

* Reviewed: every page, the API client, error mapping, upload flows, the shell, i18n, the user-visible states.
  The states asked for are present and worded for users in both languages: uploading (progress), processing
  (queued and running per analysis), completed, failed (with the stable error code's message), unavailable
  (`AI_MODEL_UNAVAILABLE` and the other unavailable statuses, never a number), unsupported format
  (`UNSUPPORTED_FORMAT`), session expired (401 sends the user to sign-in with "Your session expired" and
  returns them afterwards).
* **B1 (High)**: uploads above 10 MB failed through the web proxy — fixed, plus a size check before upload.
* **B7 (Low)**: no icons or manifest — fixed by the installable web app.
* **B10 (Low)**: language buttons failed WCAG 2.5.3 — fixed; axe-core now checks every page in both themes.
* Added: password-reset page; language switch on public pages; offline and update notices; "App on this
  device" panel with versions.

### 4.2 API and core services

* Reviewed: authentication, sessions, CSRF, authorization scoping, error codes, rate limits, admin endpoints,
  start-up configuration.
* **B3 (Medium)**: no password recovery — fixed (admin-issued single-use links, CLI).
* **B4 (Medium)**: unsafe production settings accepted — fixed (start-up validation).
* **B5 (Low)**: API documentation served in production — fixed.
* **B6 (Low)**: member status changed before the institution check — fixed.
* No change was needed to authorization: every new endpoint goes through `ag_core/authz.py` and has an IDOR test.

### 4.3 Database

* Reviewed: models against migrations (`alembic check`), cascades from documents and users, indexes used by
  the hot queries (Phase 5 query plans).
* No defect. Migration `0005` adds `password_reset_tokens` with `ON DELETE CASCADE` from users; upgrade,
  downgrade to `0003` and upgrade again run cleanly; `/ready` now expects revision `0005`.

### 4.4 Document processing, similarity, integrity

* Reviewed: limits, sandbox, OCR availability reporting, offsets invariant, the limits as seen from the web.
* No defect in the engines. The upload limit was not reachable through the web proxy (B1, a deployment
  defect). OCR status is reported (`OCR_UNAVAILABLE`) when Tesseract is missing, never skipped silently.

### 4.5 AI-writing detection

* Reviewed: model registry enforcement, the evaluation evidence, the user-facing unavailable states.
* No defect. No model meets the validation criteria (English out-of-distribution human false-positive rate
  7.26 % against a limit of 5 %; no Greek evaluation data), so the engine returns `AI_MODEL_UNAVAILABLE` and
  `result_summary: null`. This is the intended behaviour (CLAUDE.md rules 2 and 3), not a gap to paper over.

### 4.6 Security and privacy

* Summary in docs/SECURITY_AUDIT.md. **B2 (High)**: one client address for all users behind the web container
  — fixed. The service worker was designed so that no private data is ever stored on devices, and tested.

### 4.7 Deployment

* Reviewed: Dockerfiles, both Compose profiles, Caddy, backup and restore, environment handling, upgrades.
* **B9 (Medium)**: `.env` settings did not reach the containers — fixed.
* **B2** (above) was a deployment-configuration defect as much as a security one.
* **B11 (Low)**: found by the upgrade test. Upgrading a Phase 5 installation with `up -d` alone stops at the
  migration step: the new fixed subnet makes Compose recreate the network, and Compose re-attaches unchanged
  containers without their service names. This is how Docker Compose behaves, so it is documented: run
  `down`, then `up -d`. The recovery and the data were verified.
* Added: image selection (`AG_BACKEND_IMAGE`, `AG_WEB_IMAGE`), a fixed Compose subnet, the CI acceptance script
  `scripts/docker_acceptance.sh`, docs/PRODUCTION_DEPLOYMENT.md.

### 4.8 Versioning, CI and releases

* **B8 (Low)**: hard-coded version `0.1.0` — fixed; one version (0.9.0) everywhere, checked by tests and CI.
* There was no CI and no release process. Added: `.github/workflows/ci.yml`, `release.yml`, Dependabot,
  `scripts/release.py`, CHANGELOG.md, docs/GITHUB_RELEASE_GUIDE.md. The first runs on GitHub, and the four
  problems they showed in this work's own CI set-up, are in docs/FINAL_PROJECT_STATUS.md §8 and
  docs/BUGS_AND_FIXES.md.

### 4.9 Documentation

* Compared the documents with the code. Updated for this version: README, INSTALLATION, ADMIN_GUIDE, API,
  DATABASE, BACKUP_RESTORE, FRONTEND, PRIVACY, SECURITY, ACCESSIBILITY, KNOWN_LIMITATIONS, TEST_RESULTS,
  TROUBLESHOOTING; new: the eight documents of this audit and CHANGELOG.md.
* `PRODUCT.md` at the repository root was written during the interface work from the existing documentation;
  it is an inferred product description, not one supplied by the owner.

## 5. Result

Ten of the eleven findings are fixed and verified. B11 is documented, with a verified recovery, because it
comes from Docker Compose. No Critical issue was found. Final results are in docs/TEST_RESULTS.md
§v0.9.0; the readiness of each part, the remaining limitations and the steps that need the owner are in
docs/FINAL_PROJECT_STATUS.md.
