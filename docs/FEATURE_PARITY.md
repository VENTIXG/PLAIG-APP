# Feature status and parity

The target capabilities come from the project mission, which is inspired by publicly described
capabilities of commercial academic-integrity tools. AcademicGuard is an **independent**
implementation: it does not reuse proprietary material, and parity means comparable *user-facing
capability*, not identical internals or results. The reference documentation could not be accessed
during Phase 1 (RESEARCH.md §1), so the descriptions of reference behaviour are unverified.

Status legend: **Implemented**, meaning working and tested in this repository; **Foundation**,
meaning prerequisites exist but the feature itself does not; **Not implemented**, meaning the API
reports an explicit unavailable status where applicable. Planned phases follow the five-phase plan
(1 foundation · 2 similarity · 3 AI-writing · 4 reports and UI · 5 hardening and deployment). Phases
2–5 have not been specified in this repository, so the phase assignments are proposals.

| Capability | Phase 1 status | What exists now | API status when unavailable | Planned |
|------------|----------------|-----------------|-----------------------------|---------|
| AI-generated text detection | **Not implemented** | Qualifying-text policy (300–30,000 words, en/el), sentence spans and window-ready offsets, model registry with a validation gate | `AI_MODEL_UNAVAILABLE` | 3 |
| AI-paraphrased text detection | **Not implemented** | Same foundation as above | `AI_MODEL_UNAVAILABLE` | 3 |
| Plagiarism / similarity detection | **Not implemented** | Similarity normalization profiles with offset maps; bibliography-aware block typing; `source_repositories` table | `SIMILARITY_ENGINE_NOT_IMPLEMENTED` | 2 |
| Internet source matching | **Not implemented** | None (requires a crawl/search provider and, given privacy defaults, explicit opt-in to external transmission) | `SIMILARITY_ENGINE_NOT_IMPLEMENTED` | 2+ |
| Academic publication matching | **Not implemented** | `source_repositories` placeholder | `SIMILARITY_ENGINE_NOT_IMPLEMENTED` | 2+ |
| Cross-document comparison (within an institution) | **Foundation** | Exact-duplicate detection by SHA-256 within the uploader's scope (409 `DUPLICATE_DOCUMENT`) | – | 2 |
| Translated plagiarism detection | **Not implemented** | Per-block language identification and mixed-language detection | `TRANSLATED_MATCHING_NOT_IMPLEMENTED` | 2–3 |
| Citation and quotation recognition | **Foundation** | Bibliography sections and entries are detected (en/el headings); footnotes extracted; quotation marks preserved in layer B | – | 2 |
| Document integrity inspection | **Foundation** | Raw signals recorded during extraction: DOCX hidden/white text, tracked changes, macros; PDF missing/garbled text layers and image-only pages | `INTEGRITY_INSPECTION_NOT_IMPLEMENTED` | 4 |
| Greek and English language support | **Implemented** (text processing) | Tokenization, segmentation (Greek question mark, ano teleia, abbreviations), normalization incl. polytonic text, language ID with a separate Greeklish label, cp1253/ISO-8859-7 decoding, Greek RTF codepages, Greek OCR when Tesseract `ell` is present | – | – |
| PDF / DOCX / TXT / RTF / paste ingestion | **Implemented** | Content-based validation, sandboxed extraction, offsets preserved, originals retained | – | – |
| OCR of scanned pages | **Implemented (optional)** | Tesseract adapter; capability detected at runtime; pages without OCR are reported, never presented as analysed | `OCR_UNAVAILABLE` / `OCR_DISABLED` | – |
| Professional teacher dashboards | **Not implemented** | Minimal UI: login, document list, upload/paste with real progress, job status, text preview, deletion, capability status | – | 4 |
| Interactive document reports | **Not implemented** | Data needed for highlighting exists (blocks/sentences with offsets) | `REPORTING_NOT_IMPLEMENTED` (service) | 4 |
| Institutions, classrooms, assignments, pseudonymous students | **Implemented** (API) | CRUD subset via REST; UI not yet | – | 4 (UI) |
| Local deployment | **Implemented** | CPU-only install; Docker Compose (images built and stack run end to end in development, except the OCR layer) | – | – |
| Cloud deployment | **Foundation** | Stateless API/worker; storage abstraction ready for object storage | – | 5 |
| SSO / LMS integration | **Not implemented** | – | – | 5 |

## Honesty guarantees enforced by tests

* No endpoint returns a score, percentage or probability for an unavailable engine
  (`test_analyses_report_unavailable_engines_without_scores`).
* Capability codes reflect the runtime state, e.g. OCR is reported as unavailable when the binary is missing
  (`test_capabilities_are_truthful`).
* Scanned pages without OCR produce `PARTIAL` / `NO_EXTRACTABLE_TEXT` with a page-level
  `OCR_UNAVAILABLE` warning; a fully scanned document reports 0 words
  (`test_scanned_pdf_without_ocr_is_not_reported_as_analysed`).
* Job progress comes only from completed stages; a queued job shows 0 of 5
  (`test_queued_job_reports_real_state`).
