#!/usr/bin/env bash
# Run the Playwright E2E suite against the REAL stack (no mocks): reset and seed a throw-away
# database, start the API, a Celery worker and the built Next.js app, then run the tests.
# Requires: PostgreSQL and Redis running locally, `uv sync`, `npm ci` and `npm run build` in apps/web.
#   E2E_ENV_FILE      file that exports the AG_* settings (see docs/FRONTEND.md §End-to-end tests)
#   E2E_LOG_DIR       where server logs go (default: var/e2e/logs)
#   E2E_PG_ADMIN_URL  optional libpq URL of a role that may drop and create the E2E database, e.g.
#                     postgresql://user:password@localhost:5432/postgres (CI). Without it the script
#                     uses `sudo -u postgres psql` (a local PostgreSQL installation).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
: "${E2E_ENV_FILE:?set E2E_ENV_FILE to a file exporting the AG_* E2E settings}"
# shellcheck disable=SC1090
source "$E2E_ENV_FILE"
case "$AG_DATABASE_URL" in *_e2e) ;; *) echo "AG_DATABASE_URL must name a *_e2e database" >&2; exit 2 ;; esac
DB="${AG_DATABASE_URL##*/}"
LOG="${E2E_LOG_DIR:-$ROOT/var/e2e/logs}"

pids=()
# each server runs in its own session so that the whole process tree (npx -> next-server, celery
# workers) can be stopped by its process group
cleanup() { for p in "${pids[@]:-}"; do kill -- "-$p" 2>/dev/null || true; done; }
trap cleanup EXIT

OWNER="${AG_DATABASE_URL#*://}"; OWNER="${OWNER%%[:@]*}"
if [ -n "${E2E_PG_ADMIN_URL:-}" ]; then admin_psql() { psql "$E2E_PG_ADMIN_URL" "$@"; }
else admin_psql() { sudo -u postgres psql "$@"; }; fi
admin_psql -v ON_ERROR_STOP=1 -qc "DROP DATABASE IF EXISTS $DB WITH (FORCE)" -c "CREATE DATABASE $DB OWNER $OWNER" 2>&1 \
  | { grep -v NOTICE || true; }
rm -rf var/e2e/storage var/e2e/models apps/web/e2e/.data
mkdir -p var/e2e/storage var/e2e/models "$LOG"
.venv/bin/python -c 'import os, redis; redis.Redis.from_url(os.environ["AG_REDIS_URL"]).flushdb()'
.venv/bin/academicguard migrate >"$LOG/migrate.log" 2>&1
.venv/bin/python -m tests.e2e.seed --out apps/web/e2e/.data

if curl -s -o /dev/null http://localhost:3000 || curl -s -o /dev/null http://localhost:8000; then
  echo "ports 3000/8000 are already in use; stop those servers first" >&2; exit 2
fi
setsid .venv/bin/uvicorn ag_api.main:create_app --factory --port 8000 >"$LOG/api.log" 2>&1 & pids+=($!)
setsid .venv/bin/celery -A ag_worker.main worker --loglevel INFO --concurrency 2 >"$LOG/worker.log" 2>&1 & pids+=($!)
(cd apps/web && AG_API_ORIGIN=http://localhost:8000 exec setsid npx next start --port 3000 >"$LOG/web.log" 2>&1) & pids+=($!)
for _ in $(seq 60); do
  curl -sf -o /dev/null http://localhost:3000/login && curl -s -o /dev/null http://localhost:8000/api/v1/me && break
  sleep 1
done
cd apps/web && npx playwright test --trace off "$@"
