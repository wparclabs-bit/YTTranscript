/**
 * v1.13.0 Wave 2: one neutral, read-only token usage pill.
 *
 * Renders nothing when usage is missing/invalid (legacy documents stay clean).
 * Numbers use JetBrains Mono + `tabular-nums` so the pill never shifts width.
 */
import { useI18n } from "../lib/I18nContext";
import { formatTokenUsageCompact, tokenUsageTooltip } from "../lib/tokenUsage";
import type { TokenUsage } from "../lib/types";

export function TokenUsagePill({
  usage,
  className = "",
}: {
  usage: TokenUsage | null | undefined;
  className?: string;
}) {
  const { lang, t } = useI18n();
  const compact = formatTokenUsageCompact(usage);
  const tooltip = tokenUsageTooltip(usage, lang);
  if (!compact || !tooltip) return null;
  return (
    <span
      role="note"
      title={tooltip}
      aria-label={t("usage.pillAria", { tokens: compact })}
      className={`inline-flex items-center rounded-full border border-subtle bg-surface-elevated px-2 py-0.5 font-mono text-[12px] tabular-nums text-secondary ${className}`}
    >
      {compact}
    </span>
  );
}
