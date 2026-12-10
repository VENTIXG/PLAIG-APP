# AcademicGuard AI

An independent, self-hostable academic-integrity platform for Greek and English documents.

**State: all five phases complete (Phase 5: final integration, validation, security and production QA).**
Readiness per subsystem is in [docs/FINAL_AUDIT.md](docs/FINAL_AUDIT.md).

| Subsystem | Status |
|---|---|
| Document management (upload/paste PDF, DOCX, TXT, RTF; sandboxed extraction with exact offsets; Greek/English language processing; deletion and retention) | Ready for pilot use |
| Similarity against the installation's **own indexed repositories** (fingerprinting, exact and approximate verified matches, exclusions, revisions, citations/quotations, reports, PDF/CSV/JSON export) | Ready for pilot use |
| Integrity observations (hidden/substituted characters, DOCX hidden text) | Experimental |
| Internet / publisher / commercial-corpus matching | **Unavailable** |
| Translated (el↔en) and semantic matching | **Unavailable** — no local model |
| AI-writing detection, English and Greek | **Unavailable** — no model passed validation (docs/MODEL_CARD.md) |
| Institutional deployment (Docker Compose + TLS proxy, backups with tested restore, monitoring endpoints) | Ready for pilot use |

Unavailable features return explicit statuses (`AI_MODEL_UNAVAILABLE`, `TRANSLATED_MATCHING_UNAVAILABLE`,
`INTERNET_SEARCH_NOT_CONFIGURED`, …) and **never a placeholder number**. Similarity percentages measure overlap
with the sources listed in each report and are not comparable with other products' figures. The system never
penalises, grades or ranks students; it supports a teacher's review.

## Quick start (Docker)

```bash
cp .env.example .env    # set POSTGRES_PASSWORD and AG_SECRET_KEY (random values)
docker compose up -d --build
docker compose run --rm api academicguard create-institution --name "My University" --slug my-uni
docker compose run --rm api academicguard create-admin --email admin@example.org --institution my-uni --platform-admin
```
Open http://localhost:3000. Institutional profile with TLS:
`docker compose -f docker-compose.yml -f docker-compose.institutional.yml up -d` (docs/INSTALLATION.md).

## Tests

```bash
uv sync && .venv/bin/pytest -q          # needs PostgreSQL (academicguard_test) and Redis
cd apps/web && npm ci && npm test && npm run typecheck
python scripts/acceptance_test.py --help   # 24-step acceptance test against a running stack
```
Recorded results: [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md).

## Documentation

| Document | Contents |
|----------|----------|
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Lightweight and institutional installation, upgrades |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) · [docs/TEACHER_WORKFLOW.md](docs/TEACHER_WORKFLOW.md) | Reading results, human oversight, screen-by-screen workflow |
| [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md) | Roles, CLI, repositories, monitoring, capacity, rate limits |
| [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) | Backups, tested restore, deletions and backups |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Symptoms and fixes |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/DATABASE.md](docs/DATABASE.md) · [docs/API.md](docs/API.md) | Design, schema, REST API v1 |
| [docs/SIMILARITY_ENGINE.md](docs/SIMILARITY_ENGINE.md) · [docs/FINGERPRINTING.md](docs/FINGERPRINTING.md) · [docs/SCORING_POLICY.md](docs/SCORING_POLICY.md) · [docs/CITATION_RECOGNITION.md](docs/CITATION_RECOGNITION.md) | Similarity engine |
| [docs/AI_DETECTION.md](docs/AI_DETECTION.md) · [docs/MODEL_CARD.md](docs/MODEL_CARD.md) · [docs/DATASET_CARD.md](docs/DATASET_CARD.md) · [docs/AI_DETECTION_EVALUATION.md](docs/AI_DETECTION_EVALUATION.md) | AI-writing engine, model and data, validation decision |
| [docs/EVALUATION.md](docs/EVALUATION.md) · [docs/SIMILARITY_EVALUATION.md](docs/SIMILARITY_EVALUATION.md) | Evaluation evidence and false-positive review |
| [docs/PERFORMANCE_BENCHMARKS.md](docs/PERFORMANCE_BENCHMARKS.md) | Measured performance and the bottleneck fixed |
| [docs/SECURITY.md](docs/SECURITY.md) · [docs/PRIVACY.md](docs/PRIVACY.md) · [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) | Controls, review, legal-review items, licences |
| [docs/FEATURE_PARITY.md](docs/FEATURE_PARITY.md) · [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) | What exists, what does not |
| [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md) · [docs/FINAL_AUDIT.md](docs/FINAL_AUDIT.md) | Phase 5 test record and final audit |
| [docs/FRONTEND.md](docs/FRONTEND.md) · [docs/ACCESSIBILITY.md](docs/ACCESSIBILITY.md) · [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) | Web interface |
| [docs/RESEARCH.md](docs/RESEARCH.md) | Research record and the access status of each reference |
| `docs/PHASE_1_HANDOFF.md` … `docs/PHASE_5_HANDOFF.md` | Phase handoffs |
| [CLAUDE.md](CLAUDE.md) | Standing rules for contributors and AI agents |

## License

No license has been chosen for this repository yet. Third-party licences: [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md).
