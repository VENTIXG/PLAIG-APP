# Dataset card — data used for AI-writing detection research

No student documents were used. Raw data is never committed; each dataset has a manifest in
`ml/datasets/manifests/` with source URL, pinned revision, file sha256, licence assessment, label
definitions, collection method, split policy and limitations. Licence statements are copied from the
dataset cards and **need legal review before any redistribution of trained artefacts**.

| Manifest | Dataset | Language | Classes | Pinned revision | Licence (as stated by the dataset card) | Used for |
|---|---|---|---|---|---|---|
| `hc3-en` | HC3 (Hello-SimpleAI/HC3) | en | human, AI (ChatGPT) | `4d0ff181…` | CC-BY-SA-4.0 (with source-dataset caveats) | train / validation / test |
| `mage-en` | MAGE (yaful/MAGE) | en | human, AI (27 generators), paraphrased | `342663f0…` | Apache-2.0 (human texts from public datasets) | train / validation / test / OOD |
| `el-legal-human` | greek_legal_code (AI-team-UoA) | el | human | `de0fdb34…` | CC-BY-4.0 | Greek feasibility only |
| `el-wikipedia-human` | Wikipedia el 2023-11-01, shard 3 | el | human | `b04c8d1c…` | CC-BY-SA-3.0 / GFDL | Greek feasibility only |
| `el-gpt4-selfinstruct` | GPT-4-Self-Instruct-Greek (CausalLM) | el | AI (GPT-4) | `ab608c2b…` | CC-BY-4.0 (generator terms may apply) | Greek feasibility only |
| `el-eu-instruct` | EU-Instruct-Following-Synthetic, Greek | el | AI (generator not stated) | `a8b22fd1…` | Apache-2.0 | Greek feasibility only |

## Processing

Checksum verification → removal of empty records and duplicates (1,508 cross-split duplicates dropped as
leakage, 5,808 same-split duplicates) → per-stratum caps → language check → windowing with the application's
own code. Splits are deterministic by group (HC3 question, MAGE file). Reports: `ml/evaluation/reports/prepare-*.json`.

## Known gaps

* No student essays, no non-native-speaker writing, no AI-assisted (edited) writing in any dataset.
* Greek: human and AI texts never share genre or prompt, so no valid Greek test can be built.
* The English OOD set has now been seen; a future model needs a new, untouched test set.
* Phase 5 found **no additional independent evaluation data** reachable from this environment; no new
  evaluation was run, and none is claimed.
