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
