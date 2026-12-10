"use client";

import { ModelList } from "@/components/ModelList";
import { PageHeader } from "@/components/ui";
import { useT } from "@/lib/i18n";

export default function ModelsPage() {
  const t = useT();
  return (
    <>
      <PageHeader title={t.models.title} intro={t.models.intro} />
      <ModelList />
    </>
  );
}
