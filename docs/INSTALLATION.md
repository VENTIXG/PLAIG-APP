# Installation

Two supported profiles. Neither needs Kubernetes, a GPU or any paid service. Every step below was run in
Phase 5 (docs/TEST_RESULTS.md, `phase5-clean-install.txt`).

## 1. Requirements

| Profile | Host |
|---|---|
| Lightweight (one machine, Docker) | Linux with Docker Engine ≥ 24 and Compose v2; 4 CPU, 8 GB RAM, 20 GB disk for a small department |
| Institutional | As above plus a DNS name, ports 80/443, a backup target, and someone responsible for updates |
| Native development | Python 3.12 + uv, Node ≥ 20.9, PostgreSQL 16, Redis/Valkey 7+, optional Tesseract (`ell`, `eng`) — docs/ENVIRONMENT.md §3 |

## 2. Lightweight profile (Docker Compose)

```bash
git clone <your copy of the repository> academicguard && cd academicguard
cp .env.example .env
```
Fill in `.env` (never commit it):
```bash
python3 -c "import secrets; print('POSTGRES_PASSWORD=' + secrets.token_urlsafe(24)); print('AG_SECRET_KEY=' + secrets.token_urlsafe(48))" >> .env
```
On plain-HTTP localhost, browsers still send `Secure` cookies to `http://localhost`, so the default
`AG_COOKIE_SECURE=true` works there; keep it `true` everywhere else. Every `AG_*` setting in `.env` reaches the
containers (since 0.9.0); `.env.example` lists them all with valid examples. With `AG_ENVIRONMENT=production`
the API and the worker refuse to start with unsafe settings and list what to change.

```bash
docker compose up -d --build
docker compose run --rm api academicguard create-institution --name "My School" --slug my-school
docker compose run --rm api academicguard create-admin --email admin@example.org --institution my-school --platform-admin
```
`create-admin` asks for the password interactively (or reads it from `--password-stdin`); there is no default
password. Open http://localhost:3000. The API and web ports are bound to 127.0.0.1 only
(`AG_API_PORT`, `AG_WEB_PORT` change them).

Checks:
```bash
curl -s http://127.0.0.1:8000/health          # {"status":"ok"}
curl -s http://127.0.0.1:8000/ready           # 200 when database, schema, broker and storage are ready
```

The Compose network uses the private subnet `AG_DOCKER_SUBNET` (default `172.30.255.0/24`); the API trusts
forwarded client addresses only from it. If `up` fails with "Pool overlaps with other one on this address
space", set another private range in `.env`. After changing it, run `docker compose down` (never `down -v`) and
then `docker compose up -d`.

### Using released images instead of building
A published release names its images (with digests) in the release notes. Put them in `.env` and start
without building:
```bash
AG_BACKEND_IMAGE=ghcr.io/<owner>/academicguard-backend:<version>
AG_WEB_IMAGE=ghcr.io/<owner>/academicguard-web:<version>
```
```bash
docker compose pull
```
```bash
docker compose up -d --no-build
```
No release has been published yet (docs/GITHUB_RELEASE_GUIDE.md); until one is, build the images as above.

### Building behind a TLS-intercepting proxy
If package downloads fail certificate checks during `docker build`, pass your proxy's CA as a BuildKit
secret (it is used only during the build and never stored in the image):
```bash
docker build --secret id=extra_ca,src=/path/to/ca.crt -f infrastructure/docker/python.Dockerfile -t academicguard-backend:local .
docker build --secret id=extra_ca,src=/path/to/ca.crt -f infrastructure/docker/web.Dockerfile -t academicguard-web:local .
```
If the apt mirror is unreachable, build with `--build-arg INSTALL_OCR=false`; OCR is then reported as
`OCR_UNAVAILABLE` (never silently skipped).

## 3. Institutional profile

```bash
echo "AG_PUBLIC_HOST=integrity.example.org" >> .env
docker compose -f docker-compose.yml -f docker-compose.institutional.yml up -d --build
```
Adds Caddy (Apache-2.0) terminating TLS on 80/443 with automatic certificates for a public DNS name (an
internal CA when the name is `localhost`), HSTS, restart policies, log rotation and a worker memory limit.
`/ready` and `/health` are not exposed through the proxy. Then:

1. Schedule backups (docs/BACKUP_RESTORE.md §2) and test a restore.
2. Monitor `GET http://127.0.0.1:8000/ready` (200/503) from the host and the admin page **System health →
   Operations** (queue depth, workers, stalled jobs, failures, storage).
3. Set `AG_WORKER_CONCURRENCY` to the number of CPUs you can spare (the worker with 4 processes peaked at
   0.60 GB RSS in total in the benchmark, docs/PERFORMANCE_BENCHMARKS.md).
4. Review docs/SECURITY.md §"Deployment checklist" and docs/PRIVACY.md §6 (legal review items).

## 4. Upgrades

```bash
scripts/backup.sh --compose --quiesce /backups/$(date +%F)
git pull && docker compose up -d --build     # the migrate service applies new Alembic revisions first
```
Schema changes are only ever additive Alembic revisions; `academicguard migrate` is idempotent.

**From a Phase 5 installation to 0.9.0** follow the upgrade notes in CHANGELOG.md. The Compose network gains a
fixed subnet, so run `docker compose down` (without `-v`, which would delete the data) before
`docker compose up -d --build`. With `up -d` alone the `migrate` step stops with "failed to resolve host
'postgres'" (docs/BUGS_AND_FIXES.md B11); `down` followed by `up -d` recovers without data loss. Production
upgrades and rollback: docs/PRODUCTION_DEPLOYMENT.md §7.
