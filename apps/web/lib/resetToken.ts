/** Token from the link fragment (#token=…). The fragment is never sent to the server or in Referer headers. */
export function tokenFromHash(hash: string): string | null {
  const m = /(?:^#?|&)token=([^&]+)/.exec(hash.startsWith("#") ? hash.slice(1) : hash);
  if (!m) return null;
  try {
    const token = decodeURIComponent(m[1]);
    return /^[A-Za-z0-9_-]{16,128}$/.test(token) ? token : null;
  } catch {
    return null;
  }
}
