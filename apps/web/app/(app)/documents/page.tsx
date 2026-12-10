"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FilePlus2, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ConfirmDialog, useToast } from "@/components/overlay";
import { Button, Empty, ErrorNote, Field, LinkButton, Loading, PageHeader, Select, StatusPill, Table, td, th } from "@/components/ui";
import { api } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { useClassrooms, useDocuments } from "@/lib/queries";
import type { DocumentOut } from "@/lib/types";

const PAGE = 50;

export default function HistoryPage() {
  const t = useT();
  const f = useFormat();
  const toast = useToast();
  const qc = useQueryClient();
  const [classroom, setClassroom] = useState("");
  const [offset, setOffset] = useState(0);
  const classrooms = useClassrooms(true);
  const docs = useDocuments({ classroom_id: classroom || undefined, limit: PAGE, offset }, false);
  const [target, setTarget] = useState<DocumentOut | null>(null);
  const del = useMutation({
    mutationFn: (id: string) => api(`/documents/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setTarget(null);
      toast(t.history.deleted);
      void qc.invalidateQueries({ queryKey: ["documents"] });
      void qc.invalidateQueries({ queryKey: ["overview"] });
    },
  });
  const total = docs.data?.total ?? 0;

  return (
    <>
      <PageHeader
        title={t.history.title}
        intro={t.history.intro}
        actions={
          <LinkButton href="/analyses/new" variant="primary" icon={<FilePlus2 aria-hidden className="size-4" />}>
            {t.nav.newAnalysis}
          </LinkButton>
        }
      />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Field label={t.overview.classroom} className="w-72 max-w-full">
          <Select
            value={classroom}
            onChange={(e) => {
              setClassroom(e.target.value);
              setOffset(0);
            }}
          >
            <option value="">{t.overview.allClassrooms}</option>
            {classrooms.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {docs.isPending ? (
        <Loading />
      ) : docs.isError ? (
        <ErrorNote error={docs.error} onRetry={() => void docs.refetch()} />
      ) : docs.data.items.length === 0 ? (
        <Empty
          title={t.history.empty}
          action={
            <LinkButton href="/analyses/new" variant="primary">
              {t.overview.startAnalysis}
            </LinkButton>
          }
        />
      ) : (
        <>
          <Table caption={t.history.title}>
            <thead>
              <tr>
                <th className={th}>{t.history.titleCol}</th>
                <th className={th}>{t.history.submitted}</th>
                <th className={th}>{t.history.language}</th>
                <th className={`${th} text-right`}>{t.history.words}</th>
                <th className={th}>{t.history.processing}</th>
                <th className={th}>
                  <span className="sr-only">{t.app.actions}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {docs.data.items.map((d) => (
                <tr key={d.id} className="hover:bg-surface-2">
                  <td className={`${td} max-w-[28rem]`}>
                    <Link href={`/documents/${d.id}`} className="font-medium [overflow-wrap:anywhere]">
                      {d.title}
                    </Link>
                    <div className="truncate text-xs text-ink-3" title={d.version.original_filename}>
                      {d.version.original_filename} · {d.version.detected_format.toUpperCase()}
                    </div>
                  </td>
                  <td className={`${td} tabular whitespace-nowrap`}>{f.date(d.created_at)}</td>
                  <td className={td}>{f.language(d.version.language?.primary_language)}</td>
                  <td className={`${td} tabular text-right`}>{f.int(d.version.word_count)}</td>
                  <td className={td}>
                    <StatusPill status={d.job && d.job.status !== "COMPLETED" ? d.job.status : d.version.processing_status} />
                  </td>
                  <td className={`${td} text-right`}>
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={`${t.app.delete}: ${d.title}`}
                      icon={<Trash2 aria-hidden className="size-4" />}
                      onClick={() => {
                        del.reset();
                        setTarget(d);
                      }}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
          <nav aria-label={t.app.page} className="mt-3 flex flex-wrap items-center justify-between gap-3 text-sm text-ink-3">
            <span className="tabular">{fmt(t.app.showing, { from: f.int(offset + 1), to: f.int(Math.min(offset + PAGE, total)), total: f.int(total) })}</span>
            <span className="flex gap-2">
              <Button size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                {t.app.previous}
              </Button>
              <Button size="sm" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>
                {t.app.next}
              </Button>
            </span>
          </nav>
        </>
      )}
      <ConfirmDialog
        open={!!target}
        danger
        busy={del.isPending}
        title={t.history.deleteConfirmTitle}
        body={
          <>
            {fmt(t.history.deleteConfirmBody, { title: target?.title ?? "" })}
            {del.isError && <ErrorNote className="mt-3" error={del.error} />}
          </>
        }
        confirmLabel={t.app.delete}
        onClose={() => setTarget(null)}
        onConfirm={() => target && del.mutate(target.id)}
      />
    </>
  );
}
