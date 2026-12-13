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
  Field,
  IconButton,
  Toggle,
  inputClass,
} from "../components/ui";
import { firstMissingReason, readinessItems } from "./settingsWhisperLocal";
import {
  AUDIO_TEST_DURATION_SEC,
  CAPTURE_MODES,
  applyRecorderLevel,
  captureModeLabel,
  captureModeShortLabel,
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
  sessionModeLabel,
  sessionSignalBadges,
  sessionStatusBadge,
  sessionTitleSuggestion,
  transcribePrimaryLabel,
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
  if (state === "recording") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-danger/40 bg-danger/10 px-2.5 py-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-danger">
        <span className="recorder-pulse-dot h-1.5 w-1.5 rounded-full" />
        REC
      </span>
    );
  }
  if (state === "paused") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-warning/40 bg-warning/10 px-2.5 py-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-warning">
        <Pause className="h-3 w-3" />
        PAUSED
      </span>
    );
  }
  if (state === "testing") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-accent/40 bg-accent-soft px-2.5 py-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] text-accent">
        <AudioLines className="h-3 w-3" />
        TEST
      </span>
    );
  }
  return <Badge tone="muted">Idle</Badge>;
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
  const percent = levelMeterPercent(level);
  const peak = levelPeakPercent(level);
  const signal = levelSignal(level);
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-[12px] font-medium text-ink">
          {label} <span className="font-normal text-muted">· {caption}</span>
        </span>
        <span className="font-mono text-[10.5px] tabular-nums text-muted">
          {level ? `${level.dbfs.toFixed(1)} dBFS` : "—"}
        </span>
      </div>
      <div
        role="meter"
        aria-label={`${label} level`}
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
      <div className="mt-1 flex items-center gap-2 text-[10.5px] text-muted">
        <span
          className={
            signal === "clip"
              ? "font-medium text-danger"
              : signal === "signal"
                ? "text-secondary"
                : ""
          }
        >
          {signal === "clip" ? "Clip" : signal === "signal" ? "Signal" : "Silent"}
        </span>
        {level ? (
          <span className="font-mono tabular-nums">
            Peak {Math.round(level.peak * 100)}%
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
      onToast(result.error ?? "Could not list audio devices");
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
      ? firstMissingReason(readinessItems(bootstrap.whisper_status, ffmpegAvailable))
      : "Finish the local Whisper setup in Settings → Transcription & Archive."
    : null;
  const sttBadge = isLocalWhisper
    ? {
        label: sttReady ? "Local Whisper · Ready" : "Local Whisper · Not ready",
        tone: sttReady ? ("success" as const) : ("warning" as const),
      }
    : sttReadiness
      ? sttReadiness.ready
        ? {
            label: sttReadiness.reused_from_ai ? "AI key reused" : "Key ready",
            tone: "success" as const,
          }
        : sttReadiness.locked
          ? { label: "Key locked", tone: "danger" as const }
          : { label: "Key missing", tone: "warning" as const }
      : {
          label:
            sttInfo?.status === "configured"
              ? "Key configured"
              : sttInfo?.status === "reusing_ai_profile"
                ? "AI key reused"
                : sttInfo?.status === "locked_other_pc"
                  ? "Key locked"
                  : "Key missing",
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
      onToast(startCheck.reason ?? "Recording cannot start yet");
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
      onToast(result.error ?? "Could not start recording");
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
      onToast(result.error ?? "Could not pause the recording");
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
      onToast(result.error ?? "Could not resume the recording");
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
      onToast(result.error ?? "Could not stop the recording");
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
        ? `Recording saved locally · ${formatRecorderDuration(saved.active_duration_sec)}`
        : "Recording saved locally — ready to transcribe when you are.",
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
      onToast(result.error ?? "Could not start the audio test");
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
      onToast(result.error ?? "Could not stop the audio test");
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
      onToast(result.error ?? "Could not recover the session");
      return;
    }
    setSelectedId(sessionId);
    setTitleTouched(false);
    await refreshSessions();
    onToast("Recording recovered. Review it, then transcribe.");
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
      onToast(result.error ?? "Could not discard the session");
      return;
    }
    await refreshSessions();
    onToast("Interrupted recording discarded");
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
      onToast(result.error ?? "Could not delete the recording");
      return;
    }
    if (selectedId === sessionId) setSelectedId(null);
    await refreshSessions();
    onToast("Local recording deleted");
  };

  const transcribe = async () => {
    if (!selectedSession || !transcribeCheck.canTranscribe) {
      onToast(transcribeCheck.reason ?? "Select a local recording first");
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
      onToast(result.error ?? "Could not start the transcription");
      return;
    }
    onToast(
      autoSummarize
        ? "Transcribing and generating the MoM…"
        : "Transcribing the recording…",
    );
  };

  const cancelTranscription = async () => {
    const result = await bridge.cancel_active_job();
    if (!result.ok) {
      onToast(result.error ?? "Could not cancel the job");
      return;
    }
    onToast("Cancelling the transcription…");
  };

  const openOutput = async (path: string | null) => {
    if (!path) return;
    const result = await bridge.open_result_folder(path);
    if (!result.ok) onToast(result.error ?? "Could not open the output folder");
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
          <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-accent" />
          <span>
            <span className="font-medium text-ink">100% local</span> — recordings stay on
            this PC; nothing is uploaded until you click Transcribe.
          </span>
        </p>
        <span
          className={`inline-flex items-center gap-1.5 text-[11.5px] ${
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
              ? "Local Whisper ready (offline)"
              : "Local Whisper not ready"
            : sttBadge.label}
        </span>
      </div>

      {partition.recoverable.length > 0 ? (
        <section
          aria-label="Interrupted recordings"
          className="rounded-xl border border-warning/30 bg-warning/10 p-4"
        >
          <div className="flex items-start gap-3">
            <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-warning/15 text-warning">
              <AlertTriangle className="h-4 w-4" />
            </span>
            <div className="min-w-0 flex-1">
              <h3 className="text-[13px] font-semibold text-ink">
                Interrupted recording
                {partition.recoverable.length === 1 ? "" : "s"} found
              </h3>
              <p className="mt-0.5 text-[12px] leading-relaxed text-secondary">
                These sessions were not stopped cleanly. Recover them to transcribe,
                or discard the local audio.
              </p>
              <ul className="mt-3 space-y-2">
                {partition.recoverable.map((session) => (
                  <li
                    key={session.session_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-warning/20 bg-surface/70 px-3 py-2"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-[12.5px] font-medium text-ink">
                        {formatSessionStarted(session.started_at)}
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1.5 font-mono text-[10.5px] text-muted">
                        <span>{formatRecorderDuration(session.active_duration_sec)}</span>
                        <span>·</span>
                        <span>{formatRecorderSize(session.size_bytes)}</span>
                        <span>·</span>
                        <span>{sessionModeLabel(session.mode)}</span>
                        {sessionSignalBadges(session).length > 0 ? (
                          <>
                            <span>·</span>
                            <span>{sessionSignalBadges(session).join(" + ")}</span>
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
                        Recover
                      </Button>
                      <Button
                        size="sm"
                        variant="danger"
                        onClick={() => void discardSession(session.session_id)}
                        disabled={busy || transcribing}
                      >
                        {discardArm === session.session_id ? "Confirm discard" : "Discard"}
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
                <Badge tone="muted">{captureModeLabel(liveMode)}</Badge>
                {status.state === "testing" ? (
                  <Badge tone="muted">No files written</Badge>
                ) : (
                  <Badge tone="muted">
                    {status.segments > 0
                      ? `${status.segments} segment${status.segments === 1 ? "" : "s"} saved`
                      : "First segment open"}
                  </Badge>
                )}
              </div>
              <div className="mt-3 font-mono text-[42px] leading-none tabular-nums text-ink">
                {formatRecorderDuration(status.active_duration_sec)}
              </div>
              <div className="mt-2 max-w-[560px] truncate text-[12px] text-muted">
                {status.state === "testing"
                  ? `Testing ${captureModeShortLabel(liveMode)} — nothing is written to disk.`
                  : `Session ${status.session_id ?? "—"} · ${
                      status.manifest_status ?? status.state
                    }`}
              </div>
              <div className="mt-1 max-w-[560px] truncate text-[11.5px] text-muted">
                {liveMode !== "system_only" ? (
                  <>
                    {modeDevices.mics.find(
                      (device) => device.index === status.devices.mic?.index,
                    )?.name ??
                      status.devices.mic?.name ??
                      "No microphone"}
                    {liveMode !== "mic_only" ? " · " : ""}
                  </>
                ) : null}
                {liveMode !== "mic_only"
                  ? resolvedSystemDeviceLabel(
                      loopbackIndex === null,
                      status.devices.system?.name,
                    )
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
                  Stop Test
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
                    {status.state === "paused" ? "Resume" : "Pause"}
                  </Button>
                  <Button
                    variant="primary"
                    size="lg"
                    icon={<Square className="h-4 w-4" />}
                    busy={busy}
                    onClick={() => void stopRecording()}
                  >
                    Stop Recording
                  </Button>
                </>
              )}
            </div>
          </div>

          <div className="mt-5 grid gap-4 border-t border-subtle pt-4 sm:grid-cols-2">
            {liveMode !== "system_only" ? (
              <LevelMeter
                label="Microphone"
                caption="You"
                level={levels.mic}
                tone="mic"
              />
            ) : null}
            {liveMode !== "mic_only" ? (
              <LevelMeter
                label="System Audio"
                caption="Remote"
                level={levels.system}
                tone="system"
              />
            ) : null}
          </div>

          {status.mic_silent_warning ? (
            <div
              role="status"
              className="mt-4 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[11.5px] text-warning"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              No microphone signal detected — check the mute switch or Windows mic
              privacy settings.
            </div>
          ) : null}
          {status.disk_warning ? (
            <div
              role="status"
              className="mt-2 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[11.5px] text-warning"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              Low disk space (&lt; 2 GB). Stop soon and free some space.
            </div>
          ) : null}
          {status.error ? (
            <div
              role="alert"
              className="mt-2 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-[11.5px] text-danger"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {status.error}
            </div>
          ) : null}
        </section>
      ) : (
        <section className="panel-enter rounded-xl border border-subtle bg-surface p-5 lg:col-start-1">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h3 className="text-[13px] font-semibold text-ink">Capture setup</h3>
              <p className="mt-1 max-w-[560px] text-[12px] leading-relaxed text-muted">
                Record the local microphone and the Windows system output on separate
                tracks, so the transcript can tell you apart from the remote side.
              </p>
            </div>
            <span className="flex items-center gap-1.5">
              <span className="font-mono text-[10.5px] text-muted">
                {status.disk_free_bytes
                  ? `${formatRecorderSize(status.disk_free_bytes)} free`
                  : "Disk free —"}
              </span>
              <IconButton
                label="Refresh audio devices"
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
            aria-label="Capture mode"
            className="mt-4 grid gap-2 sm:grid-cols-3"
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
                  className={`rounded-lg border px-3 py-2.5 text-left transition-colors duration-150 ${
                    selected
                      ? "border-accent/50 bg-accent-soft"
                      : "border-subtle bg-input hover:border-strong hover:bg-hover"
                  }`}
                >
                  <span className="flex items-center gap-1.5 text-[12.5px] font-semibold text-ink">
                    {selected ? <Check className="h-3.5 w-3.5 text-accent" /> : null}
                    {item.label}
                  </span>
                  <span className="mt-0.5 block text-[11px] leading-snug text-muted">
                    {item.hint}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {mode !== "system_only" ? (
              <Field label="Microphone">
                <select
                  className={inputClass}
                  value={micIndex ?? ""}
                  onChange={(event) => setMicIndex(Number(event.target.value))}
                  disabled={busy || !available.mics.length}
                >
                  {available.mics.length === 0 ? (
                    <option value="">No microphone found</option>
                  ) : null}
                  {available.mics.map((device) => (
                    <option key={device.index} value={device.index}>
                      {device.name}
                    </option>
                  ))}
                </select>
                <span className="mt-1 block font-mono text-[10.5px] text-muted">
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
              <Field label="System audio (loopback)">
                <select
                  className={`${inputClass} w-full min-w-0`}
                  value={loopbackIndex ?? "auto"}
                  onChange={(event) =>
                    setLoopbackIndex(
                      event.target.value === "auto"
                        ? null
                        : Number(event.target.value),
                    )
                  }
                  disabled={busy || !available.loopbacks.length}
                >
                  <option value="auto">Auto (Active Windows Output)</option>
                  {available.loopbacks.length === 0 ? (
                    <option value="">No loopback found</option>
                  ) : null}
                  {available.loopbacks.map((device) => (
                    <option key={device.index} value={device.index}>
                      {device.is_default ||
                      device.index === devices?.default_loopback_index
                        ? `${device.name} (Active Windows Output)`
                        : device.name}
                    </option>
                  ))}
                </select>
                <span className="mt-1 block text-[11px] leading-snug text-muted">
                  Auto follows your current Windows output (speakers, headphones, or
                  FxSound) when you start. If System stays silent, match the Windows
                  output — or pick a specific device.
                </span>
                <span className="mt-1 block font-mono text-[10.5px] text-muted">
                  {loopbackDisplayDevice?.sample_rate ?? "—"} Hz ·{" "}
                  {loopbackDisplayDevice?.channels ?? "—"} ch
                </span>
              </Field>
            ) : null}
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              icon={<Play className="h-3.5 w-3.5" />}
              onClick={() => void startTest()}
              disabled={busy || !startCheck.canStart}
            >
              Test Audio ({AUDIO_TEST_DURATION_SEC}s)
            </Button>
            <span className="text-[11.5px] leading-snug text-muted">
              Opens the selected devices for ten seconds (Stop Test ends it anytime);
              nothing is saved.
            </span>
          </div>

          {status.error ? (
            <div
              role="alert"
              className="mt-4 flex items-start gap-2 rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-[11.5px] text-danger"
            >
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {status.error}
            </div>
          ) : null}
          {!startCheck.canStart && startCheck.reason ? (
            <div className="mt-4 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[11.5px] text-warning">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {startCheck.reason}
            </div>
          ) : null}

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-subtle pt-4">
            <span className="flex items-center gap-1.5 text-[11.5px] text-muted">
              <AudioLines className="h-3.5 w-3.5" />
              {status.worker_alive
                ? "Recorder engine ready"
                : "The engine starts when you record or test."}
            </span>
            <Button
              variant={primaryAction === "start" ? "primary" : "secondary"}
              size="lg"
              icon={<Mic className="h-4 w-4" />}
              busy={busy}
              disabled={!startCheck.canStart}
              onClick={() => void startRecording()}
            >
              Start Recording
            </Button>
          </div>
        </section>
      )}

      {status.state === "stopped" && status.session_id ? (
        <div className="flex items-center gap-2 rounded-lg border border-success/30 bg-success/10 px-3 py-2 text-[11.5px] text-success lg:col-start-1">
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
          Recording saved locally — review it in the transcription panel when you are ready.
        </div>
      ) : null}

      {transcribing && job ? (
        <section
          aria-label="Transcription progress"
          className="rounded-xl border border-accent/30 bg-surface p-4 lg:col-start-1"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <Loader2 className="h-4 w-4 shrink-0 animate-spin text-accent" />
              <div className="min-w-0">
                <div className="truncate text-[12.5px] font-medium text-ink">
                  {job.stage_label || "Transcribing recording"}
                </div>
                <div className="truncate text-[11px] text-muted">
                  {job.current_title} · {Math.round((job.progress ?? 0) * 100)}%
                </div>
              </div>
            </div>
            <Button size="sm" variant="danger" onClick={() => void cancelTranscription()}>
              Cancel job
            </Button>
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-input">
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-300"
              style={{ width: `${Math.round((job.progress ?? 0) * 100)}%` }}
            />
          </div>
          <p className="mt-2 text-[11px] text-muted">
            Cancelling stops the transcription job only; the local recording stays on
            this PC.
          </p>
        </section>
      ) : null}

      <div className="grid gap-4 lg:contents">
        <section className="rounded-xl border border-subtle bg-surface p-5 lg:col-start-1">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h3 className="text-[13px] font-semibold text-ink">Local recordings</h3>
              <p className="mt-1 text-[12px] leading-relaxed text-muted">
                Stored in <span className="font-mono text-[11px]">data/recordings/</span>.
                Select a session to transcribe — nothing is sent automatically.
              </p>
            </div>
            <IconButton
              label="Refresh local recordings"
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
              <div className="mt-2 text-[12.5px] font-medium text-ink">
                No local recordings yet
              </div>
              <p className="mt-1 max-w-[280px] text-[11.5px] leading-relaxed text-muted">
                Start a recording above. When you stop, it appears here for an explicit
                Transcribe step.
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
                            {badge.label}
                          </Badge>
                        ) : null}
                        <div className="mt-1 truncate text-[12.5px] font-medium text-ink">
                          {formatSessionStarted(session.started_at)}
                        </div>
                        <div className="mt-0.5 flex items-center gap-1.5 font-mono text-[10.5px] text-muted">
                          <Clock className="h-3 w-3" />
                          {formatRecorderDuration(session.active_duration_sec)}
                          <span>·</span>
                          {formatRecorderSize(session.size_bytes)}
                          <span>·</span>
                          <span>{sessionModeLabel(session.mode)}</span>
                          {sessionSignalBadges(session).length > 0 ? (
                            <>
                              <span>·</span>
                              <span>{sessionSignalBadges(session).join(" + ")}</span>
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
                          {active ? "Selected" : "Select"}
                        </Button>
                        <Button
                          size="sm"
                          variant="danger"
                          aria-label={
                            deleteArm === session.session_id
                              ? "Confirm delete local recording"
                              : "Delete local recording"
                          }
                          onClick={() => void deleteSession(session.session_id)}
                          disabled={busy || transcribing}
                        >
                          {deleteArm === session.session_id ? (
                            "Confirm delete"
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

        <section className="min-w-0 rounded-xl border border-subtle bg-surface p-5 lg:col-start-2 lg:row-start-1">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h3 className="text-[13px] font-semibold text-ink">
                Ready to transcribe
              </h3>
              <p className="mt-1 text-[12px] leading-relaxed text-muted">
                The microphone becomes <span className="font-medium text-secondary">You</span>{" "}
                and the loopback becomes{" "}
                <span className="font-medium text-secondary">Remote</span>. Review the
                details before sending audio to the provider.
              </p>
            </div>
            {sttBadge.tone !== "success" ? (
              <Badge tone={sttBadge.tone}>{sttBadge.label}</Badge>
            ) : null}
          </div>

          {selectedSession ? (
            <>
              <div className="mt-4 rounded-lg border border-subtle bg-input px-3 py-3">
                <div className="truncate text-[12.5px] font-medium text-ink">
                  {formatSessionStarted(selectedSession.started_at)}
                </div>
                <div className="mt-0.5 font-mono text-[10.5px] text-muted">
                  {formatRecorderDuration(selectedSession.active_duration_sec)} ·{" "}
                  {formatRecorderSize(selectedSession.size_bytes)} ·{" "}
                  {selectedSession.segments} seg · {sessionModeLabel(selectedSession.mode)}
                  {sessionSignalBadges(selectedSession).length > 0
                    ? ` · ${sessionSignalBadges(selectedSession).join(" + ")}`
                    : ""}
                  {sessionStatusBadge(selectedSession).label !== "Recorded"
                    ? ` · ${sessionStatusBadge(selectedSession).label}`
                    : ""}
                </div>
                {selectedSession.transcribed_at ? (
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-md border border-success/30 bg-success/10 px-2 py-1.5 text-[11px] text-success">
                    <span className="flex items-center gap-1.5">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Transcribed {formatSessionStarted(selectedSession.transcribed_at)}
                    </span>
                    {selectedSession.output_dir ? (
                      <Button
                        size="sm"
                        variant="ghost"
                        icon={<FolderOpen className="h-3.5 w-3.5" />}
                        onClick={() => void openOutput(selectedSession.output_dir)}
                      >
                        Open folder
                      </Button>
                    ) : null}
                  </div>
                ) : null}
              </div>

              <div className="mt-4 space-y-3">
                <Field label="Meeting title">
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
                  label="Participants"
                  hint="optional — never invented"
                >
                  <input
                    className={inputClass}
                    value={participants}
                    onChange={(event) => setParticipants(event.target.value)}
                    placeholder="Pak Vincent, Mbak Wulan"
                    disabled={transcribing}
                  />
                </Field>
                <div className="grid gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
                  <Field label="Local speaker label" className="min-w-0">
                    <input
                      className={inputClass}
                      value={localSpeaker}
                      onChange={(event) => setLocalSpeaker(event.target.value)}
                      placeholder="You"
                      disabled={transcribing}
                    />
                  </Field>
                  <Field label="Summary preset" className="min-w-0">
                    <select
                      className={`${inputClass} w-full min-w-0`}
                      value={presetId}
                      onChange={(event) => setPresetId(event.target.value)}
                      disabled={transcribing || !autoSummarize}
                    >
                      {bootstrap.presets.map((preset) => (
                        <option key={preset.id} value={preset.id}>
                          {preset.name}
                        </option>
                      ))}
                    </select>
                  </Field>
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <Toggle
                    checked={autoSummarize}
                    onChange={setAutoSummarize}
                    label="Auto-Summarize"
                    hint={
                      autoSummarize
                        ? "Runs the selected preset right after the transcript is saved."
                        : "Transcript only — summarize later in Document Studio."
                    }
                  />
                </div>
                <label className="flex items-start gap-2 rounded-lg border border-subtle bg-input px-3 py-2.5">
                  <input
                    type="checkbox"
                    checked={deleteAfter}
                    onChange={(event) => setDeleteAfter(event.target.checked)}
                    disabled={transcribing}
                    className="mt-0.5 h-3.5 w-3.5 shrink-0 accent-[var(--accent)]"
                  />
                  <span className="min-w-0">
                    <span className="block text-[12.5px] font-medium text-ink">
                      Delete local recording after successful transcription
                    </span>
                    <span className="mt-0.5 block text-[11.5px] leading-snug text-muted">
                      Off by default. Partial or cancelled jobs never delete audio.
                    </span>
                  </span>
                </label>

                {!transcribeCheck.canTranscribe && transcribeCheck.reason ? (
                  <div className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-[11.5px] text-warning">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span className="min-w-0 flex-1">{transcribeCheck.reason}</span>
                    <button
                      type="button"
                      className="shrink-0 font-medium text-accent hover:text-accent-hover"
                      onClick={() => {
                        if (isLocalWhisper && !ffmpegAvailable) {
                          onOpenSettings("engine");
                        } else {
                          onOpenSettings("transcription");
                        }
                      }}
                    >
                      Open settings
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
                    ? "Transcribing…"
                    : transcribePrimaryLabel(autoSummarize)}
                </Button>
                <p className="text-center text-[11px] leading-snug text-muted">
                  Audio leaves this PC only when you start this job. Progress and
                  cancel stay on this page.
                </p>
              </div>
            </>
          ) : (
            <div className="mt-4 flex flex-col items-center justify-center rounded-lg border border-dashed border-subtle bg-input/50 px-4 py-9 text-center">
              <span className="flex h-9 w-9 items-center justify-center rounded-full bg-input text-secondary">
                <Mic className="h-4 w-4" />
              </span>
              <div className="mt-2 text-[12.5px] font-medium text-ink">
                Select a local recording
              </div>
              <p className="mt-1 max-w-[250px] text-[11.5px] leading-relaxed text-muted">
                Stop a recording and it appears here automatically, ready for the
                meeting title, participants and summary preset.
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
            ? "Local Whisper keeps the whole pipeline offline."
            : `Transcription uses the configured ${sttProvider} provider.`}
        </span>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => onOpenSettings("transcription")}
        >
          Transcription settings
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => onOpenSettings("engine")}
        >
          Engine settings
        </Button>
      </div>
    </div>
  );
}
