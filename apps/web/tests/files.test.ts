import { describe, expect, it } from "vitest";
import { exceedsUploadLimit } from "../lib/files";

describe("exceedsUploadLimit (refuse oversized files before upload)", () => {
  const MB = 1024 * 1024;
  it("refuses a file above the limit and accepts one at or below it", () => {
    expect(exceedsUploadLimit(100 * MB + 1, 100 * MB)).toBe(true);
    expect(exceedsUploadLimit(100 * MB, 100 * MB)).toBe(false);
    expect(exceedsUploadLimit(17 * MB, 100 * MB)).toBe(false);
  });
  it("never blocks when the limit is not known", () => {
    expect(exceedsUploadLimit(500 * MB, undefined)).toBe(false);
    expect(exceedsUploadLimit(500 * MB, null)).toBe(false);
    expect(exceedsUploadLimit(500 * MB, 0)).toBe(false);
  });
});
