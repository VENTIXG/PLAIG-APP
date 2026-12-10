"use client";

import { Facts, Mono, Notice, Panel, Pill, StatusPill, Table, td, th } from "@/components/ui";
import { useFormat, useT } from "@/lib/i18n";
import type { ModelOut } from "@/lib/types";

type Check = { pass?: boolean; value?: number; limit?: number; max?: number; min?: number };
type Metrics = Record<string, number | number[] | undefined>;

/** Renders the evaluation record stored with the model exactly as stored. Nothing is computed
 * here: every figure is a value written by ml/pipeline/evaluate.py. */
export function ModelCard({ model }: { model: ModelOut }) {
  const t = useT();
  const f = useFormat();
  const ev = (model.evaluation ?? {}) as {
    criteria?: string;
    criteria_checks?: Record<string, Check>;
    window_level?: { by_dataset_ge100?: Record<string, Metrics> };
    documents?: Record<string, { documents?: number; rate_ai_consistent_passages_found?: number }>;
    out_of_distribution?: Record<string, { rate_flagged?: number; windows_ge100?: number; note?: string }>;
    validated?: boolean;
    validated_languages?: string[];
  };
  const num = (v: number | undefined, d = 4) => (v == null ? "—" : new Intl.NumberFormat(undefined, { maximumFractionDigits: d }).format(v));
  const ci = (v: number[] | number | undefined) => (Array.isArray(v) ? `${f.share(v[0], 2)} – ${f.share(v[1], 2)}` : "—");
  const checks = Object.entries(ev.criteria_checks ?? {});
  const datasets = Object.entries(ev.window_level?.by_dataset_ge100 ?? {});
  const ood = Object.entries(ev.out_of_distribution ?? {});
  const docs = Object.entries(ev.documents ?? {});
  return (
    <div className="flex flex-col gap-5">
      <Panel title={`${model.name} ${model.version}`}>
        <Facts
          items={[
            [t.models.task, <Mono key="t">{model.task}</Mono>],
            [t.models.languages, model.languages.map((l) => f.language(l)).join(", ") || "—"],
            [t.models.status, <StatusPill key="s" status={model.status} />],
            [t.models.availability, model.status === "validated" ? <Pill key="a" tone="ok">{t.status.available}</Pill> : <Pill key="a" tone="off">{t.models.notUsed}</Pill>],
            [t.app.created, f.date(model.created_at)],
            [t.models.validatedAt, f.date(model.validated_at)],
            [t.models.sha, <Mono key="h" className="break-all">{model.artifact_sha256 ?? "—"}</Mono>],
            ...(ev.criteria ? ([[t.models.criteria, <Mono key="c">{ev.criteria}</Mono>]] as [string, React.ReactNode][]) : []),
          ]}
        />
        {model.notes && (
          <>
            <h3 className="mt-4 mb-1 text-sm font-semibold">{t.models.limitations}</h3>
            <p className="text-sm whitespace-pre-wrap text-ink-2">{model.notes}</p>
          </>
        )}
        <p className="mt-4 text-xs text-ink-3">{t.models.validationNote}</p>
      </Panel>

      {!model.has_evaluation && <Notice tone="neutral">{t.models.noEvaluation}</Notice>}

      {checks.length > 0 && (
        <Panel title={t.models.criteria}>
          <Table caption={t.models.criteria}>
            <thead>
              <tr>
                <th className={th}>{t.models.metric}</th>
                <th className={`${th} text-right`}>{t.models.value}</th>
                <th className={th}>{t.models.result}</th>
              </tr>
            </thead>
            <tbody>
              {checks.map(([k, c]) => (
                <tr key={k}>
                  <td className={`${td} font-mono text-xs`}>{k}</td>
                  <td className={`${td} tabular text-right`}>{num(c.value)}</td>
                  <td className={td}>{c.pass ? <Pill tone="ok">{t.models.passed}</Pill> : <Pill tone="error">{t.models.failedCrit}</Pill>}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Panel>
      )}

      {datasets.length > 0 && (
        <Panel title={t.models.windowLevel} description={t.models.windowLevelNote}>
          <Table caption={t.models.windowLevel}>
            <thead>
              <tr>
                <th className={th}>{t.models.dataset}</th>
                <th className={`${th} text-right`}>n</th>
                <th className={`${th} text-right`}>ROC AUC</th>
                <th className={`${th} text-right`}>{t.models.fpr}</th>
                <th className={th}>{t.models.ci}</th>
                <th className={`${th} text-right`}>{t.models.recall}</th>
                <th className={th}>{t.models.ci}</th>
                <th className={`${th} text-right`}>ECE</th>
              </tr>
            </thead>
            <tbody>
              {datasets.map(([name, m]) => (
                <tr key={name}>
                  <td className={`${td} font-mono text-xs`}>{name}</td>
                  <td className={`${td} tabular text-right`}>{f.int(((m.n_ai as number) ?? 0) + ((m.n_human as number) ?? 0))}</td>
                  <td className={`${td} tabular text-right`}>{num(m.roc_auc as number, 3)}</td>
                  <td className={`${td} tabular text-right`}>{f.share(m.false_positive_rate as number, 2)}</td>
                  <td className={`${td} tabular whitespace-nowrap`}>{ci(m.false_positive_rate_wilson95)}</td>
                  <td className={`${td} tabular text-right`}>{f.share(m.recall as number, 1)}</td>
                  <td className={`${td} tabular whitespace-nowrap`}>{ci(m.recall_wilson95)}</td>
                  <td className={`${td} tabular text-right`}>{num(m.ece_10 as number, 3)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Panel>
      )}

      {docs.length > 0 && (
        <Panel title={t.models.documentLevel}>
          <Table caption={t.models.documentLevel}>
            <thead>
              <tr>
                <th className={th}>{t.models.set}</th>
                <th className={`${th} text-right`}>{t.models.documents}</th>
                <th className={`${th} text-right`}>{t.models.rateFound}</th>
              </tr>
            </thead>
            <tbody>
              {docs.map(([k, d]) => (
                <tr key={k}>
                  <td className={`${td} font-mono text-xs`}>{k}</td>
                  <td className={`${td} tabular text-right`}>{f.int(d.documents)}</td>
                  <td className={`${td} tabular text-right`}>{f.share(d.rate_ai_consistent_passages_found, 2)}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Panel>
      )}

      {ood.length > 0 && (
        <Panel title={t.models.ood}>
          <Table caption={t.models.ood}>
            <thead>
              <tr>
                <th className={th}>{t.models.set}</th>
                <th className={`${th} text-right`}>{t.models.windows}</th>
                <th className={`${th} text-right`}>{t.models.rateFlagged}</th>
                <th className={th}>{t.models.note}</th>
              </tr>
            </thead>
            <tbody>
              {ood.map(([k, d]) => (
                <tr key={k}>
                  <td className={`${td} font-mono text-xs`}>{k}</td>
                  <td className={`${td} tabular text-right`}>{f.int(d.windows_ge100)}</td>
                  <td className={`${td} tabular text-right`}>{f.share(d.rate_flagged, 2)}</td>
                  <td className={`${td} text-xs text-ink-3`}>{d.note ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Panel>
      )}

      {model.has_evaluation && (
        <details className="rounded-[var(--radius-panel)] border border-line bg-surface px-5 py-3 text-sm">
          <summary className="cursor-pointer font-medium">{t.models.rawEvaluation}</summary>
          <pre className="mt-3 max-h-96 overflow-auto text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">{JSON.stringify(model.evaluation, null, 2)}</pre>
        </details>
      )}
    </div>
  );
}
