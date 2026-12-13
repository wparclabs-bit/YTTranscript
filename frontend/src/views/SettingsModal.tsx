import { useEffect, useMemo, useRef, useState } from "react";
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
import { getBridge } from "../lib/bridge";
import type {
  AiProfile,
  AiProviderKind,
  AppUpdateResult,
  Config,
  FfmpegStatus,
  NotionParentType,
  Preset,
  SettingsSection,
  SttKeyInfo,
  SttKeyStatuses,
  SttLanguage,
  SttProvider,
  SttReadinessMap,
  SttRegion,
  WhisperStatusPayload,
  WhisperVariant,
} from "../lib/types";
import { Badge, Button, IconButton, Select, Toggle, inputClass } from "../components/ui";
import {
  canClearProfileKey,
  fetchModelsPayload,
  keyPlaceholder,
  mergeAiSnapshot,
  mergeProfileIntoConfig,
  profileSavePayload,
  shouldPersistStagedKey,
} from "./settingsAiProvider";
import {
  initialProfileSelection,
  reconcileProfileSelection,
  shouldSeedSettingsDraft,
} from "./settingsProfileSync";
import {
  WHISPER_MODEL_CATALOG,
  WHISPER_VARIANTS,
  canStartWhisperAction,
  deleteButtonLabel,
  formatWhisperSize,
  normalizeSttModelForProvider,
  readinessItems,
  toggleDeleteArm,
  whisperVariantInfo,
  whisperVariantWarning,
} from "./settingsWhisperLocal";

const PROFILE_TEMPLATES: AiProfile[] = [
  {
    id: "openai-default",
    label: "OpenAI",
    kind: "openai_compatible",
    base_url: "https://api.openai.com/v1",
    default_model: "",
    requires_key: true,
  },
  {
    id: "nvidia-default",
    label: "NVIDIA NIM",
    kind: "openai_compatible",
    base_url: "https://integrate.api.nvidia.com/v1",
    default_model: "",
    requires_key: true,
  },
  {
    id: "anthropic-default",
    label: "Anthropic Claude",
    kind: "anthropic",
    base_url: "https://api.anthropic.com/v1",
    default_model: "",
    requires_key: true,
  },
  {
    id: "gemini-default",
    label: "Google Gemini",
    kind: "gemini",
    base_url: "https://generativelanguage.googleapis.com/v1beta",
    default_model: "",
    requires_key: true,
  },
  {
    id: "openrouter-default",
    label: "OpenRouter",
    kind: "openai_compatible",
    base_url: "https://openrouter.ai/api/v1",
    default_model: "",
    requires_key: true,
  },
  {
    id: "ollama-local",
    label: "Ollama (Local)",
    kind: "openai_compatible",
    base_url: "http://localhost:11434/v1",
    default_model: "",
    requires_key: false,
  },
  {
    id: "custom-openai-compatible",
    label: "Custom OpenAI-Compatible",
    kind: "openai_compatible",
    base_url: "https://api.example.com/v1",
    default_model: "",
    requires_key: true,
  },
];

function keyStatusBadge(profile: AiProfile) {
  if (!profile.requires_key) return <Badge>Local / No Key</Badge>;
  if (profile.api_key_status === "configured") {
    return <Badge tone="success">Configured{profile.api_key_hint ? ` · ${profile.api_key_hint}` : ""}</Badge>;
  }
  if (profile.api_key_status === "locked_other_pc") return <Badge tone="danger">Locked to another PC</Badge>;
  return <Badge tone="warning">Missing Key</Badge>;
}

function ffmpegBadge(status: FfmpegStatus | null) {
  if (!status) return <Badge>Checking…</Badge>;
  if (status.source === "bundled_sidecar") return <Badge tone="success">Installed</Badge>;
  if (status.source === "system_path") return <Badge tone="accent">System PATH</Badge>;
  return <Badge tone="warning">Not Installed</Badge>;
}

const STT_PROVIDERS: Array<{
  id: SttProvider;
  label: string;
  subtitle: string;
  defaultModel: string;
}> = [
  {
    id: "gemini",
    label: "Google Gemini",
    subtitle:
      "Best Indo–English accuracy · diarization · Files API · direct YouTube URL for no-caption videos.",
    defaultModel: "gemini-3.8-flash",
  },
  {
    id: "speechmatics",
    label: "Speechmatics",
    subtitle: "Best all-rounder · fast, accurate batch diarization · configurable region.",
    defaultModel: "enhanced",
  },
  {
    id: "deepgram",
    label: "Deepgram",
    subtitle: "Fastest response and highest free quota · nova-3 with merged speaker turns.",
    defaultModel: "nova-3",
  },
  {
    id: "assemblyai",
    label: "AssemblyAI",
    subtitle: "Long-meeting async backup · universal-2 with speaker labels.",
    defaultModel: "universal-2",
  },
  {
    id: "whisper_local",
    label: "Local (whisper.cpp)",
    subtitle: "Offline on this PC · no API key · installs into bin/whisper + data/models.",
    defaultModel: "ggml-small.bin",
  },
];

const STT_LANGUAGES: Array<{ id: SttLanguage; label: string }> = [
  { id: "id_en", label: "Indo–English (Code-Switch)" },
  { id: "id", label: "Indonesian" },
  { id: "en", label: "English" },
  { id: "auto", label: "Auto-Detect" },
];

const STT_REGIONS: Array<{ id: SttRegion; label: string }> = [
  { id: "eu1", label: "EU1 (Europe)" },
  { id: "us1", label: "US1 (United States)" },
  { id: "au1", label: "AU1 (Australia)" },
];

function sttKeyBadge(info: SttKeyInfo | undefined) {
  if (!info) return <Badge>Checking…</Badge>;
  if (info.status === "configured") return <Badge tone="success">Key configured</Badge>;
  if (info.status === "reusing_ai_profile") return <Badge tone="accent">Reusing Gemini AI key</Badge>;
  if (info.status === "locked_other_pc") return <Badge tone="danger">Key locked</Badge>;
  return <Badge tone="warning">No key</Badge>;
}

type Theme = "dark" | "light";

type SettingsModalProps = {
  open: boolean;
  section: SettingsSection;
  config: Config;
  presets: Preset[];
  archiveCount: number;
  ytdlpVersion: string;
  appVersion?: string;
  appUpdate?: AppUpdateResult | null;
  sttKeyStatuses?: SttKeyStatuses;
  /** Phase B: keep the parent bootstrap (Meetings & Media) in sync live. */
  onWhisperStatusChange?: (status: WhisperStatusPayload) => void;
  onAppUpdateChange?: (result: AppUpdateResult) => void;
  theme: Theme;
  onSectionChange: (section: SettingsSection) => void;
  onClose: () => void;
  onSaved: (config: Config, readiness?: SttReadinessMap) => void;
  onPresetsChanged: (presets: Preset[]) => void;
  onArchiveChanged: (count: number) => void;
  onThemeChange: (theme: Theme) => void;
  onToast: (message: string) => void;
};

const NAV: Array<{ id: SettingsSection; label: string; icon: typeof Bot }> = [
  { id: "ai", label: "AI Provider", icon: Bot },
  { id: "transcription", label: "Transcription & Archive", icon: Database },
  { id: "presets", label: "Prompt Presets", icon: MessageSquareText },
  { id: "engine", label: "Engine & Appearance", icon: Wrench },
  { id: "exports", label: "Exports", icon: Share2 },
];

const NUMBER_KEYS = [
  "cooldown_min_sec",
  "cooldown_max_sec",
  "paragraph_pause_sec",
  "ai_chunk_char_limit",
  "max_batch_size",
] as const;

export function SettingsModal({
  open,
  section,
  config,
  presets,
  archiveCount,
  ytdlpVersion,
  appVersion = "",
  appUpdate = null,
  sttKeyStatuses,
  onWhisperStatusChange,
  onAppUpdateChange,
  theme,
  onSectionChange,
  onClose,
  onSaved,
  onPresetsChanged,
  onArchiveChanged,
  onThemeChange,
  onToast,
}: SettingsModalProps) {
  const bridge = getBridge();
  const [draft, setDraft] = useState<Config>(config);
  const [selectedProfileId, setSelectedProfileId] = useState<string>(config.ai_active_profile_id ?? "");
  const [profileDraft, setProfileDraft] = useState<AiProfile | null>(null);
  const [modelInput, setModelInput] = useState<string>(config.ai_active_model ?? "");
  const [keyInput, setKeyInput] = useState("");
  const [keyClearConfirm, setKeyClearConfirm] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState(false);
  const [newProfileOpen, setNewProfileOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [connection, setConnection] = useState<string | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [modelFeedback, setModelFeedback] = useState<{ ok: boolean; message: string } | null>(null);
  const [clearConfirm, setClearConfirm] = useState(false);
  const [updateStatus, setUpdateStatus] = useState<string | null>(null);
  const [ffmpeg, setFfmpeg] = useState<FfmpegStatus | null>(null);
  const [ffmpegMessage, setFfmpegMessage] = useState("");
  const [sttStatuses, setSttStatuses] = useState<SttKeyStatuses | null>(sttKeyStatuses ?? null);
  const [sttKeyInput, setSttKeyInput] = useState("");
  const [sttEnteringKey, setSttEnteringKey] = useState(false);
  const [sttClearConfirm, setSttClearConfirm] = useState(false);
  const [sttTestBusy, setSttTestBusy] = useState(false);
  const [sttTestResult, setSttTestResult] = useState<{ ok: boolean; message: string } | null>(null);
  // Phase B local whisper panel (ADR 0012): status, busy key, 2-step delete.
  const [whisperStatus, setWhisperStatus] = useState<WhisperStatusPayload | null>(null);
  const [whisperBusy, setWhisperBusy] = useState<string | null>(null);
  const [whisperMessage, setWhisperMessage] = useState("");
  const [whisperProgress, setWhisperProgress] = useState<number | null>(null);
  const [selectedVariant, setSelectedVariant] = useState<WhisperVariant>(
    config.stt_whisper_variant ?? "cpu",
  );
  const [armedDeleteId, setArmedDeleteId] = useState<string | null>(null);
  const applyWhisperStatus = (next: WhisperStatusPayload) => {
    setWhisperStatus(next);
    onWhisperStatusChange?.(next);
  };
  const [notionTokenInput, setNotionTokenInput] = useState("");
  const [enteringNotionToken, setEnteringNotionToken] = useState(false);
  const [notionClearConfirm, setNotionClearConfirm] = useState(false);
  const [notionConnection, setNotionConnection] = useState<string | null>(null);
  const [appUpdateResult, setAppUpdateResult] = useState<AppUpdateResult | null>(appUpdate);
  const [presetId, setPresetId] = useState(presets[0]?.id ?? "exhaustive");
  const [promptText, setPromptText] = useState(presets[0]?.system_prompt ?? "");
  const [presetName, setPresetName] = useState(presets[0]?.name ?? "");
  const [presetTag, setPresetTag] = useState(presets[0]?.file_tag ?? "");
  // Seed the local draft only on the closed -> open transition. Config
  // refreshes while the modal is open (save response, STT status poll) must
  // never reset the draft or the profile the user is editing.
  const wasOpenRef = useRef(false);

  useEffect(() => {
    if (!open) {
      wasOpenRef.current = false;
      return;
    }
    if (!shouldSeedSettingsDraft(open, wasOpenRef.current)) return;
    wasOpenRef.current = true;
    setDraft(config);
    setClearConfirm(false);
    setConnection(null);
    setUpdateStatus(null);
    setKeyInput("");
    setDeleteConfirm(false);
    setNotionTokenInput("");
    setEnteringNotionToken(false);
    setNotionClearConfirm(false);
    setNotionConnection(null);
    setSttStatuses(sttKeyStatuses ?? null);
    setSttKeyInput("");
    setSttEnteringKey(false);
    setSttClearConfirm(false);
    setSttTestBusy(false);
    setSttTestResult(null);
    setWhisperBusy(null);
    setWhisperMessage("");
    setWhisperProgress(null);
    setArmedDeleteId(null);
    setSelectedVariant(config.stt_whisper_variant ?? "cpu");
    setKeyClearConfirm(false);
    setNewProfileOpen(false);
    setModels([]);
    setModelFeedback(null);
    const seeded = initialProfileSelection(config);
    setSelectedProfileId(seeded.selectedProfileId);
    setProfileDraft(seeded.profileDraft);
    setModelInput(seeded.modelInput);
  }, [open, config]);

  // Show the startup check result (if any) without forcing a re-check.
  useEffect(() => {
    if (open) setAppUpdateResult(appUpdate);
  }, [open, appUpdate?.checked_at]); // eslint-disable-line react-hooks/exhaustive-deps

  // Audio engine status: refresh on open and follow install progress/events.
  useEffect(() => {
    if (!open) return;
    setFfmpegMessage("");
    setBusy((current) => (current === "ffmpeg" ? null : current));
    void bridge.get_ffmpeg_status().then((result) => {
      if (result.ok && result.data) setFfmpeg(result.data);
    });
    return bridge.subscribe((event) => {
      const payload = event.payload as Record<string, unknown>;
      if (event.type === "log" && payload.scope === "audio-engine") {
        setFfmpegMessage(String(payload.message ?? ""));
      } else if (event.type === "job_state" && payload.job === "audio-engine") {
        if (payload.status === "done" || payload.status === "error") {
          setBusy((current) => (current === "ffmpeg" ? null : current));
          void bridge.get_ffmpeg_status().then((result) => {
            if (result.ok && result.data) setFfmpeg(result.data);
          });
        }
      }
    });
  }, [open, bridge]);

  // Local whisper status: refresh on open and follow install/download events.
  useEffect(() => {
    if (!open) return;
    void bridge.get_whisper_status().then((result) => {
      if (result.ok && result.data) applyWhisperStatus(result.data);
    });
    return bridge.subscribe((event) => {
      const payload = event.payload as Record<string, unknown>;
      if (event.type === "log" && payload.scope === "whisper-local") {
        setWhisperMessage(String(payload.message ?? ""));
      } else if (event.type === "job_state" && payload.job === "whisper-local") {
        if (typeof payload.progress === "number") setWhisperProgress(payload.progress);
        if (payload.status === "done" || payload.status === "error" || payload.status === "cancelled") {
          setWhisperBusy(null);
          setWhisperProgress(null);
          if (payload.whisper_status) {
            applyWhisperStatus(payload.whisper_status as WhisperStatusPayload);
          } else {
            void bridge.get_whisper_status().then((result) => {
              if (result.ok && result.data) applyWhisperStatus(result.data);
            });
          }
          if (payload.status === "cancelled") {
            setWhisperMessage("Download cancelled — partial files were cleaned up.");
          }
        }
      }
    });
  }, [open, bridge]);

  // STT key statuses refresh on open (bootstrap is the safe status source).
  useEffect(() => {
    if (!open) return;
    void bridge.get_bootstrap().then((result) => {
      if (result.ok && result.data?.stt_key_statuses) {
        setSttStatuses(result.data.stt_key_statuses);
      }
    });
  }, [open, bridge]);

  const selectedPreset = useMemo(
    () => presets.find((preset) => preset.id === presetId) ?? presets[0],
    [presets, presetId],
  );

  useEffect(() => {
    if (!selectedPreset) return;
    setPromptText(selectedPreset.system_prompt);
    setPresetName(selectedPreset.name);
    setPresetTag(selectedPreset.file_tag);
  }, [selectedPreset?.id, selectedPreset?.system_prompt, selectedPreset?.name, selectedPreset?.file_tag]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const profiles = draft.ai_profiles ?? [];
  const selectedProfile =
    profiles.find((profile) => profile.id === selectedProfileId) ?? profiles[0] ?? null;
  const sttInfo = sttStatuses?.[draft.stt_provider];
  const sttMeta = STT_PROVIDERS.find((provider) => provider.id === draft.stt_provider) ?? STT_PROVIDERS[0];
  const isLocalWhisper = draft.stt_provider === "whisper_local";
  const whisperBinary = whisperStatus?.binary ?? null;
  const whisperBinaryInstalled = Boolean(whisperBinary?.available);
  const whisperBinaryMatches =
    whisperBinaryInstalled && whisperBinary?.variant === selectedVariant;
  const whisperItems = readinessItems(
    whisperStatus,
    Boolean(ffmpeg?.available),
    draft.stt_model,
  );

  const savedRecentRows = (() => {
    const rows: Array<{
      profile_id: string;
      model: string;
      label: string;
      pinned: boolean;
      recent: boolean;
    }> = [];
    const labelFor = (profileId: string, model: string) =>
      `${profiles.find((profile) => profile.id === profileId)?.label ?? profileId} · ${model}`;
    for (const saved of draft.ai_saved_models ?? []) {
      rows.push({ profile_id: saved.profile_id, model: saved.model, label: saved.label || labelFor(saved.profile_id, saved.model), pinned: true, recent: false });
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

  const dirty = JSON.stringify(draft) !== JSON.stringify(config);
  const presetDirty =
    Boolean(selectedPreset) &&
    (promptText !== selectedPreset?.system_prompt ||
      presetName !== selectedPreset?.name ||
      presetTag !== selectedPreset?.file_tag);

  const setNumber = (key: (typeof NUMBER_KEYS)[number], value: string) => {
    const parsed = key === "paragraph_pause_sec" ? Number.parseFloat(value) : Number.parseInt(value, 10);
    setDraft((current) => ({ ...current, [key]: Number.isFinite(parsed) ? parsed : 0 }));
  };

  const saveSettings = async () => {
    setBusy("save");
    let workingDraft = draft;
    // The footer Save must never drop staged profile edits or a pasted key.
    if (profileDraft && selectedProfile) {
      const savedProfile = await bridge.upsert_ai_profile(
        profileSavePayload(profileDraft, modelInput, keyInput),
      );
      if (!savedProfile.ok || !savedProfile.data) {
        setBusy(null);
        onToast(savedProfile.error ?? "Could not save the provider profile");
        return;
      }
      if (keyInput.trim()) {
        setKeyInput("");
        setKeyClearConfirm(false);
      }
      workingDraft = mergeAiSnapshot(workingDraft, savedProfile.data.config);
      workingDraft = mergeProfileIntoConfig(
        workingDraft,
        savedProfile.data.profile,
        modelInput,
      );
      setDraft(workingDraft);
      setProfileDraft({ ...savedProfile.data.profile });
      setSelectedProfileId(savedProfile.data.profile.id);
    }
    // A staged STT key must never be silently dropped by the main Save button.
    let readiness: SttReadinessMap | undefined;
    let keySaved = false;
    if (sttKeyInput.trim()) {
      const keyResult = await bridge.set_stt_api_key(draft.stt_provider, sttKeyInput);
      if (!keyResult.ok || !keyResult.data) {
        setBusy(null);
        onToast(keyResult.error ?? "Could not save the STT API key");
        return;
      }
      keySaved = true;
      readiness = keyResult.data.stt_readiness;
      setSttStatuses(keyResult.data.stt_key_statuses);
    }
    const result = await bridge.save_settings(workingDraft);
    setBusy(null);
    if (result.ok && result.data) {
      if (keySaved) {
        setSttKeyInput("");
        setSttEnteringKey(false);
      }
      const boot = await bridge.get_bootstrap();
      if (boot.ok && boot.data) {
        if (boot.data.stt_key_statuses) setSttStatuses(boot.data.stt_key_statuses);
        readiness = boot.data.stt_readiness ?? readiness;
      }
      // Reflect any backend normalization without resetting the profile the
      // user is editing (the open-gated sync effect above no longer does).
      setDraft(result.data.config);
      onSaved(result.data.config, readiness);
      onToast(keySaved ? "Settings and STT API key saved" : "Settings saved");
    } else {
      onToast(result.error ?? "Could not save settings");
    }
  };

  const isPinned = (profileId: string, model: string) =>
    (draft.ai_saved_models ?? []).some((saved) => saved.profile_id === profileId && saved.model === model);

  const applyConfig = (next: Config) => {
    onSaved(next);
    setDraft(next);
    // Preserve the profile the user is editing; only fall back to the
    // active profile when it disappeared from the incoming config.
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

  // AI-only snapshot: keep unrelated unsaved edits (cooldown, STT, exports)
  // intact while refreshing profile key statuses / recent models.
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
    setConnection("Testing connection…");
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
      setConnection(`× ${result.error ?? "Connection test failed"}`);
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
        const message = keyResult.error ?? "Could not save the API key before fetching models";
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
      const message = result.data.ok
        ? `${result.data.models.length} models loaded`
        : result.data.message || "Could not fetch models";
      setModelFeedback({ ok: result.data.ok, message });
      if (!result.data.ok) onToast(message);
    } else {
      const message = result.error ?? "Could not fetch models";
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
      onToast(saved.error ?? "Could not save provider profile");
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
        onToast(active.error ?? "Profile saved, but could not set it active");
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
    onToast(activate ? "Profile saved and set active" : "Provider profile saved");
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
      onToast(`${template.label} profile added`);
    } else {
      onToast(result.error ?? "Could not add provider profile");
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
      onToast("Provider profile deleted");
    } else {
      onToast(result.error ?? "Could not delete provider profile");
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
      onToast("API key saved securely");
    } else {
      onToast(result.error ?? "Could not save API key");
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
      onToast("API key cleared");
    } else {
      onToast(result.error ?? "Could not clear API key");
    }
  };

  const browseObsidianVault = async () => {
    const result = await bridge.pick_obsidian_vault_dir();
    if (result.ok && result.data?.path) {
      setDraft((current) => ({ ...current, obsidian_vault_dir: result.data?.path ?? "" }));
    } else if (!result.ok) {
      onToast(result.error ?? "Could not pick a vault folder");
    }
  };

  const saveNotionToken = async () => {
    if (!notionTokenInput.trim()) return;
    setBusy("notion-token");
    const result = await bridge.set_notion_token(notionTokenInput);
    setNotionTokenInput("");
    setEnteringNotionToken(false);
    setBusy(null);
    if (result.ok && result.data) {
      const preserved = {
        obsidian_vault_dir: draft.obsidian_vault_dir,
        obsidian_subfolder: draft.obsidian_subfolder,
        obsidian_auto_export: draft.obsidian_auto_export,
        notion_parent_id: draft.notion_parent_id,
        notion_parent_type: draft.notion_parent_type,
        notion_auto_export: draft.notion_auto_export,
      };
      applyConfig(result.data.config);
      // Keep any not-yet-saved Exports edits in the draft (token already saved).
      setDraft((current) => ({ ...current, ...preserved }));
      onToast("Notion token saved securely");
    } else {
      onToast(result.error ?? "Could not save Notion token");
    }
  };

  const clearNotionToken = async () => {
    if (!notionClearConfirm) {
      setNotionClearConfirm(true);
      return;
    }
    setBusy("notion-token");
    const result = await bridge.clear_notion_token();
    setBusy(null);
    setNotionClearConfirm(false);
    if (result.ok && result.data) {
      const preserved = {
        obsidian_vault_dir: draft.obsidian_vault_dir,
        obsidian_subfolder: draft.obsidian_subfolder,
        obsidian_auto_export: draft.obsidian_auto_export,
        notion_parent_id: draft.notion_parent_id,
        notion_parent_type: draft.notion_parent_type,
        notion_auto_export: draft.notion_auto_export,
      };
      applyConfig(result.data.config);
      setDraft((current) => ({ ...current, ...preserved }));
      onToast("Notion token cleared");
    } else {
      onToast(result.error ?? "Could not clear Notion token");
    }
  };

  const testNotionConnection = async () => {
    setBusy("notion-test");
    setNotionConnection("Testing Notion connection…");
    const result = await bridge.test_notion_connection({
      notion_parent_id: draft.notion_parent_id,
      notion_parent_type: draft.notion_parent_type,
      transient_notion_token: notionTokenInput.trim() || undefined,
    });
    setBusy(null);
    if (result.ok && result.data) {
      setNotionConnection(`${result.data.ok ? "✓" : "×"} ${result.data.message}`);
    } else {
      setNotionConnection(`× ${result.error ?? "Notion connection test failed"}`);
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
      onToast("Active AI provider updated");
    } else {
      onToast(result.error ?? "Could not switch AI provider");
    }
  };

  const togglePin = async (profileId: string, model: string) => {
    if (!model.trim()) return;
    setBusy("pin");
    const result = await bridge.toggle_saved_model(profileId, model.trim());
    setBusy(null);
    if (result.ok && result.data) {
      applyAiConfig(result.data.config);
      onToast(result.data.saved ? "Model pinned" : "Model unpinned");
    } else {
      onToast(result.error ?? "Could not update saved models");
    }
  };

  const removeRecent = async (profileId: string, model: string) => {
    setBusy("pin");
    const result = await bridge.remove_recent_model(profileId, model);
    setBusy(null);
    if (result.ok && result.data) {
      applyAiConfig(result.data.config);
    } else {
      onToast(result.error ?? "Could not remove recent model");
    }
  };

  const browseCookies = async () => {
    const result = await bridge.pick_cookies_file();
    if (result.ok && result.data?.path) {
      setDraft((current) => ({ ...current, cookies_path: result.data?.path ?? "" }));
    }
  };

  const clearArchive = async () => {
    if (!clearConfirm) {
      setClearConfirm(true);
      return;
    }
    setBusy("archive");
    const result = await bridge.clear_archive();
    setBusy(null);
    setClearConfirm(false);
    if (result.ok && result.data) {
      onArchiveChanged(result.data.archive_count);
      onToast("Archive cleared");
    } else {
      onToast(result.error ?? "Could not clear the archive");
    }
  };

  const savePrompt = async () => {
    setBusy("prompt");
    const result = await bridge.save_preset(presetId, promptText, presetName, presetTag);
    setBusy(null);
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
      onToast("Prompt saved");
    } else {
      onToast(result.error ?? "Could not save the prompt");
    }
  };

  const resetPrompt = async () => {
    const result = await bridge.reset_preset(presetId);
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
      const restored = result.data.preset;
      if (restored) {
        setPromptText(restored.system_prompt);
        setPresetName(restored.name);
        setPresetTag(restored.file_tag);
      }
      onToast("Prompt reset to default");
    } else {
      onToast(result.error ?? "Could not reset the prompt");
    }
  };

  const resetAll = async () => {
    const result = await bridge.reset_all_presets();
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
      onToast("All prompts reset to defaults");
    } else {
      onToast(result.error ?? "Could not reset presets");
    }
  };

  const checkAppUpdate = async () => {
    setBusy("app-update");
    const result = await bridge.check_app_update(true);
    setBusy(null);
    if (result.ok && result.data) {
      setAppUpdateResult(result.data);
      onAppUpdateChange?.(result.data);
    } else {
      setAppUpdateResult({
        status: "error",
        current_version: appVersion,
        latest_version: "",
        release_url: "",
        release_notes_excerpt: "",
        published_at: "",
        checked_at: new Date().toISOString(),
        message: result.error ?? "Could not check for updates",
      });
    }
  };

  const openAppRelease = async () => {
    const url = appUpdateResult?.release_url;
    if (!url) return;
    const result = await bridge.open_external_url(url);
    if (!result.ok) onToast(result.error ?? "Could not open the release page");
  };

  const updateEngine = async () => {
    setBusy("update");
    const result = await bridge.update_ytdlp();
    setBusy(null);
    setUpdateStatus(result.ok ? "Update requested — watch the live pipeline." : result.error ?? "Update failed");
  };

  const installFfmpeg = async () => {
    setBusy("ffmpeg");
    setFfmpegMessage("Requesting the audio engine download…");
    const result = await bridge.install_ffmpeg();
    if (!result.ok) {
      setBusy(null);
      setFfmpegMessage(result.error ?? "Could not start the audio engine download");
    }
  };

  const saveSttKey = async () => {
    setBusy("stt-key");
    const result = await bridge.set_stt_api_key(draft.stt_provider, sttKeyInput);
    setBusy(null);
    if (result.ok && result.data) {
      setSttStatuses(result.data.stt_key_statuses);
      onSaved(result.data.config, result.data.stt_readiness);
      setSttKeyInput("");
      setSttEnteringKey(false);
      setSttClearConfirm(false);
      setSttTestResult(null);
      onToast("STT API key saved securely");
    } else {
      onToast(result.error ?? "Could not save the STT key");
    }
  };

  const clearSttKey = async () => {
    if (!sttClearConfirm) {
      setSttClearConfirm(true);
      return;
    }
    setBusy("stt-key");
    const result = await bridge.clear_stt_api_key(draft.stt_provider);
    setBusy(null);
    setSttClearConfirm(false);
    if (result.ok && result.data) {
      setSttStatuses(result.data.stt_key_statuses);
      onSaved(result.data.config, result.data.stt_readiness);
      setSttTestResult(null);
      onToast("STT API key cleared");
    } else {
      onToast(result.error ?? "Could not clear the STT key");
    }
  };

  const refreshWhisperStatus = async () => {
    const result = await bridge.get_whisper_status();
    if (result.ok && result.data) applyWhisperStatus(result.data);
    return result;
  };

  const installWhisperBinary = async () => {
    if (!canStartWhisperAction(whisperBusy)) return;
    setWhisperBusy("binary");
    setWhisperProgress(0);
    setWhisperMessage(`Requesting the whisper.cpp engine (${selectedVariant}) download…`);
    setSttTestResult(null);
    const result = await bridge.install_whisper_binary(selectedVariant);
    if (!result.ok) {
      setWhisperBusy(null);
      setWhisperProgress(null);
      setWhisperMessage(result.error ?? "Could not start the whisper engine download");
    }
  };

  const downloadWhisperModel = async (modelId: string) => {
    if (!canStartWhisperAction(whisperBusy)) return;
    setWhisperBusy(`model:${modelId}`);
    setWhisperProgress(0);
    setWhisperMessage(`Requesting model ${modelId} download…`);
    setSttTestResult(null);
    const result = await bridge.install_whisper_model(modelId);
    if (!result.ok) {
      setWhisperBusy(null);
      setWhisperProgress(null);
      setWhisperMessage(result.error ?? "Could not start the model download");
    }
  };

  const deleteWhisperModel = async (modelId: string) => {
    if (armedDeleteId !== modelId) {
      setArmedDeleteId(toggleDeleteArm(armedDeleteId, modelId));
      return;
    }
    if (!canStartWhisperAction(whisperBusy)) return;
    setWhisperBusy(`delete:${modelId}`);
    const result = await bridge.delete_whisper_model(modelId);
    setWhisperBusy(null);
    setArmedDeleteId(null);
    if (result.ok && result.data) {
      applyWhisperStatus(result.data.whisper_status);
      setWhisperMessage(
        result.data.deleted ? `Model ${result.data.model ?? modelId} deleted.` : "Model was not installed.",
      );
    } else {
      setWhisperMessage(result.error ?? "Could not delete the model");
    }
  };

  const cancelWhisperDownload = async () => {
    const result = await bridge.cancel_whisper_download();
    if (!result.ok) {
      setWhisperMessage(result.error ?? "Could not cancel the download");
    }
  };

  const testStt = async () => {
    setSttTestBusy(true);
    setSttTestResult(null);
    const result = await bridge.test_stt_connection(
      draft.stt_provider,
      // Local test must evaluate the draft-selected model, even pre-Save.
      isLocalWhisper ? draft.stt_model : undefined,
    );
    setSttTestBusy(false);
    if (result.ok && result.data) {
      setSttTestResult({ ok: result.data.ok, message: result.data.message });
    } else {
      setSttTestResult({ ok: false, message: result.error ?? "Connection test failed" });
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-5 backdrop-blur-sm"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="flex max-h-[86vh] w-full max-w-[820px] flex-col overflow-hidden rounded-xl border border-strong bg-surface shadow-2xl">
        <div className="flex items-center justify-between border-b border-subtle px-5 py-3.5">
          <div>
            <h2 className="font-serif text-[19px] font-semibold text-ink">Settings</h2>
            <p className="text-[11.5px] text-muted">Everything stays portable beside the executable.</p>
          </div>
          <IconButton label="Close settings" onClick={onClose}>
            <X className="h-4 w-4" />
          </IconButton>
        </div>

        <div className="flex min-h-0 flex-1">
          <nav className="w-[192px] shrink-0 border-r border-subtle bg-rail/60 p-2.5">
            {NAV.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                onClick={() => onSectionChange(id)}
                className={`mb-0.5 flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium transition-colors duration-150 ${
                  section === id ? "bg-accent-soft text-accent" : "text-secondary hover:bg-hover hover:text-ink"
                }`}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" />
                {label}
              </button>
            ))}
          </nav>

          <div className="min-h-0 flex-1 overflow-y-auto p-5">
            {section === "ai" ? (
              <div className="space-y-4">
                <div>
                  <h3 className="text-[14px] font-semibold text-ink">AI provider</h3>
                  <p className="mt-1 text-[12px] text-muted">
                    Choose a profile, connect it, pick one model, then save. Provider Profiles hold
                    non-secret settings; API keys are encrypted locally on Windows (write-only — keys are never shown again).
                  </p>
                </div>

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
                            <span className="rounded-full bg-accent px-1.5 py-[1px] font-mono text-[9.5px] font-semibold tracking-wide text-on-accent">
                              ACTIVE
                            </span>
                          ) : null}
                        </button>
                      );
                    })}
                    {profiles.length === 0 ? (
                      <span className="px-1 text-[11.5px] text-muted">No profiles yet.</span>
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
                        New
                      </Button>
                    </div>
                  </div>
                  {newProfileOpen ? (
                    <div className="mt-2 flex flex-wrap gap-1.5 border-t border-subtle pt-2">
                      {PROFILE_TEMPLATES.map((template) => (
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
                        <span className="font-mono text-[10px] text-muted">01</span>
                        <h4 className="text-[12.5px] font-semibold text-ink">Connection &amp; Auth</h4>
                      </div>
                      <div className="mt-3 grid gap-3 sm:grid-cols-2">
                        <label className="block">
                          <span className="mb-1 block text-[11.5px] font-medium text-secondary">Profile Label</span>
                          <input
                            className={inputClass}
                            value={profileDraft.label}
                            onChange={(event) =>
                              setProfileDraft({ ...profileDraft, label: event.target.value })
                            }
                          />
                        </label>
                        <label className="block">
                          <span className="mb-1 block text-[11.5px] font-medium text-secondary">Protocol</span>
                          <Select
                            value={profileDraft.kind}
                            onChange={(value) =>
                              setProfileDraft({ ...profileDraft, kind: value as AiProviderKind })
                            }
                          >
                            <option value="openai_compatible">OpenAI-Compatible</option>
                            <option value="anthropic">Anthropic</option>
                            <option value="gemini">Gemini</option>
                          </Select>
                        </label>
                      </div>
                      <label className="mt-3 block">
                        <span className="mb-1 block text-[11.5px] font-medium text-secondary">API Base URL</span>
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
                          label="Requires API key"
                          hint="Off for local servers such as Ollama or LM Studio that need no key."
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
                              <span className="text-[11.5px] font-medium text-secondary">
                                API Key (Write-only encrypted)
                              </span>
                              {keyStatusBadge(selectedProfile ?? profileDraft)}
                            </div>
                            {selectedProfile?.api_key_status === "locked_other_pc" ? (
                              <div className="mt-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[11px] leading-relaxed text-warning">
                                This key was encrypted for another Windows PC/user (DPAPI), so it
                                cannot be read here. Your profile settings are intact — paste the key
                                again to re-activate it.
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
                                placeholder={keyPlaceholder(selectedProfile)}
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
                                Save Key
                              </Button>
                              <Button
                                size="sm"
                                variant={keyClearConfirm ? "danger" : "ghost"}
                                className="whitespace-nowrap"
                                busy={busy === "key"}
                                disabled={!profileDraft.requires_key || !canClearProfileKey(selectedProfile)}
                                onClick={() => void clearKey()}
                              >
                                {keyClearConfirm ? "Confirm clear key" : "Clear"}
                              </Button>
                            </div>
                            <p className="mt-2 text-[10.5px] leading-relaxed text-muted">
                              Encrypted with Windows DPAPI. Saved keys are never shown again — replace
                              or clear only.
                            </p>
                          </div>
                        </div>
                      </div>
                      {!profileDraft.requires_key ? (
                        <p className="mt-2 text-[11px] text-muted">
                          Local provider: no API key required.
                        </p>
                      ) : null}
                    </section>

                    <section className="rounded-xl border border-subtle bg-card p-4 shadow-[var(--shadow-card)]">
                      <div className="flex items-baseline gap-2">
                        <span className="font-mono text-[10px] text-muted">02</span>
                        <h4 className="text-[12.5px] font-semibold text-ink">Model Selection</h4>
                      </div>
                      <div className="mt-3">
                        <div className="block">
                          <label
                            htmlFor="yt-model-input"
                            className="mb-1 block text-[11.5px] font-medium text-secondary"
                          >
                            Model ID
                          </label>
                          <div className="flex items-center gap-2">
                            <input
                              id="yt-model-input"
                              className={`${inputClass} min-w-0 flex-1`}
                              list="yt-model-list"
                              value={modelInput}
                              onChange={(event) => setModelInput(event.target.value)}
                              placeholder="Fetch models or type a model ID…"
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
                              Fetch Models
                            </Button>
                          </div>
                        </div>
                        <div
                          role="status"
                          aria-live="polite"
                          className={`mt-1.5 min-h-[16px] text-[11px] ${
                            modelFeedback
                              ? modelFeedback.ok
                                ? "text-success"
                                : "text-danger"
                              : "text-muted"
                          }`}
                        >
                          {modelFeedback?.message ??
                            "Fetch to load the provider catalog, or type a model ID manually."}
                        </div>

                        <div className="mt-2 flex flex-wrap items-center gap-1.5">
                          <span className="text-[11px] font-medium text-muted">Pinned &amp; Recent</span>
                          {savedRecentRows.length === 0 ? (
                            <span className="text-[11px] text-muted">None yet</span>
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
                                      <Pin className="h-3 w-3 shrink-0 text-accent" />
                                    ) : null}
                                    <span className="max-w-[180px] truncate">{row.label}</span>
                                  </button>
                                  <button
                                    type="button"
                                    aria-label={`Remove ${row.label}`}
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
                              ? "Unpin current"
                              : "+ Pin current"}
                          </Button>
                        </div>
                      </div>
                    </section>

                    <section className="rounded-xl border border-subtle bg-card p-4 shadow-[var(--shadow-card)]">
                      <div className="flex items-baseline gap-2">
                        <span className="font-mono text-[10px] text-muted">03</span>
                        <h4 className="text-[12.5px] font-semibold text-ink">Verify &amp; Activate</h4>
                      </div>
                      <div className="mt-3 flex flex-wrap items-center gap-2">
                        <Button
                          size="sm"
                          variant="ghost"
                          className="border border-subtle"
                          busy={busy === "test"}
                          onClick={() => void testConnection()}
                        >
                          Test Connection
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          busy={busy === "profile"}
                          onClick={() => void saveProfileDraft(false)}
                        >
                          Save Profile
                        </Button>
                        <Button
                          size="sm"
                          variant="primary"
                          busy={busy === "save-active"}
                          onClick={() => void saveProfileDraft(true)}
                        >
                          Save &amp; Set Active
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
                          {deleteConfirm ? "Confirm delete" : "Delete"}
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
                        <span className="font-mono text-[10px] text-muted">04</span>
                        <span className="text-[12.5px] font-semibold text-ink">Advanced</span>
                        <span className="ml-auto text-[10.5px] text-muted">Chunking &amp; exports</span>
                      </summary>
                      <div className="mt-3 grid gap-3 sm:grid-cols-[170px_1fr]">
                        <label className="block">
                          <span className="mb-1 flex items-baseline justify-between text-[11.5px] font-medium text-secondary">
                            Chunk Char Limit
                            <span className="text-[10px] font-normal text-muted">8,000–120,000</span>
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
                          <div className="rounded-lg border border-subtle bg-input px-3 py-2">
                            <Toggle
                              checked={draft.ai_export_pdf}
                              onChange={(value) =>
                                setDraft((current) => ({ ...current, ai_export_pdf: value }))
                              }
                              label="Also export PDF"
                              hint="Applies to summaries produced from any view."
                            />
                          </div>
                          <div className="rounded-lg border border-subtle bg-input px-3 py-2">
                            <Toggle
                              checked={draft.ai_export_html}
                              onChange={(value) =>
                                setDraft((current) => ({ ...current, ai_export_html: value }))
                              }
                              label="Also export HTML"
                              hint="One self-contained offline reader file next to the summary."
                            />
                          </div>
                        </div>
                      </div>
                    </details>
                  </>
                ) : null}
              </div>
            ) : null}

            {section === "transcription" ? (
              <div className="space-y-4">
                <div>
                  <h3 className="text-[14px] font-semibold text-ink">Transcription & archive</h3>
                  <p className="mt-1 text-[12px] text-muted">
                    {isLocalWhisper
                      ? "Offline speech-to-text on this PC; captions and the archive stay below."
                      : "Cloud speech-to-text for meetings and local media; captions and the archive stay below."}
                  </p>
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Mic className="h-3.5 w-3.5 shrink-0 text-accent" />
                    <div className="text-[12px] font-medium text-secondary">
                      {isLocalWhisper ? "Local speech-to-text (whisper.cpp)" : "Cloud speech-to-text (STT)"}
                    </div>
                    {isLocalWhisper ? (
                      <Badge tone={whisperStatus?.readiness.ready ? "success" : "warning"}>
                        Local · Offline
                      </Badge>
                    ) : (
                      sttKeyBadge(sttInfo)
                    )}
                  </div>
                  <p className="mt-1 max-w-[520px] text-[11px] leading-relaxed text-muted">{sttMeta.subtitle}</p>

                  <div className="mt-3 grid grid-cols-2 gap-3">
                    <label className="block">
                      <span className="mb-1 block text-[12px] font-medium text-secondary">Provider</span>
                      <Select
                        value={draft.stt_provider}
                        onChange={(value) => {
                          const provider = value as SttProvider;
                          setDraft((current) => ({
                            ...current,
                            stt_provider: provider,
                            // Cloud <-> local model namespaces stay isolated.
                            stt_model: normalizeSttModelForProvider(provider, current.stt_model),
                          }));
                          setSttKeyInput("");
                          setSttEnteringKey(false);
                          setSttClearConfirm(false);
                          setSttTestResult(null);
                          setArmedDeleteId(null);
                        }}
                      >
                        {STT_PROVIDERS.map((provider) => (
                          <option key={provider.id} value={provider.id}>{provider.label}</option>
                        ))}
                      </Select>
                    </label>
                    <label className="block">
                      <span className="mb-1 block text-[12px] font-medium text-secondary">Language mode</span>
                      <Select
                        value={draft.stt_language}
                        onChange={(value) =>
                          setDraft((current) => ({ ...current, stt_language: value as SttLanguage }))
                        }
                      >
                        {STT_LANGUAGES.map((language) => (
                          <option key={language.id} value={language.id}>{language.label}</option>
                        ))}
                      </Select>
                    </label>
                  </div>

                  <div className="mt-3 grid grid-cols-2 gap-3">
                    {isLocalWhisper ? (
                      <div className="block">
                        <span className="mb-1 block text-[12px] font-medium text-secondary">Active model</span>
                        <span className={`${inputClass} block truncate font-mono text-[12px] leading-5 text-secondary`}>
                          {draft.stt_model || "ggml-small.bin"}
                        </span>
                        <span className="mt-1 block text-[11px] text-muted">
                          Pick a model in the Offline model list below.
                        </span>
                      </div>
                    ) : (
                      <label className="block">
                        <span className="mb-1 block text-[12px] font-medium text-secondary">Model override</span>
                        <input
                          className={`${inputClass} font-mono`}
                          value={draft.stt_model}
                          onChange={(event) =>
                            setDraft((current) => ({ ...current, stt_model: event.target.value }))
                          }
                          placeholder={`Provider default (${sttMeta.defaultModel})`}
                        />
                      </label>
                    )}
                    {draft.stt_provider === "speechmatics" ? (
                      <label className="block">
                        <span className="mb-1 block text-[12px] font-medium text-secondary">Region</span>
                        <Select
                          value={draft.stt_speechmatics_region}
                          onChange={(value) =>
                            setDraft((current) => ({
                              ...current,
                              stt_speechmatics_region: value as SttRegion,
                            }))
                          }
                        >
                          {STT_REGIONS.map((region) => (
                            <option key={region.id} value={region.id}>{region.label}</option>
                          ))}
                        </Select>
                      </label>
                    ) : (
                      <label className="block">
                        <span className="mb-1 block text-[12px] font-medium text-secondary">Chunk size (minutes)</span>
                        <input
                          className={`${inputClass} max-w-[140px] font-mono`}
                          type="number"
                          min={5}
                          max={45}
                          value={draft.stt_chunk_minutes}
                          onChange={(event) =>
                            setDraft((current) => ({
                              ...current,
                              stt_chunk_minutes: Number.parseInt(event.target.value, 10) || 25,
                            }))
                          }
                        />
                      </label>
                    )}
                  </div>

                  {draft.stt_provider === "speechmatics" ? (
                    <label className="mt-3 block max-w-[180px]">
                      <span className="mb-1 block text-[12px] font-medium text-secondary">Chunk size (minutes)</span>
                      <input
                        className={`${inputClass} font-mono`}
                        type="number"
                        min={5}
                        max={45}
                        value={draft.stt_chunk_minutes}
                        onChange={(event) =>
                          setDraft((current) => ({
                            ...current,
                            stt_chunk_minutes: Number.parseInt(event.target.value, 10) || 25,
                          }))
                        }
                      />
                    </label>
                  ) : null}

                  <div className="mt-3 grid grid-cols-2 gap-3 rounded-lg border border-subtle bg-surface/50 p-3">
                    <Toggle
                      checked={draft.stt_diarize}
                      onChange={(value) => setDraft((current) => ({ ...current, stt_diarize: value }))}
                      label="Speaker diarization"
                      hint={
                        isLocalWhisper
                          ? "Local Whisper does not label speakers yet — speaker names stay empty in local transcripts."
                          : "Label speaker turns consistently across chunks."
                      }
                    />
                    <Toggle
                      checked={draft.stt_delete_temp_audio}
                      onChange={(value) =>
                        setDraft((current) => ({ ...current, stt_delete_temp_audio: value }))
                      }
                      label="Auto-delete temp audio"
                      hint="Completed runs remove voice chunks; partial runs keep them for resume."
                    />
                    {draft.stt_provider === "gemini" ? (
                      <div className="col-span-2 border-t border-subtle pt-3">
                        <Toggle
                          checked={draft.stt_reuse_gemini_ai_key}
                          onChange={(value) =>
                            setDraft((current) => ({ ...current, stt_reuse_gemini_ai_key: value }))
                          }
                          label="Reuse the Gemini AI key when no dedicated STT key is set"
                          hint="Uses an existing Gemini Provider Profile key from the DPAPI vault."
                        />
                      </div>
                    ) : null}
                  </div>

                  {isLocalWhisper ? (
                    <div className="mt-3 space-y-3 rounded-lg border border-subtle bg-surface/50 p-3">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <Cpu className="h-3.5 w-3.5 shrink-0 text-accent" />
                          <span className="text-[12px] font-semibold text-secondary">
                            Runtime &amp; hardware (whisper.cpp)
                          </span>
                          {whisperBinaryInstalled ? (
                            <Badge tone="success">
                              Installed: {whisperVariantInfo(whisperBinary?.variant ?? "").label}
                              {whisperBinary?.version ? ` · ${whisperBinary.version}` : ""}
                            </Badge>
                          ) : (
                            <Badge tone="warning">Not installed</Badge>
                          )}
                          {whisperStatus?.hardware ? (
                            <Badge tone="accent">
                              Recommended: {whisperVariantInfo(whisperStatus.hardware.recommended_variant).label}
                            </Badge>
                          ) : null}
                        </div>
                        <p className="mt-1 text-[11px] leading-relaxed text-muted">
                          {whisperStatus?.hardware
                            ? `${whisperStatus.hardware.cpu_threads} CPU threads${
                                whisperStatus.hardware.gpu_name
                                  ? ` · ${whisperStatus.hardware.gpu_name}${
                                      whisperStatus.hardware.cuda_version
                                        ? ` · CUDA ${whisperStatus.hardware.cuda_version}`
                                        : ""
                                    }`
                                  : " · No NVIDIA GPU detected"
                              }`
                            : "Checking hardware…"}
                        </p>
                        <div
                          className="mt-2 grid grid-cols-2 gap-2"
                          role="radiogroup"
                          aria-label="Whisper runtime variant"
                        >
                          {WHISPER_VARIANTS.map((variant) => (
                            <label
                              key={variant.id}
                              className="flex cursor-pointer items-center gap-2 rounded-md border border-subtle bg-input px-2.5 py-2 text-[12px] text-secondary"
                            >
                              <input
                                type="radio"
                                name="whisper-variant"
                                checked={selectedVariant === variant.id}
                                disabled={whisperBusy !== null}
                                onChange={() => {
                                  setSelectedVariant(variant.id);
                                  setDraft((current) => ({
                                    ...current,
                                    stt_whisper_variant: variant.id,
                                  }));
                                }}
                              />
                              <span className="font-medium text-ink">{variant.label}</span>
                              <span className="text-muted">{variant.sizeLabel}</span>
                            </label>
                          ))}
                        </div>
                        <p className="mt-1 text-[11px] text-muted">
                          {whisperVariantInfo(selectedVariant).blurb}
                        </p>
                        {whisperVariantWarning(selectedVariant) ? (
                          <p role="status" className="mt-1 text-[11px] font-medium text-warning">
                            {whisperVariantWarning(selectedVariant)}
                          </p>
                        ) : null}
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <Button
                            size="sm"
                            busy={whisperBusy === "binary"}
                            disabled={whisperBusy !== null || whisperBinaryMatches}
                            onClick={() => void installWhisperBinary()}
                          >
                            {whisperBinaryMatches
                              ? "Installed"
                              : whisperBinaryInstalled
                                ? "Switch Variant"
                                : "Install Runtime"}
                          </Button>
                          {whisperBusy !== null ? (
                            <Button size="sm" variant="ghost" onClick={() => void cancelWhisperDownload()}>
                              Cancel download
                            </Button>
                          ) : null}
                        </div>
                        {whisperBusy !== null || whisperMessage ? (
                          <div className="mt-2 space-y-1" aria-live="polite">
                            {whisperProgress !== null ? (
                              <progress
                                className="h-2 w-full"
                                max={100}
                                value={Math.round(whisperProgress * 100)}
                                aria-label="Whisper download progress"
                              />
                            ) : null}
                            {whisperMessage ? (
                              <p className="text-[11px] text-muted">{whisperMessage}</p>
                            ) : null}
                          </div>
                        ) : null}
                      </div>

                      <div>
                        <div className="text-[12px] font-semibold text-secondary">Offline model</div>
                        <p className="mt-0.5 text-[11px] text-muted">
                          Models live in data/models/whisper/ and are verified by SHA-256 before use.
                        </p>
                        <div className="mt-2 space-y-1.5">
                          {WHISPER_MODEL_CATALOG.map((entry) => {
                            const item =
                              whisperStatus?.models.find((model) => model.id === entry.id) ?? null;
                            const downloaded = Boolean(item?.downloaded);
                            const isActive = draft.stt_model === entry.file;
                            const busyThis =
                              whisperBusy === `model:${entry.id}` ||
                              whisperBusy === `delete:${entry.id}`;
                            return (
                              <div
                                key={entry.id}
                                className="flex flex-wrap items-center gap-2 rounded-md border border-subtle bg-input px-2.5 py-2"
                              >
                                <label className="flex min-w-0 flex-1 items-center gap-2">
                                  <input
                                    type="radio"
                                    name="whisper-model"
                                    checked={isActive}
                                    onChange={() =>
                                      setDraft((current) => ({
                                        ...current,
                                        stt_model: entry.file,
                                      }))
                                    }
                                    aria-label={`Use ${entry.file} as the active model`}
                                  />
                                  <span className="min-w-0">
                                    <span className="block truncate font-mono text-[12px] text-ink">
                                      {entry.file}
                                    </span>
                                    <span className="block text-[11px] text-muted">{entry.blurb}</span>
                                  </span>
                                </label>
                                <span className="text-[11px] text-muted">
                                  {formatWhisperSize(entry.sizeBytes)}
                                </span>
                                {isActive ? <Badge tone="accent">Active</Badge> : null}
                                {downloaded ? (
                                  <>
                                    <Badge tone="success">Downloaded</Badge>
                                    <Button
                                      size="sm"
                                      variant={armedDeleteId === entry.id ? "danger" : "ghost"}
                                      busy={whisperBusy === `delete:${entry.id}`}
                                      disabled={whisperBusy !== null && !busyThis}
                                      onClick={() => void deleteWhisperModel(entry.id)}
                                      icon={<Trash2 className="h-3.5 w-3.5 shrink-0" />}
                                    >
                                      {deleteButtonLabel(armedDeleteId, entry.id)}
                                    </Button>
                                  </>
                                ) : (
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    className="border border-subtle"
                                    busy={whisperBusy === `model:${entry.id}`}
                                    disabled={whisperBusy !== null && !busyThis}
                                    onClick={() => void downloadWhisperModel(entry.id)}
                                    icon={<Download className="h-3.5 w-3.5 shrink-0" />}
                                  >
                                    Download
                                  </Button>
                                )}
                              </div>
                            );
                          })}
                        </div>
                        {!whisperStatus ? (
                          <p className="mt-2 text-[11px] text-muted" role="status">
                            Checking local Whisper status…
                          </p>
                        ) : null}
                      </div>

                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-[12px] font-semibold text-secondary">Readiness</span>
                          {whisperItems.map((item) => (
                            <span key={item.key} className="inline-flex items-center gap-1">
                              {item.ok ? <CheckCircle2 className="h-3.5 w-3.5 text-success" /> : null}
                              <Badge tone={item.ok ? "success" : "warning"}>{item.label}</Badge>
                            </span>
                          ))}
                        </div>
                        {whisperItems
                          .filter((item) => !item.ok)
                          .map((item) => (
                            <p key={item.key} className="mt-1 text-[11px] text-warning">
                              {item.reason}
                            </p>
                          ))}
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          {!ffmpeg?.available ? (
                            <Button
                              size="sm"
                              variant="ghost"
                              className="border border-subtle"
                              busy={busy === "ffmpeg"}
                              onClick={() => void installFfmpeg()}
                            >
                              Install FFmpeg
                            </Button>
                          ) : null}
                          <Button
                            size="sm"
                            variant="ghost"
                            className="border border-subtle"
                            busy={sttTestBusy}
                            onClick={() => void testStt()}
                          >
                            Test Local Engine
                          </Button>
                          {sttTestResult ? (
                            <span role="status" aria-live="polite">
                              <Badge tone={sttTestResult.ok ? "success" : "warning"}>
                                {sttTestResult.ok ? "✓" : "×"} {sttTestResult.message}
                              </Badge>
                            </span>
                          ) : null}
                        </div>
                      </div>
                    </div>
                  ) : null}

                  <div className="mt-3 rounded-lg border border-subtle bg-surface/50 p-3">
                    <Toggle
                      checked={draft.auto_transcribe_no_caption}
                      onChange={(value) =>
                        setDraft((current) => ({
                          ...current,
                          auto_transcribe_no_caption: value,
                        }))
                      }
                      label="Auto-transcribe YouTube videos without captions"
                      hint="Falls back to the active STT provider when no caption track exists; videos with captions keep the fast caption path."
                    />
                  </div>

                  {!isLocalWhisper ? (
                  <div className="mt-3 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[12px] font-medium text-secondary">API key</span>
                      {sttInfo?.status === "configured" ? (
                        <Badge tone="success">
                          Configured{sttInfo.hint ? ` · ${sttInfo.hint}` : ""}
                        </Badge>
                      ) : null}
                      {sttInfo?.status === "reusing_ai_profile" ? (
                        <Badge tone="accent">
                          Reusing Gemini AI key{sttInfo.hint ? ` · ${sttInfo.hint}` : ""}
                        </Badge>
                      ) : null}
                      {sttInfo?.status === "locked_other_pc" ? (
                        <Badge tone="danger">Locked to another PC</Badge>
                      ) : null}
                    </div>
                    {sttInfo?.status === "locked_other_pc" ? (
                      <div className="rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[11.5px] leading-relaxed text-warning">
                        This key was encrypted for another Windows PC/user (DPAPI), so it cannot be
                        read here. Paste the key again to re-activate it.
                      </div>
                    ) : null}
                    {sttEnteringKey || !sttInfo || sttInfo.status === "missing" ? (
                      <div className="flex gap-2">
                        <input
                          className={inputClass}
                          type="password"
                          autoComplete="off"
                          value={sttKeyInput}
                          onChange={(event) => setSttKeyInput(event.target.value)}
                          placeholder="Paste STT API key…"
                        />
                        <Button
                          size="sm"
                          busy={busy === "stt-key"}
                          disabled={!sttKeyInput.trim()}
                          icon={<KeyRound className="h-3.5 w-3.5 shrink-0" />}
                          onClick={() => void saveSttKey()}
                        >
                          Save Key
                        </Button>
                        {sttEnteringKey ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              setSttEnteringKey(false);
                              setSttKeyInput("");
                            }}
                          >
                            Cancel
                          </Button>
                        ) : null}
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-center gap-2">
                        <Button size="sm" variant="ghost" onClick={() => setSttEnteringKey(true)}>
                          Replace
                        </Button>
                        <Button
                          size="sm"
                          variant={sttClearConfirm ? "danger" : "ghost"}
                          busy={busy === "stt-key"}
                          onClick={() => void clearSttKey()}
                        >
                          {sttClearConfirm ? "Confirm clear key" : "Clear"}
                        </Button>
                      </div>
                    )}
                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        size="sm"
                        variant="ghost"
                        className="border border-subtle"
                        busy={sttTestBusy}
                        onClick={() => void testStt()}
                      >
                        Test Connection
                      </Button>
                      {sttTestResult ? (
                        <span role="status" aria-live="polite">
                          <Badge tone={sttTestResult.ok ? "success" : "warning"}>
                            {sttTestResult.ok ? "✓" : "×"} {sttTestResult.message}
                          </Badge>
                        </span>
                      ) : null}
                    </div>
                    <p className="text-[11px] text-muted">
                      Keys are encrypted at rest with Windows DPAPI and can never be viewed again —
                      Replace or Clear only. A locked key is never sent to the frontend.
                    </p>
                  </div>
                  ) : null}
                </div>
                <div>
                  <h4 className="text-[13px] font-semibold text-ink">Captions & archive</h4>
                  <p className="mt-1 text-[12px] text-muted">Sequential fetching, hard cap 10, native-language captions only.</p>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Min cooldown (sec)</span>
                    <input
                      className={`${inputClass} font-mono`}
                      type="number"
                      min={1}
                      value={draft.cooldown_min_sec}
                      onChange={(event) => setNumber("cooldown_min_sec", event.target.value)}
                    />
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Max cooldown (sec)</span>
                    <input
                      className={`${inputClass} font-mono`}
                      type="number"
                      min={1}
                      value={draft.cooldown_max_sec}
                      onChange={(event) => setNumber("cooldown_max_sec", event.target.value)}
                    />
                  </label>
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <Toggle
                    checked={draft.use_archive}
                    onChange={(value) => setDraft((current) => ({ ...current, use_archive: value }))}
                    label="Skip already downloaded videos"
                    hint={`Archived: ${archiveCount} video${archiveCount === 1 ? "" : "s"}`}
                  />
                  <div className="mt-2 flex items-center gap-2">
                    <Button size="sm" onClick={() => bridge.open_archive_file()}>
                      Open archive.txt
                    </Button>
                    <Button
                      size="sm"
                      variant={clearConfirm ? "danger" : "ghost"}
                      busy={busy === "archive"}
                      onClick={clearArchive}
                    >
                      {clearConfirm ? "Confirm clear archive" : "Clear Archive"}
                    </Button>
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-lg border border-subtle bg-input p-3">
                    <Toggle
                      checked={draft.strip_non_speech}
                      onChange={(value) => setDraft((current) => ({ ...current, strip_non_speech: value }))}
                      label="Strip [Music] and [Applause]"
                    />
                  </div>
                  <label className="block rounded-lg border border-subtle bg-input p-3">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Paragraph pause (sec)</span>
                    <input
                      className={`${inputClass} max-w-[120px] font-mono`}
                      type="number"
                      step="0.1"
                      min={0}
                      value={draft.paragraph_pause_sec}
                      onChange={(event) => setNumber("paragraph_pause_sec", event.target.value)}
                    />
                  </label>
                </div>
                <label className="block">
                  <span className="mb-1 block text-[12px] font-medium text-secondary">Cookies path</span>
                  <div className="flex gap-2">
                    <input
                      className={`${inputClass} font-mono`}
                      value={draft.cookies_path}
                      onChange={(event) =>
                        setDraft((current) => ({ ...current, cookies_path: event.target.value }))
                      }
                      placeholder="Optional cookies.txt"
                    />
                    <Button size="sm" onClick={browseCookies}>
                      Browse
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setDraft((current) => ({ ...current, cookies_path: "" }))}
                    >
                      Clear
                    </Button>
                  </div>
                </label>
                <label className="block">
                  <span className="mb-1 block text-[12px] font-medium text-secondary">Output folder</span>
                  <input
                    className={`${inputClass} font-mono`}
                    value={draft.output_dir}
                    onChange={(event) =>
                      setDraft((current) => ({ ...current, output_dir: event.target.value }))
                    }
                  />
                </label>
                <div className="rounded-lg border border-subtle bg-input px-3 py-2 text-[11.5px] text-muted">
                  Batch cap is hard-limited to <span className="font-mono text-ink">10</span> new videos per run. Settings are
                  snapshotted when a batch starts.
                </div>
              </div>
            ) : null}

            {section === "presets" ? (
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-[14px] font-semibold text-ink">Prompt presets</h3>
                    <p className="mt-1 text-[12px] text-muted">Five built-ins; edits are preserved across upgrades.</p>
                  </div>
                  <Button size="sm" variant="ghost" onClick={resetAll}>
                    Reset All
                  </Button>
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  {presets.map((preset) => (
                    <button
                      key={preset.id}
                      onClick={() => setPresetId(preset.id)}
                      className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-2 text-left text-[12px] transition-colors duration-150 ${
                        presetId === preset.id
                          ? "border-accent/40 bg-accent-soft text-ink"
                          : "border-subtle bg-input text-secondary hover:text-ink"
                      }`}
                    >
                      <span className="truncate">{preset.name}</span>
                      {preset.customized ? <Badge tone="warning">Custom</Badge> : null}
                    </button>
                  ))}
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Preset name</span>
                    <input
                      className={inputClass}
                      value={presetName}
                      onChange={(event) => setPresetName(event.target.value)}
                    />
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">File tag</span>
                    <input
                      className={`${inputClass} font-mono`}
                      value={presetTag}
                      onChange={(event) => setPresetTag(event.target.value)}
                    />
                  </label>
                </div>
                <textarea
                  value={promptText}
                  onChange={(event) => setPromptText(event.target.value)}
                  className="h-[128px] w-full resize-none rounded-lg border border-subtle bg-input px-3 py-2 font-mono text-[11.5px] leading-relaxed text-ink focus:border-accent focus:outline-none xl:h-[220px]"
                  spellCheck={false}
                />
                <div className="flex items-center gap-2">
                  <Button size="sm" busy={busy === "prompt"} onClick={savePrompt}>
                    Save Prompt
                  </Button>
                  <Button size="sm" variant="ghost" onClick={resetPrompt}>
                    Reset Default
                  </Button>
                  <span className="ml-auto text-[11px] text-muted">
                    {presetDirty ? "Unsaved prompt edits" : "Saved"}
                  </span>
                </div>
              </div>
            ) : null}

            {section === "engine" ? (
              <div className="space-y-4">
                <div>
                  <h3 className="text-[14px] font-semibold text-ink">Engine & appearance</h3>
                  <p className="mt-1 text-[12px] text-muted">Portable maintenance and theme selection.</p>
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <div className="text-[12px] font-medium text-secondary">yt-dlp version</div>
                      <div className="mt-0.5 font-mono text-[13px] text-ink tabular-nums">{ytdlpVersion}</div>
                    </div>
                    <Button size="sm" busy={busy === "update"} icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={updateEngine}>
                      Check & Update
                    </Button>
                  </div>
                  {updateStatus ? <div className="mt-2 text-[11.5px] text-muted">{updateStatus}</div> : null}
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <div className="text-[12px] font-medium text-secondary">Audio Engine (ffmpeg)</div>
                        {ffmpegBadge(ffmpeg)}
                      </div>
                      <div className="mt-0.5 font-mono text-[13px] text-ink tabular-nums">
                        {ffmpeg
                          ? ffmpeg.available
                            ? `ffmpeg ${ffmpeg.version || "unknown"}`
                            : "ffmpeg not found"
                          : "Checking…"}
                      </div>
                      <p className="mt-1 max-w-[430px] text-[11px] leading-relaxed text-muted">
                        {ffmpeg?.available
                          ? ffmpeg.path
                          : "On-demand sidecar for meeting and local media transcription. Installs into bin/ and is never bundled in the portable ZIP."}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      className="shrink-0 whitespace-nowrap"
                      busy={busy === "ffmpeg"}
                      disabled={ffmpeg ? !ffmpeg.can_install : false}
                      icon={<Download className="h-3.5 w-3.5 shrink-0" />}
                      onClick={() => void installFfmpeg()}
                    >
                      {ffmpeg?.available ? "Reinstall" : "Download Audio Engine"}
                    </Button>
                  </div>
                  {ffmpegMessage ? (
                    <div role="status" aria-live="polite" className="mt-2 text-[11.5px] text-muted">
                      {ffmpegMessage}
                    </div>
                  ) : null}
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="text-[12px] font-medium text-secondary">App Updates</div>
                      <div className="mt-0.5 font-mono text-[13px] text-ink tabular-nums">
                        YTTranscript v{appVersion || "…"}
                      </div>
                      <p className="mt-1 max-w-[430px] text-[11px] leading-relaxed text-muted">
                        Checks GitHub Releases for a newer version. Nothing is downloaded or
                        installed automatically — the release page opens in your browser.
                      </p>
                    </div>
                    <Button
                      size="sm"
                      className="shrink-0 whitespace-nowrap"
                      busy={busy === "app-update"}
                      icon={<RefreshCw className="h-3.5 w-3.5 shrink-0" />}
                      onClick={() => void checkAppUpdate()}
                    >
                      Check for Updates
                    </Button>
                  </div>
                  <div className="mt-3">
                    <Toggle
                      checked={draft.app_update_check_on_startup}
                      onChange={(value) =>
                        setDraft((current) => ({ ...current, app_update_check_on_startup: value }))
                      }
                      label="Check for updates on startup"
                      hint="Silent when offline; dismissing a version hides its banner until a newer one ships."
                    />
                  </div>
                  {appUpdateResult ? (
                    <div role="status" aria-live="polite" className="mt-3 space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        {appUpdateResult.status === "update_available" ? (
                          <Badge tone="accent">Update available: v{appUpdateResult.latest_version}</Badge>
                        ) : appUpdateResult.status === "up_to_date" ? (
                          <Badge tone="success">Up to date</Badge>
                        ) : (
                          <Badge tone="warning">Check failed</Badge>
                        )}
                        <span className="text-[11.5px] text-muted">{appUpdateResult.message}</span>
                      </div>
                      {appUpdateResult.release_notes_excerpt ? (
                        <p className="line-clamp-3 text-[11.5px] leading-relaxed text-secondary">
                          {appUpdateResult.release_notes_excerpt}
                        </p>
                      ) : null}
                      {appUpdateResult.status === "update_available" && appUpdateResult.release_url ? (
                        <Button size="sm" variant="ghost" className="border border-subtle" onClick={() => void openAppRelease()}>
                          View GitHub release
                        </Button>
                      ) : null}
                    </div>
                  ) : (
                    <p className="mt-2 text-[11.5px] text-muted">Not checked yet this session.</p>
                  )}
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="mb-2 text-[12px] font-medium text-secondary">Theme</div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => onThemeChange("dark")}
                      className={`flex flex-1 items-center justify-center gap-2 rounded-lg border px-3 py-2 text-[12px] ${
                        theme === "dark" ? "border-accent/40 bg-accent-soft text-accent" : "border-subtle text-secondary"
                      }`}
                    >
                      <Moon className="h-3.5 w-3.5" /> Dark
                    </button>
                    <button
                      onClick={() => onThemeChange("light")}
                      className={`flex flex-1 items-center justify-center gap-2 rounded-lg border px-3 py-2 text-[12px] ${
                        theme === "light" ? "border-accent/40 bg-accent-soft text-accent" : "border-subtle text-secondary"
                      }`}
                    >
                      <Sun className="h-3.5 w-3.5" /> Light
                    </button>
                  </div>
                </div>
                <div className="rounded-lg border border-subtle bg-input px-3 py-2.5 text-[11.5px] leading-relaxed text-muted">
                  WebView2 profile and cache live in <span className="font-mono text-ink">data/webview</span> beside the executable.
                  Config, prompts, archive, output and <span className="font-mono text-ink">error.log</span> never touch
                  %APPDATA%, LocalAppData, ProgramData or the registry.
                </div>
              </div>
            ) : null}

            {section === "exports" ? (
              <div className="space-y-4">
                <div>
                  <h3 className="text-[14px] font-semibold text-ink">Exports</h3>
                  <p className="mt-1 text-[12px] text-muted">
                    Send finished summaries to Obsidian or Notion. Export settings save with
                    Save Settings; the Notion token saves immediately and securely on its own.
                  </p>
                </div>

                <div className="space-y-3 rounded-lg border border-subtle bg-input p-3">
                  <div>
                    <div className="text-[12px] font-medium text-secondary">Obsidian Vault</div>
                    <p className="mt-0.5 text-[11px] leading-relaxed text-muted">
                      One Markdown note per summary with YAML frontmatter; referenced images are
                      copied into the subfolder&apos;s <span className="font-mono">assets</span> folder.
                    </p>
                  </div>
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Vault folder</span>
                    <div className="flex gap-2">
                      <input
                        className={`${inputClass} font-mono`}
                        value={draft.obsidian_vault_dir}
                        onChange={(event) =>
                          setDraft((current) => ({ ...current, obsidian_vault_dir: event.target.value }))
                        }
                        placeholder="Pick your Obsidian vault folder"
                      />
                      <Button size="sm" className="whitespace-nowrap" onClick={() => void browseObsidianVault()}>
                        Browse
                      </Button>
                    </div>
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Subfolder inside the vault</span>
                    <input
                      className={`${inputClass} font-mono max-w-[260px]`}
                      value={draft.obsidian_subfolder}
                      onChange={(event) =>
                        setDraft((current) => ({ ...current, obsidian_subfolder: event.target.value }))
                      }
                      placeholder="YTTranscript"
                    />
                  </label>
                  <Toggle
                    checked={draft.obsidian_auto_export}
                    onChange={(value) =>
                      setDraft((current) => ({ ...current, obsidian_auto_export: value }))
                    }
                    label="Auto-export summaries to Obsidian"
                    hint="Runs after each successful summary; a vault problem warns without failing the summary."
                  />
                </div>

                <div className="space-y-3 rounded-lg border border-subtle bg-input p-3">
                  <div>
                    <div className="text-[12px] font-medium text-secondary">Notion</div>
                    <p className="mt-0.5 text-[11px] leading-relaxed text-muted">
                      Creates a page under a shared parent Page or Database. Give the integration
                      access to that parent in Notion first.
                    </p>
                  </div>
                  <div className="grid grid-cols-[1fr_170px] gap-3">
                    <label className="block">
                      <span className="mb-1 block text-[12px] font-medium text-secondary">Parent ID</span>
                      <input
                        className={`${inputClass} font-mono`}
                        value={draft.notion_parent_id}
                        onChange={(event) =>
                          setDraft((current) => ({ ...current, notion_parent_id: event.target.value }))
                        }
                        placeholder="Page or Database ID (or paste its URL)"
                      />
                    </label>
                    <label className="block">
                      <span className="mb-1 block text-[12px] font-medium text-secondary">Parent type</span>
                      <Select
                        value={draft.notion_parent_type}
                        onChange={(value) =>
                          setDraft((current) => ({
                            ...current,
                            notion_parent_type: value as NotionParentType,
                          }))
                        }
                      >
                        <option value="page">Page</option>
                        <option value="database">Database</option>
                      </Select>
                    </label>
                  </div>

                  <div className="space-y-2">
                    <span className="block text-[12px] font-medium text-secondary">Integration Token</span>
                    {draft.notion_token_status === "locked_other_pc" ? (
                      <div className="rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[11.5px] leading-relaxed text-warning">
                        This token was encrypted for another Windows PC/user (DPAPI), so it cannot
                        be read here. Paste it again to re-activate it.
                      </div>
                    ) : null}
                    {enteringNotionToken || draft.notion_token_status !== "configured" ? (
                      <div className="flex gap-2">
                        <input
                          className={inputClass}
                          type="password"
                          autoComplete="off"
                          value={notionTokenInput}
                          onChange={(event) => setNotionTokenInput(event.target.value)}
                          placeholder="Paste Notion integration token…"
                        />
                        <Button
                          size="sm"
                          busy={busy === "notion-token"}
                          disabled={!notionTokenInput.trim()}
                          icon={<KeyRound className="h-3.5 w-3.5" />}
                          onClick={() => void saveNotionToken()}
                        >
                          Save Token
                        </Button>
                        {enteringNotionToken && draft.notion_token_status === "configured" ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              setEnteringNotionToken(false);
                              setNotionTokenInput("");
                            }}
                          >
                            Cancel
                          </Button>
                        ) : null}
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone="success">
                          Configured{draft.notion_token_hint ? ` · ${draft.notion_token_hint}` : ""}
                        </Badge>
                        <Button size="sm" variant="ghost" onClick={() => setEnteringNotionToken(true)}>
                          Replace
                        </Button>
                        <Button
                          size="sm"
                          variant={notionClearConfirm ? "danger" : "ghost"}
                          busy={busy === "notion-token"}
                          onClick={() => void clearNotionToken()}
                        >
                          {notionClearConfirm ? "Confirm clear token" : "Clear"}
                        </Button>
                      </div>
                    )}
                    <p className="text-[11px] text-muted">
                      Stored only in the encrypted DPAPI vault — never in config.json and never
                      shown again. Replace or Clear only.
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <Button size="sm" busy={busy === "notion-test"} onClick={() => void testNotionConnection()}>
                      Test Connection
                    </Button>
                    {notionConnection ? (
                      <span role="status" aria-live="polite">
                        <Badge tone="muted">{notionConnection}</Badge>
                      </span>
                    ) : null}
                  </div>
                  <Toggle
                    checked={draft.notion_auto_export}
                    onChange={(value) =>
                      setDraft((current) => ({ ...current, notion_auto_export: value }))
                    }
                    label="Auto-export summaries to Notion"
                    hint="Runs after each successful summary; an offline or rate-limited export warns without failing the summary."
                  />
                </div>
              </div>
            ) : null}
          </div>
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-subtle px-5 py-3">
          <span className="text-[11.5px] text-muted">{dirty ? "Unsaved changes" : "All settings saved"}</span>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="ghost" onClick={onClose}>
              Close
            </Button>
            <Button
              variant={section === "ai" ? "secondary" : "primary"}
              size="sm"
              busy={busy === "save"}
              onClick={saveSettings}
            >
              Save Settings
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
