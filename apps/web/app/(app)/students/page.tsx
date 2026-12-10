"use client";

import Link from "next/link";
import { useState } from "react";
import { Empty, ErrorNote, Field, Loading, Notice, PageHeader, Select, Table, td, th } from "@/components/ui";
import { useFormat, useT } from "@/lib/i18n";
import { useClassrooms, useStudents } from "@/lib/queries";

/** Pseudonymous students per classroom. No names and no per-student risk profile exist. */
export default function StudentsPage() {
  const t = useT();
  const f = useFormat();
  const rooms = useClassrooms(false);
  const [room, setRoom] = useState("");
  const current = room || rooms.data?.[0]?.id || "";
  const students = useStudents(current || undefined);
  return (
    <>
      <PageHeader title={t.nav.students} intro={t.classrooms.studentsIntro} />
      <Notice tone="neutral" className="mb-4">
        {t.classrooms.noProfiles}
      </Notice>
      {rooms.isPending ? (
        <Loading />
      ) : rooms.isError ? (
        <ErrorNote error={rooms.error} />
      ) : !rooms.data.length ? (
        <Empty title={t.classrooms.empty}>
          <Link href="/classrooms">{t.classrooms.new}</Link>
        </Empty>
      ) : (
        <>
          <Field label={t.overview.classroom} className="mb-4 w-72 max-w-full">
            <Select value={current} onChange={(e) => setRoom(e.target.value)}>
              {rooms.data.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </Field>
          {students.isPending ? (
            <Loading />
          ) : students.isError ? (
            <ErrorNote error={students.error} />
          ) : students.data.length === 0 ? (
            <Empty title={t.classrooms.noStudents}>
              <Link href={`/classrooms/${current}`}>{t.classrooms.addStudents}</Link>
            </Empty>
          ) : (
            <Table caption={t.nav.students}>
              <thead>
                <tr>
                  <th className={th}>{t.classrooms.pseudonym}</th>
                  <th className={th}>{t.app.created}</th>
                </tr>
              </thead>
              <tbody>
                {students.data.map((s) => (
                  <tr key={s.id}>
                    <td className={`${td} font-mono text-xs`}>{s.pseudonym}</td>
                    <td className={`${td} tabular`}>{f.date(s.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
          <p className="mt-3 text-sm">
            <Link href={`/classrooms/${current}`}>{t.classrooms.manageInClassroom}</Link>
          </p>
        </>
      )}
    </>
  );
}
