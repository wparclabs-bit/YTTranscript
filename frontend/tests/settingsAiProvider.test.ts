import test from "node:test";
import assert from "node:assert/strict";

import {
  canClearProfileKey,
  fetchModelsPayload,
  keyPlaceholder,
  mergeAiSnapshot,
  mergeProfileIntoConfig,
  profileSavePayload,
  shouldPersistStagedKey,
} from "../src/views/settingsAiProvider.ts";
import type { AiProfile, Config } from "../src/lib/types.ts";

function profile(overrides: Partial<AiProfile> = {}): AiProfile {
  return {
    id: "profile-1",
    label: "OpenAI Work",
    kind: "openai_compatible",
    base_url: "https://api.openai.com/v1",
    default_model: "gpt-4o-mini",
    requires_key: true,
    api_key_status: "missing",
    api_key_hint: "",
    ...overrides,
  };
}

function makeConfig(overrides: Partial<Config> = {}): Config {
  return {
    cooldown_min_sec: 45,
    cooldown_max_sec: 75,
    ai_profiles: [profile()],
    ai_active_profile_id: "profile-1",
    ai_active_model: "gpt-4o-mini",
    ai_saved_models: [],
    ai_recent_models: [],
    ai_api_base_url: "https://api.openai.com/v1",
    ai_model: "gpt-4o-mini",
    ai_selected_preset: "exhaustive",
    stt_provider: "gemini",
    ...overrides,
  } as unknown as Config;
}

test("staged keys are persisted only for key-requiring profiles with input", () => {
  assert.equal(shouldPersistStagedKey(profile(), " sk-test "), true);
  assert.equal(shouldPersistStagedKey(profile({ requires_key: false }), " sk-test "), false);
  assert.equal(shouldPersistStagedKey(profile(), "   "), false);
  assert.equal(shouldPersistStagedKey(null, " sk-test "), false);
});

test("key placeholder reflects configured and locked states", () => {
  assert.equal(
    keyPlaceholder(profile({ api_key_status: "configured" })),
    "Key saved — paste a new key to replace",
  );
  assert.equal(
    keyPlaceholder(profile({ api_key_status: "locked_other_pc" })),
    "Key locked to another PC — paste it again",
  );
  assert.equal(keyPlaceholder(profile({ api_key_status: "missing" })), "Paste API key…");
});

test("staged keys are ignored for profiles that do not require one", () => {
  const local = profile({ requires_key: false, api_key_status: "missing" });
  const save = profileSavePayload(local, "gpt-4.1", " sk-local ");
  assert.equal("transient_api_key" in save, false);
  const fetch = fetchModelsPayload(local, "gpt-4.1", " sk-local ");
  assert.equal(fetch.transient_api_key, undefined);
});

test("canClearProfileKey only allows clearable key states", () => {
  assert.equal(canClearProfileKey(null), false);
  assert.equal(
    canClearProfileKey(profile({ requires_key: false, api_key_status: "configured" })),
    false,
  );
  assert.equal(canClearProfileKey(profile({ api_key_status: "missing" })), false);
  assert.equal(canClearProfileKey(profile({ api_key_status: "configured" })), true);
  assert.equal(canClearProfileKey(profile({ api_key_status: "locked_other_pc" })), true);
});

test("profile save payload unifies the model and carries the staged key", () => {
  const payload = profileSavePayload(profile(), "  gpt-4.1  ", " sk-live ");
  assert.equal(payload.default_model, "gpt-4.1");
  assert.equal(payload.transient_api_key, "sk-live");
  assert.equal(payload.id, "profile-1");

  const withoutKey = profileSavePayload(profile(), "gpt-4.1", "   ");
  assert.equal("transient_api_key" in withoutKey, false);
});

test("fetch payload uses the edited draft URL/protocol, not stale saved values", () => {
  const edited = profile({ kind: "gemini", base_url: "https://draft.example/v1beta" });
  const payload = fetchModelsPayload(edited, "gemini-3.8-flash", " key-123 ");
  assert.equal(payload.profile_id, "profile-1");
  assert.equal(payload.kind, "gemini");
  assert.equal(payload.base_url, "https://draft.example/v1beta");
  assert.equal(payload.model, "gemini-3.8-flash");
  assert.equal(payload.transient_api_key, "key-123");
});

test("merging a saved profile keeps the active model in sync only for the active profile", () => {
  const activeConfig = makeConfig();
  const active = mergeProfileIntoConfig(activeConfig, profile(), "gpt-4.1");
  assert.equal(active.ai_profiles[0].default_model, "gpt-4.1");
  assert.equal(active.ai_active_model, "gpt-4.1");
  assert.equal(active.ai_model, "gpt-4.1");

  const other = profile({ id: "profile-2", label: "Other" });
  const passiveConfig = makeConfig({
    ai_profiles: [profile(), other],
    ai_active_profile_id: "profile-2",
    ai_active_model: "model-2",
  });
  const passive = mergeProfileIntoConfig(passiveConfig, profile(), "gpt-4.1");
  assert.equal(passive.ai_profiles[0].default_model, "gpt-4.1");
  assert.equal(passive.ai_active_model, "model-2");
});

test("AI snapshot merge preserves unrelated unsaved edits", () => {
  const draft = makeConfig({ cooldown_min_sec: 12, stt_provider: "deepgram" });
  const fresh = makeConfig({
    ai_profiles: [profile({ api_key_status: "configured", api_key_hint: "sk-l••••" })],
    ai_active_profile_id: "profile-1",
    ai_active_model: "gpt-4.1",
    ai_recent_models: [{ profile_id: "profile-1", model: "gpt-4.1", last_used_at: "now" }],
  });

  const merged = mergeAiSnapshot(draft, fresh);

  assert.equal(merged.cooldown_min_sec, 12);
  assert.equal(merged.stt_provider, "deepgram");
  assert.equal(merged.ai_profiles[0].api_key_status, "configured");
  assert.equal(merged.ai_active_model, "gpt-4.1");
  assert.equal(merged.ai_recent_models?.length, 1);
});
