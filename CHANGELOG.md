# Changelog

All notable changes to AcademicGuard AI. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/). Versions below 1.0.0 are releases for pilot
deployments: interfaces may still change between minor versions (see docs/GITHUB_RELEASE_GUIDE.md).

## [Unreleased]

### Added

- **AI-writing detection research and a second model family, `aidetect-2` (not validated).**
  - Research: a search of recent public datasets, with a focus on Greek (docs/AI_DETECTION_RESEARCH.md).
  - Data: new dataset manifests for Greek civics Q&A, DemosQA, GreekReddit, SciPar, tagengo GPT-4, the 2026
    dropslop AI essays and PERSUADE 2.0.
  - Code: token statistics of an open Greek-capable model pair (`ag_ai_detection.lmstats`) and the
    `ml/pipeline/aidetect2.py` pipeline, with criteria pre-registered in `ml/evaluation/criteria-aidetect-2.json`.
  - Result: neither language passed. The share of human text flagged was low on test data (Greek 0.37 %,
    English 0.28 %, student essays 0.39 %). Recall was below the 50 % minimum: 26.2 % in Greek, 40.3 % in English,
    and 3.5 % on 2026 AI essays (docs/AI_DETECTION_EVALUATION.md §6). No model was registered.
  - Unchanged: the application still shows no AI-writing percentage.

## [0.9.0] - 2026-12-11

First versioned release. It contains the five development phases (document management, similarity against
the installation's own repositories, the AI-writing engine without a validated model, the teacher interface,
and the Phase 5 hardening) and the production-readiness audit recorded in docs/FULL_CODEBASE_AUDIT.md and
docs/BUGS_AND_FIXES.md. Status of every subsystem: docs/FINAL_PROJECT_STATUS.md.

### Added

- **Password recovery.** Institution and platform administrators create a single-use password-reset link for
  a member (Admin > Users > Reset password, or `POST /institutions/{id}/members/{user_id}/password-reset`);
  the member sets a new password on `/reset-password` (`POST /auth/password-reset`). Links expire after
  `AG_PASSWORD_RESET_TTL_HOURS` (default 24), are stored only as SHA-256 hashes, and using one signs the
  account out everywhere. Server operators can do the same with `academicguard reset-password`. No e-mail is
  sent: the administrator passes the link on. Migration `0005` adds the `password_reset_tokens` table.
- **Installable web app (PWA)**: web app manifest, icons (including maskable and Apple touch icons), a
  service worker that stores only the build's static files, the icons and an offline page, never pages,
  API responses, documents or reports; a notice when the device is offline; an "update available" notice
  when the server runs a newer build; an "App on this device" panel in Settings with installation help per
  browser and the interface and server versions. Analyses always need the server: nothing works offline
  except the offline page.
- The upload screens check the file size against the server's limit before uploading
  (`GET /system/limits`), and Settings shows the server version (`GET /system/about`).
- Language switch (English / Ελληνικά) on the sign-in and password-reset pages.
- **Windows app** (`desktop/`, docs/WINDOWS_APP.md): an Electron app with an NSIS installer
  (`AcademicGuard-Setup.exe`, unsigned) that either opens an institution's server or runs the whole system
  on one PC without Docker or Redis. One-PC mode bundles relocatable Python with the backend, PostgreSQL,
  Tesseract with Greek and English data, and the web server, all on 127.0.0.1. The first administrator's
  password is chosen at first start; the server secret and database password are generated per installation
  and encrypted with the Windows user's key. The database is backed up before every update. Updates come from
  GitHub Releases. The CI job *Windows* builds the installer, installs it silently and runs the app end to
  end, and the release workflow attaches that installer and `latest.yml` to the draft release.
- **Job queue in PostgreSQL** (`AG_BROKER_URL=sqla+postgresql+psycopg://…`, kombu's SQLAlchemy transport) as an
  alternative to Redis; used by the Windows app's one-PC mode. Unset, the queue stays on `AG_REDIS_URL`.
  Health and readiness checks and the queue depth in `/system/operations` work with either broker.
- **Extraction sandbox on Windows**: the extraction process runs in a Job Object with a per-process memory
  limit and a CPU-time limit; closing the job ends the process and everything it started.
- `python -m ag_core` runs the administration CLI without the `academicguard` launcher.
- `academicguard --version`; one version number for the API, the worker, the CLI and the web app.
- Continuous integration (`.github/workflows/ci.yml`): lint, version check, migrations (upgrade, drift check,
  downgrade, upgrade), all Python tests on PostgreSQL and Valkey, dependency vulnerability audits (pip-audit,
  npm audit), web typecheck, unit tests and production build, a check that the web API types match the
  backend, the Playwright suite against the real stack, the Docker images with the Compose acceptance test,
  the release files, and a committed-secret scan (gitleaks) of the whole history. The Docker job also checks
  that the backend image reads a scanned Greek and English page with OCR. Steps that only download packages
  are retried; tests are never retried.
- Release workflow (`.github/workflows/release.yml`) for `v*` tags: runs the whole CI, checks the tag against
  the version and this changelog, acceptance-tests the images it then publishes to the GitHub Container
  Registry, and creates a draft GitHub release with the source archive, CycloneDX SBOMs and SHA256SUMS.
  `scripts/release.py` does the same checks and builds the same files locally. Dependabot configuration for
  Python, npm, Docker base images and GitHub Actions; it does not propose new major versions of Python,
  Node.js, `@types/node` or TypeScript, which are changed deliberately.
- `AG_BACKEND_IMAGE` and `AG_WEB_IMAGE` select published images instead of a local build.
- End-to-end tests for files above 10 MiB, the password-reset flow, the PWA (manifest, icons, Chromium
  installability, service-worker cache contents, offline and update notices) and automated accessibility
  checks (axe-core, WCAG 2.2 A/AA rules) of every page in the light and dark themes.

### Fixed

- **OCR with a language-data folder of its own.** Tesseract was asked for TSV output through its `tsv` config
  file, which only a system installation has (`tessdata/configs`). With a bundled language folder (the Windows
  app, or any `TESSDATA_PREFIX` without `configs`) it printed plain text instead, and scanned pages ended as
  "no extractable text". TSV is now requested with `-c tessedit_create_tsv=1`. The Linux extraction sandbox
  also passes `TESSDATA_PREFIX` on, so it uses the language data that the OCR capability check reported.

- **Uploads larger than 10 MB failed** when made through the web address (the normal way): the web server's
  proxy cut request bodies at 10 MB and the request ended with an error after 30 seconds. The proxy limit is
  now `AG_PROXY_MAX_BODY_MB` (MiB, default 110, slightly above the 100 MiB upload maximum), the same value
  that the institutional TLS proxy uses. (B1, high)
- **Sign-in protection and audit addresses saw one client.** Behind the web container every request
  appeared to come from that container, so the per-address sign-in limit applied to all users together and
  the hashed client addresses in the audit log were all the same. The API now uses the forwarded client
  address, and trusts it only from the private Compose network (`AG_DOCKER_SUBNET`). (B2)
- No way to recover a forgotten password (see Added). (B3)
- Unsafe settings were accepted in production (cookies without `Secure`, test-fixture models allowed, job
  dispatch disabled, a wildcard CORS origin with credentials, a non-PostgreSQL database): the API and the
  worker now refuse to start with them and say which setting to change. (B4)
- The interactive API documentation, which loads scripts from a public CDN, was served in production; it is
  now off unless `AG_API_DOCS_ENABLED=true`. (B5)
- Changing a member's account status applied the change before checking that the user belonged to the
  institution in the address; the check now comes first. (B6)
- Settings in `.env` other than the database password and the secret key (upload limits, retention, source
  providers, rate limits, CORS, …) did not reach the containers; they now do, while the wiring of the
  services (database, broker, storage path) cannot be overridden by mistake. (B9)
- The language buttons' accessible names did not contain their visible text (WCAG 2.5.3). (B10)
- Version `0.1.0` was hard-coded in several places, and the browser showed no icon (B7, B8).

### Changed

- The upload limit of the institutional TLS proxy (Caddy) is expressed in MiB, like the web proxy.
- `scripts/e2e.sh` can create its database through a URL (`E2E_PG_ADMIN_URL`) instead of `sudo`.

### Upgrade notes (from a Phase 5 installation)

1. Back up first: `scripts/backup.sh --compose --quiesce <dir>` (docs/BACKUP_RESTORE.md).
2. Review `.env`: every `AG_*` value in it now reaches the containers. Remove values meant for local
   development (for example `AG_ENVIRONMENT=development` or `AG_COOKIE_SECURE=false`) from a production `.env`.
3. The Compose network now has a fixed subnet (`AG_DOCKER_SUBNET`, default `172.30.255.0/24`). Recreate the
   network once: `docker compose down` (without `-v`, which would delete the data) and
   `docker compose up -d --build`. The `migrate` service applies migration `0005` automatically. Do not skip
   `down`: with `up -d` alone Compose recreates the network but re-attaches the database and queue containers
   without their service names, and `migrate` stops with "failed to resolve host 'postgres'". If that
   happened, run `docker compose down` and `docker compose up -d`; no data is lost. (B11)
4. If you changed `AG_MAX_UPLOAD_BYTES` above about 104 MiB, set `AG_PROXY_MAX_BODY_MB` accordingly and
   rebuild the web image (it is a build-time setting).

### Known limitations

- No AI-writing model has passed validation: AI-writing results stay `AI_MODEL_UNAVAILABLE` (docs/MODEL_CARD.md).
- Internet, publisher and translated or semantic matching are not available.
- The automated browser tests run in Chromium (desktop, and phone and tablet viewports by emulation); other
  browsers and real devices were not tested. Full list: docs/KNOWN_LIMITATIONS.md.
- Published container images are linux/amd64 only. No native desktop or mobile packages are published.
