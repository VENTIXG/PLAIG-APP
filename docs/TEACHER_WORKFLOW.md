# Teacher workflow (Phase 4)

A walk-through of the interface from a teacher's point of view. Results are indications for human
review; the system takes no action against a student, assigns no grade or sanction and keeps no student
risk profile.

## 1. Before the first analysis

1. An institution administrator creates the teacher's account (Users → Add user). There is no public
   registration. The teacher changes the initial password in Settings.
2. **Classrooms** → New classroom (name, optional code and term). Inside the classroom:
   * **Assignments** → New assignment (title, description, due date). Each assignment can store
     **default report exclusions** used as the starting filters of its new similarity reports.
   * **Students** → add a number of pseudonymous students, or import institutional identifiers (only a
     keyed hash of each identifier is stored). No names are stored.
3. **Source repositories** → New repository. Teachers can create repositories for themselves or for a
   classroom they own; institution-wide repositories need an institution admin. Add source files with
   optional metadata (title, author, URL, year, language, licence). Indexing runs on the server; the
   status column shows Waiting → Processing → Indexed (or the reason it could not be indexed).

## 2. New analysis (five steps)

1. **Document** — upload a PDF, DOCX, TXT or RTF file (type checked from content), paste text, or pick an
   already processed document.
2. **Analyses** — similarity, AI writing, file integrity, translated similarity. An analysis the
   installation cannot run is disabled with the server's reason (for example "no validated model").
   Defaults come from Settings → Analysis defaults.
3. **Scope** — classroom, assignment, pseudonymous student, repositories to search.
4. **Review** — what will happen: detected language (after processing), search coverage, exclusions,
   external providers (off), retention.
5. **Start** — real upload progress, then the server's processing stages, then the requested analyses.
   An identical document in the same scope is reported with "Open the existing document" or "Upload
   anyway". "Open report" appears when everything is requested.

**Batch analysis** does the same for many files: the queue marks the same file added twice, uploads one
file at a time, shows each file's state, lets the teacher cancel or retry a job, filter (all, in
progress, done, failed), and export CSV summaries of the selected files. A failed file never stops the
others.

## 3. Reading a report

Start with the **Overview** tab (statuses of each analysis), then:

* **Similarity** — compare the with/without-exclusions figures; open the sources from largest to
  smallest; use **Compare** to read the passage next to the source; check the match group (quoted? cited?).
  Exclude a source or a single match that is legitimate (for example the assignment's own template); every
  change is recalculated on the server and recorded as a revision that can be restored.
* **AI writing** — read the status first. Without a validated model, there is no figure. With a figure,
  read the passages and the model card's evaluation, especially the false-positive rates for the
  document's language. A flagged passage is a reason to talk to the student, not evidence.
* **Integrity** — observations such as hidden characters, substituted letters or white text, each with
  legitimate explanations (copy-paste from PDFs, language keyboards, templates).
* **Coverage** and **Model information** — what was and was not analysed, and with which engine versions.

## 4. Talking to the student

Use the report as the starting point of a conversation. The interface offers no "accuse" or "penalise"
action. Record the student's explanation in the review (below).

## 5. Teacher review

The **Teacher review** tab is private to the teacher who writes it (administrators cannot read it).

* Status: not reviewed → in review → reviewed / clarification requested / dismissed (reopen at any time).
* Entries: note, clarification request, student explanation, correction, context (up to 5,000
  characters), optionally linked to a passage selected in the viewer or to a match, window or flag.
* Export a PDF summary with the notes, or include the notes in any export.
* The footer states: "Reviews record your reasoning. The system takes no action and assigns no grade or
  sanction."

## 6. Housekeeping

* **Analysis history** lists every accessible document; deleting a document deletes the file, the text
  and every analysis and review note derived from it (audit entries, which never contain document content, are kept).
* **Settings**: theme and language (interface only), analysis defaults, default repositories, retention of
  newly uploaded documents (keep until deleted, or delete after N days), display name, password.
