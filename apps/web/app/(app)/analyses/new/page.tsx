"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Check, ClipboardPaste, FileText, FolderOpen, UploadCloud } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { JobStages } from "@/components/JobStages";
import { Button, Checkbox, cx, ErrorNote, Facts, Field, Input, LinkButton, Loading, Notice, PageHeader, Panel, Pill, Select, Textarea } from "@/components/ui";
import { api, ApiError, uploadDocument } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { exceedsUploadLimit } from "@/lib/files";
import { useAssignments, useCapabilities, useClassrooms, useDocument, useDocuments, useLimits, useRepositories, useStudents } from "@/lib/queries";
import { useSession } from "@/lib/session";
import type { DocumentOut } from "@/lib/types";

type Mode = "upload" | "paste" | "existing";
type Engine = "similarity" | "ai_writing" | "integrity" | "translated";
type RunState = { state: "idle" | "running" | "done" | "error"; error?: unknown; resultLabel?: string };

const STEPS = ["stepInput", "stepAnalyses", "stepScope", "stepReview", "stepStart"] as const;

export default function NewAnalysisPage() {
  const t = useT();
  const f = useFormat();
  const qc = useQueryClient();
  const { prefs, me } = useSession();
  const caps = useCapabilities();
  const limits = useLimits();
  const maxUpload = limits.data?.max_upload_bytes;
  const repos = useRepositories();
  const classrooms = useClassrooms(false);
  const existingDocs = useDocuments({ limit: 200 });

  const [step, setStep] = useState(0);
  const [mode, setMode] = useState<Mode>("upload");
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [existingId, setExistingId] = useState("");
  const [engines, setEngines] = useState<Set<Engine>>(new Set());
  const [classroomId, setClassroomId] = useState("");
  const [assignmentId, setAssignmentId] = useState("");
  const [studentId, setStudentId] = useState("");
  const [repoIds, setRepoIds] = useState<Set<string> | null>(null);
  const [stepError, setStepError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  // start state
  const [started, setStarted] = useState(false);
  const [upload, setUpload] = useState<{ sent: number; total: number } | null>(null);
  const [startError, setStartError] = useState<unknown>(null);
  const [docId, setDocId] = useState<string | null>(null);
  const [runs, setRuns] = useState<Partial<Record<Engine, RunState>>>({});
  const doc = useDocument(docId ?? undefined);
  const requested = useRef(false);

  const assignments = useAssignments(classroomId || undefined);
  const students = useStudents(classroomId || undefined);

  const capList = useMemo(() => caps.data ?? [], [caps.data]);
  const capOf = (pred: (c: { code: string; category: string }) => boolean) => capList.find(pred);
  const aiCap = capOf((c) => c.category === "ai_writing");
  const simCap = capOf((c) => c.category === "similarity" && c.code.startsWith("SIMILARITY"));
  const trCap = capOf((c) => c.code.startsWith("TRANSLATED"));
  const integCap = capOf((c) => c.category === "integrity");
  const availability: Record<Engine, { ok: boolean; reason: string }> = {
    similarity: { ok: !!simCap?.available, reason: simCap?.detail ?? "" },
    ai_writing: { ok: !!aiCap?.available, reason: aiCap?.detail ?? "" },
    integrity: { ok: !!integCap?.available, reason: integCap?.detail ?? "" },
    translated: { ok: !!trCap?.available, reason: trCap?.detail ?? t.translated.unavailable },
  };

  // defaults from the user's stored preferences, limited to what is available
  useEffect(() => {
    if (!caps.data || engines.size) return;
    const wanted = (prefs?.default_analyses ?? ["similarity"]) as Engine[];
    setEngines(new Set(wanted.filter((e) => availability[e]?.ok)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [caps.data, prefs]);
  const repoList = repos.data?.items.filter((r) => r.status === "active") ?? [];
  const selectedRepos = repoIds ?? new Set(prefs?.default_repository_ids?.length ? prefs.default_repository_ids : repoList.map((r) => r.id));

  useEffect(() => {
    heading.current?.focus();
  }, [step]);

  function validate(i: number): string | null {
    if (i === 0) {
      if (mode === "upload" && !file) return t.wizard.browse;
      if (mode === "upload" && file && exceedsUploadLimit(file.size, maxUpload))
        return fmt(t.wizard.tooLarge, { size: f.bytes(file.size), max: f.bytes(maxUpload ?? 0) });
      if (mode === "paste" && !text.trim()) return t.wizard.pasteLabel;
      if (mode === "existing" && !existingId) return t.wizard.chooseExisting;
    }
    if (i === 1 && engines.size === 0) return t.wizard.selectOne;
    return null;
  }

  function go(i: number) {
    for (let k = step; k < i; k++) {
      const err = validate(k);
      if (err) {
        setStepError(err);
        return;
      }
    }
    setStepError(null);
    setStep(i);
  }

  const processedDocs = existingDocs.data?.items.filter((d) => ["processed", "partial"].includes(d.version.processing_status)) ?? [];

  async function start(allowDuplicate = false) {
    setStarted(true);
    setStartError(null);
    setRuns({});
    requested.current = false;
    if (mode === "existing") {
      setDocId(existingId);
      return;
    }
    const scope: Record<string, string> = {};
    if (classroomId) scope.classroom_id = classroomId;
    if (assignmentId) scope.assignment_id = assignmentId;
    if (studentId) scope.student_id = studentId;
    try {
      let created: DocumentOut;
      if (mode === "upload" && file) {
        created = await uploadDocument<DocumentOut>(
          file,
          { ...scope, title: title.trim(), ...(allowDuplicate ? { allow_duplicate: "true" } : {}) },
          (sent, total) => setUpload({ sent, total }),
        );
      } else {
        created = await api<DocumentOut>("/documents/paste", {
          method: "POST",
          json: { text, title: title.trim() || undefined, ...scope, allow_duplicate: allowDuplicate },
        });
      }
      qc.setQueryData(["document", created.id], created);
      void qc.invalidateQueries({ queryKey: ["documents"] });
      setDocId(created.id);
    } catch (e) {
      setStartError(e);
    }
  }

  // once processed, request each selected analysis independently
  useEffect(() => {
    const d = doc.data;
    if (!d || requested.current) return;
    const ps = d.version.processing_status;
    if (ps !== "processed" && ps !== "partial") return;
    requested.current = true;
    const id = d.id;
    const run = async (e: Engine, fn: () => Promise<string | undefined>) => {
      setRuns((r) => ({ ...r, [e]: { state: "running" } }));
      try {
        const label = await fn();
        setRuns((r) => ({ ...r, [e]: { state: "done", resultLabel: label } }));
      } catch (err) {
        setRuns((r) => ({ ...r, [e]: { state: "error", error: err } }));
      }
    };
    if (engines.has("similarity"))
      void run("similarity", async () => {
        const ids = [...selectedRepos];
        const r = await api<{ status: string }>(`/documents/${id}/similarity`, {
          method: "POST",
          json: { search_repositories: ids.length > 0, repository_ids: ids.length ? ids : null },
        });
        return r.status;
      });
    if (engines.has("ai_writing"))
      void run("ai_writing", async () => (await api<{ status: string }>(`/documents/${id}/ai-writing`, { method: "POST" })).status);
    if (engines.has("integrity"))
      void run("integrity", async () => {
        await api(`/documents/${id}/integrity`, { method: "POST" });
        return "COMPLETED";
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc.data]);

  const dup = startError instanceof ApiError && startError.code === "DUPLICATE_DOCUMENT" ? (startError.details.existing_document_id as string | undefined) : undefined;
  const d = doc.data;
  const procFailed = d && (d.version.processing_status === "failed" || d.job?.status === "FAILED");
  const allRequested = d && [...engines].every((e) => runs[e]?.state === "done" || runs[e]?.state === "error");

  const engineRows: { id: Engine; label: string; help: string }[] = [
    { id: "similarity", label: t.wizard.simOption, help: t.wizard.simOptionHelp },
    { id: "ai_writing", label: t.wizard.aiOption, help: t.wizard.aiOptionHelp },
    { id: "integrity", label: t.wizard.integrityOption, help: t.wizard.integrityOptionHelp },
    { id: "translated", label: t.wizard.translatedOption, help: t.wizard.translatedOptionHelp },
  ];

  return (
    <>
      <PageHeader title={t.wizard.title} />
      <ol className="mb-6 flex flex-wrap gap-x-6 gap-y-2 text-sm" aria-label={t.wizard.title}>
        {STEPS.map((s, i) => (
          <li key={s} aria-current={i === step ? "step" : undefined} className="flex items-center gap-2">
            <span
              className={cx(
                "tabular flex size-6 items-center justify-center rounded-full border text-xs font-semibold",
                i < step ? "border-accent bg-accent text-accent-ink" : i === step ? "border-accent text-accent-text" : "border-line-strong text-ink-3",
              )}
            >
              {i < step ? <Check aria-hidden className="size-3.5" /> : i + 1}
            </span>
            <span className={i === step ? "font-semibold text-ink" : "text-ink-3"}>{t.wizard[s]}</span>
          </li>
        ))}
      </ol>

      <Panel className="max-w-3xl">
        <h2 ref={heading} tabIndex={-1} className="mb-4 text-base font-semibold outline-none">
          {t.wizard[STEPS[step]]} <span className="ml-2 text-xs font-normal text-ink-3">{fmt(t.wizard.stepOf, { n: step + 1, total: STEPS.length })}</span>
        </h2>

        {step === 0 && (
          <div className="flex flex-col gap-5">
            <div role="radiogroup" aria-label={t.wizard.stepInput} className="grid gap-2 sm:grid-cols-3">
              {(
                [
                  ["upload", t.wizard.upload, UploadCloud],
                  ["paste", t.wizard.paste, ClipboardPaste],
                  ["existing", t.wizard.existing, FolderOpen],
                ] as const
              ).map(([m, label, Icon]) => (
                <button
                  key={m}
                  type="button"
                  role="radio"
                  aria-checked={mode === m}
                  onClick={() => setMode(m)}
                  className={cx(
                    "flex items-center gap-2 rounded-[var(--radius-ctl)] border px-3 py-2.5 text-left text-sm",
                    mode === m ? "border-accent bg-accent-soft font-medium text-accent-text" : "border-line-strong hover:bg-surface-2",
                  )}
                >
                  <Icon aria-hidden className="size-4" />
                  {label}
                </button>
              ))}
            </div>
            {mode === "upload" && (
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOver(false);
                  const fl = e.dataTransfer.files?.[0];
                  if (fl) setFile(fl);
                }}
                className={cx(
                  "rounded-[var(--radius-panel)] border-2 border-dashed px-6 py-8 text-center text-sm",
                  dragOver ? "border-accent bg-accent-soft" : "border-line-strong bg-surface-2",
                )}
              >
                <UploadCloud aria-hidden className="mx-auto mb-2 size-6 text-ink-3" />
                <p className="text-ink-2">
                  {t.wizard.dropHere}{" "}
                  <button type="button" className="font-medium text-accent-text underline" onClick={() => fileInput.current?.click()}>
                    {t.wizard.browse}
                  </button>
                </p>
                <input
                  ref={fileInput}
                  type="file"
                  className="sr-only"
                  tabIndex={-1}
                  aria-hidden
                  aria-label={t.wizard.upload}
                  accept=".pdf,.docx,.txt,.rtf,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,application/rtf"
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                />
                <p className="mt-1 text-xs text-ink-3">
                  {t.wizard.maxSize}
                  {maxUpload ? ` ${fmt(t.wizard.limitNote, { max: f.bytes(maxUpload) })}` : ""}
                </p>
                {file && (
                  <div className="mx-auto mt-4 flex max-w-md items-center gap-3 rounded-[var(--radius-ctl)] border border-line bg-surface px-3 py-2 text-left">
                    <FileText aria-hidden className="size-4 shrink-0 text-ink-3" />
                    <span className="min-w-0 flex-1 truncate" title={file.name}>
                      {file.name}
                    </span>
                    <span className="tabular text-xs text-ink-3">{f.bytes(file.size)}</span>
                    <Button size="sm" variant="ghost" onClick={() => setFile(null)}>
                      {t.wizard.remove}
                    </Button>
                  </div>
                )}
                {file && exceedsUploadLimit(file.size, maxUpload) && (
                  <p role="alert" className="mx-auto mt-2 max-w-md text-left text-sm font-medium text-danger">
                    {fmt(t.wizard.tooLarge, { size: f.bytes(file.size), max: f.bytes(maxUpload ?? 0) })}
                  </p>
                )}
              </div>
            )}
            {mode === "paste" && (
              <Field label={t.wizard.pasteLabel} hint={t.wizard.pasteHint}>
                <Textarea rows={10} value={text} onChange={(e) => setText(e.target.value)} />
              </Field>
            )}
            {mode !== "existing" && (
              <Field label={t.wizard.titleLabel} optional>
                <Input value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} />
              </Field>
            )}
            {mode === "existing" &&
              (existingDocs.isPending ? (
                <Loading />
              ) : processedDocs.length === 0 ? (
                <p className="text-sm text-ink-3">{t.wizard.noExisting}</p>
              ) : (
                <Field label={t.wizard.chooseExisting}>
                  <Select value={existingId} onChange={(e) => setExistingId(e.target.value)}>
                    <option value="">—</option>
                    {processedDocs.map((x) => (
                      <option key={x.id} value={x.id}>
                        {x.title} · {f.day(x.created_at)}
                      </option>
                    ))}
                  </Select>
                </Field>
              ))}
          </div>
        )}

        {step === 1 && (
          <fieldset className="flex flex-col gap-4">
            <legend className="mb-3 text-sm text-ink-3">{t.wizard.analysesIntro}</legend>
            {engineRows.map((r) => {
              const a = availability[r.id];
              return (
                <div key={r.id} className="rounded-[var(--radius-ctl)] border border-line px-4 py-3">
                  <Checkbox
                    label={<span className="font-medium">{r.label}</span>}
                    hint={a.ok ? r.help : fmt(t.wizard.unavailableBecause, { reason: a.reason || t.app.notAvailable })}
                    checked={engines.has(r.id)}
                    disabled={!a.ok}
                    onChange={(e) => {
                      const n = new Set(engines);
                      if (e.target.checked) n.add(r.id);
                      else n.delete(r.id);
                      setEngines(n);
                    }}
                  />
                </div>
              );
            })}
          </fieldset>
        )}

        {step === 2 && (
          <div className="flex flex-col gap-4">
            {mode === "existing" ? (
              <Notice tone="neutral">{t.wizard.exclusionsValue}</Notice>
            ) : (
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label={t.wizard.classroom} optional>
                  <Select
                    value={classroomId}
                    onChange={(e) => {
                      setClassroomId(e.target.value);
                      setAssignmentId("");
                      setStudentId("");
                    }}
                  >
                    <option value="">{t.wizard.noClassroom}</option>
                    {classrooms.data?.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label={t.wizard.assignment} optional>
                  <Select value={assignmentId} disabled={!classroomId} onChange={(e) => setAssignmentId(e.target.value)}>
                    <option value="">{t.wizard.noAssignment}</option>
                    {assignments.data?.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.title}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label={t.wizard.student} optional hint={t.wizard.studentHelp} className="sm:col-span-2">
                  <Select value={studentId} disabled={!assignmentId} onChange={(e) => setStudentId(e.target.value)}>
                    <option value="">{t.wizard.noStudent}</option>
                    {students.data?.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.pseudonym}
                      </option>
                    ))}
                  </Select>
                </Field>
              </div>
            )}
            <fieldset disabled={!engines.has("similarity")}>
              <legend className="text-[0.8125rem] font-medium text-ink-2">{t.wizard.repositories}</legend>
              <p className="mb-2 text-xs text-ink-3">{t.wizard.repositoriesHelp}</p>
              {repos.isPending ? (
                <Loading />
              ) : repoList.length === 0 ? (
                <p className="text-sm text-ink-3">{t.wizard.noRepositories}</p>
              ) : (
                <div className="flex flex-col gap-2">
                  {repoList.map((r) => (
                    <Checkbox
                      key={r.id}
                      label={r.name}
                      hint={`${(t.repos.types as Record<string, string>)[r.repository_type] ?? r.repository_type} · ${fmt(t.coverageTab.indexed, { n: f.int(r.indexed_source_count) })}`}
                      checked={selectedRepos.has(r.id)}
                      onChange={(e) => {
                        const n = new Set(selectedRepos);
                        if (e.target.checked) n.add(r.id);
                        else n.delete(r.id);
                        setRepoIds(n);
                      }}
                    />
                  ))}
                </div>
              )}
            </fieldset>
          </div>
        )}

        {step === 3 && (
          <div className="flex flex-col gap-4">
            <p className="text-sm text-ink-3">{t.wizard.reviewIntro}</p>
            <Facts
              items={[
                [t.wizard.stepInput, mode === "upload" ? file?.name : mode === "paste" ? title || t.wizard.paste : processedDocs.find((x) => x.id === existingId)?.title],
                [t.wizard.stepAnalyses, [...engines].map((e) => engineRows.find((r) => r.id === e)?.label).join(" · ")],
                [t.wizard.language, mode === "existing" ? f.language(processedDocs.find((x) => x.id === existingId)?.version.language?.primary_language) : t.wizard.languageAfter],
                [t.wizard.coverage, engines.has("similarity") ? fmt(t.wizard.coverageValue, { n: selectedRepos.size }) : "—"],
                [t.wizard.exclusions, t.wizard.exclusionsValue],
                [t.wizard.external, t.wizard.externalValue],
                [t.wizard.retention, prefs?.default_retention_days && mode !== "existing" ? fmt(t.wizard.retentionDays, { n: prefs.default_retention_days }) : t.wizard.retentionNone],
              ]}
            />
          </div>
        )}

        {step === 4 && (
          <div className="flex flex-col gap-4">
            {!started && (
              <>
                <p className="text-sm text-ink-3">{t.wizard.stayNote}</p>
                <div>
                  <Button variant="primary" onClick={() => void start()}>
                    {t.wizard.start}
                  </Button>
                </div>
              </>
            )}
            {started && (
              <ol className="flex flex-col gap-4 text-sm">
                {mode === "upload" && (
                  <li>
                    <p className="font-medium">{t.wizard.uploading}</p>
                    {upload && (
                      <>
                        <progress className="mt-1.5 h-1.5 w-full accent-[var(--accent)]" value={upload.sent} max={upload.total} aria-label={t.wizard.uploading} />
                        <p className="tabular mt-1 text-xs text-ink-3">{fmt(t.wizard.progressBytes, { sent: f.bytes(upload.sent), total: f.bytes(upload.total) })}</p>
                      </>
                    )}
                  </li>
                )}
                {startError != null && (
                  <li className="flex flex-col gap-2">
                    {dup ? (
                      <Notice tone="warn" title={t.wizard.duplicate}>
                        <div className="mt-2 flex flex-wrap gap-2">
                          <LinkButton size="sm" href={`/documents/${dup}`}>
                            {t.wizard.openExisting}
                          </LinkButton>
                          <Button size="sm" onClick={() => void start(true)}>
                            {t.wizard.allowDuplicate}
                          </Button>
                        </div>
                      </Notice>
                    ) : (
                      <ErrorNote error={startError} onRetry={() => void start()} />
                    )}
                  </li>
                )}
                {d && (
                  <li>
                    <p className="font-medium">{t.wizard.processing}</p>
                    {d.job && <JobStages job={d.job} />}
                    {procFailed && <ErrorNote className="mt-2" error={new ApiError(422, { code: d.job?.error?.code ?? "PROCESSING_FAILED", message: t.wizard.failed })} />}
                  </li>
                )}
                {d && !procFailed && ["processed", "partial"].includes(d.version.processing_status) && (
                  <li>
                    <p className="font-medium">{t.wizard.analysisStatus}</p>
                    <ul className="mt-2 flex flex-col gap-2">
                      {[...engines].map((e) => {
                        const r = runs[e];
                        return (
                          <li key={e} className="flex flex-wrap items-center gap-3">
                            <span className="w-56 text-ink-2">{engineRows.find((x) => x.id === e)?.label}</span>
                            {!r || r.state === "running" ? (
                              <Pill tone="busy">{t.wizard.queueing}</Pill>
                            ) : r.state === "done" ? (
                              <Pill tone="ok">{t.wizard.done}</Pill>
                            ) : (
                              <ErrorNote error={r.error} />
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </li>
                )}
                {d && (allRequested || procFailed) && (
                  <li>
                    <LinkButton href={`/documents/${d.id}`} variant="primary">
                      {t.wizard.openReport}
                    </LinkButton>
                  </li>
                )}
              </ol>
            )}
          </div>
        )}

        {stepError && (
          <p role="alert" className="mt-4 text-sm font-medium text-danger">
            {stepError}
          </p>
        )}
        {!started && (
          <div className="mt-6 flex justify-between gap-2 border-t border-line pt-4">
            <Button disabled={step === 0} onClick={() => setStep(step - 1)}>
              {t.app.back}
            </Button>
            {step < 4 && (
              <Button variant="primary" onClick={() => go(step + 1)}>
                {t.app.next}
              </Button>
            )}
          </div>
        )}
      </Panel>
      <p className="mt-3 text-xs text-ink-3">
        {me.user.display_name} · <Link href="/settings">{t.nav.settings}</Link>
      </p>
    </>
  );
}
