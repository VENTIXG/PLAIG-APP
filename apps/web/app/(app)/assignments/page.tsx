"use client";

import { useQueries } from "@tanstack/react-query";
import Link from "next/link";
import { Empty, ErrorNote, Loading, PageHeader, StatusPill, Table, td, th } from "@/components/ui";
import { api } from "@/lib/api";
import { useFormat, useT } from "@/lib/i18n";
import { useClassrooms } from "@/lib/queries";
import type { AssignmentOut } from "@/lib/types";

/** Assignments of every active classroom you can access, read from each classroom. */
export default function AssignmentsPage() {
  const t = useT();
  const f = useFormat();
  const rooms = useClassrooms(false);
  const lists = useQueries({
    queries: (rooms.data ?? []).map((c) => ({
      queryKey: ["assignments", c.id],
      queryFn: () => api<AssignmentOut[]>(`/classrooms/${c.id}/assignments`),
    })),
  });
  const pending = rooms.isPending || lists.some((q) => q.isPending);
  const failed = rooms.error ?? lists.find((q) => q.isError)?.error;
  const rows = (rooms.data ?? []).flatMap((c, i) => (lists[i]?.data ?? []).map((a) => ({ a, c })));
  rows.sort((x, y) => (y.a.due_at ?? y.a.created_at).localeCompare(x.a.due_at ?? x.a.created_at));
  return (
    <>
      <PageHeader title={t.nav.assignments} intro={t.classrooms.assignmentsIntro} />
      {pending ? (
        <Loading />
      ) : failed ? (
        <ErrorNote error={failed} />
      ) : rows.length === 0 ? (
        <Empty title={t.classrooms.noAssignments}>
          <Link href="/classrooms">{t.nav.classrooms}</Link>
        </Empty>
      ) : (
        <Table caption={t.nav.assignments}>
          <thead>
            <tr>
              <th className={th}>{t.classrooms.assignmentTitle}</th>
              <th className={th}>{t.overview.classroom}</th>
              <th className={th}>{t.classrooms.due}</th>
              <th className={th}>{t.app.status}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ a, c }) => (
              <tr key={a.id}>
                <td className={`${td} max-w-[26rem] font-medium [overflow-wrap:anywhere]`}>{a.title}</td>
                <td className={td}>
                  <Link href={`/classrooms/${c.id}`} className="[overflow-wrap:anywhere]">
                    {c.name}
                  </Link>
                </td>
                <td className={`${td} tabular`}>{f.day(a.due_at)}</td>
                <td className={td}>
                  <StatusPill status={a.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </>
  );
}
