"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArchiveRestore, Pencil, Plus } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ClassroomForm } from "@/components/ClassroomForm";
import { ConfirmDialog, Dialog, useToast } from "@/components/overlay";
import { TabPanel, Tabs } from "@/components/Tabs";
import { Button, Checkbox, Empty, ErrorNote, Field, Input, Loading, Notice, PageHeader, Panel, StatusPill, Table, Textarea, td, th } from "@/components/ui";
import { api } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { useAssignments, useCapabilities, useDocuments, useStudents, useSubmissions } from "@/lib/queries";
import type { AssignmentOut, ClassroomOut, ExclusionFilters, SimilarityRunList, StudentOut } from "@/lib/types";

export default function ClassroomPage() {
  const { id } = useParams<{ id: string }>();
  const t = useT();
  const f = useFormat();
  const qc = useQueryClient();
  const toast = useToast();
  const room = useQuery({ queryKey: ["classroom", id], queryFn: () => api<ClassroomOut>(`/classrooms/${id}`) });
  const [tab, setTab] = useState("assignments");
  const [editing, setEditing] = useState(false);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const archive = useMutation({
    mutationFn: (status: "active" | "archived") => api<ClassroomOut>(`/classrooms/${id}`, { method: "PATCH", json: { status } }),
    onSuccess: (c) => {
      qc.setQueryData(["classroom", id], c);
      void qc.invalidateQueries({ queryKey: ["classrooms"] });
      setConfirmArchive(false);
      toast(t.app.saved);
    },
  });

  if (room.isPending) return <Loading />;
  if (room.isError) return <ErrorNote error={room.error} onRetry={() => void room.refetch()} />;
  const c = room.data;
  const archived = c.status === "archived";

  return (
    <>
      <PageHeader
        title={c.name}
        meta={
          <p className="mt-1.5 flex flex-wrap items-center gap-3 text-sm text-ink-3">
            <StatusPill status={c.status} />
            {c.code && <span>{c.code}</span>}
            {c.academic_term && <span>{c.academic_term}</span>}
          </p>
        }
        actions={
          <>
            <Button icon={<Pencil aria-hidden className="size-4" />} onClick={() => setEditing(true)}>
              {t.app.edit}
            </Button>
            {archived ? (
              <Button icon={<ArchiveRestore aria-hidden className="size-4" />} loading={archive.isPending} onClick={() => archive.mutate("active")}>
                {t.classrooms.unarchive}
              </Button>
            ) : (
              <Button icon={<Archive aria-hidden className="size-4" />} onClick={() => setConfirmArchive(true)}>
                {t.classrooms.archive}
              </Button>
            )}
          </>
        }
      />
      <Notice tone="neutral" className="mb-5">
        {t.classrooms.noProfiles}
      </Notice>
      <Tabs
        label={c.name}
        active={tab}
        onChange={setTab}
        tabs={[
          { id: "assignments", label: t.classrooms.assignments },
          { id: "students", label: t.classrooms.students },
          { id: "documents", label: t.classrooms.documents },
        ]}
      />
      <div className="pt-5">
        <TabPanel id="assignments" active={tab}>
          <AssignmentsSection classroomId={id} archived={archived} />
        </TabPanel>
        <TabPanel id="students" active={tab}>
          <StudentsSection classroomId={id} archived={archived} />
        </TabPanel>
        <TabPanel id="documents" active={tab}>
          <ClassroomDocuments classroomId={id} />
        </TabPanel>
      </div>
      {editing && <ClassroomForm open existing={c} onClose={() => setEditing(false)} />}
      <ConfirmDialog
        open={confirmArchive}
        title={t.classrooms.archiveConfirmTitle}
        body={
          <>
            {fmt(t.classrooms.archiveConfirmBody, { name: c.name })}
            {archive.isError && <ErrorNote className="mt-3" error={archive.error} />}
          </>
        }
        confirmLabel={t.classrooms.archive}
        busy={archive.isPending}
        onClose={() => setConfirmArchive(false)}
        onConfirm={() => archive.mutate("archived")}
      />
      <p className="mt-6 text-xs text-ink-3">
        {t.app.created}: {f.date(c.created_at)}
      </p>
    </>
  );
}

function AssignmentsSection({ classroomId, archived }: { classroomId: string; archived: boolean }) {
  const t = useT();
  const f = useFormat();
  const list = useAssignments(classroomId);
  const [creating, setCreating] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => {
    if (!open && list.data?.length) setOpen(list.data[0].id);
  }, [list.data, open]);
  const current = list.data?.find((a) => a.id === open);
  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,20rem)_minmax(0,1fr)]">
      <Panel
        title={t.classrooms.assignments}
        actions={
          <Button size="sm" disabled={archived} icon={<Plus aria-hidden className="size-4" />} onClick={() => setCreating(true)}>
            {t.classrooms.newAssignment}
          </Button>
        }
        bodyClassName="p-2"
      >
        {list.isPending ? (
          <Loading />
        ) : list.isError ? (
          <ErrorNote error={list.error} />
        ) : list.data.length === 0 ? (
          <p className="p-3 text-sm text-ink-3">{t.classrooms.noAssignments}</p>
        ) : (
          <ul className="flex flex-col">
            {list.data.map((a) => (
              <li key={a.id}>
                <button
                  type="button"
                  aria-current={a.id === open ? "true" : undefined}
                  onClick={() => setOpen(a.id)}
                  className="w-full rounded-[var(--radius-ctl)] px-3 py-2 text-left text-sm hover:bg-surface-2 aria-[current=true]:bg-accent-soft aria-[current=true]:text-accent-text"
                >
                  <span className="block font-medium [overflow-wrap:anywhere]">{a.title}</span>
                  <span className="tabular text-xs text-ink-3">{a.due_at ? `${t.classrooms.due} ${f.day(a.due_at)}` : f.day(a.created_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Panel>
      {current ? <AssignmentDetail assignment={current} /> : <Empty title={t.classrooms.noAssignments} />}
      <AssignmentForm open={creating} classroomId={classroomId} onClose={() => setCreating(false)} onCreated={(a) => setOpen(a.id)} />
    </div>
  );
}

function AssignmentForm({ open, classroomId, onClose, onCreated }: { open: boolean; classroomId: string; onClose: () => void; onCreated: (a: AssignmentOut) => void }) {
  const t = useT();
  const qc = useQueryClient();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [due, setDue] = useState("");
  const [touched, setTouched] = useState(false);
  const save = useMutation({
    mutationFn: () =>
      api<AssignmentOut>(`/classrooms/${classroomId}/assignments`, {
        method: "POST",
        json: { title: title.trim(), description: description.trim() || null, due_at: due ? new Date(`${due}T23:59:00`).toISOString() : null },
      }),
    onSuccess: (a) => {
      void qc.invalidateQueries({ queryKey: ["assignments", classroomId] });
      setTitle("");
      setDescription("");
      setDue("");
      setTouched(false);
      onCreated(a);
      onClose();
    },
  });
  const submit = () => {
    setTouched(true);
    if (title.trim()) save.mutate();
  };
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t.classrooms.newAssignment}
      footer={
        <>
          <Button onClick={onClose}>{t.app.cancel}</Button>
          <Button variant="primary" loading={save.isPending} onClick={submit}>
            {t.app.create}
          </Button>
        </>
      }
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <Field label={t.classrooms.assignmentTitle} error={touched && !title.trim() ? t.app.required : null}>
          <Input value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <Field label={t.classrooms.description} optional>
          <Textarea rows={3} maxLength={5000} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <Field label={t.classrooms.due} optional>
          <Input type="date" value={due} onChange={(e) => setDue(e.target.value)} />
        </Field>
        {save.isError && <ErrorNote error={save.error} />}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

function AssignmentDetail({ assignment }: { assignment: AssignmentOut }) {
  const t = useT();
  const f = useFormat();
  const toast = useToast();
  const qc = useQueryClient();
  const subs = useSubmissions(assignment.id);
  const students = useStudents(assignment.classroom_id);
  const docs = useDocuments({ assignment_id: assignment.id, limit: 200 });
  const caps = useCapabilities();
  const simOk = !!caps.data?.find((c) => c.code.startsWith("SIMILARITY"))?.available;
  const [within, setWithin] = useState(true);
  const batch = useMutation({
    mutationFn: () => api<SimilarityRunList>(`/assignments/${assignment.id}/similarity/batch`, { method: "POST", json: { compare_within_assignment: within, search_repositories: true } }),
    onSuccess: (r) => {
      toast(fmt(t.classrooms.batchStarted, { n: r.items.length }));
      void qc.invalidateQueries({ queryKey: ["sim-runs"] });
    },
  });
  const pseud = new Map((students.data ?? []).map((s) => [s.id, s.pseudonym]));
  const titleOf = new Map((docs.data?.items ?? []).map((d) => [d.id, d.title]));

  return (
    <div className="flex min-w-0 flex-col gap-5">
      <Panel title={assignment.title} description={assignment.description ?? undefined}>
        <div className="flex flex-wrap items-center gap-3">
          <Checkbox label={t.classrooms.compareWithin} checked={within} onChange={(e) => setWithin(e.target.checked)} />
          <Button variant="primary" disabled={!simOk || !subs.data?.length} loading={batch.isPending} onClick={() => batch.mutate()}>
            {t.classrooms.batchAnalyse}
          </Button>
          <Link href={`/analyses/batch`} className="text-sm">
            {t.classrooms.uploadSubmissions}
          </Link>
        </div>
        {batch.isError && <ErrorNote className="mt-3" error={batch.error} />}
      </Panel>
      <Panel title={t.classrooms.submissions}>
        {subs.isPending ? (
          <Loading />
        ) : subs.isError ? (
          <ErrorNote error={subs.error} />
        ) : subs.data.length === 0 ? (
          <p className="text-sm text-ink-3">{t.classrooms.noSubmissions}</p>
        ) : (
          <Table caption={t.classrooms.submissions}>
            <thead>
              <tr>
                <th className={th}>{t.classrooms.document}</th>
                <th className={th}>{t.classrooms.pseudonym}</th>
                <th className={`${th} text-right`}>{t.classrooms.attempt}</th>
                <th className={th}>{t.history.submitted}</th>
              </tr>
            </thead>
            <tbody>
              {subs.data.map((s) => (
                <tr key={s.id}>
                  <td className={`${td} max-w-[20rem]`}>
                    <Link href={`/documents/${s.document_id}`} className="[overflow-wrap:anywhere]">
                      {titleOf.get(s.document_id) ?? s.document_id.slice(0, 8)}
                    </Link>
                  </td>
                  <td className={`${td} font-mono text-xs`}>{s.student_id ? (pseud.get(s.student_id) ?? "—") : "—"}</td>
                  <td className={`${td} tabular text-right`}>{s.attempt_number}</td>
                  <td className={`${td} tabular`}>{f.date(s.submitted_at)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Panel>
      <DefaultFilters assignmentId={assignment.id} />
    </div>
  );
}

function DefaultFilters({ assignmentId }: { assignmentId: string }) {
  const t = useT();
  const toast = useToast();
  const q = useQuery({ queryKey: ["assignment-filters", assignmentId], queryFn: () => api<ExclusionFilters>(`/assignments/${assignmentId}/similarity/filters`) });
  const [draft, setDraft] = useState<ExclusionFilters | null>(null);
  useEffect(() => setDraft(q.data ?? null), [q.data]);
  const save = useMutation({
    mutationFn: (filters: ExclusionFilters) => api<ExclusionFilters>(`/assignments/${assignmentId}/similarity/filters`, { method: "PUT", json: { filters } }),
    onSuccess: () => {
      toast(t.classrooms.filtersSaved);
      void q.refetch();
    },
  });
  if (q.isPending || !draft) return <Panel title={t.classrooms.filters}>{q.isError ? <ErrorNote error={q.error} /> : <Loading />}</Panel>;
  const set = <K extends keyof ExclusionFilters>(k: K, v: ExclusionFilters[K]) => setDraft({ ...draft, [k]: v });
  return (
    <Panel title={t.classrooms.filters} description={t.classrooms.filtersHelp}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(draft);
        }}
      >
        <div className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
          <Checkbox label={t.exclusions.bibliography} checked={draft.exclude_bibliography} onChange={(e) => set("exclude_bibliography", e.target.checked)} />
          <Checkbox label={t.exclusions.quotes} checked={draft.exclude_quoted} onChange={(e) => set("exclude_quoted", e.target.checked)} />
          <Checkbox label={t.exclusions.cited} checked={draft.exclude_cited} onChange={(e) => set("exclude_cited", e.target.checked)} />
          <Checkbox label={t.exclusions.templates} hint={t.classrooms.templateHelp} checked={draft.exclude_templates} onChange={(e) => set("exclude_templates", e.target.checked)} />
          <Checkbox label={t.exclusions.teacherMaterial} checked={draft.exclude_teacher_material} onChange={(e) => set("exclude_teacher_material", e.target.checked)} />
          <Checkbox label={t.exclusions.drafts} checked={draft.exclude_previous_drafts} onChange={(e) => set("exclude_previous_drafts", e.target.checked)} />
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label={t.exclusions.minMatch}>
            <Input type="number" min={0} value={draft.min_match_words} onChange={(e) => set("min_match_words", Math.max(0, Number(e.target.value) || 0))} />
          </Field>
          <Field label={t.exclusions.minSourceWords}>
            <Input type="number" min={0} value={draft.min_source_words} onChange={(e) => set("min_source_words", Math.max(0, Number(e.target.value) || 0))} />
          </Field>
          <Field label={t.exclusions.minSourcePercent}>
            <Input type="number" min={0} max={100} step={0.5} value={draft.min_source_percent} onChange={(e) => set("min_source_percent", Math.min(100, Math.max(0, Number(e.target.value) || 0)))} />
          </Field>
        </div>
        {save.isError && <ErrorNote error={save.error} />}
        <div>
          <Button type="submit" variant="primary" loading={save.isPending}>
            {t.app.save}
          </Button>
        </div>
      </form>
    </Panel>
  );
}

function StudentsSection({ classroomId, archived }: { classroomId: string; archived: boolean }) {
  const t = useT();
  const f = useFormat();
  const qc = useQueryClient();
  const toast = useToast();
  const list = useStudents(classroomId);
  const [count, setCount] = useState(1);
  const [refs, setRefs] = useState("");
  const add = useMutation({
    mutationFn: () => {
      const external = refs
        .split(/\r?\n/)
        .map((x) => x.trim())
        .filter(Boolean);
      return api<StudentOut[]>(`/classrooms/${classroomId}/students`, {
        method: "POST",
        json: external.length ? { count: external.length, external_refs: external } : { count },
      });
    },
    onSuccess: (r) => {
      setRefs("");
      setCount(1);
      toast(fmt(t.classrooms.studentsAdded, { n: r.length }));
      void qc.invalidateQueries({ queryKey: ["students", classroomId] });
    },
  });
  const refCount = refs.split(/\r?\n/).filter((x) => x.trim()).length;
  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
      <Panel title={t.classrooms.students}>
        {list.isPending ? (
          <Loading />
        ) : list.isError ? (
          <ErrorNote error={list.error} />
        ) : list.data.length === 0 ? (
          <p className="text-sm text-ink-3">{t.classrooms.noStudents}</p>
        ) : (
          <Table caption={t.classrooms.students}>
            <thead>
              <tr>
                <th className={th}>{t.classrooms.pseudonym}</th>
                <th className={th}>{t.app.created}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((s) => (
                <tr key={s.id}>
                  <td className={`${td} font-mono text-xs`}>{s.pseudonym}</td>
                  <td className={`${td} tabular`}>{f.date(s.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Panel>
      <Panel title={t.classrooms.addStudents}>
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <Field label={t.classrooms.count}>
            <Input type="number" min={1} max={500} disabled={refCount > 0} value={refCount || count} onChange={(e) => setCount(Math.min(500, Math.max(1, Number(e.target.value) || 1)))} />
          </Field>
          <Field label={t.classrooms.externalRefs} hint={t.classrooms.externalRefsHelp} optional>
            <Textarea rows={5} value={refs} onChange={(e) => setRefs(e.target.value)} />
          </Field>
          {add.isError && <ErrorNote error={add.error} />}
          <div>
            <Button type="submit" variant="primary" disabled={archived} loading={add.isPending}>
              {refCount ? t.classrooms.import : t.classrooms.addStudents}
            </Button>
          </div>
        </form>
      </Panel>
    </div>
  );
}

function ClassroomDocuments({ classroomId }: { classroomId: string }) {
  const t = useT();
  const f = useFormat();
  const docs = useDocuments({ classroom_id: classroomId, limit: 200 });
  if (docs.isPending) return <Loading />;
  if (docs.isError) return <ErrorNote error={docs.error} />;
  if (!docs.data.items.length) return <Empty title={t.history.empty} />;
  return (
    <Table caption={t.classrooms.documents}>
      <thead>
        <tr>
          <th className={th}>{t.history.titleCol}</th>
          <th className={th}>{t.history.submitted}</th>
          <th className={th}>{t.history.processing}</th>
        </tr>
      </thead>
      <tbody>
        {docs.data.items.map((d) => (
          <tr key={d.id}>
            <td className={`${td} max-w-[28rem]`}>
              <Link href={`/documents/${d.id}`} className="[overflow-wrap:anywhere]">
                {d.title}
              </Link>
            </td>
            <td className={`${td} tabular`}>{f.date(d.created_at)}</td>
            <td className={td}>
              <StatusPill status={d.version.processing_status} />
            </td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}
