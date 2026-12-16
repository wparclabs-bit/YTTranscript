import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

import {
  estimateContextBudget,
  formatContextWindow,
  resolveEffectiveChunkLimit,
  safeChunkCeilingChars,
} from "../src/lib/contextBudget.ts";
import { MockBridge } from "../src/lib/mockBridge.ts";

const here = dirname(fileURLToPath(import.meta.url));
const readSrc = (rel: string) => readFileSync(join(here, "..", "src", rel), "utf-8");

test("estimateContextBudget: Gemini small transcript fits in one pass (ok)", () => {
  const budget = estimateContextBudget(20_000, "gemini-2.5-flash", "gemini");
  assert.equal(budget.severity, "ok");
  assert.equal(budget.estimated_chunks, 1);
  assert.equal(budget.estimated_input_tokens, 5_000);
  assert.equal(budget.context_window_tokens, 1_048_576);
  assert.equal(budget.effective_chunk_limit, 120_000);
  assert.equal(budget.matched, true);
  assert.equal(budget.matched_id, "gemini-2.5-flash");
});

test("estimateContextBudget: Gemini long transcript chunked at 120K", () => {
  const budget = estimateContextBudget(300_000, "gemini-2.5-flash", "gemini");
  assert.equal(budget.severity, "chunked");
  assert.equal(budget.estimated_chunks, 3);
  assert.equal(budget.estimated_input_tokens, 75_000);
});

test("estimateContextBudget: Claude very long transcript is tight", () => {
  const budget = estimateContextBudget(500_000, "claude-sonnet-4", "anthropic");
  assert.equal(budget.severity, "tight");
  assert.equal(budget.effective_chunk_limit, 90_000);
  assert.equal(budget.estimated_chunks, 6);
  assert.equal(budget.context_window_tokens, 200_000);
});

test("estimateContextBudget: small Mistral model chunks early and turns tight", () => {
  const chunked = estimateContextBudget(40_000, "mistral", "openai_compatible");
  assert.equal(chunked.severity, "chunked");
  assert.equal(chunked.effective_chunk_limit, 30_000);
  assert.equal(chunked.estimated_chunks, 2);

  const tight = estimateContextBudget(200_000, "mistral", "openai_compatible");
  assert.equal(tight.severity, "tight");
  assert.equal(tight.estimated_chunks, 7);
  assert.ok(tight.estimated_input_tokens > tight.context_window_tokens);
});

test("estimateContextBudget: local Llama prefix match uses catalog entry", () => {
  const budget = estimateContextBudget(100_000, "llama3.1:8b", "openai_compatible");
  assert.equal(budget.matched_id, "llama");
  assert.equal(budget.effective_chunk_limit, 60_000);
  assert.equal(budget.severity, "chunked");
  assert.equal(budget.estimated_chunks, 2);
});

test("estimateContextBudget: unknown custom model falls back to defaults", () => {
  const ok = estimateContextBudget(10_000, "my-custom-model-9000");
  assert.equal(ok.matched, false);
  assert.equal(ok.matched_id, null);
  assert.equal(ok.context_window_tokens, 128_000);
  assert.equal(ok.effective_chunk_limit, 30_000);
  assert.equal(ok.severity, "ok");

  const tight = estimateContextBudget(700_000, "my-custom-model-9000");
  assert.equal(tight.severity, "tight");
  assert.equal(tight.estimated_chunks, 24);
});

test("estimateContextBudget: explicit effective limit (preset override) respected", () => {
  const budget = estimateContextBudget(100_000, "gemini-2.5-flash", "gemini", 8_000);
  assert.equal(budget.effective_chunk_limit, 8_000);
  assert.equal(budget.estimated_chunks, 13);
  assert.equal(budget.severity, "tight");
});

test("resolveEffectiveChunkLimit mirrors backend precedence", () => {
  assert.equal(resolveEffectiveChunkLimit("gemini-2.5-flash", "gemini", 30_000), 120_000);
  assert.equal(resolveEffectiveChunkLimit("mistral", "openai_compatible", 120_000), 67_728);
  assert.equal(
    resolveEffectiveChunkLimit("gemini-2.5-flash", "gemini", 30_000, 20_000),
    20_000,
  );
  assert.equal(resolveEffectiveChunkLimit("my-custom-model-9000", undefined, 45_000), 45_000);
  assert.equal(safeChunkCeilingChars(32_768, 8_192), 67_728);
});

test("formatContextWindow labels", () => {
  assert.equal(formatContextWindow(128_000), "128K");
  assert.equal(formatContextWindow(1_048_576), "1M");
  assert.equal(formatContextWindow(32_768), "33K");
  assert.equal(formatContextWindow(0), "");
});

test("MockBridge update_saved_model_preset persists clamped overrides", async () => {
  const bridge = new MockBridge();
  const boot = await bridge.get_bootstrap();
  assert.equal(boot.ok, true);
  const profileId = boot.data?.config.ai_profiles[0]?.id ?? "";
  const pinned = await bridge.toggle_saved_model(profileId, "gpt-5");
  assert.equal(pinned.ok, true);
  assert.equal(pinned.data?.saved, true);

  const updated = await bridge.update_saved_model_preset(`${profileId}::gpt-5`, {
    chunk_char_limit: 999_999,
    max_tokens: 2_048,
    temperature: 0.7,
    prompt_preset_id: "study",
  });
  assert.equal(updated.ok, true);
  assert.equal(updated.data?.saved_model?.chunk_char_limit, 120_000);
  assert.equal(updated.data?.saved_model?.max_tokens, 2_048);
  assert.equal(updated.data?.saved_model?.temperature, 0.7);
  assert.equal(updated.data?.saved_model?.prompt_preset_id, "study");

  const cleared = await bridge.update_saved_model_preset(`${profileId}::gpt-5`, {
    temperature: null,
  });
  assert.equal(cleared.ok, true);
  assert.equal(cleared.data?.saved_model?.temperature, undefined);

  const bootAfter = await bridge.get_bootstrap();
  const saved = bootAfter.data?.config.ai_saved_models.find(
    (item) => item.model === "gpt-5",
  );
  assert.equal(saved?.prompt_preset_id, "study");
  assert.equal(saved?.temperature, undefined);

  const missing = await bridge.update_saved_model_preset("ghost::nope", { temperature: 1 });
  assert.equal(missing.ok, false);
  assert.equal(missing.error_code, "NOT_FOUND");
});

test("M2.3 UI surfaces are wired (source pins)", () => {
  const switcher = readSrc("components/AiModelSwitcher.tsx");
  assert.match(switcher, /formatContextWindow/);
  assert.match(switcher, /aiSwitcher\.customTuning/);
  assert.match(switcher, /onPromptPresetSelected/);
  const manual = readSrc("views/ManualSummarize.tsx");
  assert.match(manual, /estimateContextBudget/);
  assert.match(manual, /manual\.contextChunked/);
  assert.match(manual, /manual\.contextTight/);
  const provider = readSrc("views/settings/AiProviderSection.tsx");
  assert.match(provider, /update_saved_model_preset/);
  assert.match(provider, /settingsAi\.presetOverrideSave/);
  assert.match(provider, /settingsAi\.presetOverridePrompt/);
  const settings = readSrc("views/SettingsModal.tsx");
  assert.match(settings, /<AiProviderSection[\s\S]*?presets=\{presets\}/);
});
