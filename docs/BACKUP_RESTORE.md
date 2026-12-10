# Backup and restore

## 1. What a backup contains

`scripts/backup.sh` writes one directory:

| File | Content |
|---|---|
| `db.dump` | `pg_dump -Fc` of the whole database: users, institutions, documents' extracted text (layer B), reports and revisions, fingerprints, sources, model registry, review notes, audit log |
| `storage.tar` | Original files (layer A) and source files; the staging area (`tmp/`) is excluded |
| `models.tar` | The AI model artefact directory (`AG_AI_MODEL_DIR`) |
| `config.env` | `AG_*` settings with **secret values removed** (`AG_SECRET_KEY`, passwords, API keys) |
| `manifest.json` | Format `academicguard-backup-1`, schema revision, row counts per table, `secrets_included: false` |
| `SHA256SUMS` | Checksums of the four data files |

Secrets are never written to a backup. Keep `AG_SECRET_KEY` and `POSTGRES_PASSWORD` in your own secret store:
**the same `AG_SECRET_KEY` is required to restore** (pseudonymous student references are HMACs of it, and
sessions are signed with it).

A backup contains student documents. Store it encrypted, with access limited to the operators who run
restores, and apply the same retention as the live system.

## 2. Taking backups

```bash
scripts/backup.sh --compose --quiesce /srv/backups/academicguard/$(date +%F)   # Docker Compose
scripts/backup.sh --native /srv/backups/academicguard/$(date +%F)              # native install
```
`--quiesce` stops api, worker and beat for the duration (seconds for small installations) so the database
and the files are consistent. Without it, a document uploaded or deleted between the database dump and the
file archive can be inconsistent; the restore still works and `recover-jobs` re-queues unfinished jobs.

Example cron entry (daily at 02:17, keep 14 days):
```bash
17 2 * * * cd /opt/academicguard && scripts/backup.sh --compose --quiesce /srv/backups/ag/$(date +\%F) && find /srv/backups/ag -mindepth 1 -maxdepth 1 -mtime +14 -exec rm -rf {} +
```

## 3. Restoring

```bash
scripts/restore.sh --compose [--project NAME] /srv/backups/academicguard/2026-12-10
```
The script verifies the checksums and the format, stops the application services, restores the database with
`pg_restore --clean`, replaces the document storage and the model directory, flushes the job broker, starts
the services and runs `academicguard recover-jobs`. It is **destructive for the target**.

### Tested restore (Phase 5)
A backup of the acceptance-test installation was restored into a separate Compose project (`agrestore`, other
ports and volumes) and compared with the source by `scripts/acceptance_test.py --verify-state`:
`report_identical`, `text_identical`, `original_identical` and `export_matches_stored` were all `true`
(docs/test-results/phase5-backup-restore.txt).

## 4. Deletion and backups

Deleting a document removes it from the live system at once (file, text, every derived result and review
note, by `ON DELETE CASCADE`). **It does not remove it from backups already taken**, which expire with
your backup retention. After a restore, deletions made since that backup would reappear, so:

1. Keep the audit log of `document.deleted` events (they contain identifiers, never content).
2. After every restore, re-apply those deletions:
   ```bash
   docker compose exec api academicguard delete-document <document_id>
   ```
3. Record that you did so.

Do not promise data subjects instant deletion from backups; state your backup retention period instead
(docs/PRIVACY.md).
