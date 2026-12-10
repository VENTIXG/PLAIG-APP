"use client";

import { ModelList } from "@/components/ModelList";
import { PageHeader } from "@/components/ui";
import { useT } from "@/lib/i18n";

export default function AdminModelsPage() {
  const t = useT();
  return (
    <>
      <PageHeader title={t.nav.modelManagement} intro={t.admin.modelsIntro} />
      <ModelList manage />
    </>
  );
}
