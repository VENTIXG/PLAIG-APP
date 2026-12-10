# Evaluation summary (all phases)

This page indexes the evaluation evidence. Every figure links to a machine-written report or a test that was
run; nothing is estimated. "Synthetic" means ground truth built by construction, not real student data.

| Area | Evidence | Data | Result | Status |
|---|---|---|---|---|
| Similarity engine (Phase 2) | docs/SIMILARITY_EVALUATION.md, `docs/test-results/phase2-benchmark.json` | 19 constructed cases, 210 sources | Word precision 1.0; word recall 0.944 (1.0 excluding the two documented limits); candidate recall 16/17 | Implemented and tested (synthetic) |
| Independent similarity validation (Phase 5) | `tests/integration/test_independent_similarity_validation.py` (18 tests) | Hand-written passages not used in development (`tests/fixtures/independent_corpus.py`), hand-computed expected percentages | All 18 pass: exact duplicate 100 %, unrelated 0 matches, partial copy 35.62 % with exact offsets, overlaps counted once, exclusions, reordering, minor edits, common terminology, cited quotations, bibliography | Implemented and tested |
| Greek similarity (Phase 5) | same file, Greek cases | Greek passages | Identical text, uppercase/unaccented, NFD accents, final sigma, Greek–English mixing, «» quotations, Βιβλιογραφία section — all pass; highlights on the original characters | Implemented and tested |
| Document processing (Phase 5) | `tests/integration/test_document_processing_validation.py` (8 tests) | Hand-counted words/sentences | Counts match hand counts for English, Greek punctuation (`;` question mark, ano teleia), abbreviations, unusual Unicode, code blocks, mixed language, bibliography | Implemented and tested |
| Scoring (Phase 5) | `tests/unit/test_similarity_policy.py` | Edge cases | Rounding can no longer show 0.00 % for a real match or 100.00 % for a partial one (fixed) | Implemented and tested |
| Report consistency (Phase 5) | `scripts/acceptance_test.py` step 18 on the Docker stack | Greek submission | Database, API, PDF, CSV and JSON agree (51.85 %, 28.4 % after exclusion) | Tested |
| AI-writing, English (Phase 3) | docs/AI_DETECTION_EVALUATION.md, `ml/evaluation/reports/evaluate-en.json` | HC3 + MAGE held-out and OOD splits | 7 of 8 criteria pass; OOD human FPR 7.26 % > 5 % | **Not validated → unavailable** |
| AI-writing, Greek (Phase 3) | `ml/evaluation/reports/greek-feasibility.json` | 4 public Greek sources | Classes separable by genre only (73.7 % of human Wikipedia flagged) | **Insufficient data → unavailable** |
| AI-writing, new independent evaluation (Phase 5) | – | No additional labelled data was available | **Not performed** | – |
| Translated / semantic matching | – | No local model | Not evaluated | Unavailable |
| Performance (Phase 5) | docs/PERFORMANCE_BENCHMARKS.md | Synthetic, 1.0 M-word repository | 30,000 words processed and compared in 3.3 s | Measured |

## False-positive risk review (Phase 5)

* **Similarity**: false positives come from legitimate shared text (quotations, references, templates, common
  phrases). Mitigations, all tested: quotation and citation recognition, bibliography exclusion, minimum match
  length (8 words), high-frequency-hash skipping, source exclusion, reversible revisions. Residual risk:
  accent folding merges accent-only word pairs (KNOWN_LIMITATIONS.md §6).
* **AI writing**: the measured risks (25 % FPR on dialogue transcripts, 5.26 % on short windows, untested on
  student and non-native writing, 99.6 % on Greek with the English model) are the reason no model runs. The
  release gate (MODEL_CARD.md §3) now recomputes the criteria from measured values and blocks fixtures.
* **Integrity**: observations are presented with innocent explanations; no score is computed.
