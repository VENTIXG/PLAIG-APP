import { describe, expect, it } from "vitest";
import { el } from "@/lib/i18n/el";
import { en } from "@/lib/i18n/en";
import { fmt } from "@/lib/i18n";

type Tree = { [k: string]: string | Tree };

function leaves(t: Tree, prefix = ""): [string, string][] {
  return Object.entries(t).flatMap(([k, v]) => (typeof v === "string" ? [[`${prefix}${k}`, v] as [string, string]] : leaves(v, `${prefix}${k}.`)));
}
const placeholders = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

describe("interface dictionaries", () => {
  const E = new Map(leaves(en as unknown as Tree));
  const G = new Map(leaves(el as unknown as Tree));

  it("Greek has exactly the English keys", () => {
    expect([...G.keys()].sort()).toEqual([...E.keys()].sort());
  });

  it("no string is empty", () => {
    for (const [k, v] of [...E, ...G]) expect(v.trim(), k).not.toBe("");
  });

  it("placeholders match between languages", () => {
    for (const [k, v] of E) expect(placeholders(G.get(k) ?? ""), k).toEqual(placeholders(v));
  });

  it("Greek strings are actually translated (contain Greek letters) where English has words", () => {
    const untranslated = [...E].filter(([k, v]) => /[a-z]{4,}/i.test(v) && G.get(k) === v && !k.startsWith("lang.") && !k.startsWith("app.name") && !["report.exportJson", "report.exportCsv"].includes(k));
    // product names, codes and units may legitimately stay the same; keep the list short and explicit
    expect(untranslated.map(([k]) => k)).toEqual([]);
  });

  it("never describes a result as proof or a verdict", () => {
    const banned = /\b(plagiari[sz]ed|cheat(ed|ing)?|guilty|proves?|proof)\b/i;
    for (const [k, v] of E) expect(banned.test(v), `${k}: ${v}`).toBe(false);
    // Greek: guilt, fraud/deception, "plagiarist/plagiarism" as a label for a person or result
    const bannedEl = /(ένοχ|απάτ|εξαπατ|λογοκλοπ)/i;
    for (const [k, v] of G) expect(bannedEl.test(v), `${k}: ${v}`).toBe(false);
  });

  it("fmt inserts values as plain text and keeps unknown placeholders", () => {
    expect(fmt("{n} of {total}", { n: 3, total: "5" })).toBe("3 of 5");
    expect(fmt("{a} {b}", { a: "<b>x</b>" })).toBe("<b>x</b> {b}");
  });
});
