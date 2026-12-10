"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AiWritingPanel } from "@/components/AiWritingPanel";
import { JobProgress } from "@/components/JobProgress";
import { Card, ErrorNote, Shell } from "@/components/Shell";
import { api, ApiError } from "@/lib/api";
import { errorMessage, formatBytes, formatDate, isTerminal, languageName } from "@/lib/format";
import { useAuthErrorHandler, useSession } from "@/lib/useSession";
import type { Analyses, DocumentSummary, Job, Qualification, TextSlice } from "@/lib/types";

const PREVIEW_CHARS = 20000;
const POLL_MS = 1500;

export default function DocumentPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { me, logout } = useSession();
  const onAuthError = useAuthErrorHandler();
  const [doc, setDoc] = useState<DocumentSummary | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [text, setText] = useState<TextSlice | null>(null);
  const [qual, setQual] = useState<Qualification | null>(null);
  const [analyses, setAnalyses] = useState<Analyses | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fail = useCallback(
    (e: unknown) => {
      onAuthError(e);
      if (e instanceof ApiError && e.status !== 401) setError(errorMessage(e.code, e.message));
    },
    [onAuthError],
  );

  const loadDerived = useCallback(async () => {
    // Only processed documents have text; a 404 TEXT_NOT_AVAILABLE is expected otherwise.
    const [t, q] = await Promise.allSettled([
      api<TextSlice>(`/documents/${id}/text?offset=0&length=${PREVIEW_CHARS}`),
      api<Qualification>(`/documents/${id}/qualification`),
    ]);
    setText(t.status === "fulfilled" ? t.value : null);
    setQual(q.status === "fulfilled" ? q.value : null);
  }, [id]);

  useEffect(() => {
    if (!me) return;
    api<DocumentSummary>(`/documents/${id}`)
      .then((d) => {
        setDoc(d);
        setJob(d.job);
        if (d.job && isTerminal(d.job.status)) loadDerived();
      })
      .catch(fail);
    api<Analyses>(`/documents/${id}/analyses`).then(setAnalyses).catch(fail);
  }, [me, id, loadDerived, fail]);

  useEffect(() => {
    if (!job || isTerminal(job.status)) return;
    const t = setInterval(async () => {
      try {
        const j = await api<Job>(`/documents/${id}/status`);
        setJob(j);
        if (isTerminal(j.status)) {
          setDoc(await api<DocumentSummary>(`/documents/${id}`));
          loadDerived();
        }
      } catch (e) {
        fail(e);
      }
    }, POLL_MS);
    return () => clearInterval(t);
  }, [job, id, loadDerived, fail]);

  async function jobAction(action: "cancel" | "retry") {
    if (!job) return;
    try {
      setJob(await api<Job>(`/jobs/${job.id}/${action}`, { method: "POST" }));
    } catch (e) {
      fail(e);
    }
  }

  async function remove() {
    if (!doc || !window.confirm(`Delete "${doc.title}" and all derived data? This cannot be undone.`)) return;
    try {
      await api(`/documents/${id}`, { method: "DELETE" });
      router.replace("/");
    } catch (e) {
      fail(e);
    }
  }

  const v = doc?.version;
  return (
    <Shell me={me} onLogout={logout}>
      <div className="mb-6 flex items-center justify-between">
        <div>
          <Link href="/" className="text-sm text-indigo-700 hover:underline">← Documents</Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">{doc?.title ?? "Document"}</h1>
        </div>
        {doc && (
          <div className="flex gap-2 text-sm">
            {doc.source_type === "upload" && (
              <a href={`/api/v1/documents/${id}/original`} className="rounded-md border border-slate-300 px-3 py-1.5 hover:bg-slate-100">
                Download original
              </a>
            )}
            <button onClick={remove} className="rounded-md border border-red-300 px-3 py-1.5 text-red-700 hover:bg-red-50">
              Delete
            </button>
          </div>
        )}
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
      {doc && v && (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            <Card
              title="Processing"
              actions={
                <div className="flex gap-2 text-xs">
                  {job && !isTerminal(job.status) && (
                    <button onClick={() => jobAction("cancel")} className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-100">
                      Cancel
                    </button>
                  )}
                  {job && (job.status === "FAILED" || job.status === "CANCELLED") && (
                    <button onClick={() => jobAction("retry")} className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-100">
                      Retry
                    </button>
                  )}
                </div>
              }
            >
              <JobProgress job={job} />
            </Card>

            <Card title="Extracted text (preview)">
              {!text ? (
                <p className="text-sm text-slate-500">
                  {job && !isTerminal(job.status) ? "Available once processing finishes." : "No extracted text is available."}
                </p>
              ) : (
                <>
                  <p className="mb-2 text-xs text-slate-500">
                    Layer: raw extracted text · showing {text.length.toLocaleString()} of {text.total_chars.toLocaleString()} characters
                  </p>
                  <pre className="max-h-[32rem] overflow-auto whitespace-pre-wrap rounded-md bg-slate-50 p-4 font-sans text-sm leading-relaxed text-slate-800">
                    {text.text}
                  </pre>
                </>
              )}
            </Card>
          </div>

          <div className="space-y-6">
            <Card title="File">
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
                <dt className="text-slate-500">Name</dt><dd className="break-all">{v.original_filename}</dd>
                <dt className="text-slate-500">Format</dt><dd className="uppercase">{v.detected_format}</dd>
                <dt className="text-slate-500">Size</dt><dd>{formatBytes(v.size_bytes)}</dd>
                <dt className="text-slate-500">Pages</dt><dd>{v.page_count ?? "Not available"}</dd>
                <dt className="text-slate-500">Words</dt><dd>{v.word_count ?? "—"}</dd>
                <dt className="text-slate-500">Uploaded</dt><dd>{formatDate(doc.created_at)}</dd>
                <dt className="text-slate-500">SHA-256</dt><dd className="break-all font-mono text-xs">{v.sha256}</dd>
              </dl>
            </Card>

            {v.language && (
              <Card title="Language">
                <p className="text-sm">
                  {languageName(v.language.primary_language)}
                  {v.language.is_mixed && " · mixed-language document"}
                  {v.language.insufficient_text && " · insufficient text"}
                </p>
                <ul className="mt-2 text-xs text-slate-600">
                  {Object.entries(v.language.distribution).map(([k, n]) => (
                    <li key={k}>{languageName(k)}: {n} words</li>
                  ))}
                </ul>
                <p className="mt-2 text-xs text-slate-500">
                  Heuristic language identification ({v.language.method}); its confidence is not an AI-writing indicator.
                </p>
              </Card>
            )}

            {v.warnings.length > 0 && (
              <Card title={`Extraction warnings (${v.warnings.length})`}>
                <ul className="space-y-2 text-sm">
                  {v.warnings.map((w, i) => (
                    <li key={i}>
                      <span className="font-mono text-xs text-amber-800">{w.code}</span>
                      {w.page != null && <span className="text-xs text-slate-500"> · page {w.page}</span>}
                      <div className="text-xs text-slate-600">{w.message}</div>
                    </li>
                  ))}
                </ul>
              </Card>
            )}

            {qual && (
              <Card title="Qualifying text (policy)">
                <p className="text-sm">
                  <span className="font-mono text-xs">{qual.status}</span>
                </p>
                <p className="mt-1 text-xs text-slate-600">
                  {qual.qualifying_word_count} of {qual.total_word_count} words qualify under policy {qual.policy_version}.
                </p>
                {Object.keys(qual.exclusion_summary).length > 0 && (
                  <ul className="mt-2 text-xs text-slate-600">
                    {Object.entries(qual.exclusion_summary).map(([reason, n]) => (
                      <li key={reason}>{reason.replaceAll("_", " ")}: {n} words excluded</li>
                    ))}
                  </ul>
                )}
                <p className="mt-2 text-xs text-slate-500">{qual.note}</p>
              </Card>
            )}

            <Card title="AI-writing indication">
              <AiWritingPanel documentId={id} enabled={!!job && isTerminal(job.status) && !!text} onError={fail} />
            </Card>

            <Card title="Analysis engines">
              {!analyses ? (
                <p className="text-sm text-slate-500">Loading…</p>
              ) : (
                <ul className="space-y-2 text-sm">
                  {analyses.engines.map((e) => (
                    <li key={e.engine}>
                      <div className="flex items-center gap-2">
                        <span className={`h-2 w-2 rounded-full ${e.available ? "bg-emerald-500" : "bg-slate-400"}`} />
                        <span className="font-medium">{e.engine.replaceAll("_", " ")}</span>
                      </div>
                      <div className="ml-4 font-mono text-xs text-slate-700">{e.code}</div>
                      <div className="ml-4 text-xs text-slate-500">{e.reason}</div>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </div>
      )}
    </Shell>
  );
}
