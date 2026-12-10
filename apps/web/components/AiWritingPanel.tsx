"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { aiResultFinal, aiShowsNumbers, aiStatusHeadline, percent, windowLabel } from "@/lib/aiWriting";
import { languageName } from "@/lib/format";
import type { AiWritingResult } from "@/lib/types";

const POLL_MS = 1500;

/** AI-writing indication for one document. Results are probabilistic indications for human
 * review: the panel never states who wrote a text and offers no automatic action. */
export function AiWritingPanel({ documentId, enabled, onError }: {
  documentId: string;
  enabled: boolean;
  onError: (e: unknown) => void;
}) {
  const [result, setResult] = useState<AiWritingResult | null>(null);
  const [busy, setBusy] = useState(false);

  const loadDetail = useCallback(
    async (id: string) => setResult(await api<AiWritingResult>(`/ai-writing/results/${id}`)),
    [],
  );

  useEffect(() => {
    if (!enabled) return;
    api<{ items: AiWritingResult[] }>(`/documents/${documentId}/ai-writing`)
      .then((l) => (l.items[0] ? loadDetail(l.items[0].id) : setResult(null)))
      .catch(onError);
  }, [documentId, enabled, loadDetail, onError]);

  useEffect(() => {
    if (!result || aiResultFinal(result.status)) return;
    const t = setInterval(() => loadDetail(result.id).catch(onError), POLL_MS);
    return () => clearInterval(t);
  }, [result, loadDetail, onError]);

  async function request() {
    setBusy(true);
    try {
      const r = await api<AiWritingResult>(`/documents/${documentId}/ai-writing`, { method: "POST" });
      await loadDetail(r.id);
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  }

  if (!enabled) return <p className="text-sm text-slate-500">Available once processing finishes.</p>;
  return (
    <div className="space-y-3 text-sm">
      {result ? (
        <>
          <div>
            <div className="font-medium">{aiStatusHeadline(result)}</div>
            <div className="font-mono text-xs text-slate-500">
              {result.status}{result.reason_code ? ` · ${result.reason_code}` : ""}
            </div>
          </div>
          {result.explanation && <p className="text-slate-700">{result.explanation}</p>}
          {aiShowsNumbers(result.status) && result.summary && (
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
              <dt className="text-slate-500">Language</dt><dd>{languageName(result.language ?? "und")}</dd>
              <dt className="text-slate-500">Analysed words</dt>
              <dd>{result.analyzed_words} of {result.qualifying_words} qualifying</dd>
              <dt className="text-slate-500">Passages analysed</dt><dd>{result.summary.windows_analyzed}</dd>
              <dt className="text-slate-500">AI-consistent share</dt><dd>{percent(result.summary.ai_consistent_word_share)}</dd>
              <dt className="text-slate-500">Inconclusive share</dt><dd>{percent(result.summary.inconclusive_word_share)}</dd>
              <dt className="text-slate-500">Model</dt>
              <dd className="font-mono">{result.model?.map((m) => `${m.name} ${m.version}`).join(", ")}</dd>
            </dl>
          )}
          {aiShowsNumbers(result.status) && result.windows && result.windows.length > 0 && (
            <details>
              <summary className="cursor-pointer text-xs text-indigo-700">Passages ({result.windows.length})</summary>
              <ul className="mt-2 space-y-1 text-xs">
                {result.windows.map((w) => (
                  <li key={w.seq} className="flex justify-between gap-2">
                    <span>#{w.seq + 1} · {w.word_count} words · {windowLabel(w)}</span>
                    <span className="font-mono">{w.probability == null ? "—" : w.probability.toFixed(2)}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-1 text-xs text-slate-500">
                Value: calibrated probability that the passage resembles the model&apos;s AI-generated training text.
              </p>
            </details>
          )}
          <ul className="list-disc space-y-1 pl-4 text-xs text-slate-500">
            {result.limitations.map((l) => <li key={l}>{l}</li>)}
          </ul>
        </>
      ) : (
        <p className="text-slate-500">No AI-writing analysis has been requested for this document.</p>
      )}
      <button
        onClick={request}
        disabled={busy || (result != null && !aiResultFinal(result.status))}
        className="rounded border border-slate-300 px-2 py-1 text-xs hover:bg-slate-100 disabled:opacity-50"
      >
        {result ? "Run again" : "Request analysis"}
      </button>
    </div>
  );
}
