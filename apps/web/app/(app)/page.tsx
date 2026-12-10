"use client";

import { useQuery } from "@tanstack/react-query";
import { FilePlus2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { CountRow, Empty, ErrorNote, Field, Input, LinkButton, Loading, PageHeader, Panel, Pill, Select, StatusPill, Table, td, th, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { useFormat, useT } from "@/lib/i18n";
import { qs, useClassrooms, useHealth } from "@/lib/queries";
import { useSession } from "@/lib/session";
import type { OverviewOut } from "@/lib/types";

export default function OverviewPage() {
  const t = useT();
  const f = useFormat();
  const { perms } = useSession();
  const member = perms.institutionIds.length > 0;
  const [draft, setDraft] = useState({ from: "", to: "", classroom: "" });
  const [filters, setFilters] = useState(draft);
  const classrooms = useClassrooms(true);
  const health = useHealth();
  const q = useQuery({
    queryKey: ["overview", filters],
    queryFn: () =>
      api<OverviewOut>(
        `/overview${qs({
          from: filters.from ? new Date(`${filters.from}T00:00:00`).toISOString() : undefined,
          // "to" is inclusive in the form: send the start of the next day
          to: filters.to ? new Date(new Date(`${filters.to}T00:00:00`).getTime() + 86_400_000).toISOString() : undefined,
          classroom_id: filters.classroom || undefined,
        })}`,
      ),
    enabled: member,
  });
  const o = q.data;

  return (
    <>
      <PageHeader
        title={t.overview.title}
        intro={t.overview.intro}
        actions={member && <LinkButton href="/analyses/new" variant="primary" icon={<FilePlus2 aria-hidden className="size-4" />}>{t.overview.startAnalysis}</LinkButton>}
      />
      {member && (
        <form
          className="mb-6 flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            setFilters(draft);
          }}
        >
          <Field label={t.overview.from} className="w-40">
            <Input type="date" value={draft.from} max={draft.to || undefined} onChange={(e) => setDraft({ ...draft, from: e.target.value })} />
          </Field>
          <Field label={t.overview.to} className="w-40">
            <Input type="date" value={draft.to} min={draft.from || undefined} onChange={(e) => setDraft({ ...draft, to: e.target.value })} />
          </Field>
          <Field label={t.overview.classroom} className="w-60">
            <Select value={draft.classroom} onChange={(e) => setDraft({ ...draft, classroom: e.target.value })}>
              <option value="">{t.overview.allClassrooms}</option>
              {classrooms.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex gap-2">
            <Button type="submit">{t.overview.apply}</Button>
            <Button
              variant="ghost"
              onClick={() => {
                const empty = { from: "", to: "", classroom: "" };
                setDraft(empty);
                setFilters(empty);
              }}
            >
              {t.overview.reset}
            </Button>
          </div>
        </form>
      )}

      {member && q.isPending && <Loading />}
      {q.error && <ErrorNote error={q.error} onRetry={() => void q.refetch()} />}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="flex min-w-0 flex-col gap-6">
          {o && (
            <>
              <section aria-labelledby="ov-docs">
                <h2 id="ov-docs" className="mb-2 text-sm font-semibold text-ink-2">{t.overview.documents}</h2>
                <CountRow
                  items={[
                    { label: t.overview.docsTotal, value: f.int(o.documents.total), href: "/documents" },
                    { label: t.overview.docsProcessed, value: f.int(o.documents.processed) },
                    { label: t.overview.docsProcessing, value: f.int(o.documents.processing) },
                    { label: t.overview.docsFailed, value: o.documents.failed, tone: "error" },
                  ]}
                />
              </section>
              <section aria-labelledby="ov-an">
                <h2 id="ov-an" className="mb-2 text-sm font-semibold text-ink-2">{t.overview.analyses}</h2>
                <CountRow
                  items={[
                    { label: t.overview.simCompleted, value: f.int(o.analyses.similarity_completed) },
                    { label: t.overview.aiAvailable, value: f.int(o.analyses.ai_writing_available) },
                    { label: t.overview.aiInconclusive, value: f.int(o.analyses.ai_writing_inconclusive) },
                    { label: t.overview.aiNotAnalysed, value: f.int(o.analyses.ai_writing_not_analysed) },
                  ]}
                />
              </section>
              <section aria-labelledby="ov-jobs">
                <h2 id="ov-jobs" className="mb-2 text-sm font-semibold text-ink-2">{t.overview.jobs}</h2>
                <CountRow
                  items={[
                    { label: t.overview.jobsQueued, value: f.int(o.jobs.queued) },
                    { label: t.overview.jobsRunning, value: f.int(o.jobs.running) },
                    { label: t.overview.jobsFailed, value: o.jobs.failed, tone: "error" },
                    { label: t.overview.repositories, value: f.int(o.repositories.available), href: "/repositories" },
                  ]}
                />
                <p className="mt-2 text-xs text-ink-3">{t.overview.countsNote}</p>
              </section>
              <Panel title={t.overview.recent} bodyClassName="p-0">
                {o.recent_documents.length === 0 ? (
                  <div className="px-5">
                    <Empty title={t.overview.noRecent} />
                  </div>
                ) : (
                  <Table caption={t.overview.recent}>
                    <thead>
                      <tr>
                        <th scope="col" className={`${th} pl-5`}>{t.history.titleCol}</th>
                        <th scope="col" className={th}>{t.history.submitted}</th>
                        <th scope="col" className={th}>{t.history.language}</th>
                        <th scope="col" className={`${th} text-right`}>{t.history.words}</th>
                        <th scope="col" className={`${th} pr-5`}>{t.history.processing}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {o.recent_documents.map((d) => (
                        <tr key={d.id} className="hover:bg-surface-2">
                          <td className={`${td} max-w-[28rem] pl-5`}>
                            <Link href={`/documents/${d.id}`} className="font-medium text-ink [overflow-wrap:anywhere] hover:text-accent-text">
                              {d.title}
                            </Link>
                          </td>
                          <td className={`${td} tabular whitespace-nowrap text-ink-2`}>{f.date(d.created_at)}</td>
                          <td className={`${td} text-ink-2`}>{f.language(d.language)}</td>
                          <td className={`${td} tabular text-right text-ink-2`}>{f.int(d.word_count)}</td>
                          <td className={`${td} pr-5`}>
                            <StatusPill status={d.processing_status} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </Table>
                )}
              </Panel>
            </>
          )}
        </div>

        <div className="flex flex-col gap-6">
          <Panel title={t.overview.systemStatus}>
            {health.data ? (
              <ul className="flex flex-col gap-2 text-sm">
                <li className="flex items-center justify-between gap-2">
                  <span className="text-ink-2">{t.app.status}</span>
                  <StatusPill status={health.data.status} />
                </li>
                {Object.entries(health.data.components).map(([k, v]) => (
                  <li key={k} className="flex items-center justify-between gap-2">
                    <span className="text-ink-3 capitalize">{k}</span>
                    <StatusPill status={v} />
                  </li>
                ))}
              </ul>
            ) : (
              <Loading />
            )}
          </Panel>
          {o && (
            <Panel title={t.overview.capabilities}>
              <ul className="flex flex-col gap-2">
                {o.capabilities.map((c) => (
                  <li key={c.code}>
                    <Pill tone={c.available ? "ok" : "off"}>
                      {(t.capability as Record<string, string>)[c.code] ?? c.code}
                    </Pill>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      </div>
    </>
  );
}
