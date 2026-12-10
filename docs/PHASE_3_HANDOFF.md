# Phase 3 handoff: AI-writing detection engine

**Status: Phase 3 engine complete; no model validated.** The engine, data pipeline, training, evaluation,
registry gate, job, API, storage and UI panel are implemented and tested with executed tests. The English
model trained in this phase **failed one pre-registered validation criterion**: its false-positive rate on
human text from unseen domains was 7.26 %, above the 5 % limit. There is **not enough suitable public Greek
data** to build a valid test. Therefore **no AI-writing model is enabled**, and the application reports
`model_unavailable` with no score. Acceptance criterion 3 (Greek) is met only in the limited sense that
the data allow (§9). Phase 4 has **not** been started.

Date: 2026-12-10 · Branch: `claude/eloquent-ride-hp76as`

## 1. Implemented functionality

* **Engine** `services/ai_detection/ag_ai_detection` (pure Python; does not import `ag_core`). Modules:
  * `features` (`aifeat-1`) — canonical text, hashed char 3–5-grams and word 1–2-grams.
  * `windows` (`win-1`) — 100–300-word windows built from sentence units, with layer-B offsets.
  * `model` (`aidetect-linear-1`) — artefact loading with sha256 verification, Platt calibration,
    thresholds and a process-wide cache.
  * `engine.analyze` — six result statuses (`available`, `inconclusive`, `unsupported_language`,
    `text_too_short`, `insufficient_data`, `model_unavailable`), per-language routing, explanation and
    limitations on every result.
* **Independence from plagiarism detection.** The engine has its own tables, job type, registry task and
  endpoints. It never combines its scores with similarity scores.
* **Integration (thin adapters, existing conventions):**
  * `ag_core/services/ai_writing.py` — request, the 5-stage `AI_WRITING_ANALYSIS` job, result access,
    registry gate (`register_model`, `withdraw_model`).
  * Routes:
    * `POST /documents/{id}/ai-writing`
    * `GET /documents/{id}/ai-writing`
    * `GET /ai-writing/results/{id}`
    * the existing `POST /documents/{id}/analyses` (`ai_writing`) when a validated model exists.
  * Capability `AI_WRITING_AVAILABLE` / `AI_MODEL_UNAVAILABLE`.
  * CLI commands `register-ai-model` and `withdraw-ai-model`.
  * Migration `0003`, which adds the tables `ai_writing_results` and `ai_window_predictions` (cascade on
    document deletion).
  * Web: an "AI-writing indication" card on the document page, following the existing card style. No
    other UI was changed.
* **Machine learning** (`ml/`): see §3 and §4.
  * dataset manifests;
  * reproducible pipeline: download and verify → prepare → train → evaluate;
  * Greek feasibility study;
  * pre-registered criteria;
  * machine-written reports.
* **Safeguards:**
  * Results never say a text was written by AI or by a person.
  * No specific model or product is identified.
  * No automatic action is taken.
  * `summary` is NULL unless the status is `available`/`inconclusive` (enforced by a database CHECK).
  * A probability is stored only for analysed windows (database CHECK).

## 2. Files

**Created**
* `services/ai_detection/ag_ai_detection/{features,windows,model,engine}.py`
* `packages/core/ag_core/services/ai_writing.py`
* `apps/api/ag_api/routers/ai_writing.py`
* `migrations/versions/20261210_0003_ai_writing_detection_results.py`
* `apps/web/components/AiWritingPanel.tsx`
* `apps/web/lib/aiWriting.ts`
* `apps/web/tests/aiWriting.test.ts`
* `ml/pipeline/{__init__,sources,prepare,train,evaluate,metrics,greek_feasibility}.py`
* `ml/datasets/manifests/{hc3-en,mage-en,el-legal-human,el-wikipedia-human,el-gpt4-selfinstruct,el-eu-instruct}.json`
* `ml/evaluation/criteria-aidetect-1.json`
* `ml/evaluation/reports/{prepare-en,prepare-el,train-en,evaluate-en,greek-feasibility}.json`
* `ml/artifacts/README.md`
* `tests/fixtures/ai_models.py`
* `tests/unit/test_ai_detection.py`
* `tests/unit/test_ml_metrics.py`
* `tests/integration/test_ai_writing.py`
* `docs/AI_DETECTION.md`
* `docs/AI_DETECTION_EVALUATION.md`
* `docs/PHASE_3_HANDOFF.md`
* `docs/test-results/phase3-{pytest,vitest,lint-migrations,registry,reproducibility,docker}.txt`

**Modified**
* `services/ai_detection/ag_ai_detection/__init__.py` (engine status from validated entries)
* `packages/core/ag_core/models.py` (JobType value, 2 models)
* `packages/core/ag_core/config.py` (`ai_model_dir`)
* `packages/core/ag_core/services/jobs.py` (dispatch, cancel/retry sync for the new job type)
* `packages/core/ag_core/cli.py` (2 commands)
* `apps/api/ag_api/{main.py,schemas.py,routers/documents.py}`
* `apps/web/app/documents/[id]/page.tsx` (one card)
* `apps/web/lib/types.ts`
* `infrastructure/docker/python.Dockerfile` and `.dockerignore` (copy `ml/artifacts`; `AG_AI_MODEL_DIR`)
* `pyproject.toml` / `uv.lock` (uv group `ml`: numpy, scipy, scikit-learn, pyarrow — training only, not in
  the image)
* `.gitignore` (dataset manifests)
* `ml/README.md`, `ml/{datasets,training,inference,models,evaluation}/README.md`
* `docs/{API,DATABASE,ARCHITECTURE,FEATURE_PARITY,PRIVACY,RESEARCH}.md`
* `README.md`, `DEVELOPMENT_PROGRESS.md`

The similarity engine (`services/similarity`, `ag_core/services/similarity*.py`) was not modified.

## 3. Datasets and licences (details in `ml/datasets/manifests/`)

| Id | Source (Hugging Face, pinned revision) | Licence (as stated by the dataset card) | Language | Categories | Use |
|---|---|---|---|---|---|
| hc3-en | Hello-SimpleAI/HC3 @4d0ff181 | CC-BY-SA-4.0; stricter licences of the source datasets apply | en | human, ai_generated (ChatGPT) | train/val/test |
| mage-en | yaful/MAGE @342663f0 | Apache-2.0; the licences of the human source datasets also apply | en | human, ai_generated (27 generators), ai_paraphrased, human_text_ai_paraphrased | train/val/test; OOD eval |
| el-legal-human | AI-team-UoA/greek_legal_code @de0fdb34 | CC-BY-4.0 | el | human | feasibility |
| el-wikipedia-human | wikimedia/wikipedia 20231101.el @b04c8d1c | CC-BY-SA-3.0 / GFDL | el | human | feasibility |
| el-gpt4-selfinstruct | CausalLM/GPT-4-Self-Instruct-Greek @ab608c2b | CC-BY-4.0 (the generator's terms may also apply) | el | ai_generated (GPT-4) | feasibility |
| el-eu-instruct | openeurollm/EU-Instruct-Following-Synthetic @a8b22fd1 | Apache-2.0 | el | ai_generated (generator not stated) | feasibility |

The permitted-use notes in the manifests are our assessment, not legal advice. Raw data is not committed.

* MAGE uses `label 1 = human` (verified).
* No dataset was found for machine-translated text or for AI-assisted (edited) text. These categories are
  not evaluated.

## 4. Model and methodology

* L2 logistic regression on `aifeat-1` features.
* C is chosen from {0.5, 2, 8} by validation log-loss. The chosen C = 8 is at the edge of the grid.
* Platt calibration on validation.
* AI threshold: the smallest t ≥ 0.80 with validation human FPR ≤ 1 % (result: 0.8887). Low threshold: 0.2.
* Splits are grouped (HC3 by question; MAGE by its own files). Cross-split duplicates are removed.
* Criteria (`criteria-aidetect-1`) were written before any test data were scored.
* Evaluation runs through the application's inference code.
* Training is deterministic: a second run reproduced the artefact byte for byte
  (sha256 `0a6af587…31881`, `docs/test-results/phase3-reproducibility.txt`).

Full description: docs/AI_DETECTION.md.

## 5. Evaluation results (actual; docs/AI_DETECTION_EVALUATION.md, `ml/evaluation/reports/evaluate-en.json`)

The English test set (≥ 100-word windows) has 27,502 human and 28,953 AI windows.

**Pre-registered criteria**

| Criterion | Value | Limit | Result |
|---|---|---|---|
| FPR | 0.96 % | ≤ 1 % | pass |
| FPR Wilson-95 % upper bound | 1.08 % | ≤ 2 % | pass |
| ROC-AUC | 0.960 | ≥ 0.90 | pass |
| ECE | 0.014 | ≤ 0.05 | pass |
| Pseudo-document FPR | 1.26 % | ≤ 5 % | pass |
| **OOD human FPR** | **7.26 %** (DialogSum 25 %, CNN 5.4 %) | ≤ 5 % | **fail** |

**Other metrics**

* In-distribution: precision 0.986, recall 0.635, F1 0.772, accuracy 0.808, PR-AUC 0.966.
* FPR by window length: 5.26 % (50–99 words), 1.32 % (100–199), 0.70 % (200–300).
* Share of windows flagged:

  | Category | Flagged |
  |---|---|
  | Unseen generator GPT-4 | 32.7 % |
  | Model-paraphrased AI | 24.7 % |
  | Model-rewritten human | 14.5 % |
  | Mixed documents (human + one AI passage) | 47.1 % |

**Greek feasibility**

* A model trained on legal-human vs EU-Instruct-AI scores 1.000 on its own sources but flags 73.7 % of
  human Wikipedia windows. The two sources are separated by genre alone, so these data cannot support a
  valid test.
* The English model flags 99.6–100 % of human Greek windows.

**Decision:** not validated for English or Greek. `register-ai-model` recorded the English model as
`registered`, so it is never used (`docs/test-results/phase3-registry.txt`).

## 6. Test results (executed; outputs in `docs/test-results/`)

| Command | Result |
|---|---|
| `.venv/bin/pytest -q` (PostgreSQL + Redis) | **324 passed** (285 before Phase 3; 39 new: 18 engine unit, 4 metrics unit, 17 integration) |
| `cd apps/web && npm run typecheck && npm test` | typecheck clean; **19 passed** (14 before + 5 new) |
| `.venv/bin/ruff check .` | All checks passed |
| `alembic upgrade head`, `alembic check`, downgrade 0003→0002→upgrade | No new operations detected; downgrade/upgrade ran |
| Backend Docker image (with the sandbox CA layer, as in Phase 2) | Built. 59 API paths including the 2 new ones; `numpy` is absent from the image; `AI_MODEL_UNAVAILABLE` |

What the tests cover:

* **Unit:** preprocessing, features, windows, artefact errors, cache, all six statuses, Greek, mixed
  Greek/English, unsupported language, layer-B offsets, engine status.
* **Integration:**
  * API, job stages, registry gate (including artefact/report mismatch and path traversal), tampered
    artefact, withdrawn model;
  * Greek, short, unsupported-language and unprocessed documents; cancellation;
  * IDOR (another institution, same-institution non-owner, anonymous);
  * deletion cascade; audit without text.

Integration tests use clearly labelled **TEST FIXTURE** models that react only to an artificial token. They
test the wiring, not detection quality.

## 7. Known limitations

* No validated model, so no AI-writing indication is shown to users.
* The English model is trained on HC3/MAGE genres. It contains no student essays and its generators are from
  2023 or earlier. It misses about a third of in-distribution AI windows and about two thirds of GPT-4
  windows.
* Paraphrased, translated and edited AI text is mostly not recognised. "AI-assisted" is not a class.
* Fairness for non-native, formulaic or heavily edited human writing is not measured (no labelled data).
* Greeklish (`el-Latn`) and other languages are not supported.
* Windows are analysed independently. There are no sentence-level labels.

## 8. Outstanding issues

1. Obtain more diverse English human data (dialogue, news, scientific, student writing) and newer
   generators. Train a **new** version and evaluate it on a **new, untouched** OOD test set. The current OOD
   set has been seen.
2. Obtain a licensed Greek corpus pairing human and AI text for the same prompts or genre, ideally student
   assignments.
3. Before enabling any model, the institution must assess the EU AI Act classification (docs/PRIVACY.md §6,
   item 3) and the risks to non-native writers.
4. Extend the C grid (the best value is at its edge) in the next model version.

## 9. Acceptance criteria (§14)

| # | Criterion | Status |
|---|---|---|
| 1 | Engine implemented | Met |
| 2 | Independent of plagiarism detection | Met |
| 3 | Greek to the extent supported by validated data | **Partially met.** Greek is fully handled as `insufficient_data` (routing, statuses, tests, feasibility evidence), but **no Greek model exists**, because the data cannot validate one |
| 4 | Dataset sources and licences documented | Met |
| 5 | Reproducible training/integration | Met (byte-identical retraining) |
| 6 | Metrics from actual test execution | Met |
| 7 | False positives explicitly evaluated | Met (in-distribution, by length, domain, OOD, documents, Greek) |
| 8 | Unsupported/inconclusive handled | Met |
| 9 | Integrates with the application | Met. In production it currently returns `model_unavailable`, because no model passed validation |
| 10 | Unit and integration tests executed | Met (324 + 19 passed) |
| 11 | No unrelated functionality broken | Met (all 285 earlier tests pass; similarity code unchanged) |
| 12 | Implementation and limitations documented | Met |

**Not met: a validated, usable AI-writing detector.** This is reported, not worked around. No mock result,
placeholder score or relaxed threshold was used.

## 10. Phase 1 and Phase 2 intact

* All 285 Phase 1/2 tests pass unchanged, and the Phase 1/2 web tests pass.
* Migration `0003` is additive.
* Existing endpoints behave as before. `POST /analyses` keeps recording `MODEL_UNAVAILABLE` for
  `ai_writing` while no model is validated.

## 11. Running and testing Phase 3

```bash
uv sync                                    # application; add --group ml for training/evaluation
.venv/bin/academicguard migrate            # applies 0003
.venv/bin/pytest -q tests/unit/test_ai_detection.py tests/unit/test_ml_metrics.py tests/integration/test_ai_writing.py
cd apps/web && npm test
```

Rebuild and evaluate models: ml/README.md. Register a model, which validates only if its report passed:

```bash
AG_AI_MODEL_DIR=ml/artifacts .venv/bin/academicguard register-ai-model --artifact <file>.json.gz \
    --evaluation ml/evaluation/reports/evaluate-<lang>.json
```

Then use `POST /api/v1/documents/{id}/ai-writing` and `GET /api/v1/ai-writing/results/{id}?include_text=true`.
