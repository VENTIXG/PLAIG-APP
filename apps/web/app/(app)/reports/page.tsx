"use client";

import { FileDown } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button, Empty, ErrorNote, Loading, PageHeader, StatusPill, Table, td, th } from "@/components/ui";
import { downloadFile } from "@/lib/api";
import { fmt, useFormat, useI18n, useT } from "@/lib/i18n";
import { useDocuments } from "@/lib/queries";

export default function ReportsPage() {
  const t = useT();
  const f = useFormat();
  const { lang } = useI18n();
  const docs = useDocuments({ limit: 200 });
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const items = docs.data?.items ?? [];

  async function run(key: string, fn: () => Promise<void>) {
    setBusy(key);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }
  const bulk = (format: "csv" | "json") =>
    run(format, () =>
      downloadFile("/exports/documents", `documents.${format}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ document_ids: [...sel], format }),
      }),
    );

  return (
    <>
      <PageHeader
        title={t.reports.title}
        intro={t.reports.intro}
        actions={
          <>
            <span className="tabular text-sm text-ink-3">{fmt(t.reports.selected, { n: sel.size })}</span>
            <Button icon={<FileDown aria-hidden className="size-4" />} disabled={!sel.size || sel.size > 200} loading={busy === "csv"} onClick={() => void bulk("csv")}>
              {t.reports.bulkCsv}
            </Button>
            <Button disabled={!sel.size || sel.size > 200} loading={busy === "json"} onClick={() => void bulk("json")}>
              {t.reports.bulkJson}
            </Button>
          </>
        }
      />
      {error != null && <ErrorNote className="mb-4" error={error} />}
      {docs.isPending ? (
        <Loading />
      ) : docs.isError ? (
        <ErrorNote error={docs.error} />
      ) : items.length === 0 ? (
        <Empty title={t.history.empty} />
      ) : (
        <Table caption={t.reports.title}>
          <thead>
            <tr>
              <th className={th}>
                <input
                  type="checkbox"
                  aria-label={t.reports.selectAll}
                  checked={sel.size === items.length}
                  onChange={(e) => setSel(e.target.checked ? new Set(items.map((d) => d.id)) : new Set())}
                />
              </th>
              <th className={th}>{t.history.titleCol}</th>
              <th className={th}>{t.history.submitted}</th>
              <th className={th}>{t.history.processing}</th>
              <th className={th}>
                <span className="sr-only">{t.app.actions}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {items.map((d) => (
              <tr key={d.id}>
                <td className={td}>
                  <input
                    type="checkbox"
                    aria-label={`${t.reports.select}: ${d.title}`}
                    checked={sel.has(d.id)}
                    onChange={(e) => {
                      const n = new Set(sel);
                      if (e.target.checked) n.add(d.id);
                      else n.delete(d.id);
                      setSel(n);
                    }}
                  />
                </td>
                <td className={`${td} max-w-[28rem]`}>
                  <Link href={`/documents/${d.id}`} className="[overflow-wrap:anywhere]">
                    {d.title}
                  </Link>
                </td>
                <td className={`${td} tabular`}>{f.date(d.created_at)}</td>
                <td className={td}>
                  <StatusPill status={d.version.processing_status} />
                </td>
                <td className={`${td} text-right`}>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={!["processed", "partial"].includes(d.version.processing_status)}
                    loading={busy === d.id}
                    onClick={() => void run(d.id, () => downloadFile(`/documents/${d.id}/export?format=pdf&language=${lang}`, `${d.title}.pdf`))}
                  >
                    PDF
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </>
  );
}
