/**
 * Client-side file checks done before an upload starts. The server validates everything again; these
 * checks only spare the user a long upload that would be refused (production-readiness audit, B1).
 */

/** True when the file is larger than the installation's limit. Unknown limit: never block. */
export function exceedsUploadLimit(size: number, maxBytes: number | null | undefined): boolean {
  return typeof maxBytes === "number" && maxBytes > 0 && size > maxBytes;
}
