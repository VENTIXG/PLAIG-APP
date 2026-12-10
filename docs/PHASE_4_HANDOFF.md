# Phase 4 handoff: frontend and academic reporting platform

**Status: Phase 4 complete.** A new teacher-facing web application (`apps/web`) replaces the minimal
Phase 1–3 pages. It shows only stored records and backend results; it adds no scoring logic. A small set
of backend additions supports it (overview counts, private teacher reviews, preferences, exports,
administration views, low-range AI suppression). Unit, integration and end-to-end tests were executed;
outputs are in `docs/test-results/phase4-*.txt`. Phase 5 has **not** been started.

**AI writing remains unavailable in real use.** No production model is validated (Phase 3: the English
model failed the OOD false-positive criterion; Greek has insufficient data). The interface therefore shows
"No validated model available" with no figure. The E2E suite exercises the AI screens with the clearly
labelled TEST FIXTURE model, which reacts only to an artificial marker and exists only in the throw-away
E2E database. **Translated similarity, semantic matching and internet search remain unavailable**; no
external provider is contacted.

Date: 2026-12-10 · Branch: `claude/eloquent-ride-hp76as`

## 1. Implemented functionality

### Backend (migration `0004`, additive)
* `GET /overview` — counts of documents, jobs and analyses in the caller's scope, recent documents,
  engine availability. No scores, rankings or student profiles.
* Private teacher reviews (`teacher_reviews`, `teacher_review_entries`): status, notes linked to passages;
  visible only to their author; deleted with the document.
* User preferences (`user_preferences`): theme, default analyses, default repositories, retention default.
* Exports: per-document PDF (reportlab, embedded DejaVu fonts for Greek), CSV (UTF-8 BOM), JSON; bulk CSV/JSON
  summaries. Stored results only; passages follow permissions; audited.
* Administration views: audit events, model list/card with stored evaluation, withdraw/deprecate a model,
  retention view.
* Low-range AI suppression (`AG_AI_REPORT_SUPPRESS_BELOW_PERCENT`, default off): teachers see "below the
  reporting threshold" instead of a small figure; institution admins see the full result.
* Fixes found by the E2E suite: membership suspension now revokes the member's sessions; source search with
  no accessible repository returned 500 (missing `mode`).
* API reference: API.md "Reporting platform (Phase 4)"; tables: DATABASE.md; privacy: PRIVACY.md §8.

### Web application (FRONTEND.md, REPORTING.md, TEACHER_WORKFLOW.md)
* Next.js 16 / React 19 / Tailwind 4; typed client generated from the OpenAPI schema; route protection with
  session-expiry redirect; error boundaries for the shell and for each report tab; native `<dialog>` modals;
  toasts only after successful server actions; loading, empty and error states everywhere.
* Navigation by permission (teacher / institution admin / platform admin).
* Overview, five-step New analysis wizard (unavailable analyses disabled with the server's reason),
  batch analysis (duplicates, cancel/retry, filters, CSV export, partial failures), history.
* Report: document viewer (search, highlight toggles, previous/next, jump to page or paragraph, passage
  selection, exact code-point offsets) and tabs Overview, AI writing, Similarity, Translated similarity,
  Integrity, Analysis coverage, Model information, Teacher review.
* Similarity: raw vs filtered figures, coverage, groups 1–5, sources, side-by-side comparison with
  alternates and safe links, exclusions where every change is a server revision with history, restore and
  reset.
* Classrooms, assignments (default exclusions, batch similarity), pseudonymous students, repositories
  (sources, indexing status, reindex, delete, full-text search), comparison, reports, model cards (tables
  from stored evidence only), settings with persisted effect, administration pages.
* English and Greek interface with enforced key parity; the language never changes results.
* Design system: DESIGN_SYSTEM.md and DESIGN.md (original identity). Accessibility practices: ACCESSIBILITY.md
  (no conformance claim). Audit screenshots: UI_AUDIT.md.

## 2. Files (main)

* Backend: `migrations/versions/20261210_0004_reporting_platform.py`; `packages/core/ag_core/services/`
  `overview.py`, `reviews.py`, `preferences.py`, `reporting.py`, `admin_views.py`, changes in
  `ai_writing.py`, `accounts.py`, `repositories.py`; `apps/api/ag_api/routers/reporting.py`, schemas;
  fonts in `packages/core/ag_core/assets/fonts`.
* Web: `apps/web/app/**` (28 pages), `components/` (shell, UI kit, overlays, tabs, report tabs, viewer),
  `lib/` (api client, generated schema, queries, session, i18n, highlights, format), `tests/` (Vitest),
  `e2e/` (Playwright), `playwright.config.ts`, `scripts/gen-api-types.mjs`.
* E2E infrastructure: `scripts/e2e.sh`, `tests/e2e/seed.py`.
* Docs: FRONTEND, DESIGN_SYSTEM, TEACHER_WORKFLOW, REPORTING, ACCESSIBILITY, UI_AUDIT, this handoff; updated
  API, DATABASE, PRIVACY, FEATURE_PARITY, DEVELOPMENT_PROGRESS; `DESIGN.md`, `PRODUCT.md` at the root.

## 3. Test results (executed 2026-12-10; outputs in `docs/test-results/`)

| Suite | Command | Result |
|-------|---------|--------|
| Python unit + integration (incl. real Celery) | `.venv/bin/pytest -q` | **341 passed** (`phase4-pytest.txt`) |
| Web unit | `cd apps/web && npx vitest run` | **40 passed**, 7 files (`phase4-vitest.txt`) |
| TypeScript | `npx tsc --noEmit` | no errors |
| Web production build | `npm run build` | succeeded |
| Playwright E2E, real stack, no mocks | `E2E_AUDIT=1 scripts/e2e.sh` | **27 passed** (21 functional desktop, 1 mobile, 5 audit captures) (`phase4-e2e.txt`) |
| Lint / migrations | `ruff check .`, `alembic check`, `0004` downgrade/upgrade round trip | clean (`phase4-lint-migrations.txt`) |
| Design detector | `impeccable detect --json apps/web/app apps/web/components` | `[]` |

E2E coverage (§27 of the request): login, logout, wrong password, server-side session end, role-based
navigation, unauthorized admin route; repository creation, source upload and worker indexing, source
search; upload with similarity and integrity, real figures, highlights opening the comparison, source
exclusion recalculated on the server, filter change, reset, revision history, match exclusion; integrity
tab; JSON/PDF/CSV export; AI low-range suppression for a teacher vs full figures for the admin, model tab
and model card, Greek document with no validated model (no percentage, never 0%); batch with duplicate,
partial failure, filters, retry and CSV; classroom, assignment and pseudonymous students and the wizard
scope; Greek interface, dark mode persisted on the server, paste flow; cross-institution 404 (UI and API)
and deletion; mobile navigation without horizontal overflow.

Not covered by E2E: repository indexing *failure* paths, URL source ingestion (disabled by default), PDF
page navigation with a multi-page PDF (covered by unit tests of page ranges only), keyboard-only
walk-through (done manually, not automated), automated contrast/axe checks.

## 4. Known limitations

* The viewer shows stored extracted text, not a pixel rendering of PDF/DOCX; there is no normalized-text
  API, so no "normalized" view.
* The wizard and batch page request analyses from the browser after processing; if the page is closed
  early the analyses must be requested from the report.
* AI writing, translated similarity, semantic matching and internet search are unavailable (see above).
* No formal accessibility audit; PDF exports are not tagged PDF.
* Language identification reports "Undetermined" for artificial shuffled-vocabulary text (seen in the E2E
  data); real prose is identified.
* `PRODUCT.md` was written by inference from the repository and the Phase 4 request, not from interviews
  with users; it should be reviewed by the product owner.

## 5. Outstanding issues (candidates for Phase 5)

1. Server-side "analyse after processing" option so analyses do not depend on an open page.
2. Automated accessibility checks (axe) and contrast checks in CI; specialist audit.
3. PDF page rendering with highlight overlay; tagged PDF export.
4. CI pipeline running pytest, Vitest, build and the E2E script.
5. Items carried from earlier phases (DEVELOPMENT_PROGRESS.md "Open items").

## 6. Earlier phases intact

All Phase 1–3 tests pass (included in the 341). Migration `0004` adds tables only. Existing endpoints keep
their behaviour, except the two documented fixes (session revocation on membership suspension; search
empty-result shape).

## 7. Running

```bash
uv sync && .venv/bin/academicguard migrate                 # applies 0004
.venv/bin/uvicorn ag_api.main:create_app --factory --reload
.venv/bin/celery -A ag_worker.main worker --loglevel INFO
cd apps/web && npm ci && npm run dev                       # http://localhost:3000 (proxies /api to :8000)
```

Tests: `.venv/bin/pytest -q`; `cd apps/web && npm test`; E2E: FRONTEND.md §6.
