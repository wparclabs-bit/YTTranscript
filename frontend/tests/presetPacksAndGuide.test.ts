/**
 * v1.14.0 Wave 2: Preset Packs / custom preset lifecycle / User Guide launcher.
 *
 * Pure contract tests: the MockBridge is deterministic and never touches a
 * browser, native dialog or real user file.
 */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { MockBridge } from "../src/lib/mockBridge.ts";
import { formatBridgeError } from "../src/lib/i18n.ts";

const NEW_ERROR_CODES = [
  "PRESET_BUILTIN_READONLY",
  "PRESET_NOT_FOUND",
  "PRESET_PACK_TOO_LARGE",
  "PRESET_PACK_INVALID",
  "PRESET_LIMIT_EXCEEDED",
  "PRESET_PACK_PATH_BLOCKED",
  "USER_GUIDE_NOT_FOUND",
  "USER_GUIDE_OPEN_FAILED",
];

test("mock export_presets_pack returns a versioned pack summary", async () => {
  const bridge = new MockBridge();
  const result = await bridge.export_presets_pack();
  assert.equal(result.ok, true);
  assert.deepEqual(result.data, {
    cancelled: false,
    path: "mock://yttranscript-presets.json",
    count: 7,
    schema_version: 1,
  });
});

test("mock import_presets_pack adds once then updates the imported preset", async () => {
  const bridge = new MockBridge();
  const first = await bridge.import_presets_pack();
  assert.equal(first.ok, true);
  assert.equal(first.data?.cancelled, false);
  if (!first.data || first.data.cancelled) throw new Error("expected an import");
  assert.equal(first.data.imported, 1);
  assert.equal(first.data.updated, 0);
  assert.equal(first.data.skipped, 0);
  assert.equal(first.data.total, 8);
  assert.ok(first.data.presets.some((preset) => preset.id === "mock-imported"));

  const second = await bridge.import_presets_pack();
  if (!second.data || second.data.cancelled) throw new Error("expected an import");
  assert.equal(second.data.imported, 0);
  assert.equal(second.data.updated, 1);
  assert.equal(second.data.total, 8);
});

test("mock delete_preset rejects built-in presets", async () => {
  const bridge = new MockBridge();
  const result = await bridge.delete_preset("brief");
  assert.equal(result.ok, false);
  assert.equal(result.error_code, "PRESET_BUILTIN_READONLY");
});

test("mock delete_preset rejects unknown ids", async () => {
  const bridge = new MockBridge();
  const result = await bridge.delete_preset("does-not-exist");
  assert.equal(result.ok, false);
  assert.equal(result.error_code, "PRESET_NOT_FOUND");
});

test("mock delete_preset resets the active selection when the custom preset is active", async () => {
  const bridge = new MockBridge();
  await bridge.import_presets_pack();
  await bridge.save_settings({ ai_selected_preset: "mock-imported" });
  const result = await bridge.delete_preset("mock-imported");
  assert.equal(result.ok, true);
  assert.equal(result.data?.ai_selected_preset, "exhaustive");
  assert.ok(!result.data?.presets.some((preset) => preset.id === "mock-imported"));
  const boot = await bridge.get_bootstrap();
  assert.equal(boot.data?.config.ai_selected_preset, "exhaustive");
});

test("mock delete_preset keeps an unrelated selection", async () => {
  const bridge = new MockBridge();
  await bridge.import_presets_pack();
  const result = await bridge.delete_preset("mock-imported");
  assert.equal(result.ok, true);
  assert.equal(result.data?.ai_selected_preset, "exhaustive");
});

test("mock open_user_guide normalizes the language", async () => {
  const bridge = new MockBridge();
  for (const [lang, expected, file] of [
    ["id", "id", "ID"],
    ["ID", "id", "ID"],
    ["en", "en", "EN"],
    [undefined, "en", "EN"],
    ["fr" as "en", "en", "EN"],
  ] as const) {
    const result = await bridge.open_user_guide(lang);
    assert.equal(result.ok, true);
    assert.equal(result.data?.lang, expected);
    assert.equal(result.data?.path, `UserGuide/YTTranscript-User-Guide-${file}.html`);
  }
});

test("every new backend error code is localized in EN and ID", () => {
  for (const code of NEW_ERROR_CODES) {
    const en = formatBridgeError({ error_code: code }, "en");
    const id = formatBridgeError({ error_code: code }, "id");
    assert.notEqual(en, code, `${code} missing in EN`);
    assert.notEqual(id, code, `${code} missing in ID`);
    assert.ok(en.trim().length > 0 && id.trim().length > 0, code);
    assert.notEqual(en, id, `${code} should not reuse EN copy in ID`);
  }
});

test("Rail.tsx keeps zero exact bg-accent tokens", () => {
  const source = readFileSync(new URL("../src/components/Rail.tsx", import.meta.url), "utf8");
  assert.equal(
    source.match(/(?<![\w-])bg-accent(?![\w-])/g),
    null,
    "Rail.tsx must not use the exact bg-accent token (bg-accent-soft is fine)",
  );
});
