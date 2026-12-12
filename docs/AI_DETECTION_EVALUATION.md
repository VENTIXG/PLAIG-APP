# AI-writing detection — evaluation and validation decisions

Sections 1–5 cover the Phase 3 model family `aidetect-1`. Its numbers were produced on 2026-12-10.
Section 6 covers the `aidetect-2` family, evaluated on 2026-12-12. All numbers come from the commands in
ml/README.md and are copied from the machine-written reports in `ml/evaluation/reports/`, which are the
reference. No number was estimated, rounded up or taken from elsewhere.

## Outcome

**No model is validated for either language. The engine produces no AI-writing percentage.**

| Language | Model | Decision | Engine behaviour |
|---|---|---|---|
| Greek | `aidetect-lm-el 2.0.0` (sha256 `6d81d18b…a8bbb`) | **Not validated.** 9 of 10 pre-registered requirements passed (test human FPR 0.37 %). **Recall at the operating point was 26.2 %; the minimum is 50 %** (§6). | not registered; `model_unavailable` |
| English | `aidetect-lm-en 2.0.0` (sha256 `38529290…f8459`) | **Not validated.** 9 of 10 requirements passed (test human FPR 0.28 %, student essays 0.39 %). **Recall was 40.3 %, and 3.5 % on 2026 AI essays; the minimum is 50 %** (§6). | not registered; `model_unavailable` |
| English | `aidetect-en 1.0.0` (sha256 `0a6af587…31881`) | **Not validated.** 7 of 8 pre-registered criteria passed; the **out-of-distribution human false-positive rate was 7.26 %, above the 5 % limit**. | Registered as `registered` (never runs). `model_unavailable` |
| Greek | none | **Not validated — insufficient data.** No public dataset provides human and machine-generated Greek text from the same genre or prompts, so a valid test cannot be built (§4). | `insufficient_data` for Greek text whenever an English model is validated; otherwise `model_unavailable` |

**Consequence (aidetect-1):** this build has no validated AI-writing model. The engine, API, job, storage and UI
are implemented and tested (with clearly labelled test-fixture models), and they report
`model_unavailable` with no score. The thresholds and criteria were **not** relaxed after the test
results were seen; the failed model is not committed to `ml/artifacts/`.

## 1. Protocol

* **Criteria** — `ml/evaluation/criteria-aidetect-1.json`, written before any test split was scored:
  per language ≥ 1000 human and ≥ 1000 AI test windows; on in-distribution test windows of ≥ 100 words,
  FPR ≤ 1 % with Wilson-95 % upper bound ≤ 2 %, ROC-AUC ≥ 0.90, ECE ≤ 0.05; on human windows from
  unseen domains FPR ≤ 5 %; on human pseudo-documents (≥ 300 words) document-level FPR ≤ 5 %.
* **Positive class** — the AI-generated training class. "FPR" is the share of human-written windows
  labelled `ai_consistent` at the operating threshold. FPR is the primary safety metric.
* **Splits** — deterministic by group hash (HC3: question; MAGE: the dataset's own train/valid/test
  files). Exact duplicates across splits were removed (1,508 dropped as cross-split leakage; 5,808
  same-split duplicates).
* **Evaluation path** — the report is computed by `ml/pipeline/evaluate.py` with the application's own
  `ag_ai_detection` inference and engine code (the deployed computation, not a re-implementation).
* **Categories kept separate** — `human`, `ai_generated` (training/test), and the evaluation-only
  `ai_paraphrased` (AI text paraphrased by a model) and `human_text_ai_paraphrased` (human text
  rewritten by a model). The latter two are never merged into either class.

## 2. Data (English)

| Split | Source | Human windows | AI windows |
|---|---|---|---|
| train | HC3 (5 domains, ChatGPT), MAGE (10 domains, 27 generators) | 47,391 | 56,063 |
| validation | same | 9,626 | 11,399 |
| test (in-distribution) | same sources, held-out groups/files | 34,941 (27,502 ≥ 100 words) | 35,644 (28,953 ≥ 100 words) |
| eval-only (OOD) | MAGE unseen domains CNN, DialogSum, IMDb, PubMed; unseen generator GPT-4 | 1,001 | 917 (+ 1,023 paraphrased AI, 1,105 model-paraphrased human) |

Windows are 50–300 words (training keeps ≥ 50; gating metrics use ≥ 100). Per-stratum caps (train 4000 /
validation 800 records per dataset × domain × category) limit the dominance of large strata.
Details: `ml/evaluation/reports/prepare-en.json`; dataset licences and limitations:
`ml/datasets/manifests/`.

## 3. English results (`ml/evaluation/reports/evaluate-en.json`)

Operating point (from validation, pre-registered rule): `ai` threshold 0.8887, `low` 0.2;
C = 8.0 (selected from the grid 0.5 / 2 / 8 by validation log-loss 0.399 / 0.343 / 0.307; the best value
is at the edge of the grid — a limitation of this version).

### 3.1 Criteria

| Criterion | Value | Limit | Result |
|---|---|---|---|
| Human test windows | 27,502 | ≥ 1000 | pass |
| AI test windows | 28,953 | ≥ 1000 | pass |
| In-distribution FPR | 0.96 % (263 / 27,502) | ≤ 1 % | pass |
| FPR Wilson-95 % upper | 1.08 % | ≤ 2 % | pass |
| ROC-AUC | 0.9603 | ≥ 0.90 | pass |
| ECE (10 bins) | 0.0143 | ≤ 0.05 | pass |
| **OOD human FPR** | **7.26 % (71 / 978)** | ≤ 5 % | **fail** |
| Human pseudo-document FPR | 1.26 % (183 / 14,577) | ≤ 5 % | pass |

### 3.2 Non-gating metrics (in-distribution, windows ≥ 100 words)

Accuracy 0.808 · precision 0.986 · recall 0.635 (Wilson-95 % 0.629–0.640) · F1 0.772 · FNR 0.365 ·
PR-AUC 0.966 · Brier 0.078. The model is conservative by design: at < 1 % FPR it misses about a third of
AI windows.

Calibration (reliability, mean predicted → observed AI rate, n): 0.03→0.03 (16,093) · 0.15→0.12 (4,653) ·
0.25→0.22 (2,935) · 0.35→0.32 (2,271) · 0.45→0.44 (1,983) · 0.55→0.53 (1,950) · 0.65→0.66 (2,028) ·
0.75→0.77 (2,564) · 0.85→0.89 (3,946) · 0.97→0.99 (18,032). This holds for the test distribution only.

### 3.3 Breakdowns

**By window length** (all test windows):

| Words | Human n | AI n | FPR | Recall | ROC-AUC |
|---|---|---|---|---|---|
| 50–99 | 7,439 | 6,691 | **5.26 %** | 0.384 | 0.820 |
| 100–199 | 11,272 | 10,283 | 1.32 % | 0.611 | 0.949 |
| 200–300 | 16,230 | 18,670 | 0.70 % | 0.648 | 0.967 |

Short windows are unreliable, which is why the engine never analyses windows < 100 words and requires
≥ 300 qualifying words per document.

**By dataset** (≥ 100 words): HC3 FPR 0.54 %, recall 0.886, ROC-AUC 0.996 · MAGE FPR 1.02 %, recall 0.599,
ROC-AUC 0.953. HC3 is easier (one generator, ChatGPT, with a recognisable answer style).

**By domain** (≥ 100 words, human FPR): highest in MAGE `tldr` 3.78 % (n=582), HC3 `wiki_csai` 3.03 %
(n=99), MAGE `squad` 2.66 % (n=1,504), `yelp` 1.70 %; ≤ 1.2 % elsewhere. MAGE `hswag` and `roct` test
files contain no human windows ≥ 100 words.

**By generator** (recall, ≥ 100 words): from 0.89 (ChatGPT, HC3) and 0.84–0.88 (OPT-350m, OPT-13b,
GPT-NeoX) down to 0.39–0.50 (LLaMA 65B/30B/13B/7B continuations, text-davinci-002) and < 0.45 for
the small FLAN-T5 / T0 models (small n). Full table in the report.

**Subjects / styles:** the only subject information available is the source domain (above). Student
essays are not represented in any dataset used.

### 3.4 Out-of-distribution, paraphrasing (eval-only, ≥ 100 words, flagged at the operating point)

| Category | Windows | Flagged `ai_consistent` | By unseen domain |
|---|---|---|---|
| human (unseen domains) | 978 | **7.26 %** | DialogSum **25.0 %**, CNN 5.4 %, PubMed 2.5 %, IMDb 1.3 % |
| AI, unseen generator GPT-4 + unseen domains | 849 | 32.7 % | DialogSum 74 %, PubMed 38 %, CNN 28 %, IMDb 9 % |
| AI text paraphrased by a model | 960 | 24.7 % | 20–38 % |
| human text rewritten by a model | 1,083 | 14.5 % | 9–20 % |

Interpretation: on genres absent from training (dialogue transcripts above all) human text is flagged
far more often, and AI text from a newer generator is mostly missed. Paraphrasing defeats most
detection. These are the reasons the model is not validated.

### 3.5 Document level (engine `analyze`, held-out test windows concatenated per domain)

| Pseudo-documents | n | `ai_consistent_passages_found` | Status counts |
|---|---|---|---|
| human only | 14,577 | 1.26 % | available 11,019 · inconclusive 3,557 · too short 1 |
| AI only | 15,295 | 65.9 % | available 10,421 · inconclusive 4,865 · too short 9 |
| human + one inserted AI passage (mixed) | 1,000 | 47.1 % | available 732 · inconclusive 268 |

Pseudo-documents are concatenations of same-domain held-out windows, not real student documents.

## 4. Greek (`ml/evaluation/reports/greek-feasibility.json`)

### 4.1 Available public data (verified)

| Source | Class | Genre | Windows (prepared, ≥ 50 words) |
|---|---|---|---|
| greek_legal_code (`el-legal-human`) | human | legislation | 2,855 |
| Greek Wikipedia 2023-11-01, one shard (`el-wikipedia-human`) | human | encyclopedia | 3,618 |
| GPT-4-Self-Instruct-Greek (`el-gpt4-selfinstruct`) | AI (GPT-4) | instruction answers | 1,747 |
| EU-Instruct-Following-Synthetic, Greek (`el-eu-instruct`) | AI (generator not stated) | instruction answers | 2,766 |

The human and AI sources never share a genre or a prompt, and none contains student writing.

### 4.2 Feasibility experiment

The same pipeline was trained on legal (human) vs EU-Instruct (AI), grouped 70/15/15. The model was written
to a scratch path, never packaged or registered.

| Test | Result |
|---|---|
| Held-out windows from the same two sources (364 human, 326 AI, ≥ 100 words) | accuracy 1.000, FPR 0 / 364, ROC-AUC 1.000 |
| **Human Wikipedia windows (genre not in training)** | **73.7 % flagged** (2,452 / 3,327) |
| GPT-4 self-instruct windows (other AI source) | 97.3 % flagged (1,664 / 1,711) |

The perfect in-distribution score shows that the classes are separable by **genre alone**: the model
labels encyclopedic human Greek as AI three times out of four. A test built from these sources cannot
measure AI-writing detection, so no Greek model can be validated with the available data. The
in-distribution set is also below the 1000-window minimum. Greek is reported as **`insufficient_data`**.

### 4.3 The English model must never be applied to Greek

The English model (`aidetect-en 1.0.0`) applied to Greek windows flags **99.6 % of Wikipedia human
windows** (3,312 / 3,327) and **100 % of legal human windows** (2,291 / 2,291). The engine therefore
routes each window by language and never scores a language for which no model was validated (tested in
`tests/unit/test_ai_detection.py` and `tests/integration/test_ai_writing.py`).

## 5. What would be needed to validate (written after `aidetect-1`; see also §7)

* English: more diverse human training data (dialogue, news, scientific and **student** writing), newer
  generators, then a **new** model version evaluated on a **new, untouched** out-of-distribution test
  set (the current OOD set has now been seen and must not be used for model selection).
* Greek: a licensed corpus of Greek human texts and machine-generated texts on the same prompts/genre
  (ideally student essays written for the same assignments), with documented collection and consent.
* Non-native and AI-assisted (edited) writing: labelled data to measure false positives and to define
  an "AI-assisted" category; none is available now.

## 6. `aidetect-2`: Binoculars score with an open Greek-capable model pair (December 2026)

Data and method research: docs/AI_DETECTION_RESEARCH.md. Commands and their real output:
docs/test-results/aidetect-2-evaluation.txt. Reports: `ml/evaluation/reports/fit-aidetect-2.json` (dev)
and `ml/evaluation/reports/evaluate-aidetect-2.json` (test).

### 6.1 Protocol

* **Criteria:** `ml/evaluation/criteria-aidetect-2.json` (commit `43fa5b4`). It was written at 2026-12-11T22:15Z,
  before any development result and before any test window was scored. The held-out sources were designated
  earlier, at 22:00Z.
* **Unit:** one window of 100–300 words per source document, so the windows are independent.
* **Split:** by sha256 of the document group. A group is one document, or one question where a dataset has
  several answers to it. Development and test are about 50/50.
* **Sources:**
  * Calibration sources: only their development half was used for the method choice and the fit.
  * Held-out sources: only their test half was ever scored. Their development half was never scored or read.
* **Freeze:** the artefacts were written from development windows alone, and pushed before any test window
  was scored (commit `579c78e`, 2026-12-12T01:23Z). The test windows were then scored and evaluated once.

| Language | Calibration human | Calibration AI | Held-out human | Held-out AI |
|---|---|---|---|---|
| Greek | Wikipedia 2023-11, Greek legal code, SciPar thesis abstracts, GreekReddit | GPT-4 self-instruct, EU-Instruct (generator not stated) | civics textbook answers (`ilsp/greek_civics_qa`), DemosQA answers (2024) | ChatGPT answers to the same civics questions (2023), tagengo GPT-4 Greek answers |
| English | PERSUADE 2.0 student essays (grades 6–12, before 2022), HC3 human answers | HC3 ChatGPT answers (2023-01), tagengo GPT-4 answers | SciPar thesis abstracts by Greek authors (non-native English) | dropslop essays by Claude Sonnet 5.5, Claude Haiku 5.5, GPT-5.4-mini and Gemini 3.8 Flash on the PERSUADE prompts (2026-12) |

### 6.2 Method and fit (development data only)

* **Score:** the Binoculars ratio (Hans et al. 2024) of `BSC-LT/salamandra-2b` (observer) and
  `BSC-LT/salamandra-2b-instruct` (performer). The revisions are pinned in `ml/pipeline/lmpair-salamandra-2b.json`.
  The sha256 of every model file is recorded in the artefact, and the weights agree with the Hub's LFS ids.
* **Computation:** the text is normalised with the application's `ai_inference` profile, and the statistics are
  computed by `ag_ai_detection.lmstats` (≤ 640 tokens, bfloat16, CPU).
* **Why Binoculars alone:** on a development pilot of 1,350 calibration-source windows, logistic regressions on
  all twelve token statistics separated the sources better in-distribution. The pilot then left one human genre
  out of the threshold choice and measured how often that genre was flagged:

  | Pilot measurement | Regression, all features | Regression, five features | Binoculars score |
  |---|---|---|---|
  | Greek Wikipedia flagged, when left out | 57.3 % | 44.0 % | 12.7 % |
  | Greek recall at the rule's threshold | 23.0 % | 10.7 % | 31.3 % |
  | English PERSUADE essays flagged, when left out | 2.0 % | 4.7 % | 4.7 % |
  | English recall at the rule's threshold | 97.3 % | 96.8 % | 55.9 % |

  In Greek the regressions had learned genre. In English the all-features regression did better than
  Binoculars on both measurements. One fixed score was nevertheless chosen for both languages: it has no
  learned weights, so only the calibration and the threshold are fitted, which leaves fewer choices to tune on
  small development data. This choice, made before any test window was scored, may have cost English recall.
  The English regression was never evaluated on test data, so whether it would have passed is unknown.
* **Calibration and threshold:** Platt scaling was fitted on all development windows of the calibration
  sources. The threshold is the lowest one at which the pooled development human FPR is ≤ 0.5 % and every
  calibration human source is ≤ 1 %.

| | Greek | English |
|---|---|---|
| Development windows (human / AI) | 2,476 / 1,018 | 1,243 / 1,266 |
| Platt `a`, `b` | 24.639, 20.532 | 37.734, 34.456 |
| AI threshold: calibrated p (Binoculars score) | 0.9267 (≤ 0.7303) | 0.9684 (≤ 0.8224) |
| Development human FPR, pooled (highest source) | 0.28 % (Wikipedia 0.95 %) | 0.48 % (PERSUADE 0.82 %) |
| Development recall per AI source | GPT-4 62.8 %, EU-Instruct 1.6 % | HC3 ChatGPT 68.8 %, tagengo GPT-4 34.8 % |

### 6.3 Test results against the criteria

| Requirement | Greek | English | Limit |
|---|---|---|---|
| Human / AI test windows | 2,675 / 1,342 | 2,130 / 1,519 | ≥ 1000 / ≥ 1000 |
| Calibration sources: pooled human FPR | 0.42 % (10 / 2,373) | 0.24 % (3 / 1,252) | ≤ 1 % |
| Same, Wilson-95 % upper bound | 0.77 % | 0.70 % | ≤ 2 % |
| Calibration sources: ECE (10 bins) | 0.0105 | 0.0143 | ≤ 0.05 |
| Every human source (n ≥ 100): FPR | highest Wikipedia 1.31 % (10 / 764) | highest PERSUADE 0.39 % (3 / 769) | ≤ 3 % each |
| All human test windows: FPR | 0.37 % (10 / 2,675) | 0.28 % (6 / 2,130) | ≤ 2 % |
| All sources: ROC-AUC | 0.915 | 0.933 | ≥ 0.90 |
| **All AI test windows: recall at the operating point** | **26.2 % (352 / 1,342)** | **40.3 % (612 / 1,519)** | **≥ 50 %** |
| Pseudo-documents of 3 human windows: FP rate | 1.12 % (10 / 890) | 0.85 % (6 / 709) | ≤ 5 % |
| **Decision** | **fail** | **fail** | |

Both languages fail one requirement, recall. As the criteria state, the thresholds are not relaxed for this
version and neither artefact is registered. The frozen files were removed from `ml/artifacts/` after the
evaluation; they remain in commit `579c78e`, and their sha256 values are in both reports.

### 6.4 Breakdowns (reported without gating)

**Recall per AI test source** (share labelled `ai_consistent`, Wilson-95 % interval):

| Source | Kind | Greek | English |
|---|---|---|---|
| GPT-4 self-instruct | calibration | 61.5 % (294 / 478) [57.1, 65.8] | |
| EU-Instruct | calibration | 1.8 % (9 / 504) [0.9, 3.4] | |
| ChatGPT civics answers (2023) | held-out | **7.9 %** (20 / 252) [5.2, 11.9] | |
| tagengo GPT-4 | held-out (el), calibration (en) | 26.9 % (29 / 108) [19.4, 35.9] | 36.6 % (277 / 756) [33.3, 40.1] |
| HC3 ChatGPT (2023-01) | calibration | | 68.3 % (325 / 476) [64.0, 72.3] |
| **2026 AI essays on student prompts (dropslop)** | held-out | | **3.5 %** (10 / 287) [1.9, 6.3] |

The 2026 essays, per generator:
* Claude Haiku 5.5: 0 / 67;
* Claude Sonnet 5.5: 3 / 68;
* Gemini 3.8 Flash: 0 / 84;
* GPT-5.4-mini: 7 / 68.

**This detector does not find essays written by current models on school prompts.**

**False positives per human test source:**

| Source | Kind | FPR | Wilson-95 % |
|---|---|---|---|
| el Wikipedia | calibration | 1.31 % (10 / 764) | [0.71, 2.39] |
| el legal code | calibration | 0 / 480 | [0, 0.79] |
| el SciPar abstracts | calibration | 0 / 877 | [0, 0.44] |
| el GreekReddit (82 posts after 2022-11) | calibration | 0 / 252 | [0, 1.50] |
| el civics textbook answers | held-out | 0 / 132 | [0, 2.83] |
| el DemosQA answers | held-out | 0 / 170 | [0, 2.21] |
| en PERSUADE student essays | calibration | 0.39 % (3 / 769) | [0.13, 1.14] |
| en HC3 human answers | calibration | 0 / 483 | [0, 0.79] |
| en SciPar abstracts, non-native authors | held-out | 0.34 % (3 / 878) | [0.12, 1.00] |

**Other measurements:**

* **Same-prompt pairs (Greek civics, 177 pairs on 129 questions):**
  * the ChatGPT answer has the higher score in 88.1 % of pairs;
  * only 8 pairs have the ChatGPT answer flagged and the textbook answer not;
  * 169 pairs have neither flagged.

  The score ranks the two answers well, but the conservative threshold is rarely reached.
* **Inconclusive band** (0.2 ≤ p < AI threshold): it holds 21.2 % of human Greek windows and 19.5 % of human
  English windows, and 61.5 % and 49.7 % of AI windows. An "inconclusive" label therefore says little about
  authorship.
* **Length:** English recall was 61.8 % for windows of 100–149 words and 29.9 % for 200–300 words. This is
  confounded by source: the long windows are mostly tagengo and dropslop. Greek FPR was 1.02 % for 100–149
  words and 0.23 % for 150 words or more.
* **Comparison with `aidetect-en 1.0.0`** (n-gram model, its own threshold 0.889, same English test windows):

  | | aidetect-en 1.0.0 | aidetect-lm-en 2.0.0 |
  |---|---|---|
  | Student essays flagged | **21.7 %** (167 / 769) | 0.39 % |
  | Non-native abstracts flagged | 4.3 % | 0.34 % |
  | All human windows flagged | 9.7 % | 0.28 % |
  | ROC-AUC | 0.842 | 0.933 |
  | 2026 essays found | 35.2 % | 3.5 % |

  The old model's higher recall comes with a false-positive rate on student essays that rules it out.

### 6.5 Interpretation

* **What works:** calibrating on human text only kept false positives low on every human source, including
  ones not used for calibration:
  * Greek and English human test FPR 0.37 % and 0.28 %;
  * pre-2022 student essays 0.39 %;
  * non-native English 0.34 %;
  * calibration error at most 0.027.
* **What fails:** at that false-positive level, a 2-billion-parameter observer/performer pair finds only part of
  older ChatGPT and GPT-4 text. It finds almost none of the 2026 frontier-model essays (3.5 %), or of the Greek
  ChatGPT school answers (7.9 %). These are the texts a teacher sees.
* **Greek:** the EU-Instruct source contains code-switching glitches, which make it high-perplexity and close to
  undetectable (1.8 %). It still counts as AI in the recall requirement, because the criteria were fixed before
  this was measured.
* **Limits of these sources:**
  * no Greek student essays, human or AI;
  * one recent generator set in English;
  * no AI-assisted or edited writing.

## 7. What would be needed now

These steps need new pre-registered criteria and new, untouched test data. The test halves used in §6 have now
been seen. The development halves of the held-out sources (§6.1) were never scored and are still untouched.

1. **Greek school writing.** Human essays written for real assignments, collected with consent and anonymised,
   and AI essays generated by current models on the same assignments. No such public dataset exists (docs/AI_DETECTION_RESEARCH.md §3).
2. **Current generators.** Recall collapses on 2026 models, so the training and test data must come from the
   models students use now, and be refreshed as models change.
3. **Stronger scoring models.** Binoculars results in the literature use 7-billion-parameter pairs on GPUs.
   This installation's CPU target (about 2.3 s per window with the 2B pair) does not allow that without a GPU.
4. **A supervised detector on the token statistics**, especially for English, where the pilot regression did better
   than Binoculars (§6.2). It would have to be trained with current-generator data. Its false-positive rate on a
   left-out genre would have to be controlled before any test.
