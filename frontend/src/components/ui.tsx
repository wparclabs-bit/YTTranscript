import {
  Children,
  isValidElement,
  useEffect,
  useId,
  useRef,
  type ButtonHTMLAttributes,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";
import { Check, ChevronDown, Loader2 } from "lucide-react";
import * as RadixSelect from "@radix-ui/react-select";
import { nextTrapIndex } from "../lib/a11yState";
import {
  fromRadixValue,
  resolveSelectValue,
  toRadixValue,
} from "../lib/selectState";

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
    accent: "bg-accent-soft text-accent-text border-accent/25",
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

export type SelectOption = { value: string; label: string; disabled?: boolean };

type SelectProps = {
  value: string;
  onValueChange?: (value: string) => void;
  onChange?: (value: string) => void;
  options?: SelectOption[];
  placeholder?: string;
  disabled?: boolean;
  className?: string;
  size?: "default" | "compact";
  "aria-label"?: string;
  children?: ReactNode;
};

/**
 * Radix-backed select: the trigger value truncates with a 12px gap before
 * the chevron, and the popup inherits the warm-charcoal surface tokens in
 * both themes instead of the OS-white native menu.
 */
export function Select({
  value,
  onValueChange,
  onChange,
  options,
  placeholder,
  disabled = false,
  className = "",
  size = "default",
  children,
  "aria-label": ariaLabel,
}: SelectProps) {
  const childOptions: SelectOption[] = [];
  Children.forEach(children, (child) => {
    if (isValidElement(child)) {
      const props = child.props as { value?: string; disabled?: boolean; children?: ReactNode };
      childOptions.push({
        value: String(props.value ?? ""),
        label: typeof props.children === "string" ? props.children : String(props.value ?? ""),
        disabled: props.disabled,
      });
    }
  });
  const opts = options ?? childOptions;
  const notifyChange = onValueChange ?? onChange;
  const handleChange = (next: string) => notifyChange?.(fromRadixValue(next));
  const padding = size === "compact" ? "px-2.5 py-1.5" : "px-3.5 py-2.5";
  const radixValue = resolveSelectValue(value, opts, placeholder);
  return (
    <RadixSelect.Root
      value={radixValue || undefined}
      onValueChange={handleChange}
      disabled={disabled}
    >
      <RadixSelect.Trigger
        aria-label={ariaLabel}
        className={`inline-flex w-full min-w-0 items-center justify-between gap-3 overflow-hidden rounded-lg border border-subtle bg-input ${padding} text-[13px] text-ink transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 disabled:cursor-not-allowed disabled:opacity-50 ${className}`}
      >
        <span className="min-w-0 flex-1 truncate text-left">
          <RadixSelect.Value placeholder={placeholder} />
        </span>
        <RadixSelect.Icon className="shrink-0 text-muted">
          <ChevronDown className="h-3.5 w-3.5" />
        </RadixSelect.Icon>
      </RadixSelect.Trigger>
      <RadixSelect.Portal>
        <RadixSelect.Content
          position="popper"
          sideOffset={6}
          className="panel-enter z-[70] max-h-72 min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-xl border border-subtle bg-surface text-ink shadow-xl"
        >
          <RadixSelect.Viewport className="p-1">
            {opts.map((option) => (
              <RadixSelect.Item
                key={toRadixValue(option.value)}
                value={toRadixValue(option.value)}
                disabled={option.disabled}
                className="relative flex cursor-pointer select-none items-center justify-between gap-3 rounded-lg px-3 py-2 text-[13px] outline-none data-[highlighted]:bg-accent-soft data-[highlighted]:text-ink data-[state=checked]:font-medium"
              >
                <RadixSelect.ItemText>
                  <span className="min-w-0 flex-1 truncate text-left">{option.label}</span>
                </RadixSelect.ItemText>
                <RadixSelect.ItemIndicator className="shrink-0 text-accent-text">
                  <Check className="h-3.5 w-3.5" />
                </RadixSelect.ItemIndicator>
              </RadixSelect.Item>
            ))}
          </RadixSelect.Viewport>
        </RadixSelect.Content>
      </RadixSelect.Portal>
    </RadixSelect.Root>
  );
}

/** Themed checkbox: warm input face, burnt-orange checked state. */
export function Checkbox({
  checked,
  onCheckedChange,
  onChange,
  disabled = false,
  ariaLabel,
  className = "",
}: {
  checked: boolean;
  onCheckedChange?: (checked: boolean) => void;
  onChange?: (checked: boolean) => void;
  disabled?: boolean;
  ariaLabel?: string;
  className?: string;
}) {
  const toggle = () => {
    const next = !checked;
    onCheckedChange?.(next);
    onChange?.(next);
  };
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={checked}
      aria-label={ariaLabel}
      disabled={disabled}
      onClick={toggle}
      className={`inline-flex h-[18px] w-[18px] shrink-0 appearance-none items-center justify-center rounded-[5px] border transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 disabled:cursor-not-allowed disabled:opacity-50 ${
        checked ? "border-accent bg-accent text-on-accent" : "border-subtle bg-input text-transparent"
      } ${className}`}
    >
      <Check className="h-3 w-3" strokeWidth={3} aria-hidden />
    </button>
  );
}

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Accessible modal shell: dialog semantics, Tab focus trap, focus
 * restoration on close, Escape and backdrop dismissal.
 */
export function Modal({
  open,
  onClose,
  labelledBy,
  children,
  backdropClassName = "fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-5 backdrop-blur-sm",
  panelClassName = "panel-enter flex max-h-[86vh] w-full max-w-[820px] flex-col overflow-hidden rounded-xl border border-strong bg-surface shadow-2xl",
}: {
  open: boolean;
  onClose: () => void;
  labelledBy?: string;
  children: ReactNode;
  backdropClassName?: string;
  panelClassName?: string;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const restoreRef = useRef<Element | null>(null);
  const generatedId = useId();

  useEffect(() => {
    if (!open) return;
    restoreRef.current = document.activeElement;
    const panel = panelRef.current;
    const first = panel?.querySelector<HTMLElement>(FOCUSABLE_SELECTOR);
    (first ?? panel)?.focus();
    return () => {
      const restore = restoreRef.current as HTMLElement | null;
      if (restore && typeof restore.focus === "function") restore.focus();
      restoreRef.current = null;
    };
  }, [open]);

  if (!open) return null;

  const handleKeyDown = (event: ReactKeyboardEvent) => {
    if (event.key === "Escape") {
      event.preventDefault();
      onClose();
      return;
    }
    if (event.key !== "Tab") return;
    const panel = panelRef.current;
    if (!panel) return;
    const focusables = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
    if (focusables.length === 0) return;
    const current = focusables.indexOf(document.activeElement as HTMLElement);
    const next = nextTrapIndex(current, focusables.length, event.shiftKey);
    if (next >= 0) {
      event.preventDefault();
      focusables[next].focus();
    }
  };

  return (
    <div
      className={backdropClassName}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy ?? generatedId}
        tabIndex={-1}
        onKeyDown={handleKeyDown}
        className={`${panelClassName} focus-visible:outline-none`}
      >
        {children}
      </div>
    </div>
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
        <h2 className="font-display text-[20px] font-normal leading-tight tracking-[-0.015em] text-ink">{title}</h2>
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
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-accent-soft text-accent-text">
        {icon}
      </div>
      <h3 className="text-[14px] font-semibold text-ink">{title}</h3>
      <p className="mt-1 max-w-sm text-[13px] leading-relaxed text-muted">{description}</p>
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
      className="toast-enter pointer-events-none w-full rounded-lg border border-subtle bg-surface px-4 py-2.5 text-[13px] text-ink shadow-lg"
    >
      {message}
    </div>
  );
}

export function CountChip({ label, value, tone }: { label: string; value: number; tone: string }) {
  return (
    <div className="flex min-w-[74px] flex-col rounded-lg border border-subtle bg-input px-3 py-2">
      <span className={`font-mono text-[16px] font-medium tabular-nums ${tone}`}>{value}</span>
      <span className="text-[11px] uppercase tracking-wide text-muted">{label}</span>
    </div>
  );
}
