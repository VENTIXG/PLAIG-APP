# AI-writing detection: data and method research (December 2026)

This document records the research behind the second detector family (`aidetect-2`). The aim was a
detector for **Greek** and **English** student writing. It lists the datasets and papers examined, what
each one contains, whether it was usable, and why. Results are in docs/AI_DETECTION_EVALUATION.md §6.

Labels follow docs/RESEARCH.md:

* **verified**: read in this session from the primary source (paper PDF, dataset card or data file);
* **historical**: an earlier published result that was not re-measured here;
* **unverified assumption**.

No vendor's private code, data, models or APIs were used.

## 1. Question and constraints

The question: can a detector tell AI-generated text from human text in Greek and English, at a false-positive
rate (FPR) low enough to use on students? Constraints:

* Pre-registered criteria, as for `aidetect-1`. A model is used only if it passes them (CLAUDE.md rules 2–3).
* Compute: 4 CPU cores (with AMX-BF16), 15 GB RAM, no GPU.
* Network: Hugging Face, arXiv, ACL Anthology, OpenAlex, PyPI and GitHub were reachable.
  * Zenodo was not reachable from this environment.
  * Hugging Face's EU storage host (`cas-bridge.xethub-eu.hf.co`) was not reachable either.
* No commercial generator could be queried, because there are no keys and no external transmission.
  Every AI-generated text used here comes from a published dataset.

## 2. Search method

The searches ran on 11 December 2026:

* **Hugging Face Hub API**, full-text search. Terms included: machine-generated, ai-generated, llm generated,
  mgt, ai text detection, human vs ai, multilingual detection, persuade, daigt, essays, raid. The search
  also covered every dataset tagged `language:el` that matched generated, synthetic, gpt, llm, ai, human,
  essay, student, machine, chatgpt or authorship. Finally, it listed the datasets of the Greek NLP groups
  IMISLab, AI-team-UoA, ilsp and nlpaueb.
* **OpenAlex**, for works since 2023-06 or 2024-01. Queries:
  * "machine-generated text detection Greek";
  * "AI-generated text detection Greek language";
  * "multilingual machine-generated text detection benchmark";
  * "LLM-generated text detection multilingual dataset 2025";
  * "Greek ChatGPT generated text detection";
  * "detection of AI-generated essays students multilingual";
  * a title-and-abstract search for "Greek" with machine-generated, AI-generated, LLM-generated and
    "generated text detector".
* **Full papers** from ACL Anthology and arXiv, for every candidate benchmark. Each PDF was searched for
  "Greek" to check language coverage.

## 3. Findings: Greek

No dataset or paper was found that targets AI-generated **Greek** text specifically. Greek appears only
in multilingual benchmarks:

| Resource | Greek? | Content | Licence / access | Used here |
|---|---|---|---|---|
| **MULTITuDE v3** (Macko et al. 2025; Zenodo 15519413; used by *Authorship Attribution in Multilingual Machine-Generated Texts*, ACL 2026) | yes, verified (Table 1 of the ACL 2026 paper: el train 7,944 / test 2,384) | News articles from MassiveSumm (human), plus texts from 7 LLMs prompted with the same headlines: Mistral-7B-Instruct-v0.2, OPT-IML-Max-30B, Eagle-7B, Vicuna-13B, Llama-2-70B-Chat, Aya-101, GPT-3.5-Turbo-0125 | Zenodo, not reachable here; human texts are news under research-use terms | **no** (not reachable). This is the best candidate for a future Greek **training** set. |
| **MultiSocial** (Macko et al., ACL 2025) | yes, verified (language list) | Social-media posts in 22 languages from 5 platforms; about 58k human texts and texts from 7 multilingual LLMs | "for non-commercial research purpose only" (paper, verified); Zenodo 13846152 | **no** (not reachable; licence excludes use in a product) |
| CEAID (Findings ACL 2026) | no | Central European languages | – | no |
| DetectRL-X (ACL 2026) | no (8 languages, Greek not mentioned) | – | – | no |
| GenAI Content Detection Task 1 (COLING 2025) | no mention of Greek | – | – | no |
| M4 / M4GT-Bench, SemEval-2024 Task 8 | no (historical) | – | – | no |
| **ilsp/greek_civics_qa** | yes | 407 questions from the Greek secondary-school civics textbooks (Κοινωνική και Πολιτική Αγωγή Γ' Γυμνασίου, Πολιτική Παιδεία Α' Λυκείου). The curated textbook answer, plus **two ChatGPT answers to the same question** (dated 2023-08 and 2023-10) | CC BY-NC-SA 4.0 | **yes**, evaluation only: the one same-prompt human/AI Greek set in a school register |
| ilsp/llms4eu_synthetic_qa | yes | Greek Q&A generated in 2026 by DeepSeek-V4-Flash from FineWiki articles | file stored on HF EU storage, not reachable | no (not reachable) |
| CausalLM/GPT-4-Self-Instruct-Greek | yes | GPT-4 instruction answers | CC BY 4.0 | yes (AI) |
| openeurollm/EU-Instruct-Following-Synthetic (el) | yes | Synthetic instruction answers; generator not stated | see manifest | yes (AI) |
| agentlans/lightblue-tagengo-gpt4 (Greek file) | yes | 306 GPT-4 answers to real user prompts in Greek | Apache 2.0 | yes (AI) |
| ServiceNow-AI/M2Lingual | multilingual, GPT-4 | – | CC BY-NC-SA 4.0 | no (not needed) |
| ilsp/scipar_parallel_docs (en-el) | yes | Greek **and** English abstracts of theses and dissertations from Greek and Cypriot university repositories (SciPar v2021, so all written before ChatGPT). Students wrote most of them; the English abstracts are by non-native writers | CC BY-NC-SA 4.0 | **yes**, human (academic, student-written), evaluation only |
| IMISLab/GreekReddit | yes | Greek Reddit posts. The base-36 post id dates each post; posts before November 2022 are marked | Apache 2.0 | yes (human, social) |
| IMISLab/DemosQA | yes | r/greece answers (2024, after ChatGPT; the dataset labels them human) | Apache 2.0 | yes (human, eval only, marked post-2022) |
| Greek Wikipedia (2023-11 dump), greek_legal_code | yes | encyclopedia, legislation | see manifests | yes (human) |

**What does not exist publicly (verified, to the extent of the searches above):**

* Greek **student essays**, human or AI. The closest material is student-written thesis abstracts (SciPar)
  and school-textbook answers paired with ChatGPT answers (civics QA).
* Greek text from the newest generators (GPT-5.x, Claude 5.x, Gemini 3.x) in any public dataset reachable
  from this environment.

## 4. Findings: English

| Resource | Content | Licence | Used here |
|---|---|---|---|
| **dropslop/ai-tells-student-essays** (December 2026; Zenodo 10.5281/zenodo.25022962, HF mirror) | 600 essays by **claude-sonnet-5-5, claude-haiku-5-5, gpt-5.4-mini, gemini-3.8-flash** on the 15 PERSUADE prompts, written "as a student in grade N" | CC BY 4.0 | **yes** (AI, student-essay genre, newest generators) |
| **PERSUADE 2.0** (Crossley et al. 2024), via HF mirror `realbenpope/PERSUADE_manageable` | Argumentative essays by US students in grades 6–12, written before ChatGPT. The mirror was checked against the dropslop per-essay word counts: all 15,528 joined essays match exactly (`\w+` tokens) | CC BY 4.0 (per the dropslop card) | **yes** (human student essays) |
| SciPar English abstracts by Greek authors | non-native academic English | CC BY-NC-SA 4.0 | yes (human, non-native) |
| HC3 | ChatGPT (2023-01) vs human answers | see manifest | yes |
| lightblue-tagengo-gpt4 (English file) | GPT-4 answers | Apache 2.0 | yes (AI) |
| RAID (Dugan et al., ACL 2024) | 6M+ generations, 11 models, 8 domains, 11 attacks | MIT | not used (no student or Greek data; size) |
| MAGE | – | – | used by `aidetect-1` |

## 5. Findings: methods (literature)

* **Binoculars** (Hans et al., ICML 2024), verified from the abstract. It contrasts two related LLMs and
  needs no training data. Reported "over 90% of generated samples from ChatGPT … at a false positive rate
  of 0.01%" on the authors' English benchmarks (historical for our purposes: not re-measured).
* **Fast-DetectGPT** (Bao et al., ICLR 2024), verified from the abstract. It uses conditional probability
  curvature and is zero-shot.
* **RAID** (ACL 2024), verified from the abstract. Detectors "are easily fooled by adversarial attacks,
  variations in sampling strategies, repetition penalties, and unseen generative models".
* **NormDetect** (arXiv 2610.41459, 2026), verified from the paper.
  * Detectors for human-written web text must run at a very low FPR.
  * The threshold should be calibrated **on human text only**.
  * Learned heads on token statistics can flag too many human texts in some sections, so the authors
    anchor them to a zero-shot score.
  * Unicode normalisation (homoglyphs, format characters) must come first.
* **Liang et al. 2023** (*Patterns*), verified from the abstract. GPT detectors "frequently misclassify
  non-native English writing as AI generated".
* **MultiSocial / MULTITuDE / CEAID** (KInIT, 2025–2026), verified from the papers. Fine-tuned detectors
  are best in-distribution, and cross-lingual or cross-domain transfer is weaker. Zero-shot detectors lag
  in non-English languages.
* **"AI writing signs"** (dropslop study, December 2026), verified from the dataset card. The signs that
  popular guides name were counted in pre-ChatGPT student essays and in 2026 AI essays:
  * at least one "core" sign: **13.4 %** of student essays and **15.0 %** of AI essays;
  * two or more different core signs: 0.3 % of student essays and 2.0 % of AI essays.

  **Surface "AI signs" do not separate student writing from AI writing.** For this reason no rule-based
  "signs" detector was built.

## 6. Method chosen for `aidetect-2`

On these grounds the new family scores text with token statistics from a pair of open language models
that cover Greek:

* `BSC-LT/salamandra-2b` (base) and `BSC-LT/salamandra-2b-instruct`, Apache 2.0, trained on 35 European
  languages including Greek;
* about 1.4 tokens per Greek word, against 6.3 for Qwen3-0.6B, whose Greek is mostly byte-level;
* EuroLLM-1.7B was not used because it is gated.

The module `ag_ai_detection.lmstats` computes twelve token statistics: the Binoculars score, Fast-DetectGPT
curvature, perplexity, entropy, rank and others. After a development pilot, the detector uses the **Binoculars
score alone**. In Greek, regressions on all statistics had learned genre. The pilot numbers are in
docs/AI_DETECTION_EVALUATION.md §6.2.

The operating threshold is calibrated on **human text only**, across genres, so that the share of human
windows flagged is controlled. The development and test splits and the criteria are in
`ml/evaluation/criteria-aidetect-2.json`, which was written before any development result was seen and
before any test window was scored.

**Outcome (2026-12-12):** neither language was validated.
* The share of human texts flagged stayed low on test data: 0.37 % in Greek and 0.28 % in English.
* Recall at that level was 26.2 % in Greek and 40.3 % in English; the minimum was 50 %.
* Recall was 3.5 % on 2026 AI essays and 7.9 % on Greek ChatGPT school answers.

Details: docs/AI_DETECTION_EVALUATION.md §6–7.
