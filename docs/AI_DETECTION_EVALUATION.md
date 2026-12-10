# AI-writing detection — evaluation and validation decision (Phase 3)

All numbers in this document were produced on 2026-12-10 by the commands in ml/README.md. They are
copied from the machine-written reports in `ml/evaluation/reports/`, which are the reference. No
number was estimated, rounded up or taken from elsewhere.

## Outcome

| Language | Model | Decision | Engine behaviour |
|---|---|---|---|
| English | `aidetect-en 1.0.0` (sha256 `0a6af587…31881`) | **Not validated.** 7 of 8 pre-registered criteria passed; the **out-of-distribution human false-positive rate was 7.26 %, above the 5 % limit**. | Registered as `registered` (never runs). `model_unavailable` |
| Greek | none | **Not validated — insufficient data.** No public dataset provides human and machine-generated Greek text from the same genre or prompts, so a valid test cannot be built (§4). | `insufficient_data` for Greek text whenever an English model is validated; otherwise `model_unavailable` |

**Consequence:** this build has no validated AI-writing model. The engine, API, job, storage and UI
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

## 5. What would be needed to validate

* English: more diverse human training data (dialogue, news, scientific and **student** writing), newer
  generators, then a **new** model version evaluated on a **new, untouched** out-of-distribution test
  set (the current OOD set has now been seen and must not be used for model selection).
* Greek: a licensed corpus of Greek human texts and machine-generated texts on the same prompts/genre
  (ideally student essays written for the same assignments), with documented collection and consent.
* Non-native and AI-assisted (edited) writing: labelled data to measure false positives and to define
  an "AI-assisted" category; none is available now.
