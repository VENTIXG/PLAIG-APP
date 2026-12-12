# ml/artifacts

Packaged AI-writing models (`aidetect-linear-1` format: gzip JSON with float32 weights). The
directory is copied into the API/worker image (`AG_AI_MODEL_DIR`). A file here does nothing on its
own: a model runs only after `academicguard register-ai-model` has checked its sha256 against an
evaluation report that passed every pre-registered criterion
(`ml/evaluation/criteria-aidetect-1.json`), and only for the languages that passed.

Artefacts that failed validation are not committed; see `ml/evaluation/reports/` and
docs/AI_DETECTION_EVALUATION.md.

The `aidetect-lm` 2.0.0 artefacts (format `aidetect-lm-1`, Greek and English) were committed here
in commit `579c78e`, to freeze them before testing. They were removed after they failed validation.
