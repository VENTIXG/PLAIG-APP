# Phase 2 handoff: advanced plagiarism and document similarity engine

**Status: Phase 2 complete.** The completion gate (§8) was checked with executed tests and runs. Phase 3 has
**not** been started, and no AI-writing model work was done.

Date: 2026-12-10 · Branch: `claude/eloquent-ride-hp76as`

**Coverage statement.** Matching covers **only the sources indexed in this installation's repositories** that
the requesting user may use. No internet, publisher, subscription or third-party submission corpus is
searched. Nothing in this phase provides global plagiarism-detection coverage, and nothing may be described
as doing so.

## 1. Implemented functionality

### Similarity core
`services/similarity/ag_similarity` is pure Python and does not import `ag_core`.
* **Tokens** (`simtok-1`): accent-folded, case-folded word tokens. Every token keeps its exact layer-B
  character span, and punctuation changes do not break matches.
* **Token ids**: BLAKE2b-64. Python's `hash()` is never used.
* **Rolling hash**: Rabin–Karp modulo 2^61 − 1.
* **Winnowing**: robust winnowing with k = 5 and w = 4, which guarantees detection of any identical run of at
  least 8 tokens.
* **Index side**: sources store winnowed fingerprints. The query side looks up all of its k-grams.
* **Configuration versioning**: the configuration version string is stored in `fingerprint_configs`.
* **Exact matching**: every hash hit is checked token by token and extended maximally. Hash collisions are
  rejected and counted, never accepted.
* **Approximate matching**: seed chaining, then Smith–Waterman on bounded candidate regions. Only identical
  aligned words count; substitutions and insertions are recorded as edit operations.
* **MinHash/LSH**: 128 permutations in 32 bands. It is used for near-duplicate source detection and for
  whole-document candidates only. It is **never** a score.
* **Interval arithmetic**: half-open intervals; the union counts every word once.

### Pipeline
* A 16-stage `SIMILARITY_ANALYSIS` job (docs/SIMILARITY_ENGINE.md §2). Each stage is a separate function in
  `ag_core/services/similarity_pipeline.py`, and its outcome is recorded in `analysis_job_stages`.
* Optional stages that are unavailable (semantic, translated, internet) are recorded in the run's
  `coverage`. They never invalidate local matches.

### Repositories and sources
* Six repository types, three scopes, `match`/`view` grants, and `full`/`match_only` passage visibility
  with redaction.
* Retention, counters and stats.
* Ingestion paths:
  * file upload;
  * batch CLI `import-sources`;
  * public URL, through an SSRF-hardened fetcher, **off by default**;
  * explicit indexing of submissions, which needs an authorization basis. Submissions are never indexed
    automatically;
  * metadata-only import from OpenAlex/Crossref, **off by default**, never matched.
* Duplicates are detected by file hash and by normalized-text hash. Indexing is incremental, and a repository
  or a single source can be reindexed.

### Comparison modes
* Against repositories.
* Against selected documents.
* Assignment batch: submission-to-submission comparison within an assignment.
* A run never compares a document against a source made from itself.
* Previous drafts of the same student can be labelled or excluded.
* A run with nothing to compare against is reported as `NOT_ELIGIBLE` (`NO_COMPARISON_TARGETS`) with null
  scores.

### Scoring and reports
* `score-1`: matched words (union) ÷ eligible words × 100 (docs/SCORING_POLICY.md).
* Reversible filters, each documented as affecting the numerator or the denominator:
  * bibliography, quoted text, cited text and small matches;
  * repositories and sources, previous drafts and templates;
  * minimum match length.
* Report revisions; the evidence they are computed from is immutable.
* Assignment-level default filters.
* Attribution: one primary source per matched passage, alternate sources, and an explicit statement that the
  top-ranked source is not necessarily the original.

### Citations and quotations
* `cite-1`, rule-based (docs/CITATION_RECOGNITION.md):
  * citation styles: author–date, narrative, MLA, numeric, footnotes, and Greek forms;
  * quotation forms: straight, curly, guillemets, low-9, block quotes, and unclosed quotes;
  * bibliography detection.
* Match groups 1–5.

### Document integrity
`integrity-1` reports indicators with evidence and legitimate explanations, never a misconduct finding:
* zero-width and bidi control characters, and unusual whitespace;
* confusable characters (Unicode `confusables.txt` 18.0.0) and mixed-script words;
* replacement and private-use characters;
* DOCX hidden, white and tiny text, and tracked changes. White-text evidence includes the run shading and the
  page background, so a reviewer can judge whether the text was visible.

PDF rendering-based checks (text render modes, clipping, overlapping glyphs) are not implemented, and the
inspection's `coverage` says so.

### API
* 24 new paths, 57 in total (docs/API.md). All new object endpoints are scoped through `authz.py` and return
  404 when out of scope.
* `/similarity/coverage` reports the live status of every provider.

### Integration with Phase 1
* `POST /analyses` now creates real similarity and integrity runs.
* The AI-writing engine remains `MODEL_UNAVAILABLE`.
* Document deletion propagates to every Phase 2 table, and runs that used deleted evidence are marked stale.

## 2. Repository structure (Phase 2 additions)

```text
services/similarity/ag_similarity/   tokens, fingerprint, matching, approximate, minhash, intervals,
                                     citations, scoring, engine, safe_fetch, providers
services/integrity/ag_integrity/     inspector, data/confusables.txt (Unicode 18.0.0)
packages/core/ag_core/services/      indexing, repositories, similarity, similarity_pipeline,
                                     integrity, provider_status (+ changes to jobs, documents,
                                     capabilities, authz, config, models, cli)
apps/api/ag_api/routers/             repositories.py, similarity.py (+ documents.py, schemas.py)
migrations/versions/                 20261209_0002_similarity_engine.py
benchmarks/similarity/               run_benchmark.py
tests/                               unit: test_similarity_algorithms, test_similarity_policy,
                                     test_integrity_and_providers; integration: test_similarity;
                                     fixtures: similarity_corpus.py (TEST FIXTURES), providers/*.json
                                     (recorded real responses)
docs/                                SIMILARITY_ENGINE, FINGERPRINTING, SCORING_POLICY,
                                     CITATION_RECOGNITION, SOURCE_PROVIDERS, SIMILARITY_EVALUATION,
                                     PHASE_2_HANDOFF (new); API, DATABASE, FEATURE_PARITY, RESEARCH,
                                     SECURITY, PRIVACY, README, DEVELOPMENT_PROGRESS (updated)
```

## 3. APIs, schema and data contracts

* **Endpoints**: docs/API.md, "Repositories and permissions", "Sources", "Similarity", "Citations and
  integrity", plus the Phase 2 capability codes and error codes.
* **Schema**: docs/DATABASE.md. Migration `0002` adds 15 tables (43 in total), adds `documents.purpose` and
  extends `source_repositories`. Every new table cascades from `document_versions`, `sources` or
  `source_repositories`.
* **Run result**: `similarity_runs` holds params, scope, coverage and stats; `similarity_matches` holds the
  immutable evidence; `similarity_report_revisions` holds the filtered results.
* **Engine status in `analysis_runs`**: `similarity` and `integrity` write a real `result_summary`; every
  other engine has a null summary.

## 4. Installation

There are no new system dependencies. Install and migrate as in Phase 1:

```bash
UV_SYSTEM_CERTS=1 uv sync
AG_SECRET_KEY=… AG_DATABASE_URL=… .venv/bin/academicguard migrate   # applies 0002
```

**Optional settings.** These are all commented out in `.env.example`, and docs/SOURCE_PROVIDERS.md describes
them:
* `AG_SIMILARITY_*` tuning;
* `AG_SOURCE_URL_INGESTION_ENABLED`;
* `AG_ACADEMIC_PROVIDERS`, `AG_ACADEMIC_PROVIDER_CONTACT` and `AG_OPENALEX_API_KEY`.

**Example workflow:**
1. Create a repository: `POST /api/v1/repositories`.
2. Add sources: `POST /api/v1/repositories/{id}/sources`, or `academicguard import-sources`.
3. Run a comparison: `POST /api/v1/documents/{id}/similarity`.

## 5. Actual test results (executed 2026-12-10)

### Python
* Command: `timeout 900 .venv/bin/pytest -q`.
* Result: **285 passed, 0 failed, 0 skipped**, 1 warning (Starlette deprecation of `httpx` in `TestClient`)
  in 162.77 s.
* Raw output: `docs/test-results/phase2-pytest.txt`.

| Suite | Tests | Result | Covers |
|-------|------:|--------|--------|
| unit/test_similarity_algorithms (new) | 63 | 63 passed | Offsets (EN/EL), stable ids across processes (`PYTHONHASHSEED`), rolling = direct hash, winnowing vs naive reference, the guarantee threshold, density, collision rejection, exact boundaries, repeated/reordered passages, Smith–Waterman edit operations, approximate counting rule, MinHash/LSH, intervals |
| unit/test_similarity_policy (new) | 27 | 27 passed | Union scoring, filters and their numerator/denominator effects, groups, citation styles and quotation forms incl. Greek, bibliography |
| unit/test_integrity_and_providers (new) | 35 | 35 passed | Integrity flags (confusables in Greek/English words, no false flags on legitimate Greek/English text, zero-width, bidi, whitespace, replacement characters, DOCX formatting with rendering evidence), SSRF address policy, URL validation, private and mixed DNS answers refused before connecting, redirects to private addresses, size/paywall/type limits, HTML sanitizing, provider parsers on recorded responses, provider status codes |
| integration/test_similarity (new) | 27 | 27 passed | Indexing, duplicates, corrupt/tiny sources, concurrent indexing, controlled insertion with exact offsets, unrelated text, overlapping sources and alternates, Greek accents, substitutions, short matches, quotes/citations, bibliography, invalid filters, unprocessed documents, document comparisons and drafts, batch, assignment filters, cross-institution IDOR, owner scope/grants/redaction, explicit submission indexing, 3 deletion tests, search, providers disabled by default, metadata-only imports, citations and integrity endpoints |
| integration/test_celery_worker | 2 | 2 passed | Phase 1 test, plus a real worker over Redis indexing sources and running a similarity analysis |
| integration/test_jobs | 16 | 16 passed | Phase 1 suite; analyses/capabilities assertions updated to the new truthful codes |
| Phase 1 suites (language 27, docproc 36, config 1, migrations 3, auth 15, authz 10, documents_api 23) | 115 | 115 passed | Regression: unchanged behaviour |

**Total**: 132 Phase 1 tests + 153 new = 285.

### Web
* Command: `cd apps/web && npm test` (Vitest).
* Result: **14 passed** (2 files). The web code was not changed in Phase 2.
* Raw output: `docs/test-results/phase2-vitest.txt`.

### Lint and migrations
* `ruff check .` → "All checks passed!".
* `alembic check` → "No new upgrade operations detected."
* Raw output: `docs/test-results/phase2-lint-migrations.txt`.

### Benchmark
* Command: `.venv/bin/python benchmarks/similarity/run_benchmark.py --database-url … --distractors 200`.
* Corpus: 210 sources; 19 cases with ground truth by construction.
* Raw output: `docs/test-results/phase2-benchmark.json` and `phase2-benchmark-stdout.txt`.
* Full analysis: docs/SIMILARITY_EVALUATION.md.

Key measured values:
* Word precision is 1.0.
* Word recall is 0.944 over all cases, and 1.0 excluding the two documented limits.
* 18 of 19 scores equal the truth; the exception is dense substitutions, which are not retrievable.
* Character offsets were exact in 14 of 14 applicable cases.
* The primary source was correct in 19 of 19 cases.
* No evidence leaked across institutions (0 leaks).
* The median run takes 0.13 s.
* The LSH detection rate matches theory.

### Docker
* The backend image was rebuilt with Phase 2 code (`--build-arg INSTALL_OCR=false`). The build used a
  temporary, uncommitted Dockerfile copy that adds the sandbox CA (docs/ENVIRONMENT.md).
* Inside the image, the app loads 57 API paths, and the vendored confusables data reports version 18.0.0.
* The Compose stack was **not** brought up again in Phase 2.
* The web image was not rebuilt, because the web code is unchanged.

### Not executed in Phase 2
* No browser smoke test was run: there is no similarity UI yet.
* The OpenAlex and Crossref adapters were not run against the live APIs; their parsers are tested on recorded
  responses.

## 6. Known limitations

* **Dense edits are missed.** Passages where no identical run of 5 or more words survives (for example, every
  4th word substituted) are not retrieved. The limit is measured and documented (SIMILARITY_EVALUATION.md
  §4).
* **Paraphrase is not detected**, and neither is translation (el↔en). Semantic and translated matching are
  **unavailable**: there is no validated local model, and no external translation is used.
* **Boilerplate threshold.** Hashes that occur in more than 100 indexed versions are skipped during retrieval,
  so very common passages are deliberately not reported. Every skip is counted in `stats`.
* **Search ranking.** Full-text search uses `ts_rank_cd`, not BM25. Keyword mode uses AND semantics, and
  topical ranking is weak against vocabulary-similar documents (MRR@20 0.64 on the benchmark).
* **Citation recognition is rule-based.** Citation association means "a citation appears within 200
  characters in the same paragraph". It does **not** check that the cited work is the matched source.
  Footnote positions in DOCX are approximated by block ends.
* **Integrity inspection** does not render PDFs. Rendering-based checks (text drawn under images, clipping,
  colour in PDF) are not implemented.
* **Unchecked thresholds.** k, w, the 8-word minimum and the candidate caps are engineering defaults; they
  were not tuned on real data. The benchmark corpus is synthetic and small.
* **Not built:** cross-institution repositories, internet search, and the CORE, Europe PMC, arXiv, DOAJ and
  Greek repository adapters.
* **URL fetcher and proxies.** The fetcher cannot be used behind a mandatory egress proxy.
* **Audit gap.** Reading source text is not audited.
* **No UI.** The web UI shows no similarity reports (Phase 4).

## 7. Unresolved blockers

| Blocker | Impact | Action needed |
|---------|--------|---------------|
| Turnitin guide pages return 403 with a bot challenge | Reference behaviour remains *unverified*; our policies are documented as our own | Read the guides in a normal browser and update RESEARCH.md §3 and §5 |
| CORE, Europe PMC, arXiv, DOAJ and Hugging Face are not allowed by the environment's network policy | No adapters; no embedding model could be evaluated | Allow the hosts (or work elsewhere), then design and test the adapters. An embedding model must be validated as in ml/README.md before use |
| Debian mirrors blocked inside `docker build` (as in Phase 1) | OCR layer of the image still not built here | Build once on a normal machine |
| Patents US 6,757,675 and CA2810041C | Possible constraints on web comparison and on image/glyph highlighting | Legal review before production use and before Phase 4 highlighting |

No test was skipped because of a blocker.

## 8. Completion gate

| Gate item | Evidence |
|-----------|----------|
| Phase 1 functionality preserved | All 132 Phase 1 tests pass. Two tests (`test_analyses_report_unavailable_engines_without_scores`, `test_capabilities_are_truthful`) were updated to the truthful Phase 2 codes |
| Sources can be ingested and indexed | `test_sources_are_indexed_with_counts_and_fingerprints`, real Celery worker test, benchmark (210 sources) |
| Exact matches with correct offsets | `test_controlled_insertion_exact_offsets_and_score`; benchmark char offsets exact 14/14 |
| Approximate matches count only identical words | Unit tests; benchmark approximate precision 1.0 |
| Hash collisions never accepted | `test_hash_collisions_are_never_accepted`, `test_collision_does_not_hide_real_match` |
| Score = union of matched words ÷ eligible words | Policy unit tests; integration overlap test; benchmark 18/19 equal to truth (the exception is a documented retrieval limit) |
| Reversible filters with documented effects | `test_bibliography_exclusion_changes_numerator_and_denominator`, `test_quoted_and_cited_passage_groups_and_exclusions`, revision tests |
| Unavailable features return explicit statuses, never numbers | Semantic, translated, internet and AI statuses tested; `NOT_ELIGIBLE` with null scores when there are no targets |
| Object-level authorization, IDOR | `test_no_cross_institution_leakage_and_idor`, `test_owner_scope_grants_and_passage_redaction`; benchmark 0 leaks |
| Deletion propagates | Three deletion tests (source, compared document / indexed submission, repository) |
| Submissions never indexed automatically | `test_submissions_are_indexed_only_explicitly_with_an_authorization_basis` |
| External transmission off by default | `test_url_ingestion_disabled_and_providers_disabled_by_default`; provider status codes |
| Measured evaluation with independent ground truth | docs/SIMILARITY_EVALUATION.md, `docs/test-results/phase2-benchmark.json` |
| Migrations | `alembic check` clean; `test_migrations` (upgrade, models = migrations, downgrade/re-upgrade) |

## 9. Requirements for Phase 3 (AI-writing analysis), proposed

1. Read the research references that Phase 3 needs (AI whitepaper and guides) with normal internet access,
   and update RESEARCH.md. Until then, treat every vendor behaviour as an *unverified assumption*.
2. Build documented datasets under `ml/` with licences and provenance. These must include **human-written
   Greek** academic text, and English text by non-native writers, for measuring false positives.
3. A model may run only after it has a `model_registry_entries` row with status `validated` and evaluation
   evidence: per-language false-positive rates and calibration (CLAUDE.md rule 3). Until then, the API keeps
   returning `AI_MODEL_UNAVAILABLE` with a null summary.
4. Use the Phase 1 qualifying-text policy and sentence spans. Store window and sentence predictions with
   layer-B offsets, `model_id` and calibration version (DATABASE.md §4).
5. Keep AI indications separate from similarity results. Never combine them into one score.
6. EU AI Act and GDPR assessment of the detector (PRIVACY.md §6, items 3 and 4) before any detector is
   enabled.
7. Carry-overs from Phase 2:
   * an audit event for reading source text;
   * per-user rate limits;
   * legal review of the two patents before the Phase 4 report viewer;
   * an optional validated multilingual embedding model for semantic and translated candidates. That would
     be a separate evaluation, and semantic similarity must never be shown as a copied-text percentage.
