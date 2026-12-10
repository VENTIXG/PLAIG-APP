"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { InstitutionPicker, useAdminInstitutions } from "@/components/InstitutionPicker";
import { ErrorNote, Facts, Loading, Notice, PageHeader, Panel, StatusPill, Table, td, th } from "@/components/ui";
import { api } from "@/lib/api";
import { useFormat, useT } from "@/lib/i18n";
import type { RetentionOut } from "@/lib/types";

export default function PrivacyPage() {
  const t = useT();
  const f = useFormat();
  const insts = useAdminInstitutions();
  const [chosen, setChosen] = useState("");
  const inst = chosen || insts.items[0]?.id || "";
  const q = useQuery({ queryKey: ["retention", inst], enabled: !!inst, queryFn: () => api<RetentionOut>(`/institutions/${inst}/retention`) });
  return (
    <>
      <PageHeader title={t.admin.privacy} intro={t.admin.privacyIntro} />
      <Notice tone="neutral" className="mb-5">
        {t.admin.legalReview}
      </Notice>
      {insts.items.length > 1 && <InstitutionPicker value={inst} onChange={setChosen} />}
      {!inst ? null : q.isPending ? (
        <Loading />
      ) : q.isError ? (
        <ErrorNote error={q.error} />
      ) : (
        <div className="flex flex-col gap-5">
          <Panel>
            <Facts
              items={[
                [t.admin.defaultRetention, q.data.installation_default_retention_days ? `${f.int(q.data.installation_default_retention_days)} ${t.admin.days}` : t.admin.keepUntilDeleted],
                [t.admin.externalTransmission, q.data.external_transmission_enabled ? t.admin.on : t.admin.off],
              ]}
            />
          </Panel>
          <Panel title={t.admin.policies}>
            {q.data.policies.length === 0 ? (
              <p className="text-sm text-ink-3">{t.admin.noPolicies}</p>
            ) : (
              <Table caption={t.admin.policies}>
                <thead>
                  <tr>
                    <th className={th}>{t.app.nameCol}</th>
                    <th className={th}>{t.admin.appliesTo}</th>
                    <th className={`${th} text-right`}>{t.admin.days}</th>
                    <th className={th}>{t.admin.action}</th>
                    <th className={th}>{t.app.status}</th>
                  </tr>
                </thead>
                <tbody>
                  {q.data.policies.map((p) => (
                    <tr key={p.id}>
                      <td className={td}>{p.name}</td>
                      <td className={`${td} font-mono text-xs`}>{p.applies_to}</td>
                      <td className={`${td} tabular text-right`}>{f.int(p.retain_days)}</td>
                      <td className={`${td} font-mono text-xs`}>{p.action}</td>
                      <td className={td}>
                        <StatusPill status={p.is_active ? "active" : "archived"} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Panel>
        </div>
      )}
    </>
  );
}
