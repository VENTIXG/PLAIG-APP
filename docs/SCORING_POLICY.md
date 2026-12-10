# Similarity scoring policy (`score-1`)

Code: `services/similarity/ag_similarity/scoring.py` (`compute_report`). Unit tests:
`tests/unit/test_similarity_policy.py`.

## 1. Definition

Positions are similarity-token (word) indices `0 … N−1` of one submitted document version
(FINGERPRINTING.md §1). Intervals are half-open `[start, end)`.

    E = all positions − REGION exclusions                (eligible positions)
    U = ⋃ counted positions of every match that survives the MATCH and SOURCE filters, ∩ E
    filtered_similarity = |U| / |E| × 100          (rounded to 2 decimals)
    raw_similarity      = |⋃ positions of all raw evidence| / N × 100

* An exact match contributes every position of its run; an approximate match contributes only its
  **identical aligned positions** (substituted and inserted words never count).
* Overlapping matches, from one or several sources, are counted **once** (set union).
  Example (tested): N = 1000, source A = [0, 150), source B = [100, 200) → |U| = 200 → **20%**, not 25%.
* `0 ≤ |U| ≤ |E|`, so values are always within [0, 100].
* If `|E| = 0` the status is `NO_ELIGIBLE_WORDS` and both percentages are **null** — never 0%.
* A run with nothing to compare against is not scored at all (`NOT_ELIGIBLE`,
  `NO_COMPARISON_TARGETS`). A reported 0.0 is a *measured* value over the coverage in the run record.
* Similarity is never combined with AI-writing metrics or integrity flags; it is reported in its
  own `analysis_runs` row (engine `similarity`). `semantic_candidate_count` and
  `translated_candidate_coverage` are null because those stages are unavailable.

## 2. Report fields (each revision's `result`)

`document_word_count` (N), `eligible_word_count` (|E|), `region_excluded_word_count`,
`exact_matched_word_count`, `approximate_matched_word_count`, `approximate_only_word_count`,
`union_matched_word_count` (|U|), `raw_matched_word_count`, `raw_similarity`, `filtered_similarity`,
`counted_match_count`, `excluded_matches` (each with reasons), `group_word_counts` (groups 1–5),
`clusters` (attribution, §4), `sources` (per-source matched and primary words and percentages),
`filters`, `filter_effects`, `scoring_version`, `status`.

## 3. Reversible filters

Filters never modify raw evidence. Each request produces a new **report revision** computed from the
stored matches; earlier revisions remain available (`GET /similarity/runs/{id}/revisions`). Defaults
come from the request, else the assignment's stored filters, else `min_match_words =
AG_SIMILARITY_REPORT_MIN_MATCH_WORDS` (8) with everything else off.

| Filter | Kind | Affects | Boundary rule |
|--------|------|---------|---------------|
| `exclude_bibliography` | REGION | numerator **and** denominator | positions of tokens that *start* inside a block classified as bibliography entry or bibliography heading (Phase 1 block typing) |
| `exclude_quoted` | MATCH | numerator | match `quote_status = quoted` (≥ 90% of its characters inside closed quotation marks) |
| `exclude_cited` | MATCH | numerator | match `citation_status = cited_nearby` |
| `min_match_words` | MATCH | numerator | matches with fewer counted words than the minimum |
| `include_approximate=false` | MATCH | numerator | all approximate alignments |
| `excluded_match_ids` | MATCH | numerator | listed matches |
| `excluded_intervals` | positions | numerator | token intervals removed from every match's counted positions |
| `excluded_source_ids` | SOURCE | numerator | all matches of the listed sources / compared documents |
| `excluded_repository_ids` | SOURCE | numerator | all matches from the listed repositories |
| `min_source_words`, `min_source_percent` | SOURCE | numerator | sources whose contribution *after* the match filters is below the minimum |
| `exclude_templates`, `exclude_teacher_material`, `exclude_previous_drafts` | SOURCE (role) | numerator | sources whose `source_kind` / comparison role is `template`, `teacher_material`, `previous_draft` |

Only the bibliography filter changes the denominator: quoted or cited passages are still part of the
student's text, so excluding them reduces the counted overlap but not the document size. Invalid
values (negative minimums, `min_source_percent` outside [0, 100], malformed intervals) are rejected
with `INVALID_FILTERS`.

## 4. Attribution: primary source and alternates

Counted positions are split into **clusters** (connected components of the union). Within a cluster
every source with counted positions is ranked by:

1. most matched words in the cluster;
2. most *exact* matched words;
3. repository priority (engineering choice): teacher reference 10, institution owned 20, open-access
   research 30, public domain 40, licensed web 50, previous submissions 60, compared documents 70;
4. source id (deterministic tie-break).

The first is the cluster's **primary** source; all others are kept as **alternates** with their
own word counts. Excluding the primary source does not remove the passage if an alternate still
covers it (tested). The ranking says which source explains the passage best *within the indexed
coverage*; **it does not establish that this source is the original author or first publication.**

## 5. Match groups (CITATION_RECOGNITION.md)

| Group | Meaning |
|-------|---------|
| 1 | citation and quotation not detected |
| 2 | citation detected nearby, quotation not detected |
| 3 | quotation detected, citation not detected |
| 4 | citation and quotation detected |
| 5 | attribution uncertain (partial or unclosed quotation, citation inconsistent with source metadata, low-confidence recognition) |

Groups describe formatting evidence around a match. They are not judgements: a group 1 match is not
"confirmed misconduct" and a group 4 match is not "acceptable"; that interpretation belongs to the
teacher.

## 6. What the percentage is not

* Not a probability of plagiarism, and not comparable with percentages from other products.
* Not a MinHash/Jaccard estimate or a cosine similarity (those are candidate signals only).
* Not a statement about sources outside the run's coverage.
