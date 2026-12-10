# Feature status and parity

The target capabilities come from the project mission, which is inspired by publicly described
capabilities of commercial academic-integrity tools. AcademicGuard is an **independent**
implementation: it does not reuse proprietary material, and parity means comparable *user-facing
capability*, not identical internals or results. The reference documentation could not be accessed
during Phase 1 (RESEARCH.md §1), so the descriptions of reference behaviour are unverified.

Status legend: **Implemented**, meaning working and tested in this repository; **Experimental**,
meaning working and tested but with documented accuracy limits that need wider evaluation;
**Foundation**, meaning prerequisites exist but the feature itself does not; **Unavailable**, meaning
the API reports an explicit unavailable status (never a number); **Blocked**, meaning it needs
something outside the repository (a model, a licence, network access, legal review). Planned phases
follow the five-phase plan (1 foundation · 2 similarity · 3 AI-writing · 4 reports and UI · 5
hardening and deployment).

| Capability | Final status (Phase 5) | What exists now | API status when unavailable | Planned |
|------------|----------------------|-----------------|-----------------------------|---------|
| AI-generated text detection | **Unavailable — no validated model** (Phase 3) | Complete engine (windows, calibrated linear model runtime, six result statuses, job, API, storage, UI panel), reproducible data/training/evaluation pipeline and a registry gate. The English model trained in Phase 3 failed one pre-registered criterion (OOD human FPR 7.26 % > 5 %); Greek has insufficient public data (AI_DETECTION_EVALUATION.md) | `AI_MODEL_UNAVAILABLE`; per document `model_unavailable` / `insufficient_data` | new model version with new data |
| AI-paraphrased text detection | **Unavailable** | Measured only as an evaluation category (24.7 % of model-paraphrased AI windows flagged by the non-validated English model); no dedicated model | `AI_MODEL_UNAVAILABLE` | later |
| AI-assisted (edited) writing, generator attribution | **Unavailable** | Not modelled; no labelled data | – | later |
| Plagiarism / similarity detection against **indexed** sources | **Implemented** | Repositories, sandboxed source ingestion, rolling-hash + robust winnowing index, verified exact matching with maximal extension, Smith–Waterman approximate matching, MinHash/LSH candidates, union scoring, attribution with alternates, reversible filters, report revisions (SIMILARITY_ENGINE.md) | – | – |
| Coverage beyond the installation's own repositories | **Unavailable** | Coverage is exactly the indexed sources listed in each run; no global corpus | each run's `coverage` record | – |
| Internet source matching | **Unavailable / blocked** | Provider interface and status only; no search adapter (needs a licensed provider, credentials, legal review and opt-in external transmission); SSRF-safe single-URL ingestion exists but is disabled by default | `INTERNET_SEARCH_NOT_CONFIGURED`, `URL_INGESTION_DISABLED` | later, after review |
| Academic publication metadata | **Experimental** (opt-in) | OpenAlex and Crossref metadata adapters → metadata-only sources (never matched); validated live in Phase 5 (English and Greek queries). CORE, Europe PMC, arXiv, DOAJ, Greek repositories: not implemented (hosts unreachable from the development environment) | `ACADEMIC_PROVIDER_DISABLED`, `…_NOT_IMPLEMENTED` | – |
| Academic publication **full-text** matching | **Foundation** | Only for open-access full texts an operator uploads into a repository; no subscription content | – | – |
| Cross-document comparison (submission↔submission, within class, cross-class, previous drafts, batch) | **Implemented** | Scoped comparisons; previous drafts labelled and excludable; self-comparison impossible | – | – |
| Previous-submission repository | **Implemented** | Explicit indexing only, with a recorded authorization basis; passages hidden by default (`match_only`) | – | – |
| Full-text source search (Greek/English, keyword/phrase) | **Implemented** | PostgreSQL tsvector + `ts_rank_cd` (not BM25), permission-filtered, snippet redaction | – | – |
| Translated plagiarism detection (el↔en) | **Unavailable** | Stage recorded as unavailable; no local translation/embedding model; no external translation by default | `TRANSLATED_MATCHING_UNAVAILABLE` | 3+ (model needed) |
| Semantic (paraphrase) candidate retrieval | **Unavailable** | `source_embeddings` table ready (REAL[]; pgvector not installable for the app role here) | `SEMANTIC_MODEL_UNAVAILABLE` | 3+ (model needed) |
| Citation and quotation recognition | **Experimental** | Rule-based recognizers (APA/Harvard author–date, narrative, MLA, IEEE/Vancouver numeric, notes, DOI; Greek variants), quotation scanner (straight, curly, guillemets, „low-9“, block, nested), bibliography headings en/el; groups 1–5 with uncertainty (CITATION_RECOGNITION.md) | – | – |
| Document integrity inspection | **Experimental** | Zero-width/bidi/format characters, unusual whitespace, replacement characters, UTS #39 confusables, mixed-script words, DOCX hidden/white/tiny text with rendering evidence; PDF rendering comparison not implemented | per-check `coverage` | 4 (PDF) |
| Greek and English language support | **Implemented** | As Phase 1, plus accent-folded similarity tokens and Greek/English text-search configurations | – | – |
| PDF / DOCX / TXT / RTF / paste ingestion | **Implemented** | Also used for source files | – | – |
| OCR of scanned pages | **Implemented (optional)** | Tesseract adapter | `OCR_UNAVAILABLE` / `OCR_DISABLED` | – |
| Teacher dashboard (overview) | **Implemented** (Phase 4) | Counts of stored records in the caller's scope with date/classroom filters, recent documents, capability indicators; no scores, rankings or risk figures (FRONTEND.md) | – | – |
| Interactive report with document viewer | **Implemented** (Phase 4) | Viewer on stored layer-B text with exact highlights, search, page/paragraph navigation; tabs for AI writing, similarity, translated, integrity, coverage, model, review; side-by-side comparison; server-side exclusion revisions with history/restore/reset (REPORTING.md). No pixel-accurate PDF rendering | – | 5 (PDF rendering) |
| New-analysis wizard and batch upload | **Implemented** (Phase 4) | Five steps; unavailable analyses disabled with the server's reason; batch with duplicate detection, cancel/retry, filters, CSV export, partial failures | – | – |
| Teacher review notes | **Implemented** (Phase 4) | Private per-teacher review status and notes linked to passages; no automatic discipline | – | – |
| Report export (PDF with Greek fonts, CSV, JSON, bulk) | **Implemented** (Phase 4) | Server-generated from stored results; passages follow permissions | – | – |
| English / Greek interface | **Implemented** (Phase 4) | Full parity enforced by tests; language never changes results | – | – |
| Accessibility | **Practices implemented, not certified** | WCAG 2.2 AA practices (ACCESSIBILITY.md); manual keyboard walk-through and contrast checks (Phase 4); no automated accessibility scanner, no formal audit | – | – |
| Institutions, classrooms, assignments, pseudonymous students | **Implemented** (API and UI) | Classroom, assignment, student, repository and administration pages (Phase 4) | – | – |
| Local deployment | **Implemented** | CPU-only; Docker Compose (clean install re-verified in Phase 5) | – | – |
| Institutional deployment | **Implemented** (Phase 5) | Docker Compose + Caddy TLS overlay, restart policies, log rotation, backup/restore scripts with a tested restore, `/ready` and an operations panel; no Kubernetes or paid service needed | – | – |
| SSO / LMS integration | **Not implemented** | – | – | – |

AcademicGuard does not reproduce any vendor's proprietary matching implementation, internal
settings or databases; similarity percentages are not comparable with other products' numbers.

## Parity with commercial tools: functional similarity vs demonstrated equivalence

Commercial academic-integrity products (Turnitin is the best-known example) combine three things: software
features, **proprietary content databases** (web crawls, publisher agreements, a global archive of prior
student papers) and **proprietary AI-writing models**. AcademicGuard can reproduce only the first.

| Aspect | AcademicGuard | Claim level |
|---|---|---|
| Workflow features (upload, reports with highlighted sources, exclusions, exports, teacher review, Greek/English UI) | Implemented and tested | **Functional similarity**: comparable user-facing capability, independently designed |
| Matching against the installation's own repositories | Implemented, evaluated on constructed and independent hand-built cases | Functional similarity; **no demonstrated equivalence** — no side-by-side comparison with any commercial product was possible or performed |
| Commercial content databases (internet index, publisher content, global student-paper archive) | **Unavailable** — not accessible, not imitated | – |
| Commercial AI-writing models and their reported accuracy | **Unavailable** — no access to private models, data or APIs; our own models did not pass validation | – |
| Similarity percentages | Defined in SCORING_POLICY.md | **Not comparable** with any other product's numbers |

No statement in this repository claims equivalence with, endorsement by, or access to the internals of any
vendor (RESEARCH.md records what was and was not accessible).

## Honesty guarantees enforced by tests

* No endpoint returns a score, percentage or probability for an unavailable engine
  (`test_analyses_report_unavailable_engines_without_scores`).
* A similarity run with nothing to compare against is `NOT_ELIGIBLE` (never 0%); zero eligible words
  give `NO_ELIGIBLE_WORDS` with null percentages (`test_similarity_policy.py`).
* Metadata-only sources are never searched or matched
  (`test_metadata_only_imports_are_never_matched_and_provider_failures_are_reported`).
* No evidence crosses institutions or repository scopes (`test_no_cross_institution_leakage_and_idor`).
* Capability codes reflect the runtime state, e.g. OCR is reported as unavailable when the binary is missing
  (`test_capabilities_are_truthful`).
* Scanned pages without OCR produce `PARTIAL` / `NO_EXTRACTABLE_TEXT` with a page-level
  `OCR_UNAVAILABLE` warning; a fully scanned document reports 0 words
  (`test_scanned_pdf_without_ocr_is_not_reported_as_analysed`).
* The interface never shows a percentage for an unavailable AI result or for translated similarity
  (E2E `04-ai-writing.spec.ts`, unit `aiHeadline.test.ts`); exclusion changes are recalculated on the
  server and recorded as revisions (E2E `03-similarity.spec.ts`).
* Job progress comes only from completed stages; a queued job shows 0 of 5
  (`test_queued_job_reports_real_state`).
* Phase 5: a model is validated only from measured values that pass the gates, never from a report's pass
  flags; TEST FIXTURE models cannot run in production (`test_model_release_policy.py`). Rounding never shows
  a real match as 0 % or a partial match as 100 % (`test_rounding_never_hides_a_match_or_overstates_coverage`,
  `format.test.ts`).
