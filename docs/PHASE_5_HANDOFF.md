# Phase 5 handoff — final integration, scientific validation, security and production QA

Phase 5 of 5 (final). Date 2026-12-10. The full audit is docs/FINAL_AUDIT.md; executed results are
docs/TEST_RESULTS.md and `docs/test-results/phase5-*`.

## 1. What Phase 5 did

| Prompt section | Outcome | Where |
|---|---|---|
| §2 Audit inventory | Every capability classified | FINAL_AUDIT.md §1 |
| §3 Clean installation | Docker Compose from a copy of exactly the committed files; all services healthy | phase5-clean-install.txt, INSTALLATION.md |
| §4 Regression | 393 pytest, 43 vitest, typecheck, ruff, migrations round trip, 33 E2E — all pass | TEST_RESULTS.md |
| §5 Document processing | 8 hand-counted cases; soft-hyphen bug fixed | `test_document_processing_validation.py` |
| §6, §8 Independent similarity and Greek validation | 18 hand-built cases (English and Greek), all pass | `test_independent_similarity_validation.py` |
| §7 Providers | OpenAlex and Crossref validated live (English, Greek); title-entity bug fixed; CORE/Europe PMC/arXiv/DOAJ blocked and not implemented | phase5-providers-live.txt |
| §9–10 Model audit, false-positive review | Phase 3 artefact re-audited; no new labelled data exists, so no new evaluation was run | MODEL_CARD.md, DATASET_CARD.md, EVALUATION.md |
| §11–12 Release enforcement | Gates from measured values, fixtures blocked in production, no API path to validate a model | `test_model_release_policy.py` |
| §13 Scoring audit | Rounding defect fixed (server and UI) | FINAL_AUDIT.md §2 #4 |
| §14 Report accuracy | DB = API = PDF = CSV = JSON on the Docker stack | acceptance step 18 |
| §15 Security | OWASP-informed review; open redirect, rate limits, CSP, port binding fixed; dependency audit clean | SECURITY.md §7 |
| §16 Tenant isolation | Automated sweep of 68 operations | `test_tenant_isolation_sweep.py` |
| §17 Privacy, retention, backups | Review; deletion vs backups documented; no secrets in backups | PRIVACY.md §9, BACKUP_RESTORE.md |
| §18 Human oversight | Student-explanation workflow documented; no penalties, grades or rankings | USER_GUIDE.md §6 |
| §19 Performance | 300 → 30,000 words, concurrency, batch, 1.0 M-word repository, model cold/warm; quadratic segmentation fixed (105 s → 1.4 s) | PERFORMANCE_BENCHMARKS.md |
| §20 Reliability | Concurrency race fixed; storage failure, crashed stage, interrupted indexing tested | `test_failure_recovery.py` |
| §21 Database | Query plans on the benchmark DB; no missing index found | PERFORMANCE_BENCHMARKS.md §5 |
| §22 Frontend | Desktop, tablet (new), mobile; Greek/English; light/dark; keyboard; long documents; CSP | UI_AUDIT.md (Phase 5) |
| §23 Dependencies and licences | Inventory and legal-review list | DEPENDENCIES.md |
| §24 Deployment profiles | Lightweight and institutional (Caddy TLS); no Kubernetes, no paid service | INSTALLATION.md, phase5-institutional.txt |
| §25 Backup and restore | Restore into an isolated stack verified identical | BACKUP_RESTORE.md |
| §26 Observability | `/ready`, `/api/v1/system/operations`, admin Operations panel | ADMIN_GUIDE.md §4 |
| §27 Feature parity | Functional similarity vs demonstrated equivalence; commercial corpora and models unavailable | FEATURE_PARITY.md |
| §28 Documentation set | All documents listed in README | README.md |
| §29 Acceptance test | 24 steps, all PASS on the final images | phase5-acceptance.json |
| §30 Readiness | Per subsystem | FINAL_AUDIT.md §3 |

## 2. Changes to code

* `ag_core/services/ai_writing.py`, `config.py`: release gate, fixture policy (`AG_ALLOW_TEST_FIXTURE_MODELS`).
* `ag_core/ratelimit.py`, `ag_api/deps.py`, `ag_api/main.py`: per-user rate limits, `Retry-After`, `/ready`.
* `ag_core/services/operations.py`, `ag_api/routers/system.py`: operations endpoint.
* `ag_core/services/similarity.py`: revision row lock.
* `services/language/…/segmentation.py`, `tokenize.py`: linear segmentation, soft hyphen.
* `services/similarity/…/scoring.py`: rounding clamp; `providers.py`: plain-text titles.
* Web: `lib/api.ts` (`safeNextPath`), `lib/format.ts` (`formatPercent`, `formatShare`), `next.config.ts` (CSP),
  admin health page (Operations panel), overview filter layout, i18n keys (en, el).
* Infrastructure: Dockerfiles (`extra_ca` build secret), `docker-compose.yml` (127.0.0.1 ports),
  `docker-compose.institutional.yml`, `infrastructure/caddy/Caddyfile`.
* Scripts: `acceptance_test.py`, `backup.sh`, `restore.sh`, `benchmark.sh`, `benchmark_performance.py`.
* **No schema change** (Alembic head `0004`).

## 3. Not done / open

See KNOWN_LIMITATIONS.md. In short: no validated AI-writing model (English failed, Greek has no data); no
internet, translated or semantic matching; OCR in the container image untested here; no SSO/MFA/LMS; no HA;
no automated accessibility scanner; legal review items in PRIVACY.md §6; no repository licence chosen.

## 4. Notes for whoever continues

* Never relax `ml/evaluation/criteria-aidetect-1.json` after seeing results; a new model needs a new, untouched
  out-of-distribution test set.
* Keep `AG_ALLOW_TEST_FIXTURE_MODELS` out of every production configuration (it is refused there anyway).
* Re-run `scripts/acceptance_test.py` and a restore test after every upgrade.
* This is the last planned phase; there is no Phase 6 plan in this repository.
