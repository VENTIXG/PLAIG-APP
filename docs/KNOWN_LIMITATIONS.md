# Known limitations (final, Phase 5)

Grouped by area. Each is either measured, tested or a design boundary; none is hidden by a placeholder value.

## Detection capabilities

1. **No AI-writing detection.** No model is validated: English failed the out-of-distribution false-positive
   criterion (7.26 % > 5 %), Greek has no suitable public data. The engine returns `model_unavailable`.
2. **No translated (el↔en) or semantic/paraphrase matching.** No local model; reported as unavailable.
3. **No internet, publisher or commercial-corpus search.** Coverage is exactly the repositories indexed in the
   installation. The private databases, crawls and models of commercial products are not available and are
   not imitated.
4. **Academic providers**: OpenAlex and Crossref return **metadata only** (never matched). Their adapters were
   validated live in Phase 5 with English and Greek queries (docs/test-results/phase5-providers-live.txt), which
   found and fixed an HTML-entity bug in titles. They are off by default and their usefulness for Greek
   coursework is limited to bibliographic lookup. CORE, Europe PMC, arXiv, DOAJ and Greek repositories are
   not implemented (hosts blocked from the development environment, re-checked in Phase 5).
5. **Integrity inspection** covers characters and DOCX rendering properties; PDF rendering comparison (e.g.
   white text in PDFs) is not implemented.

## Accuracy boundaries (similarity)

6. Accent folding for matching makes Greek words that differ only by accent identical (πότε / ποτέ, νόμος /
   νομός). This can merge a small number of different words into a match; the highlight still shows the
   original characters.
7. Matches shorter than the reporting minimum (default 8 words) are not reported; deliberately split copying
   below that length is missed.
8. Heavy paraphrase is out of scope for verbatim/approximate matching; the approximate stage tolerates small
   edits only (measured in docs/SIMILARITY_EVALUATION.md).
9. Citation and quotation recognition is rule-based (experimental): unusual citation styles may be missed, and
   a "cited" classification is not proof of correct attribution.
10. Candidate caps (200 candidates, hashes in > 100 source versions skipped, 500 comparison documents) bound
    the work for very large repositories; the report's coverage statistics show when a cap applied.
11. Independent validation in Phase 5 used hand-built passages (tests/fixtures/independent_corpus.py), not a
    public plagiarism benchmark corpus; "different versions of the same source" was not validated separately.

## Documents

12. OCR quality depends on Tesseract; the Docker image could not be built with OCR in the development sandbox
    (apt mirror blocked), so OCR in the container image is untested there (native OCR is tested).
13. No pixel-accurate PDF rendering in the viewer: highlights are on extracted text.
14. Limits: 100 MB per file, 800 pages, extraction 300 CPU-s / 600 s wall / 2 GB memory (configurable).

## Platform

15. No SSO, MFA or LMS integration.
16. The CSP permits inline scripts (Next.js bootstrap); see SECURITY.md §7.3.
17. The extraction sandbox uses resource limits and a separate process, not namespaces/seccomp.
18. MinHash signatures are computed in pure Python (~0.85 s of the 3.3 s total for a 30,000-word document);
    acceptable at measured scales, a candidate for a native implementation.
19. Accessibility follows WCAG 2.2 AA practices; there is no automated accessibility scanner and no formal audit or certification.
20. No compliance claim of any kind (GDPR, EU AI Act); see PRIVACY.md §6 for the legal review list.
21. Deletion does not reach backups already taken (BACKUP_RESTORE.md §4).
22. The repository has no licence chosen yet.
