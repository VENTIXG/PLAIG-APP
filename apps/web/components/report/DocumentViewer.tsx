"use client";

import { ChevronDown, ChevronUp, Search } from "lucide-react";
import { useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { Button, cx, Input, Notice } from "@/components/ui";
import { codePointMapper, findAll, pageRanges, segment, toCodePoint, type Span, type SpanKind } from "@/lib/highlights";
import { fmt, useFormat, useT } from "@/lib/i18n";
import type { BlockOut } from "@/lib/types";

export interface Selection {
  /** code-point offsets into layer B (server convention) */
  start: number;
  end: number;
}

/**
 * Layer-B text with highlights. Every highlight is drawn at the server's offsets; the text is
 * never re-normalised for display, so a highlight cannot drift onto a different passage.
 * `spans` are in UTF-16 offsets (convert with toUtf16Spans first).
 */
export function DocumentViewer({
  text,
  spans,
  blocks,
  format,
  language,
  activeId,
  truncated,
  onActivate,
  onSelectText,
  kinds,
  onKindsChange,
  available,
}: {
  text: string;
  spans: Span[];
  blocks: BlockOut[];
  format: string;
  language?: string | null;
  activeId?: string | null;
  truncated?: boolean;
  onActivate: (spans: Span[]) => void;
  onSelectText?: (sel: Selection | null) => void;
  kinds: Set<SpanKind>;
  onKindsChange: (k: Set<SpanKind>) => void;
  available: Partial<Record<SpanKind, number>>;
}) {
  const t = useT();
  const f = useFormat();
  const box = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const q = useDeferredValue(query);
  const [hit, setHit] = useState(0);
  const [para, setPara] = useState("");

  const hits = useMemo(() => (q.trim().length >= 2 ? findAll(text, q) : []), [text, q]);
  useEffect(() => setHit(0), [q]);

  const visible = useMemo(() => spans.filter((s) => kinds.has(s.kind)), [spans, kinds]);
  const all = useMemo(
    () => [...visible, ...hits.map((h, i) => ({ id: `q${i}`, kind: "search" as const, start: h.start, end: h.end }))],
    [visible, hits],
  );

  const toU = useMemo(() => codePointMapper(text), [text]);
  const pages = useMemo(
    () => pageRanges(blocks.map((b) => ({ ...b, start_offset: toU(b.start_offset), end_offset: toU(b.end_offset) }))),
    [blocks, toU],
  );
  const paragraphs = useMemo(() => blocks.filter((b) => b.block_type !== "page_break"), [blocks]);

  // sections split at page starts so page markers can be placed without touching the text
  const sections = useMemo(() => {
    const starts = pages.length > 1 ? pages.map((p) => p.start).filter((s) => s > 0) : [];
    const bounds = [0, ...starts, text.length];
    return bounds.slice(0, -1).map((a, i) => {
      const b = bounds[i + 1];
      const local = all
        .filter((s) => s.start < b && s.end > a)
        .map((s) => ({ ...s, start: Math.max(s.start, a) - a, end: Math.min(s.end, b) - a }));
      return {
        page: pages.length > 1 ? (pages.find((p) => p.start === a)?.page ?? pages[0].page) : null,
        segs: segment(text.slice(a, b), local).map((sg) => ({ ...sg, start: sg.start + a, end: sg.end + a })),
      };
    });
  }, [all, pages, text]);

  const navigable = useMemo(() => {
    const seen = new Set<string>();
    return [...visible]
      .sort((a, b) => a.start - b.start || a.end - b.end)
      .filter((s) => (seen.has(s.id) ? false : (seen.add(s.id), true)));
  }, [visible]);

  function scrollToOffset(off: number) {
    const els = box.current?.querySelectorAll<HTMLElement>("[data-start]");
    if (!els) return;
    let best: HTMLElement | null = null;
    for (const el of els) {
      if (Number(el.dataset.start) <= off) best = el;
      else break;
    }
    best?.scrollIntoView({ block: "center" });
  }

  function goHighlight(dir: 1 | -1) {
    if (!navigable.length) return;
    const i = navigable.findIndex((s) => s.id === activeId);
    const next = navigable[(i < 0 ? (dir === 1 ? 0 : navigable.length - 1) : i + dir + navigable.length) % navigable.length];
    const overlapping = visible.filter((s) => s.start < next.end && next.start < s.end);
    onActivate([next, ...overlapping.filter((s) => s.id !== next.id)]);
    scrollToOffset(next.start);
  }

  function goHit(i: number) {
    if (!hits.length) return;
    const n = (i + hits.length) % hits.length;
    setHit(n);
    scrollToOffset(hits[n].start);
  }

  useEffect(() => {
    if (!activeId) return;
    const el = box.current?.querySelector<HTMLElement>(`[data-ids~="${CSS.escape(activeId)}"]`);
    el?.scrollIntoView({ block: "nearest" });
  }, [activeId]);

  function onMouseUp() {
    if (!onSelectText) return;
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !box.current) return onSelectText(null);
    const pos = (node: Node | null, off: number) => {
      const el = (node?.nodeType === Node.TEXT_NODE ? node.parentElement : (node as Element | null))?.closest<HTMLElement>("[data-start]");
      if (!el || !box.current?.contains(el)) return null;
      return Number(el.dataset.start) + (node?.nodeType === Node.TEXT_NODE ? off : 0);
    };
    const a = pos(sel.anchorNode, sel.anchorOffset);
    const b = pos(sel.focusNode, sel.focusOffset);
    if (a == null || b == null || a === b) return onSelectText(null);
    const [s, e] = a < b ? [a, b] : [b, a];
    onSelectText({ start: toCodePoint(text, s), end: toCodePoint(text, e) });
  }

  const note = format === "pdf" ? t.viewer.pdfNote : format === "docx" ? t.viewer.docxNote : t.viewer.layerNote;
  const kindRows: [SpanKind, string, string][] = [
    ["similarity", t.viewer.showSimilarity, "bg-[var(--hl-2)]"],
    ["ai", t.viewer.showAi, "bg-[var(--hl-ai)] border-b-2 border-dotted border-[var(--hl-ai-line)]"],
    ["integrity", t.viewer.showIntegrity, "border-b-2 border-[var(--hl-integrity)]"],
  ];

  return (
    <div className="flex min-h-0 flex-col">
      <div className="flex flex-col gap-2 border-b border-line px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-0 flex-1">
            <Search aria-hidden className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-ink-3" />
            <Input
              type="search"
              aria-label={t.viewer.search}
              placeholder={t.viewer.search}
              value={query}
              className="pl-8"
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  goHit(hit + (e.shiftKey ? -1 : 1));
                }
              }}
            />
          </div>
          <span className="tabular min-w-20 text-xs text-ink-3" aria-live="polite">
            {q.trim().length >= 2 ? (hits.length ? `${hit + 1} / ${fmt(t.viewer.results, { n: f.int(hits.length) })}` : t.viewer.noResults) : ""}
          </span>
          <Button size="sm" variant="ghost" aria-label={t.app.previous} disabled={!hits.length} onClick={() => goHit(hit - 1)} icon={<ChevronUp aria-hidden className="size-4" />} />
          <Button size="sm" variant="ghost" aria-label={t.app.next} disabled={!hits.length} onClick={() => goHit(hit + 1)} icon={<ChevronDown aria-hidden className="size-4" />} />
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
          <fieldset className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <legend className="sr-only">{t.viewer.highlights}</legend>
            <span aria-hidden className="text-ink-3">
              {t.viewer.highlights}:
            </span>
            {kindRows.map(([k, label, swatch]) => (
              <label key={k} className={cx("flex items-center gap-1.5", !available[k] && "text-ink-3")}>
                <input
                  type="checkbox"
                  className="size-3.5"
                  checked={kinds.has(k)}
                  disabled={!available[k]}
                  onChange={(e) => {
                    const n = new Set(kinds);
                    if (e.target.checked) n.add(k);
                    else n.delete(k);
                    onKindsChange(n);
                  }}
                />
                <span aria-hidden className={cx("inline-block h-3 w-4 rounded-sm", swatch)} />
                {label}
                <span className="tabular text-ink-3">({f.int(available[k] ?? 0)})</span>
              </label>
            ))}
          </fieldset>
          <span className="ml-auto flex items-center gap-1">
            <Button size="sm" variant="ghost" disabled={!navigable.length} onClick={() => goHighlight(-1)} icon={<ChevronUp aria-hidden className="size-4" />}>
              {t.viewer.prevMatch}
            </Button>
            <Button size="sm" variant="ghost" disabled={!navigable.length} onClick={() => goHighlight(1)} icon={<ChevronDown aria-hidden className="size-4" />}>
              {t.viewer.nextMatch}
            </Button>
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          {pages.length > 1 && (
            <label className="flex items-center gap-1.5">
              <span className="text-ink-3">{t.viewer.jumpPage}</span>
              <select
                className="h-7 rounded border border-line-strong bg-surface px-1.5 text-xs"
                onChange={(e) => {
                  const p = pages.find((x) => x.page === Number(e.target.value));
                  if (p) scrollToOffset(p.start);
                }}
                defaultValue=""
              >
                <option value="" disabled>
                  —
                </option>
                {pages.map((p) => (
                  <option key={p.page} value={p.page}>
                    {p.page}
                  </option>
                ))}
              </select>
            </label>
          )}
          {paragraphs.length > 1 && (
            <form
              className="flex items-center gap-1.5"
              onSubmit={(e) => {
                e.preventDefault();
                const n = Number(para);
                const b = paragraphs[n - 1];
                if (b) scrollToOffset(toU(b.start_offset));
              }}
            >
              <label htmlFor="jump-para" className="text-ink-3">
                {t.viewer.jumpParagraph}
              </label>
              <input
                id="jump-para"
                type="number"
                min={1}
                max={paragraphs.length}
                value={para}
                onChange={(e) => setPara(e.target.value)}
                className="tabular h-7 w-20 rounded border border-line-strong bg-surface px-1.5 text-xs"
              />
              <span className="tabular text-ink-3">/ {f.int(paragraphs.length)}</span>
            </form>
          )}
        </div>
      </div>
      <p className="border-b border-line px-4 py-2 text-xs text-ink-3">{note}</p>
      {truncated && (
        <Notice tone="warn" className="mx-4 mt-3">
          {fmt(t.viewer.truncated, { n: f.int(text.length) })}
        </Notice>
      )}
      {text.length === 0 ? (
        <p className="px-4 py-6 text-sm text-ink-3">{t.viewer.noText}</p>
      ) : (
        <div
          ref={box}
          lang={language && language !== "und" ? language.slice(0, 2) : undefined}
          onMouseUp={onMouseUp}
          className="doc-text min-h-64 flex-1 overflow-y-auto px-5 py-4 text-[0.9375rem] leading-[1.75] whitespace-pre-wrap text-ink [overflow-wrap:anywhere]"
          tabIndex={0}
          aria-label={t.viewer.layer}
        >
          {sections.map((sec, si) => (
            <div key={si}>
              {sec.page != null && (
                <div role="separator" aria-label={fmt(t.viewer.pageMarker, { n: sec.page })} className="my-3 flex items-center gap-3 text-xs text-ink-3 select-none">
                  <span className="h-px flex-1 bg-line" />
                  {fmt(t.viewer.pageMarker, { n: sec.page })}
                  <span className="h-px flex-1 bg-line" />
                </div>
              )}
              {sec.segs.map((sg) => {
                if (!sg.spans.length)
                  return (
                    <span key={sg.start} data-start={sg.start}>
                      {sg.text}
                    </span>
                  );
                const sim = sg.spans.filter((s) => s.kind === "similarity");
                const simLive = sim.find((s) => !s.excluded);
                const ai = sg.spans.some((s) => s.kind === "ai");
                const integ = sg.spans.some((s) => s.kind === "integrity");
                const searchIdx = sg.spans.find((s) => s.kind === "search")?.id;
                const real = sg.spans.filter((s) => s.kind !== "search");
                const ids = real.map((s) => s.id).join(" ");
                const isActive = !!activeId && real.some((s) => s.id === activeId);
                return (
                  <mark
                    key={sg.start}
                    data-start={sg.start}
                    data-ids={ids || undefined}
                    data-active={isActive || (searchIdx === `q${hit}` && !!hits.length) ? "true" : undefined}
                    title={real.map((s) => s.label).filter(Boolean).join(" · ") || undefined}
                    onClick={() => real.length && onActivate(real)}
                    className={cx(
                      "hl",
                      ai && "hl-ai",
                      integ && "hl-integrity",
                      sim.length > 0 && !simLive && "hl-excluded",
                      searchIdx && "hl-search",
                    )}
                    style={simLive && !searchIdx ? { background: `var(--hl-${simLive.tone ?? 8})` } : undefined}
                  >
                    {sg.text}
                  </mark>
                );
              })}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
