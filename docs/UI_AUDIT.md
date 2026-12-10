# UI audit (Phase 4)

Screenshots in `docs/ui-audit/` were captured by `apps/web/e2e/z-audit.spec.ts` (`E2E_AUDIT=1
scripts/e2e.sh`) from the real stack with the synthetic E2E data (tests/e2e/seed.py). They show real
records produced during the run; nothing is staged. Viewport 1440×900 unless noted; 390×844 for mobile.
The "AI-writing analysis available" capability and the TEST-FIXTURE model in screenshots 01, 09 and 11
exist only in the E2E database (the fixture reacts to an artificial marker token and is not a detector);
a real installation currently shows "AI-writing analysis: no validated model".

| # | Screen | What it checks |
|---|--------|----------------|
| 01 | Overview, light | Counts only; failed counts in red text with a label; capability list; system status |
| 02 | Wizard step 2 | Unavailable analysis (translated similarity) disabled with the server's reason |
| 03 | Report, ~19,000-word document, similarity tab | Large report: 54 paragraphs, highlights, figures with denominators, coverage |
| 04 | Comparison dialog | Document vs source passage, context, facts, alternates, actions |
| 05 | Report with a 95-character Greek file name | Title wraps; file line wraps; no overflow |
| 06 | History with the long Greek name | Long title wraps in the table; other rows unaffected |
| 07 | Report in Greek, dark mode | Greek labels, tonos and dialytika in Commissioner; contrast in dark theme |
| 08 | Similarity tab in Greek, dark mode | Highlight tints in dark theme; Greek figure labels |
| 09 | Model list in Greek, dark mode | Status labels, registry data |
| 10 | AI tab, Greek document | "No validated model for this language", status code, "No percentage is shown… not a result of 0%" |
| 11 | Model card (full page) | Stored evaluation shown as tables; TEST FIXTURE labelled as such |
| 12 | Mobile report | Header fits; facts wrap; viewer usable at 390 px |
| 13 | Mobile navigation drawer | Navigation and theme switch inside the drawer |

## Defects found by the audit and the E2E suite, and fixed in Phase 4

| Defect | Fix |
|--------|-----|
| The sticky header covered the sidebar's logo and product name at ≥1024 px | Header starts after the sidebar (`lg:ml-[17rem]`) |
| Phone header overflowed: the sign-out button was cut off at 390 px | Theme switch moved into the navigation drawer below 640 px; E2E asserts the sign-out button is fully in view |
| Similarity figures wrapped to uneven three-line cells in the two-column report | Two figures per row between 1280 and 1536 px |
| Batch page added no files (the live `FileList` was read after the input was reset) | Files are copied before the reset |
| Excluding a source removed it from the report with no way to include it again from the list | Excluded sources are listed separately with "Include source"; an explanatory sentence replaces "No matching sources" |
| Teachers were offered an institution-wide repository scope the server refuses | Only scopes the server accepts for the user are offered |
| Report tab did not follow a changed URL fragment (`#similarity`) | The tab listens to `hashchange` |
| Duplicate accessible names from hidden file inputs; untranslated "Main" landmark; "EN"/"ΕΛ" as button names; 20 px toggle buttons | See ACCESSIBILITY.md §2; toggles are now at least 24×24 px |
| Backend: source search with no accessible repository returned 500 | Empty result includes `mode`; regression test added |
| Backend: suspending a membership did not end the member's session although the interface said it would | Suspension revokes the member's sessions; integration and E2E tests added |

## Remaining observations (not fixed in Phase 4)

* Synthetic English test texts made of shuffled vocabulary are reported as language "Undetermined" by the
  backend's language identification; real prose is identified (e.g. the marker essay shows "English").
  This is backend behaviour on artificial text, shown honestly by the interface.
* At 1440 px the report tab bar scrolls horizontally in Greek (longer labels); all tabs stay reachable by
  scrolling and with the arrow keys.
* The viewer search field is narrow on phones; it remains usable.

## Phase 5 frontend audit

Executed against the real stack in the Phase 5 E2E run (docs/test-results/phase5-e2e.txt, 33 passed):

| Check | How | Result |
|---|---|---|
| Desktop (1440×900), mobile (Pixel 7) | Existing specs and audit screenshots, re-run | Pass; screenshots 01–13 refreshed |
| **Tablet** (iPad Mini viewport, Chromium) — new project | `e2e/tablet.spec.ts`: overview, history, wizard, repositories, settings; no horizontal overflow | Pass; screenshots `20-tablet-overview.png`, `21-tablet-history.png` |
| Greek and English, light and dark | `07-greek-theme.spec.ts`, audit screenshots 07, 08, 10 | Pass |
| Keyboard-only sign-in | `e2e/phase5.spec.ts` (type, Tab, Enter) | Pass |
| Long documents and long Greek file names | audit specs (19,225-word report with highlights; long Greek title) | Pass |
| CSP | `phase5.spec.ts`: header present; no CSP violation on 7 main pages | Pass |
| Login redirect guard | `phase5.spec.ts`: `next=/\evil.example/x` stays on the site | Pass |
| Operations panel | `phase5.spec.ts`: shown to the platform admin with API values; hidden and 403 for a teacher | Pass |

Fixed during the audit: on tablet widths the overview filter's "Reset" button wrapped onto its own line,
separated from "Apply"; the two buttons now wrap together.

Not done: an automated accessibility scanner (none is installed), real-device testing (viewport emulation
only), browsers other than Chromium.
