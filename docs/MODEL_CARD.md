# Model card — AI-writing detection (`aidetect` family)

**Deployment status (December 2026): no AI-writing model is validated. The engine reports
`model_unavailable` (or `insufficient_data` for Greek) and never produces a score.**
Source of every number below: `ml/evaluation/reports/*.json` and docs/AI_DETECTION_EVALUATION.md.

## 1. `aidetect-en 1.0.0` (English) — NOT VALIDATED

| Field | Value |
|---|---|
| Artefact | `aidetect-en-1.0.0.json.gz` (format `aidetect-linear-1`, gzip JSON), sha256 `0a6af587…31881`. Not committed to `ml/artifacts/`; the copy in `ml/models/` is git-ignored and kept only for audit |
| Type | L2-regularised logistic regression (scikit-learn liblinear, C = 8.0) on hashed features, with Platt calibration fitted on the validation split |
| Features (`aifeat-1`) | 2^19 hashed buckets of character 3–5-grams and word 1–2-grams on the application's normalised text |
| Unit of analysis (`win-1`) | Windows of 50–300 words built by the application's windowing code; scoring uses windows ≥ 100 words; documents need ≥ 300 qualifying words |
| Training data | HC3 (English, ChatGPT) and MAGE (English, 27 generators); see docs/DATASET_CARD.md. Seed 20261210 |
| Intended use | Assist a teacher in deciding which passages to read closely. Never a verdict, never an automatic penalty |
| Out of scope | Greek text (it flags 99.6 % of human Greek Wikipedia windows), text < 300 words, non-native-speaker writing (unmeasured), AI-assisted/edited writing (unmeasured), generator attribution |
| Registry status | `registered` (cannot run). Phase 5 test `test_real_phase3_artifact_is_never_validated` re-registers it and confirms it stays non-validated |

### Results against the pre-registered criteria (`ml/evaluation/criteria-aidetect-1.json`)

| Criterion | Value | Limit | Result |
|---|---|---|---|
| In-distribution FPR (windows ≥ 100 words) | 0.96 % (263 / 27,502) | ≤ 1 % | pass |
| FPR Wilson-95 % upper bound | 1.08 % | ≤ 2 % | pass |
| ROC-AUC | 0.9603 | ≥ 0.90 | pass |
| ECE (10 bins) | 0.0143 | ≤ 0.05 | pass |
| **Out-of-distribution human FPR** | **7.26 % (71 / 978)** | ≤ 5 % | **fail** |
| Human pseudo-document FPR | 1.26 % | ≤ 5 % | pass |

Known failure modes (measured): dialogue transcripts (DialogSum) human FPR 25 %; recall on an unseen
generator (GPT-4) 32.7 %; model-paraphrased AI text flagged 24.7 %; human text rewritten by a model
flagged 14.5 %. Windows of 50–99 words have 5.26 % FPR.

## 2. Greek, Phase 3 — NO MODEL (see §3 for the December 2026 attempt)

No public dataset pairs human and machine-generated Greek text of the same genre or prompts. A feasibility
model separated the available sources perfectly in-distribution yet flagged 73.7 % of human Greek Wikipedia
windows: it learned genre, not authorship. Status: `insufficient_data`.

## 3. `aidetect-lm-el 2.0.0` and `aidetect-lm-en 2.0.0` (December 2026) — NOT VALIDATED

| Field | Value |
|---|---|
| Artefacts | `aidetect-lm-el-2.0.0.json` (sha256 `6d81d18b…a8bbb`) and `aidetect-lm-en-2.0.0.json` (sha256 `38529290…f8459`), format `aidetect-lm-1`. Frozen in commit `579c78e` before testing; removed from `ml/artifacts/` after they failed |
| Type | Zero-shot Binoculars score (no learned weights), Platt-calibrated per language, with a threshold set on human development text only |
| Language models | `BSC-LT/salamandra-2b` and `BSC-LT/salamandra-2b-instruct` (Apache 2.0, 35 European languages), pinned revisions, about 9 GB together; about 2.3 s per window on 4 CPU cores |
| Unit of analysis | One window of 100–300 words per document |
| Data | Public Greek and English sources (docs/AI_DETECTION_RESEARCH.md; `ml/datasets/manifests/`) |
| Registry status | Not registered |

Results against `ml/evaluation/criteria-aidetect-2.json` (test data):

| Criterion | Greek | English | Limit |
|---|---|---|---|
| Human FPR, all test sources | 0.37 % | 0.28 % | ≤ 2 % |
| Highest per-source human FPR | 1.31 % (Wikipedia) | 0.39 % (student essays) | ≤ 3 % |
| ECE, calibration sources | 0.0105 | 0.0143 | ≤ 0.05 |
| ROC-AUC | 0.915 | 0.933 | ≥ 0.90 |
| **Recall at the operating point** | **26.2 %** | **40.3 %** | **≥ 50 %** |

Known failure modes (measured):
* 2026 AI essays on student prompts: 3.5 % found;
* Greek ChatGPT school answers: 7.9 % found;
* Greek EU-Instruct text: 1.8 % found.

Details: docs/AI_DETECTION_EVALUATION.md §6.

## 4. Release enforcement (Phase 5)

A model runs only when **all** of the following hold; each is covered by
`tests/integration/test_model_release_policy.py`:

1. Its `model_registry_entries` row is `validated`, set only by `academicguard register-ai-model`.
2. The evaluation report is for the same artefact (sha256 match) and **its measured values** satisfy the gates
   in `ag_core.services.ai_writing.CRITERIA_GATES` (kept identical to the criteria file by a test). A report
   whose pass flags claim success while its values fail is refused with `EVALUATION_CRITERIA_NOT_MET`.
3. Only the languages that passed are validated.
4. The artefact is not a TEST FIXTURE. Fixtures are recognised by name, version **and** training metadata
   (renaming the file does not help) and are refused (`MODEL_IS_TEST_FIXTURE`) unless
   `AG_ALLOW_TEST_FIXTURE_MODELS=true` **and** `AG_ENVIRONMENT` is not `production`. An already-validated
   fixture row is not loaded once fixtures are disallowed.
5. No API endpoint can validate a model. `PATCH /admin/models/{id}` (platform admin) only withdraws or deprecates
   (`INVALID_MODEL_STATUS` for anything else), and every change is audited.

## 5. Ethical considerations

* False positives harm students; FPR is the primary metric and the thresholds are conservative.
* Detector outputs must be combined with human judgement and the student's explanation
  (docs/USER_GUIDE.md §6). The application never ranks students or applies penalties.
* Student documents are never used for training.
