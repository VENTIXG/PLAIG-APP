# AcademicGuard AI

[![CI](https://github.com/VENTIXG/PLAIG-APP/actions/workflows/ci.yml/badge.svg)](https://github.com/VENTIXG/PLAIG-APP/actions/workflows/ci.yml)

An independent, self-hostable academic-integrity platform for Greek and English documents. Teachers upload
student work; AcademicGuard extracts the text, compares it with the institution's own repositories, checks
the files for hidden or substituted characters, and presents the evidence in a report that supports the
teacher's own judgement. It never penalises, grades or ranks students.

**Version 0.9.0** — a release for pilot deployments ([CHANGELOG.md](CHANGELOG.md)). What is ready, what is
partial and what is missing: [docs/FINAL_PROJECT_STATUS.md](docs/FINAL_PROJECT_STATUS.md).

## Features

| Feature | Status |
|---|---|
| Document management: upload or paste PDF, DOCX, TXT, RTF; sandboxed extraction with exact offsets; OCR for scanned PDFs (Greek, English); duplicates; deletion and retention | Ready for pilot use |
| Similarity against the installation's **own indexed repositories**: exact and approximate verified matches, citations and quotations, exclusions, revisions, reports, PDF/CSV/JSON export | Ready for pilot use |
| Integrity observations: hidden or substituted characters, hidden DOCX text | Experimental |
| Teacher interface in English and Greek, light and dark themes, phone/tablet/desktop layouts, accessibility checks | Ready for pilot use |
| Accounts and administration: institutions, roles, password-reset links, audit log, system health | Ready for pilot use |
| Installable web app (PWA) with offline notice and update notice | Ready for pilot use (tested in Chromium) |
| Institutional deployment: Docker Compose, HTTPS proxy, backups with tested restore, monitoring endpoints | Ready for pilot use |
| AI-writing detection (English, Greek) | **Unavailable** — no model passed validation ([docs/MODEL_CARD.md](docs/MODEL_CARD.md)) |
| Internet, publisher or commercial-corpus matching; translated (el↔en) and semantic matching | **Unavailable** |

Unavailable features return explicit statuses (`AI_MODEL_UNAVAILABLE`, `TRANSLATED_MATCHING_UNAVAILABLE`,
`INTERNET_SEARCH_NOT_CONFIGURED`, …) and **never a placeholder number**. Similarity percentages measure overlap
with the sources listed in each report and are not comparable with other products' figures.

## Technology

Python 3.12 (FastAPI, SQLAlchemy 2, Alembic, Celery), PostgreSQL 16, Valkey (Redis-compatible), Tesseract OCR;
Next.js 16, React 19, Tailwind CSS 4, TanStack Query; Docker Compose and Caddy. Locked with `uv.lock` and
`apps/web/package-lock.json`. Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Requirements

* **Run it**: a Linux x86-64 server with Docker Engine ≥ 24 and Docker Compose v2 (4 CPUs, 8 GB RAM, 20 GB disk
  for a department). For HTTPS: a DNS name and ports 80/443.
* **Use it**: a current web browser. No software is installed on teachers' devices; the app can optionally be
  installed from the browser. On Windows there is also a desktop app that can run without a server
  ([docs/WINDOWS_APP.md](docs/WINDOWS_APP.md)).
* **Develop it**: Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js ≥ 20.9 with npm, PostgreSQL 16,
  Redis or Valkey ≥ 7, optionally Tesseract with the `ell` and `eng` data.

## Install (quick start on one machine)

```bash
git clone <repository URL> academicguard && cd academicguard
cp .env.example .env
python3 -c "import secrets; print('POSTGRES_PASSWORD=' + secrets.token_urlsafe(24)); print('AG_SECRET_KEY=' + secrets.token_urlsafe(48))" >> .env
docker compose up -d --build
docker compose run --rm api academicguard create-institution --name "My University" --slug my-uni
docker compose run --rm api academicguard create-admin --email admin@example.org --institution my-uni --platform-admin
```

Open http://localhost:3000 and sign in. Details and the HTTPS profile: [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Production deployment

Use the institutional profile (Caddy with automatic certificates, restart policies, log rotation), scheduled
backups and the security checklist: [docs/PRODUCTION_DEPLOYMENT.md](docs/PRODUCTION_DEPLOYMENT.md). Released
container images can be used instead of building on the server (`AG_BACKEND_IMAGE`, `AG_WEB_IMAGE`).

## Windows app

**Download:** [AcademicGuard-Setup.exe](https://github.com/VENTIXG/PLAIG-APP/releases/latest/download/AcademicGuard-Setup.exe)
(permanent link to the latest published release; it answers "Not Found" until the owner publishes a release
marked *Latest*, see below).

The Windows app (Windows 10/11, 64-bit) works in two ways, chosen at first start:

* **Institution server**: opens an existing AcademicGuard server in its own window.
* **This PC only**: runs the whole system on the PC, without Docker or Redis. It bundles PostgreSQL, the
  backend, the worker, OCR with Greek and English data, and the web interface, all on 127.0.0.1. The first
  administrator's password is chosen at first start; there is no default password. The database is backed up
  before every update.

The installer is not code-signed yet, so Windows SmartScreen warns before running it. Every push builds the
installer, installs it and tests it end to end on Windows (CI job *Windows*). Guide (in Greek):
[docs/WINDOWS_APP.md](docs/WINDOWS_APP.md).

## Computers, tablets and phones

Teachers use AcademicGuard in the browser and can install it as an app on Windows, macOS, Linux, ChromeOS,
Android, iPhone and iPad where the browser supports it. There are no App Store or Play Store apps: the
installable web app is the supported way, and it always needs the institution's server. Step-by-step
instructions, what is stored on the device, and which browsers were tested:
[docs/CROSS_PLATFORM_INSTALLATION.md](docs/CROSS_PLATFORM_INSTALLATION.md).

## Local development

```bash
uv sync --all-groups                      # Python environment (.venv)
(cd apps/web && npm ci)                   # web dependencies
.venv/bin/academicguard migrate           # needs AG_DATABASE_URL etc.; see docs/ENVIRONMENT.md
.venv/bin/uvicorn ag_api.main:create_app --factory --reload
.venv/bin/celery -A ag_worker.main worker --loglevel INFO
(cd apps/web && npm run dev)
```

Tests:

```bash
.venv/bin/ruff check . && .venv/bin/pytest -q          # needs PostgreSQL (academicguard_test) and Redis
(cd apps/web && npm run typecheck && npm test)
E2E_ENV_FILE=<env file> scripts/e2e.sh                  # Playwright against the real stack (docs/FRONTEND.md §6)
```

Rules for contributors (and AI agents): [CLAUDE.md](CLAUDE.md).

## Releases

Every push runs the CI workflow: lint, migrations, all tests, end-to-end tests, the Docker acceptance test,
dependency audits and a secret scan. Pushing a tag `v<version>` runs the release workflow, which publishes
only what passed: container images on the GitHub Container Registry, and a draft release with the source
archive, SBOMs, the tested Windows installer and `SHA256SUMS`. The badge at the top shows the latest CI result on the default branch. No
release has been published yet. How to cut and verify a release:
[docs/GITHUB_RELEASE_GUIDE.md](docs/GITHUB_RELEASE_GUIDE.md).

## Known limitations

* No validated AI-writing model; no internet, translated or semantic matching.
* Automated browser tests run in Chromium (desktop, and phone and tablet viewports by emulation); Firefox,
  Safari and real devices were not tested.
* Container images are linux/amd64 only. The only native package is the Windows app (unsigned); there are no
  macOS, Linux desktop or mobile packages.
* No e-mail delivery (password-reset links are passed on by an administrator) and no multi-factor sign-in.

Full list: [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md).

## Documentation

| Document | Contents |
|----------|----------|
| [docs/FINAL_PROJECT_STATUS.md](docs/FINAL_PROJECT_STATUS.md) | Status of everything, with the exact commands to verify it |
| [docs/INSTALLATION.md](docs/INSTALLATION.md) · [docs/PRODUCTION_DEPLOYMENT.md](docs/PRODUCTION_DEPLOYMENT.md) | Installation profiles; production runbook, upgrades, rollback |
| [docs/CROSS_PLATFORM_INSTALLATION.md](docs/CROSS_PLATFORM_INSTALLATION.md) | Installing the app on each kind of device; what was tested |
| [docs/WINDOWS_APP.md](docs/WINDOWS_APP.md) | The Windows app (in Greek): download, server or one-PC mode, data, backups, updates |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) · [docs/TEACHER_WORKFLOW.md](docs/TEACHER_WORKFLOW.md) | Reading results, human oversight, screen-by-screen workflow |
| [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md) | Roles, password resets, CLI, repositories, monitoring, capacity, rate limits |
| [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) · [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Backups and tested restore; symptoms and fixes |
| [docs/GITHUB_RELEASE_GUIDE.md](docs/GITHUB_RELEASE_GUIDE.md) · [CHANGELOG.md](CHANGELOG.md) | CI, versions, releases; changes per version |
| [docs/FULL_CODEBASE_AUDIT.md](docs/FULL_CODEBASE_AUDIT.md) · [docs/BUGS_AND_FIXES.md](docs/BUGS_AND_FIXES.md) · [docs/SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md) | Production-readiness audit, findings and fixes, security review |
| [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md) | Every executed test run, with its command and output file |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/DATABASE.md](docs/DATABASE.md) · [docs/API.md](docs/API.md) | Design, schema, REST API v1 |
| [docs/SIMILARITY_ENGINE.md](docs/SIMILARITY_ENGINE.md) · [docs/FINGERPRINTING.md](docs/FINGERPRINTING.md) · [docs/SCORING_POLICY.md](docs/SCORING_POLICY.md) · [docs/CITATION_RECOGNITION.md](docs/CITATION_RECOGNITION.md) | Similarity engine |
| [docs/AI_DETECTION.md](docs/AI_DETECTION.md) · [docs/MODEL_CARD.md](docs/MODEL_CARD.md) · [docs/DATASET_CARD.md](docs/DATASET_CARD.md) · [docs/AI_DETECTION_EVALUATION.md](docs/AI_DETECTION_EVALUATION.md) | AI-writing engine, model and data, validation decision |
| [docs/EVALUATION.md](docs/EVALUATION.md) · [docs/SIMILARITY_EVALUATION.md](docs/SIMILARITY_EVALUATION.md) · [docs/PERFORMANCE_BENCHMARKS.md](docs/PERFORMANCE_BENCHMARKS.md) | Evaluation evidence, false-positive review, performance |
| [docs/SECURITY.md](docs/SECURITY.md) · [docs/PRIVACY.md](docs/PRIVACY.md) · [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) | Controls, privacy measures and legal-review items, licences |
| [docs/FEATURE_PARITY.md](docs/FEATURE_PARITY.md) · [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) | What exists, what does not |
| [docs/FRONTEND.md](docs/FRONTEND.md) · [docs/ACCESSIBILITY.md](docs/ACCESSIBILITY.md) · [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) | Web interface |
| [docs/RESEARCH.md](docs/RESEARCH.md) | Research record and the access status of each reference |
| `docs/PHASE_1_HANDOFF.md` … `docs/PHASE_5_HANDOFF.md`, [docs/FINAL_AUDIT.md](docs/FINAL_AUDIT.md) | Development phase handoffs and the Phase 5 audit |

## License

No license has been chosen yet, and `pyproject.toml` declares the project "Proprietary". The repository is
publicly visible, but without a license others have no permission to reuse the code. Choosing a license is
the owner's decision (docs/GITHUB_RELEASE_GUIDE.md §2). Third-party licences: [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md).
