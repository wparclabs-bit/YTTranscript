import type {
  AudioDevicesResponse,
  CaptureMode,
  RecorderLevelEvent,
  RecorderStatus,
  RecordingSessionSummary,
  TrackLevel,
} from "../lib/types";

/** dBFS floor for the visual meters (silence .. 0 dBFS). */
export const RECORDER_LEVEL_FLOOR_DB = -60;
/** Meter bar scale floor: below this the bar reads 0%. */
export const RECORDER_METER_FLOOR_DB = -56;
/** Peak at/above this normalized value shows the clip warning. */
export const RECORDER_CLIP_PEAK = 0.98;
/** Peak at/above this value counts as real signal (mirrors the backend). */
export const RECORDER_SIGNAL_PEAK = 0.01;

export type BadgeTone = "muted" | "accent" | "success" | "warning" | "danger";

export type CaptureModeInfo = {
  id: CaptureMode;
  label: string;
  short: string;
  hint: string;
};

export const CAPTURE_MODES: CaptureModeInfo[] = [
  {
    id: "dual",
    label: "Dual Track (Mic + System)",
    short: "Dual",
    hint: "You and the remote participants are captured on separate tracks.",
  },
  {
    id: "mic_only",
    label: "Mic Only",
    short: "Mic",
    hint: "In-person meeting: only the local microphone is captured.",
  },
  {
    id: "system_only",
    label: "System Audio Only",
    short: "System",
    hint: "Webinar or playback: only the Windows output (loopback) is captured.",
  },
];

export function captureModeInfo(mode: CaptureMode | null | undefined): CaptureModeInfo {
  return CAPTURE_MODES.find((item) => item.id === mode) ?? CAPTURE_MODES[0];
}

export function captureModeLabel(mode: CaptureMode | null | undefined): string {
  return captureModeInfo(mode).label;
}

/** Short, unambiguous mode label — never treats a non-dual mode as "Mic only". */
export function captureModeShortLabel(mode: CaptureMode | null | undefined): string {
  if (mode === "system_only") return "System audio only";
  if (mode === "mic_only") return "Mic only";
  return "Dual track";
}

export function sessionModeLabel(mode: CaptureMode | null | undefined): string {
  if (!mode) return "—";
  return captureModeInfo(mode).short;
}

export function formatRecorderDuration(seconds: number | null | undefined): string {
  const safe = Number(seconds);
  const total = Number.isFinite(safe) && safe > 0 ? Math.floor(safe) : 0;
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  const mm = String(minutes).padStart(2, "0");
  const ss = String(secs).padStart(2, "0");
  return hours > 0 ? `${String(hours).padStart(2, "0")}:${mm}:${ss}` : `${mm}:${ss}`;
}

export function formatRecorderSize(bytes: number | null | undefined): string {
  const value = Number(bytes);
  if (!Number.isFinite(value) || value <= 0) return "0 B";
  if (value >= 1024 ** 3) return `${(value / 1024 ** 3).toFixed(2)} GB`;
  if (value >= 1024 ** 2) return `${(value / 1024 ** 2).toFixed(1)} MB`;
  if (value >= 1024) return `${(value / 1024).toFixed(0)} KB`;
  return `${Math.round(value)} B`;
}

/** dBFS for a level; falls back to the normalized peak when dbfs is absent. */
export function levelDbfs(level: TrackLevel | null | undefined): number {
  if (!level) return -120;
  const reported = Number(level.dbfs);
  if (Number.isFinite(reported)) return reported;
  const peak = Math.max(Number(level.rms) || 0, Number(level.peak) || 0);
  if (peak <= 0) return -120;
  return 20 * Math.log10(Math.min(1, peak));
}

/** Map -60..0 dBFS to 0..100 for the RMS fill. */
export function levelPercent(
  level: TrackLevel | null | undefined,
  floorDb: number = RECORDER_LEVEL_FLOOR_DB,
): number {
  if (!level) return 0;
  const db = levelDbfs(level);
  const floor = Number.isFinite(floorDb) ? floorDb : RECORDER_LEVEL_FLOOR_DB;
  const percent = ((db - floor) / (0 - floor)) * 100;
  return Math.max(0, Math.min(100, Math.round(percent)));
}

/**
 * dBFS bar fill for both level meters: -56..0 dBFS → 0..100%.
 * Silent/non-finite values and anything at/below the floor read 0%.
 * -34 dBFS ≈ 39%, -19 dBFS ≈ 66%, -6 dBFS ≈ 89%.
 */
export function levelMeterPercent(level: TrackLevel | null | undefined): number {
  if (!level) return 0;
  const peak = Number(level.peak);
  const db = Number(level.dbfs);
  if (!Number.isFinite(peak) || peak <= 0) return 0;
  if (!Number.isFinite(db) || db <= RECORDER_METER_FLOOR_DB) return 0;
  const percent =
    ((db - RECORDER_METER_FLOOR_DB) / (0 - RECORDER_METER_FLOOR_DB)) * 100;
  return Math.max(0, Math.min(100, Math.round(percent)));
}

/** Normalized peak (0..1) as a 0..100 marker position. */
export function levelPeakPercent(level: TrackLevel | null | undefined): number {
  if (!level) return 0;
  const peak = Number(level.peak);
  if (!Number.isFinite(peak)) return 0;
  return Math.max(0, Math.min(100, Math.round(peak * 100)));
}

export type LevelSignal = "silent" | "signal" | "clip";

export function levelSignal(level: TrackLevel | null | undefined): LevelSignal {
  if (!level) return "silent";
  const peak = Number(level.peak);
  if (!Number.isFinite(peak)) return "silent";
  if (peak >= RECORDER_CLIP_PEAK) return "clip";
  if (peak >= RECORDER_SIGNAL_PEAK) return "signal";
  return "silent";
}

export function isRecorderActiveState(state: string | null | undefined): boolean {
  return state === "recording" || state === "paused";
}

export function isRecorderBusyState(state: string | null | undefined): boolean {
  return state === "recording" || state === "paused" || state === "testing";
}

export function devicesForMode(
  devices: AudioDevicesResponse | null | undefined,
  mode: CaptureMode,
): { mics: AudioDevicesResponse["mics"]; loopbacks: AudioDevicesResponse["loopbacks"] } {
  if (!devices) return { mics: [], loopbacks: [] };
  return {
    mics: mode === "system_only" ? [] : devices.mics,
    loopbacks: mode === "mic_only" ? [] : devices.loopbacks,
  };
}

export function defaultDeviceSelection(
  devices: AudioDevicesResponse | null | undefined,
): { mic: number | null; loopback: number | null } {
  if (!devices) return { mic: null, loopback: null };
  return {
    // The mic seeds to its concrete default; the loopback stays null (Auto),
    // meaning "follow the active Windows output when recording starts".
    mic: devices.default_mic_index ?? devices.mics[0]?.index ?? null,
    loopback: null,
  };
}

/**
 * Selection to keep after a device refresh: Auto (null) stays Auto, a concrete
 * selection still present in the refreshed list is kept, and a concrete
 * selection that disappeared (or an empty loopback list) falls back to Auto.
 */
/** Audio-test length sent by the Live Recorder "Test Audio" button. */
export const AUDIO_TEST_DURATION_SEC = 10;

/** Display label for the system device actually tapped while live. */
export function resolvedSystemDeviceLabel(
  isAuto: boolean,
  name: string | null | undefined,
): string {
  if (name) return isAuto ? `Auto → ${name}` : name;
  return isAuto ? "Auto (Active Windows Output)" : "System loopback";
}

export function resolveLoopbackOnRefresh(
  current: number | null,
  devices: AudioDevicesResponse | null | undefined,
): number | null {
  if (current === null) return null;
  if (!devices || devices.loopbacks.length === 0) return null;
  return devices.loopbacks.some((device) => device.index === current) ? current : null;
}

export type StartValidation = { canStart: boolean; reason: string | null };

export function validateStartRecording({
  status,
  devices,
  mode,
  activeJob,
  micDeviceIndex,
  loopbackDeviceIndex,
}: {
  status: RecorderStatus | null | undefined;
  devices: AudioDevicesResponse | null | undefined;
  mode: CaptureMode;
  activeJob: string | null | undefined;
  micDeviceIndex: number | null;
  loopbackDeviceIndex: number | null;
}): StartValidation {
  const state = status?.state ?? "idle";
  if (isRecorderBusyState(state)) {
    return {
      canStart: false,
      reason:
        state === "testing"
          ? "Finish the audio test before starting a recording."
          : "A recording is already active.",
    };
  }
  if (activeJob === "media" || activeJob === "recorder") {
    return {
      canStart: false,
      reason:
        "A transcription job is running. Wait for it to finish before recording.",
    };
  }
  if (!devices) {
    return { canStart: false, reason: "Loading audio devices…" };
  }
  if (!devices.available) {
    return {
      canStart: false,
      reason:
        devices.error ||
        "No Windows WASAPI audio devices were found. Check Settings → Engine.",
    };
  }
  const wanted = devicesForMode(devices, mode);
  if ((mode === "dual" || mode === "mic_only") && wanted.mics.length === 0) {
    return {
      canStart: false,
      reason: "No microphone was found. Connect a mic and refresh the device list.",
    };
  }
  if ((mode === "dual" || mode === "system_only") && wanted.loopbacks.length === 0) {
    return {
      canStart: false,
      reason:
        "No system audio loopback was found. Play audio once, then refresh the device list.",
    };
  }
  if (
    (mode === "dual" || mode === "mic_only") &&
    (micDeviceIndex === null ||
      !wanted.mics.some((device) => device.index === micDeviceIndex))
  ) {
    return { canStart: false, reason: "Select a microphone for this mode." };
  }
  // Null loopback is Auto: valid whenever at least one loopback exists
  // (checked above); the backend resolves the active Windows output at start.
  if (
    (mode === "dual" || mode === "system_only") &&
    loopbackDeviceIndex !== null &&
    !wanted.loopbacks.some((device) => device.index === loopbackDeviceIndex)
  ) {
    return { canStart: false, reason: "Select a system audio loopback for this mode." };
  }
  return { canStart: true, reason: null };
}

export type TranscriptionValidation = { canTranscribe: boolean; reason: string | null };

export function validateTranscription({
  session,
  sttReady,
  sttProvider,
  ffmpegAvailable,
  recorderState,
  notReadyReason,
}: {
  session: RecordingSessionSummary | null | undefined;
  sttReady: boolean;
  sttProvider: string;
  ffmpegAvailable: boolean;
  recorderState?: string | null;
  notReadyReason?: string | null;
}): TranscriptionValidation {
  if (!session) {
    return { canTranscribe: false, reason: "Select a local recording first." };
  }
  if (session.status === "recording" || session.status === "paused") {
    return {
      canTranscribe: false,
      reason: "Stop the recording before transcribing it.",
    };
  }
  if (isRecorderBusyState(recorderState)) {
    return {
      canTranscribe: false,
      reason: "Stop the active recording before transcribing a local session.",
    };
  }
  if (!sttReady) {
    const fallback =
      sttProvider === "whisper_local"
        ? "Finish the local Whisper setup in Settings → Transcription & Archive."
        : `Add a ${sttProvider} API key in Settings → Transcription.`;
    return { canTranscribe: false, reason: notReadyReason || fallback };
  }
  if (sttProvider === "whisper_local" && !ffmpegAvailable) {
    return {
      canTranscribe: false,
      reason:
        "Local Whisper needs the audio engine (ffmpeg) to read device-native recordings. Install it in Settings → Engine.",
    };
  }
  return { canTranscribe: true, reason: null };
}

export function partitionRecordingSessions(
  sessions: RecordingSessionSummary[],
  activeSessionId: string | null | undefined,
): { recoverable: RecordingSessionSummary[]; local: RecordingSessionSummary[] } {
  const recoverable: RecordingSessionSummary[] = [];
  const local: RecordingSessionSummary[] = [];
  for (const session of sessions) {
    if (activeSessionId && session.session_id === activeSessionId) continue;
    if (session.status === "recording" || session.status === "paused") {
      recoverable.push(session);
    } else {
      local.push(session);
    }
  }
  const byNewest = (a: RecordingSessionSummary, b: RecordingSessionSummary) =>
    String(b.started_at ?? "").localeCompare(String(a.started_at ?? ""));
  recoverable.sort(byNewest);
  local.sort(byNewest);
  return { recoverable, local };
}

export function mergeRecordingSessions(
  listed: RecordingSessionSummary[],
  extra: RecordingSessionSummary[] | null | undefined,
): RecordingSessionSummary[] {
  const merged = new Map<string, RecordingSessionSummary>();
  for (const session of [...(extra ?? []), ...listed]) {
    if (!session?.session_id) continue;
    merged.set(session.session_id, session);
  }
  return [...merged.values()];
}

export function selectSessionId(
  sessions: RecordingSessionSummary[],
  current: string | null | undefined,
): string | null {
  if (current && sessions.some((session) => session.session_id === current)) {
    return current;
  }
  return sessions[0]?.session_id ?? null;
}

export function sessionTitleSuggestion(
  session: RecordingSessionSummary | null | undefined,
): string {
  if (!session) return "Live Meeting";
  const raw = session.started_at;
  const date = raw ? new Date(raw) : null;
  if (!date || Number.isNaN(date.getTime())) return "Live Meeting";
  const pad = (value: number) => String(value).padStart(2, "0");
  return (
    `Live Meeting ${date.getFullYear()}-${pad(date.getMonth() + 1)}-` +
    `${pad(date.getDate())} ${pad(date.getHours())}.${pad(date.getMinutes())}`
  );
}

export function formatSessionStarted(iso: string | null | undefined): string {
  const raw = String(iso ?? "").trim();
  if (!raw) return "Unknown time";
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function sessionStatusBadge(session: RecordingSessionSummary): {
  label: string;
  tone: BadgeTone;
} {
  if (session.transcribed_at) return { label: "Transcribed", tone: "success" };
  if (session.status === "recovered") return { label: "Recovered", tone: "warning" };
  if (session.status === "error") return { label: "Error", tone: "danger" };
  if (session.status === "recording" || session.status === "paused") {
    return { label: "In progress", tone: "accent" };
  }
  return { label: "Recorded", tone: "muted" };
}

export function sessionSignalBadges(session: RecordingSessionSummary): string[] {
  const labels: string[] = [];
  if (session.has_mic_signal) labels.push("Mic");
  if (session.has_system_signal) labels.push("System");
  return labels;
}

/**
 * Selection for the handoff panel right after Stop Recording: the
 * just-stopped session wins whenever it is present in the local list, so
 * the Review & Transcribe form is already filled in without scrolling.
 * Falls back to the previous selection, then the newest local session.
 */
export function handoffSelectedSessionId(
  localSessions: RecordingSessionSummary[],
  stoppedSessionId: string | null | undefined,
  currentId: string | null | undefined,
): string | null {
  if (
    stoppedSessionId &&
    localSessions.some((session) => session.session_id === stoppedSessionId)
  ) {
    return stoppedSessionId;
  }
  return selectSessionId(localSessions, currentId);
}

export type RecorderPrimaryAction = "start" | "stop" | "test" | "transcribe";

/**
 * Exactly one burnt-orange CTA per recorder state.
 *
 * - live recording/paused → Stop Recording
 * - testing → Stop Test
 * - idle with a selected local recording → Transcribe & Generate MoM
 * - idle without a selection → Start Recording
 */
export function recorderPrimaryAction(
  hasSelectedSession: boolean,
  state: string | null | undefined,
): RecorderPrimaryAction {
  if (state === "recording" || state === "paused") return "stop";
  if (state === "testing") return "test";
  return hasSelectedSession ? "transcribe" : "start";
}

export function transcribePrimaryLabel(autoSummarize: boolean): string {
  return autoSummarize ? "Transcribe & Generate MoM" : "Transcribe Recording";
}

export type RecorderPillInfo = {
  state: "recording" | "paused";
  label: string;
  duration: string;
};

export function recorderPillInfo(
  status: RecorderStatus | null | undefined,
): RecorderPillInfo | null {
  if (!status) return null;
  if (status.state !== "recording" && status.state !== "paused") return null;
  return {
    state: status.state,
    label: status.state === "paused" ? "PAUSED" : "REC",
    duration: formatRecorderDuration(status.active_duration_sec),
  };
}

/** Lightweight status shape used while a `recorder_state` event is parsed. */
export function recorderStatusFromEvent(
  payload: Partial<RecorderStatus> & { levels?: RecorderStatus["levels"] },
): RecorderStatus {
  return {
    state: (payload.state as RecorderStatus["state"]) ?? "unknown",
    session_id: payload.session_id ?? null,
    mode: payload.mode ?? null,
    active_duration_sec: Number(payload.active_duration_sec ?? 0) || 0,
    levels: payload.levels ?? { mic: null, system: null },
    devices: payload.devices ?? { mic: null, system: null },
    tracks: payload.tracks ?? {},
    mic_silent_warning: Boolean(payload.mic_silent_warning),
    disk_warning: Boolean(payload.disk_warning),
    disk_free_bytes:
      typeof payload.disk_free_bytes === "number" ? payload.disk_free_bytes : null,
    error: payload.error ?? null,
    backend_available: payload.backend_available !== false,
    worker_alive: Boolean(payload.worker_alive),
    manifest_status: payload.manifest_status ?? null,
    segments: Number(payload.segments ?? 0) || 0,
    warnings: Array.isArray(payload.warnings) ? payload.warnings : [],
    recoverable_sessions: payload.recoverable_sessions ?? [],
  };
}

/** Merge a level event into a status snapshot without touching disk or logs. */
export function applyRecorderLevel(
  status: RecorderStatus,
  event: RecorderLevelEvent,
): RecorderStatus {
  return {
    ...status,
    state: (event.state as RecorderStatus["state"]) ?? status.state,
    session_id: event.session_id ?? status.session_id,
    active_duration_sec: Number(event.active_duration_sec ?? status.active_duration_sec),
    levels: { mic: event.mic, system: event.system },
    mic_silent_warning: Boolean(event.mic_silent_warning),
  };
}
