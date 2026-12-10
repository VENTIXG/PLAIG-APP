# Similarity engine (Phase 2)

AcademicGuard's similarity engine finds verified textual overlap between a submitted document and
(a) sources indexed in repositories the requester may use and (b) other documents the requester can
access. It is an **independent design** built from published algorithms (Rabin–Karp, winnowing,
MinHash/LSH, Smith–Waterman). It does not reproduce any vendor's proprietary matching
implementation, parameters or corpus, and its percentages are not comparable with other products'.

**Coverage is exactly what is indexed.** A run searches only the repositories and documents listed
in its `coverage` record. There is no internet, publisher or third-party submission corpus unless an
operator indexed such sources. "No match" means "no match within this coverage", never "original".

Related documents: [FINGERPRINTING.md](FINGERPRINTING.md) (hashing, winnowing, index, MinHash),
[SCORING_POLICY.md](SCORING_POLICY.md) (the percentage and filters),
[CITATION_RECOGNITION.md](CITATION_RECOGNITION.md), [SOURCE_PROVIDERS.md](SOURCE_PROVIDERS.md),
[SIMILARITY_EVALUATION.md](SIMILARITY_EVALUATION.md) (measured results).

## 1. Components and layering

| Layer | Location | Responsibility |
|-------|----------|----------------|
| Pure algorithms | `services/similarity/ag_similarity/` | tokens, rolling hash, winnowing, exact matching, Smith–Waterman, intervals, MinHash/LSH, citations, scoring, SSRF-safe fetcher, provider adapters. No database, no web framework, no `ag_core` import. |
| Integrity inspector | `services/integrity/ag_integrity/` | character and formatting signals (not part of the similarity score). |
| Business logic | `packages/core/ag_core/services/` | `repositories.py` (repositories, permissions, sources, search, retention), `indexing.py` (SOURCE_INDEXING job), `similarity_pipeline.py` (the 16 stage functions), `similarity.py` (runs, revisions, comparisons, match redaction), `integrity.py`, `provider_status.py`. |
| Authorization | `packages/core/ag_core/authz.py` | `repository_scope`, `get_repository`, `can_manage_repository`, `can_view_passages`, `matchable_repository_ids`, `get_source`, `get_similarity_run`, `get_similarity_match`. Out of scope → 404. |
| Adapters | `apps/api/ag_api/routers/{repositories,similarity}.py`, `apps/worker` | thin HTTP / Celery adapters. |

Jobs follow the Phase 1 rules: the database row is the source of truth, dispatch happens after
commit, every stage is recorded with its real status (`completed`, `skipped`, `unavailable`),
leases and recovery are shared (`jobs.claim_job`, `StageRunner`, `handle_job_exception`).

## 2. The 16-stage pipeline (SIMILARITY_ANALYSIS job)

Each stage is a separately testable function in `similarity_pipeline.py`; `similarity.run_similarity_job`
runs them in order and records each as an `analysis_job_stages` row with a content-free `detail`.

| # | Stage | Function | What it does | Failure behaviour |
|---|-------|----------|--------------|-------------------|
| 1 | RETRIEVE_TEXT | (job) + `bibliography_spans` | loads layer B, blocks, bibliography spans, footnote markers | missing text → `DOCUMENT_TEXT_MISSING` |
| 2 | SELECT_PROFILE | `select_profile` | fixes normalization profile, tokenizer and fingerprint config version | config changed since request → `FINGERPRINT_CONFIG_CHANGED` |
| 3 | TOKENIZE | `tokenize`, `token_intervals_for_chars` | similarity tokens with original offsets; bibliography token intervals | – |
| 4 | FINGERPRINT | `fingerprint` | all k-gram hashes of the query + winnowed fingerprints | – |
| 5 | RETRIEVE_CANDIDATES | `retrieve_candidates`, `load_target_tokens` | inverted-index lookup restricted to the run's repositories, high-frequency hashes skipped, LSH union, own source records excluded, top-N; comparison documents added | a target without text is recorded in `coverage.failures` and the run becomes `PARTIAL` |
| 6 | VERIFY_EXACT | `verify_exact` | hash hits verified token by token, maximal extension, collisions rejected and counted | – |
| 7 | VERIFY_APPROXIMATE | `verify_approximate` | seed chains → Smith–Waterman on candidate regions | `skipped` when disabled |
| 8 | SEMANTIC_CANDIDATES | `semantic_candidates` | **unavailable**: no validated embedding model (`SEMANTIC_MODEL_UNAVAILABLE`) | never affects verified matches |
| 9 | TRANSLATED_CANDIDATES | `translated_candidates` | **unavailable**: no local translation/embedding model (`TRANSLATED_MATCHING_UNAVAILABLE`) | never affects verified matches |
| 10 | CITATIONS | `classify_citations` | quote status, nearby citation, association with source metadata, group 1–5 | – |
| 11 | RESOLVE_OVERLAPS | `resolve_overlaps` | union and attribution clusters over all raw evidence | – |
| 12 | RAW_SIMILARITY | `raw_similarity` | unfiltered union ÷ document words | – |
| 13 | APPLY_EXCLUSIONS | `apply_exclusions` | the run's filters (SCORING_POLICY.md) | – |
| 14 | FILTERED_SIMILARITY | `filtered_similarity` | union ÷ eligible words | `NO_ELIGIBLE_WORDS` → null, never 0 |
| 15 | PERSIST_EVIDENCE | (job) | matches, citation/quotation/bibliography annotations | one transaction with 16 |
| 16 | REPORT | (job) | report revision 1, `analysis_runs` row (engine `similarity`), coverage, stats | – |

Optional stages that are unavailable (8, 9, internet search) are listed in
`coverage.optional_stages` and `coverage.partial_reasons`. They never invalidate the verified
local matches; a run is `PARTIAL` only when part of its *selected* coverage could not be
compared (e.g. a target's text vanished).

## 3. Comparison modes

| Mode | Request | Notes |
|------|---------|-------|
| Submission → reference repositories | `search_repositories=true` (default), optional `repository_ids` | defaults to every repository the requester may match against; explicit ids outside scope → 404 |
| Submission → submission | `compare_document_ids` | each document must be accessible to the requester and in the same institution |
| Within class / assignment | `compare_assignment_submissions=true` | all submissions of the document's assignment |
| Cross-class | `compare_classroom_ids` | classrooms the requester can access |
| Previous drafts | automatic for the same pseudonymous student and assignment with a lower attempt number | labelled `previous_draft`; `include_previous_drafts=false` removes them from the comparison set; filter `exclude_previous_drafts` removes them from the score only |
| Batch | `POST /assignments/{id}/similarity/batch` | one run per processed submission |

Safeguards: a document is never compared with itself; documents whose text came from the
document (its own indexed source record, any version) are excluded at candidate retrieval
(`own_source_records_excluded`); byte-identical comparison documents are flagged
`identical_file`; a byte- or text-identical *source* is stored as `duplicate` and not indexed twice.

## 4. Repositories, permissions and passage visibility

* A repository has a **scope**: `institution` (all active members; created by institution admins),
  `classroom` (that classroom's teachers; created by its owner or an admin) or `owner`.
* Explicit grants (`repository_permissions`) add `match` (use for matching) or `view` (also see
  passages) for a classroom's teachers or a single user of the same institution.
* `passage_visibility = full | match_only`. With `match_only` (the default for
  `previous_submissions`), requesters see that a passage matched and which source record matched,
  but the *source* passage text is redacted (`source_passage: null, source_passage_redacted: true`)
  unless they manage the repository or hold a `view` grant. The submitted document's own passage is
  always visible to whoever can see the document.
* The repositories a run may use are fixed when it is requested and stored in `scope`; the worker
  never widens them.

## 5. Evidence model

Every `similarity_matches` row stores: kind (`exact` | `approximate`), the target (source version or
compared document version), document token interval and **layer-B character offsets**, source
token interval and offsets, matched word count, alignment (approximate: CIGAR, score, identity,
identical positions, substituted pairs, inserted and deleted positions), quote/citation status,
citation association, group and attribution reasons. Passages are not duplicated in the table:
they are sliced from layer B at read time, so `raw_text[start:end]` is always the evidence.
Matches cascade-delete with their run, their source version or the compared document version.

## 6. Status of capabilities

| Capability | Status | Notes |
|------------|--------|-------|
| Exact verified matching, maximal extension | implemented | collisions rejected |
| Approximate matching (Smith–Waterman) | implemented | only on candidate regions; see FINGERPRINTING.md §7 for what cannot be retrieved |
| MinHash/LSH candidates, near-duplicate sources | implemented | candidate retrieval only, never a score |
| Union scoring, attribution with alternates, reversible filters, revisions | implemented | |
| Submission/draft/batch comparisons | implemented | |
| Full-text search (PostgreSQL) | implemented | `ts_rank_cd`, not BM25 (FINGERPRINTING.md §9) |
| Citation/quotation recognition | experimental | rule-based; see CITATION_RECOGNITION.md |
| Integrity inspection | experimental | PDF rendering checks not implemented |
| Academic metadata import (OpenAlex, Crossref) | experimental, disabled by default | metadata only |
| Single public URL ingestion | implemented, disabled by default | SSRF-protected |
| Semantic candidates | unavailable | no validated model |
| Translated (el↔en) matching | unavailable | no local model; no external translation |
| Internet search | unavailable / blocked | no provider adapter, needs licence and review |
| CORE, Europe PMC, arXiv, DOAJ, Greek repositories | blocked | hosts not reachable from the development environment |

## 7. Performance characteristics (measured: SIMILARITY_EVALUATION.md)

For a document of n tokens: tokenization, hashing and winnowing are O(n); candidate lookup is one
indexed query per 5,000 distinct hashes; exact verification is O(n + m + hits) per candidate of m
tokens; Smith–Waterman is O(a·b) per candidate region with regions capped at 400 tokens. Index size
grows with ≈ 2/(w+1) fingerprints per source token (measured 0.39 at w = 4).
