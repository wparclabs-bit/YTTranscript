import { useEffect, useMemo, useState, type Dispatch, type MutableRefObject, type SetStateAction } from "react";
import {
  Bot,
  CheckCircle2,
  Cpu,
  Database,
  Download,
  KeyRound,
  MessageSquareText,
  Mic,
  Moon,
  Pin,
  Plus,
  RefreshCw,
  Share2,
  Sun,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import { getBridge } from "../../lib/bridge";
import { PROVIDER_TEMPLATES } from "../../lib/sharedCatalog";
import { canShowHtmlExport, canShowPdfExport, modelDiscoveryNotice } from "../../lib/capabilities";
import type { AiProfile, AiProviderKind, AiSavedModel, Config, PlatformCapabilities, Preset } from "../../lib/types";
import { Badge, Button, IconButton, Select, Toggle, inputClass } from "../../components/ui";
import { useI18n } from "../../lib/I18nContext";
import { formatAiKeyPlaceholder } from "../../lib/i18n";
import {
  canClearProfileKey,
  fetchModelsPayload,
  mergeAiSnapshot,
  mergeProfileIntoConfig,
  profileSavePayload,
  shouldPersistStagedKey,
} from "../settingsAiProvider";
import { initialProfileSelection, reconcileProfileSelection } from "../settingsProfileSync";

// M1.3: quick-add templates come from shared/providers.json via
// sharedCatalog (single source of truth, ADR 0014 §4) — no local copy.

function keyStatusBadge(
  profile: AiProfile,
  t: (key: string, vars?: Record<string, string | number | null | undefined>) => string,
) {
  if (!profile.requires_key) return <Badge>{t("settingsAi.statusLocalNoKey")}</Badge>;
  if (profile.api_key_status === "configured") {
    return (
      <Badge tone="success">
        {t("settingsAi.statusConfigured")}
        {profile.api_key_hint ? ` · ${profile.api_key_hint}` : ""}
      </Badge>
    );
  }
  if (profile.api_key_status === "locked_other_pc") {
    return <Badge tone="danger">{t("settingsAi.statusLocked")}</Badge>;
  }
  if (profile.api_key_status === "corrupt") {
    return <Badge tone="danger">{t("settingsAi.statusCorrupt")}</Badge>;
  }
  return <Badge tone="warning">{t("settingsAi.statusMissing")}</Badge>;
}

const NUMBER_KEYS = [
  "cooldown_min_sec",
  "cooldown_max_sec",
  "paragraph_pause_sec",
  "ai_chunk_char_limit",
  "max_batch_size",
] as const;

export type AiFlush = (working: Config) => Promise<Config | null>;

type AiSavedPresetEdit = {
  chunk: string;
  maxTokens: string;
  temperature: string;
  promptPresetId: string;
};

type AiProviderSectionProps = {
  capabilities?: PlatformCapabilities;
  presets?: Preset[];
  config: Config;
  draft: Config;
  setDraft: Dispatch<SetStateAction<Config>>;
  onSaved: (config: Config) => void;
  onToast: (message: string) => void;
  flushRef: MutableRefObject<AiFlush | null>;
  onDirtyChange: (dirty: boolean) => void;
};

export function AiProviderSection({
  capabilities: capabilitiesProp,
  presets = [],
  config,
  draft,
  setDraft,
  onSaved,
  onToast,
  flushRef,
  onDirtyChange,
}: AiProviderSectionProps) {
  const bridge = getBridge();
  const { t, formatError, lang } = useI18n();
  const [seeded] = useState(() => initialProfileSelection(config));
  const [selectedProfileId, setSelectedProfileId] = useState<string>(seeded.selectedProfileId);
  const [profileDraft, setProfileDraft] = useState<AiProfile | null>(seeded.profileDraft);
  const [modelInput, setModelInput] = useState<string>(seeded.modelInput);
  const [keyInput, setKeyInput] = useState("");
  const [keyClearConfirm, setKeyClearConfirm] = useState(false);
  const [vaultResetConfirm, setVaultResetConfirm] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState(false);
  const [newProfileOpen, setNewProfileOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [connection, setConnection] = useState<string | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [modelFeedback, setModelFeedback] = useState<{ ok: boolean; message: string; soft?: boolean } | null>(null);
  const [expandedSavedId, setExpandedSavedId] = useState<string | null>(null);
  const [presetEdits, setPresetEdits] = useState<Record<string, AiSavedPresetEdit>>({});

  const profiles = draft.ai_profiles ?? [];
  const selectedProfile =
    profiles.find((profile) => profile.id === selectedProfileId) ?? profiles[0] ?? null;

  const savedRecentRows = (() => {
    const rows: Array<{
      profile_id: string;
      model: string;
      label: string;
      pinned: boolean;
      recent: boolean;
      savedId?: string;
    }> = [];
    const labelFor = (profileId: string, model: string) =>
      `${profiles.find((profile) => profile.id === profileId)?.label ?? profileId} · ${model}`;
    for (const saved of draft.ai_saved_models ?? []) {
      rows.push({ profile_id: saved.profile_id, model: saved.model, label: saved.label || labelFor(saved.profile_id, saved.model), pinned: true, recent: false, savedId: saved.id });
    }
    for (const recent of draft.ai_recent_models ?? []) {
      const existing = rows.find((row) => row.profile_id === recent.profile_id && row.model === recent.model);
      if (existing) {
        existing.recent = true;
      } else {
        rows.push({ profile_id: recent.profile_id, model: recent.model, label: labelFor(recent.profile_id, recent.model), pinned: false, recent: true });
      }
    }
    return rows;
  })();

  const isPinned = (profileId: string, model: string) =>
    (draft.ai_saved_models ?? []).some((saved) => saved.profile_id === profileId && saved.model === model);

  const setNumber = (key: (typeof NUMBER_KEYS)[number], value: string) => {
    const parsed = key === "paragraph_pause_sec" ? Number.parseFloat(value) : Number.parseInt(value, 10);
    setDraft((current) => ({ ...current, [key]: Number.isFinite(parsed) ? parsed : 0 }));
  };

  const applyAiConfig = (next: Config) => {
    onSaved(next);
    setDraft((current) => mergeAiSnapshot(current, next));
    const reconciled = reconcileProfileSelection(next, {
      selectedProfileId,
      profileDraft,
      modelInput,
    });
    if (reconciled.selectedProfileId !== selectedProfileId) {
      setSelectedProfileId(reconciled.selectedProfileId);
      setProfileDraft(reconciled.profileDraft);
      setModelInput(reconciled.modelInput);
    }
  };

  const selectProfile = (profileId: string) => {
    const profile = profiles.find((candidate) => candidate.id === profileId);
    if (!profile) return;
    setSelectedProfileId(profile.id);
    setProfileDraft({ ...profile });
    setModelInput(
      profile.id === draft.ai_active_profile_id
        ? draft.ai_active_model || profile.default_model
        : profile.default_model,
    );
    setKeyInput("");
    setKeyClearConfirm(false);
    setDeleteConfirm(false);
    setConnection(null);
    setModels([]);
    setModelFeedback(null);
    setNewProfileOpen(false);
  };

  const connectionPayload = () =>
    profileDraft
      ? fetchModelsPayload(profileDraft, modelInput, keyInput)
      : { model: modelInput || undefined, transient_api_key: keyInput.trim() || undefined };

  const testConnection = async () => {
    setBusy("test");
    setConnection(t("settingsAi.testingConnection"));
    const result = await bridge.test_ai_connection(connectionPayload());
    setBusy(null);
    if (result.ok && result.data) {
      setConnection(`${result.data.ok ? "✓" : "×"} ${result.data.message}`);
      if (result.data.ok) {
        // Refresh so the just-recorded Recent Model appears in the list.
        const boot = await bridge.get_bootstrap();
        if (boot.ok && boot.data) applyAiConfig(boot.data.config);
      }
    } else {
      setConnection(`× ${formatError(result, t("settingsAi.connectionTestFailed"))}`);
    }
  };

  const fetchModels = async () => {
    if (!profileDraft) return;
    setBusy("models");
    setModelFeedback(null);
    // Snapshot the edited draft + staged key before clearing the input.
    const payload = fetchModelsPayload(profileDraft, modelInput, keyInput);
    if (selectedProfile && shouldPersistStagedKey(profileDraft, keyInput)) {
      const keyResult = await bridge.set_profile_api_key(selectedProfile.id, keyInput);
      if (!keyResult.ok || !keyResult.data) {
        setBusy(null);
        const message = formatError(keyResult, t("settingsAi.couldNotSaveKeyBeforeFetch"));
        setModelFeedback({ ok: false, message });
        onToast(message);
        return;
      }
      applyAiConfig(keyResult.data.config);
      setProfileDraft((current) =>
        current
          ? {
              ...current,
              api_key_status: keyResult.data?.profile.api_key_status,
              api_key_hint: keyResult.data?.profile.api_key_hint,
            }
          : current,
      );
      setKeyInput("");
      setKeyClearConfirm(false);
    }
    const result = await bridge.fetch_ai_models(payload);
    setBusy(null);
    if (result.ok && result.data) {
      setModels(result.data.models);
      const notice = modelDiscoveryNotice(result.data);
      if (notice === "soft") {
        // M2.2: endpoint offers no /models listing — neutral notice, no
        // error toast; manual Model ID entry below still works.
        setModelFeedback({ ok: false, soft: true, message: t("settingsAi.modelsDiscoverySoft") });
      } else {
        const message = result.data.ok
          ? t("settingsAi.modelsLoaded", { count: result.data.models.length })
          : result.data.message || t("settingsAi.couldNotFetchModels");
        setModelFeedback({ ok: result.data.ok, message });
        if (!result.data.ok) onToast(message);
      }
    } else {
      const message = formatError(result, t("settingsAi.couldNotFetchModels"));
      setModelFeedback({ ok: false, message });
      onToast(message);
    }
  };

  const saveProfileDraft = async (activate: boolean) => {
    if (!profileDraft || !selectedProfile) return;
    setBusy(activate ? "save-active" : "profile");
    const saved = await bridge.upsert_ai_profile(
      profileSavePayload(profileDraft, modelInput, keyInput),
    );
    if (!saved.ok || !saved.data) {
      setBusy(null);
      onToast(formatError(saved, t("settingsAi.couldNotSaveProfile")));
      return;
    }
    let nextConfig = saved.data.config;
    let nextProfile = saved.data.profile;
    if (keyInput.trim()) {
      setKeyInput("");
      setKeyClearConfirm(false);
    }
    const shouldActivate = activate || nextConfig.ai_active_profile_id === nextProfile.id;
    if (shouldActivate) {
      const model = modelInput.trim() || nextProfile.default_model;
      const active = await bridge.set_active_ai_selection(nextProfile.id, model);
      if (!active.ok || !active.data) {
        applyAiConfig(nextConfig);
        setSelectedProfileId(nextProfile.id);
        setProfileDraft({ ...nextProfile });
        setBusy(null);
        onToast(formatError(active, t("settingsAi.profileSavedButNotActive")));
        return;
      }
      nextConfig = active.data.config;
      nextProfile = active.data.profile ?? nextProfile;
    }
    applyAiConfig(nextConfig);
    setSelectedProfileId(nextProfile.id);
    setProfileDraft({ ...nextProfile });
    setModelInput(
      nextConfig.ai_active_profile_id === nextProfile.id
        ? nextConfig.ai_active_model
        : modelInput.trim(),
    );
    setBusy(null);
    onToast(activate ? t("settingsAi.profileSavedAndActive") : t("settingsAi.profileSaved"));
  };

  const addTemplate = async (template: AiProfile) => {
    setBusy("template");
    const payload: Partial<AiProfile> = { ...template };
    if (profiles.some((profile) => profile.id === template.id)) {
      delete payload.id; // backend mints a unique id for the duplicate
    }
    const result = await bridge.upsert_ai_profile(payload);
    setBusy(null);
    if (result.ok && result.data) {
      applyAiConfig(result.data.config);
      setSelectedProfileId(result.data.profile.id);
      setProfileDraft({ ...result.data.profile });
      setModelInput(result.data.profile.default_model);
      setKeyInput("");
      setKeyClearConfirm(false);
      setDeleteConfirm(false);
      setNewProfileOpen(false);
      setModels([]);
      setModelFeedback(null);
      onToast(t("settingsAi.profileAdded", { label: template.label }));
    } else {
      onToast(formatError(result, t("settingsAi.couldNotAddProfile")));
    }
  };

  const deleteProfile = async () => {
    if (!selectedProfile) return;
    if (!deleteConfirm) {
      setDeleteConfirm(true);
      return;
    }
    setBusy("delete");
    const result = await bridge.delete_ai_profile(selectedProfile.id);
    setBusy(null);
    setDeleteConfirm(false);
    if (result.ok && result.data) {
      const deletedConfig = result.data.config;
      applyAiConfig(deletedConfig);
      const nextActive =
        deletedConfig.ai_profiles.find(
          (profile) => profile.id === deletedConfig.ai_active_profile_id,
        ) ?? deletedConfig.ai_profiles[0];
      if (nextActive) {
        setSelectedProfileId(nextActive.id);
        setProfileDraft({ ...nextActive });
        setModelInput(deletedConfig.ai_active_model || nextActive.default_model);
      }
      setKeyInput("");
      setKeyClearConfirm(false);
      setDeleteConfirm(false);
      setModels([]);
      setModelFeedback(null);
      onToast(t("settingsAi.profileDeleted"));
    } else {
      onToast(formatError(result, t("settingsAi.couldNotDeleteProfile")));
    }
  };

  const saveKey = async () => {
    if (!selectedProfile || !keyInput.trim()) return;
    setKeyClearConfirm(false);
    setBusy("key");
    const result = await bridge.set_profile_api_key(selectedProfile.id, keyInput);
    setBusy(null);
    if (result.ok && result.data) {
      setKeyInput("");
      setKeyClearConfirm(false);
      setProfileDraft((current) =>
        current
          ? {
              ...current,
              api_key_status: result.data?.profile.api_key_status,
              api_key_hint: result.data?.profile.api_key_hint,
            }
          : current,
      );
      applyAiConfig(result.data.config);
      onToast(t("settingsAi.keySavedSecurely"));
    } else {
      onToast(formatError(result, t("settingsAi.couldNotSaveKey")));
    }
  };

  const clearKey = async () => {
    if (!selectedProfile) return;
    if (!keyClearConfirm) {
      setKeyClearConfirm(true);
      return;
    }
    setBusy("key");
    const result = await bridge.clear_profile_api_key(selectedProfile.id);
    setBusy(null);
    setKeyClearConfirm(false);
    if (result.ok && result.data) {
      setProfileDraft((current) =>
        current
          ? {
              ...current,
              api_key_status: result.data?.profile.api_key_status,
              api_key_hint: result.data?.profile.api_key_hint,
            }
          : current,
      );
      applyAiConfig(result.data.config);
      onToast(t("settingsAi.keyCleared"));
    } else {
      onToast(formatError(result, t("settingsAi.couldNotClearKey")));
    }
  };

  const activateSelection = async (profileId: string, model: string) => {
    const sameProfile = profileId === selectedProfileId;
    setBusy("active");
    const result = await bridge.set_active_ai_selection(profileId, model);
    setBusy(null);
    if (result.ok && result.data) {
      const profile =
        result.data.config.ai_profiles.find((candidate) => candidate.id === profileId) ??
        result.data.profile ??
        null;
      applyAiConfig(result.data.config);
      setSelectedProfileId(profileId);
      setProfileDraft(profile ? { ...profile } : null);
      setModelInput(model || profile?.default_model || "");
      if (!sameProfile) {
        setKeyInput("");
        setKeyClearConfirm(false);
      }
      setDeleteConfirm(false);
      setConnection(null);
      setModels([]);
      setModelFeedback(null);
      onToast(t("settingsAi.activeUpdated"));
    } else {
      onToast(formatError(result, t("settingsAi.couldNotSwitchProvider")));
    }
  };

  const togglePin = async (profileId: string, model: string) => {
    if (!model.trim()) return;
    setBusy("pin");
    const result = await bridge.toggle_saved_model(profileId, model.trim());
    setBusy(null);
    if (result.ok && result.data) {
      applyAiConfig(result.data.config);
      onToast(result.data.saved ? t("settingsAi.modelPinned") : t("settingsAi.modelUnpinned"));
    } else {
      onToast(formatError(result, t("settingsAi.couldNotUpdateSavedModels")));
    }
  };

  const removeRecent = async (profileId: string, model: string) => {
    setBusy("pin");
    const result = await bridge.remove_recent_model(profileId, model);
    setBusy(null);
    if (result.ok && result.data) {
      applyAiConfig(result.data.config);
    } else {
      onToast(formatError(result, t("settingsAi.couldNotRemoveRecentModel")));
    }
  };

  // M2.3: inline tuning editor for one pinned saved model. Blank fields map
  // to null (model/provider defaults); the backend re-clamps every value.
  const openPresetEditor = (saved: AiSavedModel) => {
    if (expandedSavedId === saved.id) {
      setExpandedSavedId(null);
      return;
    }
    setPresetEdits((current) => ({
      ...current,
      [saved.id]: {
        chunk: saved.chunk_char_limit != null ? String(saved.chunk_char_limit) : "",
        maxTokens: saved.max_tokens != null ? String(saved.max_tokens) : "",
        temperature: saved.temperature != null ? String(saved.temperature) : "",
        promptPresetId: saved.prompt_preset_id ?? "",
      },
    }));
    setExpandedSavedId(saved.id);
  };

  const savePresetOverrides = async (saved: AiSavedModel) => {
    const edit = presetEdits[saved.id];
    if (!edit) return;
    const parseOptional = (raw: string, integer: boolean) => {
      const text = raw.trim();
      if (!text) return null;
      const parsed = integer ? Number.parseInt(text, 10) : Number.parseFloat(text);
      return Number.isFinite(parsed) ? parsed : Number.NaN;
    };
    const chunk = parseOptional(edit.chunk, true);
    const maxTokens = parseOptional(edit.maxTokens, true);
    const temperature = parseOptional(edit.temperature, false);
    if ([chunk, maxTokens, temperature].some((value) => Number.isNaN(value))) {
      onToast(t("settingsAi.presetOverrideFailed"));
      return;
    }
    setBusy("preset-override");
    const result = await bridge.update_saved_model_preset(saved.id, {
      chunk_char_limit: chunk,
      max_tokens: maxTokens,
      temperature,
      prompt_preset_id: edit.promptPresetId.trim() ? edit.promptPresetId : null,
    });
    setBusy(null);
    if (result.ok && result.data) {
      applyAiConfig(result.data.config);
      setExpandedSavedId(null);
      onToast(t("settingsAi.presetOverrideSaved"));
    } else {
      onToast(formatError(result, t("settingsAi.presetOverrideFailed")));
    }
  };

  const expandedSaved = expandedSavedId
    ? (draft.ai_saved_models ?? []).find((saved) => saved.id === expandedSavedId) ?? null
    : null;
  const expandedEdit = expandedSaved ? presetEdits[expandedSaved.id] : undefined;

  // Reconcile the editing selection when an external save removes it.
  const profileIdsKey = profiles.map((profile) => profile.id).join(",");
  useEffect(() => {
    if (!selectedProfileId || profiles.some((profile) => profile.id === selectedProfileId)) return;
    const reconciled = reconcileProfileSelection(draft, {
      selectedProfileId,
      profileDraft,
      modelInput,
    });
    setSelectedProfileId(reconciled.selectedProfileId);
    setProfileDraft(reconciled.profileDraft);
    setModelInput(reconciled.modelInput);
    // Only react when the profile list itself changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profileIdsKey]);

  const aiDirty =
    Boolean(keyInput.trim()) ||
    (profileDraft !== null &&
      selectedProfile !== null &&
      JSON.stringify(profileDraft) !== JSON.stringify(selectedProfile));
  useEffect(() => {
    onDirtyChange(aiDirty);
  }, [aiDirty, onDirtyChange]);

  // Footer Save flush: persist staged profile edits + staged key first.
  useEffect(() => {
    flushRef.current = async (working: Config) => {
      if (!profileDraft || !selectedProfile) return working;
      const savedProfile = await bridge.upsert_ai_profile(
        profileSavePayload(profileDraft, modelInput, keyInput),
      );
      if (!savedProfile.ok || !savedProfile.data) {
        onToast(formatError(savedProfile, t("settingsAi.couldNotSaveProfile")));
        return null;
      }
      if (keyInput.trim()) {
        setKeyInput("");
        setKeyClearConfirm(false);
      }
      let next = mergeAiSnapshot(working, savedProfile.data.config);
      next = mergeProfileIntoConfig(next, savedProfile.data.profile, modelInput);
      setDraft(next);
      setProfileDraft({ ...savedProfile.data.profile });
      setSelectedProfileId(savedProfile.data.profile.id);
      return next;
    };
  });
  useEffect(() => {
    return () => {
      flushRef.current = null;
    };
  }, [flushRef]);

  return (
              <div className="space-y-4">
                <div>
                  <h3 className="text-[14px] font-semibold text-ink">{t("settingsAi.title")}</h3>
                  <p className="mt-1 text-[12px] text-muted">{t("settingsAi.subtitle")}</p>
                </div>

                {draft.vault_status === "corrupt" ? (
                  <div className="rounded-xl border border-danger/40 bg-danger/10 p-3">
                    <p className="text-[13px] font-semibold text-ink">
                      {t("settingsAi.vaultCorruptTitle")}
                    </p>
                    <p className="mt-1 text-[12px] text-muted">
                      {t("settingsAi.vaultCorruptBody")}
                    </p>
                    <div className="mt-2">
                      <Button
                        variant={vaultResetConfirm ? "danger" : "secondary"}
                        busy={busy === "vault-reset"}
                        onClick={async () => {
                          if (!vaultResetConfirm) {
                            setVaultResetConfirm(true);
                            return;
                          }
                          setBusy("vault-reset");
                          const result = await bridge.reset_corrupt_vault();
                          setBusy(null);
                          setVaultResetConfirm(false);
                          if (result.ok && result.data) {
                            applyAiConfig(result.data.config);
                            onToast(t("settingsAi.vaultResetDone"));
                          } else {
                            onToast(
                              formatError(result, t("settingsAi.vaultCorruptTitle")),
                            );
                          }
                        }}
                      >
                        {vaultResetConfirm
                          ? t("settingsAi.vaultResetConfirm")
                          : t("settingsAi.vaultResetButton")}
                      </Button>
                    </div>
                  </div>
                ) : null}

                <section className="rounded-xl border border-subtle bg-card p-2.5 shadow-[var(--shadow-card)]">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {profiles.map((profile) => {
                      const isSelected = profile.id === selectedProfile?.id;
                      const isActive = profile.id === draft.ai_active_profile_id;
                      const dotClass = !profile.requires_key
                        ? "bg-muted"
                        : profile.api_key_status === "configured"
                          ? "bg-success"
                          : "bg-warning";
                      return (
                        <button
                          key={profile.id}
                          type="button"
                          aria-pressed={isSelected}
                          onClick={() => selectProfile(profile.id)}
                          className={`inline-flex min-w-0 items-center gap-1.5 rounded-full border px-2.5 py-1.5 text-[12px] transition-colors duration-150 ${
                            isSelected
                              ? "border-accent/45 bg-accent-soft text-ink"
                              : "border-subtle bg-input text-secondary hover:border-strong hover:text-ink"
                          }`}
                        >
                          <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${dotClass}`} />
                          <span className="max-w-[150px] truncate font-medium">{profile.label}</span>
                          {isActive ? (
                            <span className="rounded-full bg-accent px-1.5 py-[1px] font-mono text-[11px] font-semibold tracking-wide text-on-accent">
                              {t("settingsAi.activeBadge")}
                            </span>
                          ) : null}
                        </button>
                      );
                    })}
                    {profiles.length === 0 ? (
                      <span className="px-1 text-[12px] text-muted">{t("settingsAi.noProfiles")}</span>
                    ) : null}
                    <div className="ml-auto">
                      <Button
                        size="sm"
                        variant="ghost"
                        className="whitespace-nowrap border border-subtle"
                        icon={<Plus className="h-3.5 w-3.5" />}
                        aria-expanded={newProfileOpen}
                        onClick={() => setNewProfileOpen((value) => !value)}
                      >
                        {t("settingsAi.newProfile")}
                      </Button>
                    </div>
                  </div>
                  {newProfileOpen ? (
                    <div className="mt-2 flex flex-wrap gap-1.5 border-t border-subtle pt-2">
                      {PROVIDER_TEMPLATES.map((template) => (
                        <Button
                          key={template.id}
                          size="sm"
                          variant="ghost"
                          className="border border-subtle"
                          icon={<Plus className="h-3.5 w-3.5" />}
                          busy={busy === "template"}
                          onClick={() => void addTemplate(template)}
                        >
                          {template.label}
                        </Button>
                      ))}
                    </div>
                  ) : null}
                </section>

                {profileDraft ? (
                  <>
                    <section className="rounded-xl border border-subtle bg-card p-4 shadow-[var(--shadow-card)]">
                      <div className="flex items-baseline gap-2">
                        <span className="font-mono text-[11px] text-muted">01</span>
                        <h4 className="text-[13px] font-semibold text-ink">{t("settingsAi.sectionConnection")}</h4>
                      </div>
                      <div className="mt-3 grid gap-3 sm:grid-cols-2">
                        <label className="block">
                          <span className="mb-1 block text-[12px] font-medium text-secondary">{t("settingsAi.profileLabel")}</span>
                          <input
                            className={inputClass}
                            value={profileDraft.label}
                            onChange={(event) =>
                              setProfileDraft({ ...profileDraft, label: event.target.value })
                            }
                          />
                        </label>
                        <label className="block">
                          <span className="mb-1 block text-[12px] font-medium text-secondary">{t("settingsAi.protocol")}</span>
                          <Select
                            aria-label={t("settingsAi.protocol")}
                            value={profileDraft.kind}
                            onChange={(value) =>
                              setProfileDraft({ ...profileDraft, kind: value as AiProviderKind })
                            }
                            options={[
                              { value: "openai_compatible", label: t("settingsAi.protocolOpenAi") },
                              { value: "anthropic", label: t("settingsAi.protocolAnthropic") },
                              { value: "gemini", label: t("settingsAi.protocolGemini") },
                            ]}
                          />
                        </label>
                      </div>
                      <label className="mt-3 block">
                        <span className="mb-1 block text-[12px] font-medium text-secondary">{t("settingsAi.apiBaseUrl")}</span>
                        <input
                          className={`${inputClass} font-mono`}
                          value={profileDraft.base_url}
                          onChange={(event) =>
                            setProfileDraft({ ...profileDraft, base_url: event.target.value })
                          }
                          placeholder="https://api.openai.com/v1"
                        />
                      </label>

                      <div className="mt-3 rounded-lg border border-subtle bg-input px-3 py-2.5">
                        <Toggle
                          checked={profileDraft.requires_key}
                          onChange={(value) => {
                            setProfileDraft({ ...profileDraft, requires_key: value });
                            setKeyClearConfirm(false);
                            if (!value) {
                              setKeyInput("");
                            }
                          }}
                          label={t("settingsAi.requiresKey")}
                          hint={t("settingsAi.requiresKeyHint")}
                        />
                      </div>

                      <div
                        className={`grid transition-[grid-template-rows] duration-200 ease-out ${
                          profileDraft.requires_key ? "grid-rows-[1fr]" : "grid-rows-[0fr]"
                        }`}
                      >
                        <div className="overflow-hidden" aria-hidden={!profileDraft.requires_key}>
                          <div className="mt-3 rounded-lg border border-subtle bg-input p-3">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="text-[12px] font-medium text-secondary">
                                {t("settingsAi.apiKeyLabel")}
                              </span>
                              {keyStatusBadge(selectedProfile ?? profileDraft, t)}
                            </div>
                            {selectedProfile?.api_key_status === "locked_other_pc" ? (
                              <div className="mt-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[11px] leading-relaxed text-warning">
                                {t("settingsAi.lockedNotice")}
                              </div>
                            ) : null}
                            <div className="mt-2 flex items-center gap-2">
                              <input
                                className={`${inputClass} min-w-0 flex-1`}
                                type="password"
                                autoComplete="off"
                                disabled={!profileDraft.requires_key}
                                value={keyInput}
                                onChange={(event) => {
                                  setKeyInput(event.target.value);
                                  setKeyClearConfirm(false);
                                }}
                                placeholder={formatAiKeyPlaceholder(selectedProfile?.api_key_status, lang)}
                              />
                              <Button
                                size="sm"
                                variant="ghost"
                                className="whitespace-nowrap border border-subtle"
                                busy={busy === "key"}
                                disabled={!profileDraft.requires_key || !keyInput.trim()}
                                icon={<KeyRound className="h-3.5 w-3.5 shrink-0" />}
                                onClick={() => void saveKey()}
                              >
                                {t("settingsAi.saveKey")}
                              </Button>
                              <Button
                                size="sm"
                                variant={keyClearConfirm ? "danger" : "ghost"}
                                className="whitespace-nowrap"
                                busy={busy === "key"}
                                disabled={!profileDraft.requires_key || !canClearProfileKey(selectedProfile)}
                                onClick={() => void clearKey()}
                              >
                                {keyClearConfirm ? t("settingsAi.confirmClearKey") : t("common.clear")}
                              </Button>
                            </div>
                            <p className="mt-2 text-[11px] leading-relaxed text-muted">
                              {t("settingsAi.dpapiNote")}
                            </p>
                          </div>
                        </div>
                      </div>
                      {!profileDraft.requires_key ? (
                        <p className="mt-2 text-[11px] text-muted">
                          {t("settingsAi.localNoKeyNote")}
                        </p>
                      ) : null}
                    </section>

                    <section className="rounded-xl border border-subtle bg-card p-4 shadow-[var(--shadow-card)]">
                      <div className="flex items-baseline gap-2">
                        <span className="font-mono text-[11px] text-muted">02</span>
                        <h4 className="text-[13px] font-semibold text-ink">{t("settingsAi.sectionModel")}</h4>
                      </div>
                      <div className="mt-3">
                        <div className="block">
                          <label
                            htmlFor="yt-model-input"
                            className="mb-1 block text-[12px] font-medium text-secondary"
                          >
                            {t("settingsAi.modelId")}
                          </label>
                          <div className="flex items-center gap-2">
                            <input
                              id="yt-model-input"
                              className={`${inputClass} min-w-0 flex-1`}
                              list="yt-model-list"
                              value={modelInput}
                              onChange={(event) => setModelInput(event.target.value)}
                              placeholder={t("settingsAi.modelIdPlaceholder")}
                            />
                            <datalist id="yt-model-list">
                              {models.map((model) => (
                                <option key={model} value={model} />
                              ))}
                            </datalist>
                            <Button
                              size="sm"
                              variant="ghost"
                              className="whitespace-nowrap border border-subtle"
                              busy={busy === "models"}
                              onClick={() => void fetchModels()}
                            >
                              {t("settingsAi.fetchModels")}
                            </Button>
                          </div>
                        </div>
                        <div
                          role="status"
                          aria-live="polite"
                          className={`mt-1.5 min-h-[16px] text-[11px] ${
                            modelFeedback
                              ? modelFeedback.soft
                                ? "text-warning"
                                : modelFeedback.ok
                                  ? "text-success"
                                  : "text-danger"
                              : "text-muted"
                          }`}
                        >
                          {modelFeedback?.message ?? t("settingsAi.fetchHint")}
                        </div>

                        <div className="mt-2 flex flex-wrap items-center gap-1.5">
                          <span className="text-[11px] font-medium text-muted">{t("settingsAi.pinnedRecent")}</span>
                          {savedRecentRows.length === 0 ? (
                            <span className="text-[11px] text-muted">{t("settingsAi.noneYet")}</span>
                          ) : (
                            savedRecentRows.map((row) => {
                              const isActiveModel =
                                row.profile_id === draft.ai_active_profile_id &&
                                row.model === draft.ai_active_model;
                              return (
                                <span
                                  key={`${row.profile_id}::${row.model}`}
                                  className={`inline-flex items-center overflow-hidden rounded-full border ${
                                    isActiveModel
                                      ? "border-accent/40 bg-accent-soft"
                                      : "border-subtle bg-input"
                                  }`}
                                >
                                  <button
                                    type="button"
                                    onClick={() => void activateSelection(row.profile_id, row.model)}
                                    className="inline-flex min-w-0 items-center gap-1 px-2 py-1 text-[11px] text-secondary transition-colors hover:text-ink"
                                  >
                                    {row.pinned ? (
                                      <Pin className="h-3 w-3 shrink-0 text-accent-text" />
                                    ) : null}
                                    <span className="max-w-[180px] truncate">{row.label}</span>
                                  </button>
                                  {row.pinned && row.savedId ? (
                                    <button
                                      type="button"
                                      aria-label={t("settingsAi.presetOverrideEdit", { label: row.label })}
                                      aria-expanded={expandedSavedId === row.savedId}
                                      className="border-l border-subtle px-1.5 py-1 text-muted transition-colors hover:text-accent-text"
                                      onClick={() => {
                                        const saved = (draft.ai_saved_models ?? []).find(
                                          (item) => item.id === row.savedId,
                                        );
                                        if (saved) openPresetEditor(saved);
                                      }}
                                    >
                                      <Wrench className="h-3 w-3" />
                                    </button>
                                  ) : null}
                                  <button
                                    type="button"
                                    aria-label={t("settingsAi.removeModel", { label: row.label })}
                                    className="border-l border-subtle px-1.5 py-1 text-muted transition-colors hover:text-danger"
                                    onClick={() =>
                                      row.pinned
                                        ? void togglePin(row.profile_id, row.model)
                                        : void removeRecent(row.profile_id, row.model)
                                    }
                                  >
                                    <X className="h-3 w-3" />
                                  </button>
                                </span>
                              );
                            })
                          )}
                          <Button
                            size="sm"
                            variant="ghost"
                            className="whitespace-nowrap"
                            icon={<Pin className="h-3.5 w-3.5" />}
                            disabled={!selectedProfile || !modelInput.trim()}
                            onClick={() =>
                              selectedProfile && void togglePin(selectedProfile.id, modelInput)
                            }
                          >
                            {selectedProfile && isPinned(selectedProfile.id, modelInput)
                              ? t("settingsAi.unpinCurrent")
                              : t("settingsAi.pinCurrent")}
                          </Button>
                        </div>
                        {expandedSaved && expandedEdit ? (
                          <div className="mt-3 rounded-lg border border-subtle bg-input p-3">
                            <div className="flex items-center justify-between gap-2">
                              <span className="min-w-0 truncate text-[12px] font-medium text-secondary">
                                {t("settingsAi.presetOverrides")} · {expandedSaved.label}
                              </span>
                              <button
                                type="button"
                                aria-label={t("common.close")}
                                className="rounded p-1 text-muted hover:text-ink"
                                onClick={() => setExpandedSavedId(null)}
                              >
                                <X className="h-3.5 w-3.5" />
                              </button>
                            </div>
                            <div className="mt-2 grid gap-2 sm:grid-cols-2">
                              <label className="block">
                                <span className="mb-1 block text-[11px] font-medium text-secondary">
                                  {t("settingsAi.presetOverrideChunk")}
                                </span>
                                <input
                                  className={`${inputClass} font-mono`}
                                  type="number"
                                  min={8000}
                                  max={120000}
                                  step={1000}
                                  value={expandedEdit.chunk}
                                  onChange={(event) =>
                                    setPresetEdits((current) => ({
                                      ...current,
                                      [expandedSaved.id]: { ...expandedEdit, chunk: event.target.value },
                                    }))
                                  }
                                />
                              </label>
                              <label className="block">
                                <span className="mb-1 block text-[11px] font-medium text-secondary">
                                  {t("settingsAi.presetOverrideMaxTokens")}
                                </span>
                                <input
                                  className={`${inputClass} font-mono`}
                                  type="number"
                                  min={256}
                                  max={65536}
                                  step={256}
                                  value={expandedEdit.maxTokens}
                                  onChange={(event) =>
                                    setPresetEdits((current) => ({
                                      ...current,
                                      [expandedSaved.id]: { ...expandedEdit, maxTokens: event.target.value },
                                    }))
                                  }
                                />
                              </label>
                              <label className="block">
                                <span className="mb-1 block text-[11px] font-medium text-secondary">
                                  {t("settingsAi.presetOverrideTemperature")}
                                </span>
                                <input
                                  className={`${inputClass} font-mono`}
                                  type="number"
                                  min={0}
                                  max={2}
                                  step={0.1}
                                  value={expandedEdit.temperature}
                                  onChange={(event) =>
                                    setPresetEdits((current) => ({
                                      ...current,
                                      [expandedSaved.id]: { ...expandedEdit, temperature: event.target.value },
                                    }))
                                  }
                                />
                              </label>
                              <label className="block">
                                <span className="mb-1 block text-[11px] font-medium text-secondary">
                                  {t("settingsAi.presetOverridePrompt")}
                                </span>
                                <Select
                                  aria-label={t("settingsAi.presetOverridePrompt")}
                                  value={expandedEdit.promptPresetId}
                                  onChange={(value) =>
                                    setPresetEdits((current) => ({
                                      ...current,
                                      [expandedSaved.id]: { ...expandedEdit, promptPresetId: value },
                                    }))
                                  }
                                  options={[
                                    { value: "", label: t("settingsAi.presetOverrideNone") },
                                    ...presets.map((preset) => ({ value: preset.id, label: preset.name })),
                                  ]}
                                />
                              </label>
                            </div>
                            <p className="mt-2 text-[11px] text-muted">{t("settingsAi.presetOverrideHint")}</p>
                            <div className="mt-2">
                              <Button
                                size="sm"
                                variant="secondary"
                                className="whitespace-nowrap"
                                busy={busy === "preset-override"}
                                onClick={() => void savePresetOverrides(expandedSaved)}
                              >
                                {t("settingsAi.presetOverrideSave")}
                              </Button>
                            </div>
                          </div>
                        ) : null}
                      </div>
                    </section>

                    <section className="rounded-xl border border-subtle bg-card p-4 shadow-[var(--shadow-card)]">
                      <div className="flex items-baseline gap-2">
                        <span className="font-mono text-[11px] text-muted">03</span>
                        <h4 className="text-[13px] font-semibold text-ink">{t("settingsAi.sectionVerify")}</h4>
                      </div>
                      <div className="mt-3 flex flex-wrap items-center gap-2">
                        <Button
                          size="sm"
                          variant="ghost"
                          className="border border-subtle"
                          busy={busy === "test"}
                          onClick={() => void testConnection()}
                        >
                          {t("settingsAi.testConnection")}
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          busy={busy === "profile"}
                          onClick={() => void saveProfileDraft(false)}
                        >
                          {t("settingsAi.saveProfile")}
                        </Button>
                        <Button
                          size="sm"
                          variant="primary"
                          busy={busy === "save-active"}
                          onClick={() => void saveProfileDraft(true)}
                        >
                          {t("settingsAi.saveAndSetActive")}
                        </Button>
                        <Button
                          size="sm"
                          variant={deleteConfirm ? "danger" : "ghost"}
                          className="ml-auto"
                          icon={<Trash2 className="h-3.5 w-3.5" />}
                          busy={busy === "delete"}
                          disabled={profiles.length <= 1}
                          onClick={() => void deleteProfile()}
                        >
                          {deleteConfirm ? t("settingsAi.confirmDelete") : t("settingsAi.delete")}
                        </Button>
                      </div>
                      {connection ? (
                        <div className="mt-2" role="status" aria-live="polite">
                          <Badge
                            tone={
                              connection.startsWith("✓")
                                ? "success"
                                : connection.startsWith("×")
                                  ? "danger"
                                  : "muted"
                            }
                          >
                            {connection}
                          </Badge>
                        </div>
                      ) : null}
                    </section>

                    <details className="rounded-xl border border-subtle bg-card px-4 py-3 shadow-[var(--shadow-card)]">
                      <summary className="flex cursor-pointer list-none items-center gap-2 [&::-webkit-details-marker]:hidden">
                        <span className="font-mono text-[11px] text-muted">04</span>
                        <span className="text-[13px] font-semibold text-ink">{t("settingsAi.sectionAdvanced")}</span>
                        <span className="ml-auto text-[11px] text-muted">{t("settingsAi.advancedHint")}</span>
                      </summary>
                      <div className="mt-3 grid gap-3 sm:grid-cols-[170px_1fr]">
                        <label className="block">
                          <span className="mb-1 flex items-baseline justify-between text-[12px] font-medium text-secondary">
                            {t("settingsAi.chunkCharLimit")}
                            <span className="text-[11px] font-normal text-muted">8,000–120,000</span>
                          </span>
                          <input
                            className={`${inputClass} font-mono`}
                            type="number"
                            min={8000}
                            max={120000}
                            value={draft.ai_chunk_char_limit}
                            onChange={(event) => setNumber("ai_chunk_char_limit", event.target.value)}
                          />
                        </label>
                        <div className="grid gap-2 sm:grid-cols-2">
                          {canShowPdfExport(capabilitiesProp ?? bridge.capabilities) ? (
                            <div className="rounded-lg border border-subtle bg-input px-3 py-2">
                              <Toggle
                                checked={draft.ai_export_pdf}
                                onChange={(value) =>
                                  setDraft((current) => ({ ...current, ai_export_pdf: value }))
                                }
                                label={t("settingsAi.exportPdf")}
                                hint={t("settingsAi.exportPdfHint")}
                              />
                            </div>
                          ) : null}
                          {canShowHtmlExport(capabilitiesProp ?? bridge.capabilities) ? (
                            <div className="rounded-lg border border-subtle bg-input px-3 py-2">
                              <Toggle
                                checked={draft.ai_export_html}
                                onChange={(value) =>
                                  setDraft((current) => ({ ...current, ai_export_html: value }))
                                }
                                label={t("settingsAi.exportHtml")}
                                hint={t("settingsAi.exportHtmlHint")}
                              />
                            </div>
                          ) : null}
                        </div>
                      </div>
                    </details>
                  </>
                ) : null}
              </div>
  );
}
