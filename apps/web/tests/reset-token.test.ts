import { describe, expect, it } from "vitest";
import { tokenFromHash } from "../lib/resetToken";

describe("tokenFromHash (password-reset link fragment)", () => {
  const token = "AbCdEf0123456789_-AbCdEf0123456789_-AbCdEf0";
  it("reads the token from #token=…", () => {
    expect(tokenFromHash(`#token=${token}`)).toBe(token);
    expect(tokenFromHash(`token=${token}`)).toBe(token);
    expect(tokenFromHash(`#lang=el&token=${token}`)).toBe(token);
  });
  it("rejects missing, short, oversized or non-URL-safe values", () => {
    expect(tokenFromHash("")).toBeNull();
    expect(tokenFromHash("#token=")).toBeNull();
    expect(tokenFromHash("#token=short")).toBeNull();
    expect(tokenFromHash(`#token=${"a".repeat(129)}`)).toBeNull();
    expect(tokenFromHash("#token=%3Cscript%3Ealert(1)%3C%2Fscript%3E")).toBeNull();
    expect(tokenFromHash("#token=%E0%A4%A")).toBeNull();
  });
});
