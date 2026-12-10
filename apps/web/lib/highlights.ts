// Passage highlighting over layer-B text. Spans are character offsets into the stored text
// (`raw_text[start:end]`); segments never alter the text, they only partition it, so the
// concatenation of all segment texts is the original string and every highlight starts and ends
// exactly at the server's offsets.

export type SpanKind = "similarity" | "ai" | "integrity" | "search";

export interface Span {
  id: string;
  kind: SpanKind;
  start: number;
  end: number;
  /** colour slot (1–8) for similarity sources */
  tone?: number;
  excluded?: boolean;
  label?: string;
}

export interface Segment {
  start: number;
  end: number;
  text: string;
  spans: Span[];
}

/** Drop spans that do not fit the text (never clamp silently into a different passage). */
export function validSpans(spans: Span[], textLength: number): Span[] {
  return spans.filter((s) => Number.isInteger(s.start) && Number.isInteger(s.end) && s.start >= 0 && s.end > s.start && s.end <= textLength);
}

export function segment(text: string, spans: Span[]): Segment[] {
  const ok = validSpans(spans, text.length);
  const cuts = new Set<number>([0, text.length]);
  for (const s of ok) {
    cuts.add(s.start);
    cuts.add(s.end);
  }
  const points = [...cuts].sort((a, b) => a - b);
  const out: Segment[] = [];
  for (let i = 0; i < points.length - 1; i++) {
    const a = points[i];
    const b = points[i + 1];
    if (b <= a) continue;
    out.push({ start: a, end: b, text: text.slice(a, b), spans: ok.filter((s) => s.start < b && a < s.end) });
  }
  return out;
}

/** Case- and accent-insensitive search that returns offsets in the ORIGINAL text. Each code point
 * is folded on its own, so positions map one-to-one back to the stored text. */
export function findAll(text: string, query: string, limit = 500): { start: number; end: number }[] {
  const needle = Array.from(query.trim(), (ch) => fold(ch));
  if (!needle.length) return [];
  const hay: string[] = [];
  const offs: number[] = [];
  let pos = 0;
  for (const ch of text) {
    offs.push(pos);
    hay.push(fold(ch));
    pos += ch.length;
  }
  offs.push(pos);
  const res: { start: number; end: number }[] = [];
  outer: for (let i = 0; i <= hay.length - needle.length && res.length < limit; i++) {
    for (let j = 0; j < needle.length; j++) if (hay[i + j] !== needle[j]) continue outer;
    res.push({ start: offs[i], end: offs[i + needle.length] });
    i += needle.length - 1;
  }
  return res;
}

export function fold(s: string): string {
  return s
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/ς/g, "σ");
}

/** Page ranges from extraction blocks (PDF blocks carry page_number). */
export function pageRanges(blocks: { start_offset: number; end_offset: number; page_number: number | null }[]) {
  const pages = new Map<number, { page: number; start: number; end: number }>();
  for (const b of blocks) {
    if (b.page_number == null) continue;
    const p = pages.get(b.page_number);
    if (!p) pages.set(b.page_number, { page: b.page_number, start: b.start_offset, end: b.end_offset });
    else {
      p.start = Math.min(p.start, b.start_offset);
      p.end = Math.max(p.end, b.end_offset);
    }
  }
  return [...pages.values()].sort((a, b) => a.page - b.page);
}

/** Stable colour slot per source: rank in the report's source list (1-based, wraps at 8). */
export function toneFor(sourceIds: string[], id: string | undefined): number {
  const i = id ? sourceIds.indexOf(id) : -1;
  return i < 0 ? 8 : (i % 8) + 1;
}

/**
 * Server offsets count Unicode code points (Python string indexes); JavaScript strings index
 * UTF-16 code units. They differ only after a character outside the Basic Multilingual Plane
 * (e.g. emoji, mathematical letters). Returns a converter from code-point offsets to UTF-16
 * offsets for this text (identity when the text has no such characters).
 */
export function codePointMapper(text: string): (cp: number) => number {
  if (!/[\uD800-\uDBFF]/.test(text)) return (cp) => cp;
  const map: number[] = [];
  let u = 0;
  for (const ch of text) {
    map.push(u);
    u += ch.length;
  }
  map.push(u);
  return (cp) => (cp >= 0 && cp < map.length ? map[cp] : -1);
}

/** Convert server spans (code points) to UTF-16 spans for this text. */
export function toUtf16Spans(text: string, spans: Span[]): Span[] {
  const m = codePointMapper(text);
  return spans.map((s) => ({ ...s, start: m(s.start), end: m(s.end) }));
}

/** Inverse: UTF-16 offset (from a DOM selection) back to a server code-point offset. */
export function toCodePoint(text: string, utf16: number): number {
  let cp = 0;
  let u = 0;
  for (const ch of text) {
    if (u >= utf16) break;
    u += ch.length;
    cp++;
  }
  return cp;
}
