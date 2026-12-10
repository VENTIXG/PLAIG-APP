"use client";

import { ErrorNote, Facts, Loading, PageHeader, Panel, Pill, Table, td, th } from "@/components/ui";
import { useT } from "@/lib/i18n";
import { useCoverage } from "@/lib/queries";

export default function ProvidersPage() {
  const t = useT();
  const c = useCoverage();
  return (
    <>
      <PageHeader title={t.admin.providers} intro={t.admin.providersIntro} />
      {c.isPending ? (
        <Loading />
      ) : c.isError ? (
        <ErrorNote error={c.error} />
      ) : (
        <div className="flex flex-col gap-5">
          <Panel>
            <Facts
              items={[
                [t.similarityPage.local, <Pill key="l" tone={c.data.local_repositories.available ? "ok" : "off"}>{c.data.local_repositories.available ? t.status.available : t.status.unavailable}</Pill>],
                [t.similarityPage.urlFetch, <span key="u" className="font-mono text-xs">{c.data.url_ingestion.code}</span>],
              ]}
            />
            <p className="mt-3 text-xs text-ink-3">{c.data.statement}</p>
          </Panel>
          <Table caption={t.admin.providers}>
            <thead>
              <tr>
                <th className={th}>{t.admin.provider}</th>
                <th className={th}>{t.admin.kind}</th>
                <th className={th}>{t.app.status}</th>
                <th className={th}>{t.admin.reason}</th>
              </tr>
            </thead>
            <tbody>
              {c.data.providers.map((p) => (
                <tr key={p.provider}>
                  <td className={td}>{p.provider}</td>
                  <td className={`${td} font-mono text-xs`}>{p.kind}</td>
                  <td className={td}>
                    <Pill tone={p.available ? "ok" : "off"}>{p.available ? t.status.available : t.status.unavailable}</Pill>
                    <span className="ml-2 font-mono text-xs text-ink-3">{p.code}</span>
                  </td>
                  <td className={`${td} text-sm text-ink-2`}>{p.reason}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      )}
    </>
  );
}
