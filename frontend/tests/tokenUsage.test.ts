/**
 * v1.13.0 Wave 2 token usage presentation tests (node:test).
 *
 * Pure helpers only: compact formatting, localized tooltip building and
 * frontmatter parsing for the mock bridge. A missing/invalid usage must never
 * produce a pill or an "unavailable" string (legacy documents stay clutter-free).
 */
import test from "node:test";
import assert from "node:assert/strict";

import {
  formatTokenCount,
  formatTokenUsageCompact,
  isTokenUsage,
  parseTokenUsageFromMarkdown,
  tokenUsageTooltip,
} from "../src/lib/tokenUsage.ts";
import { t } from "../src/lib/i18n.ts";
import type { TokenUsage } from "../src/lib/types.ts";

const FULL: TokenUsage = {
  provider: "openai_compatible",
  model: "gpt-4o-mini",
  input_tokens: 1200,
  output_tokens: 220,
  total_tokens: 1420,
  calls: 3,
  partial: false,
};

test("formatTokenCount groups thousands deterministically", () => {
  assert.equal(formatTokenCount(0), "0");
  assert.equal(formatTokenCount(850), "850");
  assert.equal(formatTokenCount(1420), "1,420");
  assert.equal(formatTokenCount(1234567), "1,234,567");
  // Defensive: the pill never renders NaN/negative garbage.
  assert.equal(formatTokenCount(Number.NaN), "0");
  assert.equal(formatTokenCount(Number.POSITIVE_INFINITY), "0");
  assert.equal(formatTokenCount(-5), "0");
  assert.equal(formatTokenCount(12.7), "12");
});

test("formatTokenUsageCompact hides missing usage and marks partial totals", () => {
  assert.equal(formatTokenUsageCompact(FULL), "1,420");
  assert.equal(formatTokenUsageCompact({ ...FULL, partial: true }), "1,420*");
  assert.equal(formatTokenUsageCompact(null), null);
  assert.equal(formatTokenUsageCompact(undefined), null);
  assert.equal(formatTokenUsageCompact({} as TokenUsage), null);
  assert.equal(
    formatTokenUsageCompact({ ...FULL, total_tokens: -1 } as TokenUsage),
    null,
  );
  assert.equal(
    formatTokenUsageCompact({ ...FULL, total_tokens: Number.NaN } as TokenUsage),
    null,
  );
});

test("isTokenUsage rejects malformed objects without throwing", () => {
  assert.equal(isTokenUsage(FULL), true);
  assert.equal(isTokenUsage({ ...FULL, partial: undefined }), true);
  for (const bad of [
    null,
    undefined,
    "1,420",
    42,
    [],
    {},
    { ...FULL, input_tokens: "1200" },
    { ...FULL, total_tokens: -1 },
    { ...FULL, calls: Number.NaN },
    { ...FULL, partial: "yes" },
    { ...FULL, provider: 7 },
  ]) {
    assert.equal(isTokenUsage(bad), false, JSON.stringify(bad));
  }
});

test("tokenUsageTooltip is bilingual and covers input/output/total/model/calls", () => {
  const en = tokenUsageTooltip(FULL, "en");
  const id = tokenUsageTooltip(FULL, "id");
  assert.ok(en && id);
  for (const fragment of [
    "1,200",
    "220",
    "1,420",
    "gpt-4o-mini",
    "openai_compatible",
    "3",
    t("usage.input", "en"),
    t("usage.output", "en"),
    t("usage.total", "en"),
    t("usage.calls", "en"),
    t("usage.model", "en"),
    t("usage.provider", "en"),
  ]) {
    assert.ok(en!.includes(fragment), `EN tooltip missing ${fragment}: ${en}`);
  }
  assert.ok(id!.includes(t("usage.calls", "id")));
  assert.ok(id!.includes(t("usage.provider", "id")));
  assert.notEqual(en, id);
  assert.ok(!en!.includes(t("usage.partialNote", "en")));
});

test("partial usage adds a localized asterisk note to the tooltip", () => {
  const partial = { ...FULL, partial: true };
  assert.ok(tokenUsageTooltip(partial, "en")!.includes(t("usage.partialNote", "en")));
  assert.ok(tokenUsageTooltip(partial, "id")!.includes(t("usage.partialNote", "id")));
  assert.notEqual(
    t("usage.partialNote", "en"),
    t("usage.partialNote", "id"),
  );
});

test("tokenUsageTooltip returns null for missing or invalid usage", () => {
  assert.equal(tokenUsageTooltip(null, "en"), null);
  assert.equal(tokenUsageTooltip(undefined, "id"), null);
  assert.equal(tokenUsageTooltip({} as TokenUsage, "en"), null);
  assert.equal(tokenUsageTooltip({ ...FULL, total_tokens: -1 } as TokenUsage, "id"), null);
});

test("parseTokenUsageFromMarkdown reads the v1.13 frontmatter block", () => {
  const markdown = [
    "---",
    'ai_provider: "anthropic"',
    'ai_model: "claude-sonnet"',
    "input_tokens: 30",
    "output_tokens: 12",
    "total_tokens: 42",
    "ai_calls: 2",
    "usage_partial: true",
    "---",
    "# Summary",
    "",
    "Body.",
  ].join("\n");
  assert.deepEqual(parseTokenUsageFromMarkdown(markdown), {
    provider: "anthropic",
    model: "claude-sonnet",
    input_tokens: 30,
    output_tokens: 12,
    total_tokens: 42,
    calls: 2,
    partial: true,
  });
});

test("parseTokenUsageFromMarkdown ignores legacy and malformed documents", () => {
  assert.equal(parseTokenUsageFromMarkdown("# Summary\n\nBody."), null);
  assert.equal(
    parseTokenUsageFromMarkdown('---\ntitle: "X"\n---\n# X\n'),
    null,
  );
  // An unclosed block is prose, never metadata.
  assert.equal(
    parseTokenUsageFromMarkdown("---\ntotal_tokens: 10\n# Body\n"),
    null,
  );
  assert.equal(
    parseTokenUsageFromMarkdown(
      "---\nai_provider: \"x\"\ninput_tokens: -1\noutput_tokens: 2\ntotal_tokens: 1\n---\n# X\n",
    ),
    null,
  );
});

test("all new Wave 2 i18n keys exist in EN and ID", () => {
  const keys = [
    "usage.pillAria",
    "usage.tooltipTitle",
    "usage.input",
    "usage.output",
    "usage.total",
    "usage.calls",
    "usage.model",
    "usage.provider",
    "usage.partialNote",
    "rail.metaSelectNeedsTwo",
    "rail.metaSelectAria",
    "meta.synthesizeHint",
  ];
  for (const key of keys) {
    const en = t(key, "en");
    const id = t(key, "id");
    assert.notEqual(en, key, `${key} missing in EN`);
    assert.notEqual(id, key, `${key} missing in ID`);
    assert.ok(en.trim().length > 0 && id.trim().length > 0, key);
  }
  // Distinct copy for the keys where a literal translation matters.
  for (const key of ["usage.pillAria", "usage.tooltipTitle", "usage.partialNote", "rail.metaSelectNeedsTwo", "rail.metaSelectAria", "meta.synthesizeHint"]) {
    assert.notEqual(t(key, "en"), t(key, "id"), key);
  }
});
