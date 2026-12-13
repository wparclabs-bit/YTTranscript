import test from "node:test";
import assert from "node:assert/strict";

import {
  TOAST_DURATION_MS,
  completionPrimaryAction,
  latestCompletionItem,
  railNavActive,
  railWidth,
  watchlistPrimaryAction,
} from "../src/lib/navigationState.ts";
import type { JobState, LibraryItem } from "../src/lib/types.ts";

function item(id: string, transcriptPath: string | null, updatedAt: number): LibraryItem {
  return {
    id,
    title: id,
    channel: "Channel",
    date: "20261213",
    url: "",
    video_id: "",
    transcript_path: transcriptPath,
    thumbnail_path: null,
    summaries: [],
    updated_at: updatedAt,
  };
}

function job(resultDir: string): JobState {
  return {
    job: "download",
    status: "done",
    active_index: 1,
    total: 1,
    current_title: "done",
    stage: "done",
    stage_label: "Done",
    progress: 1,
    paused: false,
    counts: { success: 1, skipped: 0, failed: 0, cancelled: 0 },
    result_dir: resultDir,
  };
}

test("rail is 268px expanded and 60px collapsed", () => {
  assert.equal(railWidth(false), 268);
  assert.equal(railWidth(true), 60);
});

test("rail nav highlights exactly one workspace destination", () => {
  assert.equal(railNavActive("batch", "import", "batch"), true);
  assert.equal(railNavActive("meetings", "live", "live"), true);
  assert.equal(railNavActive("meetings", "import", "import"), true);
  assert.equal(railNavActive("meetings", "live", "import"), false);
  assert.equal(railNavActive("manual", "import", "manual"), true);
  assert.equal(railNavActive("watchlist", "import", "watchlist"), true);
  assert.equal(railNavActive("document", "import", "batch"), false);
  assert.equal(railNavActive("pipeline", "import", "batch"), false);
});

test("watchlist has exactly one primary action per state", () => {
  assert.equal(watchlistPrimaryAction(0), "check");
  assert.equal(watchlistPrimaryAction(1), "download");
  assert.equal(watchlistPrimaryAction(12), "download");
});

test("completion banner opens the newest document under the job result dir", () => {
  const dir = "D:\\Output\\_Meetings\\2026-12-13_Sync";
  const library = [
    item("older", `${dir}\\Transcript\\older.md`, 10),
    item("newest", `${dir}\\Transcript\\newest.md`, 20),
    item("other", "D:\\Output\\Other\\x.md", 99),
  ];
  assert.equal(latestCompletionItem(library, job(dir))?.id, "newest");
  assert.equal(latestCompletionItem(library, job("D:\\Output\\Missing"))?.id, "other");
  assert.equal(latestCompletionItem([], job(dir)), null);
  assert.equal(latestCompletionItem(library, null)?.id, "other");
});

test("completion item prefers result_item_id over the result_dir match", () => {
  const dir = "D:\\Output\\ChanA";
  const library = [
    item("newer-in-dir", `${dir}\\Transcript\\newer.md`, 99),
    item("meta-abc", "", 10),
  ];
  const metaJob = { ...job(dir), job: "meta_summary", result_item_id: "meta-abc" };
  assert.equal(latestCompletionItem(library, metaJob)?.id, "meta-abc");
  // Unknown result_item_id falls back to the result_dir/newest logic.
  assert.equal(
    latestCompletionItem(library, { ...metaJob, result_item_id: "gone" })?.id,
    "newer-in-dir",
  );
});

test("completion primary action prefers the document and falls back to folder", () => {
  assert.equal(completionPrimaryAction(true), "document");
  assert.equal(completionPrimaryAction(false), "folder");
  assert.equal(TOAST_DURATION_MS, 3800);
});
