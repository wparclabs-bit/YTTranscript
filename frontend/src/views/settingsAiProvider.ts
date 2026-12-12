import type { AiConnectionPayload, AiProfile, Config } from "../lib/types";

export type AiProfileSavePayload = Partial<AiProfile> & {
  transient_api_key?: string;
};

const CONFIGURED_PLACEHOLDER = "Key saved — paste a new key to replace";
const LOCKED_PLACEHOLDER = "Key locked to another PC — paste it again";
const EMPTY_PLACEHOLDER = "Paste API key…";

/** A staged key is only persisted for a profile that actually needs one. */
export function shouldPersistStagedKey(profile: AiProfile | null, keyInput: string): boolean {
  return Boolean(profile?.requires_key && keyInput.trim());
}

/** Clear is only meaningful for a required key that currently exists. */
export function canClearProfileKey(profile: AiProfile | null): boolean {
  return Boolean(
    profile?.requires_key &&
      (profile.api_key_status === "configured" || profile.api_key_status === "locked_other_pc"),
  );
}

/** Write-only field copy: never derive this from a saved key. */
export function keyPlaceholder(profile: AiProfile | null): string {
  if (profile?.api_key_status === "configured") return CONFIGURED_PLACEHOLDER;
  if (profile?.api_key_status === "locked_other_pc") return LOCKED_PLACEHOLDER;
  return EMPTY_PLACEHOLDER;
}

/** The single visible model ID becomes the profile's persisted default model. */
export function unifiedProfileModel(profile: AiProfile, modelInput: string): AiProfile {
  return { ...profile, default_model: modelInput.trim() };
}

/**
 * One save payload for profile + unified model + staged key. The backend
 * `upsert_ai_profile` already accepts `transient_api_key` and writes it to the
 * DPAPI vault; this keeps profile and key atomic from the UI's perspective.
 */
export function profileSavePayload(
  profile: AiProfile,
  modelInput: string,
  keyInput: string,
): AiProfileSavePayload {
  const payload: AiProfileSavePayload = unifiedProfileModel(profile, modelInput);
  if (shouldPersistStagedKey(profile, keyInput)) {
    payload.transient_api_key = keyInput.trim();
  }
  return payload;
}

/**
 * Fetch Models must use the currently edited draft protocol/URL/model, not the
 * last saved profile. A staged key is passed transiently for the same reason;
 * it is persisted separately before the fetch when the profile requires one.
 */
export function fetchModelsPayload(
  profile: AiProfile,
  modelInput: string,
  keyInput: string,
): AiConnectionPayload {
  return {
    profile_id: profile.id,
    kind: profile.kind,
    base_url: profile.base_url,
    model: modelInput.trim() || undefined,
    transient_api_key: shouldPersistStagedKey(profile, keyInput) ? keyInput.trim() : undefined,
  };
}

/**
 * Merge one edited profile into a config draft. If it is the active profile,
 * the unified model also becomes `ai_active_model`; other profiles leave the
 * active selection untouched.
 */
export function mergeProfileIntoConfig(
  config: Config,
  profile: AiProfile,
  modelInput: string,
): Config {
  const saved = unifiedProfileModel(profile, modelInput);
  const profiles = config.ai_profiles ?? [];
  const nextProfiles = profiles.some((candidate) => candidate.id === saved.id)
    ? profiles.map((candidate) => (candidate.id === saved.id ? saved : candidate))
    : [...profiles, saved];
  const isActive = config.ai_active_profile_id === saved.id;
  return {
    ...config,
    ai_profiles: nextProfiles,
    ai_active_model: isActive ? saved.default_model : config.ai_active_model,
    ai_model: isActive ? saved.default_model : config.ai_model,
  };
}

/**
 * Apply an AI-only backend snapshot without replacing unrelated unsaved
 * settings (cooldown, STT, exports, …). Used after key/profile/fetch actions.
 */
export function mergeAiSnapshot(draft: Config, next: Config): Config {
  return {
    ...draft,
    ai_profiles: next.ai_profiles,
    ai_active_profile_id: next.ai_active_profile_id,
    ai_active_model: next.ai_active_model,
    ai_saved_models: next.ai_saved_models,
    ai_recent_models: next.ai_recent_models,
    ai_api_base_url: next.ai_api_base_url,
    ai_model: next.ai_model,
  };
}
