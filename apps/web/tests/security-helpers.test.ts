import { describe, expect, it } from "vitest";
import { filenameFrom, safeExternalUrl, sanitizeFilename } from "@/lib/api";

describe("safeExternalUrl", () => {
  it("allows only http and https", () => {
    expect(safeExternalUrl("https://example.org/a?b=1")).toBe("https://example.org/a?b=1");
    expect(safeExternalUrl("http://example.org")).toBe("http://example.org/");
    expect(safeExternalUrl("javascript:alert(1)")).toBeNull();
    expect(safeExternalUrl("data:text/html,<script>1</script>")).toBeNull();
    expect(safeExternalUrl("file:///etc/passwd")).toBeNull();
    expect(safeExternalUrl("not a url")).toBeNull();
    expect(safeExternalUrl(null)).toBeNull();
  });
});

describe("download file names", () => {
  it("strips path separators, control characters and leading dots", () => {
    expect(sanitizeFilename("../../etc/passwd")).toBe("_.._etc_passwd");
    expect(sanitizeFilename("a\u0000b:c*?.pdf")).toBe("a_b_c__.pdf");
    expect(sanitizeFilename("...")).toBe("download");
  });
  it("keeps Greek names and reads RFC 5987 headers", () => {
    expect(filenameFrom("attachment; filename*=UTF-8''%CE%95%CF%81%CE%B3%CE%B1%CF%83%CE%AF%CE%B1.pdf")).toBe("Εργασία.pdf");
    expect(filenameFrom('attachment; filename="report-1.csv"')).toBe("report-1.csv");
    expect(filenameFrom(null)).toBeNull();
  });
  it("limits the length", () => {
    expect(sanitizeFilename("x".repeat(500)).length).toBe(120);
  });
});

describe("safeNextPath (post-login redirect)", () => {
  it("keeps same-origin paths with query and hash", async () => {
    const { safeNextPath } = await import("@/lib/api");
    expect(safeNextPath("/documents/abc?tab=x#similarity")).toBe("/documents/abc?tab=x#similarity");
    expect(safeNextPath("/")).toBe("/");
  });
  it("rejects open-redirect forms", async () => {
    const { safeNextPath } = await import("@/lib/api");
    for (const bad of ["//evil.example", "/\\evil.example", "/\\/evil.example", "https://evil.example",
                       "javascript:alert(1)", "/%0d%0a", "\u0000/x", "/\t/evil.example", "/login", "/login?next=/x",
                       "", null, undefined, "documents"]) {
      const r = safeNextPath(bad as string);
      expect(r.startsWith("/") && !r.startsWith("//") && !r.includes("\\")).toBe(true);
      expect(r === "/" || r === "/%0d%0a").toBe(true);
    }
  });
});
