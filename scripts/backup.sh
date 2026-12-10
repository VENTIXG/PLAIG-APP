#!/usr/bin/env bash
# Backup of an AcademicGuard installation (docs/BACKUP_RESTORE.md).
#
# Writes to OUT_DIR:  db.dump (pg_dump custom format: all tables incl. model registry, sources, fingerprints,
# reports, audit log), storage.tar (originals and source files; staging excluded), models.tar (AI model
# artefact directory), config.env (AG_* settings with secret VALUES REMOVED), manifest.json (checksums,
# schema revision, row counts).  Secrets (passwords, AG_SECRET_KEY, API keys) are never written; keep them
# in your secret store — AG_SECRET_KEY is needed to restore pseudonym references.
#
#   scripts/backup.sh --compose [--project NAME] [--quiesce] OUT_DIR   # Docker Compose installation
#   scripts/backup.sh --native OUT_DIR       # uses AG_DATABASE_URL, AG_STORAGE_ROOT, AG_AI_MODEL_DIR
#
# --quiesce stops api, worker and beat during the backup so the database and the files are consistent;
# without it a document deleted between the two steps can be missing from storage.tar (see the docs).
set -euo pipefail

mode=""; project="academicguard"; quiesce=0; out=""
while [ $# -gt 0 ]; do
  case "$1" in
    --compose) mode=compose ;;
    --native) mode=native ;;
    --project) project="$2"; shift ;;
    --quiesce) quiesce=1 ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) out="$1" ;;
  esac
  shift
done
[ -n "$mode" ] && [ -n "$out" ] || { echo "usage: $0 --compose|--native [--project NAME] [--quiesce] OUT_DIR" >&2; exit 2; }
[ -e "$out" ] && [ -n "$(ls -A "$out" 2>/dev/null)" ] && { echo "refusing to write into non-empty $out" >&2; exit 2; }
mkdir -p "$out"; chmod 700 "$out"
umask 077

redact() { sed -E 's/^([A-Za-z0-9_]*(PASSWORD|SECRET|KEY|TOKEN)[A-Za-z0-9_]*)=.*/\1=<not included in backup>/'; }

if [ "$mode" = compose ]; then
  dc() { docker compose -p "$project" "$@"; }
  if [ "$quiesce" = 1 ]; then dc stop api worker beat >/dev/null; trap 'dc start api worker beat >/dev/null' EXIT; fi
  dc exec -T postgres pg_dump -U academicguard -d academicguard -Fc > "$out/db.dump"
  rev=$(dc exec -T postgres psql -U academicguard -d academicguard -tAc "select version_num from alembic_version")
  counts=$(dc exec -T postgres psql -U academicguard -d academicguard -tAc \
    "select json_build_object('documents',(select count(*) from documents),'document_versions',(select count(*) from document_versions),'sources',(select count(*) from sources),'similarity_runs',(select count(*) from similarity_runs),'model_registry_entries',(select count(*) from model_registry_entries),'users',(select count(*) from users))")
  dc run --rm --no-deps -T --entrypoint sh api -c 'tar -C /data/storage --exclude=./tmp -cf - .' > "$out/storage.tar"
  dc run --rm --no-deps -T --entrypoint sh api -c 'tar -C "${AG_AI_MODEL_DIR:-/app/ml/artifacts}" -cf - .' > "$out/models.tar"
  if [ -f .env ]; then redact < .env > "$out/config.env"; else : > "$out/config.env"; fi
else
  : "${AG_DATABASE_URL:?set AG_DATABASE_URL}" "${AG_STORAGE_ROOT:?set AG_STORAGE_ROOT}"
  pgurl="${AG_DATABASE_URL/postgresql+psycopg:/postgresql:}"
  pg_dump -d "$pgurl" -Fc > "$out/db.dump"
  rev=$(psql -d "$pgurl" -tAc "select version_num from alembic_version")
  counts=$(psql -d "$pgurl" -tAc \
    "select json_build_object('documents',(select count(*) from documents),'document_versions',(select count(*) from document_versions),'sources',(select count(*) from sources),'similarity_runs',(select count(*) from similarity_runs),'model_registry_entries',(select count(*) from model_registry_entries),'users',(select count(*) from users))")
  tar -C "$AG_STORAGE_ROOT" --exclude=./tmp -cf "$out/storage.tar" .
  tar -C "${AG_AI_MODEL_DIR:-ml/artifacts}" -cf "$out/models.tar" .
  env | grep '^AG_' | sort | redact > "$out/config.env"
fi

( cd "$out" && sha256sum db.dump storage.tar models.tar config.env > SHA256SUMS )
cat > "$out/manifest.json" <<JSON
{"format": "academicguard-backup-1", "created_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)", "mode": "$mode",
 "schema_revision": "$(echo "$rev" | tr -d '[:space:]')", "quiesced": $quiesce, "row_counts": $counts,
 "secrets_included": false}
JSON
echo "backup written to $out"
cat "$out/manifest.json"
