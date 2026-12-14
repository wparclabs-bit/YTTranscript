/**
 * v1.12.0 Wave 1 i18n core tests (node:test).
 *
 * Pure dictionary/helper tests for `src/lib/i18n.ts`: EN/ID key parity,
 * empty-value and placeholder parity, `normalizeUiLanguage`, `t`,
 * `formatStageLabel`, and `formatBridgeError`.
 */
import test from "node:test";
import assert from "node:assert/strict";

import {
  DICTIONARIES,
  formatAiKeyPlaceholder,
  formatBridgeError,
  formatStageLabel,
  formatSttProviderSubtitle,
  formatWhisperModelBlurb,
  formatWhisperReadinessLabel,
  formatWhisperVariantBlurb,
  formatWhisperVariantWarning,
  localizeWhisperMissingReason,
  normalizeUiLanguage,
  t,
} from "../src/lib/i18n.ts";

function flatten(value, prefix = "", out = new Map()) {
  if (value && typeof value === "object") {
    for (const [key, child] of Object.entries(value)) {
      flatten(child, prefix ? `${prefix}.${key}` : key, out);
    }
  } else {
    out.set(prefix, value);
  }
  return out;
}

function placeholders(text) {
  return [...String(text).matchAll(/\{\{\s*([A-Za-z0-9_]+)\s*\}\}/g)]
    .map((match) => match[1])
    .sort();
}

const ALL_STAGES = [
  "resolving",
  "downloading",
  "extracting_audio",
  "transcribing",
  "saving_transcript",
  "parsing",
  "summarizing",
  "exporting_pdf",
  "exporting_html",
  "exporting_bundle",
  "exporting_obsidian",
  "exporting_notion",
  "syncing_watchlist",
  "installing_ffmpeg",
  "installing_whisper",
  "downloading_whisper_model",
  "cooldown",
  "preparing",
  "analyzing_source",
  "synthesizing",
  "finalizing",
  "done",
  "cancelled",
  "error",
];

test("dictionaries EN and ID have recursive 1:1 key parity", () => {
  const en = flatten(DICTIONARIES.en);
  const id = flatten(DICTIONARIES.id);
  assert.deepEqual([...id.keys()].sort(), [...en.keys()].sort());
  assert.ok(en.size > 80, `expected a filled Wave 1 dictionary, got ${en.size} keys`);
});

test("dictionaries contain no empty strings in EN or ID", () => {
  for (const lang of ["en", "id"]) {
    for (const [key, value] of flatten(DICTIONARIES[lang])) {
      assert.equal(typeof value, "string", `${lang}.${key} must be a string`);
      assert.ok(value.trim().length > 0, `${lang}.${key} must not be empty`);
    }
  }
});

test("placeholder interpolation parity between EN and ID for every key", () => {
  const en = flatten(DICTIONARIES.en);
  const id = flatten(DICTIONARIES.id);
  for (const [key, enValue] of en) {
    assert.deepEqual(
      placeholders(id.get(key)),
      placeholders(enValue),
      `placeholder mismatch at ${key}`,
    );
  }
});

test("normalizeUiLanguage trims, lowercases and falls back safely to en", () => {
  assert.equal(normalizeUiLanguage("en"), "en");
  assert.equal(normalizeUiLanguage("EN"), "en");
  assert.equal(normalizeUiLanguage("id"), "id");
  assert.equal(normalizeUiLanguage(" ID "), "id");
  assert.equal(normalizeUiLanguage("Id"), "id");
  for (const raw of ["fr", "", "  ", "english", null, undefined, 42, true, ["id"]]) {
    assert.equal(normalizeUiLanguage(raw), "en", String(raw));
  }
});

test("t resolves dot keys, interpolates {{vars}} and defaults to EN", () => {
  assert.equal(t("app.metaSummaryCount", "en", { count: 3 }), "Meta-Summary (3)");
  assert.equal(t("app.metaSummaryCount", "id", { count: 3 }), "Ringkasan Meta (3)");
  assert.equal(t("app.metaSummaryCount", undefined, { count: 2 }), "Meta-Summary (2)");
  assert.equal(t("common.cancel", "id"), "Batal");
  assert.equal(t("meta.selectedCount", "en", { count: 2, max: 10 }), "2 / 10 selected");
  assert.equal(t("meta.selectedCount", "id", { count: 2, max: 10 }), "2 / 10 dipilih");
  // Missing variables keep the placeholder instead of printing "undefined".
  assert.equal(t("app.metaSummaryCount", "en", {}), "Meta-Summary ({{count}})");
  // Unknown keys fall back to the key itself rather than throwing.
  assert.equal(t("no.such.key", "en"), "no.such.key");
});

test("formatStageLabel covers every backend stage in EN and ID", () => {
  for (const stage of ALL_STAGES) {
    assert.ok(formatStageLabel(stage, "en").length > 0, `EN missing ${stage}`);
    assert.ok(formatStageLabel(stage, "id").length > 0, `ID missing ${stage}`);
    assert.notEqual(formatStageLabel(stage, "id"), formatStageLabel(stage, "en"), stage);
  }
  assert.equal(formatStageLabel("analyzing_source", "en"), "Analyzing source");
  assert.equal(formatStageLabel("cooldown", "id"), "Jeda anti-429");
  // Unknown stage labels pass through untouched (backend stage_label parity).
  assert.equal(formatStageLabel("custom_stage", "id"), "custom_stage");
});

test("localizeWhisperMissingReason maps the canonical EN reasons, passes others through", () => {
  assert.equal(
    localizeWhisperMissingReason("Install whisper.cpp runtime first", "en"),
    "Install whisper.cpp runtime first",
  );
  assert.equal(
    localizeWhisperMissingReason("Install whisper.cpp runtime first", "id"),
    "Pasang runtime whisper.cpp dulu",
  );
  assert.equal(
    localizeWhisperMissingReason("Download selected model (small)", "id"),
    "Unduh model terpilih (small)",
  );
  assert.equal(
    localizeWhisperMissingReason("Install FFmpeg sidecar", "id"),
    "Pasang sidecar FFmpeg",
  );
  assert.equal(localizeWhisperMissingReason("Something else entirely", "id"), "Something else entirely");
  assert.equal(localizeWhisperMissingReason(null, "id"), null);
});

test("formatBridgeError prefers the localized error_code, then error, then fallback", () => {
  const busyEn = formatBridgeError(
    { error_code: "BUSY", error: "Another job is active (download)" },
    "en",
    "Fallback",
  );
  assert.notEqual(busyEn, "Another job is active (download)");
  assert.ok(busyEn.length > 0);
  const busyId = formatBridgeError({ error_code: "BUSY", error: "Another job is active" }, "id");
  assert.notEqual(busyId, busyEn);
  assert.equal(
    formatBridgeError({ error_code: "SOMETHING_UNKNOWN", error: "Backend said no" }, "id"),
    "Backend said no",
  );
  assert.equal(formatBridgeError({}, "id", "Fallback lokal"), "Fallback lokal");
  assert.equal(formatBridgeError(null, "en", "Local fallback"), "Local fallback");
  assert.ok(formatBridgeError({ error_code: "META_TOO_FEW_SOURCES" }, "id").includes("2"));
  assert.ok(formatBridgeError({ error_code: "INVALID_INPUT" }, "en").length > 0);
  const writeFailedEn = formatBridgeError({ error_code: "WRITE_FAILED", error: "disk full" }, "en");
  const writeFailedId = formatBridgeError({ error_code: "WRITE_FAILED", error: "disk full" }, "id");
  assert.ok(writeFailedEn.includes("save the language"), writeFailedEn);
  assert.ok(writeFailedId.includes("menyimpan pengaturan bahasa"), writeFailedId);
  assert.notEqual(writeFailedEn, writeFailedId);
  assert.ok(formatBridgeError({}, "id").length > 0, "generic localized fallback");
});

test("Wave 2B Settings strings exist in EN and ID with distinct ID copy", () => {
  for (const key of [
    "settingsModal.title",
    "settingsModal.saveSettings",
    "settingsModal.unsaved",
    "settingsAi.title",
    "settingsAi.statusMissing",
    "settingsAi.saveAndSetActive",
    "settingsStt.title",
    "settingsStt.diarize",
    "settingsPresets.title",
    "settingsPresets.fileTag",
    "settingsExports.title",
    "settingsExports.parentIdPlaceholder",
  ]) {
    const en = t(key, "en");
    const id = t(key, "id");
    assert.notEqual(en, key, `${key} missing in EN`);
    assert.notEqual(id, key, `${key} missing in ID`);
    assert.ok(en.trim().length > 0 && id.trim().length > 0, key);
  }
  assert.equal(t("settingsModal.title", "en"), "Settings");
  assert.equal(t("settingsModal.title", "id"), "Pengaturan");
});

test("Wave 2 token usage + Meta-Summary discoverability strings exist in EN and ID", () => {
  for (const key of [
    "usage.pillAria",
    "usage.tooltipTitle",
    "usage.input",
    "usage.output",
    "usage.total",
    "usage.calls",
    "usage.model",
    "usage.provider",
    "usage.partialNote",
    "rail.metaSelectAria",
    "rail.metaSelectNeedsTwo",
    "meta.synthesizeHint",
  ]) {
    const en = t(key, "en");
    const id = t(key, "id");
    assert.notEqual(en, key, `${key} missing in EN`);
    assert.notEqual(id, key, `${key} missing in ID`);
    assert.ok(en.trim().length > 0 && id.trim().length > 0, key);
  }
  assert.equal(t("usage.calls", "en"), "AI calls");
  assert.equal(t("usage.calls", "id"), "Panggilan AI");
  assert.equal(t("meta.synthesizeHint", "en"), "Select at least 2 items");
  assert.equal(t("meta.synthesizeHint", "id"), "Pilih minimal 2 item");
  assert.ok(t("usage.pillAria", "id", { tokens: "1,420" }).includes("1,420"));
});

test("formatAiKeyPlaceholder maps vault status at the presentation layer", () => {
  assert.equal(formatAiKeyPlaceholder("configured", "en"), "Key saved - paste a new key to replace");
  assert.equal(formatAiKeyPlaceholder("locked_other_pc", "en"), "Key locked to another PC - paste it again");
  assert.equal(formatAiKeyPlaceholder("missing", "en"), "Paste API key.");
  assert.equal(formatAiKeyPlaceholder(null, "en"), "Paste API key.");
  const idConfigured = formatAiKeyPlaceholder("configured", "id");
  const idLocked = formatAiKeyPlaceholder("locked_other_pc", "id");
  const idEmpty = formatAiKeyPlaceholder("missing", "id");
  assert.ok(idConfigured.length > 0 && idConfigured !== "Key saved - paste a new key to replace");
  assert.ok(idLocked.length > 0 && idLocked !== "Key locked to another PC - paste it again");
  assert.ok(idEmpty.length > 0 && idEmpty !== "Paste API key.");
});

test("Whisper presentation helpers keep EN catalog copy and localize ID", () => {
  // EN must stay byte-identical to the settingsWhisperLocal catalog contract.
  assert.equal(
    formatWhisperVariantBlurb("blas", "en"),
    "Recommended CPU runtime — fast matrix math, no GPU needed.",
  );
  assert.equal(formatWhisperVariantBlurb("cuda12", "en"), "GPU-accelerated; requires an NVIDIA driver with CUDA 12.4+.");
  assert.equal(
    formatWhisperVariantWarning("cuda12", "en"),
    "Large download (~702 MB). Only install with a CUDA 12.4+ NVIDIA driver.",
  );
  assert.equal(formatWhisperVariantWarning("blas", "en"), null);
  assert.equal(formatWhisperVariantWarning("cpu", "id"), null);
  assert.equal(
    formatWhisperModelBlurb("small", "en"),
    "Balanced speed and accuracy — recommended default.",
  );
  assert.equal(formatWhisperModelBlurb("no-such-model", "en"), null);
  assert.equal(formatWhisperReadinessLabel("binary", "en"), "Runtime");
  assert.equal(formatWhisperReadinessLabel("ffmpeg", "en"), "FFmpeg");
  assert.ok(formatWhisperVariantBlurb("blas", "id") !== formatWhisperVariantBlurb("blas", "en"));
  assert.ok(formatWhisperModelBlurb("small", "id") !== formatWhisperModelBlurb("small", "en"));
  assert.ok(formatWhisperReadinessLabel("model", "id").length > 0);
});

test("formatSttProviderSubtitle localizes helper copy, keeps brands in presentation", () => {
  assert.ok(formatSttProviderSubtitle("gemini", "en").includes("Files API"));
  assert.ok(formatSttProviderSubtitle("whisper_local", "en").includes("no API key"));
  assert.ok(formatSttProviderSubtitle("gemini", "id") !== formatSttProviderSubtitle("gemini", "en"));
  assert.equal(formatSttProviderSubtitle("unknown-provider", "en"), null);
});
