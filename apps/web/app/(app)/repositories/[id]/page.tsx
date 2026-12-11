"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, Trash2, UploadCloud } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { ConfirmDialog, useToast } from "@/components/overlay";
import { Button, Empty, ErrorNote, Facts, Field, Input, Loading, Mono, Notice, PageHeader, Panel, Select, StatusPill, Table, td, th } from "@/components/ui";
import { api, safeExternalUrl, uploadFile } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { exceedsUploadLimit } from "@/lib/files";
import { useCapabilities, useLimits } from "@/lib/queries";
import type { JobRef, RepositoryOut, SourceList, SourceOut } from "@/lib/types";

const PAGE = 50;

export default function RepositoryPage() {
  const { id } = useParams<{ id: string }>();
  const t = useT();
  const f = useFormat();
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const [offset, setOffset] = useState(0);
  const repo = useQuery({ queryKey: ["repository", id], queryFn: () => api<RepositoryOut>(`/repositories/${id}`) });
  const sources = useQuery({
    queryKey: ["sources", id, offset],
    queryFn: () => api<SourceList>(`/repositories/${id}/sources?limit=${PAGE}&offset=${offset}`),
    refetchInterval: (q) =>
      q.state.data?.items.some((s) => !s.latest_version || ["pending", "indexing", "queued", "processing"].includes(s.latest_version.indexing_status)) ? 3000 : false,
  });
  const stats = useQuery({
    queryKey: ["repo-stats", id],
    queryFn: () => api<{ fingerprints: number; distinct_hashes: number; versions_by_status: Record<string, number> }>(`/repositories/${id}/stats`),
  });
  const [delRepo, setDelRepo] = useState(false);
  const [delSource, setDelSource] = useState<SourceOut | null>(null);

  const refresh = () => {
    for (const k of [["repository", id], ["sources", id], ["repo-stats", id], ["repositories"]]) void qc.invalidateQueries({ queryKey: k });
  };
  const reindex = useMutation({
    mutationFn: () => api<JobRef>(`/repositories/${id}/reindex`, { method: "POST" }),
    onSuccess: () => {
      toast(t.repos.reindexStarted);
      refresh();
    },
  });
  const reindexSource = useMutation({
    mutationFn: (sid: string) => api(`/sources/${sid}/reindex`, { method: "POST" }),
    onSuccess: () => {
      toast(t.repos.reindexStarted);
      refresh();
    },
  });
  const removeRepo = useMutation({
    mutationFn: () => api(`/repositories/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["repositories"] });
      router.push("/repositories");
    },
  });
  const removeSource = useMutation({
    mutationFn: (sid: string) => api(`/sources/${sid}`, { method: "DELETE" }),
    onSuccess: () => {
      setDelSource(null);
      refresh();
    },
  });

  if (repo.isPending) return <Loading />;
  if (repo.isError) return <ErrorNote error={repo.error} onRetry={() => void repo.refetch()} />;
  const r = repo.data;
  const manage = r.can_manage !== false;
  const total = sources.data?.total ?? 0;

  return (
    <>
      <PageHeader
        title={r.name}
        intro={r.description ?? undefined}
        actions={
          manage && (
            <>
              <Button icon={<RefreshCw aria-hidden className="size-4" />} loading={reindex.isPending} onClick={() => reindex.mutate()}>
                {t.repos.reindex}
              </Button>
              <Button variant="ghost" className="text-danger" icon={<Trash2 aria-hidden className="size-4" />} onClick={() => setDelRepo(true)}>
                {t.app.delete}
              </Button>
            </>
          )
        }
      />
      {reindex.isError && <ErrorNote className="mb-4" error={reindex.error} />}
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
        <div className="flex min-w-0 flex-col gap-5">
          <Panel title={t.repos.details}>
            <Facts
              items={[
                [t.repos.type, (t.repos.types as Record<string, string>)[r.repository_type] ?? r.repository_type],
                [t.repos.scope, (t.repos.scopes as Record<string, string>)[r.scope] ?? r.scope],
                [t.repos.visibility, (t.repos.visibilities as Record<string, string>)[r.passage_visibility] ?? r.passage_visibility],
                [t.repos.sources, f.int(r.source_count)],
                [t.repos.indexedSources, f.int(r.indexed_source_count)],
                [t.repos.indexing, <StatusPill key="s" status={r.indexing_status} />],
                [t.repos.lastIndexed, f.date(r.last_indexed_at)],
                [t.repos.retention, r.retention_days ? fmt(t.repos.retentionDays, { n: r.retention_days }) : t.wizard.retentionNone],
                ...(stats.data
                  ? ([
                      [t.repos.fingerprints, f.int(stats.data.fingerprints)],
                      [t.repos.versionsByStatus, Object.entries(stats.data.versions_by_status).map(([k, n]) => `${(t.status as Record<string, string>)[k] ?? k}: ${f.int(n)}`).join(" · ") || "—"],
                    ] as [string, string][])
                  : []),
              ]}
            />
          </Panel>
          <Panel title={t.repos.sources}>
            {sources.isPending ? (
              <Loading />
            ) : sources.isError ? (
              <ErrorNote error={sources.error} />
            ) : sources.data.items.length === 0 ? (
              <Empty title={t.repos.noSources} />
            ) : (
              <>
                <Table caption={t.repos.sources}>
                  <thead>
                    <tr>
                      <th className={th}>{t.repos.sourceTitle}</th>
                      <th className={th}>{t.repos.indexing}</th>
                      <th className={th}>{t.app.created}</th>
                      <th className={th}>
                        <span className="sr-only">{t.app.actions}</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {sources.data.items.map((s) => {
                      const url = safeExternalUrl(s.url);
                      return (
                        <tr key={s.id}>
                          <td className={`${td} max-w-[24rem]`}>
                            <span className="block font-medium [overflow-wrap:anywhere]">{s.title}</span>
                            <span className="block text-xs text-ink-3 [overflow-wrap:anywhere]">
                              {[s.author, s.publication_date, s.original_language && f.language(s.original_language)].filter(Boolean).join(" · ")}
                            </span>
                            {url && (
                              <a href={url} target="_blank" rel="noopener noreferrer nofollow" className="text-xs [overflow-wrap:anywhere]">
                                {url}
                              </a>
                            )}
                            {s.duplicate_of_source_id && <span className="block text-xs text-warn">{t.status.duplicate}</span>}
                          </td>
                          <td className={td}>
                            <StatusPill status={s.latest_version?.indexing_status ?? "pending"} />
                            {s.latest_version?.indexing_error && <span className="mt-1 block text-xs text-danger">{s.latest_version.indexing_error}</span>}
                          </td>
                          <td className={`${td} tabular`}>{f.day(s.created_at)}</td>
                          <td className={`${td} text-right whitespace-nowrap`}>
                            {manage && (
                              <>
                                <Button size="sm" variant="ghost" disabled={reindexSource.isPending} onClick={() => reindexSource.mutate(s.id)}>
                                  {t.repos.reindex}
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  aria-label={`${t.repos.deleteSource}: ${s.title}`}
                                  icon={<Trash2 aria-hidden className="size-4" />}
                                  onClick={() => {
                                    removeSource.reset();
                                    setDelSource(s);
                                  }}
                                />
                              </>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </Table>
                <nav aria-label={t.app.page} className="mt-3 flex items-center justify-between text-sm text-ink-3">
                  <span className="tabular">{fmt(t.app.showing, { from: f.int(offset + 1), to: f.int(Math.min(offset + PAGE, total)), total: f.int(total) })}</span>
                  <span className="flex gap-2">
                    <Button size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                      {t.app.previous}
                    </Button>
                    <Button size="sm" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>
                      {t.app.next}
                    </Button>
                  </span>
                </nav>
              </>
            )}
            {reindexSource.isError && <ErrorNote className="mt-3" error={reindexSource.error} />}
          </Panel>
        </div>
        {manage && <AddSource repositoryId={id} onAdded={refresh} />}
      </div>
      <ConfirmDialog
        open={delRepo}
        danger
        busy={removeRepo.isPending}
        title={t.repos.deleteConfirmTitle}
        body={
          <>
            {fmt(t.repos.deleteConfirmBody, { name: r.name, n: f.int(r.source_count) })}
            {removeRepo.isError && <ErrorNote className="mt-3" error={removeRepo.error} />}
          </>
        }
        confirmLabel={t.app.delete}
        onClose={() => setDelRepo(false)}
        onConfirm={() => removeRepo.mutate()}
      />
      <ConfirmDialog
        open={!!delSource}
        danger
        busy={removeSource.isPending}
        title={t.repos.deleteSource}
        body={
          <>
            {fmt(t.repos.deleteSourceBody, { title: delSource?.title ?? "" })}
            {removeSource.isError && <ErrorNote className="mt-3" error={removeSource.error} />}
          </>
        }
        confirmLabel={t.app.delete}
        onClose={() => setDelSource(null)}
        onConfirm={() => delSource && removeSource.mutate(delSource.id)}
      />
    </>
  );
}

function AddSource({ repositoryId, onAdded }: { repositoryId: string; onAdded: () => void }) {
  const t = useT();
  const f = useFormat();
  const toast = useToast();
  const caps = useCapabilities();
  const urlEnabled = !!caps.data?.find((c) => c.code === "URL_INGESTION_ENABLED")?.available;
  const maxUpload = useLimits().data?.max_upload_bytes;
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const tooLarge = !!file && exceedsUploadLimit(file.size, maxUpload);
  const [meta, setMeta] = useState({ title: "", author: "", url: "", publication_date: "", license: "", original_language: "" });
  const [sent, setSent] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [pageUrl, setPageUrl] = useState("");
  const addUrl = useMutation({
    mutationFn: () => api<SourceOut>(`/repositories/${repositoryId}/sources/url`, { method: "POST", json: { url: pageUrl.trim() } }),
    onSuccess: () => {
      setPageUrl("");
      toast(t.repos.sourceAdded);
      onAdded();
    },
  });

  async function submit() {
    if (!file || tooLarge) return;
    setBusy(true);
    setError(null);
    try {
      await uploadFile<SourceOut>(`/repositories/${repositoryId}/sources`, file, meta, (s) => setSent(s));
      setFile(null);
      setMeta({ title: "", author: "", url: "", publication_date: "", license: "", original_language: "" });
      toast(t.repos.sourceAdded);
      onAdded();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      setSent(null);
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <Panel title={t.repos.upload} description={t.repos.uploadHelp}>
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          <div>
            <Button size="sm" icon={<UploadCloud aria-hidden className="size-4" />} onClick={() => input.current?.click()}>
              {t.wizard.browse}
            </Button>
            <input ref={input} type="file" className="sr-only" tabIndex={-1} aria-hidden aria-label={t.repos.upload} accept=".pdf,.docx,.txt,.rtf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            {file && (
              <p className="mt-1.5 truncate text-sm" title={file.name}>
                {file.name} · <span className="tabular text-ink-3">{f.bytes(file.size)}</span>
              </p>
            )}
            {file && tooLarge && (
              <p role="alert" className="mt-1 text-sm font-medium text-danger">
                {fmt(t.wizard.tooLarge, { size: f.bytes(file.size), max: f.bytes(maxUpload ?? 0) })}
              </p>
            )}
          </div>
          <Field label={t.repos.sourceTitle} optional>
            <Input value={meta.title} maxLength={500} onChange={(e) => setMeta({ ...meta, title: e.target.value })} />
          </Field>
          <Field label={t.repos.author} optional>
            <Input value={meta.author} maxLength={500} onChange={(e) => setMeta({ ...meta, author: e.target.value })} />
          </Field>
          <Field label={t.repos.url} optional>
            <Input type="url" value={meta.url} maxLength={2000} onChange={(e) => setMeta({ ...meta, url: e.target.value })} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={t.repos.published} optional>
              <Input value={meta.publication_date} maxLength={32} placeholder="2024" onChange={(e) => setMeta({ ...meta, publication_date: e.target.value })} />
            </Field>
            <Field label={t.app.language} optional>
              <Select value={meta.original_language} onChange={(e) => setMeta({ ...meta, original_language: e.target.value })}>
                <option value="">—</option>
                <option value="el">{t.lang.el}</option>
                <option value="en">{t.lang.en}</option>
              </Select>
            </Field>
          </div>
          <Field label={t.repos.license} optional>
            <Input value={meta.license} maxLength={200} onChange={(e) => setMeta({ ...meta, license: e.target.value })} />
          </Field>
          {sent != null && file && <progress className="h-1.5 w-full accent-[var(--accent)]" value={sent} max={file.size} aria-label={t.wizard.uploading} />}
          {error != null && <ErrorNote error={error} />}
          <div>
            <Button type="submit" variant="primary" disabled={!file || tooLarge} loading={busy}>
              {t.repos.upload}
            </Button>
          </div>
        </form>
      </Panel>
      <Panel title={t.repos.addUrl}>
        {urlEnabled ? (
          <form
            className="flex flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              if (pageUrl.trim()) addUrl.mutate();
            }}
          >
            <Field label={t.repos.url}>
              <Input type="url" value={pageUrl} onChange={(e) => setPageUrl(e.target.value)} />
            </Field>
            {addUrl.isError && <ErrorNote error={addUrl.error} />}
            <div>
              <Button type="submit" loading={addUrl.isPending}>
                {t.repos.addUrl}
              </Button>
            </div>
          </form>
        ) : (
          <Notice tone="neutral">
            {t.repos.urlDisabled} <Mono>URL_INGESTION_DISABLED</Mono>
          </Notice>
        )}
      </Panel>
    </div>
  );
}
