// M2.3 pre-flight context budget (pure TypeScript, DOM-free).
//
// Zero-round-trip mirror of the backend model-aware chunk sizing
// (`summarizer.resolve_effective_chunk_limit` + `shared_catalog` ceiling):
// the UI can warn *before* any paid call without asking Python. Matching
// semantics come from `resolveModelCapabilities` (shared/models.json).

import { resolveModelCapabilities } from "./sharedCatalog.ts";

export const AI_CHUNK_MIN = 8000;
export const AI_CHUNK_MAX = 120000;
/** Untouched configured default; at this value the catalog recommended
 * chunk size is adopted, exactly as on the backend. */
export const DEFAULT_CHUNK_LIMIT = 30000;

export type ContextBudgetSeverity = "ok" | "chunked" | "tight";

export type ContextBudget = {
  estimated_input_tokens: number;
  context_window_tokens: number;
  max_output_tokens: number;
  recommended_chunk_chars: number;
  effective_chunk_limit: number;
  estimated_chunks: number;
  severity: ContextBudgetSeverity;
  matched: boolean;
  matched_id: string | null;
};

function clampChunk(value: number, fallback: number): number {
  if (!Number.isFinite(value)) return fallback;
  return Math.min(AI_CHUNK_MAX, Math.max(AI_CHUNK_MIN, Math.round(value)));
}

/** Conservative safe ceiling in chars: (ctx - max_out - 2000) * 3, clamped. */
export function safeChunkCeilingChars(contextWindowTokens: number, maxOutputTokens: number): number {
  const usable = Math.max(0, (contextWindowTokens || 0) - (maxOutputTokens || 0) - 2000);
  return clampChunk(usable * 3, AI_CHUNK_MAX);
}

/**
 * Mirror of `summarizer.resolve_effective_chunk_limit` precedence:
 * preset override > catalog recommended at the untouched default >
 * custom configured limit — always clamped and ceiling-capped.
 */
export function resolveEffectiveChunkLimit(
  modelId: string,
  providerKind: string | undefined,
  configuredLimit: number,
  presetChunkOverride?: number | null,
): number {
  const caps = resolveModelCapabilities(modelId, providerKind);
  const ceiling = safeChunkCeilingChars(caps.contextWindowTokens, caps.maxOutputTokens);
  if (presetChunkOverride != null && Number.isFinite(presetChunkOverride)) {
    return Math.min(clampChunk(presetChunkOverride, DEFAULT_CHUNK_LIMIT), ceiling);
  }
  const configured = clampChunk(configuredLimit, DEFAULT_CHUNK_LIMIT);
  if (configured === DEFAULT_CHUNK_LIMIT && caps.recommendedChunkChars > 0) {
    return Math.min(clampChunk(caps.recommendedChunkChars, DEFAULT_CHUNK_LIMIT), ceiling);
  }
  return Math.min(configured, ceiling);
}

/** Compact context-window badge label: 128000 -> "128K", 1048576 -> "1M". */
export function formatContextWindow(tokens: number): string {
  if (!Number.isFinite(tokens) || tokens <= 0) return "";
  if (tokens >= 1_000_000) {
    const value = tokens / 1_000_000;
    const text = value >= 10 ? String(Math.round(value)) : value.toFixed(1).replace(/\.0$/, "");
    return `${text}M`;
  }
  if (tokens >= 1000) return `${Math.round(tokens / 1000)}K`;
  return `${Math.round(tokens)}`;
}

/**
 * Estimate whether a transcript of `textChars` fits the selected model.
 * When `effectiveChunkLimit` is omitted, the model-aware default sizing
 * (30000 untouched default) is assumed. Severity: "ok" single pass fits,
 * "chunked" map-reduce will run, "tight" very large relative to the model
 * context (>4 chunks, or the transcript alone exceeds the context window).
 */
export function estimateContextBudget(
  textChars: number,
  modelId: string,
  providerKind?: string,
  effectiveChunkLimit?: number,
): ContextBudget {
  const caps = resolveModelCapabilities(modelId, providerKind);
  const ceiling = safeChunkCeilingChars(caps.contextWindowTokens, caps.maxOutputTokens);
  const limit =
    effectiveChunkLimit != null && Number.isFinite(effectiveChunkLimit)
      ? Math.min(clampChunk(effectiveChunkLimit, DEFAULT_CHUNK_LIMIT), ceiling)
      : resolveEffectiveChunkLimit(modelId, providerKind, DEFAULT_CHUNK_LIMIT);
  const chars = Math.max(0, Math.round(textChars || 0));
  const estimatedInputTokens = Math.ceil(chars / 4);
  const estimatedChunks = chars === 0 ? 0 : Math.max(1, Math.ceil(chars / limit));
  const severity: ContextBudgetSeverity =
    estimatedChunks <= 1
      ? "ok"
      : estimatedChunks > 4 || estimatedInputTokens > caps.contextWindowTokens
        ? "tight"
        : "chunked";
  return {
    estimated_input_tokens: estimatedInputTokens,
    context_window_tokens: caps.contextWindowTokens,
    max_output_tokens: caps.maxOutputTokens,
    recommended_chunk_chars: caps.recommendedChunkChars,
    effective_chunk_limit: limit,
    estimated_chunks: estimatedChunks,
    severity,
    matched: caps.matched,
    matched_id: caps.matchedId,
  };
}
