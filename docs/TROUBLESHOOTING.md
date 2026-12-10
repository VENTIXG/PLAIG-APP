# Troubleshooting

Each entry was met during development or the Phase 5 audit unless marked otherwise.

| Symptom | Cause | Fix |
|---|---|---|
| `docker compose up` stops with "set POSTGRES_PASSWORD in .env" / "set AG_SECRET_KEY" | Missing secrets (there are no defaults by design) | Fill `.env` (INSTALLATION.md §2) |
| API exits at start: secret key required / too short | `AG_SECRET_KEY` missing or < 32 characters in production | Generate a long random value |
| `docker build` fails with certificate errors (pip, uv, npm) | TLS-intercepting proxy | Pass the proxy CA as the `extra_ca` BuildKit secret (INSTALLATION.md §2) |
| `docker build` fails on `apt-get` (e.g. HTTP 405) | apt mirror blocked by a proxy | Use a reachable mirror, or `--build-arg INSTALL_OCR=false` (OCR then reported unavailable) |
| Login works in the browser on `http://localhost` but scripts get 401 | Session cookie is `Secure`; HTTP clients other than browsers drop it on plain HTTP | Use HTTPS (institutional profile), or for local scripts only set `AG_COOKIE_SECURE=false` |
| Documents stay "Queued" | No worker, or the broker is down | Operations panel → workers responding; `docker compose logs worker`; `academicguard recover-jobs` |
| A job shows "Processing" for a long time | Worker killed mid-job | Beat re-queues stale jobs every minute (heartbeat timeout `AG_JOB_STALE_AFTER_SECONDS`); or run `recover-jobs` |
| `/ready` returns 503 with `schema: migration_required` | Migrations not applied | `docker compose run --rm api academicguard migrate` |
| Scanned PDF reports 0 words / `NO_EXTRACTABLE_TEXT` | OCR not installed or disabled | Build with OCR (`INSTALL_OCR=true`), `AG_OCR_ENABLED=true`; capability `OCR_AVAILABLE` must be listed |
| Upload rejected `EXTENSION_MISMATCH` / `MIME_MISMATCH` | File content does not match its extension | Save the file in its real format |
| Upload rejected `PASSWORD_PROTECTED` | Encrypted PDF/DOCX | Ask for an unprotected copy |
| HTTP 429 `RATE_LIMITED` | Per-user limit reached | Wait for the `Retry-After` seconds; raise `AG_API_RATE_LIMIT_*` if legitimate |
| HTTP 429 `LOGIN_RATE_LIMITED` | 5 failed logins for the account (or 30 per IP) within 15 min | Wait 15 minutes; an admin can reset the password |
| Similarity "Not eligible" | No repository/comparison selected, or nothing indexed | Add and index sources; select repositories in the wizard |
| Similarity percentage differs from another product | Different corpus and definitions | Expected; figures are not comparable across products (FEATURE_PARITY.md) |
| AI writing always "Model unavailable" | No validated model (expected in this build) | See MODEL_CARD.md; do not work around it |
| `register-ai-model` fails `MODEL_IS_TEST_FIXTURE` | The artefact is a test fixture | Never deploy fixtures; they exist only for tests |
| `register-ai-model` fails `EVALUATION_CRITERIA_NOT_MET` | The report's measured values fail the gates | The model cannot be validated; train and evaluate a new version |
| Restore: pseudonymous student references do not match | Different `AG_SECRET_KEY` on the target | Restore with the source installation's key |
| Very slow processing of long documents (> 1 min for 10k words) | Was a quadratic segmentation bug fixed in Phase 5 | Upgrade; 30k words now take ~1.4 s to process |
