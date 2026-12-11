# Troubleshooting

Each entry was met during development, the Phase 5 audit or the 0.9.0 work unless marked otherwise.

| Symptom | Cause | Fix |
|---|---|---|
| `docker compose up` stops with "set POSTGRES_PASSWORD in .env" / "set AG_SECRET_KEY" | Missing secrets (there are no defaults by design) | Fill `.env` (INSTALLATION.md §2) |
| API exits at start: secret key required / too short | `AG_SECRET_KEY` missing or < 32 characters in production | Generate a long random value |
| API or worker exits at start with "Invalid configuration:" and a list | An unsafe production setting: `AG_COOKIE_SECURE=false`, a `*` CORS origin, a non-PostgreSQL database, `AG_ALLOW_TEST_FIXTURE_MODELS=true`, `AG_JOB_DISPATCH=none` | Change each listed setting in `.env`, then `docker compose up -d` |
| `up` fails with "invalid pool request: Pool overlaps with other one on this address space" | Another network on the host uses the Compose subnet (`172.30.255.0/24` by default) | Set `AG_DOCKER_SUBNET` in `.env` to a free private range, then `docker compose down` and `docker compose up -d` |
| After an upgrade, `up -d` stops with `service "migrate" didn't complete successfully: exit 1`; `docker compose logs migrate` shows "failed to resolve host 'postgres'" | The network was recreated (new subnet setting) without `down`; Compose re-attached the database and queue without their service names (BUGS_AND_FIXES.md B11) | `docker compose down` (never `-v`), then `docker compose up -d`; no data is lost |
| A setting in `.env` has no effect | Before 0.9.0 only eight variables reached the containers (B9). `AG_PROXY_MAX_BODY_MB` and `AG_BUILD_ID` are web build-time settings | Upgrade; run `docker compose up -d` after editing `.env`; rebuild the web image for build-time settings |
| `docker build` fails with certificate errors (pip, uv, npm) | TLS-intercepting proxy | Pass the proxy CA as the `extra_ca` BuildKit secret (INSTALLATION.md §2) |
| `docker build` fails on `apt-get` (e.g. HTTP 405) | apt mirror blocked by a proxy | Use a reachable mirror, or `--build-arg INSTALL_OCR=false` (OCR then reported unavailable) |
| Login works in the browser on `http://localhost` but scripts get 401 | Session cookie is `Secure`; HTTP clients other than browsers drop it on plain HTTP | Use HTTPS (institutional profile), or for local scripts only set `AG_COOKIE_SECURE=false` |
| Documents stay "Queued" | No worker, or the broker is down | Operations panel → workers responding; `docker compose logs worker`; `academicguard recover-jobs` |
| A job shows "Processing" for a long time | Worker killed mid-job | Beat re-queues stale jobs every minute (heartbeat timeout `AG_JOB_STALE_AFTER_SECONDS`); or run `recover-jobs` |
| `/ready` returns 503 with `schema: migration_required` | Migrations not applied | `docker compose run --rm api academicguard migrate` |
| Scanned PDF reports 0 words / `NO_EXTRACTABLE_TEXT` | OCR not installed or disabled | Build with OCR (`INSTALL_OCR=true`), `AG_OCR_ENABLED=true`; capability `OCR_AVAILABLE` must be listed |
| Upload rejected `EXTENSION_MISMATCH` / `MIME_MISMATCH` | File content does not match its extension | Save the file in its real format |
| Upload rejected `PASSWORD_PROTECTED` | Encrypted PDF/DOCX | Ask for an unprotected copy |
| Upload rejected with HTTP 413 `FILE_TOO_LARGE`, or the upload screen says the file is over the limit | File larger than `AG_MAX_UPLOAD_BYTES` (100 MiB by default) | Split the file, or raise `AG_MAX_UPLOAD_BYTES`; above about 104 MiB also raise `AG_PROXY_MAX_BODY_MB` and rebuild the web image |
| Uploads over 10 MB fail with HTTP 500 after about 30 s; the web log says "Request body exceeded 10MB" | Web image built before 0.9.0 (B1) | Upgrade and rebuild the web image |
| A reset link says it is invalid or expired (`PASSWORD_RESET_INVALID`) | The link was used, replaced by a newer one, or is older than `AG_PASSWORD_RESET_TTL_HOURS` (24 h) | Ask an administrator for a new link (ADMIN_GUIDE.md) |
| The browser offers no Install option | The site is not served over HTTPS with a trusted certificate, or the browser cannot install web apps | Use the institutional profile with a real host name; see CROSS_PLATFORM_INSTALLATION.md |
| The page says "AcademicGuard cannot be reached" | The server is not reachable; the app has no offline analysis | Check the network and the server; the page retries when the connection returns |
| "A new version of AcademicGuard is available." appears | The server was updated while the page was open | Finish any typing, then press Reload |
| HTTP 429 `RATE_LIMITED` | Per-user limit reached | Wait for the `Retry-After` seconds; raise `AG_API_RATE_LIMIT_*` if legitimate |
| HTTP 429 `LOGIN_RATE_LIMITED` | 5 failed logins for the account (or 30 per IP) within 15 min | Wait 15 minutes; an admin can reset the password |
| Similarity "Not eligible" | No repository/comparison selected, or nothing indexed | Add and index sources; select repositories in the wizard |
| Similarity percentage differs from another product | Different corpus and definitions | Expected; figures are not comparable across products (FEATURE_PARITY.md) |
| AI writing always "Model unavailable" | No validated model (expected in this build) | See MODEL_CARD.md; do not work around it |
| `register-ai-model` fails `MODEL_IS_TEST_FIXTURE` | The artefact is a test fixture | Never deploy fixtures; they exist only for tests |
| `register-ai-model` fails `EVALUATION_CRITERIA_NOT_MET` | The report's measured values fail the gates | The model cannot be validated; train and evaluate a new version |
| Restore: pseudonymous student references do not match | Different `AG_SECRET_KEY` on the target | Restore with the source installation's key |
| Very slow processing of long documents (> 1 min for 10k words) | Was a quadratic segmentation bug fixed in Phase 5 | Upgrade; 30k words now take ~1.4 s to process |
