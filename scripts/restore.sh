#!/usr/bin/env bash
# Restore a backup made by scripts/backup.sh (docs/BACKUP_RESTORE.md). DESTRUCTIVE for the target:
# the target database is replaced and its document storage emptied before the files are restored.
#
#   scripts/restore.sh --compose [--project NAME] BACKUP_DIR   # the target stack must exist (docker compose up)
#   scripts/restore.sh --native BACKUP_DIR                     # uses AG_DATABASE_URL, AG_STORAGE_ROOT
#
# The target must use the SAME AG_SECRET_KEY as the source installation (pseudonym references are HMACs).
# After a restore, re-apply any deletion requests made after the backup was taken (docs/BACKUP_RESTORE.md §4).
set -euo pipefail

mode=""; project="academicguard"; src=""
while [ $# -gt 0 ]; do
  case "$1" in
    --compose) mode=compose ;;
    --native) mode=native ;;
    --project) project="$2"; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) src="$1" ;;
  esac
  shift
done
[ -n "$mode" ] && [ -d "$src" ] || { echo "usage: $0 --compose|--native [--project NAME] BACKUP_DIR" >&2; exit 2; }
( cd "$src" && sha256sum -c --quiet SHA256SUMS ) || { echo "checksum verification failed" >&2; exit 1; }
grep -q '"format": "academicguard-backup-1"' "$src/manifest.json" || { echo "unknown backup format" >&2; exit 1; }

if [ "$mode" = compose ]; then
  dc() { docker compose -p "$project" "$@"; }
  dc stop api worker beat web >/dev/null
  dc exec -T postgres pg_restore -U academicguard -d academicguard --clean --if-exists --no-owner --exit-on-error \
    < "$src/db.dump"
  dc run --rm --no-deps -T --entrypoint sh api -c \
    'find /data/storage -mindepth 1 -maxdepth 1 ! -name tmp -exec rm -rf {} + && tar -C /data/storage -xf -' \
    < "$src/storage.tar"
  dc exec -T redis sh -c 'valkey-cli FLUSHALL >/dev/null 2>&1 || redis-cli FLUSHALL >/dev/null'
  dc up -d >/dev/null
  dc run --rm -T api academicguard recover-jobs >/dev/null || true
else
  : "${AG_DATABASE_URL:?set AG_DATABASE_URL}" "${AG_STORAGE_ROOT:?set AG_STORAGE_ROOT}"
  pgurl="${AG_DATABASE_URL/postgresql+psycopg:/postgresql:}"
  pg_restore -d "$pgurl" --clean --if-exists --no-owner --exit-on-error "$src/db.dump"
  mkdir -p "$AG_STORAGE_ROOT"
  find "$AG_STORAGE_ROOT" -mindepth 1 -maxdepth 1 ! -name tmp -exec rm -rf {} +
  tar -C "$AG_STORAGE_ROOT" -xf "$src/storage.tar"
fi
echo "restored from $src (schema $(grep -o '"schema_revision": "[^"]*"' "$src/manifest.json"))"
