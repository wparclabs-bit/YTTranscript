import test from "node:test";
import assert from "node:assert/strict";

import {
  canSelectForMeta,
  computeSelectionMetrics,
  countEligibleMetaSources,
  getBatchMetaCandidateIds,
  getUnflaggedSelectionIds,
  pruneMetaSelection,
  stripLeadingYamlFrontmatter,
  toggleMetaSelection,
} from "../src/lib/metaSummaryState.ts";
import { getMetaSummaryStrings } from "../src/lib/metaSummaryI18n.ts";
import type {
  JobState,
  LibraryItem,
  MetaPreflightResult,
} from "../src/lib/types.ts";

function item(partial: Partial<LibraryItem>): LibraryItem {
  return {
    id: "x",
    title: "Title",
    channel: "Chan",
    date: "2026-01-10",
    url: "",
    video_id: "",
    transcript_path: null,
    thumbnail_path: null,
    summaries: [],
    updated_at: 0,
    ...partial,
  };
}

const youtubeA = item({ id: "a", source_type: "youtube" });
const youtubeB = item({ id: "b", source_type: "youtube" });
const meeting = item({ id: "m", source_type: "meeting" });
const meta = item({ id: "meta-1", source_type: "meta_summary", channel: "Meta-Summaries" });

test("canSelectForMeta rejects meta summaries and accepts other sources", () => {
  assert.equal(canSelectForMeta(youtubeA), true);
  assert.equal(canSelectForMeta(meeting), true);
  assert.equal(canSelectForMeta(item({ id: "no-type" })), true);
  assert.equal(canSelectForMeta(meta), false);
});

test("countEligibleMetaSources ignores outputs and empty libraries", () => {
  assert.equal(countEligibleMetaSources([]), 0);
  assert.equal(countEligibleMetaSources([meta]), 0);
  assert.equal(countEligibleMetaSources([youtubeA, meta]), 1);
  assert.equal(countEligibleMetaSources([youtubeA, youtubeB, meeting, meta]), 3);
});

test("toggleMetaSelection adds, removes, rejects meta and caps at 10", () => {
  assert.deepEqual(toggleMetaSelection([], youtubeA), ["a"]);
  assert.deepEqual(toggleMetaSelection(["a"], youtubeA), []);
  assert.deepEqual(toggleMetaSelection(["a"], meta), ["a"]);
  const ten = Array.from({ length: 10 }, (_, i) => `id-${i}`);
  assert.deepEqual(toggleMetaSelection(ten, item({ id: "id-10" })), ten);
  // Removing from a full selection still works.
  assert.equal(toggleMetaSelection(ten, item({ id: "id-0" })).length, 9);
});

test("pruneMetaSelection drops deleted and meta-summary ids on refresh", () => {
  const library = [youtubeA, youtubeB, meta];
  assert.deepEqual(pruneMetaSelection(["a", "gone", "meta-1", "b"], library), ["a", "b"]);
  assert.deepEqual(pruneMetaSelection([], library), []);
});

test("getBatchMetaCandidateIds uses created ids, filters meta, dedupes and caps at 10", () => {
  const library = [
    youtubeA,
    youtubeB,
    meeting,
    meta,
    ...Array.from({ length: 10 }, (_, i) => item({ id: `c${i}`, source_type: "youtube" })),
  ];
  const job = { created_item_ids: ["a", "meta-1", "a", "missing", "b"] } as Partial<JobState>;
  assert.deepEqual(getBatchMetaCandidateIds(job as JobState, library), ["a", "b"]);

  const many = { created_item_ids: library.map((entry) => entry.id) } as Partial<JobState>;
  const capped = getBatchMetaCandidateIds(many as JobState, library);
  assert.equal(capped.length, 10);
  assert.ok(!capped.includes("meta-1"));
});

test("getBatchMetaCandidateIds returns [] below two candidates", () => {
  const library = [youtubeA, youtubeB];
  assert.deepEqual(getBatchMetaCandidateIds({ created_item_ids: ["a"] } as JobState, library), []);
  assert.deepEqual(getBatchMetaCandidateIds({} as JobState, library), []);
  assert.deepEqual(getBatchMetaCandidateIds(null, library), []);
});

test("getUnflaggedSelectionIds drops error and music warnings only", () => {
  const preflight = {
    sources: [
      { id: "clean", item_id: "clean", warnings: [] },
      {
        id: "short",
        item_id: "short",
        warnings: [{ code: "empty_or_too_short", severity: "error", detail: "too short" }],
      },
      {
        id: "song",
        item_id: "song",
        warnings: [{ code: "music_or_lyrics", severity: "warning", detail: "music" }],
      },
      {
        id: "brief",
        item_id: "brief",
        warnings: [{ code: "empty_or_too_short", severity: "warning", detail: "shortish" }],
      },
      {
        id: "dup",
        item_id: "dup",
        warnings: [{ code: "possible_duplicate", severity: "warning", detail: "dup" }],
      },
    ],
  } as unknown as MetaPreflightResult;
  assert.deepEqual(getUnflaggedSelectionIds(preflight), ["clean", "brief", "dup"]);
});

test("toggleMetaSelection accepts itemId + max signature", () => {
  assert.deepEqual(toggleMetaSelection(["a"], "b"), ["a", "b"]);
  assert.deepEqual(toggleMetaSelection(["a", "b"], "a"), ["b"]);
  assert.deepEqual(toggleMetaSelection(["a", "b"], "c", 2), ["a", "b"]);
  assert.deepEqual(toggleMetaSelection(["a"], "b", 2), ["a", "b"]);
  // With a library supplied, meta-summary ids are still rejected by id.
  assert.deepEqual(toggleMetaSelection(["a"], "meta-1", [youtubeA, meta]), ["a"]);
});

test("computeSelectionMetrics recomputes totals and strategy for the active subset", () => {
  const preflight = {
    char_limit: 1000,
    sources: [
      { id: "a", char_count: 400, est_tokens: 100, warnings: [] },
      {
        id: "song",
        char_count: 400,
        est_tokens: 100,
        warnings: [{ code: "music_or_lyrics", severity: "warning", detail: "song" }],
      },
      {
        id: "short",
        char_count: 300,
        est_tokens: 75,
        warnings: [{ code: "empty_or_too_short", severity: "error", detail: "short" }],
      },
    ],
  } as unknown as MetaPreflightResult;

  const all = computeSelectionMetrics(preflight, ["a", "song", "short"]);
  assert.deepEqual(all, {
    activeCount: 3,
    totalChars: 1100,
    totalEstTokens: 275,
    strategy: "map_reduce",
    flaggedActiveCount: 2,
  });

  const subset = computeSelectionMetrics(preflight, ["a"]);
  assert.equal(subset.activeCount, 1);
  assert.equal(subset.totalChars, 400);
  assert.equal(subset.strategy, "direct");
  assert.equal(subset.flaggedActiveCount, 0);

  assert.deepEqual(computeSelectionMetrics(null, []), {
    activeCount: 0,
    totalChars: 0,
    totalEstTokens: 0,
    strategy: "direct",
    flaggedActiveCount: 0,
  });
});

test("stripLeadingYamlFrontmatter only strips a leading closed block", () => {
  assert.equal(
    stripLeadingYamlFrontmatter('---\ntitle: "X"\nsource_type: "meta_summary"\n---\n# Body\n'),
    "# Body\n",
  );
  // A mid-document horizontal rule is never touched.
  const middle = "# Title\n\n---\n\nBody after rule\n";
  assert.equal(stripLeadingYamlFrontmatter(middle), middle);
  // An unclosed opening block is preserved verbatim.
  const unclosed = "---\ntitle: Nope\n# Body\n";
  assert.equal(stripLeadingYamlFrontmatter(unclosed), unclosed);
  // Frontmatter followed by a horizontal rule keeps the rule.
  assert.equal(
    stripLeadingYamlFrontmatter("---\ntitle: X\n---\nIntro\n\n---\n\nMore\n"),
    "Intro\n\n---\n\nMore\n",
  );
});

test("dictionary EN carries the exact spec labels", () => {
  const en = getMetaSummaryStrings("en");
  assert.equal(en.warnings.music, "Music / Lyrics");
  assert.equal(en.warnings.tooShort, "Too Short");
  assert.equal(en.warnings.duplicate, "Duplicate");
  assert.equal(en.warnings.summaryOnly, "Summary Only");
  assert.equal(en.strategyDirect, "Direct Synthesis");
  assert.equal(en.strategyMapReduce, "2-Pass Map-Reduce");
  assert.equal(en.uncheckFlagged, "Uncheck flagged");
  assert.equal(en.uncheckFlaggedCount(2), "Uncheck flagged (2)");
  assert.equal(en.focusTopicHint, "Helps exclude off-topic or music tracks automatically");
  assert.equal(en.synthesizedFrom(3), "Synthesized from 3 sources");
  assert.equal(en.advancedOptions, "Advanced options");
  assert.equal(en.generate, "Generate Meta-Summary");
  assert.equal(en.cancel, "Cancel");
  assert.equal(en.synthesize, "Synthesize…");
  assert.equal(en.metaSummaryCount(3), "Meta-Summary (3)");
  assert.equal(en.modes.master_guide.label, "Master Guide");
  assert.equal(en.modes.comparison_matrix.label, "Comparison Matrix");
  assert.equal(en.modes.actionable_playbook.label, "Actionable Playbook / SOP");
  assert.equal(en.modes.consensus_debate.label, "Consensus vs. Debate");
  assert.equal(en.modes.study_qa.label, "Study / Q&A Pack");
  for (const mode of Object.values(en.modes)) {
    assert.ok(mode.description.length > 10, mode.label);
  }
  assert.equal(en.stageLabels.analyzing_source, "Analyzing source");
  assert.ok(en.errors.META_TOO_FEW_SOURCES.length > 3);
  assert.ok(en.errors.META_PROVIDER_ERROR.length > 3);
});

test("dictionary ID differs, defaults to EN, and maps every error code", () => {
  const en = getMetaSummaryStrings();
  assert.equal(getMetaSummaryStrings("en").title, en.title);
  const id = getMetaSummaryStrings("id");
  assert.notEqual(id.title, en.title);
  assert.equal(id.uncheckFlaggedCount(3), "Batalkan yang ditandai (3)");
  assert.equal(id.synthesizedFrom(2), "Disintesis dari 2 sumber");
  assert.equal(id.generate, "Buat Ringkasan Meta");
  assert.equal(id.metaSummaryCount(2), "Ringkasan Meta (2)");
  const codes = [
    "META_TOO_FEW_SOURCES",
    "META_TOO_MANY_SOURCES",
    "META_TOO_MANY_DUPLICATES",
    "META_SOURCE_NOT_FOUND",
    "META_INVALID_SOURCE_TYPE",
    "META_NO_USABLE_CONTENT",
    "META_INVALID_MODE",
    "META_CANCELLED",
    "META_PROVIDER_ERROR",
  ] as const;
  for (const code of codes) {
    assert.ok(en.errors[code], `EN missing ${code}`);
    assert.ok(id.errors[code], `ID missing ${code}`);
    assert.notEqual(id.errors[code], en.errors[code], code);
  }
  // Unknown locales fall back to English at runtime.
  assert.equal(getMetaSummaryStrings("fr" as never).title, en.title);
});
