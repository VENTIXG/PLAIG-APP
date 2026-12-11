# Production deployment

How to run AcademicGuard for real users on one Linux server with Docker Compose, using the institutional
profile (HTTPS through Caddy). It complements docs/INSTALLATION.md (both profiles, development set-up) and
docs/BACKUP_RESTORE.md. Everything here uses the files in this repository; no external service or paid
infrastructure is needed.

This repository provides the deployment files and instructions; it does not operate a server. Deploying
means running the steps below on a server you control. What was executed while preparing version 0.9.0 (on a
test machine, never on a public server) is in docs/TEST_RESULTS.md §v0.9.0.

## 1. What runs

| Service | Image | Purpose | Reachable from |
|---|---|---|---|
| `proxy` | `caddy:2-alpine` | HTTPS on ports 80/443, certificates, HSTS, upload size limit | the network (80, 443) |
| `web` | `academicguard-web` | Next.js interface; forwards `/api/*` to the API | 127.0.0.1:3000 and the proxy |
| `api` | `academicguard-backend` | FastAPI REST API (`/api/v1`) | 127.0.0.1:8000 and the web container |
| `worker`, `beat` | `academicguard-backend` | Celery worker (extraction, OCR, analyses, deletions) and scheduler (retention) | internal only |
| `migrate` | `academicguard-backend` | applies database migrations, then exits | internal only |
| `postgres` | `pgvector/pgvector:pg16` | PostgreSQL 16 | internal only |
| `redis` | `valkey/valkey:8-alpine` | job broker | internal only |

Data lives in Docker volumes: `pgdata` (database), `storage` (original files and extracted text),
`redisdata` (queue), `caddydata` (certificates). The Compose network uses the subnet `AG_DOCKER_SUBNET`
(default `172.30.255.0/24`); change it if that range is used on your network.

## 2. Server

* Linux x86-64 with Docker Engine ≥ 24 and Docker Compose v2; 4 CPUs, 8 GB RAM and 20 GB disk for a
  department (measurements: docs/PERFORMANCE_BENCHMARKS.md). Add disk for the documents you expect.
* A DNS name pointing to the server (for example `integrity.example.org`), ports 80 and 443 open to the users,
  all other ports closed by a firewall.
* A backup target on another machine, and a named person responsible for updates and backups.

## 3. Install

### 3.1 Get a verified copy

From a GitHub release (recommended): download `academicguard-<version>-source.tar.gz` and `SHA256SUMS` from
the release page, then

```bash
sha256sum -c SHA256SUMS --ignore-missing
```

```bash
tar -xzf academicguard-0.9.0-source.tar.gz && cd academicguard-0.9.0
```

Or clone the tag: `git clone --branch v0.9.0 <repository URL> academicguard`.

### 3.2 Settings (`.env`)

```bash
cp .env.example .env && chmod 600 .env
```

```bash
python3 -c "import secrets; print('POSTGRES_PASSWORD=' + secrets.token_urlsafe(24)); print('AG_SECRET_KEY=' + secrets.token_urlsafe(48))" >> .env
```

```bash
echo "AG_PUBLIC_HOST=integrity.example.org" >> .env
```

* Store `AG_SECRET_KEY` and `POSTGRES_PASSWORD` in your password manager or secret store as well. Backups do
  not contain them, and **the same `AG_SECRET_KEY` is needed to restore** (keyed hashes of student
  references, e-mail and network addresses depend on it). Do not change it on a running installation.
* Every other setting is listed, commented out, in `.env.example` (upload limit, retention, rate limits,
  optional providers). Uncomment only what you need; every `AG_*` value in `.env` reaches the containers.
* The API and the worker **refuse to start** with unsafe production settings and name the setting to fix:
  a missing or short `AG_SECRET_KEY`, `AG_COOKIE_SECURE=false`, test-fixture models allowed, job dispatch
  not `celery`, a wildcard CORS origin, or a database other than PostgreSQL.
* Uploads above 100 MiB: raise `AG_MAX_UPLOAD_BYTES` and `AG_PROXY_MAX_BODY_MB` (MiB, a little more than the
  upload limit), then rebuild the web image; the proxies would otherwise refuse the request.

### 3.3 Images: build locally or use the released ones

Build on the server (needs internet access to the package registries):

```bash
docker compose -f docker-compose.yml -f docker-compose.institutional.yml build
```

Or use the images published with a release (linux/amd64): copy the two references with their digests from
the release notes into `.env`,

```bash
AG_BACKEND_IMAGE=ghcr.io/<owner>/academicguard-backend:0.9.0@sha256:<digest>
AG_WEB_IMAGE=ghcr.io/<owner>/academicguard-web:0.9.0@sha256:<digest>
```

then pull them:

```bash
docker compose -f docker-compose.yml -f docker-compose.institutional.yml pull
```

and always start with `--no-build` so Compose never rebuilds them. The published web image is built for the
default upload limit (`AG_PROXY_MAX_BODY_MB=110`); for a larger limit build the web image yourself.

### 3.4 Start and create the first administrator

```bash
docker compose -f docker-compose.yml -f docker-compose.institutional.yml up -d --no-build
```

(omit `--no-build` if you built the images on the server). Then:

```bash
docker compose run --rm api academicguard create-institution --name "Example University" --slug example
```

```bash
docker compose run --rm api academicguard create-admin --email admin@example.org --institution example --platform-admin
```

`create-admin` asks for the password (there is no default password). Further accounts are created in the web
interface (Admin > Users); there is no public sign-up.

### 3.5 Check

```bash
curl -s http://127.0.0.1:8000/ready
```

returns HTTP 200 with every check `ok` (database, schema revision `0005`, broker, storage). Open
`https://integrity.example.org`, sign in, and check **Settings > App on this device > Versions**: interface
and server must show the same version.

## 4. Security checklist

1. Only ports 80 and 443 are reachable from the network. Compose binds the web (3000) and API (8000) ports to
   127.0.0.1; do not change that, and never publish PostgreSQL or Valkey.
2. **If you replace Caddy with another reverse proxy**, it must *set* `X-Forwarded-For` to the client address
   it sees and must not pass on a value sent by the client. The API trusts forwarded addresses only from the
   Compose network; a proxy that forwards client-supplied values would let users evade the per-address
   sign-in limit. Caddy, as configured here, does the right thing.
3. Keep `AG_COOKIE_SECURE=true` and HTTPS everywhere (Caddy adds HSTS). Keep `AG_API_DOCS_ENABLED` unset.
4. Never set `AG_ALLOW_TEST_FIXTURE_MODELS` (refused in production anyway).
5. Optional outbound features (URL ingestion, academic metadata providers) stay disabled unless your data
   protection review allows them (docs/SOURCE_PROVIDERS.md, docs/PRIVACY.md §6).
6. One account per person; administrators reset forgotten passwords with a one-time link (docs/ADMIN_GUIDE.md).
7. Apply operating-system and Docker updates; update AcademicGuard when a release fixes a vulnerability.

The full security review is docs/SECURITY_AUDIT.md; the privacy measures and the items that need legal
review are in docs/PRIVACY.md.

## 5. Backups

Schedule `scripts/backup.sh --compose --quiesce` daily (cron example and retention in docs/BACKUP_RESTORE.md
§2), copy the result to the backup target, encrypt it there, and **test a restore** on another machine before
relying on it (docs/BACKUP_RESTORE.md §4 describes a restore into a second stack on the same host).

## 6. Monitoring and logs

* `GET http://127.0.0.1:8000/ready` from the host: 200 when healthy, 503 with the failing check otherwise.
  `/health` and `/ready` are not served through the public proxy.
* Admin page **System health > Operations**: queue depth, workers, stalled jobs, recent failures, storage.
* Logs: `docker compose logs --since 1h api worker`. The institutional profile rotates them (5 × 20 MB per
  service). Application logs contain request identifiers, status codes and error codes, **never document
  text**; Caddy logs the requested path, and paths never contain document content.
* No monitoring or telemetry service is contacted by default.

## 7. Upgrades and rollback

1. Read the release notes (they list upgrade steps such as new settings).
2. Back up: `scripts/backup.sh --compose --quiesce /backups/$(date +%F)`.
3. Get the new version (§3.1) next to the old one, copy `.env` across, and build or pull the images (§3.3).
4. `docker compose -f docker-compose.yml -f docker-compose.institutional.yml up -d` — the `migrate` service
   applies new database migrations before the API starts.
5. Check `/ready` and the versions in Settings.

**From a Phase 5 installation to 0.9.0** the Compose network gains a fixed subnet, so recreate the containers
once with `docker compose down` (never `down -v`, which deletes the data) and then `up -d`. Review `.env`
first: its values now reach the containers. This path was tested with data created before the upgrade
(docs/TEST_RESULTS.md §v0.9.0). The same applies whenever you change `AG_DOCKER_SUBNET`. With `up -d` alone the
upgrade stops at the `migrate` step ("failed to resolve host 'postgres'"): Compose recreates the network
but re-attaches the containers it does not recreate without their service names (docs/BUGS_AND_FIXES.md B11).
`down` followed by `up -d` recovers; the data is kept.

**Rollback**: stop the stack, restore the backup taken in step 2 with the previous version's files
(docs/BACKUP_RESTORE.md §3), and start the previous version. Database migrations are not rolled back
automatically.

## 8. Common problems

| Symptom | Cause and fix |
|---|---|
| `Pool overlaps with other one on this address space` on `up` | another network uses `172.30.255.0/24`: set `AG_DOCKER_SUBNET` to a free private range |
| `service "migrate" didn't complete successfully: exit 1` after an upgrade, and `docker compose logs migrate` shows "failed to resolve host 'postgres'" | the network was recreated by `up -d` alone (§7); run `docker compose down` (without `-v`) and `docker compose up -d` |
| The API or the worker exits at start with "Invalid configuration:" and a list | an unsafe production setting (§3.2); each line names the setting to fix |
| Large uploads fail with HTTP 413 | the file exceeds `AG_MAX_UPLOAD_BYTES` or `AG_PROXY_MAX_BODY_MB`; raise both and rebuild the web image |
| No certificate for the host name | DNS does not point to the server, or ports 80/443 are blocked; see `docker compose logs proxy` |
| The app cannot be installed on devices | it must be served over HTTPS with a trusted certificate (docs/CROSS_PLATFORM_INSTALLATION.md §B) |

More: docs/TROUBLESHOOTING.md.
