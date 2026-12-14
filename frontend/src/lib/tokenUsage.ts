/**
 * v1.13.0 Wave 2 token usage presentation helpers.
 *
 * Pure functions shared by the Studio pill, the job completion banner and the
 * mock bridge. Never invent numbers: a missing/invalid usage yields `null`, so
 * legacy documents and old `job_state` frames stay completely clutter-free.
 */
import { t } from "./i18n.ts";
import type { TokenUsage, UiLanguage } from "./types";

const LEADING_FRONTMATTER_RE = /^\uFEFF?---[ \t]*\r?\n([\s\S]*?)^---[ \t]*(?:\r?\n|$)/m;

function isNonNegativeNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

/** Runtime guard for the bridge payload (untrusted JSON, never assumed). */
export function isTokenUsage(value: unknown): value is TokenUsage {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const usage = value as Record<string, unknown>;
  if (typeof usage.provider !== "string" || typeof usage.model !== "string") return false;
  if (usage.partial !== undefined && typeof usage.partial !== "boolean") return false;
  return (
    isNonNegativeNumber(usage.input_tokens) &&
    isNonNegativeNumber(usage.output_tokens) &&
    isNonNegativeNumber(usage.total_tokens) &&
    isNonNegativeNumber(usage.calls)
  );
}

/**
 * Group thousands deterministically (`1420` -> `"1,420"`) without locale
 * dependence, so the JetBrains Mono `tabular-nums` pill never shifts width.
 */
export function formatTokenCount(value: number): string {
  const count = Math.trunc(Number(value));
  if (!Number.isFinite(count) || count < 0) return "0";
  return String(count).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/**
 * Compact pill text (`"1,420"`), with a trailing `*` when some AI calls did
 * not report usage. `null` means: render nothing at all.
 */
export function formatTokenUsageCompact(usage: TokenUsage | null | undefined): string | null {
  if (!isTokenUsage(usage)) return null;
  const count = formatTokenCount(usage.total_tokens);
  return usage.partial ? `${count}*` : count;
}

/** Multi-line, localized detail for the native tooltip / aria-label. */
export function tokenUsageTooltip(
  usage: TokenUsage | null | undefined,
  lang?: UiLanguage | string | null,
): string | null {
  if (!isTokenUsage(usage)) return null;
  const line = (labelKey: string, value: string) =>
    `${t(labelKey, lang)}: ${value}`;
  const lines = [
    t("usage.tooltipTitle", lang),
    line("usage.input", formatTokenCount(usage.input_tokens)),
    line("usage.output", formatTokenCount(usage.output_tokens)),
    line("usage.total", formatTokenCount(usage.total_tokens)),
    line("usage.model", usage.model || "—"),
    line("usage.provider", usage.provider || "—"),
    line("usage.calls", formatTokenCount(usage.calls)),
  ];
  if (usage.partial) lines.push(t("usage.partialNote", lang));
  return lines.join("\n");
}

function unquote(value: string): string {
  const text = value.trim();
  if (text.length >= 2 && text[0] === '"' && text[text.length - 1] === '"') {
    return text.slice(1, -1).replace(/\\"/g, '"').replace(/\\\\/g, "\\");
  }
  if (text.length >= 2 && text[0] === "'" && text[text.length - 1] === "'") {
    return text.slice(1, -1).replace(/''/g, "'");
  }
  return text;
}

function parseCount(raw: string | undefined): number | null {
  const text = String(raw ?? "").trim();
  if (!/^\d+$/.test(text)) return null;
  return Number(text);
}

/** Rebuild the backend `TokenUsage` payload from a leading YAML block (mock). */
export function parseTokenUsageFromMarkdown(markdown: string): TokenUsage | null {
  const match = LEADING_FRONTMATTER_RE.exec(String(markdown ?? ""));
  if (!match) return null;
  const flat: Record<string, string> = {};
  for (const line of match[1].split(/\r?\n/)) {
    if (!line || /^\s/.test(line) || line.trimStart().startsWith("-")) continue;
    const separator = line.indexOf(":");
    if (separator <= 0) continue;
    flat[line.slice(0, separator).trim()] = line.slice(separator + 1);
  }
  const input = parseCount(flat.input_tokens);
  const output = parseCount(flat.output_tokens);
  const total = parseCount(flat.total_tokens);
  if (input === null || output === null || total === null) return null;
  const calls = parseCount(flat.ai_calls);
  const partial = ["true", "yes", "1"].includes(
    unquote(flat.usage_partial ?? "").toLowerCase(),
  );
  return {
    provider: unquote(flat.ai_provider ?? ""),
    model: unquote(flat.ai_model ?? ""),
    input_tokens: input,
    output_tokens: output,
    total_tokens: total,
    calls: calls ?? 0,
    partial,
  };
}
