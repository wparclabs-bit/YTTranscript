# v1.9.0 Phase C: WASAPI live meeting recorder (loopback + microphone dual track)

Status: accepted — C0 spike plus C1–C3 implemented in **v1.9.0** on
`feat/phase-c-live-recorder` (based on `main` `acbaadf`, v1.8.2). Hardware QA
and merge/tag remain pending.

## Context

ADR 0011 shipped the Audio & Meeting Engine (Phase A): local media files are
intaken through `meeting_intake.prepare_audio`, transcribed by cloud STT or
local whisper.cpp (ADR 0012), and saved under `Output/_Meetings/`. Phase C
(issue #7) adds the missing source: **rows where no file exists yet** — a live
Windows meeting captured from the machine itself.

Two Windows audio sources must be captured **concurrently**:

- **System output (loopback)** — everyone else in the call, captured through
  the WASAPI render endpoint's loopback stream.
- **Microphone** — the local user, captured through the WASAPI input endpoint.

The constraints that shape the design are the usual Phase A/B invariants plus
recording-specific ones:

1. The portable ZIP stays ~77 MB with **zero heavy dependencies** (ADR 0011
   §1–2). `YTTranscript.spec` explicitly **excludes `numpy`**.
2. Everything stays portable: writable state resolves from `app_root()`
   (ADR 0001); the frontend is 100% offline; one `JobController` lock
   serializes downloads/summaries/exports/transcription (ADR 0011 §4).
3. PyWebView's UI runs on a Windows STA thread (pythonnet/WinForms). COM
   audio APIs are apartment-sensitive; capture can never share the UI thread.

A read-only audit (2026-12-13) verified the candidate libraries on PyPI:

| Candidate | Latest | `cp312-win_amd64` wheel | Runtime deps | Verdict |
|---|---|---|---|---|
| **PyAudioWPatch** | 0.2.12.9 | ✅ dedicated wheel, 100,137 B | none (`numpy` only under the `test` extra) | **chosen** |
| sounddevice | 0.5.6 | universal wheel (PortAudio DLL bundled), ~1.0 MB | `cffi` mandatory, `numpy` optional | loopback not officially exposed |
| soundcard | 0.4.6 | `py3-none-any` | **`numpy` + `cffi` mandatory** | stale (2021); breaks the numpy exclusion and the ZIP budget |
| comtypes + pycaw | 1.5.0 / 20260927 | `py3-none-any` | none / `psutil` | loopback must be hand-rolled over raw IAudioClient; frozen-build `gen` cache pitfalls |

### C0 hardware-spike findings (2026-12-13, local dev machine)

- **Idle loopback stall confirmed:** the default-output loopback twin
  (`FxSound Speakers [Loopback]`, WASAPI, `paInt16` 48 kHz/2ch) opened
  cleanly but delivered **0 callbacks / 0 frames in 2 s while nothing was
  playing**, while the WASAPI microphone delivered 91 callbacks / 93,184
  frames with real signal in the same window. Wall-clock silence padding
  (§3) is therefore mandatory, not defensive.
- **Native channel layouts are mandatory:** forcing the Realtek 5.1
  loopback endpoint (6ch) open at 2 channels fails with
  `OSError -9996 Invalid device` in both `paInt16` and `paFloat32`.
  Streams must open at the device's native `maxInputChannels` and
  `defaultSampleRate`, and the default loopback must be selected as the
  twin of the default WASAPI output — never "the first loopback device".
- **Packaging:** `_portaudiowpatch.cp312-win_amd64.pyd` statically links
  PortAudio (no separate DLL ships in the wheel); PyInstaller has no
  contrib hook for it, so `YTTranscript.spec` lists `pyaudiowpatch` and
  `_portaudiowpatch` in `hiddenimports` explicitly. `numpy` remains
  excluded.

## Decision

### 1. Capture engine: PyAudioWPatch 0.2.12.9, no numpy

- Pin **`PyAudioWPatch==0.2.12.9`** in `requirements.txt` (exact version).
  Its `cp312-win_amd64` wheel is ~100 KB, it vendors a PortAudio build with
  WASAPI loopback devices (`isLoopbackDevice`), and it declares **zero
  runtime dependencies** — samples are returned as `bytes`, which is all the
  writer needs.
- **`numpy` stays in the PyInstaller `excludes` list.** No recorder code path
  may import it; RMS/level math is done with `array`/`struct` on `paInt16`
  frames if/when needed.
- Preferred wire format is `paInt16` at each device's default sample rate.
  If an endpoint rejects `paInt16`, the recorder falls back to `paFloat32`
  for that stream and converts while writing (recorded by the C0 spike).

### 2. COM/thread isolation: dedicated non-STA worker thread

- **All** `PyAudio()` work — device enumeration, stream open, callbacks,
  terminate — runs on a dedicated recorder worker thread, never on the
  PyWebView UI thread and never on the bridge caller's thread.
- The worker owns the full lifecycle (`PyAudio()` → streams → `terminate()`),
  so COM apartment affinity cannot leak into the app. Bridge methods only
  post commands to the worker (start/stop/pause/resume) and read snapshots;
  enumeration for the device picker is also served by the worker (cached,
  refreshed on demand) instead of spawning `PyAudio()` ad hoc.
- Callback threads created by PortAudio only append frames to per-track
  buffers and bump counters; all file I/O, level math, and event emission
  happen on the worker thread.

### 3. Dual-stream sync without realtime resampling

- Mic and loopback streams run concurrently in non-blocking callback mode,
  each with its own monotonic timeline anchored at stream start.
- **Anti-stall padding:** an idle WASAPI loopback endpoint (nothing playing)
  may deliver no packets at all. The writer pads each track with silence to
  the wall-clock (`time.monotonic()`) elapsed time, so both tracks share one
  timeline and segment boundaries line up without realtime resampling.
- Device-native sample rates are preserved on disk; resampling to the
  16 kHz voice format happens later in the existing ffmpeg preprocessing
  (or the pure-Python fallback in §6), never in the capture callback.

### 4. Crash-safe segmenting and recovery

- Sessions live under **`data/recordings/<session_id>/`** (relative to
  `app_root()`, ADR 0001). The directory is gitignored and hard-blocked by
  `scripts/package_portable.py` like `data/audio_tmp/` and `bin/whisper/`
  (ADR 0011 §1, ADR 0012 §6): recordings are user state and never ship.
- Audio rotates into **60-second segments per track**, plus a rotation on
  every pause/resume. Each segment is written to a temporary name and
  atomically renamed when complete; a `manifest.json` (session id, devices,
  rates, per-segment track files + frame counts + start offsets) is rewritten
  atomically (`os.replace`) at every rotation.
- After a crash/power loss, recovery reopens the session manifest and
  repairs any truncated final WAV header (frame count is recomputed from
  file size) before offering the session to the pipeline.
- **Disk guard:** warn below 2 GB free on the app volume; auto-stop (with
  graceful finalize) below 250 MB free.

### 5. Privacy and local-only default

- The microphone is **not opened while idle** — device enumeration does not
  open capture streams, and no stream exists until the user presses Record.
- A persistent **`REC` indicator** in the topbar is shown for the whole
  recording (including paused, styled distinctly), independent of the
  Meetings view.
- A **silent/muted mic is detected** (zero/near-zero RMS over the first
  seconds and ongoing) and surfaced inline ("No input detected — check the
  selected microphone"), never saved as a successful empty track.
- Recordings stay on disk. Nothing is uploaded or transcribed until the user
  explicitly starts the post-recording pipeline (§6) — the Phase A rule
  ("audio leaves the machine only on user action") is unchanged.

### 6. Dual-track post-recording pipeline

- Default: **separate STT per track** — mic track labeled `You`, loopback
  track labeled `Remote` (or provider-diarized `Remote N` when the chosen
  cloud provider diarizes). Silent tracks are skipped. Segments from both
  tracks are merged chronologically by `start_sec` into the standard
  `TranscriptSegment` stream and rendered to
  `Output/_Meetings/<YYYY-MM-DD_Title>/` with the `meeting_mom` preset —
  exactly the ADR 0011 output convention.
- The pipeline reuses `meeting_intake`/`orchestration` contracts: a finished
  session is turned into media file(s) the existing intake accepts, so
  checkpointing, cancel, and the single-job rules apply unchanged.
- **No-ffmpeg fallback:** when the ffmpeg sidecar is missing, a pure-Python
  WAV segment-concatenation path (stdlib `wave`) assembles the session into
  ≤18 MB passthrough files instead of failing — the recorder must remain
  usable on a fresh install before the audio engine is downloaded.
- After transcription the user chooses whether to keep the raw recording
  files or clean them up (default: keep until the meeting is saved, mirror
  the `stt_delete_temp_audio` posture).

### 7. Concurrency: RecorderController independent of JobController

- A dedicated **`RecorderController`** (thread-safe state machine:
  idle/recording/paused/finalizing/error) owns the recorder worker. It is
  **independent of `JobController`** so the global
  `cancel_active_job()` button does **not** stop a live recording — an
  accidental global cancel must never silently destroy a meeting in
  progress. Starting a *transcription* job still goes through
  `JobController` as today, and recording refuses to start while the
  post-recording pipeline for a finished session is running.
- On PyWebView `on_closing`, the app requests a **graceful finalize**
  (flush current segments + manifest) within a bounded wait, so closing the
  window mid-meeting keeps a recoverable recording instead of a corrupt one.

### 8. UX shape and slice plan

- **Meetings & Media** gains two tabs: **Import File** (today's view,
  unchanged) and **Live Recorder**. One primary CTA per state
  (Record / Pause-Resume / Stop & Transcribe); device pickers for mic and
  system-output endpoints; a session clock; **level meters throttled to
  6–8 Hz** over a dedicated **`recorder_level`** event (kept separate from
  the `log` stream so meters never flood the 600-line log buffer).
- Delivery slices:
  - **C0 (this ADR + spike):** pin the dependency, verify real dual-stream
    capture on local hardware (device list, `paInt16` vs `paFloat32`, idle
    loopback behavior, clean terminate), confirm PyInstaller pickup.
  - **C1 — recorder engine:** `src/live_recorder.py` (worker thread, COM
    isolation, segmenting, manifest/recovery, disk guard), bridge status/
    command methods + `recorder_level` events, mocked unit tests (no audio
    hardware in CI).
  - **C2 — pipeline:** dual-track STT merge (`You`/`Remote`), no-ffmpeg WAV
    fallback, mock parity, packaging audit for `data/recordings/`.
  - **C3 — UI & QA:** Live Recorder tab, meters/clock/device pickers, REC
    topbar indicator, multi-device Windows QA (headset/speaker/mic matrix),
    frozen clean-room verification.

## Consequences

- Phase C adds exactly one small runtime dependency (~100 KB wheel, no
  transitive deps) and keeps `numpy` excluded — the ~77 MB ZIP budget and
  the zero-heavy-dependencies invariant survive.
- Recording is local-first: files land in portable `data/recordings/`,
  the ZIP/gitignore/packaging guards treat them like other user state, and
  upload remains an explicit, existing pipeline step.
- Meetings produced from recordings reuse every Phase A/B contract
  (checkpoints, MoM, exporters, library grouping) instead of forking a
  second meeting format.
- The recorder is a long-lived, user-controlled session, so two former
  assumptions stop holding: cancel is no longer global, and "job" progress
  now includes a realtime meter channel besides the log/job_state events.
- Hardware variance (endpoint formats, virtual devices such as FxSound,
  Bluetooth hands-free profiles switching sample rates) becomes a QA
  surface, not just a code path — device selection is user-visible for
  exactly this reason.

## Alternatives considered

- **`sounddevice` (+ PortAudio):** the maintained, documented choice, but
  its public API does not officially surface WASAPI loopback endpoints, and
  it pulls `cffi` (+ a ~1 MB bundled PortAudio) for a worse loopback story
  than PyAudioWPatch's fork. Revisit only if PyAudioWPatch fails the spike.
- **`soundcard`:** COM-through-cffi without PortAudio, but it hard-requires
  `numpy`, is unmaintained since 2021, and would force un-excluding numpy
  in the spec — rejected on budget and maintenance grounds.
- **Hand-rolled WASAPI via comtypes/pycaw:** zero native deps and full
  control, but loopback capture, packet handling, silence padding, and
  frozen-build wrapper-cache issues all become our code to own and debug.
  PyAudioWPatch already encapsulates exactly this PortAudio surface.
- **Single mixed track (mix mic+loopback at capture):** simpler files, but
  destroys speaker attribution (the whole point of dual track) and makes
  `You` vs `Remote` unrecoverable — rejected.
- **Resample to 16 kHz in the callback:** keeps files small but burns CPU
  in the realtime path and complicates sync; the existing ffmpeg stage
  already downconverts offline — rejected by §3.
- **Route the recorder through `JobController`:** maximal reuse, but a
  global cancel (or any other job) could kill a live meeting — rejected by
  the independent `RecorderController` in §7.
- **Auto-transcribe on Stop:** convenient, but violates the explicit-action
  privacy rule — rejected by §5/§6.

### Addendum (v1.9.0 finalisation): Auto loopback + idle PortAudio reinit

- **Auto = `null`:** the loopback picker defaults to
  `Auto (Active Windows Output)` and sends `loopback_device_index: null`.
  The backend resolves `null` at Start/Test time to the twin of the
  then-current default WASAPI output (§3); a concrete index is validated
  against the enumerated list and used as-is. A concrete pick that vanishes
  on refresh falls back to Auto (it is never silently reseeded).
- **Idle reinit:** PortAudio caches the default output at
  `Pa_Initialize()`, so a long-lived `PyAudio()` cannot see a
  Headset ↔ Speakers/FxSound switch. `_refresh_backend_if_idle()` runs at the
  start of `_cmd_list_devices`, `_cmd_start` and `_cmd_test_start` — only in
  `idle`/`stopped`/`error` with no open stream handle — and re-initialises
  via `terminate()` + `start()` (a fresh `PyAudio()`).
  `recording`/`paused`/`testing` are no-ops: pause/resume keeps the stored
  runtime devices and never re-resolves defaults. `terminate()` is
  idempotent and `start()` leaves `_pa = None` on failure; a failed reinit
  sets `backend_available = False` with the typed error (snapshot published,
  worker survives) and a successful one resets availability/error.

## References

- ADR 0001 — portable storage and root resolution (`app_root()`).
- ADR 0002 — external, swappable yt-dlp binary (the sidecar pattern).
- ADR 0011 — v1.8 Audio & Meeting Engine (ffmpeg sidecar, chunking,
  checkpoints, `_Meetings` output); Phase B/C deferred there.
- ADR 0012 — Phase B local whisper.cpp (keyless local STT reuse for
  recorded meetings; §7 records the NIM gRPC deferral).
- [`../V1_8_IMPLEMENTATION_PLAN.md`](../V1_8_IMPLEMENTATION_PLAN.md) —
  Phase A stage contracts reused by §6.
- PyPI metadata (2026-12-13 audit): PyAudioWPatch 0.2.12.9
  `cp312-win_amd64` wheel 100,137 B, no runtime `requires_dist`;
  sounddevice 0.5.6, soundcard 0.4.6, comtypes 1.5.0, pycaw 20260927.
- GitHub issue #7 (Phase C), tracked on Project #3 (`wparclabs-bit`).
