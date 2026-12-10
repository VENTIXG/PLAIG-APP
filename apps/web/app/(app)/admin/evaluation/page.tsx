"use client";

import { useQueries } from "@tanstack/react-query";
import { ModelCard } from "@/components/ModelCard";
import { Empty, ErrorNote, Loading, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { useModels } from "@/lib/queries";
import type { ModelOut } from "@/lib/types";

/** Stored evaluation evidence of every registered model, as written by the evaluation pipeline. */
export default function EvaluationPage() {
  const t = useT();
  const models = useModels();
  const withEval = (models.data ?? []).filter((m) => m.has_evaluation);
  const cards = useQueries({ queries: withEval.map((m) => ({ queryKey: ["model", m.id], queryFn: () => api<ModelOut>(`/models/${m.id}`) })) });
  return (
    <>
      <PageHeader title={t.nav.evaluation} intro={t.admin.evaluationIntro} />
      {models.isPending ? (
        <Loading />
      ) : models.isError ? (
        <ErrorNote error={models.error} />
      ) : withEval.length === 0 ? (
        <Empty title={t.models.noEvaluation} />
      ) : (
        <div className="flex flex-col gap-10">
          {cards.map((c, i) => (c.data ? <ModelCard key={withEval[i].id} model={c.data} /> : c.isError ? <ErrorNote key={i} error={c.error} /> : <Loading key={i} />))}
        </div>
      )}
    </>
  );
}
