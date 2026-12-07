import { describe, expect, it, vi } from "vitest";
import { ApiError, createApiClient, readCookie } from "@/lib/api";

async function failure(p: Promise<unknown>): Promise<ApiError> {
  try {
    await p;
  } catch (e) {
    return e as ApiError;
  }
  throw new Error("expected the request to fail");
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("readCookie", () => {
  it("finds a cookie among several and decodes it", () => {
    expect(readCookie("ag_csrf", "a=1; ag_csrf=abc%2Fdef; b=2")).toBe("abc/def");
  });
  it("returns null when missing and does not match prefixes", () => {
    expect(readCookie("ag_csrf", "ag_csrf_old=1; x=2")).toBeNull();
    expect(readCookie("ag_csrf", "")).toBeNull();
  });
  it("keeps '=' characters inside values", () => {
    expect(readCookie("t", "t=a=b=")).toBe("a=b=");
  });
});

describe("createApiClient", () => {
  it("sends the CSRF header on state-changing requests only", async () => {
    const fetchImpl = vi.fn(async () => jsonResponse(200, { ok: true }));
    const request = createApiClient({ fetchImpl, getCookies: () => "ag_csrf=tok123" });
    await request("/me");
    await request("/classrooms", { json: { name: "A" } });
    await request("/documents/1", { method: "DELETE" });
    const calls = fetchImpl.mock.calls as unknown as [string, RequestInit][];
    const headers = calls.map(([, init]) => init.headers as Record<string, string>);
    expect(calls[0][0]).toBe("/api/v1/me");
    expect(calls[0][1].method).toBe("GET");
    expect(headers[0]["X-CSRF-Token"]).toBeUndefined();
    expect(calls[1][1].method).toBe("POST");
    expect(headers[1]["X-CSRF-Token"]).toBe("tok123");
    expect(headers[1]["Content-Type"]).toBe("application/json");
    expect(calls[1][1].body).toBe('{"name":"A"}');
    expect(headers[2]["X-CSRF-Token"]).toBe("tok123");
    expect(calls.every(([, init]) => init.credentials === "same-origin")).toBe(true);
  });

  it("turns structured API errors into ApiError", async () => {
    const fetchImpl = vi.fn(async () =>
      jsonResponse(409, { error: { code: "DUPLICATE_DOCUMENT", message: "dup", details: { existing_document_id: "d1" }, request_id: "r1" } }),
    );
    const request = createApiClient({ fetchImpl, getCookies: () => "" });
    const err = await failure(request("/documents/paste", { json: { text: "x" } }));
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(409);
    expect(err.code).toBe("DUPLICATE_DOCUMENT");
    expect(err.details).toEqual({ existing_document_id: "d1" });
    expect(err.requestId).toBe("r1");
  });

  it("handles non-JSON error bodies", async () => {
    const fetchImpl = vi.fn(async () => new Response("<html>Bad gateway</html>", { status: 502 }));
    const err = await failure(createApiClient({ fetchImpl, getCookies: () => "" })("/me"));
    expect(err.code).toBe("SERVER_UNAVAILABLE");
    expect(err.status).toBe(502);
  });

  it("reports network failures without inventing a response", async () => {
    const fetchImpl = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    const err = await failure(createApiClient({ fetchImpl, getCookies: () => "" })("/me"));
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("NETWORK_ERROR");
    expect(err.status).toBe(0);
  });

  it("returns undefined for 204 responses", async () => {
    const fetchImpl = vi.fn(async () => new Response(null, { status: 204 }));
    const out = await createApiClient({ fetchImpl, getCookies: () => "" })("/auth/logout", { method: "POST" });
    expect(out).toBeUndefined();
  });
});
