# Technical research record

Phase 1 was asked to study ten public references before designing the system. This file
records what was actually accessed and which claims it relies on, and labels every claim by
its epistemic status.

## 1. Access status of the mandated references

**None of the ten references could be accessed from the development environment.** The
environment's outbound network policy does not allow these hosts. On 2026-12-07 the first
attempts failed with DNS resolution errors (`ENOTFOUND`), both from the shell and from a separate
web-fetch agent. A later re-check through the environment's HTTPS proxy returned
`HTTP 403 Forbidden (agent proxy: no rule or network setting allows this host)`. Nothing below
was verified against these pages.

| # | Reference | URL | Accessed? |
|---|-----------|-----|-----------|
| 1 | Turnitin AI writing detection model architecture and testing protocol (whitepaper) | https://www.turnitin.co.uk/whitepapers/turnitin-ai-writing-detection-model-architecture-and-testing-protocol | **No**, blocked |
| 2 | Turnitin AI Writing Report (guide) | https://guides.turnitin.com/hc/en-us/articles/22774058814093 | **No**, blocked |
| 3 | Turnitin AI writing model (guide) | https://guides.turnitin.com/hc/en-us/articles/28294949544717 | **No**, blocked |
| 4 | File requirements (guide) | https://guides.turnitin.com/hc/en-us/articles/28234943089933 | **No**, blocked |
| 5 | Similarity Report (guide) | https://guides.turnitin.com/hc/en-us/articles/24194876779661 | **No**, blocked |
| 6 | Exclusion filters (guide) | https://guides.turnitin.com/hc/en-us/articles/23539146689549 | **No**, blocked |
| 7 | Document integrity flags (guide) | https://guides.turnitin.com/hc/en-us/articles/27397357797517 | **No**, blocked |
| 8 | Translated Matching (guide) | https://guides.turnitin.com/hc/en-us/articles/30570324172941 | **No**, blocked |
| 9 | Current product release notes (guide) | https://guides.turnitin.com/hc/en-us/articles/27251688507533 | **No**, blocked |
| 10 | Historical document analysis patent CA2810041C | https://patents.google.com/patent/CA2810041C/en | **No**, blocked |

**Required follow-up (open):** someone with normal internet access must read these ten pages
and update this file. Each statement in §3 marked *Unverified* must then be confirmed, corrected
or removed. Until that happens, treat this file as a list of hypotheses.

No access was claimed or obtained to Turnitin source code, private databases, internal model
weights, training datasets or private APIs. This project is an independent implementation and
does not reuse any proprietary material.

## 2. Labels

| Label | Meaning |
|-------|---------|
| **Verified public documentation** | Confirmed against a public source during this project. *No claim currently has this label (see §1).* |
| **Historical published architecture** | Described in a published patent or paper that was read. *No claim currently has this label: the patent was not accessible.* |
| **Independently proposed design** | AcademicGuard's own engineering decision, justified on its own merits. |
| **Unknown proprietary detail** | Not public, or unknowable without the vendor's internal material. We do not guess at it. |
| **Unverified assumption** | Background knowledge or a project requirement taken as a premise but not checked against a primary source in this project. |

## 3. Claims and design decisions

### 3.1 AI-writing analysis

| Claim | Label | How Phase 1 uses it |
|-------|-------|---------------------|
| Commercial AI-writing detectors analyse long-form prose in segments (overlapping windows of sentences) and aggregate the segment predictions into sentence- and document-level indications. | Unverified assumption (background knowledge; reference 1 not read) | Phase 1 keeps sentence spans with original offsets (`document_sentences`) and qualifying segments, so later window-based inference can map predictions back to the original text. No inference exists. |
| Such detectors only analyse "qualifying" prose and exclude lists, tables, code, bibliographies and similar material. | Unverified assumption | A qualifying-text service is implemented as **our own application policy** (`qualifying-v1`), with every exclusion reason recorded. It is not presented as a reproduction of any vendor's rules. |
| A minimum of 300 and a maximum of 30,000 qualifying words for AI-writing analysis. | Project requirement (Phase 1 specification §14); whether any vendor uses the same limits is an unverified assumption | Configurable via `AG_AI_MIN_QUALIFYING_WORDS` / `AG_AI_MAX_QUALIFYING_WORDS`, with boundary tests at 299/300/30,000/30,001. |
| Model architecture, training data, thresholds, calibration and false-positive rates of commercial detectors. | Unknown proprietary detail | Not reproduced. Phase 1 has no AI-writing model and the API reports `AI_MODEL_UNAVAILABLE`. A future model must be trained and evaluated on our own documented datasets (`ml/`) and registered in `model_registry_entries` with its evaluation evidence before it can run. |
| Supported languages of commercial detectors. | Unverified assumption / unknown | AcademicGuard targets English and Greek. Greeklish (Greek in Latin script) is labelled `el-Latn` and is never treated as Greek prose. |

### 3.2 Similarity, exclusions and translated matching

| Claim | Label | How Phase 1 uses it |
|-------|-------|---------------------|
| A similarity report shows matched passages with their sources, and users can exclude quotes, bibliography and small matches. | Unverified assumption (references 5 and 6 not read) | Similarity is **not implemented** (`SIMILARITY_ENGINE_NOT_IMPLEMENTED`). Phase 1 provides the prerequisites: a block structure that identifies bibliography entries, a similarity normalization profile with offset maps, and a `source_repositories` table. |
| Translated (cross-language) matching detects text translated from another language. | Unverified assumption (reference 8 not read) | `TRANSLATED_MATCHING_NOT_IMPLEMENTED`. Mixed-language detection per block is implemented and is a prerequisite. |
| The vendor's source corpus (web, publications, prior submissions). | Unknown proprietary detail | Not available to us and not imitated. Sources will be institution-controlled repositories (`source_repositories`). |

### 3.3 Document integrity

| Claim | Label | How Phase 1 uses it |
|-------|-------|---------------------|
| Integrity checks flag manipulation such as hidden or white text, character substitution and text rendered as images. | Unverified assumption (reference 7 not read) | Inspection and flags are **not implemented** (`INTEGRITY_INSPECTION_NOT_IMPLEMENTED`). Extraction records raw signals: DOCX hidden-text spans, white-text spans, tracked changes, PDF garbled or missing text layers and image-only pages. These signals are stored without any conclusion drawn from them. |

### 3.4 File requirements

| Claim | Label | How Phase 1 uses it |
|-------|-------|---------------------|
| Vendor-specific size, page and format limits. | Unverified assumption (reference 4 not read) | Our limits are our own and configurable: 100 MB upload, 800 pages, 5,000,000 extracted characters and archive limits (see SECURITY.md). Supported formats: PDF, DOCX, TXT, RTF and pasted text. Legacy `.doc` is rejected explicitly. |

### 3.5 Historical patent CA2810041C

| Claim | Label |
|-------|-------|
| Contents of the patent. | **Not reviewed.** The page was not accessible, so this project makes no statement about the patent's contents and its design does not rely on it. |

## 4. Independently proposed design (summary)

Everything in ARCHITECTURE.md is an independently proposed design. It was chosen for our own
requirements (correct offsets, Greek/English support, privacy and auditable honesty) and does
not try to replicate any vendor's internals. Key points:

* The canonical representation keeps layers A–E separate, and every derived span maps back to original offsets.
* Engines report an explicit availability status. Unavailable functionality never yields a number.
* Language identification is a transparent heuristic. Its confidence is not a probability and is kept separate from any future AI-writing confidence.
* Qualifying text is an explicit, versioned application policy with per-block exclusion reasons.

## 5. Phase 2 research: similarity, fingerprinting and integrity (2026-12-09)

Before Phase 2, the person who configured the environment allowed several hosts. This section records
what was actually fetched in Phase 2. It **supersedes** the Phase 1 statements above only where it says so.

### 5.1 Access status

| Reference | Result |
|-----------|--------|
| Turnitin guides: Similarity Report (24194876779661), 23435833938701, exclusion filters (23539146689549), translated matching (30570324172941), integrity flags (27397357797517) | **Not accessible.** The host is now reachable, but every page returned HTTP 403 with a bot-challenge interstitial ("Just a moment…"). The challenge was **not** bypassed. Nothing in Phase 2 relies on these pages, and the Phase 1 labels in §3.2 and §3.3 stay *Unverified assumption*. |
| Turnitin AI whitepaper and remaining guides | Not retried (not needed for Phase 2). |
| Patent **CA2810041C**, "Systems and methods for document analysis" (patents.google.com) | **Read** (HTML page: bibliographic data, abstract, claims). Inventors are listed as Barrie, Kang, Storm, Chambers, Golik and Hartman. Priority date 2010-09-03, filed 2011-09-02, published 2015-12-08. Legal status shown: Active. Claim 1 covers converting received documents to images, mapping recognised text to the image, contextual mark-up on an invisible overlay image, and an originality report with **glyph-aware highlighting** using pixel coordinates. |
| Winnowing: Schleimer, Wilkerson & Aiken, "Winnowing: local algorithms for document fingerprinting", SIGMOD 2003 (author page and PDF on theory.stanford.edu) | **Read.** The algorithm and guarantee threshold t = w + k − 1 were checked against the paper. The *robust winnowing* tie rule is implemented as described. The author page lists errata for the code in Figure 5; our implementation does not derive from that code and is tested against a naive reference. The page also states that applications are covered by **US patent 6,757,675** and characterises claim 1 as limited to comparing a query document with content on the World Wide Web. That characterisation is the authors' and was **not** verified against the patent itself. |
| Unicode `confusables.txt` (unicode.org, security data) | **Read and vendored.** Version 18.0.0, dated 2026-08-06, stored at `services/integrity/ag_integrity/data/confusables.txt`, sha256 `6ed3ee967c9dfdf6677d563c9985182fbc50a2efb7d6059cd57b2e2ce18f5b92`. The version is read from the file header and stored on every inspection (`confusables_version`). Unicode terms of use apply. |
| OpenAlex API (`api.openalex.org/works`) | **Reachable.** One recorded response is stored as a test fixture. The response carries `x-ratelimit-*` headers, including `x-ratelimit-cost-usd`, which indicates per-request cost accounting. |
| Crossref REST API (`api.crossref.org/works`) | **Reachable.** One recorded response is stored as a test fixture. |
| CORE, Europe PMC, arXiv, DOAJ, Hugging Face (embedding model cards) | **Not reachable.** The environment proxy refused them. Following the environment rules, no alternative hosts were searched. No adapter or model was built for these. |

### 5.2 Claims used in Phase 2

| Claim | Label | How Phase 2 uses it |
|-------|-------|---------------------|
| Winnowing selects the minimum hash in every window of w consecutive k-gram hashes. Any shared substring of at least w + k − 1 tokens shares at least one selected fingerprint. Expected density for random input is 2/(w + 1). | **Historical published architecture** (paper read) | Fingerprint index (FINGERPRINTING.md §4). The density was measured at 0.3934 vs 0.4 (SIMILARITY_EVALUATION.md §7). |
| Rabin–Karp polynomial rolling hash; MinHash estimates Jaccard similarity (Broder 1997); LSH banding gives P = 1 − (1 − J^r)^b. | Historical published method. These are background knowledge; the original papers were **not** re-read in this project. | Implemented from the standard definitions and verified by our own tests: rolling equals direct hashing, and the LSH detection rate matches theory (SIMILARITY_EVALUATION.md §6). |
| Smith–Waterman local alignment; Levenshtein edit distance. | Historical published method (background knowledge, not re-read) | Smith–Waterman is used on candidate regions. Levenshtein is not used separately, because the alignment records the edit operations. |
| BM25 ranking. | Historical published method (not re-read) | **Not used.** Search uses PostgreSQL `ts_rank_cd`; FINGERPRINTING.md §9 explains why and how BM25 could be added. |
| Commercial similarity reports exclude quotes, bibliography and small matches, and group matches by citation status. | Unverified assumption (guides not accessible) | Filters and groups are **our own policy** (SCORING_POLICY.md, CITATION_RECOGNITION.md). They are not presented as a reproduction of any vendor's behaviour. |
| Vendor matching parameters (k, window, thresholds), corpus and ranking. | Unknown proprietary detail | Not reproduced and not guessed. Our parameters are engineering defaults (FINGERPRINTING.md §2). |
| CA2810041C claims glyph-aware highlighting on document images. | Historical published architecture (patent read) | Phase 2 highlights nothing; it stores character offsets. **A Phase 4 report viewer must have legal review before implementing image-layer or glyph-coordinate highlighting.** Text-offset highlighting is the independent design proposed here, but whether it is clear of the patent has not been assessed. |
| Integrity indicators (hidden text, character substitution, invisible characters). | Independently proposed design, built on Unicode data (verified) | Inspector `integrity-1`. The flags are review indicators with legitimate explanations and never findings of misconduct. |

### 5.3 What was not done

No access was claimed or obtained to any vendor's source code, private corpus, indexes, settings or APIs.
No patent clearance or freedom-to-operate analysis was done. US 6,757,675 and CA2810041C are recorded for
legal review (PRIVACY.md §6).

## 6. Phase 3 research: AI-writing detection data and method (2026-12-10)

### 6.1 Access and verification

| Item | Result |
|------|--------|
| Hugging Face datasets HC3, MAGE, greek_legal_code, GPT-4-Self-Instruct-Greek, EU-Instruct-Following-Synthetic, wikimedia/wikipedia (el) | **Read (verified).** Dataset cards and files were downloaded at pinned revisions; sha256 of every file is in `ml/datasets/manifests/`. Licences are quoted from the cards; the permitted-use assessment in each manifest is ours and is **not legal advice**. |
| MAGE label encoding | **Verified** by reading rows: `label = 1` is **human**, `label = 0` is machine (contrary to a common convention). `sources.py` asserts consistency with the `src` field. |
| HC3 tokenisation artefacts | **Verified**: many HC3 human answers carry detokenisation artefacts (e.g. `it 's`) that would let a model learn the corpus instead of the writing. Canonicalisation (`aifeat-1`) removes spacing before punctuation and apostrophes. |
| RAID dataset | **Not used.** ~11.7 GB; not downloaded in this environment. |
| A public Greek dataset pairing human and machine-generated texts for the same prompts/genre | **Not found** (Hugging Face search, 2026-12-10). This is the reason Greek has no validated model (docs/AI_DETECTION_EVALUATION.md). |
| A public dataset of machine-translated vs original text suitable for this task | **Not found**; translated text is not evaluated. |
| Commercial detectors' (incl. Turnitin) models, thresholds, data | **Unknown proprietary detail.** Not accessed, not requested and not reproduced. No vendor's private code, data, model or API was used. |

### 6.2 Claims used in Phase 3

| Claim | Label | Use |
|-------|-------|-----|
| Window-based analysis of long-form prose with document-level aggregation | **Independent design** (the Phase 1 assumption about vendors remains unverified) | `win-1` windows, `document_indication`. |
| Linear models on character/word n-grams are a reasonable, transparent baseline for machine-generated-text detection | Background knowledge (unverified assumption for this specific configuration); its actual performance here is **measured** in docs/AI_DETECTION_EVALUATION.md | `aidetect-linear-1`. |
| Platt scaling yields calibrated probabilities on data like the calibration split | **Verified on held-out data** only to the extent reported (ECE, reliability table); not established for other domains | Calibrated window probabilities. |
| Detectors produce more false positives on non-native, formulaic and edited human writing | Background knowledge from the literature; **not verified** for this model (no such labelled data available) | Listed as a limitation on every result. |
