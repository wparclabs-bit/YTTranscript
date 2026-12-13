import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  AudioLines,
  Check,
  CheckCircle2,
  Clock,
  FolderOpen,
  Loader2,
  Mic,
  Pause,
  Play,
  RefreshCw,
  ShieldCheck,
  Square,
  Trash2,
  Wrench,
} from "lucide-react";
import { getBridge } from "../lib/bridge";
import { useI18n } from "../lib/I18nContext";
import { localizeWhisperMissingReason } from "../lib/i18n";
import type {
  AudioDevicesResponse,
  Bootstrap,
  CaptureMode,
  JobState,
  RecorderLevelEvent,
  RecorderStatus,
  RecordingSessionSummary,
  SettingsSection,
  TrackLevel,
} from "../lib/types";
import {
  Badge,
  Button,
  Checkbox,
  Field,
  IconButton,
  Select,
  Toggle,
  inputClass,
} from "../components/ui";
import { firstMissingReason, readinessItems } from "./settingsWhisperLocal";
import {
  AUDIO_TEST_DURATION_SEC,
  CAPTURE_MODES,
  applyRecorderLevel,
  defaultDeviceSelection,
  devicesForMode,
  formatRecorderDuration,
  formatRecorderSize,
  formatSessionStarted,
  handoffSelectedSessionId,
  isRecorderActiveState,
  levelMeterPercent,
  levelPeakPercent,
  levelSignal,
  mergeRecordingSessions,
  partitionRecordingSessions,
  recorderPrimaryAction,
  recorderStatusFromEvent,
  resolveLoopbackOnRefresh,
  resolvedSystemDeviceLabel,
  selectSessionId,
  sessionSignalBadges,
  sessionStatusBadge,
  sessionTitleSuggestion,
  validateStartRecording,
  validateTranscription,
} from "./liveRecorderState";

type LiveRecorderPanelProps = {
  bootstrap: Bootstrap;
  job: JobState | null;
  recorderStatus: RecorderStatus | null;
  onRecorderStatus: (status: RecorderStatus) => void;
  onRecoverableChange?: (count: number) => void;
  onOpenSettings: (section: SettingsSection) => void;
  onToast: (message: string) => void;
};

const RUNNING_STATUSES = ["running", "paused", "cancelling"];

function idleStatus(fallback?: RecorderStatus | null): RecorderStatus {
  if (fallback) return fallback;
  return {
    state: "idle",
    session_id: null,
    mode: null,
    active_duration_sec: 0,
    levels: { mic: null, system: null },
    devices: { mic: null, system: null },
    tracks: {},
    mic_silent_warning: false,
    disk_warning: false,
    disk_free_bytes: null,
    error: null,
    backend_available: true,
    worker_alive: false,
    manifest_status: null,
    segments: 0,
    warnings: [],
    recoverable_sessions: [],
  };
}

function RecorderStatusBadge({ state }: { state: string }) {
  const { t } = useI18n();
  if (state === "recording") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-danger/40 bg-danger/10 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-[0.08em] text-danger">
        <span className="recorder-pulse-dot h-1.5 w-1.5 rounded-full" />
        REC
      </span>
    );
  }
  if (state === "paused") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-warning/40 bg-warning/10 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-[0.08em] text-warning">
        <Pause className="h-3 w-3" />
        {t("recorder.pause")}
      </span>
    );
  }
  if (state === "testing") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-accent/40 bg-accent-soft px-2.5 py-1 text-[11px] font-semibold uppercase tracking-[0.08em] text-accent-text">
        <AudioLines className="h-3 w-3" />
        TEST
      </span>
    );
  }
  return <Badge tone="muted">{t("recorder.idle")}</Badge>;
}

function LevelMeter({
  label,
  caption,
  level,
  tone,
}: {
  label: string;
  caption: string;
  level: TrackLevel | null;
  tone: "mic" | "system";
}) {
  const { t } = useI18n();
  const percent = levelMeterPercent(level);
  const peak = levelPeakPercent(level);
  const signal = levelSignal(level);
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-[12px] font-medium text-ink">
          {label} <span className="font-normal text-muted">· {caption}</span>
        </span>
        <span className="font-mono text-[11px] tabular-nums text-muted">
          {level ? `${level.dbfs.toFixed(1)} dBFS` : "—"}
        </span>
      </div>
      <div
        role="meter"
        aria-label={t("recorder.levelAria", { label })}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="relative mt-1.5 h-2 overflow-hidden rounded-full bg-input"
      >
        <div
          className={`h-full w-full origin-left rounded-full transition-transform duration-100 ease-out ${
            tone === "mic" ? "bg-accent" : "bg-accent/75"
          }`}
          style={{ transform: `scaleX(${percent / 100})` }}
        />
        {peak > 0 ? (
          <div
            className="absolute inset-y-0 w-px bg-ink/70"
            style={{ left: `${peak}%` }}
          />
        ) : null}
      </div>
      <div className="mt-1 flex items-center gap-2 text-[11px] text-muted">
        <span
          className={
            signal === "clip"
              ? "font-medium text-danger"
              : signal === "signal"
                ? "text-secondary"
                : ""
          }
        >
          {signal === "clip"
            ? t("recorder.clip")
            : signal === "signal"
              ? t("recorder.signal")
              : t("recorder.silent")}
        </span>
        {level ? (
          <span className="font-mono tabular-nums">
            {t("recorder.peak", { percent: Math.round(level.peak * 100) })}
          </span>
        ) : null}
      </div>
    </div>
  );
}

export function LiveRecorderPanel({
  bootstrap,
  job,
  recorderStatus,
  onRecorderStatus,
  onRecoverableChange,
  onOpenSettings,
  onToast,
}: LiveRecorderPanelProps) {
  const bridge = getBridge();
  const { lang, t, formatStage, formatError } = useI18n();
  // Presentation-layer localization of the pure helpers in
  // `liveRecorderState` (their English labels/reasons stay the tested
  // canonical contract; unknown/backend strings pass through untouched).
  const modeLabelKey = (m: CaptureMode | null | undefined): string =>
    m === "mic_only"
      ? "recorder.modeMicLabel"
      : m === "system_only"
        ? "recorder.modeSystemLabel"
        : "recorder.modeDualLabel";
  const modeShortKey = (m: CaptureMode | null | undefined): string =>
    m === "mic_only"
      ? "recorder.modeMicShort"
      : m === "system_only"
        ? "recorder.modeSystemShort"
        : "recorder.modeDualShort";
  const modeHintKey = (m: CaptureMode | null | undefined): string =>
    m === "mic_only"
      ? "recorder.modeMicHint"
      : m === "system_only"
        ? "recorder.modeSystemHint"
        : "recorder.modeDualHint";
  const localizeModeShort = (m: CaptureMode | null | undefined): string =>
    m ? t(modeShortKey(m)) : "—";
  const localizeSessionBadge = (label: string): string =>
    ({
      Transcribed: t("recorder.badgeTranscribed"),
      Recovered: t("recorder.badgeRecovered"),
      Error: t("recorder.badgeError"),
      "In progress": t("recorder.badgeInProgress"),
      Recorded: t("recorder.badgeRecorded"),
    })[label] ?? label;
  const localizeSignalBadges = (labels: string[]): string =>
    labels
      .map((label) =>
        label === "Mic" ? t("recorder.signalMic") : label === "System" ? t("recorder.signalSystem") : label,
      )
      .join(" + ");
  const localizeResolvedSystem = (isAuto: boolean, name: string | null | undefined): string => {
    const raw = resolvedSystemDeviceLabel(isAuto, name);
    if (raw === "Auto (Active Windows Output)") return t("recorder.autoWindowsOutput");
    if (raw === "System loopback") return t("recorder.systemLoopback");
    if (raw.startsWith("Auto → ")) {
      return t("recorder.autoDevice", { name: raw.slice("Auto → ".length) });
    }
    return raw;
  };
  const localizeStartedAt = (value: string): string =>
    value === "Unknown time" ? t("recorder.unknownTime") : value;
  const localizeRecorderReason = (reason: string | null): string | null => {
    if (!reason) return null;
    const exact: Record<string, string> = {
      "Finish the audio test before starting a recording.": "recorder.vFinishTest",
      "A recording is already active.": "recorder.vAlreadyRecording",
      "A transcription job is running. Wait for it to finish before recording.":
        "recorder.vTranscriptionRunning",
      "Loading audio devices…": "recorder.vLoadingDevices",
      "No Windows WASAPI audio devices were found. Check Settings → Engine.":
        "recorder.vNoDevices",
      "No microphone was found. Connect a mic and refresh the device list.": "recorder.vNoMic",
      "No system audio loopback was found. Play audio once, then refresh the device list.":
        "recorder.vNoLoopback",
      "Select a microphone for this mode.": "recorder.vSelectMic",
      "Select a system audio loopback for this mode.": "recorder.vSelectLoopback",
      "Select a local recording first.": "recorder.vSelectSessionFirst",
      "Stop the recording before transcribing it.": "recorder.vStopBeforeTranscribe",
      "Stop the active recording before transcribing a local session.":
        "recorder.vStopActiveBeforeTranscribe",
      "Local Whisper needs the audio engine (ffmpeg) to read device-native recordings. Install it in Settings → Engine.":
        "recorder.vWhisperFfmpeg",
    };
    if (exact[reason]) return t(exact[reason]);
    const addKey = reason.match(/^Add a (.+) API key in Settings → Transcription\.$/);
    if (addKey) return t("recorder.vAddKeyTemplate", { provider: addKey[1] });
    return reason;
  };
  const [status, setStatus] = useState<RecorderStatus>(() =>
    idleStatus(recorderStatus ?? bootstrap.recorder_status),
  );
  const [levels, setLevels] = useState<{ mic: TrackLevel | null; system: TrackLevel | null }>(
    () => status.levels,
  );
  const [devices, setDevices] = useState<AudioDevicesResponse | null>(null);
  const [devicesLoading, setDevicesLoading] = useState(false);
  const [mode, setMode] = useState<CaptureMode>("dual");
  const [micIndex, setMicIndex] = useState<number | null>(null);
  const [loopbackIndex, setLoopbackIndex] = useState<number | null>(null);
  const [sessions, setSessions] = useState<RecordingSessionSummary[]>(
    () => bootstrap.recoverable_sessions ?? [],
  );
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [titleTouched, setTitleTouched] = useState(false);
  const [participants, setParticipants] = useState("");
  const [localSpeaker, setLocalSpeaker] = useState("You");
  const [presetId, setPresetId] = useState("meeting_mom");
  const [autoSummarize, setAutoSummarize] = useState(true);
  const [deleteAfter, setDeleteAfter] = useState(false);
  const [busy, setBusy] = useState(false);
  const [discardArm, setDiscardArm] = useState<string | null>(null);
  const [deleteArm, setDeleteArm] = useState<string | null>(null);

  const refreshSessions = useCallback(async (): Promise<RecordingSessionSummary[]> => {
    const [sessionResult, statusResult] = await Promise.all([
      bridge.list_recording_sessions(),
      bridge.get_recorder_status(),
    ]);
    const fresh = statusResult.ok && statusResult.data ? statusResult.data : null;
    if (fresh) {
      setStatus(fresh);
      setLevels(fresh.levels);
      onRecorderStatus(fresh);
    }
    if (!sessionResult.ok || !sessionResult.data) return [];
    const merged = mergeRecordingSessions(
      sessionResult.data.sessions,
      fresh?.recoverable_sessions ?? [],
    );
    setSessions(merged);
    const activeSessionId = isRecorderActiveState(fresh?.state)
      ? fresh?.session_id ?? null
      : null;
    const partition = partitionRecordingSessions(merged, activeSessionId);
    setSelectedId((current) => selectSessionId(partition.local, current));
    onRecoverableChange?.(partition.recoverable.length);
    return partition.local;
  }, [bridge, onRecorderStatus, onRecoverableChange]);

  const loadDevices = useCallback(async () => {
    setDevicesLoading(true);
    const result = await bridge.list_audio_devices();
    setDevicesLoading(false);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("recorder.devicesFailed")));
      return;
    }
    setDevices(result.data);
    const defaults = defaultDeviceSelection(result.data);
    setMicIndex((current) => current ?? defaults.mic);
    // Loopback stays Auto (null) unless the user picked a concrete device
    // that is still present after this refresh.
    setLoopbackIndex((current) => resolveLoopbackOnRefresh(current, result.data));
  }, [bridge, onToast]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const statusResult = await bridge.get_recorder_status();
      if (cancelled) return;
      if (statusResult.ok && statusResult.data) {
        setStatus(statusResult.data);
        setLevels(statusResult.data.levels);
        onRecorderStatus(statusResult.data);
      }
      await loadDevices();
      if (!cancelled) await refreshSessions();
    })();
    return () => {
      cancelled = true;
    };
    // Mount-only: the panel subscribes to live updates afterwards.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const unsubscribe = bridge.subscribe((event) => {
      if (event.type === "recorder_level") {
        const payload = event.payload as unknown as RecorderLevelEvent;
        setLevels({ mic: payload.mic ?? null, system: payload.system ?? null });
        setStatus((current) => applyRecorderLevel(current, payload));
        return;
      }
      if (event.type === "recorder_state") {
        const next = recorderStatusFromEvent(
          event.payload as Partial<RecorderStatus>,
        );
        setStatus(next);
        setLevels(next.levels);
        onRecorderStatus(next);
        return;
      }
      if (
        event.type === "library_updated" &&
        (event.payload as { reason?: string })?.reason === "recorder"
      ) {
        void refreshSessions();
      }
    });
    return unsubscribe;
  }, [bridge, onRecorderStatus, refreshSessions]);

  useEffect(() => {
    if (!devices) return;
    const wanted = devicesForMode(devices, mode);
    if (
      (mode === "dual" || mode === "mic_only") &&
      (micIndex === null || !wanted.mics.some((device) => device.index === micIndex))
    ) {
      setMicIndex(devices.default_mic_index ?? wanted.mics[0]?.index ?? null);
    }
    if (
      (mode === "dual" || mode === "system_only") &&
      loopbackIndex !== null &&
      !wanted.loopbacks.some((device) => device.index === loopbackIndex)
    ) {
      // A concrete pick vanished from the list: fall back to Auto (null),
      // never silently seed a different concrete device.
      setLoopbackIndex(resolveLoopbackOnRefresh(loopbackIndex, devices));
    }
  }, [devices, mode, micIndex, loopbackIndex]);

  const selectedSession = useMemo(
    () => sessions.find((session) => session.session_id === selectedId) ?? null,
    [sessions, selectedId],
  );

  useEffect(() => {
    if (!selectedId || titleTouched) return;
    const session = sessions.find((item) => item.session_id === selectedId);
    if (session) setTitle(sessionTitleSuggestion(session));
  }, [selectedId, sessions, titleTouched]);

  const partition = useMemo(
    () =>
      partitionRecordingSessions(
        sessions,
        isRecorderActiveState(status.state) ? status.session_id : null,
      ),
    [sessions, status.state, status.session_id],
  );

  useEffect(() => {
    onRecoverableChange?.(partition.recoverable.length);
  }, [partition.recoverable.length, onRecoverableChange]);

  useEffect(() => {
    if (
      job &&
      job.job === "recorder" &&
      ["done", "error", "cancelled"].includes(job.status)
    ) {
      void refreshSessions();
    }
  }, [job, refreshSessions]);

  const cfg = bootstrap.config;
  const sttProvider = cfg.stt_provider;
  const sttReadiness = bootstrap.stt_readiness?.[sttProvider];
  const sttInfo = bootstrap.stt_key_statuses?.[sttProvider];
  const sttReady = sttReadiness
    ? sttReadiness.ready
    : sttInfo?.status === "configured" || sttInfo?.status === "reusing_ai_profile";
  const isLocalWhisper = sttProvider === "whisper_local";
  const ffmpegAvailable = Boolean(bootstrap.ffmpeg_status?.available);
  const whisperMissingReason = isLocalWhisper
    ? bootstrap.whisper_status
      ? localizeWhisperMissingReason(
          firstMissingReason(readinessItems(bootstrap.whisper_status, ffmpegAvailable)),
          lang,
        )
      : t("meetings.whisperSetupFallback")
    : null;
  const sttBadge = isLocalWhisper
    ? {
        label: t(sttReady ? "recorder.sttLocalReadyFull" : "recorder.sttLocalNotReadyFull"),
        tone: sttReady ? ("success" as const) : ("warning" as const),
      }
    : sttReadiness
      ? sttReadiness.ready
        ? {
            label: t(sttReadiness.reused_from_ai ? "recorder.sttKeyReused" : "recorder.sttKeyReady"),
            tone: "success" as const,
          }
        : sttReadiness.locked
          ? { label: t("recorder.sttKeyLocked"), tone: "danger" as const }
          : { label: t("recorder.sttKeyMissing"), tone: "warning" as const }
      : {
          label: t(
            sttInfo?.status === "configured"
              ? "recorder.sttKeyConfigured"
              : sttInfo?.status === "reusing_ai_profile"
                ? "recorder.sttKeyReused"
                : sttInfo?.status === "locked_other_pc"
                  ? "recorder.sttKeyLocked"
                  : "recorder.sttKeyMissing",
          ),
          tone:
            sttInfo?.status === "configured" || sttInfo?.status === "reusing_ai_profile"
              ? ("success" as const)
              : sttInfo?.status === "locked_other_pc"
                ? ("danger" as const)
                : ("warning" as const),
        };

  const activeJobName =
    job && RUNNING_STATUSES.includes(job.status) ? job.job : null;
  const startCheck = validateStartRecording({
    status,
    devices,
    mode,
    activeJob: activeJobName,
    micDeviceIndex: micIndex,
    loopbackDeviceIndex: loopbackIndex,
  });
  const transcribeCheck = validateTranscription({
    session: selectedSession,
    sttReady,
    sttProvider,
    ffmpegAvailable,
    recorderState: status.state,
    notReadyReason: isLocalWhisper ? whisperMissingReason : null,
  });
  const transcribing = Boolean(
    job && job.job === "recorder" && RUNNING_STATUSES.includes(job.status),
  );
  const liveState = ["recording", "paused", "testing"].includes(status.state);
  const available = devicesForMode(devices, mode);
  const primaryAction = recorderPrimaryAction(
    Boolean(selectedSession),
    status.state,
  );

  const startRecording = async () => {
    if (!startCheck.canStart) {
      onToast(localizeRecorderReason(startCheck.reason) ?? t("recorder.cannotStartYet"));
      return;
    }
    setBusy(true);
    const result = await bridge.start_recording({
      mode,
      mic_device_index: micIndex,
      loopback_device_index: loopbackIndex,
    });
    setBusy(false);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("recorder.startFailed")));
      return;
    }
    setStatus(result.data);
    setLevels(result.data.levels);
    onRecorderStatus(result.data);
  };

  const pauseRecording = async () => {
    setBusy(true);
    const result = await bridge.pause_recording();
    setBusy(false);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("recorder.pauseFailed")));
      return;
    }
    setStatus(result.data);
    setLevels(result.data.levels);
    onRecorderStatus(result.data);
  };

  const resumeRecording = async () => {
    setBusy(true);
    const result = await bridge.resume_recording();
    setBusy(false);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("recorder.resumeFailed")));
      return;
    }
    setStatus(result.data);
    setLevels(result.data.levels);
    onRecorderStatus(result.data);
  };

  const stopRecording = async () => {
    setBusy(true);
    const result = await bridge.stop_recording();
    setBusy(false);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("recorder.stopFailed")));
      return;
    }
    setStatus(result.data);
    setLevels(result.data.levels);
    onRecorderStatus(result.data);
    const stoppedId = result.data.session_id;
    if (stoppedId) {
      // Immediate handoff: select now, then confirm against the refreshed
      // local list so the Review & Transcribe panel shows this session.
      setSelectedId(stoppedId);
      setTitleTouched(false);
    }
    const localSessions = await refreshSessions();
    if (stoppedId) {
      setSelectedId(handoffSelectedSessionId(localSessions, stoppedId, selectedId));
    }
    const saved = localSessions.find((session) => session.session_id === stoppedId);
    onToast(
      saved
        ? t("recorder.savedWithDuration", {
            duration: formatRecorderDuration(saved.active_duration_sec),
          })
        : t("recorder.savedReady"),
    );
  };

  const startTest = async () => {
    setBusy(true);
    const result = await bridge.start_audio_test({
      mode,
      duration_sec: AUDIO_TEST_DURATION_SEC,
      mic_device_index: micIndex,
      loopback_device_index: loopbackIndex,
    });
    setBusy(false);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("recorder.testStartFailed")));
      return;
    }
    setStatus(result.data);
    setLevels(result.data.levels);
    onRecorderStatus(result.data);
  };

  const stopTest = async () => {
    setBusy(true);
    const result = await bridge.stop_audio_test();
    setBusy(false);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("recorder.testStopFailed")));
      return;
    }
    setStatus(result.data);
    setLevels(result.data.levels);
    onRecorderStatus(result.data);
  };

  const recoverSession = async (sessionId: string) => {
    setBusy(true);
    const result = await bridge.recover_recording_session(sessionId);
    setBusy(false);
    setDiscardArm(null);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("recorder.recoverFailed")));
      return;
    }
    setSelectedId(sessionId);
    setTitleTouched(false);
    await refreshSessions();
    onToast(t("recorder.recoveredOk"));
  };

  const discardSession = async (sessionId: string) => {
    if (discardArm !== sessionId) {
      setDiscardArm(sessionId);
      return;
    }
    setBusy(true);
    const result = await bridge.delete_recording_session(sessionId);
    setBusy(false);
    setDiscardArm(null);
    if (!result.ok) {
      onToast(formatError(result, t("recorder.discardFailed")));
      return;
    }
    await refreshSessions();
    onToast(t("recorder.discardedOk"));
  };

  const deleteSession = async (sessionId: string) => {
    if (deleteArm !== sessionId) {
      setDeleteArm(sessionId);
      return;
    }
    setBusy(true);
    const result = await bridge.delete_recording_session(sessionId);
    setBusy(false);
    setDeleteArm(null);
    if (!result.ok) {
      onToast(formatError(result, t("recorder.deleteFailed")));
      return;
    }
    if (selectedId === sessionId) setSelectedId(null);
    await refreshSessions();
    onToast(t("recorder.deletedOk"));
  };

  const transcribe = async () => {
    if (!selectedSession || !transcribeCheck.canTranscribe) {
      onToast(
        localizeRecorderReason(transcribeCheck.reason) ?? t("recorder.transcribeSelectFirst"),
      );
      return;
    }
    const result = await bridge.transcribe_recording_session({
      session_id: selectedSession.session_id,
      title: title.trim() || sessionTitleSuggestion(selectedSession),
      participants: participants.trim(),
      preset_id: presetId,
      auto_summarize: autoSummarize,
      delete_recording_after: deleteAfter,
      local_speaker: localSpeaker.trim() || "You",
    });
    if (!result.ok) {
      onToast(formatError(result, t("recorder.transcribeFailed")));
      return;
    }
    onToast(
      autoSummarize ? t("recorder.transcribingMoMToast") : t("recorder.transcribingToast"),
    );
  };

  const cancelTranscription = async () => {
    const result = await bridge.cancel_active_job();
    if (!result.ok) {
      onToast(formatError(result, t("recorder.cancelFailed")));
      return;
    }
    onToast(t("recorder.cancellingToast"));
  };

  const openOutput = async (path: string | null) => {
    if (!path) return;
    const result = await bridge.open_result_folder(path);
    if (!result.ok) onToast(formatError(result, t("recorder.openOutputFailed")));
  };

  const modeDevices = devicesForMode(devices, status.mode ?? mode);
  const liveMode = status.mode ?? mode;
  // Caption source: the concrete pick, or (in Auto) the current default
  // loopback for display only — Auto itself still sends null to the backend.
  const loopbackDisplayDevice =
    loopbackIndex === null
      ? (available.loopbacks.find(
          (device) => device.index === devices?.default_loopback_index,
        ) ??
        available.loopbacks.find((device) => device.is_default) ??
        available.loopbacks[0])
      : available.loopbacks.find((device) => device.index === loopbackIndex);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-subtle pb-3">
        <p className="flex min-w-0 flex-1 items-center gap-1.5 text-[12px] leading-snug text-secondary">
          <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-accent-text" />
          <span>
            <span className="font-medium text-ink">{t("recorder.local101")}</span>{" "}
            {t("recorder.local101Desc")}
          </span>
        </p>
        <span
          className={`inline-flex items-center gap-1.5 text-[12px] ${
            sttBadge.tone === "success"
              ? "text-muted"
              : sttBadge.tone === "warning"
                ? "text-warning"
                : "text-danger"
          }`}
        >
          <span className="h-1.5 w-1.5 rounded-full bg-current" />
          {isLocalWhisper
            ? sttReady
              ? t("recorder.sttLocalReady")
              : t("recorder.sttLocalNotReady")
            : sttBadge.label}
        </span>
      </div>

      {partition.recoverable.length > 0 ? (
        <section
          aria-label={t("recorder.interruptedAria")}
          className="rounded-xl border border-warning/30 bg-warning/10 p-4"
        >
          <div className="flex items-start gap-3">
            <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-warning/15 text-warning">
              <AlertTriangle className="h-4 w-4" />
            </span>
            <div className="min-w-0 flex-1">
              <h3 className="text-[13px] font-semibold text-ink">
                {t(
                  partition.recoverable.length === 1
                    ? "recorder.interruptedTitleSingular"
                    : "recorder.interruptedTitlePlural",
                )}
              </h3>
              <p className="mt-0.5 text-[12px] leading-relaxed text-secondary">
                {t("recorder.interruptedDesc")}
              </p>
              <ul className="mt-3 space-y-2">
                {partition.recoverable.map((session) => (
                  <li
                    key={session.session_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-warning/20 bg-surface/70 px-3 py-2"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-[13px] font-medium text-ink">
                        {localizeStartedAt(formatSessionStarted(session.started_at))}
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1.5 font-mono text-[11px] text-muted">
                        <span>{formatRecorderDuration(session.active_duration_sec)}</span>
                        <span>·</span>
                        <span>{formatRecorderSize(session.size_bytes)}</span>
                        <span>·</span>
                        <span>{localizeModeShort(session.mode)}</span>
                        {sessionSignalBadges(session).length > 0 ? (
                          <>
                            <span>·</span>
                            <span>{localizeSignalBadges(sessionSignalBadges(session))}</span>
                          </>
                        ) : null}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <Button
                        size="sm"
                        onClick={() => void recoverSession(session.session_id)}
                        disabled={busy || transcribing}
                      >
                        {t("recorder.recover")}
                      </Button>
                      <Button
                        size="sm"
                        variant="danger"
                        onClick={() => void discardSession(session.session_id)}
                        disabled={busy || transcribing}
                      >
                        {discardArm === session.session_id
                          ? t("recorder.confirmDiscard")
                          : t("recorder.discard")}
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>
      ) : null}

      {/* Capture (left) + contextual handoff panel (right): after Stop, the
          just-stopped session is auto-selected beside the capture stage. */}
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        {liveState ? (
        <section className="panel-enter rounded-xl border border-subtle bg-surface p-5 lg:col-start-1">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <RecorderStatusBadge state={status.state} />
                <Badge tone="muted">{t(modeLabelKey(liveMode))}</Badge>
                {status.state === "testing" ? (
                  <Badge tone="muted">{t("recorder.noFilesWritten")}</Badge>
                ) : (
                  <Badge tone="muted">
                    {status.segments > 0
                      ? t(
                          status.segments === 1
                            ? "recorder.segmentsSavedSingular"
                            : "recorder.segmentsSavedPlural",
                          { count: status.segments },
                        )
                      : t("recorder.firstSegmentOpen")}
                  </Badge>
                )}
              </div>
              <div className="mt-3 font-mono text-[42px] leading-none tabular-nums text-ink">
                {formatRecorderDuration(status.active_duration_sec)}
              </div>
              <div className="mt-2 max-w-[560px] truncate text-[12px] text-muted">
                {status.state === "testing"
                  ? t("recorder.testingMode", { mode: t(modeShortKey(liveMode)) })
                  : t("recorder.sessionLine", {
                      id: status.session_id ?? "—",
                      state: status.manifest_status ?? status.state,
                    })}
              </div>
              <div className="mt-1 max-w-[560px] truncate text-[12px] text-muted">
                {liveMode !== "system_only" ? (
                  <>
                    {modeDevices.mics.find(
                      (device) => device.index === status.devices.mic?.index,
                    )?.name ??
                      status.devices.mic?.name ??
                      t("recorder.noMicrophone")}
                    {liveMode !== "mic_only" ? " · " : ""}
                  </>
                ) : null}
                {liveMode !== "mic_only"
                  ? localizeResolvedSystem(loopbackIndex === null, status.devices.system?.name)
                  : null}
              </div>
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {status.state === "testing" ? (
                <Button
                  variant="primary"
                  size="lg"
                  icon={<Square className="h-4 w-4" />}
                  busy={busy}
                  onClick={() => void stopTest()}
                >
                  {t("recorder.stopTest")}
                </Button>
              ) : (
                <>
                  <Button
                    icon={
                      status.state === "paused" ? (
                        <Play className="h-4 w-4" />
                      ) : (
                        <Pause className="h-4 w-4" />
                      )
                    }
                    disabled={busy}
                    onClick={() =>
                      void (status.state === "paused"
                        ? resumeRecording()
                        : pauseRecording())
                    }
                  >
                    {status.state === "paused" ? t("recorder.resume") : t("recorder.pause")}
                  </Button>
                  <Button
                    variant="primary"
                    size="lg"
                    icon={<Square className="h-4 w-4" />}
                    busy={busy}
                    onClick={() => void stopRecording()}
                  >
                    {t("recorder.stopRecording")}
                  </Button>
                </>
              )}
            </div>
          </div>

          <div className="mt-5 grid gap-4 border-t border-subtle pt-4 sm:grid-cols-2">
            {liveMode !== "system_only" ? (
              <LevelMeter
                label={t("recorder.microphone")}
                caption={t("recorder.youCaption")}
                level={levels.mic}
                tone="mic"
              />
            ) : null}
            {liveMode !== "mic_only" ? (
              <LevelMeter
                label={t("recorder.systemAudio")}
                caption={t("recorder.remoteCaption")}
                level={levels.system}
                tone="system"
              />
            ) : null}
          </div>

          {status.mic_silent_warning ? (
            <div
              role="status"
              className="mt-4 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[12px] text-warning"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {t("recorder.micSilentWarning")}
            </div>
          ) : null}
          {status.disk_warning ? (
            <div
              role="status"
              className="mt-2 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[12px] text-warning"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {t("recorder.diskWarning")}
            </div>
          ) : null}
          {status.error ? (
            <div
              role="alert"
              className="mt-2 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-[12px] text-danger"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {status.error}
            </div>
          ) : null}
        </section>
      ) : (
        <section className="panel-enter rounded-xl border border-subtle bg-surface p-4 lg:col-start-1">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h3 className="text-[13px] font-semibold text-ink">{t("recorder.captureSetup")}</h3>
              <p
                className="mt-0.5 truncate text-[12px] text-muted"
                title={t("recorder.captureSetupDesc")}
              >
                {t("recorder.captureSetupDesc")}
              </p>
            </div>
            <span className="flex shrink-0 items-center gap-1.5">
              <span className="font-mono text-[11px] tabular-nums text-muted">
                {status.disk_free_bytes
                  ? t("recorder.diskFree", { size: formatRecorderSize(status.disk_free_bytes) })
                  : t("recorder.diskFreeUnknown")}
              </span>
              <IconButton
                label={t("recorder.refreshDevices")}
                onClick={() => void loadDevices()}
                disabled={devicesLoading || busy}
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${devicesLoading ? "animate-spin" : ""}`}
                />
              </IconButton>
            </span>
          </div>

          <div
            role="radiogroup"
            aria-label={t("recorder.captureModeAria")}
            className="mt-3 inline-flex w-full flex-wrap gap-0.5 rounded-lg border border-subtle bg-input p-0.5"
          >
            {CAPTURE_MODES.map((item) => {
              const selected = mode === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  onClick={() => setMode(item.id)}
                  disabled={busy}
                  className={`flex-1 rounded-md px-3 py-2 text-[12px] font-medium transition-colors duration-150 ${
                    selected
                      ? "bg-surface text-ink shadow-sm"
                      : "text-secondary hover:text-ink"
                  }`}
                >
                  <span className="flex items-center justify-center gap-1.5">
                    {selected ? <Check className="h-3.5 w-3.5 shrink-0 text-accent-text" /> : null}
                    {t(modeLabelKey(item.id))}
                  </span>
                </button>
              );
            })}
          </div>
          <p className="mt-1.5 text-[11px] leading-snug text-muted">{t(modeHintKey(mode))}</p>

          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {mode !== "system_only" ? (
              <Field label={t("recorder.microphone")}>
                <Select
                  aria-label={t("recorder.microphone")}
                  value={micIndex !== null ? String(micIndex) : ""}
                  onChange={(value) => setMicIndex(Number(value))}
                  disabled={busy || !available.mics.length}
                  placeholder={
                    available.mics.length === 0
                      ? t("recorder.noMicFound")
                      : t("recorder.selectMicrophone")
                  }
                  options={available.mics.map((device) => ({
                    value: String(device.index),
                    label: device.name,
                  }))}
                />
                <span className="mt-1 block font-mono text-[11px] tabular-nums text-muted">
                  {available.mics.find((device) => device.index === micIndex)
                    ?.sample_rate ?? "—"}{" "}
                  Hz ·{" "}
                  {available.mics.find((device) => device.index === micIndex)
                    ?.channels ?? "—"}{" "}
                  ch
                </span>
              </Field>
            ) : null}
            {mode !== "mic_only" ? (
              <Field label={t("recorder.systemLoopbackLabel")}>
                <Select
                  aria-label={t("recorder.systemLoopbackLabel")}
                  value={
                    available.loopbacks.length === 0
                      ? ""
                      : loopbackIndex === null
                        ? "auto"
                        : String(loopbackIndex)
                  }
                  onChange={(value) =>
                    setLoopbackIndex(value === "auto" ? null : Number(value))
                  }
                  disabled={busy || !available.loopbacks.length}
                  placeholder={
                    available.loopbacks.length === 0 ? t("recorder.noLoopbackFound") : undefined
                  }
                  options={[
                    { value: "auto", label: t("recorder.autoWindowsOutput") },
                    ...available.loopbacks.map((device) => ({
                      value: String(device.index),
                      label:
                        device.is_default ||
                        device.index === devices?.default_loopback_index
                          ? t("recorder.activeWindowsSuffix", { name: device.name })
                          : device.name,
                    })),
                  ]}
                />
                <span className="mt-1 block text-[11px] leading-snug text-muted">
                  {t("recorder.loopbackHintStart")} ·{" "}
                  <span className="font-mono tabular-nums">
                    {loopbackDisplayDevice?.sample_rate ?? "—"} Hz ·{" "}
                    {loopbackDisplayDevice?.channels ?? "—"} ch
                  </span>
                </span>
              </Field>
            ) : null}
          </div>

          {status.error ? (
            <div
              role="alert"
              className="mt-4 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-[12px] text-danger"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {status.error}
            </div>
          ) : null}
          {!startCheck.canStart && startCheck.reason ? (
            <div className="mt-4 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[12px] text-warning">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {localizeRecorderReason(startCheck.reason)}
            </div>
          ) : null}

          <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-subtle pt-3">
            <Button
              size="sm"
              icon={<Play className="h-3.5 w-3.5" />}
              onClick={() => void startTest()}
              disabled={busy || !startCheck.canStart}
              title={t("recorder.testAudioTitle")}
            >
              {t("recorder.testAudio", { seconds: AUDIO_TEST_DURATION_SEC })}
            </Button>
            <span className="hidden min-w-0 flex-1 items-center gap-1.5 text-[11px] text-muted md:flex">
              <AudioLines className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate">
                {status.worker_alive
                  ? t("recorder.engineReady")
                  : t("recorder.engineStartsOnDemand")}
              </span>
            </span>
            <span className="flex-1 md:hidden" />
            <Button
              variant={primaryAction === "start" ? "primary" : "secondary"}
              size="lg"
              icon={<Mic className="h-4 w-4" />}
              busy={busy}
              disabled={!startCheck.canStart}
              onClick={() => void startRecording()}
            >
              {t("recorder.startRecording")}
            </Button>
          </div>
        </section>
      )}

      {status.state === "stopped" && status.session_id ? (
        <div className="flex items-center gap-2 rounded-lg border border-success/30 bg-success/10 px-3 py-2 text-[12px] text-success lg:col-start-1">
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
          {t("recorder.savedLocallyReady")}
        </div>
      ) : null}

      {transcribing && job ? (
        <section
          aria-label={t("recorder.transcriptionProgressAria")}
          className="rounded-xl border border-accent/30 bg-surface p-4 lg:col-start-1"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <Loader2 className="h-4 w-4 shrink-0 animate-spin text-accent-text" />
              <div className="min-w-0">
                <div className="truncate text-[13px] font-medium text-ink">
                  {(job.stage ? formatStage(job.stage) : job.stage_label) ||
                    t("recorder.transcribingRecording")}
                </div>
                <div className="truncate text-[11px] text-muted">
                  {job.current_title} · {Math.round((job.progress ?? 0) * 100)}%
                </div>
              </div>
            </div>
            <Button size="sm" variant="danger" onClick={() => void cancelTranscription()}>
              {t("recorder.cancelJob")}
            </Button>
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-input">
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-300"
              style={{ width: `${Math.round((job.progress ?? 0) * 100)}%` }}
            />
          </div>
          <p className="mt-2 text-[11px] text-muted">{t("recorder.cancelTranscriptionNote")}</p>
        </section>
      ) : null}

      <div className="grid gap-4 lg:contents">
        <section className="rounded-xl border border-subtle bg-surface p-5 lg:col-start-1">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h3 className="text-[13px] font-semibold text-ink">{t("recorder.localRecordings")}</h3>
              <p className="mt-1 text-[12px] leading-relaxed text-muted">
                {t("recorder.storedIn")}{" "}
                <span className="font-mono text-[11px]">data/recordings/</span>.{" "}
                {t("recorder.localRecordingsDesc")}
              </p>
            </div>
            <IconButton
              label={t("recorder.refreshRecordings")}
              onClick={() => void refreshSessions()}
              disabled={busy || transcribing}
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </IconButton>
          </div>

          {partition.local.length === 0 ? (
            <div className="mt-4 flex flex-col items-center justify-center rounded-lg border border-dashed border-subtle bg-input/50 px-4 py-8 text-center">
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-input text-secondary">
                <AudioLines className="h-4 w-4" />
              </span>
              <div className="mt-2 text-[13px] font-medium text-ink">
                {t("recorder.noLocalRecordings")}
              </div>
              <p className="mt-1 max-w-[280px] text-[12px] leading-relaxed text-muted">
                {t("recorder.noLocalRecordingsDesc")}
              </p>
            </div>
          ) : (
            <ul className="mt-4 space-y-2">
              {partition.local.map((session) => {
                const active = session.session_id === selectedId;
                const badge = sessionStatusBadge(session);
                return (
                  <li
                    key={session.session_id}
                    className={`rounded-lg border px-3 py-2.5 transition-colors duration-150 ${
                      active
                        ? "border-accent/40 bg-accent-soft/50"
                        : "border-subtle bg-input"
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        {badge.label !== "Recorded" ? (
                          <Badge tone={badge.tone} className="px-1.5 py-0">
                            {localizeSessionBadge(badge.label)}
                          </Badge>
                        ) : null}
                        <div className="mt-1 truncate text-[13px] font-medium text-ink">
                          {localizeStartedAt(formatSessionStarted(session.started_at))}
                        </div>
                        <div className="mt-0.5 flex items-center gap-1.5 font-mono text-[11px] text-muted">
                          <Clock className="h-3 w-3" />
                          {formatRecorderDuration(session.active_duration_sec)}
                          <span>·</span>
                          {formatRecorderSize(session.size_bytes)}
                          <span>·</span>
                          <span>{localizeModeShort(session.mode)}</span>
                          {sessionSignalBadges(session).length > 0 ? (
                            <>
                              <span>·</span>
                              <span>{localizeSignalBadges(sessionSignalBadges(session))}</span>
                            </>
                          ) : null}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        <Button
                          size="sm"
                          variant={active ? "secondary" : "ghost"}
                          onClick={() => {
                            setSelectedId(session.session_id);
                            setTitleTouched(false);
                            setDeleteArm(null);
                          }}
                          disabled={busy || transcribing}
                        >
                          {active ? t("recorder.selectedSession") : t("recorder.selectSession")}
                        </Button>
                        <Button
                          size="sm"
                          variant="danger"
                          aria-label={
                            deleteArm === session.session_id
                              ? t("recorder.confirmDeleteRecording")
                              : t("recorder.deleteRecording")
                          }
                          onClick={() => void deleteSession(session.session_id)}
                          disabled={busy || transcribing}
                        >
                          {deleteArm === session.session_id ? (
                            t("recorder.confirmDeleteShort")
                          ) : (
                            <Trash2 className="h-3.5 w-3.5" />
                          )}
                        </Button>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className="min-w-0 rounded-xl border border-subtle bg-surface p-4 lg:col-start-2 lg:row-start-1">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h3 className="text-[13px] font-semibold text-ink">
                {t("recorder.readyToTranscribeTitle")}
              </h3>
              <p className="mt-1 text-[12px] leading-relaxed text-muted">
                {t("recorder.readyDescBefore")}{" "}
                <span className="font-medium text-secondary">{t("recorder.youSpeaker")}</span>{" "}
                {t("recorder.readyDescMid")}{" "}
                <span className="font-medium text-secondary">{t("recorder.remoteSpeaker")}</span>
                {t("recorder.readyDescAfter")}
              </p>
            </div>
            {sttBadge.tone !== "success" ? (
              <Badge tone={sttBadge.tone}>{sttBadge.label}</Badge>
            ) : null}
          </div>

          {selectedSession ? (
            <>
              <div className="mt-4 rounded-lg border border-subtle bg-input px-3 py-3">
                <div className="truncate text-[13px] font-medium text-ink">
                  {localizeStartedAt(formatSessionStarted(selectedSession.started_at))}
                </div>
                <div className="mt-0.5 font-mono text-[11px] text-muted">
                  {formatRecorderDuration(selectedSession.active_duration_sec)} ·{" "}
                  {formatRecorderSize(selectedSession.size_bytes)} ·{" "}
                  {t("recorder.segUnit", { count: selectedSession.segments })} ·{" "}
                  {localizeModeShort(selectedSession.mode)}
                  {sessionSignalBadges(selectedSession).length > 0
                    ? ` · ${localizeSignalBadges(sessionSignalBadges(selectedSession))}`
                    : ""}
                  {sessionStatusBadge(selectedSession).label !== "Recorded"
                    ? ` · ${localizeSessionBadge(sessionStatusBadge(selectedSession).label)}`
                    : ""}
                </div>
                {selectedSession.transcribed_at ? (
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-md border border-success/30 bg-success/10 px-2 py-1.5 text-[11px] text-success">
                    <span className="flex items-center gap-1.5">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {t("recorder.transcribedAt", {
                        when: localizeStartedAt(
                          formatSessionStarted(selectedSession.transcribed_at),
                        ),
                      })}
                    </span>
                    {selectedSession.output_dir ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        icon={<FolderOpen className="h-3.5 w-3.5" />}
                        onClick={() => void openOutput(selectedSession.output_dir)}
                      >
                        {t("recorder.openFolder")}
                      </Button>
                    ) : null}
                  </div>
                ) : null}
              </div>

              <div className="mt-4 space-y-3">
                <Field label={t("recorder.meetingTitle")}>
                  <input
                    className={inputClass}
                    value={title}
                    onChange={(event) => {
                      setTitle(event.target.value);
                      setTitleTouched(true);
                    }}
                    placeholder={sessionTitleSuggestion(selectedSession)}
                    disabled={transcribing}
                  />
                </Field>
                <Field
                  label={t("recorder.participants")}
                  hint={t("recorder.participantsHint")}
                >
                  <input
                    className={inputClass}
                    value={participants}
                    onChange={(event) => setParticipants(event.target.value)}
                    placeholder={t("recorder.participantsPlaceholder")}
                    disabled={transcribing}
                  />
                </Field>
                <div className="grid gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
                  <Field label={t("recorder.localSpeakerLabel")} className="min-w-0">
                    <input
                      className={inputClass}
                      value={localSpeaker}
                      onChange={(event) => setLocalSpeaker(event.target.value)}
                      placeholder={t("recorder.localSpeakerPlaceholder")}
                      disabled={transcribing}
                    />
                  </Field>
                  <Field label={t("recorder.summaryPreset")} className="min-w-0">
                    <Select
                      aria-label={t("recorder.summaryPreset")}
                      value={presetId}
                      onChange={setPresetId}
                      disabled={transcribing || !autoSummarize}
                      options={bootstrap.presets.map((preset) => ({
                        value: preset.id,
                        label: preset.name,
                      }))}
                    />
                  </Field>
                </div>
                <div className="border-t border-subtle pt-3">
                  <Toggle
                    checked={autoSummarize}
                    onChange={setAutoSummarize}
                    label={t("recorder.autoSummarize")}
                    hint={t(
                      autoSummarize
                        ? "recorder.autoSummarizeOnHint"
                        : "recorder.autoSummarizeOffHint",
                    )}
                  />
                </div>
                <div className="flex items-start gap-2">
                  <Checkbox
                    checked={deleteAfter}
                    onCheckedChange={setDeleteAfter}
                    disabled={transcribing}
                    ariaLabel={t("recorder.deleteAfterLabel")}
                    className="mt-0.5"
                  />
                  <span className="min-w-0">
                    <span className="block text-[13px] font-medium text-ink">
                      {t("recorder.deleteAfterLabel")}
                    </span>
                    <span className="mt-0.5 block text-[11px] leading-snug text-muted">
                      {t("recorder.deleteAfterHint")}
                    </span>
                  </span>
                </div>

                {!transcribeCheck.canTranscribe && transcribeCheck.reason ? (
                  <div className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[12px] text-warning">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span className="min-w-0 flex-1">
                      {localizeRecorderReason(transcribeCheck.reason)}
                    </span>
                    <button
                      type="button"
                      className="shrink-0 font-medium text-accent-text hover:text-accent-text-hover"
                      onClick={() => {
                        if (isLocalWhisper && !ffmpegAvailable) {
                          onOpenSettings("engine");
                        } else {
                          onOpenSettings("transcription");
                        }
                      }}
                    >
                      {t("recorder.openSettings")}
                    </button>
                  </div>
                ) : null}

                <Button
                  variant={primaryAction === "transcribe" ? "primary" : "secondary"}
                  size="lg"
                  className="w-full"
                  icon={<Mic className="h-4 w-4" />}
                  busy={transcribing}
                  disabled={!transcribeCheck.canTranscribe || transcribing}
                  onClick={() => void transcribe()}
                >
                  {transcribing
                    ? t("recorder.transcribingEllipsis")
                    : t(autoSummarize ? "recorder.transcribeMoM" : "recorder.transcribeRecording")}
                </Button>
                <p className="text-center text-[11px] leading-snug text-muted">
                  {t("recorder.audioLeavesNote")}
                </p>
              </div>
            </>
          ) : (
            <div className="mt-4 flex flex-col items-center justify-center rounded-lg border border-dashed border-subtle bg-input/50 px-4 py-9 text-center">
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-input text-secondary">
                <Mic className="h-4 w-4" />
              </span>
              <div className="mt-2 text-[13px] font-medium text-ink">
                {t("recorder.selectLocalRecording")}
              </div>
              <p className="mt-1 max-w-[250px] text-[12px] leading-relaxed text-muted">
                {t("recorder.selectLocalRecordingDesc")}
              </p>
            </div>
          )}
        </section>
      </div>
      </div>

      <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted">
        <Wrench className="h-3.5 w-3.5" />
        <span>
          {isLocalWhisper
            ? t("recorder.localWhisperOfflineNote")
            : t("recorder.providerNote", { provider: sttProvider })}
        </span>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => onOpenSettings("transcription")}
        >
          {t("recorder.transcriptionSettings")}
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => onOpenSettings("engine")}
        >
          {t("recorder.engineSettings")}
        </Button>
      </div>
    </div>
  );
}
