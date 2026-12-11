import test from "node:test";
import assert from "node:assert/strict";

import {
  initialProfileSelection,
  reconcileProfileSelection,
  shouldSeedSettingsDraft,
} from "../src/views/settingsProfileSync.ts";
import type { AiProfile, Config } from "../src/lib/types.ts";

function profile(id: string, model: string, label = id): AiProfile {
  return {
    id,
    label,
    kind: "openai_compatible",
    base_url: "https://example.test/v1",
    default_model: model,
    requires_key: true,
    api_key_status: "configured",
    api_key_hint: "sk-t••••",
  };
}

const SLOT_1 = profile("profile-1", "model-1", "Slot 1");
const SLOT_2 = profile("profile-2", "model-2", "Slot 2");
const SLOT_3 = profile("profile-3", "model-3", "Slot 3");

function makeConfig(activeId: string, activeModel: string, profiles = [SLOT_1, SLOT_2, SLOT_3]): Config {
  return {
    ai_profiles: profiles,
    ai_active_profile_id: activeId,
    ai_active_model: activeModel,
    ai_saved_models: [],
    ai_recent_models: [],
  } as unknown as Config;
}

test("a config refresh while the modal is open never re-seeds the draft", () => {
  // The Live QA snap-back was caused by the open/config sync effect running
  // on every config object identity change.
  assert.equal(shouldSeedSettingsDraft(true, true), false);
  assert.equal(shouldSeedSettingsDraft(true, false), true);
  assert.equal(shouldSeedSettingsDraft(false, false), false);
});

test("initialProfileSelection seeds the editor with the active profile", () => {
  const selection = initialProfileSelection(makeConfig("profile-3", "model-3"));
  assert.equal(selection.selectedProfileId, "profile-3");
  assert.equal(selection.profileDraft?.id, "profile-3");
  assert.equal(selection.modelInput, "model-3");
});

test("reconcile does not snap slot 1 back to the saved active slot 3", () => {
  // Live QA regression: slot 3 is active, the user selects slot 1 for
  // editing, then any save/status refresh delivers the same config again.
  const config = makeConfig("profile-3", "model-3");
  const editingSlot1 = {
    selectedProfileId: "profile-1",
    profileDraft: { ...SLOT_1 },
    modelInput: "model-1",
  };

  const reconciled = reconcileProfileSelection(config, editingSlot1);

  assert.equal(reconciled.selectedProfileId, "profile-1");
  assert.equal(reconciled.profileDraft?.id, "profile-1");
  assert.equal(reconciled.modelInput, "model-1");
});

test("reconcile keeps the active profile when it is already selected", () => {
  const config = makeConfig("profile-3", "model-3");
  const reconciled = reconcileProfileSelection(config, initialProfileSelection(config));
  assert.equal(reconciled.selectedProfileId, "profile-3");
});

test("reconcile falls back to the active profile when the selected one was deleted", () => {
  const config = makeConfig("profile-2", "model-2", [SLOT_2, SLOT_3]);
  const deletedSelection = {
    selectedProfileId: "profile-1",
    profileDraft: { ...SLOT_1 },
    modelInput: "model-1",
  };

  const reconciled = reconcileProfileSelection(config, deletedSelection);

  assert.equal(reconciled.selectedProfileId, "profile-2");
  assert.equal(reconciled.profileDraft?.id, "profile-2");
  assert.equal(reconciled.modelInput, "model-2");
});

test("empty profiles produce an empty selection", () => {
  const selection = initialProfileSelection(makeConfig("profile-3", "model-3", []));
  assert.equal(selection.selectedProfileId, "");
  assert.equal(selection.profileDraft, null);
  assert.equal(selection.modelInput, "");
});
