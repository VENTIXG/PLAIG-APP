# Performance benchmarks (Phase 5)

Measured on 2026-12-10 in the development sandbox: **4 CPUs, 15.7 GB RAM**, PostgreSQL 16 and Redis on the same
host, API with 2 uvicorn workers, one Celery worker with **concurrency 4**, no other load (the test suite was
not running). Command:

```bash
BENCH_WORKER_CONCURRENCY=4 BENCH_DB_URL=postgresql+psycopg://…/academicguard_bench scripts/benchmark.sh
# defaults: --sources 400 --source-words 2500 --concurrent 8 --batch 20
```
Raw results: `docs/test-results/phase5-benchmark.json`. Texts are synthetic (vocabulary drawn from the
project docs; each test document has ~20 % of its words copied from an indexed source in five inserted passages, and the measured filtered similarity was 19.4–20.0 %); timings come
from the stored job-stage timestamps, CPU and RSS from `/proc` of the worker process tree. One run per
size: treat differences under ~0.2 s as noise.

## 1. Single documents (pasted text, then a similarity check against 400 sources / 1.0 M words)

| Words | Processing | of which STRUCTURE | Similarity | of which candidates | PDF export | JSON export | Total wall (upload → report) |
|---|---|---|---|---|---|---|---|
| 309 | 0.26 s | 0.02 s | 0.24 s | 0.14 s | 0.25 s (first PDF, font load) | 0.03 s | 0.98 s |
| 1,015 | 0.28 s | 0.04 s | 0.39 s | 0.16 s | 0.04 s | 0.02 s | 0.94 s |
| 2,516 | 0.37 s | 0.11 s | 0.25 s | 0.12 s | 0.04 s | 0.02 s | 0.94 s |
| 5,001 | 0.52 s | 0.21 s | 0.37 s | 0.17 s | 0.04 s | 0.03 s | 1.15 s |
| 10,008 | 0.58 s | 0.31 s | 0.73 s | 0.38 s | 0.05 s | 0.02 s | 1.59 s |
| 30,003 | 1.38 s | 0.95 s | 1.96 s | 1.00 s | 0.10 s | 0.03 s | 3.73 s |

Worker process tree peak RSS: 513–540 MB in total (main + 4 children). Median upload HTTP time 0.024 s.

## 2. Bottleneck found and fixed: quadratic sentence segmentation

The first Phase 5 run (`docs/test-results/phase5-benchmark-before-segmentation-fix.json`, 20 sources, worker
concurrency 2) showed processing time growing quadratically, all of it in the STRUCTURE stage:

| Words | Processing before | Processing after |
|---|---|---|
| 5,000 | 4.22 s (STRUCTURE 3.99 s) | 0.52 s (0.21 s) |
| 10,000 | 16.02 s (STRUCTURE 15.75 s) | 0.58 s (0.31 s) |
| 26,522 / 30,003 | 105.10 s (STRUCTURE 104.69 s) | 1.38 s (0.95 s) |

Cause: abbreviation checks searched backwards from each candidate boundary to the start of the text. Fix:
bounded 256-character look-behind (`services/language/ag_language/segmentation.py`); a unit test asserts
identical output to the unbounded reference on 600 sentences and linear scaling.

## 3. Throughput

| Scenario | Result |
|---|---|
| Repository indexing: 400 sources × 2,500 words (1,002,534 words) | 62.0 s wall, **16,179 words/s**, 112 CPU-s (1.8 cores busy on average), peak RSS 602 MB |
| 8 concurrent 2,500-word documents (processing + similarity) | 2.09 s wall → **229 documents/min**; 1.4 cores busy |
| Assignment batch: 20 submissions × 1,000 words, compared within the assignment and against the repository | 3.60 s wall; 2.6 cores busy |

## 4. AI-writing inference (timing only — the model is NOT validated)

The Phase 3 English artefact was loaded directly for timing; it never runs in the application.
Cold load 0.027 s; inference 0.006 s (300 words), 0.058 s (2,500), 0.21 s (10,000), 0.69 s (30,000).
These numbers say nothing about accuracy.

## 5. Database (query plans: `docs/test-results/phase5-query-plans.txt`)

Database after the run: 139.8 MB; `source_fingerprints` 80.9 MB (399,949 rows) is the largest table.

| Query | Plan | Time |
|---|---|---|
| Candidate lookup, 5,000 probe hashes (half present) | Index scan on `ix_source_fingerprints_lookup (config_id, hash, repository_id)` | 10.6 ms |
| Document listing (teacher scope) | Seq scan of a 434-row table (cheaper than the index at this size) | 0.16 ms |
| Source full-text search (3 language configurations) | Bitmap OR over the GIN index `ix_source_versions_search_vector` | 1.2–3.9 ms |
| Overview dashboard (23 statements) | All ≤ 1.4 ms | 46 ms warm (200 ms first call) |

No missing index or N+1 pattern with measurable cost was found at this scale. The largest remaining cost in
candidate retrieval is the pure-Python MinHash signature (0.85 s of the 1.0 s at 30,000 words; profiled with
cProfile). Pure-Python variants were measured at most 13 % faster, so the code was left unchanged; a native
or NumPy implementation is the next step if larger documents become common (NumPy is not a runtime
dependency today).

## 6. Not measured

* More than one worker host, or a remote database.
* OCR throughput (OCR not available in the benchmark environment).
* Browser rendering time of very long reports (not benchmarked; see the frontend notes in FINAL_AUDIT.md).
