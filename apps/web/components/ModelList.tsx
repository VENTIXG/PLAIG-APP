"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { ConfirmDialog, useToast } from "@/components/overlay";
import { Button, Empty, ErrorNote, Loading, StatusPill, Table, td, th } from "@/components/ui";
import { api } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { useModels } from "@/lib/queries";
import { useSession } from "@/lib/session";
import type { ModelOut } from "@/lib/types";

/** Registered models. Status changes are offered only to platform administrators, and only the
 * transitions the server allows (withdraw, deprecate); validation is a command-line step. */
export function ModelList({ manage = false }: { manage?: boolean }) {
  const t = useT();
  const f = useFormat();
  const qc = useQueryClient();
  const toast = useToast();
  const { perms } = useSession();
  const models = useModels();
  const [target, setTarget] = useState<{ m: ModelOut; status: "withdrawn" | "deprecated" } | null>(null);
  const change = useMutation({
    mutationFn: ({ m, status }: { m: ModelOut; status: string }) => api<ModelOut>(`/admin/models/${m.id}`, { method: "PATCH", json: { status } }),
    onSuccess: () => {
      setTarget(null);
      toast(t.app.saved);
      void qc.invalidateQueries({ queryKey: ["models"] });
    },
  });
  const canChange = manage && perms.isPlatformAdmin;
  if (models.isPending) return <Loading />;
  if (models.isError) return <ErrorNote error={models.error} />;
  if (!models.data.length) return <Empty title={t.models.none} />;
  return (
    <>
      <Table caption={t.models.title}>
        <thead>
          <tr>
            <th className={th}>{t.models.name}</th>
            <th className={th}>{t.models.task}</th>
            <th className={th}>{t.models.languages}</th>
            <th className={th}>{t.models.status}</th>
            <th className={th}>{t.models.evaluation}</th>
            <th className={th}>{t.models.validatedAt}</th>
            {canChange && (
              <th className={th}>
                <span className="sr-only">{t.app.actions}</span>
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {models.data.map((m) => (
            <tr key={m.id}>
              <td className={td}>
                <Link href={`/models/${m.id}`} className="font-medium">
                  {m.name} {m.version}
                </Link>
              </td>
              <td className={`${td} font-mono text-xs`}>{m.task}</td>
              <td className={td}>{m.languages.map((l) => f.language(l)).join(", ") || "—"}</td>
              <td className={td}>
                <StatusPill status={m.status} />
              </td>
              <td className={td}>{m.has_evaluation ? t.app.yes : t.app.no}</td>
              <td className={`${td} tabular`}>{f.day(m.validated_at)}</td>
              {canChange && (
                <td className={`${td} text-right whitespace-nowrap`}>
                  {m.status !== "withdrawn" && (
                    <Button size="sm" variant="ghost" onClick={() => setTarget({ m, status: "withdrawn" })}>
                      {t.models.withdraw}
                    </Button>
                  )}
                  {m.status === "validated" && (
                    <Button size="sm" variant="ghost" onClick={() => setTarget({ m, status: "deprecated" })}>
                      {t.models.deprecate}
                    </Button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </Table>
      {manage && !perms.isPlatformAdmin && <p className="mt-3 text-xs text-ink-3">{t.models.platformOnly}</p>}
      <p className="mt-3 text-xs text-ink-3">{t.models.validationNote}</p>
      <ConfirmDialog
        open={!!target}
        danger
        busy={change.isPending}
        title={target?.status === "deprecated" ? t.models.deprecateConfirmTitle : t.models.withdrawConfirmTitle}
        body={
          <>
            {fmt(t.models.withdrawConfirmBody, { name: target?.m.name ?? "", version: target?.m.version ?? "" })}
            {change.isError && <ErrorNote className="mt-3" error={change.error} />}
          </>
        }
        confirmLabel={target?.status === "deprecated" ? t.models.deprecate : t.models.withdraw}
        onClose={() => setTarget(null)}
        onConfirm={() => target && change.mutate(target)}
      />
    </>
  );
}
