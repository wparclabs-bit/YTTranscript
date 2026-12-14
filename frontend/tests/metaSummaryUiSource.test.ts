import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import tailwindConfig from "../tailwind.config.js";

const SRC_ROOT = new URL("../src/", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const read = (rel: string) => readFileSync(join(SRC_ROOT, rel), "utf8");

const rail = read("components/Rail.tsx");
const app = read("App.tsx");
const modal = read("components/MetaSummaryModal.tsx");
const studio = read("views/DocumentStudio.tsx");
const pipeline = read("views/LivePipeline.tsx");
const usagePill = read("components/TokenUsagePill.tsx");
const bridge = read("lib/bridge.ts");
const mockBridge = read("lib/mockBridge.ts");

test("Rail multi-select uses ghost controls and the themed Checkbox, never bg-accent buttons", () => {
  assert.match(rail, /source_type === "meta_summary"/);
  assert.match(rail, /<Checkbox/);
  assert.match(rail, /Synthesize/);
  assert.match(rail, /bg-surface-elevated/);
  assert.ok(!/<select[\s>]/.test(rail), "Rail renders a native select");
  assert.ok(!/type="checkbox"/.test(rail), "Rail renders a native checkbox");
  assert.ok(!/variant="primary"/.test(rail), "Rail must not carry a primary CTA button");
  assert.ok(!/bg-accent(?!-)/.test(rail), "Rail must contain zero exact bg-accent tokens");
});

test("surface-elevated and border-strong tokens are alpha-aware", () => {
  const config = tailwindConfig as {
    theme: { extend: { colors: Record<string, string>; borderColor: Record<string, string> } };
  };
  assert.match(
    String(config.theme.extend.colors["surface-elevated"] ?? ""),
    /^rgb\(var\(--[a-z0-9-]+-rgb\) \/ <alpha-value>\)$/,
  );
  assert.match(
    String(config.theme.extend.borderColor["border-strong"] ?? ""),
    /^rgb\(var\(--border-strong-rgb\) \/ calc\(<alpha-value> \* var\(--border-strong-alpha\)\)\)$/,
  );
});

test("MetaSummaryModal has exactly one primary CTA and uses Radix Select + Checkbox", () => {
  const primaryCount = modal.split('variant="primary"').length - 1;
  assert.equal(primaryCount, 1, "modal must have exactly one primary CTA");
  assert.match(modal, /<Select/);
  assert.match(modal, /<Checkbox/);
  assert.match(modal, /strings\.generate/);
  assert.ok(!/<select[\s>]/.test(modal), "modal renders a native select");
  assert.ok(!/type="checkbox"/.test(modal), "modal renders a native checkbox");
  assert.match(modal, /inspectMetaSources/);
  assert.match(modal, /startMetaSummary/);
  assert.match(modal, /computeSelectionMetrics/);
  assert.match(modal, /uncheckFlaggedCount/);
  assert.match(modal, /advancedOptions/);
  assert.match(modal, /focusTopicHint/);
  assert.match(modal, /running \|\| starting/);
  assert.match(modal, /doneMessage/);
  assert.match(modal, /font-display[^"\n]*font-normal/);
});

test("App wires the batch-completion Meta-Summary shortcut", () => {
  assert.match(app, /getBatchMetaCandidateIds/);
  assert.match(app, /MetaSummaryModal/);
  assert.match(app, /metaSummaryCount/);
  assert.match(app, /bg-surface-elevated/);
  assert.match(app, /border-border-strong/);
});

test("DocumentStudio shows meta provenance from item.meta", () => {
  assert.match(studio, /source_type === "meta_summary"/);
  assert.match(studio, /meta\.sources/);
  assert.match(studio, /mode_label/);
  assert.match(studio, /synthesizedFrom/);
  assert.match(studio, /sourcesWord/);
  assert.match(studio, /aria-expanded/);
});

test("bridge and mock bridge expose the meta methods", () => {
  assert.match(bridge, /inspect_meta_sources/);
  assert.match(bridge, /start_meta_summary/);
  assert.match(mockBridge, /inspectMetaSources/);
  assert.match(mockBridge, /startMetaSummary/);
  assert.match(mockBridge, /meta_summary/);
});

test("Rail meta entry stays visible below 2 sources: disabled with a bilingual hint", () => {
  assert.match(rail, /metaSelectNeedsTwo/);
  assert.match(rail, /countEligibleMetaSources/);
  assert.match(rail, /META_MIN_SELECTION/);
  assert.match(rail, /disabled=\{metaDisabled\}/);
  // The expandable entry is wrapped so the tooltip survives a disabled button.
  assert.match(rail, /title=\{metaDisabled \?/);
});

test("Rail collapsed 60px layout has one compact Meta-Summary icon entry", () => {
  // The collapsed rail keeps a single icon-only Meta-Summary entry.
  assert.match(rail, /\{!collapsed \? \(/);
  assert.match(rail, /onOpenMetaSelect/);
  assert.match(rail, /aria-label=\{t\("rail\.metaSelectAria"\)\}[\s\S]{0,300}onOpenMetaSelect/);
  assert.match(rail, /rail\.metaSelectNeedsTwo/);
  assert.match(rail, /rail\.metaSelectAria/);
  // The collapsed entry is an icon-only control, never a second primary CTA.
  assert.ok(!/bg-accent(?!-)/.test(rail), "Rail must contain zero exact bg-accent tokens");
});

test("the Synthesize button explains the 2-item minimum", () => {
  assert.match(rail, /meta\.synthesizeHint/);
  assert.match(rail, /disabled=\{metaSelectedIds.length < 2\}/);
});

test("App expands the rail and enters selection mode from the collapsed entry", () => {
  assert.match(app, /onOpenMetaSelect=\{/);
  assert.match(app, /setRailCollapsed\(false\)/);
  assert.match(app, /setMetaSelectMode\(true\)/);
  assert.match(app, /eligibleMetaCount/);
  // Library changes that drop below 2 eligible items exit selection safely.
  assert.match(app, /setMetaSelectMode\(false\)/);
  assert.match(app, /setMetaSelectedIds\(\[\]\)/);
});

test("DocumentStudio shows a font-mono tabular pill only when usage exists", () => {
  assert.match(studio, /TokenUsagePill/);
  assert.match(studio, /metadata\?\.usage/);
  assert.match(studio, /usage=\{usage\}/);
  assert.match(usagePill, /font-mono/);
  assert.match(usagePill, /tabular-nums/);
  assert.match(usagePill, /text-\[12px\]/);
  assert.match(usagePill, /usage\.pillAria/);
  assert.match(usagePill, /tokenUsageTooltip/);
  assert.ok(!/bg-accent(?!-)/.test(usagePill), "usage pill must not be an accent CTA");
});

test("job completion surfaces token usage in App and LivePipeline", () => {
  assert.match(app, /token_usage/);
  assert.match(app, /TokenUsagePill/);
  assert.match(pipeline, /token_usage/);
  assert.match(pipeline, /TokenUsagePill/);
});

test("mock bridge mirrors usage metadata and done token_usage events", () => {
  assert.match(mockBridge, /TokenUsage/);
  assert.match(mockBridge, /parseTokenUsageFromMarkdown/);
  assert.match(mockBridge, /usage:/);
  assert.match(mockBridge, /token_usage:/);
});

test("mock download done frame carries usage for the Live Pipeline pill", () => {
  const start = mockBridge.indexOf("private async runDownload");
  const end = mockBridge.indexOf("async toggle_pause_download");
  assert.ok(start >= 0 && end > start, "runDownload body must exist");
  const downloadBody = mockBridge.slice(start, end);
  assert.match(downloadBody, /token_usage:/);
});

