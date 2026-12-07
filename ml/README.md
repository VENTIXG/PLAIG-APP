# Machine learning workspace (empty in Phase 1)

No model, dataset or training code exists yet, and nothing is downloaded in Phase 1.

| Directory | Purpose (later phases) |
|-----------|------------------------|
| `datasets/` | Dataset *manifests* (source, licence, language, size, collection date, consent basis, split definitions). Raw data is never committed. |
| `training/` | Reproducible training code and configs. |
| `evaluation/` | Evaluation protocols and reports. These must include false-positive rates per language (en/el), per text length and on human-written Greek text, plus calibration. |
| `inference/` | The inference runtime used by the AI-writing engine, CPU-compatible with GPU optional. |
| `models/` | Local artefact cache (git-ignored). Artefacts are referenced by URI and SHA-256 in `model_registry_entries`. |

Rule: an engine may only use a model whose `model_registry_entries.status` is `validated` and
whose `evaluation` field contains the evidence above. Until then the engine reports
`AI_MODEL_UNAVAILABLE`.
