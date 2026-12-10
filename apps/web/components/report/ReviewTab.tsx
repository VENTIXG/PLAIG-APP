"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Lock, Trash2 } from "lucide-react";
import { useState } from "react";
import { ConfirmDialog, useToast } from "@/components/overlay";
import { Button, ErrorNote, Field, Loading, Notice, Pill, Select, Textarea } from "@/components/ui";
import { api, downloadFile } from "@/lib/api";
import { fmt, useFormat, useI18n, useT } from "@/lib/i18n";
import type { ReviewEntryCreate, ReviewEntryOut, ReviewOut } from "@/lib/types";

export interface NoteTarget {
  engine: "similarity" | "ai_writing" | "integrity" | null;
  target_ref: string | null;
  start: number | null;
  end: number | null;
  label: string;
}

const KINDS = ["note", "clarification_request", "student_explanation", "correction", "context"] as const;

export function ReviewTab({
  docId,
  title,
  review,
  loading,
  error,
  target,
  onClearTarget,
  onFocusEntry,
}: {
  docId: string;
  title: string;
  review: ReviewOut | undefined;
  loading: boolean;
  error: unknown;
  target: NoteTarget | null;
  onClearTarget: () => void;
  onFocusEntry: (e: ReviewEntryOut) => void;
}) {
  const t = useT();
  const f = useFormat();
  const { lang } = useI18n();
  const qc = useQueryClient();
  const toast = useToast();
  const [kind, setKind] = useState<(typeof KINDS)[number]>("note");
  const [body, setBody] = useState("");
  const [del, setDel] = useState<ReviewEntryOut | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<unknown>(null);

  const setStatus = useMutation({
    mutationFn: (status: ReviewOut["status"]) => api<ReviewOut>(`/documents/${docId}/review`, { method: "PUT", json: { status } }),
    onSuccess: (r) => qc.setQueryData(["review", docId], r),
  });
  const add = useMutation({
    mutationFn: (e: ReviewEntryCreate) => api<ReviewEntryOut>(`/documents/${docId}/review/entries`, { method: "POST", json: e }),
    onSuccess: () => {
      setBody("");
      onClearTarget();
      toast(t.review.saved);
      void qc.invalidateQueries({ queryKey: ["review", docId] });
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => api(`/documents/${docId}/review/entries/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setDel(null);
      void qc.invalidateQueries({ queryKey: ["review", docId] });
    },
  });

  if (loading) return <Loading />;
  if (error || !review) return <ErrorNote error={error} />;

  const status = review.status;
  const statusBtn = (s: ReviewOut["status"], label: string) => (
    <Button size="sm" variant={status === s ? "primary" : "secondary"} aria-pressed={status === s} disabled={setStatus.isPending} onClick={() => setStatus.mutate(s)}>
      {label}
    </Button>
  );

  return (
    <div className="flex flex-col gap-5">
      <Notice tone="neutral">
        <span className="flex items-start gap-2">
          <Lock aria-hidden className="mt-0.5 size-4 shrink-0" />
          <span>
            {t.review.private} {t.review.noDiscipline}
          </span>
        </span>
      </Notice>

      <section aria-labelledby="review-status" className="flex flex-col gap-2">
        <h3 id="review-status" className="text-sm font-semibold">
          {t.review.statusLabel}: <span className="font-normal">{t.review.statuses[status]}</span>
        </h3>
        <div className="flex flex-wrap gap-2">
          {statusBtn("in_review", t.review.statuses.in_review)}
          {statusBtn("reviewed", t.review.markReviewed)}
          {statusBtn("clarification_requested", t.review.requestClarification)}
          {statusBtn("dismissed", t.review.dismiss)}
          {status !== "not_reviewed" && (
            <Button size="sm" variant="ghost" disabled={setStatus.isPending} onClick={() => setStatus.mutate("not_reviewed")}>
              {t.review.reopen}
            </Button>
          )}
        </div>
        {review.updated_at && <p className="text-xs text-ink-3">{fmt(t.review.updatedAt, { date: f.date(review.updated_at) })}</p>}
        {setStatus.isError && <ErrorNote error={setStatus.error} />}
      </section>

      <form
        className="flex flex-col gap-3 rounded-[var(--radius-panel)] border border-line p-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!body.trim()) return;
          add.mutate({
            kind,
            body: body.trim(),
            engine: target?.engine ?? null,
            target_ref: target?.target_ref ?? null,
            start_offset: target?.start ?? null,
            end_offset: target?.end ?? null,
          });
        }}
      >
        <h3 className="text-sm font-semibold">{t.review.addEntry}</h3>
        {target && (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-ink-3">{t.review.linkedPassage}:</span>
            <span className="[overflow-wrap:anywhere]">{target.label}</span>
            <Button size="sm" variant="quiet" onClick={onClearTarget}>
              {t.review.unlink}
            </Button>
          </div>
        )}
        <Field label={t.review.kind}>
          <Select value={kind} onChange={(e) => setKind(e.target.value as (typeof KINDS)[number])}>
            {KINDS.map((k) => (
              <option key={k} value={k}>
                {t.review.kinds[k]}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t.review.body} hint={fmt(t.review.bodyHint, { n: f.int(5000 - body.length) })}>
          <Textarea rows={4} maxLength={5000} value={body} onChange={(e) => setBody(e.target.value)} />
        </Field>
        {add.isError && <ErrorNote error={add.error} />}
        <div>
          <Button type="submit" variant="primary" loading={add.isPending} disabled={!body.trim()}>
            {t.app.save}
          </Button>
        </div>
      </form>

      <section aria-labelledby="review-entries">
        <h3 id="review-entries" className="mb-2 text-sm font-semibold">
          {t.review.entries} <span className="tabular font-normal text-ink-3">({f.int(review.entries.length)})</span>
        </h3>
        {review.entries.length === 0 ? (
          <p className="text-sm text-ink-3">{t.review.noEntries}</p>
        ) : (
          <ol className="flex flex-col gap-2">
            {[...review.entries].reverse().map((e) => (
              <li key={e.id} className="rounded-[var(--radius-ctl)] border border-line px-3 py-2.5">
                <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
                  <Pill>{t.review.kinds[e.kind]}</Pill>
                  {e.engine && <span>{(t.review.engines as Record<string, string>)[e.engine]}</span>}
                  {e.start_offset != null && e.end_offset != null && (
                    <button type="button" className="tabular underline" onClick={() => onFocusEntry(e)}>
                      {fmt(t.review.selectedPassage, { start: f.int(e.start_offset), end: f.int(e.end_offset) })}
                    </button>
                  )}
                  <span className="tabular">{f.date(e.created_at)}</span>
                  <Button
                    size="sm"
                    variant="ghost"
                    className="ml-auto"
                    aria-label={t.review.deleteEntry}
                    icon={<Trash2 aria-hidden className="size-4" />}
                    onClick={() => {
                      remove.reset();
                      setDel(e);
                    }}
                  />
                </div>
                <p className="mt-1.5 text-sm whitespace-pre-wrap [overflow-wrap:anywhere]">{e.body}</p>
              </li>
            ))}
          </ol>
        )}
      </section>

      <div className="flex flex-col gap-2">
        <div>
          <Button
            loading={exporting}
            onClick={async () => {
              setExporting(true);
              setExportError(null);
              try {
                await downloadFile(`/documents/${docId}/export?format=pdf&include_review=true&language=${lang}`, `${title}-review.pdf`);
              } catch (err) {
                setExportError(err);
              } finally {
                setExporting(false);
              }
            }}
          >
            {t.review.exportSummary}
          </Button>
        </div>
        {exportError != null && <ErrorNote error={exportError} />}
      </div>

      <ConfirmDialog
        open={!!del}
        danger
        busy={remove.isPending}
        title={t.review.deleteEntry}
        body={
          <>
            {t.review.deleteEntryBody}
            {remove.isError && <ErrorNote className="mt-3" error={remove.error} />}
          </>
        }
        confirmLabel={t.app.delete}
        onClose={() => setDel(null)}
        onConfirm={() => del && remove.mutate(del.id)}
      />
    </div>
  );
}
