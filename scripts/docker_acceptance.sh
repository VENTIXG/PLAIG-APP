#!/usr/bin/env bash
# Acceptance test of the Docker Compose deployment, used by CI and by the release workflow on the exact
# images they publish. It starts the stack under its OWN Compose project name (default "agci"; a real
# installation uses "academicguard"), waits for /ready, checks the operational endpoints, runs
# scripts/acceptance_test.py through the web origin (sign-in, upload, analyses, reports, deletion, restart
# persistence), saves the service logs and finally removes that project together with its volumes.
#
#   scripts/docker_acceptance.sh OUT_DIR
#
# Requirements: Docker with Compose v2, curl; for the acceptance test a Python with httpx and this project's
# packages (it reads the exported PDF with ag_docproc): the repository's .venv after `uv sync --frozen`, or
# AG_ACCEPTANCE_PYTHON; a .env in the repository root with
# POSTGRES_PASSWORD and AG_SECRET_KEY (CI writes throw-away values); the images named by AG_BACKEND_IMAGE /
# AG_WEB_IMAGE (default academicguard-backend:local / academicguard-web:local), already built or pulled.
# Optional: AG_ACCEPTANCE_PROJECT (agci), AG_DOCKER_SUBNET (172.30.253.0/24), AG_API_PORT (8000),
# AG_WEB_PORT (3000); AG_REQUIRE_OCR=1 fails the run when the backend image cannot OCR a scanned Greek and English
# page (CI sets it: its images are built with OCR). Exit status: 0 only if every step passed.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:?usage: scripts/docker_acceptance.sh OUT_DIR}"
mkdir -p "$OUT" && OUT="$(cd "$OUT" && pwd)"
PROJECT="${AG_ACCEPTANCE_PROJECT:-agci}"
if [ "$PROJECT" = academicguard ]; then
  echo "refusing to run under the project name of a real installation (academicguard)" >&2; exit 2
fi
export AG_DOCKER_SUBNET="${AG_DOCKER_SUBNET:-172.30.253.0/24}"
export AG_API_PORT="${AG_API_PORT:-8000}" AG_WEB_PORT="${AG_WEB_PORT:-3000}"
API="http://127.0.0.1:$AG_API_PORT" WEB="http://localhost:$AG_WEB_PORT"
[ -f .env ] || { echo ".env is missing: it must set POSTGRES_PASSWORD and AG_SECRET_KEY" >&2; exit 2; }
PY="${AG_ACCEPTANCE_PYTHON:-}"
if [ -z "$PY" ]; then if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi; fi
"$PY" -c "import httpx, ag_docproc" 2> /dev/null || {
  echo "$PY cannot import httpx and ag_docproc: run 'uv sync --frozen' first, or set AG_ACCEPTANCE_PYTHON" >&2; exit 2; }

BACKEND="${AG_BACKEND_IMAGE:-academicguard-backend:local}"
# In GitHub Actions, results also appear as notices on the run page.
notice() { if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::notice title=$1::$2"; fi; }

dc() { docker compose -p "$PROJECT" "$@"; }
finish() {
  dc ps -a --format 'table {{.Service}}\t{{.Status}}' > "$OUT/compose-ps.txt" 2>&1 || true
  dc logs --no-color --timestamps > "$OUT/compose-logs.txt" 2>&1 || true
  dc down -v --remove-orphans > /dev/null 2>&1 || true
}
dc down -v --remove-orphans > /dev/null 2>&1 || true
trap finish EXIT

echo "== images: $BACKEND ${AG_WEB_IMAGE:-academicguard-web:local}"

echo "== OCR inside the backend image: a scanned page (Greek and English, no text layer) through the extraction sandbox"
"$PY" - "$OUT/ocr-sample.pdf" <<'PYEOF'
import sys
from pathlib import Path

sys.path.insert(0, "tests")
from fixtures.builders import build_image_only_pdf  # the fixture of the native OCR test

build_image_only_pdf(Path(sys.argv[1]), ["Καλημέρα σε όλους τους φοιτητές", "Academic integrity matters"])
PYEOF
ocr_status=0
ocr_result=$(docker run --rm -v "$OUT/ocr-sample.pdf:/tmp/ocr-sample.pdf:ro" --entrypoint python "$BACKEND" -c '
import json
from ag_docproc import DocumentFormat, run_extraction
r = run_extraction("/tmp/ocr-sample.pdf", DocumentFormat.PDF)
ok = "Καλημέρα" in r.raw_text and "integrity" in r.raw_text
print(json.dumps({"status": str(r.status), "warnings": sorted({w.code for w in r.warnings}), "greek_found": "Καλημέρα" in r.raw_text,
                  "english_found": "integrity" in r.raw_text}, ensure_ascii=False))
raise SystemExit(0 if ok else 3)') || ocr_status=$?
echo "$ocr_result"
if [ "$ocr_status" = 0 ]; then
  notice "OCR inside the backend image" "$ocr_result"
elif [ "${AG_REQUIRE_OCR:-}" = 1 ]; then
  echo "the backend image did not OCR the scanned page, and AG_REQUIRE_OCR=1" >&2; exit 1
else
  echo "(OCR is not available in this image, e.g. built with INSTALL_OCR=false; continuing because AG_REQUIRE_OCR is not 1)"
fi

dc up -d --no-build
ready=""
for _ in $(seq 150); do
  if curl -sf -o /dev/null "$API/ready" && curl -sf -o /dev/null "$WEB/login"; then ready=1; break; fi
  sleep 2
done
[ -n "$ready" ] || { echo "the stack did not become ready within 5 minutes" >&2; dc ps -a >&2; exit 1; }

echo "== GET /health";  curl -sf "$API/health"; echo
echo "== GET /ready";   curl -sf "$API/ready"; echo
echo "== GET $WEB/login security headers"
curl -sfI "$WEB/login" | grep -iE "^(content-security-policy|x-frame-options|x-content-type-options|referrer-policy):" | cut -c1-120
echo "== no secret material inside the backend image"
docker run --rm --entrypoint sh "${AG_BACKEND_IMAGE:-academicguard-backend:local}" -c \
  'if env | grep -qiE "^(SSL_CERT|PIP_CERT|EXTRA_CA|NODE_EXTRA_CA)"; then echo "certificate variables found"; exit 1; fi
   if [ -e /run/secrets ]; then echo "/run/secrets present"; exit 1; fi; echo none'

echo "== scripts/acceptance_test.py through the web origin"
"$PY" scripts/acceptance_test.py --base "$WEB" \
  --cli "docker compose -p $PROJECT run --rm -T api academicguard" \
  --restart "docker compose -p $PROJECT restart api worker web" \
  --out "$OUT/acceptance.json"
notice "Docker acceptance test" "$("$PY" -c 'import json, sys
d = json.load(open(sys.argv[1]))
print("all_passed=%s; records: %s" % (d["all_passed"], " ".join("%s:%s" % (s["step"], s["outcome"]) for s in d["steps"])))' \
  "$OUT/acceptance.json")"
