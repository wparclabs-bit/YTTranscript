import test from "node:test";
import assert from "node:assert/strict";

import {
  AUDIO_TEST_DURATION_SEC,
  CAPTURE_MODES,
  RECORDER_LEVEL_FLOOR_DB,
  applyRecorderLevel,
  captureModeLabel,
  captureModeShortLabel,
  defaultDeviceSelection,
  devicesForMode,
  formatRecorderDuration,
  formatRecorderSize,
  formatSessionStarted,
  handoffSelectedSessionId,
  levelDbfs,
  levelMeterPercent,
  levelPeakPercent,
  levelPercent,
  levelSignal,
  mergeRecordingSessions,
  partitionRecordingSessions,
  recorderPillInfo,
  recorderPrimaryAction,
  recorderStatusFromEvent,
  resolveLoopbackOnRefresh,
  resolvedSystemDeviceLabel,
  selectSessionId,
  sessionModeLabel,
  sessionStatusBadge,
  sessionTitleSuggestion,
  transcribePrimaryLabel,
  validateStartRecording,
  validateTranscription,
} from "../src/views/liveRecorderState.ts";
import type {
  AudioDeviceInfo,
  AudioDevicesResponse,
  RecorderStatus,
  RecordingSessionSummary,
} from "../src/lib/types.ts";

function device(index: number, name: string, loopback = false): AudioDeviceInfo {
  return {
    index,
    name,
    host_api: "Windows WASAPI",
    sample_rate: 48000,
    channels: 2,
    max_output_channels: 0,
    is_loopback: loopback,
    is_default: index === (loopback ? 25 : 20),
  };
}

function makeDevices(
  overrides: Partial<AudioDevicesResponse> = {},
): AudioDevicesResponse {
  return {
    available: true,
    error: null,
    mics: [device(20, "Mic A"), device(21, "Mic B")],
    loopbacks: [device(25, "Out A [Loopback]", true)],
    default_mic_index: 20,
    default_loopback_index: 25,
    ...overrides,
  };
}

function makeStatus(overrides: Partial<RecorderStatus> = {}): RecorderStatus {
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
    ...overrides,
  };
}

function makeSession(
  overrides: Partial<RecordingSessionSummary> = {},
): RecordingSessionSummary {
  return {
    session_id: "rec_a",
    status: "completed",
    mode: "dual",
    started_at: "2026-12-12T09:00:00+00:00",
    ended_at: "2026-12-12T09:10:00+00:00",
    active_duration_sec: 600,
    segments: 10,
    size_bytes: 18 * 1024 * 1024,
    has_mic_signal: true,
    has_system_signal: true,
    transcribed_at: null,
    output_dir: null,
    devices: {},
    ...overrides,
  };
}

test("formatRecorderDuration renders mm:ss and hh:mm:ss with safe clamps", () => {
  assert.equal(formatRecorderDuration(0), "00:00");
  assert.equal(formatRecorderDuration(59), "00:59");
  assert.equal(formatRecorderDuration(65), "01:05");
  assert.equal(formatRecorderDuration(600), "10:00");
  assert.equal(formatRecorderDuration(3661), "01:01:01");
  assert.equal(formatRecorderDuration(7200), "02:00:00");
  assert.equal(formatRecorderDuration(-12), "00:00");
  assert.equal(formatRecorderDuration(Number.NaN), "00:00");
});

test("formatRecorderSize renders B/KB/MB/GB with a zero fallback", () => {
  assert.equal(formatRecorderSize(0), "0 B");
  assert.equal(formatRecorderSize(-1), "0 B");
  assert.equal(formatRecorderSize(512), "512 B");
  assert.equal(formatRecorderSize(1536), "2 KB");
  assert.equal(formatRecorderSize(5.5 * 1024 * 1024), "5.5 MB");
  assert.equal(formatRecorderSize(2.25 * 1024 ** 3), "2.25 GB");
});

test("levelPercent maps -60..0 dBFS onto the 0..100 meter and clamps", () => {
  assert.equal(levelPercent(null), 0);
  assert.equal(levelPercent({ rms: 0, peak: 0, dbfs: -120 }), 0);
  assert.equal(levelPercent({ rms: 0.01, peak: 0.01, dbfs: -60 }), 0);
  assert.equal(levelPercent({ rms: 0.03, peak: 0.03, dbfs: -30 }), 50);
  assert.equal(levelPercent({ rms: 1, peak: 1, dbfs: 0 }), 100);
  assert.equal(levelPercent({ rms: 1.2, peak: 1.2, dbfs: 6 }), 100);
  assert.equal(RECORDER_LEVEL_FLOOR_DB, -60);
  // Missing dbfs falls back to the normalized peak (0.5 peak = -6 dBFS).
  assert.ok(Math.abs(levelDbfs({ rms: 0.5, peak: 0.5, dbfs: Number.NaN }) + 6.0206) < 1e-3);
});

test("peak marker and clip/signal status follow the normalized peak", () => {
  assert.equal(levelPeakPercent(null), 0);
  assert.equal(levelPeakPercent({ rms: 0.2, peak: 0.5, dbfs: -12 }), 50);
  assert.equal(levelPeakPercent({ rms: 1.4, peak: 1.4, dbfs: 0 }), 100);
  assert.equal(levelSignal(null), "silent");
  assert.equal(levelSignal({ rms: 0.001, peak: 0.001, dbfs: -60 }), "silent");
  assert.equal(levelSignal({ rms: 0.2, peak: 0.5, dbfs: -12 }), "signal");
  assert.equal(levelSignal({ rms: 1, peak: 0.99, dbfs: 0 }), "clip");
});

test("capture mode labels and per-mode device filters", () => {
  assert.equal(CAPTURE_MODES.length, 3);
  assert.equal(captureModeLabel("dual"), "Dual Track (Mic + System)");
  assert.equal(captureModeLabel("mic_only"), "Mic Only");
  assert.equal(captureModeLabel(null), "Dual Track (Mic + System)");
  assert.equal(sessionModeLabel("system_only"), "System");
  assert.equal(sessionModeLabel(null), "—");

  const devices = makeDevices();
  assert.equal(devicesForMode(devices, "dual").mics.length, 2);
  assert.equal(devicesForMode(devices, "dual").loopbacks.length, 1);
  assert.equal(devicesForMode(devices, "mic_only").loopbacks.length, 0);
  assert.equal(devicesForMode(devices, "system_only").mics.length, 0);
  // Loopback defaults to Auto (null); only the mic is seeded to a concrete default.
  assert.deepEqual(defaultDeviceSelection(devices), { mic: 20, loopback: null });
  assert.deepEqual(defaultDeviceSelection(null), { mic: null, loopback: null });
});

test("start recording CTA requires the devices for the selected mode", () => {
  const base = {
    status: makeStatus(),
    devices: makeDevices(),
    mode: "dual" as const,
    activeJob: null,
    micDeviceIndex: 20,
    loopbackDeviceIndex: 25,
  };
  assert.deepEqual(validateStartRecording(base), { canStart: true, reason: null });

  const noMic = makeDevices({ mics: [] });
  assert.match(
    validateStartRecording({ ...base, devices: noMic }).reason ?? "",
    /microphone/i,
  );
  const noLoop = makeDevices({ loopbacks: [] });
  assert.match(
    validateStartRecording({ ...base, devices: noLoop }).reason ?? "",
    /loopback/i,
  );
  // A mode that does not use the missing device still starts.
  assert.equal(
    validateStartRecording({ ...base, devices: noLoop, mode: "mic_only" }).canStart,
    true,
  );
  assert.equal(
    validateStartRecording({ ...base, devices: noMic, mode: "system_only" }).canStart,
    true,
  );
  assert.equal(
    validateStartRecording({ ...base, micDeviceIndex: 99 }).canStart,
    false,
  );
});

test("Auto loopback (null) is valid for dual and system_only when loopbacks exist", () => {
  const base = {
    status: makeStatus(),
    devices: makeDevices(),
    activeJob: null,
    micDeviceIndex: 20,
    loopbackDeviceIndex: null,
  };
  // dual + null, loopbacks present -> valid (Auto resolves on the backend).
  assert.deepEqual(validateStartRecording({ ...base, mode: "dual" }), {
    canStart: true,
    reason: null,
  });
  // dual + null, no loopbacks -> still invalid.
  assert.equal(
    validateStartRecording({ ...base, mode: "dual", devices: makeDevices({ loopbacks: [] }) })
      .canStart,
    false,
  );
  // system_only + null -> valid; mic_only + null -> valid (loopback ignored).
  assert.equal(validateStartRecording({ ...base, mode: "system_only" }).canStart, true);
  assert.equal(validateStartRecording({ ...base, mode: "mic_only" }).canStart, true);
  // Backend unavailable still blocks Auto.
  assert.equal(
    validateStartRecording({
      ...base,
      mode: "dual",
      devices: makeDevices({ available: false, error: "WASAPI unavailable" }),
    }).canStart,
    false,
  );
  // Concrete unknown loopback index still fails in dual and system_only.
  assert.equal(
    validateStartRecording({ ...base, mode: "dual", loopbackDeviceIndex: 999 }).canStart,
    false,
  );
  assert.equal(
    validateStartRecording({ ...base, mode: "system_only", loopbackDeviceIndex: 999 })
      .canStart,
    false,
  );
});

test("resolveLoopbackOnRefresh keeps Auto and still-present concrete selections", () => {
  const devices = makeDevices();
  // 1. Current null (Auto) stays null.
  assert.equal(resolveLoopbackOnRefresh(null, devices), null);
  // 2. Concrete selection still present in the refreshed list is kept.
  assert.equal(resolveLoopbackOnRefresh(25, devices), 25);
  // 3. Concrete selection gone/unplugged falls back to Auto.
  assert.equal(resolveLoopbackOnRefresh(22, devices), null);
  assert.equal(resolveLoopbackOnRefresh(999, devices), null);
  // 4. Empty loopback list -> null.
  assert.equal(resolveLoopbackOnRefresh(25, makeDevices({ loopbacks: [] })), null);
  assert.equal(resolveLoopbackOnRefresh(null, makeDevices({ loopbacks: [] })), null);
});

test("levelMeterPercent maps dBFS onto a readable -56..0 bar", () => {
  // Silence and unusable values collapse to 0%.
  assert.equal(levelMeterPercent(null), 0);
  assert.equal(levelMeterPercent({ rms: 0, peak: 0, dbfs: -60 }), 0);
  assert.equal(levelMeterPercent({ rms: 0, peak: 0, dbfs: Number.NEGATIVE_INFINITY }), 0);
  assert.equal(levelMeterPercent({ rms: 0, peak: 0, dbfs: Number.NaN }), 0);
  assert.equal(levelMeterPercent({ rms: 0, peak: 0, dbfs: -56 }), 0);
  // A normal speaking level stays clearly visible.
  const quiet = levelMeterPercent({ rms: 0.02, peak: 0.07, dbfs: -34 });
  assert.ok(quiet >= 35 && quiet <= 45, `-34 dBFS -> ${quiet}%`);
  const mid = levelMeterPercent({ rms: 0.11, peak: 0.2, dbfs: -19 });
  assert.ok(mid >= 60 && mid <= 72, `-19 dBFS -> ${mid}%`);
  const loud = levelMeterPercent({ rms: 0.5, peak: 0.6, dbfs: -6 });
  assert.ok(loud >= 85 && loud <= 95, `-6 dBFS -> ${loud}%`);
  assert.equal(levelMeterPercent({ rms: 1, peak: 1, dbfs: 0 }), 100);
});

test("captureModeShortLabel names all three modes without a dual fallback", () => {
  assert.equal(captureModeShortLabel("dual"), "Dual track");
  assert.equal(captureModeShortLabel("mic_only"), "Mic only");
  assert.equal(captureModeShortLabel("system_only"), "System audio only");
  assert.equal(captureModeShortLabel(null), "Dual track");
});

test("audio test duration is locked to 10 seconds", () => {
  assert.equal(AUDIO_TEST_DURATION_SEC, 10);
});

test("resolved system device label shows Auto → actual device name", () => {
  assert.equal(
    resolvedSystemDeviceLabel(true, "FxSound Speakers [Loopback]"),
    "Auto → FxSound Speakers [Loopback]",
  );
  assert.equal(
    resolvedSystemDeviceLabel(false, "FxSound Speakers [Loopback]"),
    "FxSound Speakers [Loopback]",
  );
  assert.equal(resolvedSystemDeviceLabel(true, null), "Auto (Active Windows Output)");
  assert.equal(resolvedSystemDeviceLabel(false, null), "System loopback");
});

test("start recording CTA blocks active sessions and media jobs only", () => {
  const base = {
    devices: makeDevices(),
    mode: "dual" as const,
    activeJob: null,
    micDeviceIndex: 20,
    loopbackDeviceIndex: 25,
  };
  for (const state of ["recording", "paused", "testing"] as const) {
    assert.equal(
      validateStartRecording({ ...base, status: makeStatus({ state }) }).canStart,
      false,
      state,
    );
  }
  assert.equal(
    validateStartRecording({
      ...base,
      status: makeStatus(),
      activeJob: "media",
    }).canStart,
    false,
  );
  assert.equal(
    validateStartRecording({
      ...base,
      status: makeStatus(),
      activeJob: "recorder",
    }).canStart,
    false,
  );
  // Downloads/summaries are independent of the recorder (ADR 0013 §7).
  assert.equal(
    validateStartRecording({
      ...base,
      status: makeStatus(),
      activeJob: "download",
    }).canStart,
    true,
  );
  assert.equal(
    validateStartRecording({
      ...base,
      status: makeStatus(),
      devices: makeDevices({ available: false, error: "WASAPI unavailable" }),
    }).reason,
    "WASAPI unavailable",
  );
});

test("transcription CTA enforces the selected session and provider readiness", () => {
  const session = makeSession();
  assert.equal(validateTranscription({
    session: null,
    sttReady: true,
    sttProvider: "deepgram",
    ffmpegAvailable: true,
  }).canTranscribe, false);
  assert.match(
    validateTranscription({
      session,
      sttReady: false,
      sttProvider: "deepgram",
      ffmpegAvailable: true,
    }).reason ?? "",
    /deepgram.*key/i,
  );
  assert.equal(
    validateTranscription({
      session,
      sttReady: false,
      sttProvider: "whisper_local",
      ffmpegAvailable: false,
      notReadyReason: "Install FFmpeg sidecar",
    }).reason,
    "Install FFmpeg sidecar",
  );
  assert.match(
    validateTranscription({
      session,
      sttReady: true,
      sttProvider: "whisper_local",
      ffmpegAvailable: false,
    }).reason ?? "",
    /ffmpeg/i,
  );
  assert.equal(
    validateTranscription({
      session: makeSession({ status: "paused" }),
      sttReady: true,
      sttProvider: "deepgram",
      ffmpegAvailable: true,
    }).canTranscribe,
    false,
  );
  assert.match(
    validateTranscription({
      session,
      sttReady: true,
      sttProvider: "deepgram",
      ffmpegAvailable: true,
      recorderState: "recording",
    }).reason ?? "",
    /active recording/i,
  );
  assert.deepEqual(
    validateTranscription({
      session,
      sttReady: true,
      sttProvider: "deepgram",
      ffmpegAvailable: true,
    }),
    { canTranscribe: true, reason: null },
  );
});

test("sessions split into crash-recovery candidates and local recordings", () => {
  const active = makeSession({ session_id: "rec_active", status: "recording" });
  const crashed = makeSession({
    session_id: "rec_crashed",
    status: "recording",
    started_at: "2026-12-11T09:00:00+00:00",
  });
  const paused = makeSession({
    session_id: "rec_paused",
    status: "paused",
    started_at: "2026-12-11T10:00:00+00:00",
  });
  const recovered = makeSession({
    session_id: "rec_recovered",
    status: "recovered",
    started_at: "2026-12-10T09:00:00+00:00",
  });
  const done = makeSession({
    session_id: "rec_done",
    status: "completed",
    started_at: "2026-12-12T09:00:00+00:00",
  });
  const partition = partitionRecordingSessions(
    [active, crashed, paused, recovered, done],
    "rec_active",
  );
  assert.deepEqual(
    partition.recoverable.map((item) => item.session_id),
    ["rec_paused", "rec_crashed"],
  );
  assert.deepEqual(
    partition.local.map((item) => item.session_id),
    ["rec_done", "rec_recovered"],
  );
  assert.ok(
    partition.recoverable.concat(partition.local).every(
      (item) => item.session_id !== "rec_active",
    ),
  );
});

test("session merge dedupes ids and selection falls back to the newest local", () => {
  const old = makeSession({ session_id: "rec_old", started_at: "2026-12-10T09:00:00+00:00" });
  const fresh = makeSession({ session_id: "rec_new", started_at: "2026-12-12T09:00:00+00:00" });
  const merged = mergeRecordingSessions([old], [fresh, { ...fresh, status: "recovered" }]);
  assert.equal(merged.length, 2);
  assert.equal(merged.find((item) => item.session_id === "rec_new")?.status, "recovered");
  assert.equal(selectSessionId([old, fresh], "rec_old"), "rec_old");
  assert.equal(selectSessionId([old, fresh], "missing"), "rec_old");
  assert.equal(selectSessionId([], "rec_old"), null);
});

test("status badges, signal badges and the primary label track transcription", () => {
  assert.deepEqual(sessionStatusBadge(makeSession()), { label: "Recorded", tone: "muted" });
  assert.deepEqual(
    sessionStatusBadge(makeSession({ status: "recovered" })),
    { label: "Recovered", tone: "warning" },
  );
  assert.deepEqual(
    sessionStatusBadge(makeSession({ transcribed_at: "2026-12-12T09:11:00+00:00" })),
    { label: "Transcribed", tone: "success" },
  );
  assert.deepEqual(
    sessionStatusBadge(makeSession({ status: "error" })),
    { label: "Error", tone: "danger" },
  );
  assert.equal(transcribePrimaryLabel(true), "Transcribe & Generate MoM");
  assert.equal(transcribePrimaryLabel(false), "Transcribe Recording");
});

test("the persistent pill only appears for recording or paused states", () => {
  assert.equal(recorderPillInfo(null), null);
  assert.equal(recorderPillInfo(makeStatus()), null);
  assert.deepEqual(
    recorderPillInfo(makeStatus({ state: "recording", active_duration_sec: 252 })),
    { state: "recording", label: "REC", duration: "04:12" },
  );
  assert.deepEqual(
    recorderPillInfo(makeStatus({ state: "paused", active_duration_sec: 65 })),
    { state: "paused", label: "PAUSED", duration: "01:05" },
  );
});

test("exactly one primary CTA per recorder state", () => {
  // Idle with no local recording selected: Start Recording owns the primary.
  assert.equal(recorderPrimaryAction(false, "idle"), "start");
  assert.equal(recorderPrimaryAction(false, "stopped"), "start");
  // Idle with a session selected: the handoff CTA owns the primary.
  assert.equal(recorderPrimaryAction(true, "idle"), "transcribe");
  assert.equal(recorderPrimaryAction(true, "stopped"), "transcribe");
  // Capture states always own the primary while they are on screen.
  assert.equal(recorderPrimaryAction(true, "recording"), "stop");
  assert.equal(recorderPrimaryAction(false, "paused"), "stop");
  assert.equal(recorderPrimaryAction(true, "testing"), "test");
});

test("recorder event helpers keep status fields and avoid disk work", () => {
  const base = makeStatus({
    state: "recording",
    session_id: "rec_a",
    mode: "dual",
    devices: {
      mic: { index: 20, name: "Mic A", sample_rate: 48000, channels: 2 },
      system: { index: 25, name: "Out A", sample_rate: 48000, channels: 2 },
    },
  });
  const merged = applyRecorderLevel(base, {
    state: "recording",
    session_id: "rec_a",
    active_duration_sec: 12.5,
    mic: { rms: 0.2, peak: 0.5, dbfs: -12 },
    system: null,
    mic_silent_warning: true,
  });
  assert.equal(merged.active_duration_sec, 12.5);
  assert.equal(merged.levels.mic?.peak, 0.5);
  assert.equal(merged.levels.system, null);
  assert.equal(merged.mic_silent_warning, true);
  assert.equal(merged.devices.mic?.index, 20);

  const parsed = recorderStatusFromEvent({
    state: "recording",
    session_id: "rec_b",
    active_duration_sec: 3,
    levels: { mic: null, system: { rms: 0.1, peak: 0.2, dbfs: -18 } },
  });
  assert.equal(parsed.state, "recording");
  assert.equal(parsed.session_id, "rec_b");
  assert.equal(parsed.levels.system?.dbfs, -18);
  assert.equal(parsed.recoverable_sessions.length, 0);
  assert.equal(parsed.backend_available, true);
});

test("post-stop handoff selects the just-stopped session immediately", () => {
  const older = makeSession({ session_id: "rec_old", started_at: "2026-12-10T09:00:00+00:00" });
  const stopped = makeSession({ session_id: "rec_new", started_at: "2026-12-12T09:00:00+00:00" });
  const local = [stopped, older];
  // The handoff panel must land on the session the user just stopped, even
  // when a different session was selected before recording started.
  assert.equal(handoffSelectedSessionId(local, "rec_new", "rec_old"), "rec_new");
  // If the stopped id is not in the local list (still finalizing), keep the
  // current selection when it exists, else fall back to the newest local.
  assert.equal(handoffSelectedSessionId(local, "rec_gone", "rec_old"), "rec_old");
  assert.equal(handoffSelectedSessionId(local, null, "rec_gone"), "rec_new");
  assert.equal(handoffSelectedSessionId([], "rec_new", "rec_old"), null);
});

test("session date/title helpers have stable fallbacks", () => {
  const session = makeSession();
  assert.match(sessionTitleSuggestion(session), /^Live Meeting \d{4}-\d{2}-\d{2} \d{2}\.\d{2}$/);
  assert.equal(sessionTitleSuggestion(null), "Live Meeting");
  assert.equal(formatSessionStarted(null), "Unknown time");
  assert.match(formatSessionStarted(session.started_at), /2026/);
});
