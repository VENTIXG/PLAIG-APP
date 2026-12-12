# ml/evaluation

* `criteria-aidetect-1.json`, `criteria-aidetect-2.json` — validation criteria, written BEFORE any test split was scored.
* `reports/` — machine-written reports: `prepare-*.json` (data counts and drops),
  `train-*.json` (training record), `evaluate-*.json` (held-out metrics and the criteria
  decision), `greek-feasibility.json`; for `aidetect-2`, `fit-aidetect-2.json` (development data) and
  `evaluate-aidetect-2.json` (test data and the decision). Reports contain counts and metrics only, never text.

Human-readable summary: docs/AI_DETECTION_EVALUATION.md.
