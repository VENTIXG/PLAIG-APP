"use client";

import { Field, Loading, Select } from "@/components/ui";
import { useFormat, useT } from "@/lib/i18n";
import { useDocuments } from "@/lib/queries";

/** Select one of the caller's processed documents (most recent 200). */
export function DocumentPicker({ value, onChange, label, exclude }: { value: string; onChange: (id: string) => void; label: string; exclude?: string }) {
  const t = useT();
  const f = useFormat();
  const docs = useDocuments({ limit: 200 });
  if (docs.isPending) return <Loading />;
  const items = (docs.data?.items ?? []).filter((d) => ["processed", "partial"].includes(d.version.processing_status) && d.id !== exclude);
  return (
    <Field label={label} hint={items.length ? undefined : t.wizard.noExisting}>
      <Select value={value} onChange={(e) => onChange(e.target.value)} disabled={!items.length}>
        <option value="">{t.similarityPage.pick}</option>
        {items.map((d) => (
          <option key={d.id} value={d.id}>
            {d.title} · {f.day(d.created_at)}
          </option>
        ))}
      </Select>
    </Field>
  );
}
