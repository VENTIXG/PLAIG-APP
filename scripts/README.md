# scripts

Operational commands live in the `academicguard` CLI (`packages/core/ag_core/cli.py`):

| Command | Purpose |
|---------|---------|
| `academicguard migrate` | Apply database migrations (`alembic upgrade head`). |
| `academicguard create-institution --name … --slug …` | Create an institution. |
| `academicguard create-admin --email … --institution <slug> [--platform-admin] [--password-stdin]` | Create an administrator. The password is prompted for or read from stdin, never passed as an argument. |
| `academicguard recover-jobs` | Re-queue or fail jobs whose worker disappeared. |
| `academicguard apply-retention` | Delete documents past their retention period. |
| `academicguard purge-storage` | Delete stored files queued for deletion. |
| `academicguard delete-document <id>` | Delete a document and all derived data (audited with `reason=operator_request`). |
