# Citation, quotation and bibliography recognition (`cite-1`)

Code: `services/similarity/ag_similarity/citations.py`. Endpoint: `GET /documents/{id}/citations`;
annotations are also stored per similarity run (`citation_annotations`). Unit tests:
`tests/unit/test_similarity_policy.py`. Status: **experimental** (rule-based, evaluated only on the
repository's own fixtures).

Recognition is heuristic and conservative. Every annotation has a `kind`, layer-B offsets and a
`confidence` (`high` | `medium` | `low`). **A citation near a matched passage is not proof that the
passage is properly attributed**, and a missing annotation is not proof that a citation is missing.

## 1. Citations

| Kind | Style(s) | Examples | Confidence |
|------|----------|----------|------------|
| `author_date` | APA, Harvard, Chicago author–date (parenthetical) | `(Smith, 2020)`, `(Smith & Jones, 2019, p. 4)`, `(Smith et al. 2018)`, `(Smith, 2020; Brown, 2019)`, `(see Smith, 2020)` | high |
| `author_date` (Greek) | Greek variants | `(Παπαδόπουλος, 2018)`, `(Παπαδόπουλος κ.ά., 2019, σ. 12)`, `(βλ. Νικολάου, 2017, σελ. 3)`, `και συν.`, `χ.χ.`, `υπό έκδοση` | high |
| `narrative` | author (year) | `Smith (2020)`, `Smith and Jones (2019)`, `Παπαδόπουλος (2020, σ. 15)` | high |
| `mla` | MLA author–page | `(Smith 45)`, `(Smith 45-46)` | medium |
| `numeric` | IEEE, Vancouver | `[1]`, `[1, 3]`, `[2–5]` | high |
| `numeric_paren` | Vancouver parenthetical | `(1)` after a word | **low** (enumerations look identical) |
| `note` | Chicago notes, footnotes / endnotes | superscript digits `text.¹²`; DOCX footnote/endnote references from extraction | medium |
| `doi` | DOI strings and URLs | `doi:10.1234/abcd`, `https://doi.org/10.1234/abcd` | high |

Author names and years are extracted from author–date citations and used for association (§4).

## 2. Quotations

A stack-based scanner over each paragraph recognises straight double quotes `"…"`, curly `“…”` and
`‘…’` (an apostrophe inside a word — `don’t`, `l’école` — is not a quote mark; straight single quotes
are ignored as too ambiguous), guillemets `«…»` (the standard Greek quotation marks) with nested
`“…”` or `‹…›`, German-style `„…“`, and block quotations supplied by the caller (DOCX blocks marked as
block quotes). Nesting depth is recorded. An opening mark without a closing mark in the same
paragraph yields an `unclosed` annotation with low confidence.

## 3. Bibliography

Phase 1 block typing classifies bibliography headings and entries; headings are recognised in English
and Greek (`References`, `Bibliography`, `Works cited`, `Sources`, `Βιβλιογραφία`, `Αναφορές`,
`Βιβλιογραφικές αναφορές`, `Πηγές`, `Παραπομπές`, `Ξενόγλωσση βιβλιογραφία`, …; matching is
case- and accent-insensitive). These spans drive the `exclude_bibliography` REGION filter
(SCORING_POLICY.md §3) and are stored as `bibliography` annotations.

## 4. Attributing a matched passage

For every match `text[start:end]` (`attribute()`):

* **Quote status.** `quoted` if ≥ 90% of the passage's non-space characters lie inside closed
  quotations; `partially_quoted` if 10–90%; `uncertain` if it overlaps an unclosed quotation;
  otherwise `not_quoted`.
* **Citation status.** `cited_nearby` if, in the same paragraph, a citation starts inside the
  passage or within 200 characters after it (`CITATION_WINDOW_CHARS`), a narrative citation ends
  within 200 characters before it, or a footnote reference marker follows it; otherwise
  `not_detected`.
* **Association with the matched source's metadata** (only when cited): `consistent` if a cited
  author surname or year agrees with the source's recorded author/publication date;
  `inconsistent` if they are known and none agrees; `unverifiable` for numeric/note citations or
  when the source has no metadata; `none` when not cited.
* **Group** (1–5): see SCORING_POLICY.md §5. Group 5 (uncertain) is used for partial or unclosed
  quotations, inconsistent associations and low-confidence citations.

The reasons for each decision are stored with the match (`attribution.reasons`), together with the
citations and quotations involved, so a reviewer can see why a group was chosen.

## 5. Known limitations

* Rule-based patterns miss unusual formats (e.g. citations split across lines, names in lower case,
  corporate authors written in full, non-Latin/non-Greek names) and can mistake enumerations or
  parenthetical years for citations.
* The 200-character window can attach a citation that belongs to the next sentence.
* Association uses only the source's own recorded metadata; sources without author/date metadata
  are always `unverifiable`.
* Footnote markers from DOCX carry no in-paragraph offset; the end of the paragraph is used.
* No evaluation on a corpus of real student papers has been performed; precision/recall of the
  recognisers is unknown beyond the fixtures.
