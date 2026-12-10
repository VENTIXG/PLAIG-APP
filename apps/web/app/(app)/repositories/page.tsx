"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Dialog, useToast } from "@/components/overlay";
import { Button, Empty, ErrorNote, Field, Input, Loading, PageHeader, Select, StatusPill, Table, Textarea, td, th } from "@/components/ui";
import { api } from "@/lib/api";
import { useFormat, useT } from "@/lib/i18n";
import { useClassrooms, useRepositories } from "@/lib/queries";
import { useDefaultInstitution, useSession } from "@/lib/session";
import type { RepositoryCreate, RepositoryOut } from "@/lib/types";

const TYPES: RepositoryCreate["repository_type"][] = ["teacher_reference", "institution_owned", "previous_submissions", "open_access_research", "public_domain", "licensed_web"];

export default function RepositoriesPage() {
  const t = useT();
  const f = useFormat();
  const repos = useRepositories();
  const [creating, setCreating] = useState(false);
  const types = t.repos.types as Record<string, string>;
  const scopes = t.repos.scopes as Record<string, string>;
  return (
    <>
      <PageHeader
        title={t.repos.title}
        intro={t.repos.intro}
        actions={
          <>
            <Link href="/repositories/search" className="text-sm">
              {t.repos.searchSources}
            </Link>
            <Button variant="primary" icon={<Plus aria-hidden className="size-4" />} onClick={() => setCreating(true)}>
              {t.repos.new}
            </Button>
          </>
        }
      />
      {repos.isPending ? (
        <Loading />
      ) : repos.isError ? (
        <ErrorNote error={repos.error} onRetry={() => void repos.refetch()} />
      ) : repos.data.items.length === 0 ? (
        <Empty title={t.repos.empty} />
      ) : (
        <Table caption={t.repos.title}>
          <thead>
            <tr>
              <th className={th}>{t.app.nameCol}</th>
              <th className={th}>{t.repos.type}</th>
              <th className={th}>{t.repos.scope}</th>
              <th className={`${th} text-right`}>{t.repos.sources}</th>
              <th className={`${th} text-right`}>{t.repos.indexedSources}</th>
              <th className={th}>{t.repos.indexing}</th>
              <th className={th}>{t.repos.lastIndexed}</th>
            </tr>
          </thead>
          <tbody>
            {repos.data.items.map((r) => (
              <tr key={r.id} className="hover:bg-surface-2">
                <td className={`${td} max-w-[22rem]`}>
                  <Link href={`/repositories/${r.id}`} className="font-medium [overflow-wrap:anywhere]">
                    {r.name}
                  </Link>
                  {r.status !== "active" && (
                    <span className="ml-2">
                      <StatusPill status={r.status} />
                    </span>
                  )}
                </td>
                <td className={td}>{types[r.repository_type] ?? r.repository_type}</td>
                <td className={td}>{scopes[r.scope] ?? r.scope}</td>
                <td className={`${td} tabular text-right`}>{f.int(r.source_count)}</td>
                <td className={`${td} tabular text-right`}>{f.int(r.indexed_source_count)}</td>
                <td className={td}>
                  <StatusPill status={r.indexing_status} />
                </td>
                <td className={`${td} tabular`}>{f.date(r.last_indexed_at)}</td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <RepositoryForm open={creating} onClose={() => setCreating(false)} />
    </>
  );
}

function RepositoryForm({ open, onClose }: { open: boolean; onClose: () => void }) {
  const t = useT();
  const qc = useQueryClient();
  const toast = useToast();
  const institutionId = useDefaultInstitution();
  const { perms } = useSession();
  const classrooms = useClassrooms(false);
  // only scopes the server accepts from this user: institution-wide needs an institution admin
  const canInstitution = perms.isPlatformAdmin || (!!institutionId && perms.adminInstitutionIds.includes(institutionId));
  const scopes = (canInstitution ? ["institution", "classroom", "owner"] : ["owner", "classroom"]) as RepositoryCreate["scope"][];
  const blank = (): RepositoryCreate => ({ name: "", repository_type: "teacher_reference", scope: scopes[0], passage_visibility: "full" });
  const [form, setForm] = useState<RepositoryCreate>(blank);
  const [touched, setTouched] = useState(false);
  const save = useMutation({
    mutationFn: () =>
      api<RepositoryOut>("/repositories", {
        method: "POST",
        json: { ...form, name: form.name.trim(), institution_id: institutionId, classroom_id: form.scope === "classroom" ? form.classroom_id : null, description: form.description?.trim() || null },
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["repositories"] });
      toast(t.app.saved);
      setForm(blank());
      setTouched(false);
      onClose();
    },
  });
  const valid = form.name.trim() && (form.scope !== "classroom" || form.classroom_id);
  const submit = () => {
    setTouched(true);
    if (valid) save.mutate();
  };
  const set = (p: Partial<RepositoryCreate>) => setForm({ ...form, ...p });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t.repos.new}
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
        <Field label={t.app.nameCol} error={touched && !form.name.trim() ? t.app.required : null}>
          <Input value={form.name} maxLength={200} onChange={(e) => set({ name: e.target.value })} />
        </Field>
        <Field label={t.repos.type} hint={t.repos.typeHelp}>
          <Select value={form.repository_type} onChange={(e) => set({ repository_type: e.target.value as RepositoryCreate["repository_type"] })}>
            {TYPES.map((x) => (
              <option key={x} value={x}>
                {(t.repos.types as Record<string, string>)[x]}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={t.repos.scope}>
          <Select value={form.scope} onChange={(e) => set({ scope: e.target.value as RepositoryCreate["scope"] })}>
            {scopes.map((x) => (
              <option key={x} value={x}>
                {t.repos.scopes[x]}
              </option>
            ))}
          </Select>
        </Field>
        {form.scope === "classroom" && (
          <Field label={t.overview.classroom} error={touched && !form.classroom_id ? t.app.required : null}>
            <Select value={form.classroom_id ?? ""} onChange={(e) => set({ classroom_id: e.target.value || null })}>
              <option value="">—</option>
              {classrooms.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        <Field label={t.repos.visibility} hint={t.repos.visibilityHelp}>
          <Select value={form.passage_visibility ?? "full"} onChange={(e) => set({ passage_visibility: e.target.value as "full" | "match_only" })}>
            <option value="full">{t.repos.visibilities.full}</option>
            <option value="match_only">{t.repos.visibilities.match_only}</option>
          </Select>
        </Field>
        <Field label={t.classrooms.description} optional>
          <Textarea rows={2} maxLength={2000} value={form.description ?? ""} onChange={(e) => set({ description: e.target.value })} />
        </Field>
        {save.isError && <ErrorNote error={save.error} />}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
