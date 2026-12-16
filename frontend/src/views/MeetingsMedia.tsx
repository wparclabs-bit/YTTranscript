import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  AudioLines,
  CheckCircle2,
  FileAudio,
  Mic,
  Radio,
  Sparkles,
  Wrench,
  X,
} from "lucide-react";
import { getBridge } from "../lib/bridge";
import { useI18n } from "../lib/I18nContext";
import { localizeWhisperMissingReason } from "../lib/i18n";
import type {
  Bootstrap,
  JobState,
  MediaFileInfo,
  MediaMode,
  MeetingsTab,
  RecorderStatus,
  SettingsSection,
  SttKeyStatus,
} from "../lib/types";
import { Badge, Button, IconButton, SectionHeading, Select, Toggle, inputClass } from "../components/ui";
import { firstMissingReason, readinessItems } from "./settingsWhisperLocal";
import { LiveRecorderPanel } from "./LiveRecorderPanel";

type MeetingsMediaProps = {
  bootstrap: Bootstrap;
  job: JobState | null;
  tab: MeetingsTab;
  onTabChange: (tab: MeetingsTab) => void;
  recorderStatus: RecorderStatus | null;
  onRecorderStatus: (status: RecorderStatus) => void;
  onRecoverableChange?: (count: number) => void;
  onJobStarted: () => void;
  onOpenSettings: (section: SettingsSection) => void;
  onToast: (message: string) => void;
};

const MODE_COPY: Record<MediaMode, { labelKey: string; hintKey: string; folder: string }> = {
  meeting: {
    labelKey: "meetings.modeMeetingLabel",
    hintKey: "meetings.modeMeetingHint",
    folder: "Output/_Meetings/<YYYY-MM-DD_Title>/",
  },
  local_media: {
    labelKey: "meetings.modeLocalLabel",
    hintKey: "meetings.modeLocalHint",
    folder: "Output/_LocalMedia/<Title>/",
  },
};

const VIDEO_EXTENSIONS = new Set([".mp4", ".mkv", ".webm", ".mov"]);
const DIRECT_LIMIT_BYTES = 18 * 1024 * 1024;

function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "0 B";
  if (value >= 1024 * 1024 * 1024) return `${(value / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  if (value >= 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(1)} MB`;
  if (value >= 1024) return `${(value / 1024).toFixed(0)} KB`;
  return `${Math.round(value)} B`;
}

function sttBadgeTone(status: SttKeyStatus | undefined) {
  if (status === "configured" || status === "reusing_ai_profile") return "success" as const;
  if (status === "locked_other_pc") return "danger" as const;
  return "warning" as const;
}

export function MeetingsMedia({
  bootstrap,
  job,
  tab,
  recorderStatus,
  onRecorderStatus,
  onRecoverableChange,
  onJobStarted,
  onOpenSettings,
  onToast,
}: MeetingsMediaProps) {
  const bridge = getBridge();
  const caps = bridge.capabilities;
  // M1.4: without system-audio capture the Live Recorder tab falls back
  // to Import File (desktop default is unaffected).
  const effectiveTab = tab === "live" && !caps.can_record_system_audio ? "import" : tab;
  const { lang, t, formatError } = useI18n();
  const [mode, setMode] = useState<MediaMode>("meeting");
  const [file, setFile] = useState<MediaFileInfo | null>(null);
  const [title, setTitle] = useState("");
  const [participants, setParticipants] = useState("");
  const [presetId, setPresetId] = useState("meeting_mom");
  const [autoSummarize, setAutoSummarize] = useState(true);
  const [busy, setBusy] = useState(false);
  const [picking, setPicking] = useState(false);

  const cfg = bootstrap.config;
  const sttProvider = cfg.stt_provider;
  const sttReadiness = bootstrap.stt_readiness?.[sttProvider];
  const sttInfo = bootstrap.stt_key_statuses?.[sttProvider];
  // Pre-flight consumes the boolean-only readiness payload (never a hint).
  const sttReady = sttReadiness
    ? sttReadiness.ready
    : sttInfo?.status === "configured" || sttInfo?.status === "reusing_ai_profile";
  const isLocalWhisper = sttProvider === "whisper_local";
  const sttState = isLocalWhisper
    ? sttReadiness?.ready
      ? { label: t("meetings.localWhisperReady"), tone: "success" as const }
      : { label: t("meetings.localWhisperNotReady"), tone: "warning" as const }
    : sttReadiness
      ? sttReadiness.ready
        ? {
            label: t(sttReadiness.reused_from_ai ? "meetings.keyReused" : "meetings.keyReady"),
            tone: "success" as const,
          }
        : sttReadiness.locked
          ? { label: t("meetings.keyLocked"), tone: "danger" as const }
          : { label: t("meetings.keyMissing"), tone: "warning" as const }
      : {
          label: t(
            sttInfo?.status === "configured"
              ? "meetings.keyConfigured"
              : sttInfo?.status === "reusing_ai_profile"
                ? "meetings.keyReused"
                : sttInfo?.status === "locked_other_pc"
                  ? "meetings.keyLocked"
                  : "meetings.keyMissing",
          ),
          tone: sttBadgeTone(sttInfo?.status),
        };
  const ffmpegAvailable = Boolean(bootstrap.ffmpeg_status?.available);
  const whisperMissingReasonRaw = isLocalWhisper
    ? bootstrap.whisper_status
      ? firstMissingReason(readinessItems(bootstrap.whisper_status, ffmpegAvailable))
      : null
    : null;
  const whisperMissingReason = localizeWhisperMissingReason(whisperMissingReasonRaw, lang);
  const ffmpegLabel = ffmpegAvailable
    ? bootstrap.ffmpeg_status?.source === "system_path"
      ? t("meetings.systemPath")
      : t("meetings.installed")
    : t("meetings.notInstalled");
  const jobActive = Boolean(job && ["running", "paused", "cancelling"].includes(job.status));

  const needsEngine = useMemo(() => {
    if (!file || ffmpegAvailable) return false;
    return VIDEO_EXTENSIONS.has(file.ext) || file.size_bytes > DIRECT_LIMIT_BYTES;
  }, [ffmpegAvailable, file]);

  useEffect(() => {
    if (mode === "meeting") {
      setPresetId("meeting_mom");
    } else if (presetId === "meeting_mom") {
      setPresetId(cfg.ai_selected_preset || "exhaustive");
    }
    // Only react to the mode switch; the user's later preset choice is kept.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode]);

  const chooseFile = async () => {
    setPicking(true);
    const result = await bridge.pick_media_file();
    setPicking(false);
    if (!result.ok) {
      onToast(formatError(result, t("meetings.pickerFailed")));
      return;
    }
    if (!result.data) return;
    setFile(result.data);
    setTitle(result.data.title);
  };

  const clearFile = () => {
    setFile(null);
    setTitle("");
  };

  const start = async () => {
    if (!file) {
      onToast(t("meetings.chooseFileFirst"));
      return;
    }
    setBusy(true);
    const result = await bridge.start_media_job({
      file_path: file.path,
      mode,
      title: title.trim() || file.title,
      participants: mode === "meeting" ? participants.trim() : "",
      preset_id: presetId,
      auto_summarize: autoSummarize,
    });
    setBusy(false);
    if (!result.ok) {
      onToast(formatError(result, t("meetings.mediaJobFailed")));
      return;
    }
    onToast(
      autoSummarize
        ? t("meetings.transcribingSummarizing")
        : t("meetings.transcribingOnlyToast"),
    );
    onJobStarted();
  };

  const presetOptions = bootstrap.presets.filter(
    (preset) => mode === "meeting" || preset.id !== "meeting_mom",
  );

  return (
    <div
      className={`mx-auto w-full px-8 py-6 ${
        effectiveTab === "live" ? "max-w-[1080px]" : "max-w-[980px]"
      }`}
    >
      <SectionHeading
        title={effectiveTab === "live" ? t("meetings.liveTitle") : t("meetings.importTitle")}
        description={effectiveTab === "live" ? t("meetings.liveDesc") : t("meetings.importDesc")}
      />

      {effectiveTab === "live" ? (
        <LiveRecorderPanel
          bootstrap={bootstrap}
          job={job}
          recorderStatus={recorderStatus}
          onRecorderStatus={onRecorderStatus}
          onRecoverableChange={onRecoverableChange}
          onOpenSettings={onOpenSettings}
          onToast={onToast}
        />
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div
              role="group"
              aria-label={t("meetings.intakeModeAria")}
              className="inline-flex shrink-0 rounded-lg border border-subtle bg-input p-1"
            >
              {(Object.keys(MODE_COPY) as MediaMode[]).map((value) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={mode === value}
                  onClick={() => setMode(value)}
                  className={`rounded-md px-3 py-1.5 text-[12px] font-medium transition-colors duration-150 ${
                    mode === value
                      ? "bg-surface text-ink shadow-sm"
                      : "text-muted hover:text-ink"
                  }`}
                >
                  {t(MODE_COPY[value].labelKey)}
                </button>
              ))}
            </div>
            <span className="text-[12px] text-muted">{t(MODE_COPY[mode].hintKey)}</span>
          </div>

          <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
        <div className="space-y-4">
          <div className="rounded-xl border border-subtle bg-surface p-5">
            <h3 className="text-[13px] font-semibold text-ink">{t("meetings.audioVideoFile")}</h3>
            <p className="mt-1 text-[12px] leading-relaxed text-muted">
              {t(MODE_COPY[mode].hintKey)} {t("meetings.pickOneHint")}
            </p>
            <p className="mt-2 font-mono text-[11px] leading-relaxed text-muted">
              MP3 · M4A · WAV · MP4 · MKV · WEBM · MOV · OGG · OPUS · FLAC
            </p>

            {file ? (
              <div className="mt-4 flex items-center gap-3 rounded-lg border border-subtle bg-input px-3 py-3">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent-text">
                  <FileAudio className="h-4 w-4" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[13px] font-medium text-ink" title={file.path}>
                    {file.name}
                  </div>
                  <div className="mt-0.5 truncate font-mono text-[11px] text-muted">
                    {formatBytes(file.size_bytes)} · {file.ext.toUpperCase().replace(".", "")}
                  </div>
                </div>
                <IconButton label={t("meetings.clearFile")} onClick={clearFile} disabled={busy || jobActive}>
                  <X className="h-3.5 w-3.5" />
                </IconButton>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => void chooseFile()}
                disabled={picking || busy || jobActive}
                className="mt-4 flex w-full flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-strong bg-surface/60 px-4 py-8 text-center transition-colors duration-150 hover:border-accent/60 hover:bg-hover/40 disabled:cursor-not-allowed disabled:opacity-60"
              >
                <span className="flex h-10 w-10 items-center justify-center rounded-full bg-accent-soft text-accent-text">
                  <AudioLines className="h-5 w-5" />
                </span>
                <span className="text-[13px] font-medium text-ink">
                  {picking ? t("meetings.openingPicker") : t("meetings.chooseFile")}
                </span>
                <span className="text-[12px] text-muted">{t("meetings.nativeDialogHint")}</span>
              </button>
            )}

            {file ? (
              <div className="mt-3">
                <Button
                  size="sm"
                  variant="ghost"
                  icon={<Mic className="h-3.5 w-3.5" />}
                  onClick={() => void chooseFile()}
                  disabled={picking || busy || jobActive}
                >
                  {t("meetings.changeFile")}
                </Button>
              </div>
            ) : null}
            <p className="mt-3 text-[12px] leading-relaxed text-muted">{t("meetings.audioLeaves")}</p>
          </div>

          <div className="rounded-xl border border-subtle bg-surface p-5">
            <h3 className="text-[13px] font-semibold text-ink">{t("meetings.documentDetails")}</h3>
            <div className="mt-4 space-y-4">
              <label className="block">
                <span className="mb-1.5 block text-[12px] font-medium text-secondary">
                  {t("meetings.titleLabel")}
                </span>
                <input
                  className={inputClass}
                  value={title}
                  placeholder={t("meetings.titlePlaceholder")}
                  onChange={(event) => setTitle(event.target.value)}
                  disabled={busy || jobActive}
                />
              </label>
              {mode === "meeting" ? (
                <label className="block">
                  <span className="mb-1.5 block text-[12px] font-medium text-secondary">
                    {t("meetings.participantsLabel")}{" "}
                    <span className="font-normal text-muted">{t("meetings.participantsOptional")}</span>
                  </span>
                  <input
                    className={inputClass}
                    value={participants}
                    placeholder={t("meetings.participantsPlaceholder")}
                    onChange={(event) => setParticipants(event.target.value)}
                    disabled={busy || jobActive}
                  />
                  <span className="mt-1 block text-[12px] leading-snug text-muted">
                    {t("meetings.participantsHint")}
                  </span>
                </label>
              ) : null}
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block">
                  <span className="mb-1.5 block text-[12px] font-medium text-secondary">
                    {t("meetings.summaryPreset")}
                  </span>
                  <Select
                    aria-label={t("meetings.summaryPreset")}
                    value={presetId}
                    onChange={setPresetId}
                    disabled={busy || jobActive || !autoSummarize}
                    options={presetOptions.map((preset) => ({
                      value: preset.id,
                      label: preset.name,
                    }))}
                  />
                </label>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <Toggle
                    checked={autoSummarize}
                    onChange={setAutoSummarize}
                    label={t("meetings.autoSummarize")}
                    hint={t(
                      autoSummarize
                        ? "meetings.autoSummarizeOnHint"
                        : "meetings.autoSummarizeOffHint",
                    )}
                  />
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="space-y-4">
          <div className="rounded-xl border border-subtle bg-surface p-5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[13px] font-semibold text-ink">{t("meetings.preflightTitle")}</h3>
              <Badge tone={sttReady ? "success" : "warning"}>STT</Badge>
            </div>
            <ul className="mt-3 space-y-2.5 text-[12px] leading-relaxed">
              <li className="flex items-center justify-between gap-3">
                <span className="text-secondary">{t("meetings.sttLabel")}</span>
                <span className="flex items-center gap-1.5">
                  <Badge tone="muted" className="capitalize">
                    {isLocalWhisper ? t("meetings.localWhisperOffline") : sttProvider}
                  </Badge>
                  <Badge tone={sttState.tone}>{sttState.label}</Badge>
                </span>
              </li>
              <li className="flex items-center justify-between gap-3">
                <span className="text-secondary">{t("meetings.ffmpegLabel")}</span>
                <Badge tone={ffmpegAvailable ? "success" : "warning"}>{ffmpegLabel}</Badge>
              </li>
              {needsEngine ? (
                <li className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[12px] text-warning">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  {t("meetings.needsEngine")}
                </li>
              ) : null}
              {!sttReady ? (
                <li className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[12px] text-warning">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  {isLocalWhisper
                    ? whisperMissingReason
                      ? `${whisperMissingReason} ${t("meetings.openTranscriptionSettings")}`
                      : t("meetings.whisperSetupFallback")
                    : t("meetings.addKeyHint", { provider: sttProvider })}
                </li>
              ) : null}
              {sttReady && (ffmpegAvailable || !needsEngine) ? (
                <li className="flex items-center gap-2 text-[12px] text-success">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  {t("meetings.readyToTranscribe")}
                </li>
              ) : null}
            </ul>
            <div className="mt-4 flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="ghost"
                icon={<Sparkles className="h-3.5 w-3.5" />}
                onClick={() => onOpenSettings("transcription")}
              >
                {t("meetings.transcriptionSettings")}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                icon={<Wrench className="h-3.5 w-3.5" />}
                onClick={() => onOpenSettings("engine")}
              >
                {t("meetings.engineSettings")}
              </Button>
            </div>
          </div>

          <div className="rounded-xl border border-subtle bg-surface p-5">
            <h3 className="text-[13px] font-semibold text-ink">{t("meetings.outputTitle")}</h3>
            <p className="mt-1 text-[12px] leading-relaxed text-muted">{t("meetings.outputDesc")}</p>
            <div className="mt-3 rounded-lg border border-subtle bg-input px-3 py-2 font-mono text-[11px] leading-relaxed text-secondary">
              {MODE_COPY[mode].folder}
              <br />
              Transcript/{title.trim() || "<Title>"}.md
            </div>
            <Button
              variant="primary"
              size="lg"
              className="mt-4 w-full"
              icon={<AudioLines className="h-4 w-4" />}
              busy={busy}
              disabled={!file || jobActive || picking}
              onClick={() => void start()}
            >
              {jobActive
                ? t("meetings.jobRunning")
                : autoSummarize
                  ? t("meetings.transcribeSummarize")
                  : t("meetings.transcribeOnly")}
            </Button>
            <span className="mt-2 block text-center text-[11px] text-muted">
              {t("meetings.progressHint")}
            </span>
          </div>
        </div>
          </div>
        </>
      )}
    </div>
  );
}
