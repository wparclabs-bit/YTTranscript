# V1_8_IMPLEMENTATION_PLAN — YTTranscript v1.8.0 audio & meeting engine (Phase A)

**Branch:** `feat/v1.8.0-audio-meeting-suite` (from clean `main` @ `04c74d5`, v1.7.0).
**Decision record:** [`adr/0011-v18-audio-stt-meeting-engine.md`](adr/0011-v18-audio-stt-meeting-engine.md).
**GitHub:** milestone *v1.8.0 — Audio & Meeting Engine (Phase A)*;
stages → issues **#2** (Stage 1), **#3** (Stage 2), **#4** (Stage 3), **#5** (Stage 4);
Phase B → **#6**, Phase C → **#7**. Project board:
*YTTranscript Super App Roadmap* (`https://github.com/users/wparclabs-bit/projects/3`).
**Baseline:** 531/531 at branch cut; **571/571** after Stage 1; **613/613** after Stage 2; **672/672** after Stage 3; **704/704** after the Stage 4 QA fixes + version bump; `npm test` 8/8; `npm run typecheck` + `npm run build` PASS.

Status markers: `[ ]` todo · `[IN PROGRESS]` · `[DONE]`.
One stage per session; update this file, `docs/PROGRESS.md`, `docs/HANDOFF.md`
and `docs/ARCHITECTURE.md` at every checkpoint. **No version bump, tag or push
in any stage of this plan until Stage 4 receives explicit approval.**

---

## Stage 1 — ADR 0011 + on-demand ffmpeg sidecar & voice audio preprocessor — `[DONE]`

Architecture: ADR 0011 §1. The portable ZIP never contains `ffmpeg.exe`; users
install it on demand through Settings → Engine, exactly like `yt-dlp.exe`
(ADR 0002). No Cloud STT, no meeting UI, no config-schema changes in this stage.

### Backend

- [x] `src/audio_engine.py` (new, stdlib + `requests` only):
  - [x] `FfmpegStatus` (`available`, `source` ∈ `bundled_sidecar | system_path | missing`,
        `path`, `version`, `can_install`) + `to_dict()`.
  - [x] `locate_ffmpeg(portable_path=None, path_env=None)` — portable `bin/ffmpeg.exe`
        first, then `shutil.which("ffmpeg")`; source reporting.
  - [x] `parse_ffmpeg_version(text)` / `parse_duration(text)` pure parsers.
  - [x] `get_ffmpeg_status()` — structured status, never raises.
  - [x] `install_ffmpeg_sidecar(progress_cb=None)` — gyan.dev essentials ZIP,
        HTTP status handling (403/429), size cap, `ZipFile.testzip()`, ZipSlip
        guard (absolute/`..`/drive/NUL/symlink), extract **only** `ffmpeg.exe`,
        PE (`MZ`) check, `bin/ffmpeg.exe.tmp` → `os.replace`, temp cleanup.
  - [x] `probe_audio_duration(input_path, ffmpeg_path=None)` — parse `Duration:`
        from `ffmpeg -i` stderr (no `ffprobe.exe`).
  - [x] `extract_voice_audio(input_path, output_dir, *, bitrate_kbps=32,
        sample_rate=16000)` — any supported audio/video → mono 16 kHz MP3
        (`-vn -ac 1 -ar 16000 -b:a 32k`), returns `AudioAsset`.
  - [x] `split_audio_chunks(audio_path, output_dir, *, max_chunk_sec=1500,
        max_chunk_mb=18.0)` — segment muxer with stream-copy → re-encode
        fallback; ordered `AudioChunk(index, path, start_sec, duration_sec,
        size_bytes)` with cumulative probed offsets; short files return one
        chunk; stale `chunk_*.mp3` cleared.
  - [x] `cleanup_audio_workdir(path)` — guarded recursive delete.

### Bridge

- [x] `src/ui_bridge.py`: `ffmpeg_status` in `get_bootstrap()` (failure-safe);
      `get_ffmpeg_status()`; `install_ffmpeg()` under the existing engine/update
      job lock (`"update"`), spawned like `update_ytdlp`, emitting
      `audio-engine` log/job events and a final `ffmpeg_status` payload.
- [x] `STAGE_LABELS["installing_ffmpeg"]`.

### Frontend

- [x] `frontend/src/lib/types.ts`: `FfmpegSource`, `FfmpegStatus`, optional
      `Bootstrap.ffmpeg_status`, `Bridge.get_ffmpeg_status` / `install_ffmpeg`.
- [x] `frontend/src/lib/bridge.ts`: real calls.
- [x] `frontend/src/lib/mockData.ts` + `mockBridge.ts`: default status, status
      getter, simulated install (events + installed status), demo parity.
- [x] `frontend/src/views/SettingsModal.tsx` (Engine): **Audio Engine (ffmpeg)**
      card aligned with yt-dlp/App Updates — status badge
      (`Installed` / `System PATH` / `Not Installed`), version + source/path,
      **Download Audio Engine** / **Reinstall** button with `h-3.5 w-3.5`
      spinner/icon tokens, progress/log feedback, busy state cleared by the
      `audio-engine` job event.

### Packaging & Git safety

- [x] `.gitignore`: `bin/ffmpeg.exe`, `bin/ffprobe.exe`, `data/stt_checkpoints/`,
      `data/audio_tmp/`.
- [x] `scripts/package_portable.py`: `ffmpeg.exe`/`ffprobe.exe` in
      `FORBIDDEN_FILES`; `stt_checkpoints`/`audio_tmp` in `FORBIDDEN_DIRS`;
      explicit `audit()` + `audit_zip()` assertions.

### Tests & verification

- [x] `tests/test_audio_engine.py`: portable-over-PATH precedence, system
      fallback, missing, version parsing, duration parsing across containers,
      ZipSlip rejection, atomic install (mocked HTTP + ZIP), extraction command
      construction, short vs 2-hour chunk offsets, cleanup guard, bridge
      status/install locking, packaging exclusion audit.
- [x] Update `tests/test_stage_v12_integration.py` expected bridge-method set.
- [x] Gates: `py_compile` all `src/*.py`; full unittest suite;
      `cd frontend && npm run typecheck && npm run build`; real smoke
      (`mode:"real"`, `ready:true`, `errors:[]`, no `error.log`).

**Stage 1 completion notes (2026-12-12):**

- Files created: `src/audio_engine.py`, `tests/test_audio_engine.py`,
  `docs/adr/0011-v18-audio-stt-meeting-engine.md`, this plan.
- Files modified: `src/ui_bridge.py` (bootstrap + status/install under the
  `"update"` lock + `installing_ffmpeg` stage label),
  `frontend/src/lib/{types,bridge,mockBridge,mockData}.ts`,
  `frontend/src/views/SettingsModal.tsx`, `.gitignore`,
  `scripts/package_portable.py`, `tests/test_stage_v12_integration.py`,
  `docs/{PROGRESS,HANDOFF,ARCHITECTURE}.md`, `ROADMAP.md`, `AGENTS.md`.
- Installer uses official BtbN (primary) + gyan.dev essentials (mirror)
  static Windows builds; both are verified, ZipSlip-guarded and atomic.
- Tests: **571/571** PASS (531 baseline + 40 new). `py_compile` OK;
  `npm run typecheck` + `npm run build` PASS; real smoke
  `mode:"real", ready:true, version:"1.7.0", configKeys:32, errors:[]`,
  no `error.log`.
- Real end-to-end: BtbN install → `ffmpeg N-129876-gaf226e2171-20261211`
  in `bin/ffmpeg.exe`; 150 s MP4 → 600,561 B voice MP3 → 3 chunks at
  `0.0 / 59.98 / 119.99` s (durations sum 150.0) → cleanup true.
- Visual audit (`?demo=engine`, Dark + Light, 1280×820) verified the card
  alignment and also surfaced a pre-existing Settings TDZ crash (`profiles`
  referenced before declaration); `profiles`/`selectedProfile` now initialize
  before `savedRecentRows`.
- No Cloud STT, meeting UI, config-schema change, version bump, tag or push.

---

## Stage 2 — Cloud STT engine + DPAPI STT vault + 429 checkpoint resilience — `[DONE]`

Issue **#3**. Architecture: ADR 0011 §2–§5.

### Backend

- [x] `src/stt_engine.py` (new): provider seam + four pure-REST adapters:
  - [x] Gemini `gemini-3.8-flash` → `gemini-2.5-flash`; inline ≤10 MB,
        Files API above; public YouTube `fileData.fileUri`.
  - [x] Speechmatics batch v2 `enhanced`, `diarization: speaker`, region
        default `eu1`.
  - [x] Deepgram `nova-3`, `diarize`, `smart_format`, `utterances`; merge
        consecutive same-speaker utterances.
  - [x] AssemblyAI `universal-2`, `speaker_labels`, submit/poll/fetch.
- [x] `src/config_manager.py`: non-secret STT settings (provider/model/region/
      language/diarization/chunk limits) — schema stays v2, additive keys.
- [x] `src/secret_vault.py`: reserved `stt:<provider>` entries; safe status +
      hint only; scrubbing integration.
- [x] `src/stt_checkpoints.py` (or inside `stt_engine`): per-chunk checkpoint
      store at `data/stt_checkpoints/`, atomic writes, resume + cleanup.
- [x] `src/audio_engine.py`: timestamp stitching helper
      (`stitch_transcript_segments(chunks, results)`).
- [x] 429 policy: sequential calls, min interval, exponential backoff with
      jitter, bounded retries, pause/notify.

### Bridge & frontend

- [x] `UiBridge`: `stt_key_statuses` (status/hint/reused_from_ai) in
      `get_bootstrap()`, `set_stt_api_key`, `clear_stt_api_key`,
      `test_stt_connection`; STT config fields persist through the existing
      `save_settings`/`save_config`; engine-level `transcribe_audio` is ready
      for Stage 3 intake (no transcription bridge/UI yet).
- [x] Settings → Transcription: provider selector, write-only key control,
      region/model/language/diarization, test button.
- [x] Mock parity for every new method and status field (`?demo=stt`).

### Tests & verification

- [x] Request-shape tests for all four providers; 429/backoff tests; checkpoint
      resume (2-hour meeting never repeats completed chunks); timestamp
      stitching; sentinel-key tests across config/log/events/error.log.
- [x] Gates: all four (py_compile, unittest, typecheck/build, real smoke).

**Stage 2 completion notes (2026-12-12):**

- Files created: `src/stt_engine.py`, `tests/test_stt_engine.py`.
- Files modified: `src/config_manager.py` (8 non-secret STT keys, 30 -> 38
  schema keys; safe bootstrap payload 40; stray `stt_*_api_key` fields
  stripped on load/save), `src/ui_bridge.py` (`stt_key_statuses` in
  bootstrap; `set_stt_api_key` / `clear_stt_api_key` /
  `test_stt_connection`; safe-config stripping),
  `frontend/src/lib/{types,bridge,mockBridge,mockData}.ts`,
  `frontend/src/views/SettingsModal.tsx` (STT panel),
  `frontend/src/App.tsx` (`?demo=stt`), `tests/test_stage_v12_integration.py`,
  `docs/{PROGRESS,HANDOFF,ARCHITECTURE}.md`, `ROADMAP.md`, `AGENTS.md`,
  `frontend/README.md`.
- Providers: Gemini (inline <=10 MB, Files API multipart/poll/DELETE,
  404 -> `gemini-2.5-flash`, direct YouTube `fileData.fileUri`),
  Speechmatics (`enhanced`, `diarization: speaker`, regions eu1/us1/au1),
  Deepgram (`nova-3`, `multi` for id_en/auto, same-speaker utterance merge),
  AssemblyAI (`universal-2`, upload/submit/poll, `speaker_labels`,
  `language_detection` for auto).
- Resilience: `Retry-After` + exponential backoff on 429/5xx/network,
  3 s inter-chunk throttle, atomic checkpoints under
  `data/stt_checkpoints/` after every chunk, partial results keep the
  checkpoint, resume skips completed chunks, completion deletes it.
- Security: keys only in the DPAPI vault under `stt:<provider>`; status map
  exposes `configured | missing | locked_other_pc | reusing_ai_profile` +
  4-char hint + `reused_from_ai`; Gemini reuses a configured AI profile key
  when `stt_reuse_gemini_ai_key` is on; sentinel tests prove no key reaches
  config.json, bootstrap, events or scrubbed errors.
- `_run()` in `src/audio_engine.py` already sets `encoding="utf-8"` and
  `errors="replace"` (Stage 1 micro-check, no change required).
- Tests: **613/613** PASS (571 + 42 new). `py_compile` OK;
  `npm run typecheck` + `npm run build` PASS; real smoke
  `mode:"real", ready:true, version:"1.7.0", configKeys:40, errors:[]`,
  no `error.log`, no `data/stt_checkpoints/` created during bootstrap.
  Dark + Light visual audit of Settings -> Transcription (STT) at 1280x820.
- No meeting intake, no-caption pipeline wiring or `meeting_mom` UI (Stage 3);
  no version bump, tag or push.

---

## Stage 3 — YouTube no-caption fallback, meeting/local intake, `meeting_mom` — `[DONE]`

Issue **#4**. Architecture: ADR 0011 §5–§6.

### Backend

- [x] `src/ytdlp_engine.py`: `download_audio_only()` (`-f bestaudio/best`,
      anti-429 flags + cookies preserved, largest written media file).
- [x] `src/meeting_intake.py` (new): media validation (10 extensions, empty/
      too-large guards), mode resolution, title cleaning, output routing
      (`Output/_Meetings/<YYYY-MM-DD_Title>/`, `Output/_LocalMedia/<Title>/`,
      `Transcript/` + `Summary/` + `assets/`), ffmpeg-aware `prepare_audio()`
      (voice extract + chunk when installed; ≤18 MB native `.mp3`/`.m4a`/`.wav`
      passthrough otherwise, else "Settings → Engine"), and
      `render_stt_transcript_markdown()` with a YAML/metadata header
      (Title, Date, Mode, Participants, STT provider/model, Duration, source).
- [x] `src/prompt_manager.py`: `meeting_mom` preset (`Minutes of Meeting (MoM)`,
      tag `MoM`; Executive Summary, Key Takeaways, Key Decisions, Action Items
      table `Task | PIC / Owner | Deadline | Status/Notes`, Open Questions &
      Risks), `BUILTIN_PROMPTS_VERSION = 8`, participant normalization/context
      (≤12 names, ≤60 chars; map `[Speaker N]` only with dialogue evidence).
- [x] `src/summarizer.py`: `participants` plumbing (explicit arg, otherwise
      transcript frontmatter), media-aware summary target
      `<SafeTitle>_<preset>.md` inside the event folder, Participants/Mode lines
      in the summary header.
- [x] `src/orchestration.py`: `transcribe_video_fallback()` (Gemini direct URL
      → audio download + chunked STT, archive, temp cleanup, resume warnings),
      `transcribe_media_source()`, `run_media_pipeline()` with ordered progress
      (extract → transcribe → save → summarize → export), warn-only exports.
- [x] `src/exporters.py` / `src/library_index.py`: event-folder discovery and
      scanner support; summaries attach by `<Title>_<preset>`; HTML/PDF/
      Obsidian/Notion need no `video_id`/`source_url`.

### Bridge & frontend

- [x] `UiBridge`: `pick_media_file()` (native `OPEN_DIALOG`), `start_media_job`
      under the `"media"` single-job lock, media progress → stage mapping,
      `result_dir`/`result_path`, `library_updated`; `auto_transcribe_no_caption`
      fallback in `_run_download` (caption path untouched).
- [x] `MeetingsMedia` view (mode switch, native picker, title/participants/
      preset/auto-summarize, pre-flight STT + ffmpeg strip with Settings links,
      Transcribe & Summarize / Transcribe Only), Rail nav, media stepper in
      Live Pipeline, Settings → Transcription toggle.
- [x] Mock parity (`?demo=meetings`, `?demo=meetingdoc`) and a mock meeting
      library item with a MoM summary.

### Tests & verification

- [x] 59 new tests across `tests/test_meeting_pipeline.py` (wiring, routing,
      fallback A/B, missing keys, cleanup, participants, Library/exports) and
      `tests/test_stt_engine.py` (nova-3 `language_hint`, adapter scrub
      boundary), plus updated preset/contract counts.
- [x] Gates: `py_compile`; **672/672** unittest; `npm run typecheck` +
      `npm run build`; real smoke `mode:"real", ready:true, version:"1.7.0",
      presets:7, configKeys:41, errors:[]`, no `error.log`; Dark + Light visual
      audit of Meetings & Media, Rail and a `_Meetings` MoM in Document Studio.

**Stage 3 completion notes (2026-12-12):**

- Files created: `src/meeting_intake.py`, `tests/test_meeting_pipeline.py`,
  `frontend/src/views/MeetingsMedia.tsx`.
- Files modified: `src/{config_manager,prompt_manager,summarizer,orchestration,
  ytdlp_engine,exporters,library_index,ui_bridge,stt_engine}.py`,
  `frontend/src/{App.tsx,components/Rail.tsx,lib/{types,bridge,mockData,
  mockBridge}.ts,views/{LivePipeline,SettingsModal}.tsx}`,
  `tests/{test_stt_engine,test_caption_selection,test_flowchart_summarizer,
  test_stage_a,test_stage_v12_integration}.py`, `docs/{PROGRESS,HANDOFF,
  ARCHITECTURE}.md`, `ROADMAP.md`, `README.md`, `AGENTS.md`,
  `frontend/README.md`.
- Gemini direct URL is skipped when a cookies file is configured (private auth
  cannot be delegated), and any direct failure logs one `[WARN]` then falls
  back to the audio download path. A missing STT key skips the video with a
  single actionable `Settings → Transcription` warning. Partial 429 runs keep
  `data/stt_checkpoints/` and the temp audio for resume; completed runs delete
  the temp workspace when `stt_delete_temp_audio` is on.
- Summaries for media documents are named `<SafeTitle>_<preset>.md` inside
  `_Meetings/<event>/Summary/` (spec) and attach to their transcript in the
  scanner by title prefix, so Studio/PDF/HTML/Obsidian/Notion stay first-class
  with an empty `video_id`/`source_url`.
- No version bump, tag or push.

---

## Stage 4 — Windows QA, packaging audit & v1.8.0 portable release — `[DONE]`

Issue **#5**. Released 2026-12-12.

- [x] Live QA fixes and manual Windows 11 QA coverage: native media-picker
      cancel/filter, STT chunk-cancel/MAX_PATH/fallback-archive guards,
      immediate STT readiness sync + staged-key save, and the Settings → AI
      Provider snap-back fix. Perpetual checklist:
      [`MANUAL_QA_CHECKLIST.md`](MANUAL_QA_CHECKLIST.md) (core v1.7.0 baseline +
      Audio & Meeting QA-1…QA-5 + clean-room smoke).
- [x] Packaging audit: ZIP 77,150,741 B (73.58 MiB), 287 entries, no
      `ffmpeg.exe`/`ffprobe.exe`, no `stt_checkpoints`/`audio_tmp`, no user
      state, no `docs/`/`tests/`, no stray bytecode; `audio_engine`,
      `stt_engine` and `meeting_intake` present in the frozen archive.
- [x] Version bump `1.7.0 → 1.8.0` in every version-bearing file;
      CHANGELOG size + SHA-256 recorded.
- [x] Mandatory release chain: `npm run build` → PyInstaller →
      `scripts/package_portable.py` → clean-room frozen smoke
      (`--smoke 4.5 --smoke-out`, exit `0`, `mode:"real"`, `ready:true`,
      `version:"1.8.0"`, `presets:7`, `configKeys:41`, `errors:[]`, no
      `error.log`, portable `data/webview/`).
- [x] Review/commit the release chain, `--no-ff` merge + annotated tag
      `v1.8.0`, push, GitHub Release, Issue #5 and milestone/project close.
      Older tags remain immutable.

**Stage 4 completion notes (2026-12-12, released):**

- **Artifact:** `dist/YTTranscript-v1.8.0-Portable-win64.zip` —
  **77,150,741 bytes**, SHA-256
  `676bcf14377690ad758d8da6afb2f97c05da7497d11ecb0b4dc67d1e4fd8df64`.
- **Tests:** `py_compile` OK; **704/704** backend (672 + 32 Stage 4/fix
  regression tests); `npm test` 8/8; `npm run typecheck` + `npm run build`
  PASS.
- **Frozen smoke:** exit `0`; `mode:"real"`, `ready:true`,
  `version:"1.8.0"`, `presets:7`, `configKeys:41`, `errors:[]`; fresh
  `data/webview/` beside the `.exe`; no `error.log`.
- **Released:** version bump, release commit, `--no-ff` merge to `main`,
  annotated tag `v1.8.0`, push to `origin`, GitHub Release with the portable
  ZIP, Issue #5 closed and milestone `v1.8.0` completed.

---

## Security invariants (all stages)

- `bin/ffmpeg.exe` / `bin/ffprobe.exe` are user state: gitignored, ZIP-excluded,
  never required for a core run.
- No STT key ever enters `config.json`, logs, events, `job_state`, `error.log`
  or a test fixture; only DPAPI status + 4-character hint is exposed.
- Meeting audio leaves the machine only on an explicit user action, through the
  chosen provider, over HTTPS.
- The single-job lock covers downloads, summaries, exports, sync, engine
  updates and STT; never run them concurrently.
- The frontend stays 100 % offline (no CDN/fonts/scripts).

## Phase B / C (separate milestones)

- **Phase B (issue #6, milestone v1.8.x):** local whisper.cpp CPU/GPU
  auto-detect + NVIDIA NIM Riva gRPC STT.
- **Phase C (issue #7, milestone v1.9.0):** Windows WASAPI loopback + mic
  dual-track live recorder.
