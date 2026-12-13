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
import { Badge, Button, IconButton, SectionHeading, Toggle, inputClass } from "../components/ui";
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

const MODE_COPY: Record<MediaMode, { label: string; hint: string; folder: string }> = {
  meeting: {
    label: "Meeting (MoM)",
    hint: "Minutes of Meeting with decisions, PIC and deadlines.",
    folder: "Output/_Meetings/<YYYY-MM-DD_Title>/",
  },
  local_media: {
    label: "Local Media",
    hint: "Podcasts, voice notes and recordings without meeting structure.",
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

function sttBadge(status: SttKeyStatus | undefined) {
  if (status === "configured") return { label: "Key configured", tone: "success" as const };
  if (status === "reusing_ai_profile") {
    return { label: "AI key reused", tone: "success" as const };
  }
  if (status === "locked_other_pc") return { label: "Key locked", tone: "danger" as const };
  return { label: "Key missing", tone: "warning" as const };
}

export function MeetingsMedia({
  bootstrap,
  job,
  tab,
  onTabChange,
  recorderStatus,
  onRecorderStatus,
  onRecoverableChange,
  onJobStarted,
  onOpenSettings,
  onToast,
}: MeetingsMediaProps) {
  const bridge = getBridge();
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
      ? { label: "Local Whisper (Offline) · Ready", tone: "success" as const }
      : { label: "Local Whisper (Offline) · Not ready", tone: "warning" as const }
    : sttReadiness
      ? sttReadiness.ready
        ? {
            label: sttReadiness.reused_from_ai ? "AI key reused" : "Key ready",
            tone: "success" as const,
          }
        : sttReadiness.locked
          ? { label: "Key locked", tone: "danger" as const }
          : { label: "Key missing", tone: "warning" as const }
      : sttBadge(sttInfo?.status);
  const ffmpegAvailable = Boolean(bootstrap.ffmpeg_status?.available);
  const whisperMissingReason = isLocalWhisper
    ? bootstrap.whisper_status
      ? firstMissingReason(readinessItems(bootstrap.whisper_status, ffmpegAvailable))
      : "Finish the local Whisper setup in Settings → Transcription & Archive."
    : null;
  const ffmpegLabel = ffmpegAvailable
    ? bootstrap.ffmpeg_status?.source === "system_path"
      ? "System PATH"
      : "Installed"
    : "Not installed";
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
      onToast(result.error ?? "Could not open the file picker");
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
      onToast("Choose an audio or video file first");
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
      onToast(result.error ?? "Could not start the media job");
      return;
    }
    onToast(
      autoSummarize
        ? "Transcribing and summarizing…"
        : "Transcribing only — you can summarize later in Document Studio",
    );
    onJobStarted();
  };

  const presetOptions = bootstrap.presets.filter(
    (preset) => mode === "meeting" || preset.id !== "meeting_mom",
  );

  return (
    <div
      className={`mx-auto w-full px-8 py-6 ${
        tab === "live" ? "max-w-[1080px]" : "max-w-[980px]"
      }`}
    >
      <SectionHeading
        title="Meetings & Media"
        description={
          tab === "live"
            ? "Capture a live meeting from this PC — microphone and system audio on separate tracks — then transcribe it explicitly when you are ready."
            : "Turn a local meeting recording, podcast or voice file into a speaker-labelled transcript — then summarize it with the built-in Minutes of Meeting preset."
        }
        action={
          <div
            role="tablist"
            aria-label="Meetings and media source"
            className="inline-flex shrink-0 rounded-lg border border-subtle bg-input p-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={tab === "import"}
              onClick={() => onTabChange("import")}
              className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[12px] font-medium transition-colors duration-150 ${
                tab === "import"
                  ? "bg-surface text-ink shadow-sm"
                  : "text-muted hover:text-ink"
              }`}
            >
              <FileAudio className="h-3.5 w-3.5" />
              Import File
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === "live"}
              onClick={() => onTabChange("live")}
              className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[12px] font-medium transition-colors duration-150 ${
                tab === "live"
                  ? "bg-surface text-ink shadow-sm"
                  : "text-muted hover:text-ink"
              }`}
            >
              <Radio className="h-3.5 w-3.5" />
              Live Recorder
            </button>
          </div>
        }
      />

      {tab === "live" ? (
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
              aria-label="Intake mode"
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
                  {MODE_COPY[value].label}
                </button>
              ))}
            </div>
            <span className="text-[11.5px] text-muted">
              {MODE_COPY[mode].hint}
            </span>
          </div>

          <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
        <div className="space-y-4">
          <div className="rounded-xl border border-subtle bg-surface p-5">
            <h3 className="text-[13px] font-semibold text-ink">Audio / video file</h3>
            <p className="mt-1 text-[12px] leading-relaxed text-muted">
              {MODE_COPY[mode].hint} A native Windows picker returns the real file path, so
              PyWebView never relies on browser drag-and-drop.
            </p>
            <p className="mt-2 font-mono text-[10.5px] leading-relaxed text-muted">
              MP3 · M4A · WAV · MP4 · MKV · WEBM · MOV · OGG · OPUS · FLAC
            </p>

            {file ? (
              <div className="mt-4 flex items-center gap-3 rounded-lg border border-subtle bg-input px-3 py-3">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent">
                  <FileAudio className="h-4 w-4" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[13px] font-medium text-ink" title={file.path}>
                    {file.name}
                  </div>
                  <div className="mt-0.5 truncate font-mono text-[10.5px] text-muted">
                    {formatBytes(file.size_bytes)} · {file.ext.toUpperCase().replace(".", "")}
                  </div>
                </div>
                <IconButton label="Clear selected file" onClick={clearFile} disabled={busy || jobActive}>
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
                <span className="flex h-10 w-10 items-center justify-center rounded-full bg-accent-soft text-accent">
                  <AudioLines className="h-5 w-5" />
                </span>
                <span className="text-[13px] font-medium text-ink">
                  {picking ? "Opening file picker…" : "Choose Audio / Video File"}
                </span>
                <span className="text-[11.5px] text-muted">
                  Opens the native Windows dialog (one file at a time).
                </span>
              </button>
            )}

            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                icon={<Mic className="h-3.5 w-3.5" />}
                onClick={() => void chooseFile()}
                disabled={picking || busy || jobActive}
              >
                {file ? "Replace file" : "Choose file"}
              </Button>
              <span className="text-[11.5px] text-muted">
                Audio leaves the machine only when you start the job, through the provider you
                configured.
              </span>
            </div>
          </div>

          <div className="rounded-xl border border-subtle bg-surface p-5">
            <h3 className="text-[13px] font-semibold text-ink">Document details</h3>
            <div className="mt-4 space-y-4">
              <label className="block">
                <span className="mb-1.5 block text-[12px] font-medium text-secondary">Title</span>
                <input
                  className={inputClass}
                  value={title}
                  placeholder="Auto-filled from the file name"
                  onChange={(event) => setTitle(event.target.value)}
                  disabled={busy || jobActive}
                />
              </label>
              {mode === "meeting" ? (
                <label className="block">
                  <span className="mb-1.5 block text-[12px] font-medium text-secondary">
                    Participants <span className="font-normal text-muted">(optional)</span>
                  </span>
                  <input
                    className={inputClass}
                    value={participants}
                    placeholder="Pak Vincent, Mbak Wulan, Rafli"
                    onChange={(event) => setParticipants(event.target.value)}
                    disabled={busy || jobActive}
                  />
                  <span className="mt-1 block text-[11.5px] leading-snug text-muted">
                    Names are mapped to [Speaker N] labels only when the dialogue supports it —
                    never invented.
                  </span>
                </label>
              ) : null}
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block">
                  <span className="mb-1.5 block text-[12px] font-medium text-secondary">
                    Summary preset
                  </span>
                  <select
                    className={inputClass}
                    value={presetId}
                    onChange={(event) => setPresetId(event.target.value)}
                    disabled={busy || jobActive || !autoSummarize}
                  >
                    {presetOptions.map((preset) => (
                      <option key={preset.id} value={preset.id}>
                        {preset.name}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <Toggle
                    checked={autoSummarize}
                    onChange={setAutoSummarize}
                    label="Auto-Summarize"
                    hint={
                      autoSummarize
                        ? "Runs the selected preset right after the transcript is saved."
                        : "Transcript only — re-summarize later in Document Studio."
                    }
                  />
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="space-y-4">
          <div className="rounded-xl border border-subtle bg-surface p-5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[13px] font-semibold text-ink">Pre-flight readiness</h3>
              <Badge tone={sttReady ? "success" : "warning"}>STT</Badge>
            </div>
            <ul className="mt-3 space-y-2.5 text-[12px] leading-relaxed">
              <li className="flex items-center justify-between gap-3">
                <span className="text-secondary">Speech-to-text</span>
                <span className="flex items-center gap-1.5">
                  <Badge tone="muted" className="capitalize">
                    {isLocalWhisper ? "Local Whisper (Offline)" : sttProvider}
                  </Badge>
                  <Badge tone={sttState.tone}>{sttState.label}</Badge>
                </span>
              </li>
              <li className="flex items-center justify-between gap-3">
                <span className="text-secondary">Audio engine (ffmpeg)</span>
                <Badge tone={ffmpegAvailable ? "success" : "warning"}>{ffmpegLabel}</Badge>
              </li>
              {needsEngine ? (
                <li className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[11.5px] text-warning">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  This file needs the audio engine to extract or chunk audio. Install it in
                  Settings → Engine.
                </li>
              ) : null}
              {!sttReady ? (
                <li className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[11.5px] text-warning">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  {isLocalWhisper
                    ? `${whisperMissingReason ?? "Finish the local Whisper setup"} — open Settings → Transcription & Archive.`
                    : `Add a ${sttProvider} API key in Settings → Transcription before starting.`}
                </li>
              ) : null}
              {sttReady && (ffmpegAvailable || !needsEngine) ? (
                <li className="flex items-center gap-2 text-[11.5px] text-success">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  Ready to transcribe.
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
                Transcription settings
              </Button>
              <Button
                size="sm"
                variant="ghost"
                icon={<Wrench className="h-3.5 w-3.5" />}
                onClick={() => onOpenSettings("engine")}
              >
                Engine settings
              </Button>
            </div>
          </div>

          <div className="rounded-xl border border-subtle bg-surface p-5">
            <h3 className="text-[13px] font-semibold text-ink">Output</h3>
            <p className="mt-1 text-[12px] leading-relaxed text-muted">
              Transcript and summary stay together in one event folder, so Document Studio,
              HTML, PDF, Obsidian and Notion work exactly like a YouTube transcript.
            </p>
            <div className="mt-3 rounded-lg border border-subtle bg-input px-3 py-2 font-mono text-[10.5px] leading-relaxed text-secondary">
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
                ? "A job is running…"
                : autoSummarize
                  ? "Transcribe & Summarize"
                  : "Transcribe Only"}
            </Button>
            <span className="mt-2 block text-center text-[11px] text-muted">
              Progress appears in the Live Pipeline; cancel is always available.
            </span>
          </div>
        </div>
          </div>
        </>
      )}
    </div>
  );
}
