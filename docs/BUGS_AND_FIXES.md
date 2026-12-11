# Bugs and fixes (production-readiness audit, version 0.9.0)

Every finding of the audit in docs/FULL_CODEBASE_AUDIT.md, with how it was found, its cause, the fix and the
evidence. Severity scale: **Critical** (data loss, a security breach or a total outage likely), **High** (a
core function fails or any user can deny service to others), **Medium** (a needed function is missing, or a
safety net is absent), **Low** (limited impact or hygiene). No Critical issue was found.

| ID | Severity | Area | Finding | Status |
|---|---|---|---|---|
| B1 | High | Web proxy | Uploads larger than 10 MB failed through the web address | Fixed, verified |
| B2 | High | Security, availability | Behind the web container the API saw one client address for everybody | Fixed, verified |
| B3 | Medium | Accounts | No way to recover a forgotten password | Fixed, verified |
| B4 | Medium | Configuration | Unsafe settings were accepted in production | Fixed, verified |
| B9 | Medium | Deployment | Settings in `.env` did not reach the containers | Fixed, verified |
| B5 | Low | Security | Interactive API documentation (CDN scripts) served in production | Fixed, verified |
| B6 | Low | Admin API | Member status changed before the institution check | Fixed, verified |
| B7 | Low | Web | No icons or manifest; not installable | Fixed, verified |
| B8 | Low | Release | Version `0.1.0` hard-coded in several places | Fixed, verified |
| B10 | Low | Accessibility | Language buttons' accessible names lacked their visible text | Fixed, verified |
| B11 | Low | Deployment | Upgrading from Phase 5 with `up -d` alone stops at the migration step | Documented (Compose behaviour), verified |

Result files are in `docs/test-results/` (prefix `v0.9.0-`); the overall record is docs/TEST_RESULTS.md §v0.9.0.

## B1 (High) — uploads larger than 10 MB failed through the web address

* **Symptom.** A 17,332,626-byte PDF uploaded straight to the API (`:8000`) returned 201 in 0.2 s; the same
  upload through the web origin (`:3000`, the address users use) returned HTTP 500 after 30.1 s. The web log
  said "Request body exceeded 10MB". The API accepts up to 100 MiB, so files between 10 MB and 100 MiB could
  never be uploaded in normal use, and the user waited 30 s for an unexplained error.
* **Cause.** Next.js 16 buffers request bodies that its rewrite proxy forwards and cuts them at
  `experimental.proxyClientMaxBodySize`, default 10 MB. Nothing configured it.
* **Fix.** `apps/web/next.config.ts` sets the limit from `AG_PROXY_MAX_BODY_MB` (MiB, build time, default 110,
  i.e. the API maximum plus room for multipart overhead); the web Dockerfile, both Compose files and the
  Caddyfile use the same setting and default (Caddy now in MiB as well). The upload screens check the size
  against `GET /system/limits` before sending and say what the limit is (`apps/web/lib/files.ts`).
* **Evidence.** E2E "a PDF larger than 10 MB uploads through the web origin and is analysed" (12,023,084-byte
  PDF, 2 pages, 600 words); unit test `test_upload_limit_is_the_same_in_the_api_the_web_proxy_and_caddy`;
  Vitest `files.test.ts`; Docker institutional profile: the 17,332,626-byte PDF through Caddy and the web
  proxy (`v0.9.0-docker-institutional.txt`).

## B2 (High) — the API saw the web container's address for every user

* **Symptom.** In the Docker deployment every request reached the API from the web container. The sign-in
  protection that blocks an address after 30 failed sign-ins in 15 minutes therefore counted *all* users as
  one address: anyone could block sign-in for the whole institution with 30 wrong passwords. The hashed
  client addresses in the audit log were all identical.
* **Cause.** The Next.js rewrite proxy adds no `X-Forwarded-For` (it passes on one that it receives), and
  uvicorn trusted forwarded headers only from 127.0.0.1. Probe: an echo server behind the proxy saw peer
  127.0.0.1 and only `x-forwarded-host`; a client-sent `X-Forwarded-For` passed through unchanged.
* **Fix.** The Compose network has a fixed subnet (`AG_DOCKER_SUBNET`, default `172.30.255.0/24`) and the API
  trusts forwarded addresses only from it (`FORWARDED_ALLOW_IPS`, uvicorn `--proxy-headers`). Caddy replaces
  any client-sent `X-Forwarded-For` with the address it sees. The web and API ports stay bound to 127.0.0.1.
  docs/PRODUCTION_DEPLOYMENT.md §4 states the requirement for any other reverse proxy.
* **Evidence.** Unit test `test_api_trusts_forwarded_addresses_only_from_the_compose_network`; Docker
  institutional profile: the hash recorded for a failed sign-in equals the hash of the address Caddy saw,
  also when the client sends a forged `X-Forwarded-For` (`v0.9.0-docker-institutional.txt`).
* **Residual risk.** A client that can reach the web port directly could still send a forged header; the
  port is bound to 127.0.0.1, so only processes on the server itself can. Documented, accepted.

## B3 (Medium) — no password recovery

* **Symptom.** A user who forgot a password had no way back: no reset by an administrator, no CLI command,
  nothing documented. Public self-service by e-mail is deliberately absent (no mail server is assumed).
* **Fix.** Single-use reset links issued by an institution administrator for a member of that institution (or
  by a platform administrator), or by the operator with `academicguard reset-password --email …`. Tokens
  are random 256-bit values, stored only as SHA-256 hashes (migration `0005`, table `password_reset_tokens`,
  `ON DELETE CASCADE` from users), expire after `AG_PASSWORD_RESET_TTL_HOURS` (24), replace earlier links,
  and are consumed on use. Completing a reset signs the account out everywhere and clears the failed sign-in
  counter. The token travels in the URL fragment (never sent to the server in the page request) and is removed
  from the address bar on arrival. Administrators cannot reset their own password this way
  (`SELF_PASSWORD_RESET`); unknown, used and expired links get the same answer (`PASSWORD_RESET_INVALID`).
* **Evidence.** `tests/integration/test_password_reset.py` (7 tests: single use and sign-out everywhere;
  unknown/replaced/expired links indistinguishable; weak password refused and link still usable; deactivated
  account; out-of-scope members and platform admins get 404; lock cleared; CLI link works; Greek
  passwords); Vitest `reset-token.test.ts`; E2E "an administrator issues a single-use reset link…".

## B4 (Medium) — unsafe production settings were accepted

* **Symptom.** With `AG_ENVIRONMENT=production` the API started with `AG_COOKIE_SECURE=false`, with
  test-fixture models allowed, with job dispatch disabled, with a wildcard CORS origin (with credentials) or
  with a non-PostgreSQL database URL.
* **Fix.** `Settings.startup_problems()` / `validate_startup()` in `packages/core/ag_core/config.py`, called by
  the API and the worker at start: they refuse to start and list every problem.
* **Evidence.** `test_production_refuses_unsafe_settings_at_startup`,
  `test_safe_production_settings_and_development_defaults_start`,
  `test_production_startup_refuses_unsafe_cookie_setting`.

## B9 (Medium) — settings in `.env` did not reach the containers

* **Symptom.** `docker-compose.yml` passed a fixed list of eight variables to the backend containers. Upload
  limits, retention, rate limits, providers and CORS set in `.env` were silently ignored. Probe:
  `docker compose config` with `AG_MAX_UPLOAD_BYTES` and `AG_DEFAULT_RETENTION_DAYS` in `.env` showed neither
  in the api or worker environment.
* **Fix.** `env_file: .env` (optional) on migrate, api, worker and beat; the service wiring (database URL,
  broker, storage path) is set in `environment` and wins, so a development value in `.env` cannot move the
  data out of the volume. `.env.example` now lists every setting with a valid example.
* **Evidence.** `test_settings_in_dot_env_reach_every_backend_container`,
  `test_env_example_lists_every_setting_with_a_valid_example`; `docker compose config` on a copy with a `.env`.

## B5 (Low) — interactive API documentation in production

* **Fix.** `/api/v1/docs` and `/api/v1/openapi.json` are off when `AG_ENVIRONMENT=production` unless
  `AG_API_DOCS_ENABLED=true` (the Swagger page loads scripts from a public CDN, which the web CSP forbids).
* **Evidence.** `test_interactive_docs_and_schema_are_not_served_in_production`,
  `test_api_docs_are_off_in_production_unless_enabled`.

## B6 (Low) — member status changed before the institution check

* **Symptom.** `PATCH /institutions/{id}/members/{user_id}` applied and committed `account_active` before
  checking that the user belonged to the institution in the address, then answered with an error. A platform
  administrator (the only role that can reach other institutions) could change an account through the wrong
  institution's address, and the audit event named the wrong institution.
* **Fix.** The membership is looked up first (`accounts.get_membership`); out of scope is 404 and nothing changes.
* **Evidence.** `test_member_update_checks_the_institution_before_changing_anything`.

## B7 (Low) — no icons, no manifest

* **Fix.** The installable web app of docs/CROSS_PLATFORM_INSTALLATION.md: icons generated from the logo
  geometry (`scripts/generate_icons.py`), manifest, service worker, offline page, update notice.
* **Evidence.** `apps/web/e2e/11-pwa.spec.ts` (6 tests, including Chromium's installability check with a
  control) and `apps/web/tests/pwa.test.ts` (7 tests).

## B8 (Low) — version hard-coded

* **Fix.** One version (0.9.0) in `pyproject.toml`, `uv.lock`, `package.json` and `package-lock.json`; the
  API, worker and CLI read it from the package metadata (`academicguard --version`, `GET /system/about`),
  the web app from `package.json` at build time.
* **Evidence.** `test_one_version_everywhere`; `scripts/release.py check` in CI.

## B10 (Low) — language buttons' accessible names

* **Symptom.** axe-core reported `label-content-name-mismatch` (serious) on every page: the buttons show "EN"
  and "ΕΛ" but were named "English" and "Ελληνικά", so speech-input users saying "click EN" could not
  activate them (WCAG 2.5.3 Label in Name).
* **Fix.** Accessible names "EN (English)" and "ΕΛ (Ελληνικά)".
* **Evidence.** `apps/web/e2e/10-accessibility.spec.ts`: first run 3 failed with this rule only; after the
  fix 0 violations on every page in the light and dark themes.

## B11 (Low) — upgrading with `up -d` alone stops at the migration step

* **Symptom.** In the upgrade test, a Phase 5 stack with data was upgraded by running `docker compose up -d` with
  the 0.9.0 files, without `down` first. Compose stopped every container and recreated the network. Then
  `migrate` exited 1 with "failed to resolve host 'postgres'", and the API, worker, beat and web were not
  started. Running `docker compose down` and then `up -d` finished the upgrade, and every record created
  before it was intact.
* **Cause.** The B2 fix changed the network's subnet setting, so Compose has to recreate the network. It
  re-attaches the containers whose own configuration did not change (postgres, redis) without their
  service-name alias. After that, the name `postgres` no longer resolves.
  A two-container Compose project shows the same thing (Docker Compose v5.7.1, Engine 29.9.3). After the subnet
  change, the unchanged container's aliases went from `[netalias-a-1 a]` to `[]`, and the other container
  could no longer resolve `a`. This is how Compose behaves; this project's code cannot change it.
* **Fix.** Documentation. The CHANGELOG upgrade notes, docs/PRODUCTION_DEPLOYMENT.md §7 and §8 and
  docs/TROUBLESHOOTING.md now say to run `down` (never `down -v`) before `up -d` when upgrading from Phase 5 or
  changing `AG_DOCKER_SUBNET`. They also say how to recover.
* **Evidence.** `v0.9.0-docker-upgrade.txt`: the failure, the recovery and the data check after it, the
  reproduction, and the two-container check.

## Defects caught in this work's own changes (before release)

| What | Caught by | Fixed |
|---|---|---|
| The Greek text of the reset-link dialog had one `{name}` placeholder where the English had two | existing i18n test (placeholders must match) | Greek text corrected |
| Caddy's limit used MB (10^6) while the web proxy used MiB | review while writing the consistency test | Caddy uses MiB; the test checks the unit |
| `.env.example` examples that would not parse as their setting's type | new test `test_env_example_lists_every_setting_with_a_valid_example` | valid examples |
| The E2E script swallowed database errors when recreating its database | review while adding `E2E_PG_ADMIN_URL` | errors now stop the run |
| `scripts/docker_acceptance.sh` ran the acceptance test with the system `python3`, which has neither `httpx` nor the project's packages (the test reads the exported PDF with `ag_docproc`), so the CI and release Docker jobs would have failed | the first local runs of the script (`v0.9.0-docker-clean-acceptance.txt`, runs 1 and 2) | the script uses the repository's `.venv` (or `AG_ACCEPTANCE_PYTHON`) and checks both imports before starting anything; both workflows run `uv sync --frozen` first |
| The Docker job built the backend image with OCR, but nothing checked that OCR works inside the image | review of what each CI job actually verifies | before starting the stack, `docker_acceptance.sh` runs a scanned Greek and English page through OCR inside the image; with `AG_REQUIRE_OCR=1`, set in CI and in the release workflow, an image without OCR fails the job (`v0.9.0-docker-clean-acceptance.txt`, runs 5 and 6) |
| The first two CI secret scans failed on two findings that are not secrets, and did not say where they were | the first CI runs on GitHub | the scan now prints rule, file, line, commit and fingerprint, never the value. `.gitleaksignore` lists the two findings by fingerprint: a synthetic token in a unit test, and a variable name in the acceptance script. The first version of that file quoted the second line in a comment and was flagged in turn (third CI run). The comment was reworded and its fingerprint added; a local gitleaks v8.28.0 scan of the history then found nothing (`v0.9.0-secret-scan.txt`) |
| Dependabot's first run proposed Node.js 25 (not an LTS line), Python 3.13 (the project uses 3.12), `@types/node` 26 and TypeScript 7 | the first Dependabot run on GitHub | `ignore` rules in `.github/dependabot.yml`. Dependabot then closed those four pull requests itself ("no longer being updated by Dependabot") |
| One E2E run failed before any test ran: while it installed the browser's system libraries, the runner's apt source `packages.microsoft.com` answered 403 | CI of a Dependabot pull request; the other run of the same commit passed | the two download-only steps are retried up to three times (`scripts/ci/retry.sh`). Tests are never retried |

## Not fixed (accepted or outside the code)

* No AI-writing model has passed validation; this is the documented evidence-based status, not a defect
  (docs/AI_DETECTION_EVALUATION.md).
* Firefox, Safari and real phones and tablets are not covered by automated tests (docs/CROSS_PLATFORM_INSTALLATION.md §C).
* The residual risk of B2 (forged header by a process on the server itself).
* Repository settings that only the owner can change (licence, branch protection, security features):
  docs/GITHUB_RELEASE_GUIDE.md §2.
