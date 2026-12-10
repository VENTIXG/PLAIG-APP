# DESIGN.md — AcademicGuard web interface

Recorded from the shipped Phase 4 interface (`apps/web`). The full token tables and component list are
in `docs/DESIGN_SYSTEM.md`; this file is the short design brief that later work should keep.

## World

A calm, editorial workspace for reading evidence: cool grey canvas, white panels, ink text, one indigo
accent. The document text is the main object; chrome is quiet. Original to this product; no visual
borrowing from commercial integrity tools.

## Mode

Operate (app UI). Precision and restraint over expression: scanable tables, definition-list figures,
consistent placement of help text and actions.

## Non-negotiables

* Figures always carry a definition or denominator; unavailable results are sentences, never 0%.
* Similarity, AI writing and integrity are never merged into one score, gauge or colour.
* Red only for errors and destructive actions; no verdict colours on percentages.
* Highlight kinds differ in shape (fill, dotted underline, wavy underline), not only colour.
* Every string exists in English and Greek; Greek text must render in Commissioner with correct tonos.

## Tokens (summary)

Canvas `#f3f4f6` / dark `#0f1318`; surface `#ffffff` / `#161b22`; ink `#17202b` / `#e6e9ee`;
accent indigo `#2c45a8` / `#8ea4ff`; radii 6 px controls, 10 px panels; Commissioner variable font,
15 px base, tabular numerals for figures; eight source highlight tints `--hl-1…8` per theme.

## Layout

Fixed 17 rem sidebar at ≥1024 px (drawer below), sticky header beside it, content max width by page.
Report: viewer and tabs side by side at ≥1280 px, stacked below. Dialogs: native `<dialog>`, max 64 rem.
