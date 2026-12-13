import type { JobState, LibraryItem, MeetingsTab, ViewId } from "./types";

export const TOAST_DURATION_MS = 3800;

export type RailNavId = "batch" | "live" | "import" | "manual" | "watchlist";

/** Expanded 268px / collapsed 60px (shared by the Rail and its tests). */
export function railWidth(collapsed: boolean): 60 | 268 {
  return collapsed ? 60 : 268;
}

/** Exactly one workspace destination is active for a given route. */
export function railNavActive(
  view: ViewId,
  meetingsTab: MeetingsTab,
  id: RailNavId,
): boolean {
  if (id === "batch") return view === "batch";
  if (id === "manual") return view === "manual";
  if (id === "watchlist") return view === "watchlist";
  if (view !== "meetings") return false;
  return id === "live" ? meetingsTab === "live" : meetingsTab === "import";
}

/** Watchlist keeps one primary action: download when new videos exist, else check. */
export function watchlistPrimaryAction(newVideoCount: number): "download" | "check" {
  return newVideoCount > 0 ? "download" : "check";
}

function normalizePath(value: string | null | undefined): string {
  return String(value ?? "").replace(/\//g, "\\").toLowerCase();
}

/**
 * Pick the library document produced by a finished job. A direct
 * `job.result_item_id` lookup wins first (meta-summaries have an empty
 * transcript_path, so directory matching can never find them); otherwise
 * the newest item under `job.result_dir`; otherwise the newest item.
 * Returns null when the library is empty.
 */
export function latestCompletionItem(
  library: LibraryItem[],
  job: JobState | null | undefined,
): LibraryItem | null {
  if (library.length === 0) return null;
  const directId = job?.result_item_id?.trim();
  if (directId) {
    const direct = library.find((item) => item.id === directId);
    if (direct) return direct;
  }
  const byNewest = [...library].sort((a, b) => b.updated_at - a.updated_at);
  const dir = normalizePath(job?.result_dir);
  if (dir) {
    const underDir = byNewest.filter((item) =>
      normalizePath(item.transcript_path).startsWith(dir),
    );
    if (underDir.length > 0) return underDir[0];
  }
  return byNewest[0];
}

/** Completion banner primary action: open the document, or the folder. */
export function completionPrimaryAction(hasDocument: boolean): "document" | "folder" {
  return hasDocument ? "document" : "folder";
}
