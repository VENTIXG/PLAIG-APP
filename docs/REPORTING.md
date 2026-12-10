# Reporting (Phase 4)

How a document report is assembled, what each section shows, and how exports work. Everything on a
report is read from stored records; the frontend performs no scoring.

## 1. Report shell (`/documents/{id}`)

* **Header facts:** title, file name, submitted/processed time, detected language, words, pages,
  document ID, processing status and extraction warnings.
* **Document viewer** (left at ≥1280 px, above the tabs on smaller screens): the stored extracted
  text (layer B) of the latest version with highlights at the server's offsets. Search (≥2 characters,
  accent- and case-insensitive, Enter / Shift+Enter, live hit count), highlight toggles per kind with
  counts, previous/next highlight, jump to page (PDF page ranges) or paragraph (stored blocks), selection
  of a passage for a review note. Clicking a highlight opens the matching detail: a similarity match opens
  the comparison dialog, an AI window its passage details, an integrity mark its flag.
* **Tabs** (state in the URL fragment, e.g. `#similarity`): Overview, AI writing, Similarity,
  Translated similarity, Integrity, Analysis coverage, Model information, Teacher review. Each tab is an
  independent indication; the Overview repeats "Each section is an independent indication for human
  review. They are not combined into one score."
* **Actions:** re-run analyses (each run is a new result, earlier results stay), export, download the
  original file, delete the document (confirmation names everything that will be deleted).

## 2. AI writing tab

Data: `GET /documents/{id}/ai-writing` and `GET /ai-writing/results/{result_id}`.

* Without a figure (`model_unavailable`, `insufficient_data`, `unsupported_language`,
  `text_too_short`, `failed`, `cancelled`, `queued`, `running`): a headline for the status, the reason
  code, the backend's explanation and "No percentage is shown. An unavailable analysis is not a result
  of 0%."
* With a figure (`available`, `inconclusive`): flagged share of analysed words, qualifying words,
  analysed words, analysed share of qualifying text, passage categories (AI-consistent, inconclusive,
  not flagged, not analysed with reason), the list of passages, the model (name, version, languages,
  thresholds), evaluation context with a link to the model card, and the stored limitations.
  "AI-generated and then rewritten" is not a category of the installed engine and is stated as such.
* **Passage details** show position, word count, language, calibrated probability and category. The model
  gives no reasons; the dialog says so and invents none.
* **Low-range suppression** (`AG_AI_REPORT_SUPPRESS_BELOW_PERCENT`, default off): for a teacher, an
  `available` result whose flagged share is above 0 and below the threshold is returned by the API with
  `suppressed: true`, no share and no window probabilities; the tab shows "Below the reporting
  threshold". Institution admins see the full result. This is an application policy, not a scientific
  threshold.

As of Phase 4 no production model is validated (AI_DETECTION_EVALUATION.md), so a real installation
shows "No validated model available" for every document.

## 3. Similarity tab

Data: `GET /documents/{id}/similarity`, `GET /similarity/runs/{id}/matches?include_passages=true`,
`GET /similarity/runs/{id}/revisions`, `POST /similarity/runs/{id}/revisions`.

* **Figures** (percentages are stored by the backend, see SCORING_POLICY.md): similarity with
  exclusions (share of eligible words), similarity without exclusions (share of all words), matched words
  of eligible words, number of sources and counted matches. After a revision the line
  "Original: x → Current: y" shows both stored values.
* **Coverage:** eligible/total words, repositories searched (with type and indexed sources), documents
  compared, providers not searched, and the run's coverage statement.
* **Match groups 1–5** (not cited or quoted, missing quotation marks, missing citation, cited and
  quoted, cited but not quoted) with word counts and the note that groups describe presentation, not
  conclusions.
* **Sources:** rank, colour swatch matching the highlight, title or "Another submission", repository and
  type, matched words, share; expandable match list; Compare; Exclude/Include source. Excluded sources
  leave the filtered report and are listed separately with "Include source".
* **Comparison dialog:** the document passage with context and the source passage (or "The source
  passage is not available to you (repository permissions)"), type, author, method (exact/approximate),
  verification, words, group, quotation and citation status, position, safe external link (only
  `http(s)`, `rel="noopener noreferrer nofollow"`, external-site warning), alternate sources, previous/next
  match of the same source, exclude match/source, show in document, and the note that a matching source
  is not necessarily the original or the source used.
* **Exclusions panel:** bibliography, quoted, cited, template, teacher material, previous drafts,
  approximate matches, minimum match words, minimum source words and percentage, excluded repositories,
  sources and matches. **Every change is a new revision computed by the server** (`POST …/revisions`
  with the full filter set and a reason); the history lists all revisions with their reason, and any
  revision can be restored (a new revision with the old filters) or the report reset to revision 1's
  filters. The browser never recomputes a percentage.

## 4. Other tabs

* **Translated similarity:** the stored status (`TRANSLATED_MATCHING_UNAVAILABLE`) and the reason; no
  percentage.
* **Integrity:** one row per flag: code, severity, location, count, evidence rendered as text, legitimate
  explanations, number of the teacher's notes, show in document, add note. Run/re-run.
* **Analysis coverage:** the qualification result for AI writing (qualifying words and excluded blocks with
  reasons) and the similarity coverage record.
* **Model information:** the AI model used (from the registry) with a link to its card, engine versions
  of similarity and integrity ("rule-based, no trained model").
* **Teacher review:** see TEACHER_WORKFLOW.md §5.

## 5. Exports

`GET /documents/{id}/export?format=pdf|csv|json&include_review=bool&language=en|el` and
`POST /exports/documents {document_ids, format: csv|json}`.

* **JSON** — the complete structured bundle: document facts, similarity run with latest revision (figures,
  groups, sources, counted and excluded matches with offsets), AI result (status, summary, windows unless
  suppressed), integrity flags, coverage, optional review.
* **CSV** — one row per figure, match and flag (UTF-8 with BOM so spreadsheets read Greek correctly).
* **PDF** — generated by the backend with reportlab and embedded DejaVu fonts (Greek glyphs render);
  separate sections per analysis, no combined score. `language` changes only the labels.
* **Bulk** — one summary row per document (statuses and stored similarity percentages). Every ID must be
  accessible, otherwise the request is 404 as a whole.
* Source passages in every export follow the caller's passage permissions. Review notes appear only when
  the caller asks for their own notes. Each export is written to the audit log (format and whether notes
  were included; never content).
