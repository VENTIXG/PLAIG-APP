"use client";

import { useQuery } from "@tanstack/react-query";
import { Field, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import type { InstitutionOut } from "@/lib/types";

/** Institutions the caller administers: all of them for platform admins, otherwise their own. */
export function useAdminInstitutions() {
  const { me, perms } = useSession();
  const all = useQuery({
    queryKey: ["institutions"],
    enabled: perms.isPlatformAdmin,
    queryFn: () => api<InstitutionOut[]>("/admin/institutions"),
  });
  if (perms.isPlatformAdmin) return { items: (all.data ?? []).map((i) => ({ id: i.id, name: i.name })), pending: all.isPending };
  const own = me.memberships.filter((m) => m.status === "active" && m.role === "institution_admin");
  return { items: own.map((m) => ({ id: m.institution_id, name: m.institution_name })), pending: false };
}

export function InstitutionPicker({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const t = useT();
  const { items } = useAdminInstitutions();
  return (
    <Field label={t.admin.institution} className="mb-4 w-80 max-w-full">
      <Select value={value} onChange={(e) => onChange(e.target.value)}>
        {items.map((i) => (
          <option key={i.id} value={i.id}>
            {i.name}
          </option>
        ))}
      </Select>
    </Field>
  );
}
