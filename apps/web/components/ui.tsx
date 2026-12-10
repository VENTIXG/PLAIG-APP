"use client";

import { AlertTriangle, CheckCircle2, CircleDashed, CircleSlash, Info, Loader2, XCircle } from "lucide-react";
import Link from "next/link";
import { cloneElement, forwardRef, isValidElement, useId } from "react";
import { ApiError } from "@/lib/api";
import { useFormat, useT } from "@/lib/i18n";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

// ------------------------------------------------------------------ buttons

type Variant = "primary" | "secondary" | "ghost" | "danger" | "quiet";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent text-accent-ink hover:bg-accent-hover border border-transparent shadow-raised",
  secondary: "bg-surface text-ink border border-line-strong hover:bg-surface-2",
  ghost: "bg-transparent text-ink-2 border border-transparent hover:bg-sunk hover:text-ink",
  danger: "bg-danger text-white border border-transparent hover:opacity-90 dark:text-[#1a0608]",
  quiet: "bg-transparent text-accent-text border border-transparent hover:underline px-0!",
};
const SIZES = { sm: "h-8 px-2.5 text-[0.8125rem] gap-1.5", md: "h-9 px-3.5 text-sm gap-2" };

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: keyof typeof SIZES;
  loading?: boolean;
  icon?: React.ReactNode;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "md", loading, icon, className, children, disabled, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cx(
        "inline-flex items-center justify-center rounded-[var(--radius-ctl)] font-medium whitespace-nowrap",
        "transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-55",
        VARIANTS[variant],
        SIZES[size],
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 aria-hidden className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  );
});

export function LinkButton({
  href,
  variant = "secondary",
  size = "md",
  icon,
  className,
  children,
}: {
  href: string;
  variant?: Variant;
  size?: keyof typeof SIZES;
  icon?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <Link
      href={href}
      className={cx(
        "inline-flex items-center justify-center rounded-[var(--radius-ctl)] font-medium whitespace-nowrap no-underline",
        "transition-colors duration-150",
        VARIANTS[variant],
        SIZES[size],
        className,
      )}
    >
      {icon}
      {children}
    </Link>
  );
}

// ------------------------------------------------------------------ form fields

export function Field({
  label,
  hint,
  error,
  children,
  optional,
  className,
}: {
  label: React.ReactNode;
  hint?: React.ReactNode;
  error?: string | null;
  optional?: boolean;
  className?: string;
  children: React.ReactElement<{ id?: string; "aria-describedby"?: string; "aria-invalid"?: boolean }>;
}) {
  const t = useT();
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  const errId = error ? `${id}-err` : undefined;
  const child = isValidElement(children)
    ? cloneElement(children, {
        id: children.props.id ?? id,
        "aria-describedby": [hintId, errId].filter(Boolean).join(" ") || undefined,
        "aria-invalid": error ? true : undefined,
      })
    : children;
  return (
    <div className={cx("flex flex-col gap-1.5", className)}>
      <label htmlFor={children.props.id ?? id} className="text-[0.8125rem] font-medium text-ink-2">
        {label}
        {optional && <span className="ml-1 font-normal text-ink-3">({t.app.optional})</span>}
      </label>
      {child}
      {hint && (
        <p id={hintId} className="text-xs text-ink-3">
          {hint}
        </p>
      )}
      {error && (
        <p id={errId} className="flex items-center gap-1 text-xs font-medium text-danger">
          <XCircle aria-hidden className="size-3.5" />
          {error}
        </p>
      )}
    </div>
  );
}

const CONTROL =
  "w-full rounded-[var(--radius-ctl)] border border-line-strong bg-surface px-3 text-sm text-ink " +
  "hover:border-ink-3 disabled:opacity-60 aria-[invalid=true]:border-danger";

export const Input = forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(function Input(
  { className, ...p },
  ref,
) {
  return <input ref={ref} className={cx(CONTROL, "h-9", className)} {...p} />;
});

export const Textarea = forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  function Textarea({ className, ...p }, ref) {
    return <textarea ref={ref} className={cx(CONTROL, "min-h-24 py-2 leading-relaxed", className)} {...p} />;
  },
);

export const Select = forwardRef<HTMLSelectElement, React.SelectHTMLAttributes<HTMLSelectElement>>(function Select(
  { className, ...p },
  ref,
) {
  return <select ref={ref} className={cx(CONTROL, "h-9 pr-8", className)} {...p} />;
});

export function Checkbox({
  label,
  hint,
  className,
  ...p
}: React.InputHTMLAttributes<HTMLInputElement> & { label: React.ReactNode; hint?: React.ReactNode }) {
  const id = useId();
  return (
    <div className={cx("flex items-start gap-2.5", className)}>
      <input id={id} type="checkbox" className="mt-0.5 size-4 shrink-0 rounded border-line-strong" {...p} />
      <label htmlFor={id} className={cx("text-sm leading-snug", p.disabled ? "text-ink-3" : "text-ink")}>
        {label}
        {hint && <span className="mt-0.5 block text-xs text-ink-3">{hint}</span>}
      </label>
    </div>
  );
}

// ------------------------------------------------------------------ layout

export function PageHeader({
  title,
  intro,
  actions,
  meta,
}: {
  title: React.ReactNode;
  intro?: React.ReactNode;
  actions?: React.ReactNode;
  meta?: React.ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0 max-w-[72ch]">
        <h1 className="text-[1.5rem] leading-tight font-semibold text-ink [overflow-wrap:anywhere]">{title}</h1>
        {intro && <p className="mt-1.5 text-sm text-ink-3">{intro}</p>}
        {meta}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Panel({
  title,
  description,
  actions,
  children,
  className,
  bodyClassName,
  as: As = "section",
  id,
}: {
  title?: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClassName?: string;
  as?: "section" | "div" | "aside";
  id?: string;
}) {
  const hid = useId();
  return (
    <As
      id={id}
      aria-labelledby={title ? hid : undefined}
      className={cx("rounded-[var(--radius-panel)] border border-line bg-surface", className)}
    >
      {(title || actions) && (
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-3.5">
          <div className="min-w-0">
            {title && (
              <h2 id={hid} className="text-[0.9375rem] font-semibold text-ink">
                {title}
              </h2>
            )}
            {description && <p className="mt-0.5 text-xs text-ink-3">{description}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={cx("px-5 py-4", bodyClassName)}>{children}</div>
    </As>
  );
}

/** Key/value list. Values use tabular figures. */
export function Facts({ items, className }: { items: [React.ReactNode, React.ReactNode][]; className?: string }) {
  return (
    <dl className={cx("grid grid-cols-[minmax(8rem,max-content)_1fr] gap-x-6 gap-y-2 text-sm", className)}>
      {items.map(([k, v], i) => (
        <div key={i} className="contents">
          <dt className="text-ink-3">{k}</dt>
          <dd className="tabular min-w-0 text-ink [overflow-wrap:anywhere]">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** A row of counts. Plain figures with labels — no accents, no trend arrows. */
export function CountRow({ items }: { items: { label: string; value: React.ReactNode; tone?: Tone; href?: string }[] }) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-[var(--radius-ctl)] border border-line bg-line sm:grid-cols-4">
      {items.map((it) => (
        <div key={it.label} className="flex flex-col gap-0.5 bg-surface px-4 py-3">
          <dt className="text-xs text-ink-3">{it.label}</dt>
          <dd className={cx("tabular text-xl font-semibold", it.tone === "error" && Number(it.value) > 0 ? "text-danger" : "text-ink")}>
            {it.href ? (
              <Link href={it.href} className="no-underline hover:underline">
                {it.value}
              </Link>
            ) : (
              it.value
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

// ------------------------------------------------------------------ tables

export function Table({ caption, children, className }: { caption?: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={cx("overflow-x-auto", className)}>
      <table className="w-full border-collapse text-sm">
        {caption && <caption className="sr-only">{caption}</caption>}
        {children}
      </table>
    </div>
  );
}
export const th = "border-b border-line px-3 py-2 text-left text-xs font-medium text-ink-3 whitespace-nowrap";
export const td = "border-b border-line px-3 py-2.5 align-top text-ink";

// ------------------------------------------------------------------ status

export type Tone = "neutral" | "busy" | "ok" | "warn" | "error" | "info" | "off";
const TONE: Record<Tone, string> = {
  neutral: "bg-sunk text-ink-2",
  busy: "bg-info-soft text-info",
  ok: "bg-ok-soft text-ok",
  warn: "bg-warn-soft text-warn",
  error: "bg-danger-soft text-danger",
  info: "bg-accent-soft text-accent-text",
  off: "bg-sunk text-ink-3",
};
const TONE_ICON: Record<Tone, React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>> = {
  neutral: CircleDashed,
  busy: Loader2,
  ok: CheckCircle2,
  warn: AlertTriangle,
  error: XCircle,
  info: Info,
  off: CircleSlash,
};

/** Status label: icon + text, never colour alone. */
export function Pill({ tone = "neutral", children, className }: { tone?: Tone; children: React.ReactNode; className?: string }) {
  const Icon = TONE_ICON[tone];
  return (
    <span className={cx("inline-flex max-w-full items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium", TONE[tone], className)}>
      <Icon aria-hidden className={cx("size-3.5 shrink-0", tone === "busy" && "animate-spin motion-reduce:animate-none")} />
      <span className="truncate">{children}</span>
    </span>
  );
}

export function statusTone(status: string | null | undefined): Tone {
  switch (status) {
    case "COMPLETED":
    case "processed":
    case "indexed":
    case "ok":
    case "available":
    case "validated":
    case "active":
    case "reviewed":
      return "ok";
    case "PARTIAL":
    case "partial":
    case "inconclusive":
    case "degraded":
    case "clarification_requested":
      return "warn";
    case "FAILED":
    case "failed":
    case "unavailable":
      return "error";
    case "QUEUED":
    case "RUNNING":
    case "pending":
    case "processing":
    case "indexing":
    case "queued":
    case "running":
    case "in_review":
      return "busy";
    case "withdrawn":
    case "archived":
    case "CANCELLED":
    case "cancelled":
    case "suspended":
    case "dismissed":
    case "model_unavailable":
    case "insufficient_data":
    case "unsupported_language":
    case "text_too_short":
      return "off";
    default:
      return "neutral";
  }
}

export function StatusPill({ status }: { status: string | null | undefined }) {
  const t = useT();
  const label = (status && (t.status as Record<string, string>)[status]) || status || "—";
  return <Pill tone={statusTone(status)}>{label}</Pill>;
}

// ------------------------------------------------------------------ feedback states

export function Loading({ label, className }: { label?: string; className?: string }) {
  const t = useT();
  return (
    <div role="status" className={cx("flex items-center gap-2 py-6 text-sm text-ink-3", className)}>
      <Loader2 aria-hidden className="size-4 animate-spin motion-reduce:animate-none" />
      {label ?? t.app.loading}
    </div>
  );
}

export function Empty({ title, children, action }: { title: React.ReactNode; children?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-2 py-6">
      <p className="text-sm font-medium text-ink-2">{title}</p>
      {children && <div className="max-w-[60ch] text-sm text-ink-3">{children}</div>}
      {action}
    </div>
  );
}

export function ErrorNote({ error, onRetry, className }: { error: unknown; onRetry?: () => void; className?: string }) {
  const t = useT();
  const f = useFormat();
  const e = error instanceof ApiError ? error : null;
  const title = e?.status === 404 ? t.app.notFoundTitle : t.app.errorTitle;
  const body = e?.status === 404 ? t.app.notFoundBody : e?.status === 403 ? t.app.forbiddenBody : f.error(e?.code, e?.message);
  return (
    <div role="alert" className={cx("flex items-start gap-3 rounded-[var(--radius-ctl)] border border-danger/30 bg-danger-soft px-4 py-3", className)}>
      <XCircle aria-hidden className="mt-0.5 size-4 shrink-0 text-danger" />
      <div className="min-w-0 text-sm">
        <p className="font-medium text-danger">{title}</p>
        <p className="mt-0.5 text-ink-2">{body}</p>
        {e?.requestId && (
          <p className="mt-1 text-xs text-ink-3">
            {t.app.requestId}: <span className="font-mono">{e.requestId}</span>
          </p>
        )}
        {onRetry && (
          <Button size="sm" className="mt-2" onClick={onRetry}>
            {t.app.retry}
          </Button>
        )}
      </div>
    </div>
  );
}

export function Notice({ tone = "info", title, children, className }: { tone?: "info" | "warn" | "neutral"; title?: React.ReactNode; children: React.ReactNode; className?: string }) {
  const Icon = tone === "warn" ? AlertTriangle : Info;
  return (
    <div
      className={cx(
        "flex items-start gap-3 rounded-[var(--radius-ctl)] px-4 py-3 text-sm",
        tone === "warn" ? "bg-warn-soft text-ink" : tone === "info" ? "bg-info-soft text-ink" : "bg-sunk text-ink-2",
        className,
      )}
    >
      <Icon aria-hidden className={cx("mt-0.5 size-4 shrink-0", tone === "warn" ? "text-warn" : tone === "info" ? "text-info" : "text-ink-3")} />
      <div className="min-w-0">
        {title && <p className="font-medium">{title}</p>}
        <div className={cx(title ? "mt-0.5 text-ink-2" : "")}>{children}</div>
      </div>
    </div>
  );
}

/** Horizontal proportion bar. The figure is always printed next to it. */
export function Meter({ value, max = 100, label, tone = "accent" }: { value: number | null; max?: number; label: string; tone?: "accent" | "ai" | "muted" }) {
  const pct = value == null ? 0 : Math.max(0, Math.min(100, (value / max) * 100));
  const color = tone === "ai" ? "bg-[var(--hl-ai-line)]" : tone === "muted" ? "bg-ink-3" : "bg-accent";
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={value ?? undefined}
      className="h-1.5 w-full overflow-hidden rounded-full bg-sunk"
    >
      <div className={cx("h-full rounded-full", color)} style={{ width: `${pct}%` }} />
    </div>
  );
}

export function Mono({ children, className }: { children: React.ReactNode; className?: string }) {
  return <span className={cx("font-mono text-[0.8125rem] text-ink-2 [overflow-wrap:anywhere]", className)}>{children}</span>;
}
