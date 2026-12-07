"use client";

import Link from "next/link";
import type { Me } from "@/lib/types";

export function Shell({ me, onLogout, children }: { me: Me | null; onLogout: () => void; children: React.ReactNode }) {
  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-3">
          <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight text-slate-900">
            <span className="inline-block h-6 w-6 rounded-md bg-indigo-600" aria-hidden />
            AcademicGuard
          </Link>
          {me && (
            <div className="flex items-center gap-4 text-sm">
              <div className="text-right leading-tight">
                <div className="font-medium">{me.user.display_name}</div>
                <div className="text-xs text-slate-500">
                  {me.memberships.map((m) => `${m.institution_name} · ${m.role.replace("_", " ")}`).join(", ") ||
                    (me.user.is_platform_admin ? "Platform administrator" : "No active membership")}
                </div>
              </div>
              <button
                onClick={onLogout}
                className="rounded-md border border-slate-300 px-3 py-1.5 text-slate-700 hover:bg-slate-100"
              >
                Sign out
              </button>
            </div>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-6 py-8">{children}</main>
    </div>
  );
}

export function Card({ title, children, actions }: { title: string; children: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
        <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
        {actions}
      </div>
      <div className="p-5">{children}</div>
    </section>
  );
}

export function ErrorNote({ children }: { children: React.ReactNode }) {
  return <p role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{children}</p>;
}
