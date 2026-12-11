import type { AiProfile, Config } from "../lib/types";

/**
 * AI Provider editor state derived from a config snapshot.
 *
 * The Settings modal keeps an independent "selected profile" (the profile
 * currently being edited) and the persisted "active profile" (the profile
 * used for jobs). They are allowed to differ: selecting another profile
 * must never silently switch the active provider.
 */
export type AiProfileSelection = {
  selectedProfileId: string;
  profileDraft: AiProfile | null;
  modelInput: string;
};

/**
 * Seed the editor when the modal opens: the active profile is selected.
 */
export function initialProfileSelection(config: Config): AiProfileSelection {
  const profiles = config.ai_profiles ?? [];
  const activeId = config.ai_active_profile_id ?? profiles[0]?.id ?? "";
  const active = profiles.find((profile) => profile.id === activeId) ?? profiles[0] ?? null;
  return {
    selectedProfileId: active?.id ?? "",
    profileDraft: active ? { ...active } : null,
    modelInput: active ? config.ai_active_model || active.default_model || "" : "",
  };
}

/**
 * True only on the closed -> open transition.
 *
 * While the modal is already open, a config refresh (save response, key save,
 * background `get_bootstrap()` poll) must leave the local draft and the
 * profile selection untouched.
 */
export function shouldSeedSettingsDraft(open: boolean, wasOpen: boolean): boolean {
  return open && !wasOpen;
}

/**
 * Reconcile a config refresh while the modal is already open.
 *
 * A refresh (save response, key save, background bootstrap poll) used to
 * re-seed the editor from `ai_active_profile_id`, yanking the user from the
 * profile they were editing back to the previously saved active profile
 * (Live QA: 3 -> 1 snapped back to 3).
 */
export function reconcileProfileSelection(
  config: Config,
  current: AiProfileSelection,
): AiProfileSelection {
  const profiles = config.ai_profiles ?? [];
  const selectedStillExists =
    Boolean(current.selectedProfileId) &&
    profiles.some((profile) => profile.id === current.selectedProfileId);
  if (selectedStillExists) {
    // Keep the user's selection and any in-progress profile edits.
    return current;
  }
  // The selected profile was deleted or replaced: fall back to the active one.
  return initialProfileSelection(config);
}
