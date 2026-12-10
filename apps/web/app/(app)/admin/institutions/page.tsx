"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useToast } from "@/components/overlay";
import { Button, Empty, ErrorNote, Field, Input, Loading, PageHeader, Panel, StatusPill, Table, td, th } from "@/components/ui";
import { api } from "@/lib/api";
import { useFormat, useT } from "@/lib/i18n";
import type { InstitutionOut } from "@/lib/types";

export default function InstitutionsPage() {
  const t = useT();
  const f = useFormat();
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["institutions"], queryFn: () => api<InstitutionOut[]>("/admin/institutions") });
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const slugOk = /^[a-z0-9][a-z0-9-]{0,79}$/.test(slug);
  const create = useMutation({
    mutationFn: () => api<InstitutionOut>("/admin/institutions", { method: "POST", json: { name: name.trim(), slug } }),
    onSuccess: () => {
      setName("");
      setSlug("");
      toast(t.app.saved);
      void qc.invalidateQueries({ queryKey: ["institutions"] });
    },
  });
  return (
    <>
      <PageHeader title={t.admin.institutions} intro={t.admin.institutionsIntro} />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
        <div>
          {list.isPending ? (
            <Loading />
          ) : list.isError ? (
            <ErrorNote error={list.error} />
          ) : list.data.length === 0 ? (
            <Empty title={t.app.none} />
          ) : (
            <Table caption={t.admin.institutions}>
              <thead>
                <tr>
                  <th className={th}>{t.app.nameCol}</th>
                  <th className={th}>{t.admin.slug}</th>
                  <th className={th}>{t.app.status}</th>
                  <th className={th}>{t.app.created}</th>
                </tr>
              </thead>
              <tbody>
                {list.data.map((i) => (
                  <tr key={i.id}>
                    <td className={`${td} [overflow-wrap:anywhere]`}>{i.name}</td>
                    <td className={`${td} font-mono text-xs`}>{i.slug}</td>
                    <td className={td}>
                      <StatusPill status={i.status} />
                    </td>
                    <td className={`${td} tabular`}>{f.day(i.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </div>
        <Panel title={t.admin.newInstitution}>
          <form
            className="flex flex-col gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              if (name.trim() && slugOk) create.mutate();
            }}
          >
            <Field label={t.app.nameCol}>
              <Input value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
            </Field>
            <Field label={t.admin.slug} hint={t.admin.slugHelp} error={slug && !slugOk ? t.admin.slugHelp : null}>
              <Input value={slug} maxLength={80} onChange={(e) => setSlug(e.target.value.toLowerCase())} />
            </Field>
            {create.isError && <ErrorNote error={create.error} />}
            <div>
              <Button type="submit" variant="primary" disabled={!name.trim() || !slugOk} loading={create.isPending}>
                {t.app.create}
              </Button>
            </div>
          </form>
        </Panel>
      </div>
    </>
  );
}
