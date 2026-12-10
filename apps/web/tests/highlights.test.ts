import { describe, expect, it } from "vitest";
import {
  codePointMapper,
  findAll,
  fold,
  pageRanges,
  segment,
  toCodePoint,
  toneFor,
  toUtf16Spans,
  validSpans,
} from "@/lib/highlights";

const GREEK = "Η ακαδημαϊκή ακεραιότητα είναι θεμελιώδης. Οι φοιτητές γράφουν «εργασίες».";

describe("segment", () => {
  it("partitions the text without altering it and keeps exact span boundaries", () => {
    const spans = [
      { id: "a", kind: "similarity" as const, start: 2, end: 12 },
      { id: "b", kind: "ai" as const, start: 8, end: 30 },
    ];
    const segs = segment(GREEK, spans);
    expect(segs.map((s) => s.text).join("")).toBe(GREEK);
    const a = segs.filter((s) => s.spans.some((x) => x.id === "a"));
    expect(GREEK.slice(a[0].start, a[a.length - 1].end)).toBe(GREEK.slice(2, 12));
    expect(segs.find((s) => s.start === 8)?.spans.map((s) => s.id).sort()).toEqual(["a", "b"]);
  });

  it("drops spans outside the text instead of clamping them", () => {
    expect(validSpans([{ id: "x", kind: "ai", start: 5, end: GREEK.length + 3 }], GREEK.length)).toEqual([]);
    expect(validSpans([{ id: "y", kind: "ai", start: 4, end: 4 }], GREEK.length)).toEqual([]);
    expect(segment("", [])).toEqual([]);
  });

  it("maps server code-point offsets to UTF-16 so astral characters do not shift highlights", () => {
    const t = "ab𝐀cd ef";
    // server (Python) offsets: "cd" is [3, 5) in code points, [4, 6) in UTF-16 units
    const spans = toUtf16Spans(t, [{ id: "s", kind: "similarity", start: 3, end: 5 }]);
    expect(spans[0]).toMatchObject({ start: 4, end: 6 });
    expect(segment(t, spans).find((s) => s.spans.length)?.text).toBe("cd");
    expect(toCodePoint(t, 4)).toBe(3);
    expect(codePointMapper(GREEK)(10)).toBe(10);
  });
});

describe("findAll", () => {
  it("is accent- and case-insensitive for Greek and returns original offsets", () => {
    const hits = findAll(GREEK, "ΑΚΕΡΑΙΟΤΗΤΑ");
    expect(hits).toHaveLength(1);
    expect(GREEK.slice(hits[0].start, hits[0].end)).toBe("ακεραιότητα");
    expect(findAll(GREEK, "εργασιες").map((h) => GREEK.slice(h.start, h.end))).toEqual(["εργασίες"]);
    expect(fold("Σς")).toBe("σσ");
  });

  it("returns nothing for empty queries", () => {
    expect(findAll(GREEK, "   ")).toEqual([]);
  });
});

describe("pageRanges and tones", () => {
  it("derives page ranges from blocks", () => {
    const r = pageRanges([
      { start_offset: 0, end_offset: 10, page_number: 1 },
      { start_offset: 10, end_offset: 30, page_number: 2 },
      { start_offset: 30, end_offset: 35, page_number: 2 },
      { start_offset: 35, end_offset: 40, page_number: null },
    ]);
    expect(r).toEqual([{ page: 1, start: 0, end: 10 }, { page: 2, start: 10, end: 35 }]);
  });
  it("assigns a stable tone per source rank", () => {
    expect(toneFor(["s1", "s2"], "s2")).toBe(2);
    expect(toneFor(["s1"], "zz")).toBe(8);
  });
});
