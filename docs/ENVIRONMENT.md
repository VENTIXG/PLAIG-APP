# Development environment findings

Inspected on 2026-12-07 in the cloud development container used for Phase 1. Values of
environment variables were not recorded, only names.

## 1. Inspection results

| Item | Finding |
|------|---------|
| Operating system | Ubuntu 24.04.5 LTS, Linux kernel 6.18 (x86_64) |
| CPU | 4 vCPU, Intel Xeon @ 2.30 GHz |
| Memory | 15 GiB total, ~14 GiB available |
| Disk | 252 GB volume, ~58 GB available to the session |
| GPU / CUDA | **None.** `nvidia-smi` and `nvcc` are not installed. All Phase 1 code is CPU-only. |
| Python | 3.11, 3.12 and 3.13 system interpreters. The project uses **3.12** (`requires-python >=3.12,<3.14`) in a uv-managed `.venv`. |
| Node.js / npm / pnpm | Node 22.23.5, npm 10.9.9, pnpm 10.28.0. The web app uses npm with `package-lock.json`. |
| uv | 0.11.32 |
| Docker / Compose | Docker Engine 29.9.3 and Compose v5.7.1. The daemon was not running and was started manually for the build check. |
| Git | 2.43.0 |
| PostgreSQL | 16.15, local server (databases `academicguard` and `academicguard_test`) |
| Redis | 7.0.15, local server |
| Tesseract | 5.3.4 with language data `ell`, `eng`, `osd` |
| Repository state at start | `ventixg/plaig-app` was **empty**: no commits, branches or files. There were no Phase 1–3 artefacts to preserve or reuse. |
| Relevant environment variable names present | `NODE_EXTRA_CA_CERTS`, `NODE_OPTIONS`, `NODE_PATH`, `PYTHONUNBUFFERED`, `UV_NATIVE_TLS`, plus proxy variables for the sandbox's egress proxy. No `AG_*` variables are set globally; tests set their own. |

## 2. Network constraints observed

The container's egress goes through a policy proxy. This affected Phase 1 as follows:

| Need | Result |
|------|--------|
| The 10 research references (turnitin.co.uk, guides.turnitin.com, patents.google.com) | **Blocked** (DNS failure, later proxy 403). Recorded in RESEARCH.md. |
| PyPI, npm registry | Available (TLS intercepted by the sandbox CA; `UV_SYSTEM_CERTS=1` is needed for uv on the host). |
| Docker Hub (`registry-1.docker.io`) | HTTP 429 (anonymous rate limit). Base images were pulled from the public mirror `mirror.gcr.io` and retagged. |
| Debian package mirrors inside `docker build` | **Blocked** (proxy 403). The backend image could not be built with the Tesseract layer here, so the build was verified with `--build-arg INSTALL_OCR=false`. |
| TLS inside `docker build` | Requires the sandbox CA. Verification builds used a temporary copy of each Dockerfile that adds the CA after each `FROM`. These copies are **not** part of the repository; the committed Dockerfiles have no sandbox-specific content. |

None of these constraints apply to a normal developer machine or server.

## 3. Lightweight local installation (CPU-only)

Requirements: Python 3.12, uv, Node ≥ 20.9, PostgreSQL ≥ 14, a Redis-protocol server (Redis or
Valkey). Tesseract with `ell` + `eng` data is optional.

```bash
uv sync                                    # creates .venv from uv.lock (add --frozen in CI)
createdb academicguard                     # or use docker compose (below)
export AG_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:5432/academicguard
export AG_SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
export AG_COOKIE_SECURE=false              # plain-HTTP development only
.venv/bin/academicguard migrate
.venv/bin/academicguard create-institution --name "My University" --slug my-uni
.venv/bin/academicguard create-admin --email admin@example.org --institution my-uni --platform-admin
.venv/bin/uvicorn ag_api.main:create_app --factory --port 8000
.venv/bin/celery -A ag_worker.main worker --loglevel INFO      # separate terminal
.venv/bin/celery -A ag_worker.main beat --loglevel INFO        # separate terminal
cd apps/web && npm ci && npm run dev                           # http://localhost:3000
```

`create-admin` prompts for the password (or reads it with `--password-stdin`). No password is ever
hard-coded.

For a quick single-process trial, set `AG_JOB_DISPATCH=inline` to process documents inside the API
process without Redis or Celery. Development only.

Resource profile: the API and worker together idle at well under 1 GB RAM. Each extraction runs in
a subprocess limited to `AG_EXTRACTION_MEMORY_MB` (default 2048) and `AG_EXTRACTION_CPU_SECONDS`
(default 300). No machine-learning model is downloaded in Phase 1.

## 4. Docker Compose

```bash
cp .env.example .env        # set POSTGRES_PASSWORD and AG_SECRET_KEY
docker compose up --build
docker compose run --rm api academicguard create-institution --name "My University" --slug my-uni
docker compose run --rm api academicguard create-admin --email admin@example.org --institution my-uni --platform-admin
```

Services: `postgres` (pgvector/pgvector:pg16, extension not enabled yet), `redis` (Valkey 8),
`migrate` (one-shot), `api`, `worker`, `beat`, `web`. Only `127.0.0.1:3000` (web) and
`127.0.0.1:8000` (API) are published. Put a TLS-terminating reverse proxy in front for any
non-local use.

GPU acceleration is optional and not used in Phase 1. A later inference service may add a
GPU-enabled image variant, but the CPU path must remain supported.
