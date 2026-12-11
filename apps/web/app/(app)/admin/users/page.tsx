"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound, Plus } from "lucide-react";
import { useState } from "react";
import { InstitutionPicker, useAdminInstitutions } from "@/components/InstitutionPicker";
import { ConfirmDialog, Dialog, useToast } from "@/components/overlay";
import { Button, Empty, ErrorNote, Field, Input, Loading, PageHeader, Select, StatusPill, Table, td, th } from "@/components/ui";
import { api } from "@/lib/api";
import { fmt, useFormat, useT } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import type { MemberOut, PasswordResetLinkOut } from "@/lib/types";

export default function UsersPage() {
  const t = useT();
  const f = useFormat();
  const qc = useQueryClient();
  const toast = useToast();
  const { me } = useSession();
  const insts = useAdminInstitutions();
  const [chosen, setChosen] = useState("");
  const inst = chosen || insts.items[0]?.id || "";
  const [adding, setAdding] = useState(false);
  const [target, setTarget] = useState<MemberOut | null>(null);
  const members = useQuery({ queryKey: ["members", inst], enabled: !!inst, queryFn: () => api<MemberOut[]>(`/institutions/${inst}/members`) });
  const change = useMutation({
    mutationFn: ({ m, status }: { m: MemberOut; status: "active" | "suspended" }) =>
      api<MemberOut>(`/institutions/${inst}/members/${m.user_id}`, { method: "PATCH", json: { status } }),
    onSuccess: () => {
      setTarget(null);
      toast(t.app.saved);
      void qc.invalidateQueries({ queryKey: ["members", inst] });
    },
  });
  // password-reset links (production-readiness audit B3): issued here, handed over by the administrator
  const [resetTarget, setResetTarget] = useState<MemberOut | null>(null);
  const [issued, setIssued] = useState<{ member: MemberOut; link: string; expiresAt: string } | null>(null);
  const issue = useMutation({
    mutationFn: (m: MemberOut) => api<PasswordResetLinkOut>(`/institutions/${inst}/members/${m.user_id}/password-reset`, { method: "POST" }),
    onSuccess: (out, m) => {
      setResetTarget(null);
      setIssued({ member: m, link: `${window.location.origin}/reset-password#token=${out.token}`, expiresAt: out.expires_at });
    },
  });
  const roles = t.admin.roles as Record<string, string>;
  return (
    <>
      <PageHeader
        title={t.admin.users}
        intro={t.admin.usersIntro}
        actions={
          <Button variant="primary" disabled={!inst} icon={<Plus aria-hidden className="size-4" />} onClick={() => setAdding(true)}>
            {t.admin.addUser}
          </Button>
        }
      />
      {insts.items.length > 1 && <InstitutionPicker value={inst} onChange={setChosen} />}
      {insts.pending ? (
        <Loading />
      ) : !inst ? (
        <Empty title={t.app.forbiddenBody} />
      ) : members.isPending ? (
        <Loading />
      ) : members.isError ? (
        <ErrorNote error={members.error} />
      ) : (
        <Table caption={t.admin.users}>
          <thead>
            <tr>
              <th className={th}>{t.admin.displayName}</th>
              <th className={th}>{t.admin.email}</th>
              <th className={th}>{t.admin.role}</th>
              <th className={th}>{t.app.status}</th>
              <th className={th}>
                <span className="sr-only">{t.app.actions}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {members.data.map((m) => (
              <tr key={m.user_id}>
                <td className={`${td} [overflow-wrap:anywhere]`}>{m.display_name}</td>
                <td className={`${td} [overflow-wrap:anywhere]`}>{m.email}</td>
                <td className={td}>{roles[m.role] ?? m.role}</td>
                <td className={td}>
                  <StatusPill status={m.is_active ? m.status : "suspended"} />
                </td>
                <td className={`${td} whitespace-nowrap text-right`}>
                  {m.is_active && m.user_id !== me.user.id && (
                    <Button size="sm" variant="ghost" icon={<KeyRound aria-hidden className="size-4" />} onClick={() => (issue.reset(), setResetTarget(m))}>
                      {t.admin.resetPassword}
                    </Button>
                  )}
                  {m.status === "active" ? (
                    <Button size="sm" variant="ghost" onClick={() => (change.reset(), setTarget(m))}>
                      {t.admin.suspend}
                    </Button>
                  ) : (
                    <Button size="sm" variant="ghost" loading={change.isPending} onClick={() => change.mutate({ m, status: "active" })}>
                      {t.admin.reactivate}
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      {change.isError && !target && <ErrorNote className="mt-3" error={change.error} />}
      <ConfirmDialog
        open={!!target}
        danger
        busy={change.isPending}
        title={t.admin.suspendConfirmTitle}
        body={
          <>
            {fmt(t.admin.suspendConfirmBody, { name: target?.display_name ?? "" })}
            {change.isError && <ErrorNote className="mt-3" error={change.error} />}
          </>
        }
        confirmLabel={t.admin.suspend}
        onClose={() => setTarget(null)}
        onConfirm={() => target && change.mutate({ m: target, status: "suspended" })}
      />
      <ConfirmDialog
        open={!!resetTarget}
        busy={issue.isPending}
        title={fmt(t.admin.resetConfirmTitle, { name: resetTarget?.display_name ?? "" })}
        body={
          <>
            {t.admin.resetConfirmBody}
            {issue.isError && <ErrorNote className="mt-3" error={issue.error} />}
          </>
        }
        confirmLabel={t.admin.resetConfirm}
        onClose={() => setResetTarget(null)}
        onConfirm={() => resetTarget && issue.mutate(resetTarget)}
      />
      <Dialog
        open={!!issued}
        title={t.admin.resetLinkTitle}
        onClose={() => setIssued(null)}
        footer={<Button onClick={() => setIssued(null)}>{t.app.close}</Button>}
      >
        {issued && (
          <div className="flex flex-col gap-3 text-sm">
            <p>{fmt(t.admin.resetLinkBody, { name: issued.member.display_name, date: f.date(issued.expiresAt) })}</p>
            <Field label={t.admin.resetLinkLabel} hint={t.admin.resetLinkOnce}>
              <Input readOnly value={issued.link} onFocus={(e) => e.currentTarget.select()} className="font-mono text-xs" />
            </Field>
            <div>
              <Button
                icon={<Copy aria-hidden className="size-4" />}
                onClick={() =>
                  void navigator.clipboard?.writeText(issued.link).then(
                    () => toast(t.admin.copied),
                    () => undefined, // clipboard refused (e.g. permissions): the field can still be selected and copied
                  )
                }
              >
                {t.admin.copyLink}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
      {inst && <AddUser open={adding} institutionId={inst} onClose={() => setAdding(false)} />}
    </>
  );
}

function AddUser({ open, institutionId, onClose }: { open: boolean; institutionId: string; onClose: () => void }) {
  const t = useT();
  const qc = useQueryClient();
  const toast = useToast();
  const [form, setForm] = useState({ email: "", display_name: "", password: "", role: "teacher" });
  const valid = /.+@.+\..+/.test(form.email) && form.display_name.trim() && form.password.length >= 12;
  const save = useMutation({
    mutationFn: () => api<MemberOut>(`/institutions/${institutionId}/members`, { method: "POST", json: { ...form, display_name: form.display_name.trim() } }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["members", institutionId] });
      toast(t.app.saved);
      setForm({ email: "", display_name: "", password: "", role: "teacher" });
      onClose();
    },
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t.admin.addUser}
      footer={
        <>
          <Button onClick={onClose}>{t.app.cancel}</Button>
          <Button variant="primary" disabled={!valid} loading={save.isPending} onClick={() => save.mutate()}>
            {t.app.create}
          </Button>
        </>
      }
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) save.mutate();
        }}
      >
        <Field label={t.admin.email}>
          <Input type="email" autoComplete="off" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </Field>
        <Field label={t.admin.displayName}>
          <Input value={form.display_name} maxLength={200} onChange={(e) => setForm({ ...form, display_name: e.target.value })} />
        </Field>
        <Field label={t.admin.initialPassword} hint={t.settings.passwordHelp}>
          <Input type="password" autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </Field>
        <Field label={t.admin.role}>
          <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
            <option value="teacher">{t.admin.roles.teacher}</option>
            <option value="institution_admin">{t.admin.roles.institution_admin}</option>
          </Select>
        </Field>
        {save.isError && <ErrorNote error={save.error} />}
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
