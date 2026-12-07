# AcademicGuard AI

An independent, self-hostable academic-integrity platform for Greek and English documents.

**Current state: Phase 1 of 5 (foundation).** Phase 1 covers accounts, secure document ingestion
(PDF, DOCX, TXT, RTF, pasted text), sandboxed text extraction with exact offsets, Greek/English
language processing, background jobs and a minimal web UI.
**There is no AI-writing detection, similarity or integrity analysis yet.** The system says so
explicitly (`AI_MODEL_UNAVAILABLE`, `SIMILARITY_ENGINE_NOT_IMPLEMENTED`, …) and never shows a
placeholder score.

## Quick start (Docker)

```bash
cp .env.example .env    # set POSTGRES_PASSWORD and AG_SECRET_KEY
docker compose up --build
docker compose run --rm api academicguard create-institution --name "My University" --slug my-uni
docker compose run --rm api academicguard create-admin --email admin@example.org --institution my-uni --platform-admin
```
Open http://localhost:3000. For local development without Docker, see
[docs/ENVIRONMENT.md](docs/ENVIRONMENT.md).

## Tests

```bash
uv sync && .venv/bin/pytest -q          # needs PostgreSQL (academicguard_test) and Redis
cd apps/web && npm ci && npm test
```

## Documentation

| Document | Contents |
|----------|----------|
| [docs/PHASE_1_HANDOFF.md](docs/PHASE_1_HANDOFF.md) | What exists, test results, limitations, next steps |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data flow, document layers, decisions, licensing |
| [docs/API.md](docs/API.md) | REST API v1 |
| [docs/DATABASE.md](docs/DATABASE.md) | Schema and future migrations |
| [docs/SECURITY.md](docs/SECURITY.md) | Security controls and known gaps |
| [docs/PRIVACY.md](docs/PRIVACY.md) | Privacy defaults and areas needing legal review |
| [docs/FEATURE_PARITY.md](docs/FEATURE_PARITY.md) | Capability status |
| [docs/RESEARCH.md](docs/RESEARCH.md) | Research record (references were not accessible) |
| [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md) | Environment findings and installation |
| [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md) | Phase tracker |
| [CLAUDE.md](CLAUDE.md) | Standing rules for contributors and AI agents |

## License

No license has been chosen for this repository yet. Third-party licences are listed in
[docs/ARCHITECTURE.md §10](docs/ARCHITECTURE.md#10-licensing-of-runtime-dependencies).
