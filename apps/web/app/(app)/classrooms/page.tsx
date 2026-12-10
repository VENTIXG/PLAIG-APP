"use client";

import { Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ClassroomForm } from "@/components/ClassroomForm";
import { Button, Checkbox, Empty, ErrorNote, Loading, PageHeader, StatusPill, Table, td, th } from "@/components/ui";
import { useFormat, useT } from "@/lib/i18n";
import { useClassrooms } from "@/lib/queries";

export default function ClassroomsPage() {
  const t = useT();
  const f = useFormat();
  const [archived, setArchived] = useState(false);
  const [creating, setCreating] = useState(false);
  const list = useClassrooms(archived);
  return (
    <>
      <PageHeader
        title={t.classrooms.title}
        intro={t.classrooms.intro}
        actions={
          <Button variant="primary" icon={<Plus aria-hidden className="size-4" />} onClick={() => setCreating(true)}>
            {t.classrooms.new}
          </Button>
        }
      />
      <Checkbox className="mb-4" label={t.classrooms.showArchived} checked={archived} onChange={(e) => setArchived(e.target.checked)} />
      {list.isPending ? (
        <Loading />
      ) : list.isError ? (
        <ErrorNote error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.length === 0 ? (
        <Empty title={t.classrooms.empty} />
      ) : (
        <Table caption={t.classrooms.title}>
          <thead>
            <tr>
              <th className={th}>{t.classrooms.nameCol}</th>
              <th className={th}>{t.classrooms.code}</th>
              <th className={th}>{t.classrooms.term}</th>
              <th className={th}>{t.app.status}</th>
              <th className={th}>{t.app.created}</th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((c) => (
              <tr key={c.id} className="hover:bg-surface-2">
                <td className={`${td} max-w-[24rem]`}>
                  <Link href={`/classrooms/${c.id}`} className="font-medium [overflow-wrap:anywhere]">
                    {c.name}
                  </Link>
                </td>
                <td className={td}>{c.code ?? "—"}</td>
                <td className={td}>{c.academic_term ?? "—"}</td>
                <td className={td}>
                  <StatusPill status={c.status} />
                </td>
                <td className={`${td} tabular`}>{f.day(c.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <ClassroomForm open={creating} onClose={() => setCreating(false)} />
    </>
  );
}
