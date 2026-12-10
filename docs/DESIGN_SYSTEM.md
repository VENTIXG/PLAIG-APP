# Design system (Phase 4)

An original visual language for AcademicGuard. It is deliberately not modelled on any commercial
academic-integrity product: no borrowed colour schemes, layouts, report styling, icons or wording.
The product context (users, tone, principles) is in `PRODUCT.md`; this file records the system as
built (`apps/web/app/globals.css`, `apps/web/components/ui.tsx`).

## 1. Principles

1. **Evidence before interpretation.** Figures and passages lead; explanations sit beside them and
   never overstate. Every number carries its denominator or definition ("of 1,240 eligible words").
2. **Separate signals stay separate.** Similarity, AI writing and integrity each have their own section,
   colour and wording. Nothing combines them into one score, gauge or traffic light.
3. **Calm, not alarming.** No red "risk" gauges, no verdict colours on percentages. Red is reserved for
   errors and destructive actions; amber for warnings about the data (stale reports, partial extraction).
4. **Quiet chrome, readable text.** The document is the main object; the interface frames it.

## 2. Tokens

All colours are CSS variables on `:root` and `[data-theme="dark"]`, exposed to Tailwind through
`@theme inline` (`bg-surface`, `text-ink-3`, `border-line`, …). Theme switching changes only the
`data-theme` attribute on `<html>`; the stored preference is `light`, `dark` or `system`.

| Role | Light | Dark | Use |
|------|-------|------|-----|
| canvas / surface / surface-2 / sunk | `#f3f4f6` / `#ffffff` / `#f7f8fa` / `#eceef2` | `#0f1318` / `#161b22` / `#1b212a` / `#0b0e12` | page, panels, table stripes, wells |
| ink / ink-2 / ink-3 | `#17202b` / `#3c4654` / `#5f6977` | `#e6e9ee` / `#c3c9d3` / `#98a1ae` | text hierarchy (ink-3 is the lowest level used for text and still meets 4.5:1 on surface) |
| line / line-strong | `#dde1e7` / `#c3c9d2` | `#2a323d` / `#3a4452` | dividers, control borders |
| accent (+hover, soft, text, ink) | indigo `#2c45a8` | `#8ea4ff` | primary actions, focus ring, current navigation |
| ok / warn / danger / info (+soft) | green, amber, red, blue | lighter variants | status pills and notices only |
| `--hl-1` … `--hl-8` | pale tints | deep tints | one tint per similarity source rank (legend swatch matches the highlight) |
| `--hl-ai`, `--hl-ai-line` | lilac fill + violet dotted underline | | AI-consistent windows (shape differs from similarity, not just colour) |
| `--hl-integrity` | amber wavy underline | | integrity observations |
| `--hl-search`, `--hl-active` | yellow / ink outline | | search hits, current highlight |

Radii: controls 6 px, panels 10 px. Shadows: `shadow-raised` (controls, cards) and `shadow-overlay`
(dialogs, menus). Spacing follows Tailwind's 4 px scale.

## 3. Typography

Commissioner (variable, self-hosted, covers Latin and Greek including tonos and dialytika) for all
interface text, with Noto Sans / Segoe UI / system-ui as fallbacks; a monospace stack for IDs, hashes
and engine versions. Base size 15 px; tabular numerals (`.tabular`) for every figure so columns align.
Greek is set with `lang="el"` so hyphenation and screen readers use Greek rules; the document text gets
the language detected by the backend.

## 4. Components (`components/ui.tsx`, `overlay.tsx`, `Tabs.tsx`)

`Button` (primary, secondary, ghost, danger; sizes sm/md; loading state keeps width), `LinkButton`,
`Field` (label, optional marker, hint and error wired with `aria-describedby`/`aria-invalid`),
`Input`, `Select`, `Textarea`, `Checkbox` (with hint inside the label), `Panel` (titled section with
optional description and actions), `Facts` (definition list), `Table` (with caption), `StatusPill`
(status → tone and translated label), `Pill`, `Notice` (info/warn/danger), `ErrorNote` (backend
message + request ID + retry), `Empty`, `Loading`, `PageHeader`; `Dialog` and `ConfirmDialog` on the
native `<dialog>`; `ToastProvider` (polite live region); `Tabs`/`TabPanel` (roving tabindex, arrow keys,
Home/End, each panel inside its own error boundary).

## 5. Patterns

* **Figures** are shown as a row of definition cells: label, value, and the denominator/definition
  underneath. A missing figure is a status sentence, never "0%" or "–%".
* **Status** always has text; colour is supplementary.
* **Destructive actions** are confirmed in a dialog that names the object and the consequence.
* **Long names** (Greek file names of 100+ characters) wrap with `overflow-wrap:anywhere` and are
  truncated only where a `title` gives the full value.
* **Dark mode** uses deep tints for highlights so that text keeps its contrast; the highlight ranks keep
  the same order in both themes.

See ACCESSIBILITY.md for the accessibility practices and UI_AUDIT.md for screenshots.
