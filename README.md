# AcademicGuard AI

An independent, self-hostable academic-integrity platform for Greek and English documents.

**Current state: Phase 3 of 5 (AI-writing detection engine; no model validated yet).**

* **Phase 1** covers accounts, secure document ingestion (PDF, DOCX, TXT, RTF, pasted text), sandboxed text
  extraction with exact offsets, Greek/English language processing, background jobs and a minimal web UI.
* **Phase 2** adds a document-similarity engine:
  * institution-controlled source repositories;
  * winnowing fingerprints;
  * verified exact and approximate matching with exact character offsets;
  * a union-of-words similarity score with reversible filters;
  * citation and quotation recognition;
  * document integrity indicators;
  * a REST API for all of these.
* **Phase 3** adds an AI-writing detection engine (independent of similarity): documented public datasets,
  a reproducible training/evaluation pipeline, a calibrated window-level model runtime, explicit result
  statuses, API, background job, storage and a UI panel. **No model passed the pre-registered validation
  criteria** (English failed the out-of-distribution false-positive limit; Greek lacks suitable public
  data), so the engine reports `model_unavailable` and produces no score. See docs/AI_DETECTION.md and
  docs/AI_DETECTION_EVALUATION.md.

**Matching covers only sources indexed in this installation.** No internet, publisher or third-party corpus is
searched. Semantic and translated matching are unavailable, and so is AI-writing detection (no validated model). The system reports
each of them explicitly (`SEMANTIC_MODEL_UNAVAILABLE`, `TRANSLATED_MATCHING_UNAVAILABLE`,
`AI_MODEL_UNAVAILABLE`) and never shows a placeholder score. The web UI does not yet display similarity
reports; that is planned for Phase 4.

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
| [docs/PHASE_2_HANDOFF.md](docs/PHASE_2_HANDOFF.md) | Phase 2: what exists, test results, limitations, next steps |
| [docs/PHASE_1_HANDOFF.md](docs/PHASE_1_HANDOFF.md) | Phase 1 handoff |
| [docs/SIMILARITY_ENGINE.md](docs/SIMILARITY_ENGINE.md) | Similarity pipeline, comparison modes, capability status |
| [docs/FINGERPRINTING.md](docs/FINGERPRINTING.md) | Tokens, hashing, winnowing, index, matching, MinHash/LSH, search |
| [docs/SCORING_POLICY.md](docs/SCORING_POLICY.md) | Score definition, filters, attribution, groups |
| [docs/CITATION_RECOGNITION.md](docs/CITATION_RECOGNITION.md) | Citation and quotation recognition |
| [docs/SOURCE_PROVIDERS.md](docs/SOURCE_PROVIDERS.md) | Repositories, ingestion paths, provider status |
| [docs/SIMILARITY_EVALUATION.md](docs/SIMILARITY_EVALUATION.md) | Benchmark method and measured results |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data flow, document layers, decisions, licensing |
| [docs/API.md](docs/API.md) | REST API v1 |
| [docs/DATABASE.md](docs/DATABASE.md) | Schema and future migrations |
| [docs/SECURITY.md](docs/SECURITY.md) | Security controls and known gaps |
| [docs/PRIVACY.md](docs/PRIVACY.md) | Privacy defaults and areas needing legal review |
| [docs/FEATURE_PARITY.md](docs/FEATURE_PARITY.md) | Capability status |
| [docs/RESEARCH.md](docs/RESEARCH.md) | Research record and the access status of each reference |
| [docs/ENVIRONMENT.md](docs/ENVIRONMENT.md) | Environment findings and installation |
| [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md) | Phase tracker |
| [CLAUDE.md](CLAUDE.md) | Standing rules for contributors and AI agents |

## License

No license has been chosen for this repository yet. Third-party licences are listed in
[docs/ARCHITECTURE.md §10](docs/ARCHITECTURE.md#10-licensing-of-runtime-dependencies).
