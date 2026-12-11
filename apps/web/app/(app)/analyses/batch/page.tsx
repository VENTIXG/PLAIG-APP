"use client";

import { useQueryClient } from "@tanstack/react-query";
import { FileDown, UploadCloud, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button, Checkbox, cx, Empty, ErrorNote, Field, Notice, PageHeader, Panel, Pill, Select, Table, td, th, type Tone } from "@/components/ui";
import { api, ApiError, downloadFile, uploadDocument } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { exceedsUploadLimit } from "@/lib/files";
import { useAssignments, useCapabilities, useClassrooms, useLimits } from "@/lib/queries";
import { useSession } from "@/lib/session";
import type { DocumentOut, JobOut } from "@/lib/types";

type State = "waiting" | "uploading" | "processing" | "analysing" | "done" | "failed" | "cancelled";
interface Item {
  key: string;
  file: File;
  state: State;
  sent: number;
  doc?: DocumentOut;
  error?: unknown;
  localDuplicate: boolean;
  existingId?: string;
  analyses?: { engine: string; ok: boolean; error?: unknown }[];
}
type Filter = "all" | "active" | "done" | "failed";

const ACTIVE: State[] = ["waiting", "uploading", "processing", "analysing"];

export default function BatchPage() {
  const t = useT();
  const f = useFormat();
  const qc = useQueryClient();
  const { prefs } = useSession();
  const caps = useCapabilities();
  const maxUpload = useLimits().data?.max_upload_bytes;
  const classrooms = useClassrooms(false);
  const [classroomId, setClassroomId] = useState("");
  const [assignmentId, setAssignmentId] = useState("");
  const assignments = useAssignments(classroomId || undefined);
  const [items, setItems] = useState<Item[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [running, setRunning] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [exportError, setExportError] = useState<unknown>(null);
  const [engines, setEngines] = useState<Set<string> | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const itemsRef = useRef(items);
  itemsRef.current = items;

  const simOk = !!caps.data?.find((c) => c.code.startsWith("SIMILARITY"))?.available;
  const aiOk = !!caps.data?.find((c) => c.category === "ai_writing")?.available;
  const intOk = !!caps.data?.find((c) => c.category === "integrity")?.available;
  const chosen = engines ?? new Set((prefs?.default_analyses ?? ["similarity"]).filter((e) => (e === "similarity" ? simOk : e === "ai_writing" ? aiOk : e === "integrity" ? intOk : false)));

  const chosenRef = useRef(chosen);
  chosenRef.current = chosen;
  const patch = useCallback((key: string, p: Partial<Item>) => setItems((xs) => xs.map((x) => (x.key === key ? { ...x, ...p } : x))), []);

  function add(fileList: FileList | File[]) {
    // copy now: a FileList is live and is emptied when the input is reset after this call
    const files = Array.from(fileList);
    setItems((xs) => {
      const out = [...xs];
      for (const file of files) {
        const sig = `${file.name}|${file.size}`;
        const dup = out.some((x) => `${x.file.name}|${x.file.size}` === sig);
        out.push({ key: `${sig}|${crypto.randomUUID()}`, file, state: "waiting", sent: 0, localDuplicate: dup });
      }
      return out;
    });
  }

  async function uploadOne(it: Item, allowDuplicate = false) {
    if (exceedsUploadLimit(it.file.size, maxUpload)) {
      // refused before sending: the server would reject it after the whole file had been uploaded
      patch(it.key, { state: "failed", error: new ApiError(413, { code: "FILE_TOO_LARGE", details: { max_bytes: maxUpload } }) });
      return;
    }
    patch(it.key, { state: "uploading", sent: 0, error: undefined });
    try {
      const doc = await uploadDocument<DocumentOut>(
        it.file,
        {
          ...(classroomId ? { classroom_id: classroomId } : {}),
          ...(assignmentId ? { assignment_id: assignmentId } : {}),
          ...(allowDuplicate ? { allow_duplicate: "true" } : {}),
        },
        (sent) => patch(it.key, { sent }),
      );
      patch(it.key, { state: "processing", doc, existingId: undefined });
    } catch (e) {
      const existing = e instanceof ApiError && e.code === "DUPLICATE_DOCUMENT" ? (e.details.existing_document_id as string | undefined) : undefined;
      patch(it.key, { state: "failed", error: e, existingId: existing });
    }
  }

  async function startAll() {
    setRunning(true);
    // one upload at a time keeps server load predictable; processing runs in parallel on the server
    for (const it of itemsRef.current.filter((x) => x.state === "waiting")) {
      await uploadOne(it);
    }
    setRunning(false);
  }

  // poll documents that are being processed; then request the chosen analyses once
  useEffect(() => {
    const timer = setInterval(async () => {
      const active = itemsRef.current.filter((x) => x.state === "processing" && x.doc);
      for (const it of active) {
        try {
          const doc = await api<DocumentOut>(`/documents/${it.doc!.id}`);
          const ps = doc.version.processing_status;
          const js = doc.job?.status;
          if (js === "CANCELLED") patch(it.key, { doc, state: "cancelled" });
          else if (ps === "failed" || js === "FAILED") patch(it.key, { doc, state: "failed", error: new ApiError(422, { code: doc.job?.error?.code ?? "PROCESSING_FAILED", message: t.wizard.failed }) });
          else if (ps === "processed" || ps === "partial") {
            patch(it.key, { doc, state: "analysing" });
            void requestAnalyses(it.key, doc.id);
          } else patch(it.key, { doc });
        } catch {
          /* transient; next tick retries */
        }
      }
    }, 2000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function requestAnalyses(key: string, id: string) {
    const chosen = chosenRef.current;
    const calls: [string, () => Promise<unknown>][] = [];
    if (chosen.has("similarity")) calls.push(["similarity", () => api(`/documents/${id}/similarity`, { method: "POST", json: {} })]);
    if (chosen.has("ai_writing")) calls.push(["ai_writing", () => api(`/documents/${id}/ai-writing`, { method: "POST" })]);
    if (chosen.has("integrity")) calls.push(["integrity", () => api(`/documents/${id}/integrity`, { method: "POST" })]);
    const res = await Promise.allSettled(calls.map(([, fn]) => fn()));
    const analyses = res.map((r, i) => ({ engine: calls[i][0], ok: r.status === "fulfilled", error: r.status === "rejected" ? r.reason : undefined }));
    patch(key, { state: analyses.every((a) => a.ok) ? "done" : "failed", analyses, error: analyses.find((a) => !a.ok)?.error });
    void qc.invalidateQueries({ queryKey: ["documents"] });
  }

  async function cancel(it: Item) {
    if (!it.doc?.job) return patch(it.key, { state: "cancelled" });
    try {
      await api<JobOut>(`/jobs/${it.doc.job.id}/cancel`, { method: "POST" });
    } catch (e) {
      patch(it.key, { error: e });
    }
  }
  async function retry(it: Item) {
    if (it.doc?.job && (it.doc.job.status === "FAILED" || it.doc.job.status === "CANCELLED")) {
      try {
        const job = await api<JobOut>(`/jobs/${it.doc.job.id}/retry`, { method: "POST" });
        patch(it.key, { state: "processing", error: undefined, doc: { ...it.doc, job } });
      } catch (e) {
        patch(it.key, { error: e });
      }
    } else if (it.doc && it.analyses) {
      patch(it.key, { state: "analysing", error: undefined });
      void requestAnalyses(it.key, it.doc.id);
    } else void uploadOne(it);
  }

  const counts = useMemo(
    () => ({
      done: items.filter((x) => x.state === "done").length,
      failed: items.filter((x) => x.state === "failed" || x.state === "cancelled").length,
      active: items.filter((x) => ACTIVE.includes(x.state) && x.state !== "waiting").length,
      waiting: items.filter((x) => x.state === "waiting").length,
    }),
    [items],
  );
  const shown = items.filter((x) =>
    filter === "all" ? true : filter === "active" ? ACTIVE.includes(x.state) : filter === "done" ? x.state === "done" : x.state === "failed" || x.state === "cancelled",
  );
  const exportable = items.filter((x) => x.doc && selected.has(x.key));

  const stateTone: Record<State, Tone> = { waiting: "neutral", uploading: "busy", processing: "busy", analysing: "busy", done: "ok", failed: "error", cancelled: "off" };
  const stateLabel: Record<State, string> = {
    waiting: t.batch.waiting,
    uploading: t.batch.uploading,
    processing: t.batch.processing,
    analysing: t.batch.analysing,
    done: t.batch.done,
    failed: t.batch.failed,
    cancelled: t.status.CANCELLED,
  };

  return (
    <>
      <PageHeader title={t.batch.title} intro={t.batch.intro} />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
        <Panel title={t.batch.settings}>
          <div className="flex flex-col gap-4">
            <Field label={t.wizard.classroom} optional>
              <Select value={classroomId} disabled={running} onChange={(e) => (setClassroomId(e.target.value), setAssignmentId(""))}>
                <option value="">{t.wizard.noClassroom}</option>
                {classrooms.data?.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label={t.wizard.assignment} optional>
              <Select value={assignmentId} disabled={!classroomId || running} onChange={(e) => setAssignmentId(e.target.value)}>
                <option value="">{t.wizard.noAssignment}</option>
                {assignments.data?.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.title}
                  </option>
                ))}
              </Select>
            </Field>
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-1 text-[0.8125rem] font-medium text-ink-2">{t.wizard.stepAnalyses}</legend>
              {(
                [
                  ["similarity", t.wizard.simOption, simOk],
                  ["ai_writing", t.wizard.aiOption, aiOk],
                  ["integrity", t.wizard.integrityOption, intOk],
                ] as const
              ).map(([k, label, ok]) => (
                <Checkbox
                  key={k}
                  label={label}
                  disabled={!ok || running}
                  hint={ok ? undefined : t.app.notAvailable}
                  checked={chosen.has(k)}
                  onChange={(e) => {
                    const n = new Set(chosen);
                    if (e.target.checked) n.add(k);
                    else n.delete(k);
                    setEngines(n);
                  }}
                />
              ))}
            </fieldset>
            <div
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                if (e.dataTransfer.files?.length) add(e.dataTransfer.files);
              }}
              className="rounded-[var(--radius-panel)] border-2 border-dashed border-line-strong bg-surface-2 px-4 py-6 text-center text-sm"
            >
              <UploadCloud aria-hidden className="mx-auto mb-2 size-5 text-ink-3" />
              <Button size="sm" onClick={() => input.current?.click()}>
                {t.batch.addFiles}
              </Button>
              <input
                ref={input}
                type="file"
                multiple
                className="sr-only"
                tabIndex={-1}
                aria-hidden
                aria-label={t.batch.addFiles}
                accept=".pdf,.docx,.txt,.rtf"
                onChange={(e) => {
                  if (e.target.files?.length) add(e.target.files);
                  e.target.value = "";
                }}
              />
            </div>
            <Button variant="primary" loading={running} disabled={!counts.waiting || chosen.size === 0} onClick={() => void startAll()}>
              {fmt(t.batch.startAll, { n: counts.waiting })}
            </Button>
          </div>
        </Panel>

        <Panel
          title={t.batch.queue}
          description={items.length ? fmt(t.batch.summary, { done: counts.done, failed: counts.failed, active: counts.active }) : undefined}
          actions={
            <Button
              size="sm"
              icon={<FileDown aria-hidden className="size-4" />}
              disabled={exportable.length === 0}
              onClick={async () => {
                setExportError(null);
                try {
                  await downloadFile("/exports/documents", "documents.csv", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ document_ids: exportable.map((x) => x.doc!.id), format: "csv" }),
                  });
                } catch (e) {
                  setExportError(e);
                }
              }}
            >
              {t.batch.exportSelected}
            </Button>
          }
        >
          {items.length === 0 ? (
            <Empty title={t.batch.empty} />
          ) : (
            <>
              <div role="group" aria-label={t.app.filter} className="mb-3 flex flex-wrap gap-1.5">
                {(
                  [
                    ["all", t.batch.filterAll, items.length],
                    ["active", t.batch.filterActive, counts.active + counts.waiting],
                    ["done", t.batch.filterDone, counts.done],
                    ["failed", t.batch.filterFailed, counts.failed],
                  ] as const
                ).map(([k, label, n]) => (
                  <Button key={k} size="sm" variant={filter === k ? "primary" : "secondary"} aria-pressed={filter === k} onClick={() => setFilter(k)}>
                    {label} <span className="tabular">({n})</span>
                  </Button>
                ))}
              </div>
              {counts.failed > 0 && counts.done > 0 && <Notice tone="warn" className="mb-3">{t.batch.partialFailure}</Notice>}
              {exportError != null && <ErrorNote className="mb-3" error={exportError} />}
              <Table caption={t.batch.queue}>
                <thead>
                  <tr>
                    <th className={th}>
                      <span className="sr-only">{t.batch.select}</span>
                    </th>
                    <th className={th}>{t.batch.file}</th>
                    <th className={`${th} text-right`}>{t.batch.size}</th>
                    <th className={th}>{t.batch.state}</th>
                    <th className={th}>
                      <span className="sr-only">{t.app.actions}</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((it) => (
                    <tr key={it.key}>
                      <td className={td}>
                        <input
                          type="checkbox"
                          aria-label={`${t.batch.select}: ${it.file.name}`}
                          disabled={!it.doc}
                          checked={selected.has(it.key)}
                          onChange={(e) => {
                            const n = new Set(selected);
                            if (e.target.checked) n.add(it.key);
                            else n.delete(it.key);
                            setSelected(n);
                          }}
                        />
                      </td>
                      <td className={`${td} max-w-[20rem]`}>
                        <span className="block truncate" title={it.file.name}>
                          {it.file.name}
                        </span>
                        {it.localDuplicate && <span className="text-xs text-warn">{t.batch.duplicateWarning}</span>}
                        {it.existingId && (
                          <span className="block text-xs">
                            {t.batch.serverDuplicate} · <Link href={`/documents/${it.existingId}`}>{t.wizard.openExisting}</Link> ·{" "}
                            <button type="button" className="underline" onClick={() => void uploadOne(it, true)}>
                              {t.wizard.allowDuplicate}
                            </button>
                          </span>
                        )}
                        {it.state === "failed" && !it.existingId && it.error != null && <ErrorNote className="mt-1" error={it.error} />}
                      </td>
                      <td className={`${td} tabular text-right whitespace-nowrap`}>{f.bytes(it.file.size)}</td>
                      <td className={td}>
                        <Pill tone={stateTone[it.state]}>{stateLabel[it.state]}</Pill>
                        {it.state === "uploading" && (
                          <progress className="mt-1.5 block h-1 w-28 accent-[var(--accent)]" value={it.sent} max={it.file.size} aria-label={t.batch.uploading} />
                        )}
                        {it.state === "processing" && it.doc?.job && (
                          <span className="tabular mt-1 block text-xs text-ink-3">
                            {fmt(t.stages.stageOf, { n: it.doc.job.progress.stages_completed, total: it.doc.job.progress.stages_total })}
                          </span>
                        )}
                      </td>
                      <td className={cx(td, "text-right whitespace-nowrap")}>
                        {it.doc && (it.state === "done" || it.state === "analysing" || it.state === "failed") && (
                          <Link href={`/documents/${it.doc.id}`} className="mr-2 text-sm">
                            {t.batch.report}
                          </Link>
                        )}
                        {it.state === "processing" && (
                          <Button size="sm" variant="ghost" onClick={() => void cancel(it)}>
                            {t.batch.cancel}
                          </Button>
                        )}
                        {(it.state === "failed" || it.state === "cancelled") && !it.existingId && (
                          <Button size="sm" variant="ghost" onClick={() => void retry(it)}>
                            {t.batch.retry}
                          </Button>
                        )}
                        {it.state === "waiting" && (
                          <Button
                            size="sm"
                            variant="ghost"
                            aria-label={`${t.wizard.remove}: ${it.file.name}`}
                            icon={<X aria-hidden className="size-4" />}
                            onClick={() => setItems((xs) => xs.filter((x) => x.key !== it.key))}
                          />
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </>
          )}
        </Panel>
      </div>
    </>
  );
}
