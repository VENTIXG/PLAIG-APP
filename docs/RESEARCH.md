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
