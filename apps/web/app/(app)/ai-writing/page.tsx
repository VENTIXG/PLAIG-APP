"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { DocumentPicker } from "@/components/DocumentPicker";
import { aiHeadline } from "@/components/report/AiTab";
import { Button, ErrorNote, LinkButton, Loading, Notice, PageHeader, Panel, Pill, StatusPill, Table, td, th } from "@/components/ui";
import { api } from "@/lib/api";
import { useFormat, useT } from "@/lib/i18n";
import { useCapabilities, useModels } from "@/lib/queries";
import type { AiWritingResultOut } from "@/lib/types";

export default function AiWritingPage() {
  const t = useT();
  const f = useFormat();
  const caps = useCapabilities();
  const models = useModels();
  const [doc, setDoc] = useState("");
  const cap = caps.data?.find((c) => c.category === "ai_writing");
  const run = useMutation({ mutationFn: () => api<AiWritingResultOut>(`/documents/${doc}/ai-writing`, { method: "POST" }) });
  const aiModels = models.data?.filter((m) => m.task === "ai_writing_detection") ?? [];
  return (
    <>
      <PageHeader title={t.nav.aiWriting} intro={t.aiPage.intro} />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
        <div className="flex flex-col gap-5">
          <Panel title={t.aiPage.availability}>
            {caps.isPending ? (
              <Loading />
            ) : cap ? (
              <div className="flex flex-col gap-2 text-sm">
                <Pill tone={cap.available ? "ok" : "off"}>{cap.available ? t.capability.AI_WRITING_AVAILABLE : t.capability.AI_MODEL_UNAVAILABLE}</Pill>
                <p className="text-ink-2">{cap.detail}</p>
                {!cap.available && <p className="text-ink-3">{t.aiPage.noValidated}</p>}
              </div>
            ) : (
              <ErrorNote error={caps.error} />
            )}
          </Panel>
          <Panel title={t.ai.request}>
            <form
              className="flex flex-col gap-4"
              onSubmit={(e) => {
                e.preventDefault();
                if (doc) run.mutate();
              }}
            >
              <DocumentPicker label={t.similarityPage.document} value={doc} onChange={(v) => (setDoc(v), run.reset())} />
              {run.isError && <ErrorNote error={run.error} />}
              {run.data ? (
                <Notice tone="neutral" title={aiHeadline(t, run.data)}>
                  {run.data.explanation && <p>{run.data.explanation}</p>}
                  <LinkButton size="sm" className="mt-2" href={`/documents/${doc}#ai`}>
                    {t.wizard.openReport}
                  </LinkButton>
                </Notice>
              ) : (
                <div>
                  <Button type="submit" variant="primary" disabled={!doc} loading={run.isPending}>
                    {t.ai.request}
                  </Button>
                </div>
              )}
            </form>
          </Panel>
        </div>
        <Panel title={t.models.title}>
          {models.isPending ? (
            <Loading />
          ) : models.isError ? (
            <ErrorNote error={models.error} />
          ) : aiModels.length === 0 ? (
            <p className="text-sm text-ink-3">{t.models.none}</p>
          ) : (
            <Table caption={t.models.title}>
              <thead>
                <tr>
                  <th className={th}>{t.models.name}</th>
                  <th className={th}>{t.models.languages}</th>
                  <th className={th}>{t.models.status}</th>
                </tr>
              </thead>
              <tbody>
                {aiModels.map((m) => (
                  <tr key={m.id}>
                    <td className={td}>
                      <Link href={`/models/${m.id}`}>
                        {m.name} {m.version}
                      </Link>
                    </td>
                    <td className={td}>{m.languages.map((l) => f.language(l)).join(", ")}</td>
                    <td className={td}>
                      <StatusPill status={m.status} />
                    </td>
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
