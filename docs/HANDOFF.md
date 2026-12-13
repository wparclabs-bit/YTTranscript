# HANDOFF — session checkpoints (v1.4.0 → v1.10.0)

> **Consumed 2026-12-07:** v1.5.0 shipped (merge `24d6e08`, annotated tag `v1.5.0`). This document is
> kept as the record of that session's plan; the "current state" block and the mission below are
> historical. For the next milestone start from the deferred backlog in
> [`../ROADMAP.md`](../ROADMAP.md) and the current state in [`PROGRESS.md`](PROGRESS.md).

---

## v1.10.0 checkpoint — RELEASED (2026-12-13; current)

- **Release state:** released on `main` via `--no-ff` merge of
  `feat/v1.10-ui-ux-overhaul` (Waves: `9f28c3d`, `e6db74a`, Wave 3 + Radix fix
  + release prep). v1.9.0 remains the previous released version (merge
  `7d0ad25`).
- **Scope:** UI/UX overhaul - collapsible left rail + 1-CTA discipline +
  WCAG AA tokens; Live Recorder 2-column handoff + noise cut; safe Library
  rename/delete (traversal-proof, collision-checked); plain-language copy;
  self-hosted Doppio One/Fog Sans; Radix Select migration (empty-value
  sentinel, first-option fallback, `z-[70]`) + themed Checkbox; above-the-fold
  Live Recorder; SettingsModal 2,684 -> 305 lines split into
  `frontend/src/views/settings/` behind an accessible `Modal`; measured
  typography scale.
- **Version:** `1.10.0` in `src/updater.py`, `src/ui_bridge.py`,
  `src/whisper_local.py` (user-agent), `frontend/package.json` +
  `package-lock.json`, `frontend/src/lib/mockBridge.ts`,
  `scripts/package_portable.py`, version-asserting tests, and active docs.
- **Gates:** `py_compile` OK; **859/859** backend; `npm test` **90/90**;
  `npm run typecheck` + `npm run build` PASS; PyInstaller +
  `scripts/package_portable.py` PASS.
- **Portable artifact:** `dist/YTTranscript-v1.10.0-Portable-win64.zip` -
  **77,630,555 bytes** (74.03 MiB), 291 entries, `testzip()` clean, SHA-256
  `1c91e82868087811e98066c439cf84b74af223928fc4b66113cde55cece80346`;
  Doppio One/Fog Sans fonts and `_portaudiowpatch*.pyd` bundled, zero
  forbidden payload.
- **Clean-room:** extracted at
  `D:\\WingAI\\Cleanroom\\YTTranscript\\YTTranscript.exe`;
  `smoke-v110-final.json` exit 0, `version: "1.10.0"`, `ready: true`,
  `errors: []`, no `error.log`. User visual confirmation of the Radix fixes
  recorded before release. Phase C manual hardware QA remains a checklist
  item.
- **Next:** deferred-backlog planning (multi-video meta-summary, preset-pack
  JSON import/export; NVIDIA NIM Riva gRPC Deferred, ADR 0012 §7).

---

## v1.9.0 checkpoint — RELEASED (2026-12-13; historical)

- **Release state:** released on `main` (merge `7d0ad25`); prepared on
  `feat/phase-c-live-recorder`. v1.8.2 remains the previous released version
  at that time (tag `v1.8.2`, merge `acbaadf`).

- **Scope (historical):** Phase C (issue #7, ADR 0013) — dual-track Windows WASAPI live
  recorder (`PyAudioWPatch`, zero runtime deps, `numpy` excluded), COM worker
  isolation, native multi-channel capture, wall-clock silence padding,
  crash-safe 60 s segments + manifest/WAV recovery, pause/resume, disk guard,
  mic-silence detection, graceful close; post-recording dual-track STT
  (`You` / `Remote` / `Remote 1..N`, silent-track skip, pure-Python no-ffmpeg
  fallback, chronological merge to `Output/_Meetings/` with `meeting_mom`,
  opt-in delete-after-success); Live Recorder UI (privacy banner, dual meters,
  recovery banner, handoff) and the persistent REC/PAUSED pill.
- **Portable artifact (historical):** `dist/YTTranscript-v1.9.0-Portable-win64.zip` -
  **77,384,914 bytes**, SHA-256
  `d96b228e8596076be408918fd9ee66e94ed6ef332062fdcccc4a8860faf32305`.

---

## v1.8.2 checkpoint — RELEASED (2026-12-12; historical)

- **Release state:** release candidate on `feat/phase-b1-local-whisper`
  (HEAD `6c14ff4` + uncommitted docs/version/build working tree). Not merged,
  tagged, or pushed; v1.8.1 remains the latest published release on `main`.
- **Scope:** Phase B Slice B1 (issue #6, ADR 0012) — local offline
  `whisper.cpp` STT: pinned `b5907` sidecar (`cpu`/`blas`/`cuda12`/`cuda11`)
  in `bin/whisper/`, 5-model GGML manager in `data/models/whisper/`, keyless
  execution through the existing checkpoint pipeline, sequential setup panel
  + live readiness in Settings/Meetings. **Slice B2 (NVIDIA NIM Riva gRPC)
  is Deferred / Out of Scope for v1.8.2** (ADR 0012 §7) — no `nvidia_nim`
  provider or UI ships.
- **Version:** `1.8.2` in `src/updater.py`, `src/ui_bridge.py`,
  `src/whisper_local.py` (user-agent), `frontend/package.json` +
  `package-lock.json`, `frontend/src/lib/mockBridge.ts`,
  `scripts/package_portable.py`, version-asserting tests, and active docs.
- **Gates:** `py_compile` OK; **752/752** backend; `npm test` **29/29**;
  `npm run typecheck` + `npm run build` PASS; PyInstaller +
  `scripts/package_portable.py` PASS; live isolated `%TEMP%` E2E (blas +
  tiny, SHA-verified) PASS.
- **Portable artifact:** `dist/YTTranscript-v1.8.2-Portable-win64.zip` —
  **77,200,410 bytes** (73.62 MiB), 287 entries, SHA-256
  `d139cc38d5c729524867af7026de3fce01da73ed83705605a7db96f143a25c51`;
  zero Whisper payload and zero user state in the ZIP.
- **Clean-room:** extracted at
  `%TEMP%\yttranscript-v182-cleanroom\YTTranscript\YTTranscript.exe` for
  manual smoke (initial tree has no `data/`, no `bin/whisper/`, no
  `secrets.dat`); smoke itself still pending.
- **Next:** manual clean-room smoke → merge/tag only with explicit approval →
  Phase C (WASAPI live recorder, issue #7).

---

## v1.8.1 checkpoint — RELEASED (2026-12-12; historical)

- **Release:** `main` at `eafdd46` (tag `v1.8.1`, curated GitHub Release;
  commit `997bfa3` bumped the version). Issue #8 is closed and Done in
  Project #3.
- **Scope:** sequential `Settings -> AI Provider` UX (01–04), unified model
  binding, auto-save of staged write-only keys, two-step key clear,
  three-tier dark surface elevation, and CI release anti-overwrite guards.
- **Version:** `1.8.1` in `src/updater.py`, `src/ui_bridge.py`,
  `frontend/package.json`, `frontend/package-lock.json`,
  `frontend/src/lib/mockBridge.ts`, `scripts/package_portable.py`, tests and
  active docs.
- **Gates:** `py_compile` OK; **706/706** backend; `npm test` **16/16**;
  `npm run typecheck` + `npm run build` PASS; PyInstaller +
  `scripts/package_portable.py` PASS.
- **Portable artifact:** `dist/YTTranscript-v1.8.1-Portable-win64.zip` —
  **77,153,028 bytes** (73.58 MiB), 287 entries, SHA-256
  `7f010cdc03623ec873fbe209ace2205f49c1e98e9f5cf86560bbbc64c699a900`;
  zero `ffmpeg.exe`/`ffprobe.exe` and zero user state in the ZIP.
- **Clean-room:** smoke PASS; the temporary extraction folder was removed
  after the release.
- **CI caveat:** `release.yml` run 48936754195 stopped at the backend test
  gate on Windows 8.3 temp-path assertions before the guard steps; the
  curated release is intact and the test fix is on
  `fix/ci-windows-shortpath-tests`.
- **Next (at the time):** Phase B (local whisper.cpp + NIM Riva gRPC, issue #6) —
  delivered as v1.8.2 Slice B1 with B2 deferred (see the v1.8.2 checkpoint above).

---

## v1.8.0 Stage 4 checkpoint — RELEASED (2026-12-12; historical)

- **Release line:** `main` (merged from `feat/v1.8.0-audio-meeting-suite`).
  Stage 4 fixes are `7fe1fd8`, `88e7575`, `501a172`; the release commit,
  `--no-ff` merge and annotated tag `v1.8.0` complete the release chain.
- **Stage 4 Live QA fixes:** native media-picker cancel/filter + STT
  chunk-cancel/MAX_PATH/fallback-archive guard (`7fe1fd8`); immediate STT
  readiness sync and staged-key persistence through the main Save Settings
  button (`88e7575`); Settings → AI Provider snap-back fix (open-gated seed,
  preserve the edited profile, status-only bootstrap merge) plus the perpetual
  [`MANUAL_QA_CHECKLIST.md`](MANUAL_QA_CHECKLIST.md) (`501a172`).
- **Version bump:** `1.7.0 → 1.8.0` in `src/updater.py`, `src/ui_bridge.py`,
  `frontend/package.json`, `frontend/package-lock.json`,
  `frontend/src/lib/mockBridge.ts`, `scripts/package_portable.py`,
  version-asserting tests, and the active release docs. Historical v1.7.0
  changelog/commit references are untouched.
- **Gates:** `py_compile` OK; **704/704** backend tests; `npm test` **8/8**;
  `npm run typecheck` + `npm run build` PASS; PyInstaller
  (`YTTranscript.spec`) PASS; `scripts/package_portable.py` PASS.
- **Portable artifact:** `dist/YTTranscript-v1.8.0-Portable-win64.zip` —
  **77,150,741 bytes** (73.58 MiB), 287 entries, `testzip()` clean, SHA-256
  `676bcf14377690ad758d8da6afb2f97c05da7497d11ecb0b4dc67d1e4fd8df64`.
  Audit: zero forbidden files/dirs; `audio_engine`, `stt_engine` and
  `meeting_intake` present in the frozen archive.
- **Clean-room frozen smoke:** extracted outside the repo with a fresh `data/`,
  exit `0`, `mode:"real"`, `ready:true`, `version:"1.8.0"`, `presets:7`,
  `configKeys:41`, `errors:[]`, `data/webview/` beside the `.exe`, no
  `error.log`.
- **Released:** commit + `--no-ff` merge to `main`, annotated tag `v1.8.0`,
  push to `origin`, and GitHub Release with the portable ZIP
  (`https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.8.0`).
  Issue #5 closed; milestone `v1.8.0` completed. Older tags remain immutable.
- **Plan/ADR:** [`V1_8_IMPLEMENTATION_PLAN.md`](V1_8_IMPLEMENTATION_PLAN.md)
  Stage 4 · [`adr/0011-v18-audio-stt-meeting-engine.md`](adr/0011-v18-audio-stt-meeting-engine.md) ·
  [`../ROADMAP.md`](../ROADMAP.md) §v1.8.0 · [`PROGRESS.md`](PROGRESS.md) top
  entry · [`ARCHITECTURE.md`](ARCHITECTURE.md) §16.

---

## v1.7.0 checkpoint — RELEASED (2026-12-11; historical)

- **Branch:** `feat/v1.7.0-workflow-suite` (from clean `main` @ `9be7551`, v1.6.0).
  Checkpoint commits: Stage 1 (`1af1c4f` ADR 0010 + plan + in-app update
  checker), Stage 2 (`bcd16cf` Obsidian/Notion exporters), Stage 3
  (`47e7e84` watched channels/playlists sync), then the release chain:
  version bump to `1.7.0`, portable ZIP (77,058,977 B, SHA-256
  `8877c0124e17e655920f05d672e34ffc52cda595ca644fc1985f352bc57f69f3`),
  `--no-ff` merge `3eb5f7e` to `main`, annotated tag `v1.7.0` on the merge commit.
  **Push of `main` + tag pending explicit approval.** Manual Windows QA
  (checklist below) was approved before release.
- **Plan/ADR:** [`V1_7_IMPLEMENTATION_PLAN.md`](V1_7_IMPLEMENTATION_PLAN.md) ·
  [`adr/0010-v17-workflow-suite-updates-export-watchlist.md`](adr/0010-v17-workflow-suite-updates-export-watchlist.md) ·
  [`../ROADMAP.md`](../ROADMAP.md) §v1.7.0 · [`PROGRESS.md`](PROGRESS.md) top entry ·
  [`ARCHITECTURE.md`](ARCHITECTURE.md) §§10–12.
- **Stage 1 — In-App Update Checker:** GitHub Releases check in
  `src/updater.py` (`check_for_app_update`, `(5, 10)` timeout, never raises/
  logs/downloads; yt-dlp updater byte-identical), config keys
  `app_update_check_on_startup`/`app_update_dismissed_version`, bridge
  `check_app_update`/`dismiss_app_update`, Settings → Engine card +
  dismissible pill + Rail pill. **471/471**.
- **Stage 2 — Obsidian & Notion Export:** `src/obsidian_exporter.py` (YAML
  frontmatter + asset copy into `<vault>/<subfolder>/assets/`),
  `src/notion_exporter.py` (Notion REST via `requests` only, markdown →
  blocks with 2000-char/100-block limits, `test_notion_connection`); 6 config
  keys (30 schema, safe payload 32); Notion token write-only DPAPI
  `integration:notion` (status/hint only, never `config.json`, no Show/Hide);
  bridge exports synchronous under the `summary` lock; warn-only auto-export;
  Settings → Exports + Studio actions. **502/502**; sentinel tokens proven
  absent from every payload/event/config in tests.
- **Stage 3 — Watched Channels & Playlists Sync:** new
  `src/watchlist_manager.py` (atomic `data/watchlist.json`, gitignored +
  ZIP-excluded beside `secrets.dat`; CRUD, kind detection, `max_items`
  1–100 clamp, corrupt-file fallback, per-item `dismissed_video_ids` +
  cached `new_videos`); `ytdlp_engine.list_watch_source` (metadata-only
  `--flat-playlist --dump-single-json --playlist-end N`, configured cookies
  honored so private/unlisted sources work, `parse_flat_playlist` for
  playlist + channel payloads); bridge `list_watchlist`/`add_watch_item`/
  `update_watch_item`/`delete_watch_item`/`dismiss_watch_videos`/
  `sync_watchlist(item_id?)`, state in `get_bootstrap()`, `watchlist_updated`
  events; sync is sequential under the `sync` job lock, diffs against
  `data/archive.txt` + dismissed, halts on HTTP 429. Frontend Watchlist view
  + Rail badge (`Selected: X / 10 max per batch`; unselected videos stay
  listed; downloads reuse `start_download_batch`). **531/531** tests,
  typecheck/build PASS, real smoke `mode:"real", ready:true, version:"1.6.0",
  configKeys:32, errors:[]`, no `error.log`, no `data/watchlist.json`
  created by bootstrap.

### Manual Windows QA checklist (v1.7.0 — APPROVED 2026-12-11, release executed)

1. Launch dev app + frozen-style run: bootstrap clean, `errors:[]`, no
   `error.log`; Light/Dark both render.
2. **Update checker:** Settings → Engine → Check for Updates (online +
   offline); startup pill appears only for a newer undismissed version.
3. **Exports:** pick an Obsidian vault, export a summary (frontmatter +
   `assets/`); set a Notion token (status/hint only), Test Connection,
   export a page; confirm the token appears nowhere in `config.json`,
   logs, or the UI.
4. **Watchlist:** add a public playlist + a channel; Check / Check All;
   with a cookies file configured, check a private/unlisted playlist
   (e.g. Watch Later); verify already-downloaded videos are absent;
   select >10 new videos (checkboxes lock at the cap), download a subset
   (batch pipeline runs, unselected stay listed), Mark as Seen, enable
   toggle respected by Check All, Rail badge counts match; remove a source.
5. `?demo=watchlist` in browser mock mode renders the seeded watchlist.
6. Release (done, mirroring the v1.6.0 chain): version bump `1.6.0 → 1.7.0`
   in all version-bearing files (`c862f1e`), mandatory release chain
   (frontend build → PyInstaller → `package_portable.py` → clean-room frozen
   smoke `version:"1.7.0"`, `errors:[]`, no `error.log`), ZIP size + SHA-256
   recorded in `CHANGELOG.md`, `--no-ff` merge + annotated tag `v1.7.0`.
   Remaining: `git push origin main` + `git push origin v1.7.0` (approval).

---

## v1.8.0 Stage 3 checkpoint — DONE (2026-12-12; historical)

- **Branch:** `feat/v1.8.0-audio-meeting-suite` (Stage 2 commit `a8e41b9`).
  **No version bump, tag or push.**
- **Plan:** [`V1_8_IMPLEMENTATION_PLAN.md`](V1_8_IMPLEMENTATION_PLAN.md) Stage 3
  `[DONE]` · ADR 0011 §5–§6 · [`ARCHITECTURE.md`](ARCHITECTURE.md) §15.
- **New backend:** `src/meeting_intake.py` — validate the 10 extensions, clean
  titles, route `Output/_Meetings/<YYYY-MM-DD_Title>/` and
  `Output/_LocalMedia/<Title>/` with `Transcript/` + `Summary/` + `assets/`,
  `prepare_audio()` (ffmpeg voice extract + chunk; ≤18 MB native
  `.mp3`/`.m4a`/`.wav` passthrough otherwise → Settings → Engine), and an STT
  transcript renderer whose frontmatter carries Title/Date/Mode/Participants/
  STT model/Duration/source so Studio can re-summarize without re-running STT.
- **YouTube fallback:** `ytdlp_engine.download_audio_only` (`-f bestaudio/best`,
  anti-429 + cookies) and `orchestration.transcribe_video_fallback` — Gemini
  public-URL direct first (skipped with cookies), one warn then audio download
  + chunked STT, archive append, existing auto-summary/export flow, temp
  cleanup on completion and checkpoint/audio retention on partial 429.
- **Preset/context:** `meeting_mom` (Executive Summary, Key Takeaways, Key
  Decisions, `Task | PIC / Owner | Deadline | Status/Notes` table, Open
  Questions & Risks), prompt version 8; participant normalization (≤12) with
  strict no-hallucination mapping instructions; `summarize_file(participants=)`
  and frontmatter reuse.
- **Routing/parity:** media summaries use `Summary/<SafeTitle>_<preset>.md`;
  the Library scanner treats `_Meetings`/`_LocalMedia` children as document
  groups, `discover_transcripts` walks the deeper layout, and HTML/PDF/
  Obsidian/Notion are covered with empty `video_id`/`source_url`.
- **Bridge/UI:** `pick_media_file` (native dialog), `start_media_job` under the
  `"media"` lock, five-stage media stepper in Live Pipeline, new **Meetings &
  Media** view + Rail nav, `auto_transcribe_no_caption` toggle in Settings →
  Transcription, mock parity (`?demo=meetings`, `?demo=meetingdoc`).
- **Security:** exact-value STT error scrubbing at the adapter boundary;
  Deepgram `nova-3` + `id_en` sends `language_hint=id&language_hint=en` with
  `language=multi`. No key reaches config/logs/events.
- **Verification:** `py_compile` OK; **672/672** backend tests (59 new);
  `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real",
  ready:true, version:"1.7.0", presets:7, configKeys:41, errors:[]`, no
  `error.log`; Dark + Light visual audit of Meetings & Media, Rail and a
  `_Meetings` MoM in Document Studio, plus the media stepper and Settings
  toggle.
- **Next:** Stage 4 — manual Windows 11 QA, packaging audit (no `ffmpeg.exe`,
  `stt_checkpoints`, `audio_tmp`), version bump + release chain and tag
  `v1.8.0`, only with explicit approval (issue #5).

---

## v1.8.0 Stage 2 checkpoint — DONE (2026-12-12)

- **Branch:** `feat/v1.8.0-audio-meeting-suite` (Stage 1 commit `1507101`,
  from clean `main` @ `04c74d5`, v1.7.0). **No version bump, tag or push.**
- **Plan:** [`V1_8_IMPLEMENTATION_PLAN.md`](V1_8_IMPLEMENTATION_PLAN.md) Stage 2
  `[DONE]` · [`adr/0011-v18-audio-stt-meeting-engine.md`](adr/0011-v18-audio-stt-meeting-engine.md)
  §2–§5 · [`ARCHITECTURE.md`](ARCHITECTURE.md) §14.
- **Config:** 8 non-secret STT keys (`stt_provider`, `stt_model`,
  `stt_language`, `stt_diarize`, `stt_speechmatics_region`,
  `stt_chunk_minutes` 5–45, `stt_reuse_gemini_ai_key`,
  `stt_delete_temp_audio`) — schema v2, 30 → 38 keys (safe payload 40).
  Stray `stt_*_api_key` fields are stripped on load/save.
- **Engine (`src/stt_engine.py`):** pure-REST Gemini (inline ≤10 MB, Files API
  multipart → ACTIVE → generate → guaranteed DELETE; 404 →
  `gemini-2.5-flash`; direct YouTube `fileData.fileUri`), Speechmatics
  (`enhanced`, `eu1|us1|au1`, submit/poll/json-v2), Deepgram (`nova-3`,
  `multi` for id_en, same-speaker utterance merging), AssemblyAI
  (`universal-2`, upload/submit/poll, speaker labels, language detection).
  Uniform `TranscriptSegment`/`SttResult`, `[MM:SS] **[Speaker N]**: text`
  markdown, cumulative chunk offsets, 429/`Retry-After` + 5xx backoff, 3 s
  inter-chunk throttle, atomic per-chunk checkpoints at
  `data/stt_checkpoints/` with partial-result preservation and resume-skip.
- **Vault/bridge:** keys only in DPAPI under `stt:<provider>`; bootstrap
  `stt_key_statuses` (`configured | missing | locked_other_pc |
  reusing_ai_profile`, 4-char hint, `reused_from_ai`); Gemini AI-key reuse;
  `set_stt_api_key` / `clear_stt_api_key` / `test_stt_connection`.
- **UI:** Settings → Transcription STT panel (provider/language/model/region/
  chunk/diarization/reuse/delete, write-only key control with Replace/Clear,
  Test Connection, inline result) + full mock parity (`?demo=stt`).
- **Verification:** `py_compile` OK; **613/613** backend tests (571 + 42 new
  in `tests/test_stt_engine.py`); `npm run typecheck` + `npm run build` PASS;
  real smoke `mode:"real", ready:true, version:"1.7.0", configKeys:40,
  errors:[]`, no `error.log`, no `data/stt_checkpoints/` created during
  bootstrap; Dark + Light visual audit at 1280×820.
- **Next:** Stage 3 — YouTube no-caption fallback, meeting/local media intake,
  output routing and the `meeting_mom` preset (issue #4).

---

## v1.8.0 Stage 1 checkpoint — DONE (2026-12-12)

- **Branch:** `feat/v1.8.0-audio-meeting-suite` from clean `main` @ `04c74d5`
  (v1.7.0). **No version bump, tag or push.**
- **Decision/plan:** [`adr/0011-v18-audio-stt-meeting-engine.md`](adr/0011-v18-audio-stt-meeting-engine.md) ·
  [`V1_8_IMPLEMENTATION_PLAN.md`](V1_8_IMPLEMENTATION_PLAN.md) ·
  [`ROADMAP.md`](../ROADMAP.md) · [`ARCHITECTURE.md`](ARCHITECTURE.md) §13.
- **GitHub:** milestone *v1.8.0 — Audio & Meeting Engine (Phase A)* and
  Phase B/C milestones; labels `v1.8.0`/`stt`/`audio`/`meeting`/`phase-a`/
  `phase-b`/`phase-c`/`security`; issues **#2–#7**; project
  *YTTranscript Super App Roadmap* (`https://github.com/users/wparclabs-bit/projects/3`)
  with issue #2 moved to **In Progress**.
- **Stage 1 shipped:** `src/audio_engine.py` (portable-first ffmpeg lookup,
  system-PATH fallback, official BtbN/gyan.dev on-demand install with ZipSlip
  guard + atomic replace, `ffmpeg -i` duration parsing without ffprobe,
  voice-only mono 16 kHz 32 kbps extraction, 25-min/18-MB chunking with exact
  offsets, guarded temp cleanup); bridge `ffmpeg_status`/`get_ffmpeg_status`/
  `install_ffmpeg` under the `"update"` engine lock; Settings → Engine
  **Audio Engine (ffmpeg)** card with status badge, version/path, download/
  reinstall and live progress; `.gitignore` + `scripts/package_portable.py`
  forbid/audit the sidecars and audio temp folders.
- **Verification:** `py_compile` OK; **571/571** tests (531 + 40 new);
  `npm run typecheck` + `npm run build` PASS; real smoke
  `mode:"real", ready:true, version:"1.7.0", configKeys:32, errors:[]`, no
  `error.log`; real BtbN install → `ffmpeg N-129876-gaf226e2171-20261211`;
  150 s MP4 → 600,561 B voice MP3 → 3 chunks (`0.0 / 59.98 / 119.99` s,
  sum 150.0) → cleanup.
- **Next:** Stage 2 — Cloud STT engine (Gemini `gemini-3.8-flash` →
  `gemini-2.5-flash`, Speechmatics `enhanced`/`eu1`, Deepgram `nova-3`,
  AssemblyAI `universal-2`), separate STT settings + write-only DPAPI keys,
  and 429/checkpoint resilience (issue #3).

---

**Audience:** a fresh agent with no memory of the previous sessions.
**Purpose:** get you from zero to a correct first commit on the v1.5.0 milestone without
re-litigating v1.4.0 or repeating work.
**Written:** 2026-12-05, immediately after the documentation-alignment pass (`main` @ `403d71c`).

> Read this file top to bottom once. It is deliberately explicit: it tells you what to read, in what
> order, what is already done, what is next, which files you will touch, how to verify, and which
> mistakes have already cost time.

---

## 0. 60-second orientation

- **Product:** portable Windows 11 YouTube transcript + AI summary desktop app. PyWebView 6.2.1
  (`edgechromium`) shell + React 18 / TypeScript / Tailwind Studio in `frontend/`.
- **Shipped:** **v1.4.0** — 18 offline editorial diagram skills across 6 families, rendered as
  deterministic pure-Python vector SVG in the Studio and as true vector art in the PDF.
- **Next:** **v1.5.0 — Editorial HTML Export, Studio Speed & Diagram Polish**, four phases.
- **Your branch:** `feat/v1.5-html-export` (or a per-phase name), cut from `main`. Never commit
  feature work directly to `main`, never move a release tag.
- **Hard rule:** runtime is 100% pure Python. No Node, Deno, browser, ffmpeg, CDN or network
  dependency for rendering or export. Node/npm is build tooling only.

---

## 1. Read these, in this order

| # | File | Why you need it |
|---|---|---|
| 1 | [`../AGENTS.md`](../AGENTS.md) | The contract: architecture, removed legacy, invariants, commands, workflow. Shortest path to "don't break it". |
| 2 | [`../ROADMAP.md`](../ROADMAP.md) | **Canonical plan.** v1.4.0 baseline, the four v1.5.0 phases with file paths and exit gates, deferred backlog, mandatory release chain. |
| 3 | [`ARCHITECTURE.md`](ARCHITECTURE.md) | Shipped module map, end-to-end data flow, the render seam, the vector PDF pipeline, the full `UiBridge` surface. |
| 4 | [`PROGRESS.md`](PROGRESS.md) — **only the first ~10 lines** | The authoritative "Resume here" and the most recent stage entries. The rest is archival history; do not rewrite it. |
| 5 | [`adr/0008-editorial-diagram-suite-and-vector-pdf.md`](adr/0008-editorial-diagram-suite-and-vector-pdf.md) | Why the suite is shaped this way, why `Story` is never given an SVG, what is frozen for compatibility. |
| 6 | [`adr/0007-editorial-flowchart-engine.md`](adr/0007-editorial-flowchart-engine.md) | The `yt-flowchart-json` preset contract (`MAX_NODES = 9`, `MAX_DIAGRAMS = 2`). Still normative for that preset. |
| 7 | [`plans/editorial-flowchart-engine.md`](plans/editorial-flowchart-engine.md) | Working handoff for the diagram engine: commit map, layout decisions, the five visual-debt items now scheduled in ROADMAP Phase 3. |
| 8 | [`../README.md`](../README.md) §6 + §9, [`../CHANGELOG.md`](../CHANGELOG.md) v1.4.0 | User-facing behaviour and the release/checksum record. |

Read the code with **codegraph**, not by grepping: this repo has a local `.codegraph/` index
(gitignored, never commit it). `codegraph explore "<symbols or question>"` returns the verbatim
source plus callers in one call. Use it before editing any module.

**Do not read** the archival bodies of `PROGRESS.md`, the v1.0/v1.1 PRDs, or
`IMPLEMENTATION_PLAN.md` unless a task explicitly depends on them. They describe superseded designs
(Tkinter UI, Edge-headless PDF, three-format output) and will mislead you.

---

## 2. Where the project stands (verified)

| Item | Value |
|---|---|
| Branch | `main` == `origin/main` @ **`403d71c`** (docs pass) |
| Release commit | `4540189` (`chore(release): record v1.4.0 portable build checksum`) |
| Tag | annotated **`v1.4.0`** on `6cd6034` — **immutable** |
| Older tags | `v1.3.2`, `v1.3.1`, `v1.3.0`, `v1.2.1`, `v1.2`, `v1.1` — all immutable, ZIPs must stay reproducible |
| Test baseline | **348/348** (`py -3.12 -m unittest discover -s tests -p "test*.py"`, ~7 s) |
| Frontend | `npm run typecheck` + `npm run build` PASS |
| Artifact | `dist/YTTranscript-v1.4.0-Portable-win64.zip` — 76,929,795 B, SHA-256 `4fa7b20e4b8e4036632241c5c8236bb099e8ecc933e3ccbc85b0340a023d8d6c` |
| Remote | `https://github.com/wparclabs-bit/YTTranscript.git` — push **only with the user's explicit approval** |
| Working tree | clean; `.codegraph/`, `Output/`, `dist/`, `frontend/dist/` are gitignored |

The v1.4.0 release chain was completed and smoke-tested in a clean room:
`mode:"real"`, `ready:true`, `version:"1.4.0"`, `errors:[]`, portable `data/webview/`, no `error.log`.

---

## 3. Your mission — v1.5.0 in four phases

Full checklists and exit gates are in [`../ROADMAP.md`](../ROADMAP.md) §v1.5.0. This is the working
summary; the roadmap wins if they ever disagree.

### Phase 1 — Standalone editorial HTML exporter (headline)

Create `src/html_exporter.py` and `UiBridge.export_markdown_to_html(md_path, theme="light")`.
One summary `.md` becomes **one self-contained `.html`**: inline `<style>`, minimal inline vanilla
JS, inline vector `<svg>` diagrams, collapsible TOC, copy buttons, metadata header, light/dark tokens
with `localStorage`, and a print stylesheet. **Zero** `http://`/`https://` substrings except the
video's own source URL as display text.

- Diagrams go through the **existing seam**: `diagram_dispatcher.render_mermaid_editorial_svg()`.
  Unsupported types (`gantt`, `gitGraph`, `journey`, `pie`, `classDiagram`) become a styled `<pre>`
  of the source — never raw Mermaid text in the body.
- Writes use `exporters._fitted_path()` + `config_manager.atomic_write_text()`, stay inside the
  configured `Output/` root, and never modify the source `.md`.
- Result object mirrors `PdfExportResult` (`ok`, `path`, `message`); bridge returns the standard
  `{"ok", "data"}` envelope.
- Optional `ai_export_html` config key (default **off**) plus an auto-export hook in
  `summarizer`/`orchestration`, and a Settings toggle.
- First test file: `tests/test_html_export.py`.

**Exit gate:** all 18 skills **and** legacy flowcharts render into `.html` with zero raw Mermaid
fallback text and zero external network URLs (asserted by scanning the generated file).

### Phase 2 — Studio performance & unified export

One bridge call per document instead of one per diagram: `render_mermaid_editorial_batch(items,
theme)` → `{results: [{id, supported, skill, svg, width, height}]}`, order-preserving, never raising
on one bad fence. `MarkdownView` issues exactly one batch request and distributes results. Add a
unified **Export** menu (PDF / HTML / Markdown / Bundle) in `DocumentStudio`, quick actions in
`Rail`, and a `FlowchartCard` hover toolbar (Copy SVG / Save `.svg` / View Source). Bundle writer
lives in `src/exporters.py`; tests in `tests/test_diagram_suite_p4.py`.

**Exit gate:** a 10-diagram document resolves in 1 bridge call; Export Bundle writes consistent
`.md` + `.html` + `.pdf` into one folder with atomic writes.

### Phase 3 — Diagram craft polish (the five v1.4.0 visual-debt items)

1. **Quadrant labels** (`src/diagram_family_quant.py`): leader lines into open margin slots instead
   of dropping a label.
2. **State-machine back-edges** (`src/diagram_family_interaction.py`): route multi-rank returns
   through outer left/right gutters so no connector crosses an intermediate card.
3. **Dark-mode gridlines** (`src/diagram_family_quant.py`): ~35% → ~50–55% of `hairline`.
4. **Density fallbacks** (`src/diagram_family_interaction.py`, `src/diagram_family_flow.py`):
   compact/wrapped layouts for 6+ participant sequences and wide grouped pipelines, natural width
   ≤ 840 px.
5. **ER polish** (`src/diagram_family_schema.py`): wrap long relationship verbs inside the 64 px
   gutter; deterministic `+N more` above the 8-row cap.

Every change must preserve the SVG invariants (below) and pass `tests/test_diagram_polish_v15.py`
(new, all five cases, Light + Dark).

**Exit gate:** the regression suite covers all five edge cases in Light and Dark across Studio,
HTML and PDF.

### Phase 4 — Cross-format parity & release

New `tests/test_release_parity.py` renders one golden corpus (18 skills + legacy flowchart + plain
prose) through the Studio bridge, `src/html_exporter.py` and `src/pdf_exporter.py`; assert identical
diagram counts, **0** raster images in the PDF, **0** external assets in the HTML. Then bump
`1.4.0` → `1.5.0` in every version-bearing file and run the mandatory release chain.

Version-bearing files (all of them):

| File | Symbol / line |
|---|---|
| `src/ui_bridge.py` | `UiBridge.VERSION` |
| `frontend/package.json` | `"version"` |
| `frontend/package-lock.json` | root + package version |
| `frontend/src/lib/mockBridge.ts` | bootstrap `version` |
| `scripts/package_portable.py` | `VERSION`, `ARCHIVE`, docstring |
| `tests/test_stage_v12_bridge.py` | asserted bootstrap version |
| `tests/test_stage_v12_packaging.py` | `UiBridge.VERSION` + ZIP name assertions |

**Exit gate:** golden corpus passes on all three renderers, release chain is green, tagged artifact
published with its SHA-256 in `CHANGELOG.md`.

---

## 4. Branch, commit and progress protocol

```powershell
cd D:\WingAI\Projects\YT-Transcript
git checkout main
git pull                      # only if the user approves network use
git checkout -b feat/v1.5-html-export
```

- **One stage per commit.** Conventional prefixes are already used in history: `feat:`, `feat(diagrams):`,
  `fix:`, `docs:`, `chore(release):`, `test:`.
- **Strict TDD:** write the failing test first (red), implement the minimum (green), then refactor.
  A stage is not done until `py_compile`, imports, the full backend suite, `npm run typecheck` and
  `npm run build` pass.
- **Before coding:** run the baseline suite and record the count in `docs/PROGRESS.md` with a
  "Resume here" line (the top section is authoritative).
- **At the end of every stage:** update `docs/PROGRESS.md`; keep `ROADMAP.md` checkboxes current.
  On any interruption, write the exact next command into "Resume here".
- **Merge:** `git merge --no-ff feat/v1.5-...` into `main` only after the exit gate is green and the
  user approves. **Push and tag only with explicit approval.**
- Do not rewrite history, force-push, or touch `.codegraph/`, `Output/`, `dist/` or `frontend/dist/`.

---

## 5. Code map you will actually touch

### The render seam (use it, never bypass it)

```python
detect_editorial_skill(source, *, infer=True)   # directive `%% editorial: <skill>` first, then inference
can_render_editorial(source, *, infer=True)     # implemented skills only
parse_mermaid_for_skill(source)
render_mermaid_editorial_svg(source, theme, title)
    → {"skill", "title", "direction", "svg", "width", "height"} | None
```

All in `src/diagram_dispatcher.py`. The Studio (`UiBridge.render_mermaid_editorial`) and the PDF
(`pdf_exporter`) already call it with `infer=True`, so an old saved `.md` upgrades to editorial
vector on load/export. Your HTML exporter must do the same. `build_html()` keeps the strict opt-in
(`editorial_mermaid=False`) for the legacy Mermaid-PNG path — do not change that default.

### `UiBridge` conventions (`src/ui_bridge.py`)

- Every public method returns `{"ok": bool, "data"?: …, "error"?: str}` via `_ok` / `_err`.
- Long work: acquire the single job lock with `job_controller.try_acquire("summary")`, `_spawn(...)`
  a worker, emit `_stage(...)`, release in `finally`, and `emit("library_updated", ...)` on success.
  Follow `export_single_pdf` → `_run_export_pdf` (lines ~587–628) as the template.
- Paths: validate against the configured `Output/` root (`library_index.read_document`,
  `_ensure_within_root`); writes go through `_write_export` + `exporters._fitted_path`.
- Themes: `_theme_name(theme)` normalises to `"light"` / `"dark"`.
- Errors: `_scrub(exc)` before logging or emitting — secrets must never surface.
- Result locations: `_result_location([...])` feeds the existing "open result folder" UI.

### PDF pipeline (`src/pdf_exporter.py`)

`export_markdown_to_pdf()` → `build_html_document()` reserves a single-cell table slot per editorial
fence → `pymupdf.Story` renders prose → `_place_editorial_slots()` redacts the marker and overlays
the SVG-derived PDF with `show_pdf_page` → `_finalise_slots()` subsets fonts. **Never hand an SVG to
`Story`**: it rasterizes it. Your HTML exporter is a separate, simpler path — no Story, no PDF.

### Frontend contract (`frontend/src/lib`)

- `types.ts` holds the `Bridge` type and every result shape; add `ExportHtmlResult` and the new
  method signature there first.
- `bridge.ts` is a thin `this.call("method_name", ...)` wrapper over `window.pywebview.api`.
- `mockBridge.ts` must stay in parity: seeded documents, mocked results, realistic delays. The
  browser-only dev experience and the headless visual audit depend on it.
- `MarkdownView.tsx` routes `language-yt-flowchart-json` to `FlowchartDiagram` and
  `language-mermaid` to `MermaidDiagram`; both use `FlowchartCard` for chrome. Phase 2 changes how
  these fetch SVGs (batch), not what they render.
- All UI copy is English; the design system is the "warm editorial" one already in `index.css`.

### Config (`src/config_manager.py`)

`DEFAULT_CONFIG` is the schema; `normalize_config()` migrates and clamps. Add `ai_export_html: False`
next to `ai_export_pdf`, then mirror it in `types.ts` (`Config`), `mockBridge.ts` (16 keys today →
17), and the Settings modal. `tests/test_stage_a*.py` / `test_stage_v12_*` assert key counts and
defaults — update them deliberately.

---

## 6. Invariants that will get a change rejected

- **Offline frontend:** zero CDN fonts/scripts/styles. Mermaid, fonts, icons are bundled in
  `frontend/dist`.
- **Portable storage:** every writable path from `config_manager.app_root()`; WebView2 profile at
  `data/webview/`. Never `%APPDATA%`, `LocalAppData`, `ProgramData` or the registry.
- **Frozen assets:** resolve bundled files from `sys._MEIPASS`, with `_internal/frontend/dist` as the
  frozen fallback.
- **Secret safety:** API keys / bearer tokens / Notion tokens never appear in `error.log`,
  `job_state`, `log` events, console output or fixtures.
- **Single job:** one `JobController` lock shared by downloads, summaries, PDF **and HTML** export,
  meta-summary, transcription, sync and `yt-dlp` updates.
- **Anti-429:** sequential videos, 10-new-video cap per run, archive skip,
  `--sleep-requests 1.5 --sleep-subtitles 5`, randomized 45–75 s cooldown, native/original captions
  (manual first, then original automatic), halt-and-notify on 429. Never tight-loop retry.
- **Zero heavy runtime deps:** no ffmpeg, Node, Deno, Playwright or browser. Pillow handles `.webp`.
- **Pure-Python export:** PyMuPDF in-process; never invoke `msedge.exe`, `--headless`,
  `--user-data-dir`, or `assets/js/mermaid.min.js`.
- **Editorial SVG invariants:** no `<script>`, `<foreignObject>`, `<marker>` or
  `dominant-baseline`; explicit `<polygon>` arrowheads; numeric baselines; at most two accents;
  valid XML; **0 raster images** through MuPDF; natural width ≤ 840 px.
- **PDF placement:** atomic single-cell table slot + `show_pdf_page` overlay; heading and diagram
  share one row. `Story` never receives a diagram.
- **Frozen preset:** `Editorial Flowchart` keeps `yt-flowchart-json`, `MAX_NODES = 9`,
  `MAX_DIAGRAMS = 2`, its repair rules and the zero-plugin Obsidian hybrid `.md`.
- **`error.log`:** portable root, lazy creation, sanitized, single-warning dedup.
- **Tags are immutable:** never move, overwrite or rebuild `v1.4.0` or any older tag/ZIP.

---

## 7. Verification playbook (Windows 11)

Python is 3.12 via `py -3.12` (bare `python` is not on PATH). Run from the repo root.

```powershell
# 1. Compile every backend module
py -3.12 -c "import glob, py_compile; [py_compile.compile(f, doraise=True) for f in glob.glob('src/*.py')]"

# 2. Full backend suite — expect 348 tests, OK (baseline before your first change)
py -3.12 -m unittest discover -s tests -p "test*.py"

# 3. Frontend
cd frontend
npm run typecheck
npm run build
cd ..

# 4. Live smoke with the real bridge (opens a window briefly)
py -3.12 src/web_app.py --smoke 3.5

# 5. Release chain (Phase 4 only, on the release commit)
py -3.12 -m PyInstaller --noconfirm --clean YTTranscript.spec
py -3.12 scripts/package_portable.py
```

Clean-room frozen smoke (release gate): extract the ZIP **outside** the repo, run
`YTTranscript.exe --smoke 4.5 --smoke-out smoke.json`, require exit `0`, `mode:"real"`,
`ready:true`, the release `version`, `errors:[]`, portable `data/webview/`, no `error.log`; then
delete `smoke.json` and record the ZIP size + SHA-256 in `CHANGELOG.md`.

**PowerShell gotcha:** `py … 2>&1` makes PowerShell wrap unittest's stderr output in a
`NativeCommandError` and can leave `$LASTEXITCODE = 1` even when the run says `OK`. Judge the run by
`Ran N tests … OK`, or run without `2>&1`. Do not "fix" a passing suite because of the red text.

---

## 8. Known traps (learned the hard way)

1. **`pymupdf.Story` rasterizes SVG.** It also ignores `<marker>` and `dominant-baseline`. That is
   why diagrams bypass Story entirely. Any "simplification" that puts a diagram back into Story
   regresses the PDF to multi-megabyte bitmaps.
2. **Theme re-render, not CSS invert.** Diagram SVGs are generated per theme from
   `editorial_svg.ThemeTokens`. Never apply `filter: invert()` in HTML or CSS.
3. **Path validation is mandatory.** Every bridge method that reads/writes a path validates it
   against the configured output root; path traversal tests exist and will fail if you skip it.
4. **`mockBridge.ts` drift breaks the browser audit.** Any new bridge method needs a mock with the
   same envelope shape and realistic latency, or the headless visual audit fails.
5. **Config key count is asserted.** Adding `ai_export_html` changes `configKeys` from 16 to 17 in
   smoke output and tests; update them together.
6. **Do not add runtime dependencies.** New Python packages need an ADR and must survive
   PyInstaller; the answer is usually "use PyMuPDF / stdlib".
7. **Encoding.** UTF-8 on every file and pipe; sanitize `\ / : * ? " < > |`; stay under
   `MAX_PATH` (260).
8. **Line endings.** The repo is CRLF on Windows; `git add` prints LF→CRLF warnings. Harmless. Do
   not "normalize" whole files.
9. **Never commit** `.codegraph/`, `Output/`, `dist/`, `frontend/dist/`, `data/config.json`,
   `data/prompts.json`, `smoke.json` or `error.log`.
10. **Docs and code must agree.** If you change a count, a version, a module list or a phase, update
    `ROADMAP.md`, `docs/ARCHITECTURE.md`, `AGENTS.md`, `docs/PROGRESS.md` and `CHANGELOG.md` in the
    same commit — the previous pass existed precisely because they had drifted.

---

## 9. First-session checklist

Do these before writing feature code:

- [ ] `git status -sb` → clean, `main` == `origin/main` @ `403d71c`.
- [ ] `git tag --list` → `v1.4.0` present; do not touch it.
- [ ] Read §1 files in order (AGENTS, ROADMAP, ARCHITECTURE, PROGRESS top, ADR 0008/0007, plan).
- [ ] Run `codegraph explore "diagram_dispatcher render_mermaid_editorial_svg"` and
      `codegraph explore "export_single_pdf _run_export_pdf build_html_document"`.
- [ ] Run the 348-test baseline and the frontend checks; record both in `docs/PROGRESS.md`.
- [ ] Create `feat/v1.5-html-export` from `main`.
- [ ] Write the Phase 1 stage breakdown + "Resume here" in `docs/PROGRESS.md`.
- [ ] Write the first failing test in `tests/test_html_export.py`.
- [ ] Confirm with the user before any `git push`, tag creation, or version bump.

---

## 10. Definition of done for v1.5.0

1. Phase 1–4 exit gates in `ROADMAP.md` all satisfied, checkboxes ticked.
2. `py_compile` clean; full suite green (≥ 348 + new tests); `npm run typecheck` + `npm run build`
   pass.
3. HTML export is one self-contained file per summary: no CDN, no external URL except the source
   video link, all 18 skills + legacy flowcharts inline as vector SVG.
4. Studio, HTML and PDF agree on diagram counts for the golden corpus; PDF still has 0 raster images.
5. Version `1.5.0` in every version-bearing file; `CHANGELOG.md` has the artifact size + SHA-256.
6. Mandatory release chain green in a clean room; `v1.5.0` annotated tag created and pushed **with
   approval**; prior tags and ZIPs untouched.
7. `ROADMAP.md`, `docs/ARCHITECTURE.md`, `AGENTS.md`, `docs/PROGRESS.md`, `README.md` and the plan
   doc all describe v1.5.0 consistently.

---

## 11. Where to write things down

| Question | File |
|---|---|
| What are we building next, and is it done? | [`../ROADMAP.md`](../ROADMAP.md) |
| Where exactly did the last session stop? | [`PROGRESS.md`](PROGRESS.md) top section |
| How does the shipped system work? | [`ARCHITECTURE.md`](ARCHITECTURE.md) |
| Why was a non-obvious choice made? | [`adr/`](adr/) — add `0009-…` before deviating |
| What shipped in which release, with checksums? | [`../CHANGELOG.md`](../CHANGELOG.md) |
| What must an agent never do? | [`../AGENTS.md`](../AGENTS.md) §3 |

---

## 12. If you get stuck

- Re-read the exit gate for the phase you are in; if the gate is ambiguous, tighten it in
  `ROADMAP.md` **before** coding.
- Prefer the smallest change that satisfies the gate. v1.5.0 is a polish + export milestone, not a
  rewrite.
- If a diagram looks wrong, inspect the SVG string from
  `render_mermaid_editorial_svg()` before touching layout code — most bugs are geometry or theme
  tokens, not rendering.
- If the PDF regresses, check that no SVG reached `Story` and that `_finalise_slots()` still runs.
- When in doubt, ask the user. They would rather answer one question than review a wrong branch.

---

**Paste-ready kickoff prompt for the new session:**

> Read `docs/HANDOFF.md` first, then follow its §1 reading order (`AGENTS.md`, `ROADMAP.md`,
> `docs/ARCHITECTURE.md`, the top of `docs/PROGRESS.md`, ADR 0008/0007, and the diagram-engine plan).
> Confirm the 348/348 baseline, create `feat/v1.5-html-export` from `main`, and start **v1.5.0 Phase 1
> — `src/html_exporter.py` + `UiBridge.export_markdown_to_html`** test-first. Do not push, tag or bump
> the version without my approval.
