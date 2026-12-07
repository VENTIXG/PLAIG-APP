"use client";

import { useState } from "react";
import { api, ApiError, uploadDocument } from "@/lib/api";
import { errorMessage, formatBytes } from "@/lib/format";
import type { DocumentSummary } from "@/lib/types";
import { Card, ErrorNote } from "./Shell";

const ACCEPT = ".pdf,.docx,.txt,.rtf,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,application/rtf";

export function UploadPanel({ onCreated }: { onCreated: (doc: DocumentSummary) => void }) {
  const [mode, setMode] = useState<"file" | "paste">("file");
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [sent, setSent] = useState<{ loaded: number; total: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  async function submit(e: React.FormEvent, allowDuplicate = false) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const fields: Record<string, string> = { title, ...(allowDuplicate ? { allow_duplicate: "true" } : {}) };
      const doc =
        mode === "file"
          ? await uploadDocument<DocumentSummary>(file!, fields, (loaded, total) => setSent({ loaded, total }))
          : await api<DocumentSummary>("/documents/paste", {
              json: { text, title: title || undefined, allow_duplicate: allowDuplicate },
            });
      onCreated(doc);
      setFile(null);
      setText("");
      setTitle("");
      (e.target as HTMLFormElement).reset?.();
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, { code: "UNKNOWN_ERROR" }));
    } finally {
      setBusy(false);
      setSent(null);
    }
  }

  const canSubmit = !busy && (mode === "file" ? !!file : text.trim().length > 0);

  return (
    <Card
      title="Add a document"
      actions={
        <div className="flex rounded-md bg-slate-100 p-0.5 text-xs">
          {(["file", "paste"] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => setMode(m)}
              className={`rounded px-3 py-1 ${mode === m ? "bg-white shadow-sm" : "text-slate-600"}`}
            >
              {m === "file" ? "Upload file" : "Paste text"}
            </button>
          ))}
        </div>
      }
    >
      <form onSubmit={(e) => submit(e)} className="space-y-4">
        <label className="block text-sm">
          <span className="text-slate-700">Title (optional)</span>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={300}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </label>
        {mode === "file" ? (
          <label className="block text-sm">
            <span className="text-slate-700">File (PDF, DOCX, TXT or RTF)</span>
            <input
              type="file"
              accept={ACCEPT}
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="mt-1 block w-full text-sm file:mr-3 file:rounded-md file:border-0 file:bg-slate-100 file:px-3 file:py-2"
            />
            {file && <span className="mt-1 block text-xs text-slate-500">{file.name} · {formatBytes(file.size)}</span>}
          </label>
        ) : (
          <label className="block text-sm">
            <span className="text-slate-700">Text</span>
            <textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={8}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm"
            />
          </label>
        )}
        {sent && (
          <div className="text-xs text-slate-600">
            Uploading {formatBytes(sent.loaded)} of {formatBytes(sent.total)}
            <div className="mt-1 h-1.5 overflow-hidden rounded bg-slate-100">
              <div className="h-full bg-indigo-500" style={{ width: `${Math.round((sent.loaded / sent.total) * 100)}%` }} />
            </div>
          </div>
        )}
        {error && (
          <ErrorNote>
            {errorMessage(error.code, error.message)}
            {error.code === "DUPLICATE_DOCUMENT" && (
              <button type="button" className="ml-2 underline" onClick={(e) => submit(e as unknown as React.FormEvent, true)}>
                Upload anyway
              </button>
            )}
          </ErrorNote>
        )}
        <button
          type="submit"
          disabled={!canSubmit}
          className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {busy ? "Submitting…" : mode === "file" ? "Upload" : "Submit text"}
        </button>
      </form>
    </Card>
  );
}
