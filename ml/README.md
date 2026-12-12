# Machine learning workspace (Phase 3: AI-writing detection)

Everything needed to rebuild the AI-writing models from public data, and the evidence the
application requires before a model may run.

| Path | Content |
|------|---------|
| `datasets/manifests/*.json` | One manifest per dataset: source, pinned revision, file sha256, licence and permitted-use assessment, languages, categories, label definitions, collection method, split policy, known limitations. Raw data is never committed. |
| `pipeline/sources.py` | Loaders that map each dataset to records with a category (`human`, `ai_generated`, `ai_paraphrased`, `human_text_ai_paraphrased`), domain, generator, group and split. |
| `pipeline/prepare.py` | Checksum verification → empty/duplicate removal (cross-split duplicates dropped) → per-stratum caps → language check → windowing with the application's windowing code. |
| `pipeline/train.py` | Logistic regression on the application's features; C chosen on validation; Platt calibration and thresholds on validation. Never reads test data. |
| `pipeline/evaluate.py` | Held-out evaluation through the application's inference and engine code; applies the pre-registered criteria. |
| `pipeline/greek_feasibility.py` | Greek feasibility study (no Greek model is packaged). |
| `pipeline/aidetect2.py` | `aidetect-2`: window pool, token statistics (`ag_ai_detection.lmstats`), fit on development data, test evaluation against `criteria-aidetect-2.json`. |
| `pipeline/metrics.py` | Metrics (Wilson intervals, ROC-AUC, PR-AUC, ECE, reliability, Brier). |
| `evaluation/criteria-aidetect-1.json`, `evaluation/criteria-aidetect-2.json` | Validation criteria fixed before test scoring. |
| `evaluation/reports/` | Machine-written reports (counts and metrics only). |
| `artifacts/` | Packaged models the application may load (after registration). |

## Rule

The engine uses a model only if its `model_registry_entries` row is `validated`, which
`academicguard register-ai-model` sets only when the evaluation report for exactly that artefact
passed every criterion, and only for the languages that passed. Otherwise the engine reports
`model_unavailable` / `insufficient_data` and produces no number.

## Reproduce

```bash
uv sync --group ml                       # numpy, scipy, scikit-learn, pyarrow (training only)
# 1. download the pinned files listed in ml/datasets/manifests/*.json (sha256 verified)
.venv/bin/python -m ml.pipeline.sources --data-dir $DATA
.venv/bin/python -m ml.pipeline.prepare --language en --data-dir $DATA --out-dir $PREP/en \
    --report ml/evaluation/reports/prepare-en.json
.venv/bin/python -m ml.pipeline.train --prepared $PREP/en --out ml/artifacts/aidetect-en-1.0.0.json.gz \
    --report ml/evaluation/reports/train-en.json
.venv/bin/python -m ml.pipeline.evaluate --artifact ml/artifacts/aidetect-en-1.0.0.json.gz \
    --prepared $PREP/en --report ml/evaluation/reports/evaluate-en.json
.venv/bin/python -m ml.pipeline.prepare --language el --data-dir $DATA --out-dir $PREP/el \
    --report ml/evaluation/reports/prepare-el.json
.venv/bin/python -m ml.pipeline.greek_feasibility --prepared $PREP/el --scratch /tmp/el \
    --english-artifact ml/artifacts/aidetect-en-1.0.0.json.gz --report ml/evaluation/reports/greek-feasibility.json
```

### `aidetect-2` (Binoculars score, December 2026)

These steps need an ML environment with `torch`, `transformers`, `scikit-learn`, `pandas`, `pyarrow` and
`zstandard`, set up separately from the application lockfile. They also need local copies of the two pinned
models in `ml/pipeline/lmpair-salamandra-2b.json`, and `PYTHONPATH=services/language:services/ai_detection:packages/shared`.

```bash
python -m ml.pipeline.aidetect2 pool $RAW $S/pool.parquet           # one window per document, dev/test by hash
python -m ml.pipeline.aidetect2 score $S/pool.parquet SEL_DEV.json $S/feats-dev.jsonl \
    --observer $MODELS/BSC-LT__salamandra-2b --performer $MODELS/BSC-LT__salamandra-2b-instruct \
    --config ml/pipeline/lmpair-salamandra-2b.json --only-binoculars
python -m ml.pipeline.aidetect2 fit $S/pool.parquet $S/feats-dev.jsonl --config ml/pipeline/lmpair-salamandra-2b.json \
    --models-dir $MODELS --out-dir $OUT --report ml/evaluation/reports/fit-aidetect-2.json
# freeze (commit) the artefacts, then score the TEST windows the same way and evaluate once:
python -m ml.pipeline.aidetect2 evaluate $S/pool.parquet $S/feats-test.jsonl --artifact $OUT/aidetect-lm-el-2.0.0.json \
    --artifact $OUT/aidetect-lm-en-2.0.0.json --ngram-artifact ml/models/aidetect-en-1.0.0.json.gz \
    --report ml/evaluation/reports/evaluate-aidetect-2.json
```

`SEL_DEV.json` lists the ids of the DEV windows of the calibration sources in
`ml/evaluation/criteria-aidetect-2.json`. Commands as run, with their output:
docs/test-results/aidetect-2-evaluation.txt.

`fetch()` in `pipeline/sources.py` downloads a manifest's files at the pinned revision. Results and
decisions: docs/AI_DETECTION_EVALUATION.md.
