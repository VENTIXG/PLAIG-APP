# Privacy foundation

AcademicGuard processes student work, which is personal data and may contain special-category
data. Phase 1 implements privacy-protective **defaults**. These defaults do not by themselves make
any deployment compliant with the GDPR, the EU AI Act or national law. **No compliance claim is
made.** Each deploying institution must carry out its own assessment (see §6).

## 1. Data inventory (Phase 1)

| Data | Where | Purpose | Notes |
|------|-------|---------|-------|
| Staff accounts: email, display name, Argon2id hash | `users` | Authentication | No public sign-up |
| Sessions: token hash, IP HMAC, user agent | `auth_sessions` | Authentication, revocation | Expire after 12 h maximum |
| Login attempts: email HMAC, IP HMAC | `login_attempts` | Brute-force protection | No plaintext email or IP |
| Students: random pseudonym, optional HMAC of an institutional ID | `students` | Linking submissions | **No student names or emails are stored** |
| Original documents | Storage (`originals/…`) | Evidence, reprocessing, download | Read-only, opaque keys |
| Extracted text, blocks, sentences, qualifying segments | `document_*`, `qualifying_*` | Display and future analysis | Deleted with the document |
| Audit events | `audit_events` | Accountability | Content-free by construction |

## 2. Defaults implemented

* **No document text in logs.** Access logs exclude bodies; parser loggers are restricted; audit
  details reject content keys. Verified by an automated test and by scanning the Compose logs (§5).
* **No external transmission.** Documents are processed locally. There are no third-party APIs,
  telemetry or CDNs (the web app has `NEXT_TELEMETRY_DISABLED=1` in Docker). The capability
  `EXTERNAL_TRANSMISSION_DISABLED` is reported, and `AG_EXTERNAL_TRANSMISSION_ENABLED` defaults to
  false. No Phase 1 code path transmits documents even if it is set; the flag exists so later phases
  must opt in explicitly.
* **Pseudonymous students.** Teachers manage students by pseudonym. Institutional identifiers can be
  matched only via HMAC with the server secret.
* **Data minimisation in auth.** IPs and emails used for rate limiting are stored as keyed hashes.
* **Access control.** Text and originals are visible only within the institution and classroom
  scope (SECURITY.md §2). Viewing extracted text and downloading originals are audited.
* **Complete deletion.** Deleting a document removes the original file, every derived row
  (text, blocks, sentences, assessments, segments, jobs, stages, runs) and the submission link. A
  failed file deletion is retried from an outbox until it succeeds. Tested.
* **Retention.** `retention_policies` per institution plus per-document `retention_until`. Applied
  hourly by Celery beat or via `academicguard apply-retention`. Deletions by retention are audited
  with `reason=retention_policy`. Tested. There is no default retention period
  (`AG_DEFAULT_RETENTION_DAYS` unset): the institution must decide.
* **Duplicate detection is scoped** to the uploader's own documents or the same assignment, so it
  cannot reveal that someone else submitted identical text.

## 3. What Phase 1 does not do

* No AI-writing judgement, similarity score or integrity flag is produced (see FEATURE_PARITY.md).
* No automated decision-making about students. Any future indication must be presented as decision
  support for a teacher's review, not as a verdict.

### Phase 3 (AI-writing)

* AI-writing analysis runs locally; no text leaves the installation. Results, windows and job details are
  stored per document version and deleted with the document (cascade). Audit events and job stages hold
  counts and codes only.
* Results are decision support for human review, never automated decisions; every result carries its
  limitations. No model is currently validated, so no AI-writing indication is produced.
* Before any model is enabled, item 3 of §6 (EU AI Act classification) and the risk to non-native and
  formulaic writers must be assessed by the institution.

## 4. Gaps to address before production use

| Gap | Notes |
|-----|-------|
| Data-subject requests (access, export, rectification) | No export endpoint yet. Deletion exists per document, not per student. A per-student erasure must find all of a student's submissions (the schema supports it). |
| Backups | Deleted data persists in backups until they expire. Phase 5 adds backup/restore scripts and a documented procedure to re-apply deletions after a restore (BACKUP_RESTORE.md §4); backup retention must still be aligned with policy. |
| Audit log retention | Audit events are kept indefinitely. A policy is needed. |
| Encryption at rest | Relies on disk/volume encryption of the host; not implemented in the application. |
| Transparency information | Notices to students and staff about processing are the institution's responsibility. |
| Staff account deletion | Deactivation is supported; hard deletion is not exposed (references are `SET NULL`). |

## 5. Verification performed

* `tests/integration/test_documents_api.py::test_document_text_not_written_to_logs`: captures all
  log records during processing and asserts that the document text is absent.
* Docker Compose end-to-end run (2026-12-07): uploaded a Greek/English PDF and pasted Greek text,
  then searched all 196 container log lines for phrases from both documents: **0 matches**.
* `test_document_deletion_removes_everything` and
  `test_retention_policy_deletes_expired_documents_only`.

## 6. Areas requiring legal review

The following require review by a qualified legal or data-protection professional for each
deployment. This list is not exhaustive and is not legal advice:

1. Lawful basis for processing student submissions and for any future automated analysis (GDPR Art. 6, and Art. 9 if special-category data appears in essays).
2. Whether a DPIA is required (likely, given systematic evaluation of students).
3. Classification of a future AI-writing detector under the EU AI Act. AI systems used to evaluate learning outcomes or to detect prohibited behaviour during tests appear in the high-risk categories of Annex III (education). Obligations (risk management, data governance, human oversight, accuracy, logging, transparency) must be assessed **before** any detector is enabled.
4. Restrictions on automated decision-making (GDPR Art. 22) and the human-review process.
5. Controller/processor roles between the institution and any operator of the service, and the data-processing agreement.
6. Retention periods for submissions, extracted text, audit logs and backups.
7. International transfers if any hosting or later component is outside the EEA.
8. Copyright and licensing of student works and of any future source repository used for similarity matching.
9. Licences of third-party components in distributed builds (see DEPENDENCIES.md, e.g. psycopg LGPL-3.0).

## 9. Phase 5 review

Verified in Phase 5 (tests named are in the recorded full run, TEST_RESULTS.md):

* **Tenant isolation** — automated sweep of all 68 object operations by users of another institution and by a
  same-institution teacher without access: no data, no marker text, nothing changed
  (`test_tenant_isolation_sweep.py`).
* **Deletion** — the acceptance test (step 24) deletes a submission on the real Docker stack; afterwards the
  document, its report and its export return 404 and it no longer appears in listings, while the
  repository source made from another file stays (docs/test-results/phase5-acceptance.json).
* **Backups** — contain student documents but **no secret values**; deletions are **not** applied to backups
  already taken (BACKUP_RESTORE.md §4). Do not promise instant erasure from backups; state the backup
  retention period in the privacy notice.
* **Operational data** — `/system/operations` and logs contain counts, codes, durations and identifiers only;
  no document text. No external monitoring, analytics or telemetry is added by default; the institutional
  profile only exposes local endpoints for the operator's own monitoring.
* **Training** — student documents are never used to train or evaluate models; the ML pipeline reads only the
  public datasets listed in DATASET_CARD.md.
* **Human oversight** — no automatic penalty, grade, ranking or "risk score" per student exists anywhere in the
  API or UI. The teacher review records the teacher's reasoning and the student's explanation
  (`student_explanation` entries); the system takes no action on them.
* **AI-writing** — remains unavailable (no validated model), so the Annex III question in §6 item 3 does not
  arise for this build; it must be answered before any model is enabled.

Still open (unchanged): per-student data-subject export, audit-log retention policy, application-level
encryption at rest, staff hard deletion.

## 7. Phase 2 additions (similarity)

| Data | Where | Purpose | Notes |
|------|-------|---------|-------|
| Comparison sources (files, text, metadata) | `sources`, `source_versions`, `documents` with `purpose='source'` | Matching | Metadata only as supplied or reported, with provenance |
| Fingerprints, MinHash, LSH bands, search vectors | `source_fingerprints`, `source_minhash`, `source_lsh_bands`, `source_versions.search_vector` | Candidate retrieval | Derived from text. The search vector contains normalized words, so treat it as text-equivalent |
| Similarity runs, matches, report revisions | `similarity_*` | Evidence for teacher review | Offsets plus attribution; source passages redacted where required |
| Citation annotations, integrity inspections/flags | `citation_annotations`, `integrity_*` | Report context | Integrity evidence holds code points and offsets, not excerpts |

**Defaults**

* **Submissions are not indexed automatically.** A submission is added to a `previous_submissions` repository
  only by an explicit request from someone who can manage that repository. The request must include an
  `authorization_basis` text, which is stored in the audit record. Whether that basis is lawful (consent,
  institutional policy, contract) is for the institution to decide; see §6, item 8. Indexed submissions
  carry no student name. Their passages are `match_only` by default, so other teachers see that a match
  exists but not the other student's text unless granted `view`.
* **No external transmission.** Matching runs entirely against local indexes.
  * No document text is sent to search engines, translation services or embedding APIs. Internet search is
    not implemented. Translated and semantic matching are unavailable rather than delegated to an external
    service.
  * Academic metadata providers (disabled by default) receive only the operator's typed query, never
    document text.
  * URL ingestion (disabled by default) fetches public pages and sends nothing but the request.
* **Deletion propagates.** Deleting a document deletes its runs, matches, revisions, citation annotations,
  integrity inspections and any source created from it, including that source's fingerprints, MinHash and
  LSH rows. Other runs that relied on it are marked stale (`evidence_deleted`). Deleting a source or a
  repository deletes the stored files (via the outbox) and every derived index row. Repository
  `retention_days` is applied by `academicguard apply-retention` and the scheduled task. Tested in
  `tests/integration/test_similarity.py` (three deletion tests).
* **No text in logs.** The similarity and indexing services write no log lines of their own; the job framework logs job ids, error class names and error codes only. Error codes are stable
  identifiers. Audit details for similarity actions contain ids, counts, filters and the authorization basis
  text, never document or source text.

**Additional items needing legal review**

* Lawful basis and transparency for keeping student submissions as comparison sources, and for how long.
* Whether `match_only` is sufficient protection when another student's submission matches.
* Copyright and licence status of every ingested source (SOURCE_PROVIDERS.md §6).
* Patents: US 6,757,675 (winnowing applied to web comparison) and CA2810041C (glyph-aware highlighting)
  (RESEARCH.md §5).

## 8. Phase 4 additions (reporting and interface)

* **Teacher reviews** (`teacher_reviews`, `teacher_review_entries`) hold the reviewing teacher's own
  notes. They are readable only by their author: the review endpoints always return the caller's own
  review, so other teachers and administrators (institution and platform) never receive another
  user's notes. Note text is never written to logs or audit details; the audit log records only
  that an entry was added or deleted. Reviews and entries are deleted with the document (CASCADE).
* **Preferences** (`user_preferences`) store theme, default analyses, default repositories and the
  user's default retention for new uploads; they are deleted with the user.
* **Exports** are generated on request and not stored on the server. Each export is audited with its
  format and whether review notes were included. Exports contain only passages the requester may see;
  notes are included only when the requester asks for their own. Files leave the system once
  downloaded: institutions should cover exported reports in their own handling rules (legal review, §6).
* **Low-range AI suppression** (`AG_AI_REPORT_SUPPRESS_BELOW_PERCENT`) reduces exposure of uncertain
  AI-writing figures to teachers; it is an application policy and does not change the stored result.
* **Interface**: no third-party scripts, fonts or analytics are loaded; the font is self-hosted. The
  browser keeps only the theme in `localStorage`; the session cookie is HttpOnly and the CSRF cookie is
  first-party. Membership suspension now signs the member out immediately.
* The overview shows counts only; there are no student risk profiles, rankings or cross-document
  scores anywhere in the interface or API.

## 10. Version 0.9.0 additions (production-readiness audit)

* **Password-reset links** (`password_reset_tokens`): each row holds the user and issuer ids, a SHA-256 hash
  of the token (never the token itself), the expiry and the time of use. Rows are deleted with the user
  (`ON DELETE CASCADE`); a newer link deletes the user's unused older ones. No e-mail is sent: the link
  leaves the system only through the administrator who copies it. The token is carried in the URL fragment,
  which browsers do not send to the server or in `Referer` headers, and the page removes it from the
  address bar on arrival.
* **Installable web app**: the service worker stores only the build's static files, the icons and the
  offline page. It never handles `/api/` requests and never stores pages, documents, reports or results, so
  nothing personal is available on a device after sign-out or for offline reading. `localStorage` holds the
  language and theme choice only. Tested by `apps/web/tests/pwa.test.ts` and `apps/web/e2e/11-pwa.spec.ts`.
* **Client addresses**: the API now records the real client address (as a keyed hash) instead of the web
  container's address (audit finding B2), which makes the sign-in protection work per person. The stored
  value is still an HMAC, never the address itself.
* **Settings reach the containers**: retention (`AG_DEFAULT_RETENTION_DAYS` and related settings) and
  provider settings in `.env` were silently ignored by Docker deployments before this version (finding
  B9). Review `.env` after upgrading: the values written there now apply.
* No new outbound connection, telemetry or third-party script was added. The CI and release workflows run on
  GitHub with synthetic test data only.
