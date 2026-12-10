# User guide (teachers)

The detailed walkthrough of every screen is in docs/TEACHER_WORKFLOW.md. This guide explains **what the
results mean and what they do not mean**. The interface is available in Greek and English (Settings);
the language never changes any result.

## 1. What the system can and cannot do (this build)

| Analysis | Status | What you see |
|---|---|---|
| Similarity with sources indexed in **your installation** | Available | Percentage of words that match, the sources, and highlighted passages |
| Internet, publisher or commercial databases | **Not available** | "Internet search not configured" — the system never searched them |
| Translated plagiarism (Greek ↔ English) | **Not available** | "Unavailable", never a number |
| AI-writing detection (Greek and English) | **Not available** — no model passed validation | "Model unavailable", never a number |
| Integrity observations (hidden characters, substituted letters, white text in DOCX) | Experimental | A list of observations, each with innocent explanations |

A missing number always means "not analysed", never "0 %".

## 2. Submitting documents

PDF, DOCX, TXT, RTF or pasted text, up to 100 MB. Scanned pages need OCR; if OCR is not installed the report
says which pages were not read. Passwords, macros and embedded scripts are never executed.

## 3. Reading the similarity figure

* The figure is the share of the document's words found in indexed sources, counted once even if several
  sources contain them. It is **not** a plagiarism verdict: quotations, references, common phrases and the
  assignment's own template can all match.
* Two figures are shown: before and after exclusions (quotes, bibliography, small matches, excluded sources).
  Exclusions are reversible and every change is saved as a numbered revision.
* Very small and very large shares are shown as "<0.1 %" and ">99.9 %" so that a real match is never shown
  as 0 % and a partial match is never shown as 100 %.
* Greek: accents, uppercase, final sigma and decomposed characters are normalised for matching, but the
  highlight is always on your original characters. A side effect: words that differ only by accent (for
  example πότε / ποτέ) are treated as the same word for matching.
* Coverage: the report lists exactly which repositories were searched. A low figure means "little overlap
  with these sources", not "original work".

## 4. AI-writing results

In this build every AI-writing request returns **model unavailable**: the English model failed its
pre-registered false-positive test on unfamiliar genres (7.26 % > 5 %) and there is no suitable Greek data
(docs/MODEL_CARD.md). If a validated model is installed in the future, its results will be passages that
deserve a conversation, never evidence on their own.

## 5. Integrity observations

Hidden characters or Latin letters inside Greek words often come from copying from PDFs, keyboard layouts or
templates. Read each observation with the student.

## 6. Human oversight: the student's side

1. Never decide from a figure alone. Open the passages and sources.
2. Ask the student. Record what they say as a **Student explanation** entry in the Teacher review tab (linked to
   the passage if useful), and any **Clarification request** you made.
3. Record your conclusion in the review status. The review is private to you; the system takes no action,
   assigns no grade and ranks no students.
4. If you exclude a source or match after the conversation, the revision history keeps both versions.

## 7. Exports

PDF (with Greek fonts), CSV and JSON contain the stored results only; they match the screen exactly (tested in
the acceptance run). Include review notes only when you choose to.

## 8. Deleting

Deleting a document removes the file, the extracted text, every analysis and your notes immediately. Copies in
the institution's backups expire with the backup retention period.
