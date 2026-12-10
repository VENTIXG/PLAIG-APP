"use client";

import { ErrorNote, Loading, PageHeader, Panel, Pill, StatusPill, Table, td, th } from "@/components/ui";
import { useT } from "@/lib/i18n";
import { formatBytes } from "@/lib/format";
import { useCapabilities, useHealth, useOperations } from "@/lib/queries";
import { useSession } from "@/lib/session";

export default function HealthPage() {
  const t = useT();
  const health = useHealth();
  const caps = useCapabilities();
  const { isPlatformAdmin } = useSession().perms;
  const ops = useOperations(isPlatformAdmin);
  return (
    <>
      <PageHeader
        title={t.admin.health}
        intro={t.admin.healthIntro}
        actions={
          <button type="button" className="text-sm text-accent-text underline" onClick={() => (void health.refetch(), void caps.refetch(), isPlatformAdmin && void ops.refetch())}>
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
      {isPlatformAdmin && (
        <div className="mt-5">
          <Panel title={t.admin.opsOperations}>
            {ops.isPending ? (
              <Loading />
            ) : ops.isError ? (
              <ErrorNote error={ops.error} />
            ) : (
              <>
                <dl className="mb-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
                  {[
                    [t.admin.opsQueueDepth, ops.data.queue.depth ?? "—"],
                    [t.admin.opsWorkersResponding, ops.data.workers.responding ?? "—"],
                    [t.admin.opsStalledJobs, ops.data.jobs.running_with_stale_heartbeat + ops.data.jobs.queued_older_than_requeue_window],
                    [t.admin.opsFreeStorage, ops.data.storage.free_bytes == null ? "—" : formatBytes(ops.data.storage.free_bytes)],
                  ].map(([label, value]) => (
                    <div key={String(label)}>
                      <dt className="text-xs text-ink-2">{label}</dt>
                      <dd className="font-mono text-lg tabular-nums">{value}</dd>
                    </div>
                  ))}
                </dl>
                <Table caption={t.admin.opsLast24h}>
                  <thead>
                    <tr>
                      <th className={th}>{t.admin.kind}</th>
                      <th className={th}>{t.admin.opsFinished}</th>
                      <th className={th}>{t.admin.opsFailed}</th>
                      <th className={th}>{t.admin.opsMedianDuration}</th>
                      <th className={th}>{t.admin.opsP95Duration}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(ops.data.processing_last_24h).map(([k, m]) => (
                      <tr key={k}>
                        <td className={`${td} font-mono text-xs`}>{k}</td>
                        <td className={`${td} tabular-nums`}>{m.finished}</td>
                        <td className={`${td} tabular-nums`}>{m.failed}</td>
                        <td className={`${td} tabular-nums`}>{m.duration_s_p50 == null ? t.admin.opsNotMeasured : `${m.duration_s_p50.toFixed(2)} s`}</td>
                        <td className={`${td} tabular-nums`}>{m.duration_s_p95 == null ? t.admin.opsNotMeasured : `${m.duration_s_p95.toFixed(2)} s`}</td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </>
            )}
          </Panel>
        </div>
      )}
    </>
  );
}
