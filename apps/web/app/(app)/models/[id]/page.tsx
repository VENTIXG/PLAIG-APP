"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ModelCard } from "@/components/ModelCard";
import { ErrorNote, Loading, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import type { ModelOut } from "@/lib/types";

export default function ModelPage() {
  const { id } = useParams<{ id: string }>();
  const t = useT();
  const q = useQuery({ queryKey: ["model", id], queryFn: () => api<ModelOut>(`/models/${id}`) });
  return (
    <>
      <PageHeader title={q.data ? `${q.data.name} ${q.data.version}` : t.models.title} meta={<Link href="/models" className="mt-1 inline-block text-sm">{t.models.title}</Link>} />
      {q.isPending ? <Loading /> : q.isError ? <ErrorNote error={q.error} /> : <ModelCard model={q.data} />}
    </>
  );
}
