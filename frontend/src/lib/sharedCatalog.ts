// Shared provider/model catalogs (ADR 0014 §4, M1.3).
// Single source of truth: repo-root shared/providers.json + shared/models.json.
// Vite bundles the JSON at build time (fully offline); Node 24 `node --test`
// loads the same files via import attributes. Matching semantics are kept
// byte-identical with src/shared_catalog.py (exact → prefix-strip →
// longest-prefix → defaults) and covered by parity tests on both sides.

import providersJson from "../../../shared/providers.json" with { type: "json" };
import modelsJson from "../../../shared/models.json" with { type: "json" };
import type { AiProviderKind } from "./types";

export type ProviderTemplate = {
  id: string;
  label: string;
  kind: AiProviderKind;
  base_url: string;
  default_model: string;
  requires_key: boolean;
};

export type ModelCapabilityEntry = {
  id: string;
  provider_kind: string;
  context_window_tokens: number;
  max_output_tokens: number;
  recommended_chunk_chars: number;
  supports_streaming: boolean;
};

export type ModelCapabilities = {
  modelId: string;
  matched: boolean;
  matchedId: string | null;
  providerKind: string | null;
  contextWindowTokens: number;
  maxOutputTokens: number;
  recommendedChunkChars: number;
  supportsStreaming: boolean;
};

type ProvidersCatalog = {
  schema_version: number;
  provider_kinds: string[];
  templates: ProviderTemplate[];
};

type ModelsCatalog = {
  schema_version: number;
  defaults: Omit<ModelCapabilityEntry, "id" | "provider_kind">;
  models: ModelCapabilityEntry[];
};

export const PROVIDERS_CATALOG = providersJson as unknown as ProvidersCatalog;
export const MODELS_CATALOG = modelsJson as unknown as ModelsCatalog;

export const PROVIDER_KINDS: string[] = PROVIDERS_CATALOG.provider_kinds;
export const PROVIDER_TEMPLATES: ProviderTemplate[] = PROVIDERS_CATALOG.templates;

function variants(normalized: string): string[] {
  const list = [normalized];
  if (normalized.startsWith("models/")) list.push(normalized.slice("models/".length));
  if (normalized.includes("/")) {
    list.push(normalized.split("/", 1)[1] ?? "");
    list.push(normalized.slice(normalized.lastIndexOf("/") + 1));
  }
  return [...new Set(list.filter(Boolean))];
}

export function resolveModelCapabilities(
  modelId: string,
  providerKind?: string,
): ModelCapabilities {
  const defaults = MODELS_CATALOG.defaults;
  const kindFilter = (providerKind ?? "").trim().toLowerCase() || null;
  const pool = MODELS_CATALOG.models.filter(
    (entry) => kindFilter === null || entry.provider_kind.toLowerCase() === kindFilter,
  );
  const normalized = (modelId ?? "").trim().toLowerCase();
  const names = variants(normalized);

  let hit: ModelCapabilityEntry | undefined;
  for (const variant of names) {
    hit = pool.find((entry) => entry.id.toLowerCase() === variant);
    if (hit) break;
  }
  if (!hit && normalized) {
    let bestLen = -1;
    for (const entry of pool) {
      const entryId = entry.id.toLowerCase();
      if (entryId.length < 2) continue;
      for (const variant of names) {
        if (variant.startsWith(entryId) && entryId.length > bestLen) {
          hit = entry;
          bestLen = entryId.length;
        }
      }
    }
  }

  const source = hit ?? defaults;
  return {
    modelId: modelId ?? "",
    matched: hit !== undefined,
    matchedId: hit ? hit.id : null,
    providerKind: hit ? hit.provider_kind : null,
    contextWindowTokens: source.context_window_tokens,
    maxOutputTokens: source.max_output_tokens,
    recommendedChunkChars: source.recommended_chunk_chars,
    supportsStreaming: source.supports_streaming,
  };
}
