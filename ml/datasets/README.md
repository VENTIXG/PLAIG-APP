# ml/datasets

Raw data is never committed. Each dataset is described by a manifest in `manifests/` (source URL,
pinned revision, file paths and sha256, licence as stated by the dataset card and our permitted-use
assessment, languages, categories and label definitions, collection method, split policy, known
limitations and biases). `python -m ml.pipeline.sources --data-dir DIR` downloads and verifies the
files. Categories are kept distinct: `human`, `ai_generated`, `ai_paraphrased`,
`human_text_ai_paraphrased`; translated text has no dataset and is not evaluated.
See docs/AI_DETECTION_EVALUATION.md and docs/RESEARCH.md §6.
