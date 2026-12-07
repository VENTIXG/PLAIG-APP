import type { Capability } from "@/lib/types";
import { Card } from "./Shell";

/** Lists what this installation can and cannot do, exactly as reported by the API. */
export function CapabilityPanel({ capabilities }: { capabilities: Capability[] | null }) {
  return (
    <Card title="System capabilities">
      {!capabilities ? (
        <p className="text-sm text-slate-500">Loading…</p>
      ) : (
        <ul className="divide-y divide-slate-100 text-sm">
          {capabilities.map((c) => (
            <li key={c.code} className="flex items-start gap-3 py-2">
              <span
                className={`mt-1 inline-block h-2 w-2 shrink-0 rounded-full ${c.available ? "bg-emerald-500" : "bg-slate-400"}`}
                aria-label={c.available ? "available" : "unavailable"}
              />
              <div>
                <div className="font-mono text-xs text-slate-800">{c.code}</div>
                <div className="text-xs text-slate-500">{c.detail}</div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
