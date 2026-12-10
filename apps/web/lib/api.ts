import type { ErrorBody } from "./types";

export const API_BASE = "/api/v1";
export const CSRF_COOKIE = "ag_csrf";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  readonly requestId: string | null;

  constructor(status: number, body: Partial<ErrorBody>) {
    super(body.message ?? `Request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.code = body.code ?? "UNKNOWN_ERROR";
    this.details = body.details ?? {};
    this.requestId = body.request_id ?? null;
  }
}

export function readCookie(name: string, cookieString: string): string | null {
  for (const part of cookieString.split(";")) {
    const [k, ...rest] = part.trim().split("=");
    if (k === name) return decodeURIComponent(rest.join("="));
  }
  return null;
}

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export interface RequestOptions {
  method?: string;
  json?: unknown;
  body?: BodyInit;
  signal?: AbortSignal;
}

export interface ApiClientDeps {
  fetchImpl: typeof fetch;
  getCookies: () => string;
  base?: string;
}

/** Parse an error response into an ApiError, tolerating non-JSON bodies (e.g. a proxy page). */
export async function toApiError(res: Response): Promise<ApiError> {
  let body: Partial<ErrorBody> = {};
  try {
    const data = (await res.json()) as { error?: Partial<ErrorBody> };
    body = data?.error ?? {};
  } catch {
    body = { code: res.status >= 500 ? "SERVER_UNAVAILABLE" : "UNKNOWN_ERROR" };
  }
  return new ApiError(res.status, body);
}

export function createApiClient(deps: ApiClientDeps) {
  const base = deps.base ?? API_BASE;
  return async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
    const method = (opts.method ?? (opts.json !== undefined || opts.body ? "POST" : "GET")).toUpperCase();
    const headers: Record<string, string> = { Accept: "application/json" };
    if (!SAFE_METHODS.has(method)) {
      const csrf = readCookie(CSRF_COOKIE, deps.getCookies());
      if (csrf) headers["X-CSRF-Token"] = csrf;
    }
    let body = opts.body;
    if (opts.json !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(opts.json);
    }
    let res: Response;
    try {
      res = await deps.fetchImpl(`${base}${path}`, {
        method,
        headers,
        body,
        credentials: "same-origin",
        signal: opts.signal,
      });
    } catch (e) {
      if ((e as Error)?.name === "AbortError") throw e;
      throw new ApiError(0, { code: "NETWORK_ERROR", message: "The server could not be reached." });
    }
    if (!res.ok) throw await toApiError(res);
    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  };
}

export const api = createApiClient({
  fetchImpl: (...args) => fetch(...args),
  getCookies: () => (typeof document === "undefined" ? "" : document.cookie),
});

/**
 * Upload with real byte-level progress (XMLHttpRequest exposes upload progress; fetch does not).
 * `onProgress` receives bytes sent / total as reported by the browser — never an estimate.
 */
export function uploadDocument<T>(
  file: File,
  fields: Record<string, string>,
  onProgress: (sent: number, total: number) => void,
): Promise<T> {
  return uploadFile<T>("/documents/upload", file, fields, onProgress);
}

/** Multipart upload with real byte progress (XMLHttpRequest upload events). */
export function uploadFile<T>(
  path: string,
  file: File,
  fields: Record<string, string>,
  onProgress: (sent: number, total: number) => void,
): Promise<T> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    for (const [k, v] of Object.entries(fields)) if (v) form.append(k, v);
    form.append("file", file, file.name);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}${path}`);
    xhr.withCredentials = true;
    xhr.setRequestHeader("Accept", "application/json");
    const csrf = readCookie(CSRF_COOKIE, document.cookie);
    if (csrf) xhr.setRequestHeader("X-CSRF-Token", csrf);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded, e.total);
    };
    xhr.onerror = () => reject(new ApiError(0, { code: "NETWORK_ERROR", message: "The upload was interrupted." }));
    xhr.onload = () => {
      let data: unknown = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* non-JSON response */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data as T);
      else reject(new ApiError(xhr.status, (data as { error?: ErrorBody })?.error ?? {}));
    };
    xhr.send(form);
  });
}

/**
 * Authenticated download of a server-generated file (report exports, originals). The browser
 * receives a Blob from our own origin and saves it; nothing is opened in a new window, so no
 * document content can execute in the application's origin.
 */
export async function downloadFile(path: string, fallbackName: string, init: RequestInit = {}): Promise<void> {
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) };
  const method = (init.method ?? "GET").toUpperCase();
  if (!SAFE_METHODS.has(method)) {
    const csrf = readCookie(CSRF_COOKIE, document.cookie);
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  const res = await fetch(`${API_BASE}${path}`, { ...init, method, headers, credentials: "same-origin" });
  if (!res.ok) throw await toApiError(res);
  const blob = await res.blob();
  const name = filenameFrom(res.headers.get("content-disposition")) ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export function filenameFrom(disposition: string | null): string | null {
  if (!disposition) return null;
  const star = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  if (star) {
    try {
      return sanitizeFilename(decodeURIComponent(star[1]));
    } catch {
      /* fall through */
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(disposition);
  return plain ? sanitizeFilename(plain[1]) : null;
}

export function sanitizeFilename(name: string): string {
  const cleaned = name.replace(/[\\/:*?"<>|\u0000-\u001f]/g, "_").replace(/^\.+/, "").slice(0, 120);
  return cleaned || "download";
}

/** Only http(s) URLs are ever rendered as links to sources; everything else is shown as text. */
export function safeExternalUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.toString() : null;
  } catch {
    return null;
  }
}

/**
 * Post-login destination: only a same-origin path. Rejects absolute and protocol-relative URLs,
 * backslash forms that browsers normalise to "//host" ("/\evil.example"), control characters and
 * the login page itself (Phase 5 audit: "/\evil.example" passed the previous prefix check).
 */
export function safeNextPath(next: string | null | undefined, origin = "http://app.invalid"): string {
  if (!next || !next.startsWith("/") || /[\\\u0000-\u001f\u007f]/.test(next)) return "/";
  try {
    const u = new URL(next, origin);
    if (u.origin !== new URL(origin).origin) return "/";
    if (u.pathname === "/login" || u.pathname.startsWith("/login/")) return "/";
    return `${u.pathname}${u.search}${u.hash}`;
  } catch {
    return "/";
  }
}
