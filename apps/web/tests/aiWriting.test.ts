import { describe, expect, it } from "vitest";
import { aiResultFinal, aiShowsNumbers, aiStatusHeadline, percent, windowLabel } from "@/lib/aiWriting";
import type { AiResultStatus } from "@/lib/types";

const ALL: AiResultStatus[] = [
  "queued", "running", "available", "inconclusive", "unsupported_language", "text_too_short",
  "insufficient_data", "model_unavailable", "failed", "cancelled",
];

describe("AI-writing display helpers", () => {
  it("shows numbers only for analysed results", () => {
    expect(ALL.filter(aiShowsNumbers)).toEqual(["available", "inconclusive"]);
  });

  it("never claims authorship in a headline", () => {
    for (const status of ALL) {
      for (const document_indication of ["ai_consistent_passages_found", "no_ai_consistent_passages", null] as const) {
        const h = aiStatusHeadline({ status, summary: status === "available" ? ({ document_indication } as never) : null });
        expect(h).not.toMatch(/written by|is AI-generated|human-written|plagiar|cheat|misconduct/i);
      }
    }
  });

  it("distinguishes the indication of an available result", () => {
    const s = (d: "ai_consistent_passages_found" | "no_ai_consistent_passages") =>
      aiStatusHeadline({ status: "available", summary: { document_indication: d } as never });
    expect(s("ai_consistent_passages_found")).toMatch(/review/);
    expect(s("no_ai_consistent_passages")).toMatch(/No passage/);
  });

  it("treats queued and running as not final", () => {
    expect(aiResultFinal("queued")).toBe(false);
    expect(aiResultFinal("running")).toBe(false);
    expect(aiResultFinal("insufficient_data")).toBe(true);
  });

  it("formats shares and window labels", () => {
    expect(percent(0.123)).toBe("12%");
    expect(percent(null)).toBe("—");
    expect(windowLabel({ label: "excluded", excluded_reason: "language_not_validated" })).toBe(
      "Not analysed (language not validated)",
    );
    expect(windowLabel({ label: "ai_consistent", excluded_reason: null })).toBe("AI-consistent characteristics");
  });
});
