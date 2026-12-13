import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Loader2 } from "lucide-react";

type Variant = "primary" | "secondary" | "ghost" | "danger";

const VARIANTS: Record<Variant, string> = {
  primary:
    "bg-accent text-on-accent hover:bg-accent-hover border border-transparent font-semibold disabled:bg-hover disabled:text-muted disabled:border-subtle disabled:opacity-100",
  secondary:
    "bg-surface text-ink border border-subtle hover:bg-hover hover:border-strong disabled:opacity-50",
  ghost:
    "bg-transparent text-secondary border border-transparent hover:bg-hover hover:text-ink disabled:opacity-40",
  danger:
    "bg-transparent text-danger border border-subtle hover:bg-danger/10 hover:border-danger/40 disabled:opacity-40",
};

export function Button({
  variant = "secondary",
  size = "md",
  busy = false,
  icon,
  children,
  className = "",
  disabled,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  size?: "sm" | "md" | "lg";
  busy?: boolean;
  icon?: ReactNode;
}) {
  const sizes = {
    sm: "h-8 px-2.5 text-[12px] gap-1.5 rounded-lg",
    md: "h-9 px-3.5 text-[13px] gap-2 rounded-lg",
    lg: "h-10 px-4 text-[13px] gap-2 rounded-[10px]",
  } as const;
  return (
    <button
      className={`inline-flex items-center justify-center transition-[background-color,border-color,color,transform] duration-150 ease-out active:scale-[0.98] disabled:cursor-not-allowed ${sizes[size]} ${VARIANTS[variant]} ${className}`}
      disabled={disabled || busy}
      {...props}
    >
      {busy ? <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" /> : icon}
      {children}
    </button>
  );
}

export function IconButton({
  label,
  children,
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      aria-label={label}
      title={label}
      className={`inline-flex h-8 w-8 items-center justify-center rounded-lg text-secondary transition-colors duration-150 hover:bg-hover hover:text-ink disabled:opacity-40 ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

export function Toggle({
  checked,
  onChange,
  label,
  hint,
  disabled = false,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  hint?: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="group flex w-full items-start gap-3 text-left disabled:opacity-50"
    >
      <span
        className={`relative mt-0.5 inline-flex h-[20px] w-[36px] shrink-0 items-center rounded-full border transition-colors duration-150 ${
          checked ? "border-accent bg-accent" : "border-strong bg-input"
        }`}
      >
        <span
          className={`inline-block h-[14px] w-[14px] rounded-full bg-white shadow-sm transition-transform duration-150 ${
            checked ? "translate-x-[18px]" : "translate-x-[2px]"
          }`}
        />
      </span>
      <span className="min-w-0">
        <span className="block text-[13px] font-medium text-ink">{label}</span>
        {hint ? <span className="mt-0.5 block text-[12px] leading-snug text-muted">{hint}</span> : null}
      </span>
    </button>
  );
}

export function Badge({
  children,
  tone = "muted",
  className = "",
}: {
  children: ReactNode;
  tone?: "muted" | "accent" | "success" | "warning" | "danger";
  className?: string;
}) {
  const tones = {
    muted: "bg-hover text-secondary border-subtle",
    accent: "bg-accent-soft text-accent border-accent/25",
    success: "bg-success/10 text-success border-success/30",
    warning: "bg-warning/10 text-warning border-warning/30",
    danger: "bg-danger/10 text-danger border-danger/30",
  } as const;
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium leading-4 ${tones[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

export function Field({
  label,
  hint,
  children,
  className = "",
}: {
  label: string;
  hint?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-1.5 flex items-baseline justify-between gap-3">
        <span className="text-[12px] font-medium text-secondary">{label}</span>
        {hint ? <span className="text-[11px] text-muted">{hint}</span> : null}
      </span>
      {children}
    </label>
  );
}

export const inputClass =
  "h-9 w-full rounded-lg border border-subtle bg-input px-3 text-[13px] text-ink placeholder:text-muted transition-colors duration-150 focus:border-accent focus:outline-none";

export const textareaClass =
  "w-full rounded-lg border border-subtle bg-input px-3 py-2 text-[13px] text-ink placeholder:text-muted transition-colors duration-150 focus:border-accent focus:outline-none";

export function Select({
  value,
  onChange,
  children,
  className = "",
  ...props
}: Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "value" | "onChange"> & {
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <select
      value={value}
      onChange={(event) => onChange(event.target.value)}
      className={`h-9 w-full appearance-none rounded-lg border border-subtle bg-input px-3 pr-8 text-[13px] text-ink transition-colors duration-150 focus:border-accent focus:outline-none ${className}`}
      {...props}
    >
      {children}
    </select>
  );
}

export function SectionHeading({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="mb-4 flex items-start justify-between gap-4">
      <div>
        <h2 className="font-serif text-[22px] font-semibold leading-tight text-ink">{title}</h2>
        {description ? <p className="mt-1 text-[13px] leading-relaxed text-secondary">{description}</p> : null}
      </div>
      {action}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex min-h-[220px] flex-col items-center justify-center rounded-xl border border-dashed border-subtle bg-surface/40 px-8 py-10 text-center">
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-accent-soft text-accent">
        {icon}
      </div>
      <h3 className="text-[14px] font-semibold text-ink">{title}</h3>
      <p className="mt-1 max-w-sm text-[12.5px] leading-relaxed text-muted">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function Toast({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div
      role="status"
      aria-live="polite"
      className="toast-enter pointer-events-none w-full rounded-lg border border-subtle bg-surface px-4 py-2.5 text-[12.5px] text-ink shadow-lg"
    >
      {message}
    </div>
  );
}

export function CountChip({ label, value, tone }: { label: string; value: number; tone: string }) {
  return (
    <div className="flex min-w-[74px] flex-col rounded-lg border border-subtle bg-input px-3 py-2">
      <span className={`font-mono text-[16px] font-medium tabular-nums ${tone}`}>{value}</span>
      <span className="text-[10.5px] uppercase tracking-wide text-muted">{label}</span>
    </div>
  );
}
