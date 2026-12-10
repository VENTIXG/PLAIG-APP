"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Dialog, useToast } from "@/components/overlay";
import { Button, ErrorNote, Field, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { useDefaultInstitution } from "@/lib/session";
import type { ClassroomOut } from "@/lib/types";

export function ClassroomForm({ open, onClose, existing }: { open: boolean; onClose: () => void; existing?: ClassroomOut }) {
  const t = useT();
  const qc = useQueryClient();
  const toast = useToast();
  const institutionId = useDefaultInstitution();
  const [name, setName] = useState(existing?.name ?? "");
  const [code, setCode] = useState(existing?.code ?? "");
  const [term, setTerm] = useState(existing?.academic_term ?? "");
  const [touched, setTouched] = useState(false);
  const save = useMutation({
    mutationFn: () =>
      existing
        ? api<ClassroomOut>(`/classrooms/${existing.id}`, { method: "PATCH", json: { name: name.trim(), code: code.trim() || null, academic_term: term.trim() || null } })
        : api<ClassroomOut>("/classrooms", { method: "POST", json: { institution_id: institutionId, name: name.trim(), code: code.trim() || null, academic_term: term.trim() || null } }),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: ["classrooms"] });
      qc.setQueryData(["classroom", c.id], c);
      toast(t.app.saved);
      onClose();
    },
  });
  const nameError = touched && !name.trim() ? t.app.required : null;
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={existing ? t.app.edit : t.classrooms.new}
      footer={
        <>
          <Button onClick={onClose}>{t.app.cancel}</Button>
          <Button
            variant="primary"
            loading={save.isPending}
            onClick={() => {
              setTouched(true);
              if (name.trim()) save.mutate();
            }}
          >
            {t.app.save}
          </Button>
        </>
      }
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          setTouched(true);
          if (name.trim()) save.mutate();
        }}
      >
        <Field label={t.classrooms.nameCol} error={nameError}>
          <Input value={name} maxLength={200} required onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label={t.classrooms.code} optional>
          <Input value={code} maxLength={64} onChange={(e) => setCode(e.target.value)} />
        </Field>
        <Field label={t.classrooms.term} optional>
          <Input value={term} maxLength={64} onChange={(e) => setTerm(e.target.value)} />
        </Field>
        {save.isError && <ErrorNote error={save.error} />}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
