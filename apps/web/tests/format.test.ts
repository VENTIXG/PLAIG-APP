import { describe, expect, it } from "vitest";
import { errorMessage, formatBytes, isTerminal, jobStatusLabel, languageName, stageProgress, statusTone } from "@/lib/format";

describe("job status helpers", () => {
  it("identifies terminal statuses", () => {
    expect(isTerminal("COMPLETED")).toBe(true);
    expect(isTerminal("PARTIAL")).toBe(true);
    expect(isTerminal("FAILED")).toBe(true);
    expect(isTerminal("CANCELLED")).toBe(true);
    expect(isTerminal("QUEUED")).toBe(false);
    expect(isTerminal("RUNNING")).toBe(false);
    expect(isTerminal(null)).toBe(false);
  });

  it("derives progress only from completed stages", () => {
    const p = (c: number, t: number) => ({ progress: { stages_completed: c, stages_total: t, fraction: 0, current_stage: null } });
    expect(stageProgress(p(0, 5))).toBe(0);
    expect(stageProgress(p(2, 5))).toBeCloseTo(0.4);
    expect(stageProgress(p(5, 5))).toBe(1);
    expect(stageProgress(p(1, 0))).toBe(0);
    expect(stageProgress(null)).toBe(0);
  });

  it("labels and tones", () => {
    expect(jobStatusLabel("RUNNING")).toBe("Processing");
    expect(jobStatusLabel(undefined)).toBe("No job");
    expect(statusTone("FAILED")).toBe("error");
    expect(statusTone("PARTIAL")).toBe("warn");
  });
});

describe("formatting", () => {
  it("formats bytes", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(100 * 1024 * 1024)).toBe("100 MB");
    expect(formatBytes(-1)).toBe("—");
  });

  it("names languages and keeps Greeklish distinct from Greek", () => {
    expect(languageName("el")).toBe("Greek");
    expect(languageName("el-Latn")).not.toBe("Greek");
    expect(languageName("und")).toBe("Undetermined");
    expect(languageName("fr")).toBe("fr");
  });

  it("maps known error codes and falls back to the server message", () => {
    expect(errorMessage("FILE_TOO_LARGE")).toMatch(/maximum upload size/);
    expect(errorMessage("SOMETHING_NEW", "server text")).toBe("server text");
    expect(errorMessage("SOMETHING_NEW")).toBe("SOMETHING_NEW");
  });
});

describe("percent formatting never changes the meaning of a figure (Phase 5 audit)", () => {
  it("never shows a positive value as zero or an incomplete value as 100", async () => {
    const { formatPercent, formatShare } = await import("@/lib/format");
    expect(formatPercent(0.01, "en-GB")).toBe("<0.1%");
    expect(formatPercent(99.99, "en-GB")).toBe(">99.9%");
    expect(formatPercent(0, "en-GB")).toBe("0.0%");
    expect(formatPercent(100, "en-GB")).toBe("100.0%");
    expect(formatPercent(35.62, "en-GB")).toBe("35.6%");
    expect(formatPercent(35.62, "el-GR")).toBe("35,6%");
    expect(formatPercent(null, "en-GB")).toBe("—");
    expect(formatShare(0.0033, "en-GB")).toBe("<1%");
    expect(formatShare(0.996, "en-GB")).toBe(">99%");
    expect(formatShare(0.5, "en-GB")).toBe("50%");
    expect(formatShare(undefined, "en-GB")).toBe("—");
  });
});
