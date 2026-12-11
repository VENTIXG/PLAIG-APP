# Frontend

Written in Phase 4; §8 describes the additions of version 0.9.0.

The web application in `apps/web` is the teacher-facing interface of AcademicGuard. It is a client
of the FastAPI backend and shows only what the API returns: every figure, status and passage on screen
comes from a stored database record or an analysis result produced by the backend. The frontend
computes no scores and keeps no copy of any scoring rule.

## 1. Stack

| Part | Choice |
|------|--------|
| Framework | Next.js 16 (App Router, Turbopack build, `output: "standalone"`) |
| UI | React 19, Tailwind CSS 4 with design tokens in `app/globals.css` (DESIGN_SYSTEM.md) |
| Data | `@tanstack/react-query` 5; typed client `lib/api.ts`; types generated from the OpenAPI schema |
| Icons / font | `lucide-react`; Commissioner variable font (self-hosted via `@fontsource-variable`, Latin + Greek) |
| Tests | Vitest (unit), Playwright (end-to-end against the real stack, §6) |

The browser talks only to its own origin. `next.config.ts` rewrites `/api/*` to `AG_API_ORIGIN`
(default `http://localhost:8000`), so the HttpOnly session cookie and the CSRF cookie stay
first-party. Response headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`.

## 2. Typed API client

* `npm run gen:api` dumps the backend's OpenAPI document (`.venv/bin/python`, no server needed) and
  regenerates `lib/api-schema.ts` with `scripts/gen-api-types.mjs`. `lib/types.ts` re-exports the
  schemas the pages use under short names. A schema change in the backend therefore shows up as a
  TypeScript error in the frontend.
* `lib/api.ts`: `api<T>(path, {method, json})` adds the `X-CSRF-Token` header on unsafe methods,
  parses the backend's error envelope into `ApiError {status, code, message, details, requestId}`,
  and never logs request or response bodies. `uploadFile` / `uploadDocument` use XHR for real upload
  progress. `downloadFile` saves an export with a sanitized file name.
* `lib/queries.ts`: one hook per resource (documents, runs, matches, revisions, AI results, classrooms,
  repositories, models, preferences, overview, capabilities…). Long document texts are fetched in
  chunks of 200,000 code points (cap 3,000,000) and matches in pages of 500 (cap 5,000); truncation is
  shown to the user, never hidden.
* `lib/query.tsx`: a 401 on any request sends the user to `/login?expired=1&next=…`.

## 3. Routes

Navigation is built from the user's permissions (`lib/session.tsx → permissionsOf`): teachers see
the workspace, teaching, analysis and reporting groups; institution admins also see Users, Model
management, Evaluation, Providers, Health, Audit and Privacy; platform admins also see Institutions.
Hiding a link is a convenience only: every page calls the API, and the API enforces authorization
(out-of-scope objects are 404).

| Route | Purpose |
|-------|---------|
| `/login` | Sign-in (no public registration). Language switch. `?expired=1`, `?signedout=1` notices. |
| `/` | Overview: counts from `GET /overview` (date range and classroom filters), recent documents, capability indicators, system status. No scores, rankings or risk figures. |
| `/analyses/new` | Five-step wizard (document → analyses → scope → review → start), see TEACHER_WORKFLOW.md. |
| `/analyses/batch` | Batch upload with duplicate detection, per-file progress, cancel/retry, filters, CSV export. |
| `/documents` | Analysis history (all accessible documents, classroom filter, paging, delete). |
| `/documents/[id]` | Report: document viewer plus tabs Overview, AI writing, Similarity, Translated similarity, Integrity, Analysis coverage, Model information, Teacher review (REPORTING.md). |
| `/classrooms`, `/classrooms/[id]` | Classrooms; assignments with submissions, batch similarity and default exclusions; pseudonymous students; documents. |
| `/assignments`, `/students` | Cross-classroom lists. |
| `/repositories`, `/repositories/[id]`, `/repositories/search` | Source repositories, sources (upload, reindex, delete), full-text source search. |
| `/similarity`, `/ai-writing`, `/compare` | Entry points: pick a document and open its report tab, or compare chosen documents with each other. |
| `/reports` | Bulk CSV/JSON summaries and per-document PDF exports. |
| `/models`, `/models/[id]` | Registered AI-writing models and model cards (stored evaluation evidence only). |
| `/settings` | Theme, language, display name, analysis defaults, retention default, password, notifications (none), external providers (read-only). |
| `/admin/*` | Users, institutions, model management, evaluation, providers, health, audit events, privacy/retention. |

## 4. State conventions

* **Loading / empty / error** states exist for every query (`Loading`, `Empty`, `ErrorNote` in
  `components/ui.tsx`). Errors show the backend's message and request ID; "Try again" re-runs the query.
* **Toasts** appear only after a real, successful server action (saved, deleted, recalculated…).
* **Error boundaries** (`components/ErrorBoundary.tsx`) wrap the shell and the report tabs; a crash in
  one tab does not take down the report.
* **Modals** (`components/overlay.tsx`): native `<dialog>` with focus trapping by the browser, Escape to
  close, focus returned to the opener, `aria-labelledby` the title. Destructive actions use
  `ConfirmDialog` and name what will be deleted.
* **Unavailable means unavailable.** Components never substitute a number: an AI result without a
  figure shows its status, reason code and "No percentage is shown. An unavailable analysis is not a
  result of 0%."; translated similarity shows its status code only.
* **Offsets.** The backend stores layer-B offsets in Unicode code points; JavaScript strings are
  UTF-16. `lib/highlights.ts` converts in both directions (`toUtf16Spans`, `toCodePoint`), so
  highlights and selected passages are exact for Greek, polytonic text and characters outside the BMP.
  Unit tests cover this.

## 5. Internationalisation

`lib/i18n/en.ts` and `lib/i18n/el.ts` hold every interface string (the Greek file is typed against the
English one, so a missing key is a compile error). `tests/i18n.test.ts` checks key parity, non-empty
values, identical `{placeholders}`, untranslated strings and a list of banned verdict words
("cheat", "guilty", "plagiarist", their Greek equivalents…). The interface language is stored on the
user (`PATCH /me preferred_language`) and only changes labels: analyses, figures and exports are the
same in both languages (the PDF export takes a separate label-language parameter). Dates and numbers use
`Intl` for the chosen locale.

## 6. Tests

### Unit (Vitest)

`cd apps/web && npm test`: API error parsing, formatting, highlight offset conversion (Greek, emoji,
combining marks), AI headline logic, i18n parity and wording, security helpers (`safeExternalUrl`,
`sanitizeFilename`, `filenameFrom`).

### End-to-end (Playwright, real stack)

`apps/web/e2e/*.spec.ts`, run by `scripts/e2e.sh`. No request is intercepted or mocked: the browser
drives the built Next.js app, which proxies to the FastAPI server, a real Celery worker processes
uploads and analyses, and PostgreSQL/Redis hold the state. The script:

1. drops and recreates a throw-away database whose name must end in `_e2e`, migrates it, and runs
   `tests/e2e/seed.py`, which creates two institutions, six accounts with random passwords and
   synthetic test files, and registers the **TEST FIXTURE** AI model from
   `tests/fixtures/ai_models.py`. That model reacts only to an artificial marker token; it is not a
   detector and exists only so the AI-writing plumbing (results, suppression, model metadata) can be
   exercised end to end. It is registered only in the E2E database;
2. starts the API (`:8000`), a Celery worker and `next start` (`:3000`);
3. runs `npx playwright test --trace off` and stops the servers.

```bash
cat > /tmp/e2e.env <<'EOF'
export AG_DATABASE_URL=postgresql+psycopg://academicguard:<password>@localhost:5432/academicguard_e2e
export AG_REDIS_URL=redis://localhost:6379/5
export AG_STORAGE_ROOT=$PWD/var/e2e/storage
export AG_AI_MODEL_DIR=$PWD/var/e2e/models
export AG_SECRET_KEY=<random>
export AG_COOKIE_SECURE=false
export AG_JOB_DISPATCH=celery
export AG_AI_REPORT_SUPPRESS_BELOW_PERCENT=50
export AG_LOGIN_MAX_FAILURES_PER_IP=1000
export AG_ALLOW_TEST_FIXTURE_MODELS=true   # E2E only: lets the seed register the TEST FIXTURE model
EOF
(cd apps/web && npm run build)
E2E_ENV_FILE=/tmp/e2e.env scripts/e2e.sh
```

The UI audit screenshots (docs/UI_AUDIT.md) come from `e2e/z-audit.spec.ts`, which runs only with
`E2E_AUDIT=1`. The executed results are in `docs/test-results/phase4-e2e.txt` and (Phase 5, 33 tests,
projects desktop / mobile / tablet, plus `phase5.spec.ts`: CSP, keyboard sign-in, redirect guard, Operations
panel) `docs/test-results/phase5-e2e.txt`.

## 7. Known limits

* The viewer shows the stored extracted text (layer B), not a pixel rendering of the PDF or DOCX. Page
  navigation uses the stored page ranges; DOCX is shown as structured paragraphs. The original file can
  be downloaded. There is no API for the normalized text, so the "normalized" view is not offered.
* The wizard and the batch page request analyses from the browser after processing completes. If the
  page is closed before that, processing still finishes on the server, but the analyses must be
  requested from the report (one click). A server-side "analyse after processing" option is a Phase 5
  candidate.
* Search inside the viewer folds accents and case (Greek tonos, dialytika) and maps hits back to exact
  offsets.

## 8. Version 0.9.0 additions

* **Installable web app (PWA).** `app/manifest.ts`; icons generated from the logo geometry by
  `scripts/generate_icons.py` (`app/icon.svg`, `app/apple-icon.png`, `app/favicon.ico`, `public/icons/`);
  `public/sw.js`, registered by `components/Pwa.tsx` as `/sw.js?v=<build tag>` in production over HTTPS (or
  localhost); `public/offline.html`; `app/version.json/route.ts`; helpers in `lib/pwa.ts`. The service worker
  keeps only the offline page, the icons and the build's static files (caches `ag-shell-<build tag>` and
  `ag-static-v1`). It never stores pages, API responses, documents or reports, and analysis does not work
  offline. Users and administrators: docs/CROSS_PLATFORM_INSTALLATION.md.
* **Update notice.** An open tab compares its build tag with `/version.json` every 10 minutes, when it becomes
  visible and when the device is back online. When the server runs a newer build it shows "A new version of
  AcademicGuard is available." with a Reload button. The build tag is derived from the version and
  `AG_BUILD_ID` at build time (`next.config.ts`).
* **Settings → App on this device**: install button or per-browser instructions, the versions in use
  (`GET /system/about`) and what the app keeps on the device.
* **Password reset**: `/reset-password` reads the single-use token from the URL fragment and removes it from the
  address bar (`lib/resetToken.ts`); administrators issue links from Admin → Users (docs/ADMIN_GUIDE.md).
* **Upload limits**: the upload screens check the file size against `GET /system/limits` before sending and
  name the limit (`lib/files.ts`).
* **Language buttons** on the public pages (`components/LanguageToggle.tsx`) with accessible names that contain
  the visible text ("EN (English)", "ΕΛ (Ελληνικά)").

Tests added: Vitest `files.test.ts`, `reset-token.test.ts`, `pwa.test.ts` (10 files, 54 tests in total);
Playwright `09-production-readiness.spec.ts` (a PDF over 10 MB through the web origin, reset links),
`10-accessibility.spec.ts` (axe-core through `@axe-core/playwright` on the public and signed-in pages in both
themes, docs/ACCESSIBILITY.md) and `11-pwa.spec.ts` (manifest, Chromium installability check, cache contents,
update check, offline behaviour). `scripts/e2e.sh` can create its database through `E2E_PG_ADMIN_URL` instead
of `sudo -u postgres` (used by CI). Executed results: `docs/test-results/v0.9.0-e2e.txt` (46 passed).
