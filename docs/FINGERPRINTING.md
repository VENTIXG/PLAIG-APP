# Fingerprinting, indexing and candidate retrieval

Code: `services/similarity/ag_similarity/{tokens,fingerprint,matching,approximate,minhash}.py`,
`packages/core/ag_core/services/indexing.py`. Claims are labelled as in RESEARCH.md: **verified**
(checked against the cited paper or a test), **independent design**, or **engineering choice**.

## 1. Similarity tokens (`simtok-1`)

1. Layer B (`document_texts.raw_text`) is normalized with profile `similarity_accent_folded`
   (Phase 1, `ag_language`): NFKC, case folding, combining-mark removal (Greek tonos/dialytika and
   polytonic marks, Latin accents), whitespace collapsing, invisible format characters removed.
2. Words are found in the normalized text with `ag_language.tokenize.iter_words` (Unicode word
   segmentation) and mapped back with the profile's offset map. Each token keeps the half-open span
   of the **original** characters, so `raw_text[t.start:t.end]` is the exact source of the token.
3. Punctuation is not a token, so Greek `;` (question mark) / `·` (ano teleia), quotation marks and
   other punctuation changes do not break matches. Final sigma (ς/σ) is unified by case folding.
4. Stable token ids: `blake2b(norm, digest_size=8, person=b"ag-tok-1")` (64-bit). Python's built-in
   `hash()` is randomized per process and is never used for anything persisted (**verified** by the
   unit test that runs hashing in a subprocess with a different `PYTHONHASHSEED`).

Character shingles (`char_shingles`, BLAKE2b-64 with `person=b"ag-chr-1"`) exist for very short texts
and languages without reliable word boundaries; the index uses word k-grams.

**Short documents.** A text with fewer than k tokens has no k-gram: a source is stored as
`not_indexable` (`BELOW_SHINGLE_LENGTH`); a submission simply produces no candidates. Matches between
k and t words are found when the source is a candidate (§4) and kept as raw evidence even when the
8-word report filter does not count them.

## 2. Word k-grams and the choice of k (engineering choice)

A k-gram (shingle) is k consecutive token ids. Larger k reduces chance overlaps (common phrases)
but misses copied passages shorter than k and makes candidate retrieval more fragile under edits
(each substitution destroys k overlapping k-grams). **Default k = 5**: long enough that ordinary
function-word sequences rarely form a full shingle, short enough that a passage with an edit every
6 words still shares shingles. The common "5–8 words" range is an engineering starting point, not a
validated optimum and not taken from any vendor's settings.

## 3. Rabin–Karp rolling hash

For token ids `x_0 … x_{n-1}` reduced modulo the Mersenne prime `P = 2^61 − 1` and fixed base
`B = 1,000,003`:

    H_i = Σ_{j<k} x_{i+j} · B^(k−1−j)  (mod P)
    H_{i+1} = (H_i − x_i · B^(k−1)) · B + x_{i+k}  (mod P)

so all n − k + 1 hashes cost O(n). Values lie in `[0, 2^61 − 2]` and fit a signed BIGINT. The function
is deterministic across processes and machines (**verified**: unit tests compare rolling and direct
polynomial evaluation and cross-process stability).

**Collisions.** Two different k-grams can share a hash (probability ≈ k/P per random pair for this
polynomial family). Hash equality is therefore only a *candidate*: every hit is verified token by
token before it becomes evidence; failures are counted as `collisions_rejected` in the stage detail
(**verified** by a unit test that forces collisions with a degenerate hash function).

## 4. Winnowing (Schleimer, Wilkerson & Aiken, SIGMOD 2003 — verified against the paper)

From every window of w consecutive k-gram hashes, the minimum is selected as a fingerprint.
*Robust winnowing* (Definition 3 of the paper): on ties keep the previously selected position if it
is still in the window, otherwise take the rightmost minimum. Implemented with a monotonic deque in
O(n); a naïve reference implementation is cross-checked in the unit tests.

* **Guarantee threshold** `t = w + k − 1`: any shared token sequence of length ≥ t yields at least
  one common fingerprint. **Noise threshold** k: nothing shorter than k can match.
* **Density** for random input ≈ `2/(w+1)` fingerprints per k-gram. Measured on the benchmark
  corpus: 0.393 (expected 0.4 for w = 4; SIMILARITY_EVALUATION.md).
* **Defaults k = 5, w = 4 ⇒ t = 8**, aligned with the 8-word report filter: every passage the
  default report could count is guaranteed to be retrievable. Larger w reduces index size (density
  2/(w+1)) but raises t; smaller w does the opposite.

Asymmetric use: **sources store winnowed fingerprints; the query side looks up all of its k-gram
hashes.** This keeps the index small while preserving the t-guarantee (any window of the source's
selected hashes is matched by some query k-gram).

**Versioning.** `config_version = rk61-robust-winnow-1:simtok-1:similarity_accent_folded:k5:w4:b1000003`
is stored in `fingerprint_configs`; fingerprints of different versions are never compared. Changing
k, w, the base, the tokenizer or the normalization profile creates a new version: re-index
(`POST /repositories/{id}/reindex`). A run whose configuration changed between request and execution
fails with `FINGERPRINT_CONFIG_CHANGED` instead of comparing incompatible fingerprints.

## 5. Inverted index (`source_fingerprints`)

Rows `(config_id, hash, source_version_id, repository_id, institution_id, pos, start_offset,
end_offset)`, index `(config_id, hash, repository_id)`; bulk-inserted with PostgreSQL `COPY`.

* **Permission filtering in the query:** lookups always carry `repository_id IN (<repositories the
  requester may match against>)`, so other tenants' rows are never read (tested:
  `test_no_cross_institution_leakage_and_idor`; benchmark: 0 cross-institution evidence).
* **Incremental insert / delete:** indexing a source version first deletes its previous rows, then
  inserts the new ones, under a row lock on the source version (concurrent indexing of the same
  source leaves exactly one index: `test_concurrent_indexing_of_one_source_leaves_a_single_index`).
  Deleting a source, its document or its repository cascades to fingerprints, MinHash signatures,
  LSH bands, search vectors and matches.
* **Frequency statistics:** `GET /repositories/{id}/stats` reports rows, distinct hashes and the most
  frequent hashes.
* **High-frequency hashes:** a hash present in more than `AG_SIMILARITY_MAX_HASH_DF` (default 100)
  source versions is skipped for candidate retrieval (boilerplate such as "on the other hand, it is
  important to note that"). Skipped counts appear in the run's stats. Verification of an
  already-selected candidate is unaffected. Measured: with the phrase in 200 sources (> 100) it is
  skipped; with 20 sources it is retrieved and reported as a genuine 10-word overlap.
* **No exhaustive comparison:** candidates are the source versions sharing at least one non-skipped
  fingerprint or an LSH band, ranked by shared hashes, capped at `AG_SIMILARITY_MAX_CANDIDATES`
  (default 200; truncation is reported).

## 6. Exact matching

For each candidate the full token sequence is compared with the query (`find_exact_matches`): shared
k-gram hashes give seeds, each seed is verified token by token, extended maximally left and right,
and deduplicated per diagonal (each maximal run is reported once). Offsets are taken from the
tokens, so match boundaries are exact original character positions (benchmark: 14/14 cases with
exact character boundaries).

## 7. Approximate matching (Smith–Waterman)

Exact runs ≥ 3 tokens (`seed_n`) are chained along nearby diagonals (gap ≤ 8); each chain defines a
candidate region (≤ 400 tokens per side, margin 4) aligned with local Smith–Waterman (match +2,
mismatch −1, gap −1, linear gaps). An alignment is kept if it has ≥ 8 identical positions, identity
≥ 0.8 and at least one edit (otherwise it is an exact run). Stored: score, CIGAR, identity, identical
positions, substituted pairs, inserted and deleted positions, both passages' offsets. **Only identical
aligned positions count towards the score**; substituted or inserted words never do, and exact and
approximate coverage are reported separately.

**What cannot be found (known limit, measured):** approximate matching runs only on *candidate*
sources. A passage in which no 5 consecutive words survive (e.g. every 4th word replaced) shares no
k-gram with the source; it is not retrieved by the fingerprint index, and LSH does not help when the
overlap is a small part of either document. The benchmark reports this case as recall 0 (word
recall over all cases 0.944; 1.0 excluding the two documented limits). Semantic retrieval would be
needed and is unavailable.

## 8. MinHash and LSH (candidate retrieval only)

* Signature: 128 independent hash functions over the set of k-gram hashes, each
  `h_i(x) = (a_i·x + b_i) mod P` with `(a_i, b_i)` derived deterministically from seed `ag-minhash-1`;
  `P[min h_i(A) = min h_i(B)] = J(A, B)` (Broder 1997). Version `minhash-1:ag-minhash-1:p128:b32`.
* Banding: b = 32 bands × r = 4 rows. Two sets with Jaccard J share a bucket with probability
  `1 − (1 − J^r)^b`; the threshold ≈ `(1/b)^(1/r)` ≈ 0.42. Band keys are signed 64-bit BLAKE2b
  digests stored in `source_lsh_bands`.
* Use: (1) extra candidates for whole-document near-duplicates (union with the fingerprint
  candidates; `via` records which retrieval found a target); (2) near-duplicate detection between
  sources at indexing time (estimated J ≥ 0.8, stored in the source's `extraction_metadata`).
* **MinHash similarity is never converted into a percentage of copied words.** The score always
  comes from verified token positions.
* Measured detection rate vs. theory (400 synthetic set pairs per J): J = 0.3 → 0.228 (theory 0.229),
  0.4 → 0.525 (0.564), 0.5 → 0.86 (0.873), 0.6 → 0.993 (0.988).

## 9. Full-text search (PostgreSQL first)

Indexed full-text source versions store a `tsvector` built with the configuration of the primary
language (`greek`, `english`, else `simple`) and a GIN index. Queries are parsed with every
configuration and matched only against rows of the same configuration (`websearch_to_tsquery` for
keyword mode with AND semantics, `phraseto_tsquery` for phrases), ranked with `ts_rank_cd`, paginated
(limit ≤ 50) and restricted to accessible repositories. Snippets (`ts_headline`) only where passages
may be viewed.

`ts_rank_cd` is a cover-density ranking, **not BM25** (no document-length normalization by corpus
statistics, no IDF). It was chosen because it needs no additional service. Measured ranking quality
on the benchmark corpus is modest (MRR@20 = 0.64 against vocabulary-matched synthetic distractors);
search is a discovery aid, not part of matching. OpenSearch/BM25 should be considered only if
benchmarks on real repositories show the need.

## 10. Memory and complexity

| Step | Time | Memory |
|------|------|--------|
| tokenize + hash + winnow (n tokens) | O(n) | O(n) |
| candidate lookup | O(distinct hashes / 5000) queries | O(hits) |
| exact verification per candidate (m tokens) | O(n + m + hits) | O(n + m) |
| Smith–Waterman per region (a × b ≤ 400 × 400) | O(a·b) | O(a·b) |
| index size | ≈ 2/(w+1) rows per source token | measured ≈ 34 KB of `source_fingerprints` per 400-word source incl. indexes |

Measured peak Python allocation for one similarity run on the 210-source benchmark corpus: ≈ 0.39 MB
(tracemalloc; excludes the database server).
