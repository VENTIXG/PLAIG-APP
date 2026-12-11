# Known limitations (version 0.9.0)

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

12. OCR quality depends on Tesseract. OCR inside the production backend image is checked by the CI job
    *Docker* on every push: a scanned page with Greek and English lines must be read (docs/FINAL_PROJECT_STATUS.md
    §8). An image built with `INSTALL_OCR=false` has no OCR; scanned pages then get the warning `OCR_UNAVAILABLE`.
13. No pixel-accurate PDF rendering in the viewer: highlights are on extracted text.
14. Limits: 100 MiB per file, 800 pages, extraction 300 CPU-s / 600 s wall / 2 GB memory (configurable).

## Platform

15. No SSO, MFA or LMS integration.
16. The CSP permits inline scripts (Next.js bootstrap); see SECURITY.md §7.3.
17. The extraction sandbox uses resource limits and a separate process, not namespaces/seccomp.
18. MinHash signatures are computed in pure Python (~0.85 s of the 3.3 s total for a 30,000-word document);
    acceptable at measured scales, a candidate for a native implementation.
19. Accessibility follows WCAG 2.2 AA practices and every page passes the automated axe-core rules (since
    0.9.0); there has been no test with screen readers or with users with disabilities, and no formal audit
    or certification.
20. No compliance claim of any kind (GDPR, EU AI Act); see PRIVACY.md §6 for the legal review list.
21. Deletion does not reach backups already taken (BACKUP_RESTORE.md §4).
22. The repository has no licence chosen yet.
23. Browsers and devices: the automated tests run in Chromium only (desktop, and phone and tablet viewports by
    emulation). Firefox, Safari/WebKit, Edge and real phones and tablets were not tested
    (CROSS_PLATFORM_INSTALLATION.md §C).
24. Installable web app: installation needs HTTPS with a trusted certificate; Firefox on the desktop may not
    offer it; on iPhone and iPad the installed app has its own sign-in. Nothing works offline except the
    offline page, by design (analyses need the server).
25. Password recovery uses links created by administrators; no e-mail is sent and there is no self-service.
26. Published container images are linux/amd64 only. The only native package is the Windows app
    (WINDOWS_APP.md); there are no macOS, Linux desktop or mobile packages.
27. The release workflow runs for the first time when the owner pushes the first version tag
    (GITHUB_RELEASE_GUIDE.md).

## Windows app (WINDOWS_APP.md)

28. The installer is **not code-signed**: Windows SmartScreen warns before it runs, and the auto-updater does
    not verify a publisher signature (it checks the SHA-512 in `latest.yml` of the same release).
29. The download link `releases/latest/download/AcademicGuard-Setup.exe` and the auto-updater only see a
    published release marked *Latest*; drafts and pre-releases (every 0.x release by default) are invisible
    to them until the owner publishes one as *Latest*.
30. One-PC mode serves **only this PC** (127.0.0.1). Other teachers need the server installation. It processes
    one document at a time (Celery `--pool solo`), and the per-user API rate limits are off (they need Redis).
    On Windows, Celery's soft and hard task time limits do not apply. The extraction sandbox's own limits
    (memory, CPU time, wall time) do.
31. The Windows extraction sandbox uses Job Objects (per-process memory, CPU time, kill-on-close) and has no
    limit on output file size like Linux's `RLIMIT_FSIZE`. The extracted text is bounded by `AG_MAX_TEXT_CHARS`
    instead.
32. Backups from the menu cover the database (`pg_dump`). The uploaded files in `data\storage` must be copied
    separately, and restoring a dump is a manual step (WINDOWS_APP.md §3).
33. If the only administrator of a one-PC installation forgets the password, the app has no recovery screen.
    A second administrator account is the safeguard.
34. Fixed local ports 47330 (web) and 47331 (API): the app does not start if another program uses them.
35. The remote ("institution server") mode is tested by unit tests and by the refusal of a non-AcademicGuard
    address in the end-to-end test. Opening a real remote server from the app has no automated test.
36. The Windows app bundles **PostgreSQL 17** (the build refuses any other major version: `--pg-major 17`). A data
    folder opens only with the major version that created it, so the app refuses to start rather than touch it if
    the versions differ. Moving to a later major version will need an upgrade step (`pg_upgrade` or a restore
    from a backup), which is not implemented.
