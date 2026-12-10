#!/usr/bin/env bash
# Performance benchmark on the REAL stack (docs/PERFORMANCE_BENCHMARKS.md). Creates a throw-away database
# named in BENCH_DATABASE (must end in _bench), starts the API and a Celery worker, runs
# scripts/benchmark_performance.py and stops the servers. Requires local PostgreSQL + Redis and `uv sync`.
#   BENCH_DB_URL      postgresql+psycopg://user:pass@localhost:5432/academicguard_bench
#   BENCH_WORKER_CONCURRENCY (default 2)   BENCH_OUT (default var/bench/result.json)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
: "${BENCH_DB_URL:?set BENCH_DB_URL to a *_bench database URL}"
case "$BENCH_DB_URL" in *_bench) ;; *) echo "BENCH_DB_URL must name a *_bench database" >&2; exit 2 ;; esac
DB="${BENCH_DB_URL##*/}"; OUT="${BENCH_OUT:-var/bench/result.json}"; LOG=var/bench/logs
export AG_ENVIRONMENT=development AG_DATABASE_URL="$BENCH_DB_URL" AG_REDIS_URL=redis://localhost:6379/7 \
  AG_STORAGE_ROOT="$ROOT/var/bench/storage" AG_SECRET_KEY="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')" \
  AG_COOKIE_SECURE=false AG_JOB_DISPATCH=celery AG_API_RATE_LIMIT_WRITE_PER_MINUTE=0 \
  AG_API_RATE_LIMIT_EXPORT_PER_MINUTE=0 BENCH_WORKER_CONCURRENCY="${BENCH_WORKER_CONCURRENCY:-2}"
pids=(); cleanup() { for p in "${pids[@]:-}"; do kill -- "-$p" 2>/dev/null || true; done; }; trap cleanup EXIT
sudo -u postgres psql -qc "DROP DATABASE IF EXISTS $DB WITH (FORCE)" -c "CREATE DATABASE $DB OWNER academicguard" 2>&1 | grep -v NOTICE || true
rm -rf var/bench/storage; mkdir -p var/bench/storage "$LOG" "$(dirname "$OUT")"
redis-cli -n 7 flushdb >/dev/null
.venv/bin/academicguard migrate >"$LOG/migrate.log" 2>&1
PW="$(python3 -c 'import secrets;print(secrets.token_urlsafe(18))')"
.venv/bin/academicguard create-institution --name Bench --slug bench >/dev/null
echo "$PW" | .venv/bin/academicguard create-admin --email admin@bench.test --institution bench --password-stdin >/dev/null
STATE="$(mktemp)"; chmod 600 "$STATE"
printf '{"admin":"admin@bench.test","password":"%s"}' "$PW" > "$STATE"
curl -s -o /dev/null http://localhost:8000 && { echo "port 8000 in use" >&2; exit 2; }
setsid .venv/bin/uvicorn ag_api.main:create_app --factory --port 8000 --workers 2 >"$LOG/api.log" 2>&1 & pids+=($!)
setsid .venv/bin/celery -A ag_worker.main worker --loglevel WARNING --concurrency "$BENCH_WORKER_CONCURRENCY" >"$LOG/worker.log" 2>&1 & pids+=($!)
for _ in $(seq 60); do curl -sf -o /dev/null http://localhost:8000/health && break; sleep 1; done
sleep 3
.venv/bin/python scripts/benchmark_performance.py --state "$STATE" --out "$OUT" "$@"
rm -f "$STATE"
