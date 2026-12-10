"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useAdminInstitutions } from "@/components/InstitutionPicker";
import { Button, Empty, ErrorNote, Field, Input, Loading, PageHeader, Select, Table, td, th } from "@/components/ui";
import { api } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { qs } from "@/lib/queries";
import type { AuditEventList } from "@/lib/types";

const PAGE = 100;

export default function AuditPage() {
  const t = useT();
  const f = useFormat();
  const insts = useAdminInstitutions();
  const [inst, setInst] = useState("");
  const [action, setAction] = useState("");
  const [applied, setApplied] = useState({ inst: "", action: "" });
  const [offset, setOffset] = useState(0);
  const q = useQuery({
    queryKey: ["audit", applied, offset],
    queryFn: () => api<AuditEventList>(`/admin/audit-events${qs({ institution_id: applied.inst || undefined, action: applied.action || undefined, limit: PAGE, offset })}`),
  });
  return (
    <>
      <PageHeader title={t.admin.audit} intro={t.admin.auditIntro} />
      <form
        className="mb-4 flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          setOffset(0);
          setApplied({ inst, action: action.trim() });
        }}
      >
        <Field label={t.admin.institution} className="w-64">
          <Select value={inst} onChange={(e) => setInst(e.target.value)}>
            <option value="">{t.app.all}</option>
            {insts.items.map((i) => (
              <option key={i.id} value={i.id}>
                {i.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t.admin.action} hint={t.admin.actionHint} className="w-64">
          <Input value={action} maxLength={80} placeholder="document." onChange={(e) => setAction(e.target.value)} />
        </Field>
        <Button type="submit">{t.app.filter}</Button>
      </form>
      {q.isPending ? (
        <Loading />
      ) : q.isError ? (
        <ErrorNote error={q.error} />
      ) : q.data.items.length === 0 ? (
        <Empty title={t.app.none} />
      ) : (
        <>
          <Table caption={t.admin.audit}>
            <thead>
              <tr>
                <th className={th}>{t.admin.time}</th>
                <th className={th}>{t.admin.action}</th>
                <th className={th}>{t.admin.actor}</th>
                <th className={th}>{t.admin.target}</th>
                <th className={th}>{t.admin.outcome}</th>
                <th className={th}>{t.admin.details}</th>
              </tr>
            </thead>
            <tbody>
              {q.data.items.map((e) => (
                <tr key={e.id}>
                  <td className={`${td} tabular whitespace-nowrap`}>{f.date(e.occurred_at)}</td>
                  <td className={`${td} font-mono text-xs`}>{e.action}</td>
                  <td className={`${td} font-mono text-xs`}>{e.actor_user_id?.slice(0, 8) ?? "—"}</td>
                  <td className={`${td} font-mono text-xs`}>{e.target_type ? `${e.target_type}:${e.target_id?.slice(0, 8) ?? ""}` : "—"}</td>
                  <td className={td}>{e.outcome}</td>
                  <td className={`${td} max-w-[20rem] font-mono text-xs [overflow-wrap:anywhere]`}>{Object.keys(e.details).length ? JSON.stringify(e.details) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </Table>
          <nav aria-label={t.app.page} className="mt-3 flex items-center justify-between text-sm text-ink-3">
            <span className="tabular">{fmt(t.app.showing, { from: f.int(offset + 1), to: f.int(Math.min(offset + PAGE, q.data.total)), total: f.int(q.data.total) })}</span>
            <span className="flex gap-2">
              <Button size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                {t.app.previous}
              </Button>
              <Button size="sm" disabled={offset + PAGE >= q.data.total} onClick={() => setOffset(offset + PAGE)}>
                {t.app.next}
              </Button>
            </span>
          </nav>
        </>
      )}
    </>
  );
}
