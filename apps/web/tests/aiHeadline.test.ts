import { describe, expect, it } from "vitest";
import { aiHeadline, windowLabel } from "@/components/report/AiTab";
import { el } from "@/lib/i18n/el";
import { en } from "@/lib/i18n/en";
import type { AiWritingResultOut } from "@/lib/types";

const base = { summary: null, suppressed: false } as unknown as AiWritingResultOut;

describe("AI-writing headline", () => {
  it("reports unavailability without any number", () => {
    const h = aiHeadline(en, { ...base, status: "model_unavailable" });
    expect(h).toBe(en.ai.headline.model_unavailable);
    expect(h).not.toMatch(/\d/);
  });
  it("uses the suppression headline whenever the server suppressed the result", () => {
    expect(aiHeadline(en, { ...base, status: "available", suppressed: true })).toBe(en.ai.headline.below_threshold);
    expect(aiHeadline(el, { ...base, status: "available", suppressed: true })).toBe(el.ai.headline.below_threshold);
  });
  it("distinguishes found / none for available results", () => {
    expect(aiHeadline(en, { ...base, status: "available", summary: { document_indication: "ai_consistent_passages_found" } })).toBe(en.ai.headline.available_found);
    expect(aiHeadline(en, { ...base, status: "available", summary: { document_indication: "no_ai_consistent_passages" } })).toBe(en.ai.headline.available_none);
  });
  it("labels excluded windows with their reason", () => {
    expect(windowLabel(en, { label: "excluded", excluded_reason: "window_below_minimum_length" })).toContain(en.ai.excludedReasons.window_below_minimum_length);
    expect(windowLabel(en, { label: "not_reported", excluded_reason: null })).toBe(en.ai.catNotReported);
  });
});
