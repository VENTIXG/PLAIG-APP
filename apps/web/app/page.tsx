"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { CapabilityPanel } from "@/components/CapabilityPanel";
import { Card, ErrorNote, Shell } from "@/components/Shell";
import { StatusBadge } from "@/components/StatusBadge";
import { UploadPanel } from "@/components/UploadPanel";
import { api, ApiError } from "@/lib/api";
import { errorMessage, formatBytes, formatDate, isTerminal, languageName } from "@/lib/format";
import { useAuthErrorHandler, useSession } from "@/lib/useSession";
import type { Capability, DocumentList, DocumentSummary } from "@/lib/types";

const POLL_MS = 2000;

export default function HomePage() {
  const { me, error: sessionError, logout } = useSession();
  const onAuthError = useAuthErrorHandler();
  const [docs, setDocs] = useState<DocumentList | null>(null);
  const [caps, setCaps] = useState<Capability[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setDocs(await api<DocumentList>("/documents?limit=100"));
    } catch (e) {
      onAuthError(e);
      if (e instanceof ApiError) setError(errorMessage(e.code, e.message));
    }
  }, [onAuthError]);

  useEffect(() => {
    if (!me) return;
    load();
    api<Capability[]>("/system/capabilities").then(setCaps).catch(onAuthError);
  }, [me, load, onAuthError]);

  // Poll only while some job is still queued or running.
  const pending = docs?.items.some((d) => d.job && !isTerminal(d.job.status)) ?? false;
  useEffect(() => {
    if (!pending) return;
    const t = setInterval(load, POLL_MS);
    return () => clearInterval(t);
  }, [pending, load]);

  async function remove(doc: DocumentSummary) {
    if (!window.confirm(`Delete "${doc.title}" and all of its derived data? This cannot be undone.`)) return;
    try {
      await api(`/documents/${doc.id}`, { method: "DELETE" });
      await load();
    } catch (e) {
      onAuthError(e);
      if (e instanceof ApiError) setError(errorMessage(e.code, e.message));
    }
  }

  return (
    <Shell me={me} onLogout={logout}>
      {sessionError && <ErrorNote>{errorMessage(sessionError.code, sessionError.message)}</ErrorNote>}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <UploadPanel onCreated={() => load()} />
          <Card title={`Documents${docs ? ` (${docs.total})` : ""}`}>
            {error && <ErrorNote>{error}</ErrorNote>}
            {!docs ? (
              <p className="text-sm text-slate-500">Loading…</p>
            ) : docs.items.length === 0 ? (
              <p className="text-sm text-slate-500">No documents yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="text-xs uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="py-2 pr-3 font-medium">Title</th>
                      <th className="py-2 pr-3 font-medium">Format</th>
                      <th className="py-2 pr-3 font-medium">Words</th>
                      <th className="py-2 pr-3 font-medium">Language</th>
                      <th className="py-2 pr-3 font-medium">Status</th>
                      <th className="py-2 pr-3 font-medium">Added</th>
                      <th className="py-2" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {docs.items.map((d) => (
                      <tr key={d.id}>
                        <td className="max-w-[16rem] py-2 pr-3">
                          <Link href={`/documents/${d.id}`} className="font-medium text-indigo-700 hover:underline">
                            {d.title}
                          </Link>
                          <div className="truncate text-xs text-slate-500">
                            {d.version.original_filename} · {formatBytes(d.version.size_bytes)}
                          </div>
                        </td>
                        <td className="py-2 pr-3 uppercase">{d.version.detected_format}</td>
                        <td className="py-2 pr-3 tabular-nums">{d.version.word_count ?? "—"}</td>
                        <td className="py-2 pr-3">{languageName(d.version.language?.primary_language)}</td>
                        <td className="py-2 pr-3">
                          <StatusBadge status={d.job?.status} />
                        </td>
                        <td className="py-2 pr-3 text-xs text-slate-500">{formatDate(d.created_at)}</td>
                        <td className="py-2 text-right">
                          <button onClick={() => remove(d)} className="text-xs text-red-700 hover:underline">
                            Delete
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
        <div className="space-y-6">
          <CapabilityPanel capabilities={caps} />
        </div>
      </div>
    </Shell>
  );
}
