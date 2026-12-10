# Administrator guide

Installation: docs/INSTALLATION.md. Backups: docs/BACKUP_RESTORE.md. Problems: docs/TROUBLESHOOTING.md.

## 1. Roles

| Role | Can | Cannot |
|---|---|---|
| Platform admin | Create institutions, manage any institution's members, see operations status, withdraw/deprecate models | Read documents (no implicit access) |
| Institution admin | Manage members, classrooms, repositories, retention; read all documents of the institution; see full AI-writing results | Act in other institutions; read teachers' private reviews |
| Teacher | Own documents and classroom documents, analyses, private reviews | See other classrooms |

Accounts are created only by administrators (UI or `academicguard create-admin`); there is no public
registration and no default password.

## 2. Command-line tasks

```bash
docker compose run --rm api academicguard <command>     # or .venv/bin/academicguard natively
```
| Command | Use |
|---|---|
| `migrate` | Apply schema migrations (the Compose `migrate` service runs it on start) |
| `create-institution`, `create-admin` | Bootstrap |
| `recover-jobs` | Re-queue jobs left by stopped workers (run after restarts and restores; beat also does this) |
| `apply-retention`, `purge-storage` | Retention (also hourly via beat) and orphan-file cleanup |
| `delete-document <id>` | Operator deletion (data-subject request; re-applying deletions after a restore) |
| `import-sources` | Batch-load source files into a repository from a manifest |
| `register-ai-model`, `withdraw-ai-model` | Model registry. Registration validates a model only with a matching evaluation report whose measured values pass every pre-registered criterion; TEST FIXTURE artefacts are refused in production |

## 3. Repositories (what similarity searches)

Similarity only searches repositories you create and fill: reference material, open-access texts you are
allowed to store, and (with a recorded authorisation basis) previous submissions. Passages from previous
submissions are hidden by default (`match_only`). Internet search is not available. OpenAlex/Crossref
(metadata only, never matched) are disabled by default (`AG_ACADEMIC_PROVIDERS`); their adapters were checked
against the live services in Phase 5 with English and Greek queries. Set `AG_ACADEMIC_PROVIDER_CONTACT` to an
operator mailbox (never a student's) if you enable them.

## 4. Monitoring

* `GET http://127.0.0.1:8000/ready` — 200/503 with database, schema, broker and storage status.
* **System health** page (all admins): components and capability codes. Platform admins also see
  **Operations**: queue depth, responding workers, stalled jobs, last-24-hour finished/failed counts with
  median and 95th-percentile durations, and free storage. The same data: `GET /api/v1/system/operations`.
* Logs: JSON lines on stdout of each container (rotated in the institutional profile). They never contain
  document text.

Alert when: `/ready` is 503; queue depth keeps growing; workers responding = 0; stalled jobs > 0 for more than
the requeue window; free storage < 15 %; failures in the last 24 h rise.

## 5. Capacity

Measured on 4 CPUs / 15.7 GB (docs/PERFORMANCE_BENCHMARKS.md): a 30,000-word document is processed and
compared with 400 indexed sources (1.0 M words) in about 3.3 s; 8 concurrent 2,500-word documents complete in
2.1 s; indexing runs at about 16,000 words/s with 4 worker processes. The whole worker (main process + 4
child processes) peaked at 0.60 GB RSS in total. Start with `AG_WORKER_CONCURRENCY` = CPUs − 1.

## 6. Rate limits

Per user and minute: 120 write requests, 60 searches, 30 exports (`AG_API_RATE_LIMIT_*`, 0 disables). Users
who exceed them get a "try again in N seconds" message. Login has its own lockout (5 failures per account,
30 per IP in 15 minutes).

## 7. Privacy settings

Retention per institution (Privacy page) and per document; external transmission stays disabled. Before
enabling anything that contacts external services, read docs/PRIVACY.md §6 (legal review items).
