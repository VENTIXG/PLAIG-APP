# Accessibility (Phase 4)

The interface follows WCAG 2.2 level AA practices. **This is not a conformance claim**: no audit by an
accessibility specialist or with assistive-technology users has been carried out, and the checks below
are the development team's own. A formal evaluation is a Phase 5 item.

## 1. Practices implemented

| Area | What is done |
|------|--------------|
| Structure | One `h1` per page; landmarks (`banner`, `navigation` "Main navigation", `main` with skip link "Skip to content"); tables have captions and header cells; definition lists for figures. |
| Language | `<html lang>` follows the interface language; document text and the language switch carry their own `lang`. |
| Keyboard | Every action is a native button, link or form control. Tabs use roving tabindex with arrow keys, Home and End. Dialogs are native `<dialog>` elements: focus moves into the dialog, Escape closes it, focus returns to the opener. Viewer search: Enter / Shift+Enter for next/previous hit. Hidden file inputs are removed from the tab order and the accessibility tree; a visible button opens them. |
| Focus | A visible 2 px focus ring (`--focus`) on all interactive elements in both themes; `focus-visible` so mouse clicks do not show it. |
| Forms | Labels are bound to their controls; hints and errors are linked with `aria-describedby`, invalid fields get `aria-invalid`; required/optional is written out, not only marked by colour. |
| Status and live regions | Toasts use a polite live region; the search hit count is `aria-live`; errors use `role="alert"`; progress bars are `<progress>` with a label. |
| Colour | Text colours meet 4.5:1 against their backgrounds in both themes (ink-3, the lowest text level, included). Status is always written as text; similarity highlights pair colour with a numbered legend; AI windows use a dotted underline and integrity marks a wavy underline, so the three kinds differ in shape as well as colour. |
| Motion | Transitions are 150 ms colour/opacity changes only; `prefers-reduced-motion` disables them. |
| Zoom and reflow | Layouts reflow to a single column at 320 CSS px; long Greek file names wrap instead of overflowing (checked in the UI audit at 390 px width). |
| Target size | Controls are at least 24×24 CSS px (WCAG 2.2 2.5.8); primary controls 36 px high. |
| Authentication | No cognitive test at sign-in; password managers and paste work (WCAG 2.2 3.3.8). |
| Consistent help | Help texts sit in the same place under each field across pages. |

## 2. How it was checked

* Playwright E2E tests select elements by role and accessible name (`getByRole`, `getByLabel`), so a
  control without a name or with the wrong role fails a test. Three such defects were found and fixed in
  Phase 4: duplicate accessible names from hidden file inputs, an untranslated navigation landmark label,
  and language buttons whose names were the abbreviations "EN"/"ΕΛ" (renamed "English"/"Ελληνικά" in
  Phase 4; since version 0.9.0 "EN (English)"/"ΕΛ (Ελληνικά)", see below).
* Manual keyboard walk-through of the sign-in, wizard, report, exclusions and dialogs.
* Visual review of the screenshots in UI_AUDIT.md (light, dark, Greek, 390 px mobile).
* **Automated rules (since version 0.9.0):** `apps/web/e2e/10-accessibility.spec.ts` runs axe-core 4.14
  (`@axe-core/playwright`) with the WCAG 2.0, 2.1 and 2.2 A and AA rule sets on the sign-in and
  password-reset pages (light and dark colour scheme) and on ten signed-in pages (overview, new analysis,
  batch upload, history, repositories, reports, settings, a report, user administration, system health) in
  the light and dark themes, including colour contrast. Any violation fails the test. The first run found
  one rule failing on every page: the language buttons showed "EN"/"ΕΛ" but were named "English"/"Ελληνικά"
  (WCAG 2.5.3 Label in Name, finding B10); they are now named "EN (English)"/"ΕΛ (Ελληνικά)". Result for
  0.9.0: no violations (docs/TEST_RESULTS.md §v0.9.0).

Automated rules find only part of the possible barriers; they do not replace testing with screen readers
and with users with disabilities, which has not been done.

## 3. Known gaps

* The document viewer is a long text region; screen-reader users navigate highlights with the
  previous/next buttons, but the highlight `mark` elements do not announce their match details until
  activated.
* The PDF export is not tagged PDF; its reading order follows the content order but has no structure tags.
* Charts on the model card are tables only (no graphical charts), which is accessible but plain.
