"use client";

import { ErrorNote, Loading, PageHeader, Panel, Pill, StatusPill, Table, td, th } from "@/components/ui";
import { useT } from "@/lib/i18n";
import { useCapabilities, useHealth } from "@/lib/queries";

export default function HealthPage() {
  const t = useT();
  const health = useHealth();
  const caps = useCapabilities();
  return (
    <>
      <PageHeader
        title={t.admin.health}
        intro={t.admin.healthIntro}
        actions={
          <button type="button" className="text-sm text-accent-text underline" onClick={() => (void health.refetch(), void caps.refetch())}>
            {t.app.retry}
          </button>
        }
      />
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title={t.admin.component} actions={health.data && <StatusPill status={health.data.status} />}>
          {health.isPending ? (
            <Loading />
          ) : (
            <Table caption={t.admin.component}>
              <tbody>
                {Object.entries(health.data?.components ?? {}).map(([k, v]) => (
                  <tr key={k}>
                    <td className={`${td} font-mono text-xs`}>{k}</td>
                    <td className={td}>
                      <StatusPill status={v} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </Panel>
        <Panel title={t.overview.capabilities}>
          {caps.isPending ? (
            <Loading />
          ) : caps.isError ? (
            <ErrorNote error={caps.error} />
          ) : (
            <Table caption={t.overview.capabilities}>
              <thead>
                <tr>
                  <th className={th}>{t.admin.kind}</th>
                  <th className={th}>{t.app.status}</th>
                  <th className={th}>{t.admin.reason}</th>
                </tr>
              </thead>
              <tbody>
                {caps.data.map((c) => (
                  <tr key={c.code}>
                    <td className={`${td} font-mono text-xs [overflow-wrap:anywhere]`}>{c.code}</td>
                    <td className={td}>
                      <Pill tone={c.available ? "ok" : "off"}>{c.available ? t.status.available : t.status.unavailable}</Pill>
                    </td>
                    <td className={`${td} text-xs text-ink-2`}>{c.detail}</td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </Panel>
      </div>
    </>
  );
}
