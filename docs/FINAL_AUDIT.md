# Final audit (Phase 5)

Audit date 2026-12-10. Every classification below rests on tests or runs recorded in docs/TEST_RESULTS.md;
"tested" means executed in Phase 5 unless stated otherwise.

Classification: **IMPLEMENTED_AND_TESTED** · **IMPLEMENTED_NOT_FULLY_TESTED** (works; a part could not be
exercised here) · **EXPERIMENTAL** (works and tested; accuracy limits documented) · **UNAVAILABLE** (reports an
explicit unavailable status, never a number) · **BROKEN** · **BLOCKED** (needs something outside the repository).

## 1. Capability inventory

| Area | Capability | Classification | Evidence |
|---|---|---|---|
| Accounts | Argon2id passwords, sessions, CSRF, login lockout, no public registration, admin CLI | IMPLEMENTED_AND_TESTED | pytest (auth suites), E2E 01, acceptance 2–3 |
| Accounts | SSO, MFA, LMS integration | UNAVAILABLE | not implemented |
| Authorisation | Scoped lookups, 404 outside scope, tenant isolation | IMPLEMENTED_AND_TESTED | `test_tenant_isolation_sweep.py` (68 operations), `test_authz.py`, acceptance 22 |
| API | Per-user rate limits (write/search/export) | IMPLEMENTED_AND_TESTED | `test_rate_limits.py` |
| Documents | Upload PDF/DOCX/TXT/RTF and paste; type, size, zip-bomb, encryption checks | IMPLEMENTED_AND_TESTED | pytest, E2E 03/05, acceptance 6–8 |
| Documents | Sandboxed extraction with exact offsets (`raw_text[start:end] == text`) | IMPLEMENTED_AND_TESTED | pytest, acceptance 9 (text identical) |
| Documents | OCR (Tesseract, Greek + English), native install | IMPLEMENTED_AND_TESTED | pytest OCR tests with the installed `tesseract` (ell, eng) |
| Documents | OCR inside the Docker image | IMPLEMENTED_NOT_FULLY_TESTED / BLOCKED here | Debian mirrors blocked by the sandbox proxy; images built with `INSTALL_OCR=false` |
| Language | Greek/English tokenisation, sentence segmentation, language identification, normalisation | IMPLEMENTED_AND_TESTED | `test_language.py`, `test_document_processing_validation.py` (hand-counted) |
| Jobs | Durable Celery jobs, cancel/retry, stale-job recovery, crash handling | IMPLEMENTED_AND_TESTED | `test_jobs.py`, `test_failure_recovery.py`, acceptance 20–21 |
| Similarity | Repositories, indexing, winnowing, verified exact + approximate matching, MinHash/LSH, union scoring, exclusions, revisions | IMPLEMENTED_AND_TESTED | Phase 2 benchmark; `test_independent_similarity_validation.py` (18); acceptance 10–14 |
| Similarity | Greek-specific matching (accents, case, final sigma, NFD, «» quotations, Βιβλιογραφία) | IMPLEMENTED_AND_TESTED | Greek cases in the independent validation suite |
| Similarity | Citation and quotation recognition | EXPERIMENTAL | rule-based; tested cases only (CITATION_RECOGNITION.md) |
| Similarity | Source full-text search (el/en) | IMPLEMENTED_AND_TESTED | pytest, E2E 02, query plans |
| Similarity | Single-URL ingestion (SSRF-protected) | IMPLEMENTED_NOT_FULLY_TESTED | SSRF controls unit-tested; disabled by default; no live web fetch in Phase 5 |
| Similarity | Academic metadata (OpenAlex, Crossref) | EXPERIMENTAL | recorded-response tests + live English/Greek queries (phase5-providers-live.txt) |
| Similarity | CORE, Europe PMC, arXiv, DOAJ, Greek repositories | UNAVAILABLE (BLOCKED) | not implemented; hosts blocked from this environment |
| Similarity | Internet search, publisher and commercial corpora | UNAVAILABLE | `INTERNET_SEARCH_NOT_CONFIGURED` |
| Similarity | Translated (el↔en) matching | UNAVAILABLE | `TRANSLATED_MATCHING_UNAVAILABLE`; no local model |
| Similarity | Semantic / paraphrase candidate retrieval | UNAVAILABLE | `SEMANTIC_MODEL_UNAVAILABLE` |
| AI writing | Engine, windows, statuses, storage, API, UI, release gate | IMPLEMENTED_AND_TESTED | pytest with labelled TEST FIXTURE models; `test_model_release_policy.py`; E2E 04 |
| AI writing | English detection | UNAVAILABLE | model failed OOD FPR (7.26 % > 5 %); `model_unavailable` (acceptance 15) |
| AI writing | Greek detection | UNAVAILABLE (BLOCKED on data) | no suitable public data; `insufficient_data` / `model_unavailable` |
| Integrity | Hidden/format characters, confusables, mixed script, DOCX hidden/white/tiny text | EXPERIMENTAL | pytest, acceptance 17 |
| Integrity | PDF rendering comparison | UNAVAILABLE | not implemented |
| Reporting | Report viewer with highlights, comparison, exclusions with history | IMPLEMENTED_AND_TESTED | E2E 03, audit specs |
| Reporting | PDF (Greek fonts), CSV, JSON, bulk export consistent with stored values | IMPLEMENTED_AND_TESTED | acceptance 18 (DB = API = PDF = CSV = JSON) |
| Oversight | Private teacher review, clarification requests, student explanations; no penalties, grades or rankings | IMPLEMENTED_AND_TESTED | pytest reporting suites; code review of the API surface |
| Interface | Greek/English parity, light/dark, desktop/tablet/mobile, keyboard | IMPLEMENTED_AND_TESTED | i18n parity tests, E2E (33) |
| Interface | WCAG 2.2 AA conformance | IMPLEMENTED_NOT_FULLY_TESTED | practices + manual checks; no scanner or formal audit |
| Privacy | No document text in logs; deletion cascade; retention | IMPLEMENTED_AND_TESTED | pytest; Docker log grep 0 matches; acceptance 23–24 |
| Operations | `/ready`, operations endpoint and panel | IMPLEMENTED_AND_TESTED | `test_operations.py`, E2E phase5 |
| Operations | Backup and restore | IMPLEMENTED_AND_TESTED | restore into an isolated stack, state identical |
| Deployment | Lightweight Docker Compose | IMPLEMENTED_AND_TESTED | clean install from the final files |
| Deployment | Institutional profile (Caddy TLS, restart, log rotation, limits) | IMPLEMENTED_AND_TESTED (single host smoke test) | phase5-institutional.txt; public certificate issuance not testable here (no public DNS) |
| Deployment | High availability / multi-host | UNAVAILABLE | not designed in this phase |

**BROKEN: none at the end of the audit.** Every defect found was fixed and has a regression test (§2).

## 2. Defects found and fixed in Phase 5

| # | Area | Defect | Fix | Regression test |
|---|---|---|---|---|
| 1 | AI release | Validation trusted the report's pass flags; TEST FIXTURE models could be registered and loaded in production | Gates recomputed from values; fixture detection by name, version and training metadata; refused in production | `test_model_release_policy.py` (8) |
| 2 | Language | A soft hyphen (U+00AD) split a word into two | Allowed inside words | `test_soft_hyphen_inside_a_word_does_not_split_it` |
| 3 | Performance | Sentence segmentation was quadratic (30k words: 105 s) | Bounded look-behind (30k words: 0.95 s) | `test_bounded_lookback_segmentation_is_identical_and_linear` |
| 4 | Scoring | Rounding could show 0.00 % for a real match or 100.00 % for a partial match (server and UI) | Clamp to 0.01/99.99 on the server; "<0.1 %"/">99.9 %" in the UI | `test_rounding_never_hides_a_match_or_overstates_coverage`, `format.test.ts` |
| 5 | Security | Open redirect through the login `next` parameter (`/\evil.example`) | `safeNextPath` | `security-helpers.test.ts`, E2E phase5 |
| 6 | Security | No per-user API rate limits | Redis fixed windows, 429 + `Retry-After` | `test_rate_limits.py` |
| 7 | Reliability | Concurrent exclusion changes returned HTTP 500 | Row lock before numbering revisions | `test_failure_recovery.py` |
| 8 | Security | No Content-Security-Policy on the web app | CSP + Permissions-Policy | E2E phase5 (header, no violations) |
| 9 | Deployment | Compose published ports on all interfaces; not configurable | `127.0.0.1` binding, `AG_API_PORT`/`AG_WEB_PORT` | clean install |
| 10 | Deployment | Images could not be built behind a TLS-intercepting proxy | Optional `extra_ca` BuildKit secret (not stored in the image) | image build + inspection |
| 11 | Providers | Crossref/OpenAlex titles kept HTML entities and markup (found live: "&amp;" in a Greek title) | `clean_title` | `test_provider_titles_are_plain_text` |
| 12 | Interface | Tablet: the overview "Reset" button wrapped away from "Apply" | Buttons grouped | E2E tablet screenshot |

## 3. Readiness (final)

| Subsystem | Readiness | Conditions |
|---|---|---|
| Core document management | **Ready for an institutional pilot** | Legal review (PRIVACY.md §6), DPIA, backups scheduled |
| Local similarity (own repositories) | **Ready for an institutional pilot** | Value depends on what the institution indexes; figures are not comparable with other products |
| Internet similarity | **Not available** | Needs a licensed search provider, credentials, legal review and opt-in external transmission |
| Greek AI-writing detection | **Not available** | Needs a licensed Greek corpus of human and machine text on the same prompts, then evaluation |
| English AI-writing detection | **Not available** | Needs a new model with more diverse human data and a new untouched OOD test set |
| Translated matching (el↔en) | **Not available** | Needs a local translation or cross-lingual embedding model and evaluation |
| Institutional deployment | **Ready for a single-host pilot** | TLS proxy, backups with tested restore, monitoring endpoints; no HA; OCR image to be built where Debian mirrors are reachable |

"Ready for pilot" is an engineering assessment, not a certification or a compliance statement.
