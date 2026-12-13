import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import {
  EMPTY_SELECT_SENTINEL,
  fromRadixValue,
  resolveSelectValue,
  toRadixValue,
} from "../src/lib/selectState.ts";

const SRC_ROOT = new URL("../src/", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const ui = readFileSync(join(SRC_ROOT, "components", "ui.tsx"), "utf8");

test("empty-string option values round-trip through the Radix sentinel", () => {
  assert.equal(toRadixValue(""), EMPTY_SELECT_SENTINEL);
  assert.equal(fromRadixValue(EMPTY_SELECT_SENTINEL), "");
  assert.equal(toRadixValue("auto"), "auto");
  assert.equal(fromRadixValue("auto"), "auto");
});

test('value "" with an "" option resolves to the sentinel so its label shows', () => {
  const options = [
    { value: "", label: "Auto (Active Windows Output)" },
    { value: "42", label: "Speakers" },
  ];
  const resolved = resolveSelectValue("", options);
  assert.equal(resolved, EMPTY_SELECT_SENTINEL);
  // Selecting it back out converts to the real empty value.
  assert.equal(fromRadixValue(resolved), "");
});

test("unmatched value falls back to the first enabled option (never blank)", () => {
  const options = [
    { value: "gone-first", label: "Disabled", disabled: true },
    { value: "here", label: "Here" },
  ];
  assert.equal(resolveSelectValue("missing-id", options), "here");
});

test("unmatched value with an explicit placeholder keeps the placeholder state", () => {
  const options = [{ value: "a", label: "A" }];
  assert.equal(resolveSelectValue("missing-id", options, "Select microphone"), "");
  assert.equal(resolveSelectValue("", options, "No microphone found"), "");
});

test("empty option list resolves to the empty state", () => {
  assert.equal(resolveSelectValue("anything", []), "");
});

test("ui Select maps values through the sentinel, wraps ItemText, and sits above Modal", () => {
  assert.match(ui, /from "\.\.\/lib\/selectState"/);
  assert.match(ui, /resolveSelectValue/);
  assert.match(ui, /RadixSelect\.ItemText/);
  assert.match(ui, /z-\[70\]/);
  assert.ok(!/value=\{value \|\| undefined\}/.test(ui), "raw empty value still blanks the trigger");
});
