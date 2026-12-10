# Similarity engine evaluation (Phase 2)

Every number in this document was **measured**. The raw output is in
`docs/test-results/phase2-benchmark.json`, and the console output (including wall time) is in
`docs/test-results/phase2-benchmark-stdout.txt`. The benchmark runs on a synthetic, hand-written corpus. It
**does not** measure performance on real student work, on real plagiarism cases or at production scale.
Read every figure with that in mind.

## 1. Method

### Ground truth by construction
The benchmark never uses the detector's own output as ground truth.
* Each case document is assembled from labelled parts:
  * hand-written source passages (`tests/fixtures/similarity_corpus.py`: English rivers, printing, gardens,
    volcanoes, chess and sleep; Greek nautilia, elies, vyzantio and kairos);
  * hand-written filler text that shares no passage with any source.
* While a document is assembled, the benchmark records **which word indices** were copied from which source,
  and which word indices were substituted. Substituted words are excluded from the truth.
* The benchmark checks that the stored layer-B text is identical to the constructed text, and that the
  engine's word count equals the number of whitespace-separated words. That correspondence lets token
  indices be compared with the truth directly.

### Pipeline under test
The benchmark exercises the real application, not the algorithms in isolation:
* a fresh PostgreSQL database migrated with Alembic (`0001 → 0002`);
* the FastAPI app through its HTTP interface (TestClient);
* sandboxed extraction;
* jobs dispatched inline;
* three users in two institutions;
* a random password generated per run.

### Corpus
* 10 real fixture sources.
* 200 synthetic **distractor** sources of 400 words each, drawn at random (with a fixed seed) from the English
  corpus vocabulary. Each distractor ends with the same 10-word phrase, "on the other hand, it is important to
  note that", to test boilerplate handling.
* 210 indexed sources in total.

### What counts as detected
Detected evidence means the matches that the default report counts, i.e. those with at least 8 matched words.
* For exact matches, every token in the document interval counts.
* For approximate matches, only the **identical aligned positions** count, which is the same rule the score
  uses (docs/SCORING_POLICY.md §1).

### Command
```bash
.venv/bin/python benchmarks/similarity/run_benchmark.py \
  --database-url postgresql+psycopg://academicguard:academicguard_dev@localhost:5432/academicguard_bench \
  --distractors 200 --out docs/test-results/phase2-benchmark.json
```
Recorded at 2026-12-10T01:18:06Z. Environment: Python 3.12.3, Linux x86_64, 4 CPUs, PostgreSQL 16 on the same
machine. Wall time 1 m 50 s (`real 1m49.991s`).

## 2. Per-case results (19 cases)

| Case | What it tests | Doc words | Truth words | Reported union | Score / expected % | Precision | Recall | Boundary err. | Char offsets exact |
|---|---|---:|---:|---:|---|---:|---:|---|---|
| identical_rivers | identical to an English source | 95 | 95 | 95 | 100.0 / 100.0 | 1.0 | 1.0 | 0 | yes |
| identical_vyzantio | identical to a Greek source | 71 | 71 | 71 | 100.0 / 100.0 | 1.0 | 1.0 | 0 | yes |
| unrelated_en | no shared passage (EN) | 108 | 0 | 0 | 0.0 / 0.0 | — | — | — | — |
| unrelated_el | no shared passage (EL) | 74 | 0 | 0 | 0.0 / 0.0 | — | — | — | — |
| partial_copy_8w | 8 copied words | 116 | 8 | 8 | 6.9 / 6.9 | 1.0 | 1.0 | 0 | yes |
| partial_copy_12w | 12 copied words | 120 | 12 | 12 | 10.0 / 10.0 | 1.0 | 1.0 | 0 | yes |
| partial_copy_20w | 20 copied words | 128 | 20 | 20 | 15.62 / 15.62 | 1.0 | 1.0 | 0 | yes |
| partial_copy_40w | 40 copied words | 148 | 40 | 40 | 27.03 / 27.03 | 1.0 | 1.0 | 0 | yes |
| partial_copy_el_25w | 25 copied Greek words | 99 | 25 | 25 | 25.25 / 25.25 | 1.0 | 1.0 | 0 | yes |
| greek_accents_case | Greek passage, accents removed, upper case | 104 | 30 | 30 | 28.85 / 28.85 | 1.0 | 1.0 | 0 | yes |
| two_sources_adjacent | two adjacent passages from two sources | 163 | 55 | 55 | 33.74 / 33.74 | 1.0 | 1.0 | 0, 0 | yes |
| substitutions_every_9th | every 9th word replaced | 162 | 48 | 48 (approx.) | 29.63 / 29.63 | 1.0 | 1.0 | 0 | n/a¹ |
| **substitutions_every_4th** | every 4th word replaced | 156 | 36 | **0** | **0.0 / 23.08** | — | **0.0** | not found | — |
| deletions_every_10th | every 10th source word deleted | 162 | 54 | 54 (approx.) | 33.33 / 33.33 | 1.0 | 1.0 | 0 | yes |
| reordered_sentences | source sentences shuffled | 84 | 84 | 84 | 100.0 / 100.0 | 1.0 | 1.0 | 0 ×4 | yes |
| cited_quote | quoted + cited passage | 135 | 20 | 20 | 14.81 / 14.81 | 1.0 | 1.0 | 0 | yes |
| missing_quotes | copied without quotation marks | 128 | 20 | 20 | 15.62 / 15.62 | 1.0 | 1.0 | 0 | yes |
| mixed_language | English passage inside Greek text | 99 | 25 | 25 | 25.25 / 25.25 | 1.0 | 1.0 | 0 | yes |
| **translated_el_to_en** | English translation of a Greek source | 144 | 0² | 0 | 0.0 / 0.0 | — | — | — | — |

¹ The truth for this case excludes the substituted words, so the expected character span is not one
contiguous span. The character-offset check is therefore not applicable.
² Translated matching is **unavailable** (`TRANSLATED_MATCHING_UNAVAILABLE` is recorded on the run). The
truth for this case is 0 *verifiable identical words*. The 0.0 is **not** evidence that the document is
original; the run says that cross-language matching was not performed.

### Additional checks per case
* **Primary source.** It was correct in all 19 cases.
* **Unexpected sources.** No case had unexpected sources in counted evidence (0 in every case).
* **cited_quote.**
  * The quotation was detected.
  * Citation status `cited_nearby`, association `consistent`.
  * After a report revision with `exclude_quoted: true`, the union fell from 20 to **0**.
* **missing_quotes.** The match was placed in group 1 (not quoted, no nearby citation; docs/SCORING_POLICY.md §5).

## 3. Summary metrics

| Metric | Value |
|---|---|
| Word precision (micro, all cases) | **1.0** |
| Word recall (micro, all cases) | **0.944** |
| Word recall (micro, excluding the two documented limits) | **1.0** |
| Candidate recall: expected sources found | **0.9412** (16 of 17; the miss is substitutions_every_4th) |
| Approximate-match word precision | **1.0** |
| Cases whose reported union equals the truth | **18 / 19** |
| Cases with exact character offsets (where applicable) | **14 / 14** |
| Similarity run time (HTTP request → completed run, inline job) | median **0.1275 s**, max **0.1741 s** |
| Peak Python heap during runs (tracemalloc) | **385,545 B** |

## 4. Known limits shown by the benchmark

1. **Dense substitutions.** When every 4th word is substituted, the longest identical runs have 3 words,
   which is fewer than k = 5. No 5-gram survives, so the fingerprint index cannot retrieve the source, and the
   approximate aligner is never reached.
   * The test suite documents the threshold. Every 9th word (runs of 8) is found. The guarantee
     t = k + w − 1 = 8 means that any identical run of at least 8 words shares a winnowed fingerprint.
   * Lowering k would increase recall on such cases at the cost of more noise. That trade-off was **not**
     evaluated in this phase.
2. **Translation.** Cross-language matching is not available; see docs/SOURCE_PROVIDERS.md §5.
3. **Paraphrase.** There is no semantic candidate retrieval: no validated embedding model exists. Rewording
   that leaves no identical run of 8 or more words is not reported. No paraphrase case was constructed,
   because the result is known to be "not detected".

## 5. Boilerplate (high-frequency) handling

| | Value |
|---|---|
| Shared phrase | 10 words, present in 200 of 210 sources |
| `max_hash_df` | 100 |
| High-frequency hashes skipped in the probe document's lookup | 2 |
| Candidates verified for the probe | 0 |
| Union reported for the probe | 0 |

The probe document contained only the shared phrase. Its hashes occur in more than `max_hash_df` indexed
versions, so they are skipped during retrieval, and the phrase is **not reported**. This is a deliberate
policy, not a detector error. The phrase *is* a verified textual overlap. If fewer sources contained it, it
would be reported like any other 10-word match. The setting is `AG_SIMILARITY_MAX_HASH_DF`, and the skipped
count is stored in every run's `stats.candidates.high_frequency_skipped`.

## 6. MinHash/LSH detection rate vs theory

Synthetic set pairs of size 200 at a controlled Jaccard similarity J were used, 400 trials each. The
configuration is 128 permutations in 32 bands of r = 4 rows. Theory: P(candidate) = 1 − (1 − J^r)^b.

| J | 0.1 | 0.2 | 0.3 | 0.4 | 0.5 | 0.6 | 0.8 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Measured | 0.007 | 0.070 | 0.228 | 0.525 | 0.860 | 0.993 | 1.000 |
| Theoretical | 0.003 | 0.050 | 0.229 | 0.564 | 0.873 | 0.988 | 1.000 |

Measured and theoretical rates agree within sampling noise; at 400 trials the standard error is about 0.025
near p = 0.5.

LSH is used **only** to find candidates for whole-document near-duplicates. It never contributes to a score
(docs/FINGERPRINTING.md §8).

## 7. Indexing cost and index size (210 sources)

| Metric | Value |
|---|---|
| Tokens indexed | 83,176 |
| Winnowed fingerprints | 32,719 |
| Fingerprint density | 0.3934 (expected for random input: 2/(w+1) = 0.4) |
| Time per source: upload + sandboxed extraction + processing + indexing | median **0.3475 s**, p95 **0.3991 s** |
| `source_fingerprints` relation | 7,102,464 B (≈ 33,821 B per source, including indexes) |
| `source_lsh_bands` | 1,703,936 B |
| `source_minhash` | 327,680 B |
| `source_versions` (includes `tsvector`) | 2,260,992 B |
| `document_texts` | 548,864 B |

Relation sizes come from `pg_total_relation_size` and include indexes and page overhead. On a corpus this
small, the per-source figure is dominated by fixed page overhead. **Extrapolating these numbers to large
corpora is not supported by this measurement.**

## 8. Full-text source search

PostgreSQL `tsvector` with `ts_rank_cd` was used, **not** BM25. The query set had 11 queries, run 5 times each
(55 requests).

| Query | Mode | Expected source | Rank | Hits |
|---|---|---|---:|---:|
| molten rock | keyword | volcanoes | 1 | 80 |
| printing press | keyword | printing | **not found** | 0 |
| community gardens soil | keyword | gardens | 5 | 57 |
| ελαιοτριβείο | keyword | elies | 1 | 1 |
| ναυτιλία λιμάνια | keyword | nautilia | 1 | 1 |
| memory sleep | keyword | sleep | 4 | 117 |
| chess opening | keyword | chess | **12** | 106 |
| satellite radar | keyword | volcanoes | 2 | 65 |
| quiet pools | phrase | rivers | 1 | 2 |
| movable letters | phrase | printing | 1 | 2 |
| τον χειμώνα | phrase | elies | 1 | 1 |

### Results
* Latency: median **0.0198 s**, p95 **0.0584 s**.
* MRR@20: **0.6394**.

### Weak spots, reported as measured
* **"printing press" returns nothing.** The source text contains "printers" and "reprinted" but never "press".
  Keyword mode requires every term to match (AND semantics).
* **Keyword queries rank poorly against the distractors.** The distractors are random draws from the same
  vocabulary, so they contain the query terms too. This is pessimistic compared with real text, but it shows
  that `ts_rank_cd` gives no strong preference to the topical source.
* **Phrase queries ranked the expected source first in all three cases.**

## 9. Authorization

| Check | Result |
|---|---|
| Institution B's run matched B's own repository | yes |
| Evidence from institution A's sources in B's run | 0 |
| Evidence from institution B's sources in A's 19 runs | 0 |
| A user of institution A can read B's run | no (404) |

The integration tests cover the same properties in more depth (§10): IDOR across all new object endpoints,
owner-scoped repositories, explicit grants and passage redaction.

## 10. Automated tests

Phase 2 added these tests:
* `tests/unit/test_similarity_algorithms.py`: 63 tests. Covers tokenization offsets, persistent hashing
  (including a `PYTHONHASHSEED` subprocess check), rolling vs direct hash, winnowing against a naive
  reference and its density, the robust-winnowing guarantee, collision rejection with a degenerate hash
  function, Smith–Waterman, MinHash and LSH.
* `tests/unit/test_similarity_policy.py`: 27 tests. Covers intervals and union scoring, filters, exclusions,
  groups, and citation and quotation recognition, with Greek cases.
* `tests/unit/test_integrity_and_providers.py`: 35 tests. Covers integrity flags, the SSRF fetch policy and
  the provider parsers against recorded responses.
* `tests/integration/test_similarity.py`: 27 end-to-end tests through the HTTP API with PostgreSQL.
* `tests/integration/test_celery_worker.py::test_worker_indexes_sources_and_runs_similarity`: a real Celery
  worker with Redis.

The results of the final full run are recorded in docs/PHASE_2_HANDOFF.md and
`docs/test-results/phase2-pytest.txt`.

## 11. What this evaluation does **not** show

* Performance on real student submissions or on real plagiarism cases. There was no labelled real-world
  dataset; none was fabricated.
* Behaviour at production scale: thousands of sources, concurrent users, a large inverted index.
* Comparison with any commercial product. No such comparison was made, and none is claimed.
* Recall for paraphrase, translation or obfuscation beyond what the cases above construct.
* Calibration of the default thresholds: k = 5, w = 4, minimum of 8 words, `max_hash_df` = 100. These are
  engineering defaults (docs/FINGERPRINTING.md §2), not values tuned on data.
