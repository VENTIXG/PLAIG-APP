import type { AiResultStatus, AiWindow, AiWritingResult } from "./types";

/** Statuses after which the result no longer changes. */
export function aiResultFinal(status: AiResultStatus): boolean {
  return status !== "queued" && status !== "running";
}

/** Plain-language headline. Never states that a text was written by AI or by a person. */
export function aiStatusHeadline(r: Pick<AiWritingResult, "status" | "summary">): string {
  switch (r.status) {
    case "queued":
    case "running":
      return "Analysis in progress";
    case "available":
      return r.summary?.document_indication === "ai_consistent_passages_found"
        ? "Passages with AI-consistent characteristics — review needed"
        : "No passage reached the AI-consistent threshold";
    case "inconclusive":
      return "Inconclusive — no indication either way";
    case "unsupported_language":
      return "Language not supported";
    case "text_too_short":
      return "Not enough text for an estimate";
    case "insufficient_data":
      return "No validated model for this text (insufficient data)";
    case "model_unavailable":
      return "No validated model available";
    case "failed":
      return "Analysis failed";
    case "cancelled":
      return "Analysis cancelled";
  }
}

/** Numbers are shown only for analysed results; every other status shows no figure. */
export function aiShowsNumbers(status: AiResultStatus): boolean {
  return status === "available" || status === "inconclusive";
}

export function percent(x: number | null | undefined): string {
  if (x == null || !Number.isFinite(x)) return "—";
  return `${Math.round(x * 100)}%`;
}

const LABELS: Record<AiWindow["label"], string> = {
  ai_consistent: "AI-consistent characteristics",
  inconclusive: "Inconclusive",
  not_flagged: "Not flagged",
  excluded: "Not analysed",
  not_reported: "Not reported (below the reporting threshold)",
};

export function windowLabel(w: Pick<AiWindow, "label" | "excluded_reason">): string {
  return w.label === "excluded" && w.excluded_reason
    ? `${LABELS.excluded} (${w.excluded_reason.replaceAll("_", " ")})`
    : LABELS[w.label];
}
