import { useEffect, useState, type Dispatch, type MutableRefObject, type SetStateAction } from "react";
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
import type {
  Config,
  FfmpegStatus,
  SttKeyInfo,
  SttKeyStatuses,
  SttLanguage,
  SttProvider,
  SttReadinessMap,
  SttRegion,
  WhisperStatusPayload,
  WhisperVariant,
} from "../../lib/types";
import { Badge, Button, Select, Toggle, inputClass } from "../../components/ui";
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
} from "../settingsWhisperLocal";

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

const NUMBER_KEYS = [
  "cooldown_min_sec",
  "cooldown_max_sec",
  "paragraph_pause_sec",
  "ai_chunk_char_limit",
  "max_batch_size",
] as const;

export type SttFlushResult =
  | { readiness?: SttReadinessMap; keySaved: boolean }
  | { error: true }
  | null;

type TranscriptionSectionProps = {
  config: Config;
  draft: Config;
  setDraft: Dispatch<SetStateAction<Config>>;
  ffmpegAvailable: boolean;
  ffmpeg: FfmpegStatus | null;
  ffmpegBusy: boolean;
  installFfmpeg: () => void;
  archiveCount: number;
  onArchiveChanged: (count: number) => void;
  sttKeyStatuses?: SttKeyStatuses;
  onWhisperStatusChange?: (status: WhisperStatusPayload) => void;
  onSaved: (config: Config, readiness?: SttReadinessMap) => void;
  onToast: (message: string) => void;
  sttFlushRef: MutableRefObject<(() => Promise<SttFlushResult>) | null>;
  onDirtyChange: (dirty: boolean) => void;
};

export function TranscriptionSection({
  config,
  draft,
  setDraft,
  ffmpegAvailable,
  ffmpeg,
  ffmpegBusy,
  installFfmpeg,
  archiveCount,
  onArchiveChanged,
  sttKeyStatuses,
  onWhisperStatusChange,
  onSaved,
  onToast,
  sttFlushRef,
  onDirtyChange,
}: TranscriptionSectionProps) {
  const bridge = getBridge();

  const setNumber = (key: (typeof NUMBER_KEYS)[number], value: string) => {
    const parsed = key === "paragraph_pause_sec" ? Number.parseFloat(value) : Number.parseInt(value, 10);
    setDraft((current) => ({ ...current, [key]: Number.isFinite(parsed) ? parsed : 0 }));
  };
  const [clearConfirm, setClearConfirm] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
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

  const sttInfo = sttStatuses?.[draft.stt_provider];
  const sttMeta = STT_PROVIDERS.find((provider) => provider.id === draft.stt_provider) ?? STT_PROVIDERS[0];
  const isLocalWhisper = draft.stt_provider === "whisper_local";
  const whisperBinary = whisperStatus?.binary ?? null;
  const whisperBinaryInstalled = Boolean(whisperBinary?.available);
  const whisperBinaryMatches =
    whisperBinaryInstalled && whisperBinary?.variant === selectedVariant;
  const whisperItems = readinessItems(
    whisperStatus,
    ffmpegAvailable,
    draft.stt_model,
  );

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

  const sttDirty = Boolean(sttKeyInput.trim());
  useEffect(() => {
    onDirtyChange(sttDirty);
  }, [sttDirty, onDirtyChange]);

  // Footer Save flush: a staged STT key must never be silently dropped.
  useEffect(() => {
    sttFlushRef.current = async (): Promise<SttFlushResult> => {
      if (!sttKeyInput.trim()) return null;
      const keyResult = await bridge.set_stt_api_key(draft.stt_provider, sttKeyInput);
      if (!keyResult.ok || !keyResult.data) {
        onToast(keyResult.error ?? "Could not save the STT API key");
        return { error: true };
      }
      setSttStatuses(keyResult.data.stt_key_statuses);
      setSttKeyInput("");
      setSttEnteringKey(false);
      setSttClearConfirm(false);
      setSttTestResult(null);
      return { readiness: keyResult.data.stt_readiness, keySaved: true };
    };
  });
  useEffect(() => {
    return () => {
      sttFlushRef.current = null;
    };
  }, [sttFlushRef]);

  return (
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
                        aria-label="Provider"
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
                        options={STT_PROVIDERS.map((provider) => ({
                          value: provider.id,
                          label: provider.label,
                        }))}
                      />
                    </label>
                    <label className="block">
                      <span className="mb-1 block text-[12px] font-medium text-secondary">Language mode</span>
                      <Select
                        aria-label="Language mode"
                        value={draft.stt_language}
                        onChange={(value) =>
                          setDraft((current) => ({ ...current, stt_language: value as SttLanguage }))
                        }
                        options={STT_LANGUAGES.map((language) => ({
                          value: language.id,
                          label: language.label,
                        }))}
                      />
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
                          aria-label="Region"
                          value={draft.stt_speechmatics_region}
                          onChange={(value) =>
                            setDraft((current) => ({
                              ...current,
                              stt_speechmatics_region: value as SttRegion,
                            }))
                          }
                          options={STT_REGIONS.map((region) => ({
                            value: region.id,
                            label: region.label,
                          }))}
                        />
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
                              busy={ffmpegBusy}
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
                      <div className="rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[12px] leading-relaxed text-warning">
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
                <div className="rounded-lg border border-subtle bg-input px-3 py-2 text-[12px] text-muted">
                  Batch cap is hard-limited to <span className="font-mono text-ink">10</span> new videos per run. Settings are
                  snapshotted when a batch starts.
                </div>
              </div>
  );
}
