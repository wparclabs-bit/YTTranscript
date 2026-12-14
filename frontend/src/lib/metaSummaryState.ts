import type { JobState, LibraryItem, MetaPreflightResult } from "./types";

export const META_MIN_SELECTION = 2;
export const META_MAX_SELECTION = 10;

/** Meta-summaries are outputs, never inputs, of another meta-summary. */
export function canSelectForMeta(item: Pick<LibraryItem, "source_type"> | null | undefined): boolean {
  return item?.source_type !== "meta_summary";
}

/** Library items currently eligible as meta-summary sources (non-meta only). */
export function countEligibleMetaSources(library: readonly LibraryItem[]): number {
  return library.filter((item) => canSelectForMeta(item)).length;
}

function sameIds(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((value, index) => value === b[index]);
}

/**
 * Toggle one item in the multi-selection: `toggleMetaSelection(ids, itemId, max = 10)`.
 * Meta-summaries are rejected when the item/library is known, and the
 * selection is capped at `max` (removal from a full selection still works).
 * A library item may also be passed directly instead of an id.
 */
export function toggleMetaSelection(
  selectedIds: readonly string[],
  item: LibraryItem,
  max?: number,
): string[];
export function toggleMetaSelection(
  selectedIds: readonly string[],
  itemId: string,
  max?: number,
): string[];
export function toggleMetaSelection(
  selectedIds: readonly string[],
  itemId: string,
  library: readonly LibraryItem[],
): string[];
export function toggleMetaSelection(
  selectedIds: readonly string[],
  itemOrId: LibraryItem | string,
  maxOrLibrary: number | readonly LibraryItem[] = META_MAX_SELECTION,
): string[] {
  const current = [...selectedIds];
  const max = typeof maxOrLibrary === "number" ? maxOrLibrary : META_MAX_SELECTION;
  const library = Array.isArray(maxOrLibrary) ? maxOrLibrary : undefined;
  const resolved: LibraryItem | undefined =
    typeof itemOrId === "string"
      ? library?.find((entry) => entry.id === itemOrId)
      : itemOrId;
  const id = typeof itemOrId === "string" ? itemOrId : itemOrId.id;
  if (resolved && !canSelectForMeta(resolved)) return current;
  if (current.includes(id)) return current.filter((entry) => entry !== id);
  if (current.length >= max) return current;
  return [...current, id];
}

export type SelectionMetrics = {
  activeCount: number;
  totalChars: number;
  totalEstTokens: number;
  strategy: "direct" | "map_reduce";
  flaggedActiveCount: number;
};

/**
 * Recompute selection metrics client-side from the preflight result and the
 * currently checked ids, so header pills update live as the user toggles
 * sources inside the modal. `flaggedActiveCount` counts active sources the
 * "Uncheck flagged" action would remove (error severity or music/lyrics).
 */
export function computeSelectionMetrics(
  preflight: MetaPreflightResult | null | undefined,
  activeIds: readonly string[],
): SelectionMetrics {
  if (!preflight) {
    return { activeCount: 0, totalChars: 0, totalEstTokens: 0, strategy: "direct", flaggedActiveCount: 0 };
  }
  const active = new Set(activeIds);
  const sources = preflight.sources.filter(
    (source) => active.has(source.id || source.item_id),
  );
  const totalChars = sources.reduce((sum, source) => sum + (source.char_count ?? 0), 0);
  const totalEstTokens = sources.reduce((sum, source) => sum + (source.est_tokens ?? 0), 0);
  const flaggedActiveCount = sources.filter((source) =>
    (source.warnings ?? []).some(
      (warning) => warning.severity === "error" || warning.code === "music_or_lyrics",
    ),
  ).length;
  return {
    activeCount: sources.length,
    totalChars,
    totalEstTokens,
    strategy: totalChars <= (preflight.char_limit || 30000) ? "direct" : "map_reduce",
    flaggedActiveCount,
  };
}

const LEADING_FRONTMATTER_RE = /^\uFEFF?---[ \t]*\r?\n[\s\S]*?\r?\n---[ \t]*(?:\r?\n|$)/;

/**
 * Strip a leading YAML frontmatter block for UI rendering only. A `---`
 * anywhere else (thematic break) and an unclosed opening block are left
 * untouched; the file on disk is never modified by this helper.
 */
export function stripLeadingYamlFrontmatter(markdown: string): string {
  return String(markdown ?? "").replace(LEADING_FRONTMATTER_RE, "");
}

/**
 * Drop selected ids that no longer exist in the library (refresh/delete)
 * or that became meta-summaries. Returns the original array when unchanged
 * so callers can use it directly in a setState updater without loops.
 */
export function pruneMetaSelection(
  selectedIds: readonly string[],
  library: readonly LibraryItem[] | readonly string[],
): string[] {
  const byId = new Map<string, LibraryItem | null>();
  for (const entry of library) {
    if (typeof entry === "string") byId.set(entry, null);
    else byId.set(entry.id, entry);
  }
  const pruned = selectedIds.filter((id) => {
    if (!byId.has(id)) return false;
    const found = byId.get(id);
    return !found || canSelectForMeta(found);
  });
  return sameIds(pruned, selectedIds) ? [...selectedIds] : pruned;
}

/**
 * Candidate source ids right after a download/summary batch finishes: the
 * backend-reported `created_item_ids` that still exist in the library and
 * are not meta-summaries, deduped, capped at 10. Fewer than 2 → no shortcut.
 */
export function getBatchMetaCandidateIds(
  job: Pick<JobState, "created_item_ids"> | null | undefined,
  library: readonly LibraryItem[],
): string[] {
  const created = job?.created_item_ids ?? [];
  const byId = new Map(library.map((item) => [item.id, item]));
  const out: string[] = [];
  for (const id of created) {
    if (out.length >= META_MAX_SELECTION) break;
    const item = byId.get(id);
    if (!item || !canSelectForMeta(item) || out.includes(id)) continue;
    out.push(id);
  }
  return out.length >= META_MIN_SELECTION ? out : [];
}

/**
 * Ids to keep after "Uncheck flagged": sources without an error-severity
 * warning and without a music/lyrics warning.
 */
export function getUnflaggedSelectionIds(preflight: MetaPreflightResult | null | undefined): string[] {
  if (!preflight) return [];
  const out: string[] = [];
  for (const source of preflight.sources) {
    const id = source.id || source.item_id;
    if (!id) continue;
    const flagged = (source.warnings ?? []).some(
      (warning) => warning.severity === "error" || warning.code === "music_or_lyrics",
    );
    if (!flagged) out.push(id);
  }
  return out;
}
