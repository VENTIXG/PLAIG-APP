# AI-writing detection engine (Phase 3)

Status labels follow docs/RESEARCH.md: **verified** (checked in this repository by running code or
reading the dataset), **independent design** (our own engineering choice), **unverified
assumption**.

## 1. What the engine does — and does not do

The engine gives a **probabilistic indication** about the linguistic characteristics of passages of
a submitted document: how similar each passage is to the AI-generated texts in the model's training
data, as a calibrated probability. It is **not** a determination of authorship.

* It never states that a text was written by AI or by a person.
* It never identifies a specific AI model or product (no generator-attribution model was validated).
* It never triggers an action: no accusation, disciplinary step, grade change or rejection. The
  result is shown to authorised staff for human review together with its limitations.
* It is independent of the similarity (plagiarism) engine: separate tables
  (`ai_writing_results`, `ai_window_predictions`), job type (`AI_WRITING_ANALYSIS`), registry task
  (`ai_writing_detection`), API endpoints and datasets. No score is ever combined with a similarity
  score.

## 2. Result statuses

| Status | Meaning | Numbers |
|---|---|---|
| `available` | Windows were analysed with a validated, calibrated model | per-window probabilities, word shares |
| `inconclusive` | Analysed, but > 50 % of analysed words fall between the thresholds | shares only, `document_indication: null` |
| `unsupported_language` | Document (or all eligible text) in a language the engine does not handle | none |
| `text_too_short` | < 300 qualifying words (or < 300 words in a language with a validated model) | none |
| `insufficient_data` | In-scope language (Greek/English) without a validated model, or unreliable extraction | none |
| `model_unavailable` | No validated model, or the artefact failed to load/verify | none |

Plus job states `queued`, `running`, `failed`, `cancelled`. `summary` is non-null only for
`available`/`inconclusive`; a CHECK constraint enforces this in the database.

Every result has: `status`, `reason_code`, `language`, `qualifying_words`, `analyzed_words`, model
name/version/sha256/thresholds, `summary`, `explanation` (plain language) and `limitations`.

## 3. Pipeline (independent design)

1. **Eligible text** — Phase 1 qualifying segments (policy `qualifying-v1`: headings, bibliography,
   code, tables, captions, short fragments, extraction artefacts, Greeklish and other languages are
   excluded). Units are the Phase 1 sentences lying entirely inside qualifying segments, with their
   sentence-level language. Documents beyond `AG_AI_MAX_QUALIFYING_WORDS` are analysed up to that
   limit (`summary.truncated_at_words`).
2. **Windows (`win-1`)** — consecutive sentences grouped to ~200 words (max 300, min 100); a short
   trailing group is merged. Window offsets are **layer-B offsets** of the analysed `version_id`
   (`raw_text[start:end]` is the window text).
3. **Language routing** — each window's language is the majority language of its sentences. A window
   is analysed only by a model validated for that language; otherwise it is stored as `excluded`
   (`language_not_validated` / `unsupported_language`) with no probability.
4. **Features (`aifeat-1`)** — canonical text (NFC + Phase 1 `AI_INFERENCE` normalisation, casefold,
   digits → 0, punctuation spacing canonicalised so tokenisation artefacts of a source corpus are
   not learnable), hashed character 3–5-grams and word 1–2-grams (CRC-32, 2^19 buckets), sublinear
   tf, L2-normalised.
5. **Model (`aidetect-linear-1`)** — L2 logistic regression; **Platt calibration** on the validation
   split; thresholds from validation data by a pre-registered rule: `ai` = smallest t ≥ 0.80 with
   validation human false-positive rate ≤ 1 %; `low` = 0.2.
6. **Labels** — `ai_consistent` (p ≥ ai), `inconclusive` (low ≤ p < ai), `not_flagged` (p < low).
7. **Document indication** — `ai_consistent_passages_found` if any analysed window is
   `ai_consistent`, otherwise `no_ai_consistent_passages`; `inconclusive` status if most analysed
   words are inconclusive.

Why this model family: it is small (one float vector), CPU-only, deterministic, fast (pure Python
inference, ~2–3 ms per window measured on the development machine), auditable and trainable on the
available data. Inference needs no numpy/torch; training dependencies are in the uv group `ml` only.
It is not claimed to be state of the art.

## 4. Models, registry and runtime safety

* Artefacts live in `ml/artifacts/` (`AG_AI_MODEL_DIR`), referenced by bare file name.
* `academicguard register-ai-model --artifact F --evaluation REPORT` sets `validated` **only** if the
  report was written by `ml/pipeline/evaluate.py` for exactly that artefact (sha256, name, version),
  uses criteria `criteria-aidetect-1`, and every criterion passed; languages are restricted to those
  validated **and** built into the artefact. Otherwise the entry is `registered` and never runs.
* Phase 5: the criteria are **recomputed from the report's measured values** (`CRITERIA_GATES`, kept identical
  to the criteria file by a test); a report whose pass flags disagree with its values is refused
  (`EVALUATION_CRITERIA_NOT_MET`). TEST FIXTURE artefacts are refused (`MODEL_IS_TEST_FIXTURE`) unless
  `AG_ALLOW_TEST_FIXTURE_MODELS=true` in a non-production environment, both at registration and at load time.
* `academicguard withdraw-ai-model` stops a model immediately.
* At run time the artefact's sha256 is checked against the registry; a mismatch, a missing or a
  malformed file gives `model_unavailable` with `MODEL_ARTIFACT_CHECKSUM_MISMATCH` /
  `MODEL_ARTIFACT_MISSING` / `MODEL_ARTIFACT_INVALID`.
* Models are loaded once per process and cached (thread-safe). Analysis runs in the Celery worker
  (job `AI_WRITING_ANALYSIS`, stages RETRIEVE_TEXT, SELECT_UNITS, LOAD_MODELS, ANALYZE, PERSIST), never
  in the request thread.

## 5. Privacy

Text is processed locally; nothing is transmitted. Logs, job stage details and audit events contain
counts and codes only. Window text is returned by the API only on request (`include_text=true`) to
users who may read the document. Deleting a document deletes its results and window predictions
(`ON DELETE CASCADE` from `document_versions`).

## 6. Known limitations (apply to every result)

* Trained on specific public English datasets (HC3, MAGE); behaviour on student essays, other genres
  and newer generators is not established by these data.
* Human text can score as AI-like — formulaic, heavily edited and non-native writing are known risk
  groups in the literature (unverified for this model on student data).
* Paraphrased, translated or human-edited AI text is often not recognised; AI-assisted editing is
  not a separate class.
* Greek: no validated model (see docs/AI_DETECTION_EVALUATION.md §Greek).
* Windows shorter than 100 words are not analysed; results on 100–200-word windows are less reliable.

See docs/AI_DETECTION_EVALUATION.md for the measured results.
