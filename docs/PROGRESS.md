# PROGRESS — YT Transcript Downloader

**Purpose:** survive interruptions. This file is the authoritative record of what has been done, what is in flight, and exactly where to resume. It is updated at the end of every stage and immediately on any interruption.

**Last updated:** 2026-12-13 — v1.10.0 released (UI/UX overhaul Waves 1-3; see the top entry). Historical: 2026-12-07 - **v1.5.0 released on `main`** (merge `24d6e08`, annotated tag `v1.5.0`; branch cut from `main` @ `6fc16fe`). Baseline re-verified before any change: `py_compile` OK, **348/348** backend tests, `npm run typecheck` + `npm run build` PASS. Stage breakdown: **1.1** `src/html_exporter.py` (one self-contained editorial `.html` per summary: inline CSS/JS, theme tokens + toggle, collapsible TOC, copy buttons, metadata header, print stylesheet, diagrams through `diagram_dispatcher.render_mermaid_editorial_svg` with paired light/dark slots, styled `<pre>` fallback) + `tests/test_html_export.py`; **1.2** `UiBridge.export_markdown_to_html` (output-root validation via `library_index.read_document`, single-job lock, standard envelope, `library_updated`); **1.3** `ai_export_html` config key (default off) + auto-export hook + frontend types/mock/Settings toggle/Studio Export HTML action. **Phase 1 is complete** (commits `90ad0fc` exporter + bridge, `3b9369f` config/auto-export/Studio wiring). `src/html_exporter.py` turns one summary `.md` into one self-contained `.html` (inline CSS/JS, `:root`/`[data-theme="dark"]` tokens, `prefers-color-scheme` + `localStorage` toggle, collapsible TOC, copy buttons, metadata header, print stylesheet forced to the light palette, paired light/dark inline SVG slots, styled `<pre>` fallback for unsupported Mermaid, `yt-flowchart-json` payloads rendered as vector diagrams with the preview/details chrome stripped). Every diagram goes through `diagram_dispatcher.render_mermaid_editorial_svg`; no `http(s)://` survives except the source URL (the SVG namespace is dropped when inlining). `UiBridge.export_markdown_to_html` validates via `library_index.read_document`, holds the single-job lock, emits `exporting_html` → `done`/`error` and `library_updated`. `ai_export_html` (default off, 17 config keys) auto-exports after summaries in `orchestration.run_post_download_ai` and `UiBridge._run_summary`, is exposed in Settings and has a Studio **Export HTML** action, mock bridge parity and stepper mapping. Verification: `py_compile` OK, **366/366** backend tests (348 + 18 new in `tests/test_html_export.py`), `npm run typecheck` + `npm run build` PASS, real WebView2 smoke `mode:"real", ready:true, version:"1.4.0", configKeys:17, errors:[]`. **Phase 2 is complete**: `UiBridge.render_mermaid_editorial_batch` (order-preserving; one bad fence never fails the batch - the 10-diagram exit gate is asserted), `MarkdownView` issues exactly one batch request and distributes results to each `MermaidDiagram`, `exporters.write_summary_bundle` + `UiBridge.export_document_bundle` write `.md`/`.html`/`.pdf` into one validated folder and report it through `result_dir`, and the Studio has a unified **Export** menu (PDF/HTML/Markdown/Bundle), Rail quick exports and a `FlowchartCard` hover toolbar (Copy SVG / Save .svg / View Source). Verification: **372/372** backend tests (7 new in `tests/test_diagram_suite_p4.py`), `npm run typecheck` + `npm run build` PASS. **Phase 3 is complete**: all five v1.4.0 visual-debt items are fixed - quadrant labels fall back to nearest-first margin slots with hairline leaders (every point keeps a label), multi-rank state-machine return edges route through outer gutters (no connector crosses a state card), dark-theme gridlines use 0.52 opacity instead of 0.35, sequences support up to 10 participants with a compact 6+ layout (header cards never overlap, width stays 800), wide grouped `dp_integration` columns wrap into stacked rows within the 780 px editorial budget, and long ER verbs wrap/ellipsize inside the 64 px gutter with exact `+N more` remainder. New `tests/test_diagram_polish_v15.py` covers every case in Light and Dark plus a cross-format check (Studio batch → HTML → PDF with 0 raster images). Verification: **381/381** backend tests, `npm run typecheck` PASS. **Phase 4 is complete locally**: `tests/test_release_parity.py` renders the golden corpus (18 skills + legacy flowchart + prose) through the Studio batch, the HTML exporter and the PDF exporter with identical diagram counts, 0 external assets in the HTML and 0 raster images in the PDF; every version-bearing file is `1.5.0`; and the mandatory release chain produced `dist/YTTranscript-v1.5.0-Portable-win64.zip` - **76,953,778 bytes**, SHA-256 `1a55a18841b05e90961a8be4cddcc6a558468c6cfaca3116219202e85b253191` - with a clean-room frozen smoke (exit `0`, `mode:"real"`, `ready:true`, `version:"1.5.0"`, `configKeys:17`, `errors:[]`, portable `data/webview/`, no `error.log`). Verification: **384/384** backend tests, `npm run typecheck` + `npm run build` PASS. **Resume here: v1.5.1 is released and pushed** (`main` == `origin/main`, annotated tag `v1.5.1`). It is a security patch from the Claude-BugHunter review: HTML-reader sanitization and the `open_path`/`reveal_in_explorer` allowlist, at **388/388 PASS**; portable ZIP **76,954,335 B**, SHA-256 `f034f639898280f470e8b36fd1d6528430478a13f0eb69c5a9536ce1b9879774`. The next milestone comes from the deferred backlog.

**2026-12-13 - v1.10.0 RELEASED (UI/UX Overhaul, `feat/v1.10-ui-ux-overhaul`)**
Commits: Wave 1 `9f28c3d`, Wave 2 `e6db74a`, Wave 3 + Radix Select empty-value
fix + version bump + docs (release-prep commit on the branch, then `--no-ff`
merge to `main`). **Wave 1:** collapsible 4-zone left rail (60px <-> 268px),
flat nav, inline REC status (zero layout shift), one-primary-CTA discipline,
WCAG AA tokens locked by `themeTokens.test.ts`, accessible toast + completion
CTA, `min_size=(960, 640)`. **Wave 2:** Live Recorder 2-column handoff
(`handoffSelectedSessionId`), accent-surface noise cut 7 -> 3; backend +
UI Library rename/delete (`src/library_index.py`: traversal-proof
`PermissionError`, collision preflight, transcript/summary/PDF + frontmatter
consistency; 9 isolated tests); jargon -> plain-language copy in 5 views.
**Wave 3:** self-hosted Doppio One (display, `font-normal` only) + Fog Sans
(body) bundled offline with license files under `frontend/src/assets/fonts/`
(raw `docs/fonts/` removed, duplicates/Outline not committed); every native
`<select>` migrated to `@radix-ui/react-select` with `EMPTY_SELECT_SENTINEL`
+ first-option fallback + `<ItemText>` + `z-[70]`, themed `Checkbox`; Live
Recorder above-the-fold (dynamic H1, segmented modes, Dual Track 2-column
devices, unified Test/Record footer); `SettingsModal.tsx` 2,684 -> 305 lines
plus `frontend/src/views/settings/` modules behind an accessible `Modal`
(focus trap `nextTrapIndex`); typography scale {11,12,13,14,16,20,26,42}
locked by `typographyTokens.test.ts`. **Verification:** `py_compile` OK;
**859/859** backend; `npm test` **90/90**; typecheck/build PASS; PyInstaller +
package PASS; ZIP `dist/YTTranscript-v1.10.0-Portable-win64.zip` -
**77,630,555 bytes** (74.03 MiB), 291 entries, `testzip()` clean, SHA-256
`1c91e82868087811e98066c439cf84b74af223928fc4b66113cde55cece80346`; fonts +
`_portaudiowpatch` bundled, zero forbidden payload. Clean-room smoke
`D:\\WingAI\\Cleanroom\\smoke-v110-final.json`: exit 0,
`{"mode":"real","ready":true,"version":"1.10.0",...,"errors":[]}`, no
`error.log`, frontend parity 65/65. **Resume here: v1.10.0 is released on
`main`.** Next: plan the deferred backlog (multi-video meta-summary,
preset-pack JSON import/export; NIM Riva gRPC stays Deferred per ADR 0012)
and manual Phase C hardware QA. Do not move the released tags.

**2026-12-13 — v1.9.0 prepared on `feat/phase-c-live-recorder`**
(HEAD `458fc8a` + uncommitted version-bump/docs/build working tree; baseline
849/849 + 52/52). **Phase C — Live Meeting Audio Recorder (issue #7; ADR 0013).**
**C1 engine (`src/audio_recorder.py`):** `PyAudioWPatch==0.2.12.9` (zero runtime
deps; `numpy` still excluded) with a dedicated COM/PortAudio worker thread,
native channel/rate opens, `paInt16` → `paFloat32` fallback, wall-clock silence
padding, crash-safe 60 s per-track segments + atomic `manifest.json`, WAV header
repair + orphan adoption, pause/resume, disk guard (<2 GB warn / <250 MB stop),
mic-silence detector and bounded shutdown. **C2 pipeline/bridge
(`src/meeting_recorder_pipeline.py`, `src/ui_bridge.py`):** per-track STT
(`You` / `Remote` / `Remote 1..N`, isolated diarization + checkpoint keys),
silent-track skip, pure-Python WAV concat/downmix fallback without ffmpeg
(18 MB guard), chronological merge into `Output/_Meetings/` with `meeting_mom`,
opt-in delete-after-success, `RecorderController` independent of `JobController`,
recovery/delete guards, enriched `SessionSummary` (`size_bytes`, signal flags,
`transcribed_at`, `output_dir`) and the `window.events.closing` hook. **C3 UI
(`frontend/src/views/LiveRecorderPanel.tsx`, `liveRecorderState.ts`):** Import
File / Live Recorder tabs, local-only privacy banner, device pickers + Test
Audio, dual level meters (~7 Hz), crash-recovery banner, post-recording handoff,
one-primary-per-state rule and persistent REC/PAUSED pill + recovery badge.
**Verification:** `py_compile` OK; **849/849** backend; `npm test` **52/52**;
typecheck/build PASS; PyInstaller (`YTTranscript.spec`) + package PASS; ZIP
**77,384,914 bytes** (73.80 MiB), 288
entries, `testzip()` clean, SHA-256 `d96b228e8596076be408918fd9ee66e94ed6ef332062fdcccc4a8860faf32305`; positive
`_portaudiowpatch*.pyd` bundle check; ZERO `numpy`, Whisper payload, user state
or forbidden sidecars. Clean-room extraction ready at
`D:\WingAI\Cleanroom\YTTranscript\YTTranscript.exe` (no `data/`,
no `bin/whisper/`, no `secrets.dat`). **Not committed/merged/tagged/pushed.**
**Resume here:** review the v1.9.0 working-tree diff, run the manual clean-room
hardware QA (mic/headset/speaker/FxSound matrix), then merge/tag only with
explicit approval. Next: Phase C hardware QA sign-off; Phase B Slice B2
(NVIDIA NIM Riva gRPC) remains **Deferred** (ADR 0012 §7). Do not move the
released tags.

**2026-12-12 — v1.8.2 RELEASE CANDIDATE prepared on `feat/phase-b1-local-whisper`** (HEAD `6c14ff4` + unbumped docs/version working tree; baseline 752/752 + 29/29). **Phase B Slice B1 — Local Offline whisper.cpp STT (issue #6; ADR 0012).** Recon first (Range-verified CUDA ZIP listings, HF `lfs.oid` model hashes, `ggml-org` upstream rename), then B1-A backend (`src/whisper_local.py`: pinned `b5907` variants `cpu/blas/cuda12/cuda11`, cached `nvidia-smi` hardware probe ≤2 s, SHA-256-verified atomic sidecar install into `bin/whisper/`, 5-model GGML manager in `data/models/whisper/`, WAV 16 kHz mono runner with `--no-gpu` retry and diarization warning; keyless dispatcher/readiness in `stt_engine`/`orchestration`; bridge `get_whisper_status`/`install_whisper_binary`/`install_whisper_model`/`delete_whisper_model`/`cancel_whisper_download`; packaging guard rejects `bin/whisper/`, `data/models/`, `*.gguf`, `ggml-*.bin`) and B1-B frontend (sequential local setup panel + live readiness in Settings → Transcription & Archive, `Local Whisper (Offline)` badge in Meetings & Media, draft-model readiness/test sync, mock parity). **Slice B2 (NVIDIA NIM Riva gRPC) is Deferred / Out of Scope for v1.8.2** (ADR 0012 §7) — no `nvidia_nim` provider, vault entry, or UI ships. **Verification:** `py_compile` OK; **752/752** backend; `npm test` **29/29**; typecheck/build PASS; live isolated E2E in `%TEMP%` (blas + tiny SHA-verified installs, offline connection test, WAV transcription with diarization warning) PASS, temp deleted. **Artifact:** `dist/YTTranscript-v1.8.2-Portable-win64.zip` — **77,200,410 bytes** (73.62 MiB), 287 entries, `testzip()` clean, SHA-256 `d139cc38d5c729524867af7026de3fce01da73ed83705605a7db96f143a25c51`; audit found ZERO Whisper payload and ZERO user state. Clean-room extraction ready at `%TEMP%\yttranscript-v182-cleanroom\YTTranscript\YTTranscript.exe` (initial tree: artefacts only, no `data/`, no `bin/whisper/`, no `secrets.dat`); manual clean-room smoke still pending. **Not committed/merged/tagged/pushed.** **Resume here: review the v1.8.2 working-tree diff, run the manual clean-room smoke, then merge/tag only with explicit approval. Next milestone after that: Phase C** (WASAPI live recorder, issue #7). Do not move the `v1.8.1`/`v1.8.0`/`v1.7.0` tags.

**2026-12-12 — v1.8.1 RELEASED on `main`** (merge `eafdd46`, tag `v1.8.1`; baseline 706/706 + 16/16). **AI Provider sequential UX + CI release guard.** Version bumped `1.8.0 → 1.8.1` in `src/updater.py`, `src/ui_bridge.py`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/lib/mockBridge.ts`, `scripts/package_portable.py`, version-asserting tests, active README/docs, and `CHANGELOG.md`. **UX:** `Settings -> AI Provider` now flows profile strip → 01 Connection & Auth → 02 Model Selection (single Model ID + Fetch Models + Pinned/Recent chips) → 03 Verify & Activate (Test Connection / Save Profile / Save & Set Active / Delete) → 04 Advanced; staged write-only keys auto-persist on Fetch and all save actions, `requires_key: false` never sends `transient_api_key`, and Clear is gated by `canClearProfileKey`. **UI polish:** three-tier dark elevation via `--bg-card` (modal shell → section card → recessed input) with burnt orange reserved for the primary CTA. **CI:** workflow runs frontend + backend tests, detects an existing curated release, and publishes only a non-overwriting draft. **Verification:** `py_compile` OK; **706/706** backend; `npm test` **16/16**; `npm run typecheck` + `npm run build` PASS; PyInstaller + `scripts/package_portable.py` PASS. **Artifact:** `dist/YTTranscript-v1.8.1-Portable-win64.zip` — **77,153,028 bytes** (73.58 MiB), 287 entries, `testzip()` clean, SHA-256 `7f010cdc03623ec873fbe209ace2205f49c1e98e9f5cf86560bbbc64c699a900`; audit found ZERO `ffmpeg.exe`/`ffprobe.exe` and ZERO user state (`config.json`, `prompts.json`, `secrets.dat`, `watchlist.json`, `archive.txt`, `error.log`, `docs/`, `tests/`, `data/audio_tmp/`, `data/stt_checkpoints/`, `data/webview/`, non-empty `Output/`, stray `.pyc`). **Released:** clean-room smoke PASS; commit `997bfa3`, `--no-ff` merge `eafdd46`, tag `v1.8.1` and the curated GitHub Release with the portable ZIP; Issue #8 closed and Done in Project #3. CI `release.yml` run 48936754195 stopped at the backend test gate on Windows 8.3 temp-path assertions before the guard steps, which were skipped; the curated release remains intact, and the fix is on `fix/ci-windows-shortpath-tests`. **Resume here: Phase B** (local whisper.cpp + NIM Riva gRPC, issue #6). Do not move the `v1.8.1`/`v1.8.0`/`v1.7.0`/`v1.6.0`/`v1.5.1`/`v1.5.0` tags.

**2026-12-12 — v1.8.0 RELEASED on `main`** (annotated tag `v1.8.0`; Stage 3 baseline 672/672, **704/704** after Stage 4). **Version bumped 1.7.0 → 1.8.0** in `src/updater.py`, `src/ui_bridge.py`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/lib/mockBridge.ts`, `scripts/package_portable.py`, version-asserting tests, and the active release docs. **Live QA fixes shipped:** native media picker cancel/filter, STT chunk cancellation, MAX_PATH fitting and fallback-archive guard (`7fe1fd8`); immediate STT readiness sync and staged-key save through the main Save Settings button (`88e7575`); Settings → AI Provider snap-back fix (open-gated draft seed + preserve edited profile + status-only bootstrap merge) and the perpetual [`MANUAL_QA_CHECKLIST.md`](MANUAL_QA_CHECKLIST.md) (`501a172`). **Manual QA coverage:** core v1.7.0 baseline, Audio Engine (ffmpeg) install, all four STT providers with write-only DPAPI keys and readiness sync, QA-1 picker/Deepgram `nova-3`, QA-2 Meeting MoM and exports without `video_id`, QA-3 long-media cancel/resume, QA-4 no-caption dual path + archive guard, QA-5 concurrency lock, hygiene/security commands and the portable clean-room smoke. **Verification:** `py_compile` OK; **704/704** backend tests; `npm test` **8/8**; `npm run typecheck` + `npm run build` PASS; PyInstaller (`YTTranscript.spec`) PASS; `scripts/package_portable.py` PASS. **Portable artifact:** `dist/YTTranscript-v1.8.0-Portable-win64.zip` — **77,150,741 bytes** (73.58 MiB), 287 entries, `testzip()` clean, SHA-256 `676bcf14377690ad758d8da6afb2f97c05da7497d11ecb0b4dc67d1e4fd8df64`; audit found ZERO forbidden files/dirs (`ffmpeg.exe`, `ffprobe.exe`, `config.json`, `prompts.json`, `secrets.dat`, `watchlist.json`, `archive.txt`, `error.log`, `docs/`, `tests/`, `data/audio_tmp/`, `data/stt_checkpoints/`, `data/webview/`, non-empty `Output/`, stray `.pyc`); `audio_engine`, `stt_engine` and `meeting_intake` are present in the frozen archive. **Clean-room frozen smoke** from the extracted ZIP outside the repo (fresh `data/`): exit `0`, `mode:"real"`, `ready:true`, `version:"1.8.0"`, `presets:7`, `configKeys:41`, `errors:[]`, `data/webview/` beside the `.exe`, no `error.log`. **Released:** commit, `--no-ff` merge to `main`, annotated tag `v1.8.0`, pushed to `origin`, GitHub Release published with the portable ZIP. **Resume here: v1.8.0 is released and pushed** (`main` == `origin/main`, tag `v1.8.0`). Next: **Phase B** (local whisper.cpp + NIM gRPC, issue #6) and **Phase C** (WASAPI live recorder, issue #7). Do not move the `v1.8.0`/`v1.7.0`/`v1.6.0`/`v1.5.1`/`v1.5.0` tags.

**2026-12-12 — v1.8.0 Stage 3 DONE on `feat/v1.8.0-audio-meeting-suite`** (from Stage 2 commit `a8e41b9`; baseline 613/613; **672/672** after). **YouTube no-caption fallback + meeting/local media intake + `meeting_mom` preset (issue #4).** New `src/meeting_intake.py`: validates the 10 media extensions (empty/oversize guards), cleans titles, routes `Output/_Meetings/<YYYY-MM-DD_SafeTitle>/` and `Output/_LocalMedia/<SafeTitle>/` (each event folder is `Transcript/` + `Summary/` + `assets/`), prepares audio through the ffmpeg sidecar (voice extract + 25-min/18-MB chunking) or lets a ≤18 MB native `.mp3`/`.m4a`/`.wav` pass through when ffmpeg is missing (anything else fails with **Settings → Engine**), and renders an STT transcript with a YAML/metadata header (Title, Date, Mode, Participants, STT provider/model, Duration, source file). **YouTube fallback:** `ytdlp_engine.download_audio_only` (`-f bestaudio/best`, anti-429 flags + cookies preserved); `orchestration.transcribe_video_fallback` tries Gemini direct `fileData.fileUri` first for public videos (skipped when cookies are configured), logs one warn and transparently falls back to audio-only download → voice extract/chunk → `stt_engine.transcribe_chunks`; a missing STT key skips with one actionable **Settings → Transcription** message; transcripts land in `Output/<Channel>/Transcript/`, append `data/archive.txt`, flow into the existing auto-summarize and warn-only Obsidian/Notion export; completed runs delete `data/audio_tmp/<job>`, partial 429 runs keep it plus `data/stt_checkpoints/` for resume. **Preset/context:** `meeting_mom` (`Minutes of Meeting (MoM)`, tag `MoM`) with Executive Summary, Key Takeaways, Key Decisions, a strict `| Task | PIC / Owner | Deadline | Status/Notes |` action-items table and Open Questions & Risks; `BUILTIN_PROMPTS_VERSION = 8`; `prompt_manager.normalize_participants`/`participant_context` cap at 12 names and instruct the LLM to map `[Speaker N]` only when the dialogue supports it (never invent); `summarize_file(participants=…)` also reads the transcript frontmatter so a later Studio re-summary keeps the context. **Media summaries** use `Summary/<SafeTitle>_<preset>.md`; `library_index` treats `_Meetings`/`_LocalMedia` children as document groups and attaches those summaries by title prefix, `exporters.discover_transcripts` walks the deeper event layout, and Studio/HTML/PDF/Obsidian/Notion are tested with empty `video_id`/`source_url`. **Bridge/UI:** `pick_media_file()` via the native PyWebView `OPEN_DIALOG`, `start_media_job(payload)` under the `"media"` single-job lock with live stage events, new **Meetings & Media** view (mode switch, file card, title/participants/preset/auto-summarize, STT+ffmpeg pre-flight with Settings links, Transcribe & Summarize / Transcribe Only), Rail nav, five-stage media stepper in Live Pipeline, `auto_transcribe_no_caption` in Settings → Transcription, full mock parity (`?demo=meetings`, `?demo=meetingdoc`). Security/quality: STT adapter errors are exact-value scrubbed at the boundary (non-prefixed Deepgram/Speechmatics/AssemblyAI keys), Deepgram `nova-3` + `id_en` sends repeated `language_hint=id&language_hint=en`. Verification: `py_compile` OK; **672/672** tests (59 new); `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real", ready:true, version:"1.7.0", presets:7, configKeys:41, errors:[]`, no `error.log`; Dark + Light visual audit (1280×820 headless Edge + live browser) of Meetings & Media, the Rail nav and a `_Meetings` MoM in Document Studio, plus the media stepper and the new Settings toggle. No version bump, tag or push. **Resume here: Stage 4 — Windows QA, packaging audit and the v1.8.0 portable release** (issue #5) once approved.

**2026-12-12 — v1.8.0 Stage 2 DONE on `feat/v1.8.0-audio-meeting-suite`** (from Stage 1 commit `1507101`; baseline 571/571). **Cloud STT engine + DPAPI STT vault + 429 checkpoints.** Config: 8 non-secret STT keys (`stt_provider`, `stt_model`, `stt_language`, `stt_diarize`, `stt_speechmatics_region`, `stt_chunk_minutes` 5–45, `stt_reuse_gemini_ai_key`, `stt_delete_temp_audio`) — schema stays v2, 30 → 38 keys (safe payload 40); stray `stt_*_api_key` fields are stripped on load/save. New `src/stt_engine.py`: four pure-REST adapters (Gemini `gemini-3.8-flash` → `gemini-2.5-flash`, inline ≤10 MB + Files API multipart/poll/guaranteed DELETE + direct YouTube `fileData.fileUri`; Speechmatics `enhanced`/`eu1|us1|au1` submit/poll/json-v2; Deepgram `nova-3` with `multi` for id_en and same-speaker utterance merging; AssemblyAI `universal-2` upload/submit/poll with speaker labels + language detection), uniform `TranscriptSegment`/`SttResult` output with `[MM:SS] **[Speaker N]**: text` markdown and cumulative chunk offsets; `Retry-After` + exponential backoff on 429/5xx/network, 3 s inter-chunk throttle, atomic per-chunk checkpoints at `data/stt_checkpoints/` with partial-result preservation, resume-skip and completion cleanup; cheap `test_stt_connection` probes for all four providers. Security: keys live only in the DPAPI vault under `stt:<provider>`; `get_bootstrap()` exposes `stt_key_statuses` (`configured | missing | locked_other_pc | reusing_ai_profile`, 4-char hint, `reused_from_ai`); Gemini can reuse an existing configured AI profile key; sentinel tests prove no key reaches `config.json`, bootstrap, events or scrubbed errors. Bridge: `set_stt_api_key`, `clear_stt_api_key`, `test_stt_connection`; STT config persists through `save_settings`. UI: Settings → Transcription STT panel (provider/language/model/region/chunk/diarization/reuse/delete + write-only key control + Test Connection) with full mock parity (`?demo=stt`). Verification: `py_compile` OK; **613/613** backend tests (571 + 42 new in `tests/test_stt_engine.py`); `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real", ready:true, version:"1.7.0", configKeys:40, errors:[]`, no `error.log`, no `data/stt_checkpoints/` created by bootstrap; Dark + Light visual audit at 1280×820. No meeting intake or no-caption pipeline wiring (Stage 3); no version bump, tag or push. **Resume here: Stage 3 — YouTube no-caption fallback, meeting/local media intake, and the `meeting_mom` preset** per [`V1_8_IMPLEMENTATION_PLAN.md`](V1_8_IMPLEMENTATION_PLAN.md) (issue #4).

**2026-12-12 — v1.8.0 Stage 1 DONE on `feat/v1.8.0-audio-meeting-suite`** (cut from clean `main` @ `04c74d5`, v1.7.0; baseline 531/531). Audio & Meeting Engine Phase A is under way: **ADR 0011** ([`adr/0011-v18-audio-stt-meeting-engine.md`](adr/0011-v18-audio-stt-meeting-engine.md)) records the finalized benchmark-driven decisions — the "no ffmpeg" rule relaxes to an **on-demand portable sidecar** (`bin/ffmpeg.exe` installed from Settings → Engine, never bundled in the ~77 MB ZIP; gitignored and ZIP-audited), the Phase A pure-REST STT lineup (Gemini `gemini-3.8-flash` → `gemini-2.5-flash`, Speechmatics `enhanced`/`eu1`, Deepgram `nova-3`, AssemblyAI `universal-2`) with the rejected CLI candidates (Mistral 402, Cloudflare Whisper hallucination loop, Gladia `SSLEOFError`, ElevenLabs quota, NVIDIA NIM Riva gRPC → Phase B), separate STT settings with write-only DPAPI keys, voice-only mono 16 kHz preprocessing (~14 MB/hr) + 25-min/18-MB chunking + 429 backoff + disk checkpoints, and the super-app output convention (`Output/_Meetings/<YYYY-MM-DD_Title>/`, `Output/_LocalMedia/<Title>/`, `meeting_mom` preset). **GitHub:** milestone *v1.8.0 — Audio & Meeting Engine (Phase A)* + Phase B/C milestones, labels `v1.8.0`/`stt`/`audio`/`meeting`/`phase-a`/`phase-b`/`phase-c`/`security`, issues #2–#7, project *YTTranscript Super App Roadmap* (#3) with Stage 1 moved to **In Progress**. **Stage 1 implementation:** new `src/audio_engine.py` — portable-first `bin/ffmpeg.exe` resolution with system-PATH fallback (`source: bundled_sidecar | system_path | missing`, parsed version), `get_ffmpeg_status()`, `install_ffmpeg_sidecar()` (official BtbN primary + gyan.dev essentials mirror, HTTP/429/size limits, `testzip`, ZipSlip guard for absolute/`..`/drive/NUL/symlink entries, extract only `bin/ffmpeg.exe`, PE magic check, temp + `os.replace`, staging cleanup), `ffmpeg -i` stderr duration parsing (no `ffprobe.exe`), `extract_voice_audio()` (mono 16 kHz, 32 kbps, ~14 MB/hr), `split_audio_chunks()` (25-min/18-MB limits, stream-copy → re-encode fallback, cumulative measured offsets, stale-chunk cleanup), `create_audio_workdir()`/`cleanup_audio_workdir()` (temp-root guard). Bridge: `ffmpeg_status` in `get_bootstrap()`, `get_ffmpeg_status()`, `install_ffmpeg()` on a worker under the `"update"` engine lock with `audio-engine` log/job events. Settings → Engine: **Audio Engine (ffmpeg)** card (`Installed`/`System PATH`/`Not Installed`, version/path, Download/Reinstall with spinner + live progress). `.gitignore` + `package_portable.py` forbid/audit `bin/ffmpeg.exe`, `bin/ffprobe.exe`, `data/audio_tmp/`, `data/stt_checkpoints/`. Verification: `py_compile` OK; **571/571** backend tests (531 + 40 new in `tests/test_audio_engine.py`); `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real", ready:true, version:"1.7.0", configKeys:32, errors:[]`, no `error.log`; real BtbN install produced `ffmpeg N-129876-gaf226e2171-20261211`, and a 150 s MP4 → 600,561 B voice MP3 → 3 chunks at `0.0 / 59.98 / 119.99` s (sum 150.0) → cleanup. Visual audit (`?demo=engine`, Dark + Light) verified the card and surfaced/fixed a pre-existing Settings TDZ crash (`profiles` referenced before declaration). No Cloud STT, meeting UI, config-schema change, version bump, tag or push. **Resume here: Stage 2 — Cloud STT engine (Gemini/Speechmatics/Deepgram/AssemblyAI) + DPAPI STT vault + 429 checkpoint resilience** per [`V1_8_IMPLEMENTATION_PLAN.md`](V1_8_IMPLEMENTATION_PLAN.md) (issue #3).

**2026-12-11 — v1.7.0 released: Workflow Suite (ADR 0010)** (branch `feat/v1.7.0-workflow-suite` from clean `main` @ `9be7551`, v1.6.0; manual Windows QA approved before release). **Stage 1 — In-App Update Checker:** GitHub Releases check (`check_for_app_update`, `(5, 10)` timeout, strict semver + repo release-URL allowlist, never raises/logs/downloads; yt-dlp updater byte-identical), config `app_update_check_on_startup`/`app_update_dismissed_version`, bridge `check_app_update`/`dismiss_app_update`, Settings → Engine card + dismissible pill + Rail pill. **Stage 2 — Obsidian & Notion Export:** `src/obsidian_exporter.py` (YAML frontmatter + asset copy into `<vault>/<subfolder>/assets/`) and `src/notion_exporter.py` (Notion REST via `requests` only, markdown → blocks with 2000-char/100-block limits, `test_notion_connection`); 6 config keys (schema v2: 24 → 30, safe payload 32); Notion token strictly write-only in the DPAPI vault (`integration:notion`, status/hint only, never `config.json`, no Show/Hide); bridge exports synchronous under the `summary` lock; warn-only auto-export; Settings → Exports + Studio actions. **Stage 3 — Watched Channels & Playlists Sync:** `src/watchlist_manager.py` (atomic `data/watchlist.json`, gitignored + ZIP-excluded beside `secrets.dat`; CRUD, kind detection, `max_items` 1–100) + `ytdlp_engine.list_watch_source` (metadata-only `--flat-playlist`, configured cookies honored for private/unlisted sources, `parse_flat_playlist` for playlist+channel payloads); sync diffs against `data/archive.txt` + dismissed IDs, sequential under the `sync` lock, halts on HTTP 429; Watchlist view (selection capped at `max_batch_size` with counter, unselected stay listed) downloads through the existing `start_download_batch` pipeline; Rail unseen-count badge. Verification: `py_compile` OK; **531/531** backend tests (444 + 87 new across the three stages); `npm run typecheck` + `npm run build` PASS; packaging audit PASS (`secrets.dat`/`watchlist.json`/`config.json`/`prompts.json`/`archive.txt`/`error.log` excluded); clean-room frozen smoke exit `0` with `version:"1.7.0"`, `configKeys:32`, `errors:[]`, portable `data/webview/`, no `error.log`; portable ZIP **77,058,977 B**, SHA-256 `8877c0124e17e655920f05d672e34ffc52cda595ca644fc1985f352bc57f69f3`. **Resume here: v1.7.0 is released on `main`** (merge `3eb5f7e`, annotated tag `v1.7.0` on the merge commit; push pending explicit approval). The next milestone comes from the deferred backlog in [`../ROADMAP.md`](../ROADMAP.md); write an ADR before implementing it. Do not move the `v1.7.0`/`v1.6.0`/`v1.5.1`/`v1.5.0` tags.

**2026-12-11 — v1.7.0 Stage 3 DONE on `feat/v1.7.0-workflow-suite`: v1.7.0 implementation complete (pending manual QA & release).** Watched Channels & YouTube Playlists Sync (Feature #2, ADR 0010 §3; strict TDD red → green). **Stage 3 = Watchlist Sync:** new `src/watchlist_manager.py` (atomic `data/watchlist.json` store, schema v1; CRUD with kind detection + `max_items` clamp 1–100 default 25; corrupt file → empty store, load never creates the file; `dismissed_video_ids` + cached `new_videos` per item); `src/ytdlp_engine.py` gains `list_watch_source` (metadata-only `--flat-playlist --dump-single-json --playlist-end N` through `base_args`, so configured cookies work for private/unlisted sources like Watch Later), `parse_flat_playlist` (playlist + channel payloads) and `detect_container_kind`; sync diffs discovered IDs against `data/archive.txt` + dismissed IDs, runs sequentially under the `sync` job lock, halts the whole sweep on HTTP 429; bridge `list_watchlist`/`add_watch_item`/`update_watch_item`/`delete_watch_item`/`dismiss_watch_videos`/`sync_watchlist(item_id?)` plus `watchlist`/`watchlist_new_count` in `get_bootstrap()` and `watchlist_updated` events; frontend **Watchlist** view (add form, kind badges, enable toggles, Check/Check All/Remove, New Videos panel with `Selected: X / 10 max per batch` counter, Mark as Seen, Download & Summarize Selected reusing `start_download_batch` with the configured auto-summarize settings) + Rail nav item with unseen-count badge; full mock parity (`?demo=watchlist`). Packaging: `watchlist.json` joins `.gitignore` + `FORBIDDEN_FILES`/`audit_zip` next to `secrets.dat`. Verification: `py_compile` OK; **531/531** backend tests (502 + 29 new in `tests/test_watchlist_manager.py`); `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real", ready:true, version:"1.6.0", configKeys:32, errors:[]`, exit 0, no `error.log`, no `data/watchlist.json` created by bootstrap. No new Python dependencies, no version bump/tag/push. **Resume here: Manual Windows QA for v1.7.0, then version bump & release** (see `docs/HANDOFF.md` checkpoint for the QA checklist and `docs/V1_7_IMPLEMENTATION_PLAN.md` Release section).

**2026-12-11 — v1.7.0 Stage 2 DONE on `feat/v1.7.0-workflow-suite`**: Obsidian Vault Export & Notion Export (Feature #4, ADR 0010 §2; strict TDD red → green). **Stage 2 = Obsidian & Notion Export:** 6 non-secret config keys (`obsidian_vault_dir`/`obsidian_subfolder`/`obsidian_auto_export`/`notion_parent_id`/`notion_parent_type`/`notion_auto_export`; schema v2, 24 → 30 keys, safe bootstrap payload 32 with `notion_token_status`/`notion_token_hint`); new `src/obsidian_exporter.py` (YAML frontmatter title/channel/video_id/source_url/preset/exported_at/tags, asset copy into `<vault>/<subfolder>/assets/` with link rewriting, atomic writes, structured `ObsidianExportResult`); new `src/notion_exporter.py` (Notion REST `2022-06-28` via `requests`, `(5, 15)` timeout + transient retry mirroring `ai_providers.py`, markdown → blocks incl. bold/italic/code/link inline, lists/quotes/dividers/fenced code with `mermaid` → `plain text`, 2000-char rich-text splits, 100-block create/PATCH batching, database title-property discovery, `test_notion_connection` verifying token + parent); Notion token strictly write-only in the DPAPI vault under `integration:notion` (never `config.json`, never returned to the frontend, no Show/Hide; `save_config`/`save_settings` strip stray token fields; `TOKEN_RE` scrubs `ntn_`/`secret_`; active token joins `UiBridge._scrub` + `orchestration.scrub`); bridge `pick_obsidian_vault_dir`/`export_summary_to_obsidian`/`set_notion_token`/`clear_notion_token`/`test_notion_connection`/`export_summary_to_notion` (exports synchronous under the single-job lock, returning the vault path / Notion page URL); warn-only auto-export via `orchestration.auto_export_after_summary` (download + manual summary paths); Settings → **Exports** section + Studio Export to Obsidian/Notion actions with Notion page link; full mock parity. Verification: `py_compile` OK; **502/502** backend tests (471 + 31 new in `tests/test_obsidian_exporter.py`/`tests/test_notion_exporter.py`); `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real", ready:true, version:"1.6.0", configKeys:32, errors:[]`, exit 0, no `error.log`. No new Python dependencies, no version bump/tag/push. **Resume here: Stage 3 — Watched Channels & YouTube Playlists Sync** (see `docs/V1_7_IMPLEMENTATION_PLAN.md` Stage 3 entry points and `docs/HANDOFF.md` checkpoint block).

**2026-12-11 — v1.7.0 Stage 1 DONE on `feat/v1.7.0-workflow-suite`** (cut from clean `main` @ `9be7551`, v1.6.0; baseline 444/444). ADR 0010 + `docs/V1_7_IMPLEMENTATION_PLAN.md` written first, then strict TDD (red: 27 new tests failing → green). **Stage 1 = In-App Update Checker (Feature #5):** `src/updater.py` gained a purely additive app-check section (`check_for_app_update`, `parse_semver`, `is_github_release_url`, `AppUpdateResult`; `(5, 10)` timeout, never raises, never writes `error.log`; yt-dlp path byte-identical — regression-tested); config keys `app_update_check_on_startup=true` / `app_update_dismissed_version=""` (22 → 24 keys, schema v2); bridge `check_app_update(force)` + `dismiss_app_update(version)` and a hardened `open_external_url` (GitHub-only allowlist enforced on the validated release URL per ADR 0010 §1, generic link contract preserved); Settings → Engine App Updates card, dismissible bottom-centre pill in `App.tsx`, and a "vX available" pill in `Rail.tsx`; full mock parity (`force` demos `update_available`). Verification: `py_compile` OK; **471/471** backend tests (444 + 27 new in `tests/test_app_update_checker.py`); `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real", ready:true, version:"1.6.0", configKeys:24, errors:[]`, exit 0, no `error.log`. No version bump, tag or push. **Resume here: Stage 2 — Obsidian & Notion Export** (see `docs/V1_7_IMPLEMENTATION_PLAN.md` Stage 2 entry points and `docs/HANDOFF.md` checkpoint block).

**2026-12-11 — v1.6.0 released: Multi-Provider AI Profiles + DPAPI Vault** (branch `feat/multi-provider-secure-vault` from clean `main` @ `2a9945f`; ADR 0009 first, then strict TDD per phase; manual Windows QA passed before release). **Phase 1:** `src/secret_vault.py` (DPAPI via `ctypes`, hint outside ciphertext, injectable test cipher) + `secret_safety` scrubber upgrade (OpenRouter/Anthropic/Gemini/Groq/xAI prefixes, extra-secrets collection) + `secrets.dat` gitignore/packaging exclusion + `tests/test_secret_vault.py`. **Phase 2:** config schema v2 in `src/config_manager.py` (`ai_profiles`, `ai_active_profile_id`, `ai_active_model`, `ai_saved_models`, `ai_recent_models`, `config_schema_version`; legacy v1 auto-migration into the vault with plaintext stripped from `config.json` on first load; `save_config` strips stray keys) + `tests/test_config_v2_migration.py`. **Phase 3:** `src/ai_providers.py` native protocols for `openai_compatible`/`anthropic`/`gemini` (Gemini key header-only, never `?key=`); `summarizer.py` routes `_chat_completion` (kept as the test-patched choke point), `test_connection`, `fetch_models`, `plan_diagrams`, Mermaid repair and `summarize_file` through a once-per-job `ResolvedProviderConfig` snapshot + `tests/test_ai_providers.py`. **Phase 4:** write-only `UiBridge` (safe config with `api_key_status`/`api_key_hint`, `upsert/delete_ai_profile`, `set/clear_profile_api_key`, `set_active_ai_selection`, `toggle_saved_model`, `remove_recent_model`; payload-based test/fetch resolving saved keys in Python; recent-model recording on summary/test success) + updated `test_stage_v12_bridge.py` assertion + `tests/test_ai_profiles_bridge.py`, frontend type/bridge/mock parity. **Phase 5:** Settings AI tab rebuilt (profile list/editor, quick templates, Replace/Clear-only key control, Fetch/Pin models, Saved & Recent list) and reusable `AiModelSwitcher` in NewBatch + ManualSummarize. **Phase 6:** ARCHITECTURE/README/ROADMAP updated; **no version bump, tag or release checksum**. Verification: **444/444** backend tests, `npm run typecheck` + `npm run build` PASS, packaging audit PASS (`secrets.dat` excluded), clean-room frozen smoke exit `0` with `version:"1.6.0"`, `configKeys:22`, `errors:[]`; portable ZIP **76,994,119 B**, SHA-256 `039b94153deb76a594ea025bf624c0d5e7ff4702980e9b03dafbf87c71520a78`. **Resume here: v1.6.0 is released on `main`** (annotated tag `v1.6.0` on the merge commit). The next milestone comes from the deferred backlog in [`../ROADMAP.md`](../ROADMAP.md); write an ADR before implementing it. Do not move the `v1.6.0`/`v1.5.1`/`v1.5.0` tags.

**Previous:** 2026-12-05 - **v1.4.0 released on `main`** (merge `9ce31ef`, annotated tag `v1.4.0`, version-bump commit tagged). The **18-skill offline editorial diagram suite** is complete across six families (Flow, Hierarchy & Radial, Structural & Cyclic, Interaction & Lifecycle, Relational Schema, Quantitative Axis & Matrix), rendered as deterministic pure-Python vector SVG with no Node/Deno/browser/network dependency. **PDF export is MuPDF vector-native** - 0 raster images, selectable text, the heading and diagram share one atomic table row, and font subsetting keeps a multi-diagram summary around 100-115 KB. **Studio/PDF parity** means existing saved `.md` flowcharts upgrade to editorial vector on load and export, falling back to Mermaid only when a block cannot be parsed or its type is unsupported (`gantt`/`gitGraph`/`journey`/`pie`/`classDiagram`). Verification: `py_compile` OK, **348/348** unit tests, `npm run typecheck` + `npm run build` PASS, real WebView2 smoke `mode:"real", ready:true, version:"1.4.0", errors:[]`. Local feature branches `feat/editorial-diagram-suite-p1/p2/p3` were merged (`--no-ff`) and deleted. **Resume here: v1.4.0 is merged, tagged and pushed (`main` == `origin/main`); start v1.5.0 on a new branch from `main` following [`../ROADMAP.md`](../ROADMAP.md) and the session handoff in [`HANDOFF.md`](HANDOFF.md).**

**Previous:** 2026-12-05 - **Phase 3 completes the Editorial Diagram Suite on local branch `feat/editorial-diagram-suite-p3`** (cut from `feat/editorial-diagram-suite-p2` @ `41dd626`; no push, merge or tag). **18/18 skills are live.** Family 4 (`sequence`, `state_machine`), Family 5 (`er_schema`) and Family 6 (`xy_chart`, `line_chart`, `quadrant`) now render offline editorial vector SVG alongside Families 1–3. New modules: `src/diagram_family_interaction.py` (participants/lifelines/messages/notes/loop-alt frames, lifecycle states with start/end pseudo-states and offset bidirectional connectors), `src/diagram_family_schema.py` (entity cards with PK/FK/UK tags, explicit crow's-foot glyphs, `+N more` cap), `src/diagram_family_quant.py` (shared `xychart-beta` parser with 1-2-5 ticks, peak-accented bars, 1–4 series trend lines, squarified quadrant with collision-nudged labels). The dispatcher now infers `line_chart` vs `xy_chart` from a bare `xychart-beta`, and `gantt`/`gitGraph`/`journey`/`pie`/`classDiagram` still fall back cleanly. Verification: `py_compile` OK, **348/348** unit tests (309 + 39 new), `npm run typecheck` + `npm run build` PASS, real WebView2 smoke `mode:"real", ready:true, presets:6, errors:[]`; a 6-skill Exhaustive-style summary exports as **5 pages / 112,512 B / 0 raster images / 0 network calls**, and the 18-skill gallery renders vector in Light and Dark. **Resume here: manual visual check of the full multi-diagram PDF and the Document Studio preview, then merge to `main` on approval.**

**Previous:** 2026-12-05 - **Phase 2 of the Editorial Diagram Suite is complete on local branch `feat/editorial-diagram-suite-p2`** (cut from `feat/editorial-diagram-suite-p1` @ `617dda7`; no push, merge or tag). **12/18 skills are live**: the six Family-1 styles plus Family 2 (`tree`, `concept_map`, `fishbone`, `treemap`) and Family 3 (`layer_stack`, `flywheel`). New modules: `src/editorial_svg.py` (shared tokens, measurer, arrowheads, rounded ortho paths, label pills, header), `src/diagram_family_flow.py` (zone-packed `architecture`/`dp_integration`, lane-constrained `swimlane`, 2-row serpentine `process`), `src/diagram_family_hierarchy.py`, `src/diagram_family_structural.py`. Family-1 polish: grouped zones are packed with a 24px gutter and **can never overlap**, swimlanes lock nodes into lane bands with a 132px actor column, a 7-stage strip wraps to 2 rows at <=820px, and PDF export now infers editorial diagrams (`infer=True`) so old `.md` files upgrade to vector exactly like the Studio. Verification: `py_compile` OK, **309/309** unit tests (276 + 33 new), `npm run typecheck` + `npm run build` PASS, real WebView2 smoke `mode:"real", ready:true, presets:6, errors:[]`; a 7-skill Exhaustive-style summary exports as **5 pages / ~108 KB / 0 raster images / 0 network calls**. **Resume here: manual visual check of the multi-diagram PDF and the Document Studio preview, then merge/tag on approval.**

**Previous:** 2026-12-05 - **Phase 1 of the Editorial Diagram Suite is complete on local branch `feat/editorial-diagram-suite-p1`** (cut from `main` @ `e23a3d3`; no push, merge or tag). Prose summaries (`exhaustive`, `study`) now get a transcript-aware visual planner, selective per-skill prompt injection, and standard-Mermaid output that Document Studio and the PDF render as offline editorial **vector** SVGs. New modules: `src/diagram_skills.py` (18-skill registry), `src/mermaid_to_flowchart.py` (pure-Python Mermaid parser), `src/diagram_dispatcher.py` (detect → parse → render seam shared by the bridge and the PDF). PDF diagrams are placed **inline in their own section** as 0-raster-image vector art via a reserved single-cell table slot + `page.show_pdf_page(..., keep_proportion=True)` post-pass; a 3-diagram Exhaustive-style summary is ~89 KB, 2 pages, 0 images, and never calls `fetch_mermaid_png`. Verification: `py_compile` OK, **276/276** unit tests (230 existing + 46 new), `npm run typecheck` + `npm run build` PASS, real WebView2 smoke `mode:"real", ready:true, presets:6, errors:[]`. **Resume here: manual visual check of a real Exhaustive Analyst PDF and the Document Studio preview, then merge/tag on approval.**

**Previous:** 2026-12-04 - **v1.3.2 prepared on local branch `feat/v1.3.2-ring-and-version`** (cut from `main` @ `45bb087`; no push, merge or tag yet). The patch makes the working orbit ring high-visibility neon green with a verified 32% spinning arc, fixes the per-job stage -> stepper mapping so the ring follows the step that is actually working (summary jobs previously lit `Export PDF` while summarizing and lost the ring during PDF export), and shows the live `v1.3.2` app version beside "YT Studio" from the bootstrap payload. v1.3.1 remains the released version on `main` (merge `17e45d5`, annotated tag `v1.3.1`); `v1.3.0`/`v1.2.1`/`v1.2`/`v1.1` stay immutable. Verification: `py_compile` OK, **230/230** unit tests, `npm run typecheck` + `npm run build` PASS, headless Edge ring measurements in Light/Dark/paused/done/reduced-motion, stage contract check clean. **Resume here: manual visual check of the running ring + version badge, then merge/tag/push v1.3.2 on approval.**

> Note: the stage table and the sections below are archival history (v1.0 three-format plan, AI-summary stages, pure-Python PDF pivot, hotfix, release closure). They are preserved verbatim — do not rewrite them. Current behaviour is **PRD v1.1**: one rich `.md` per video with a `## Verbatim Transcript` section, AI summaries with optional pure-Python PDF, and atomic full-width Mermaid diagram cards. See `IMPLEMENTATION_DECISIONS.md` for refinements.

---

## Stage status

| Stage | Name | Status | Date | Verification |
|---|---|---|---|---|
| D | Documentation batch | **done** | 2026-11-30 | 9 files created, 2 updated, links checked |
| 0 | Setup + design spec | **done** | 2026-11-30 | `customtkinter` import OK; yt-dlp SHA-256 match; `GATE: PASS` |
| 1 | `config_manager.py` | **done** | 2026-11-30 | `py_compile` OK; import OK; 12-case round-trip script PASS |
| 2 | `ytdlp_engine.py` | **done** | 2026-11-30 | `py_compile` OK; import OK; mock test suite PASS (URL parsing, capping, track selection, flags, 429) |
| 3 | `caption_parser.py` | **done** | 2026-11-30 | `py_compile` OK; import OK; unit suite PASS (json3, VTT, cleanup, chapters, paragraphs) |
| 4 | `exporters.py` | **done** | 2026-11-30 | `py_compile` OK; import OK; unit suite PASS (sanitize, YAML, .srt, .md/.txt, thumbnail, write_all) |
| 5 | `updater.py` | **done** | 2026-11-30 | `py_compile` OK; import OK; mocked suite PASS (versions, SHA-256, cleanup, 403/429) |
| 6 | `gui.py` | **done** | 2026-11-30 | `py_compile` OK; import OK; headless smoke PASS (tokens/fonts, after-routing, locks, mocked worker, cancel, close) |
| 7 | `main.py` | **done** | 2026-11-30 | `py_compile` OK; import OK; launch smoke PASS (fonts registered, exact fallback palette, crash guard, exit 0) |
| 8 | Package (`dist/YTTranscript/`) | **done** | 2026-11-30 | build OK; exclusions PASS; 1043 files / 74.7 MiB; zip 45.9 MiB; frozen exe launched |
| 9 | Final verification | **done** | 2026-11-30 | live pipeline PASS; file audit PASS; visual review PASS; release audit PASS |
| A | v1.1 foundation (`0657261`) | **done** | 2026-11-30 | `py_compile` + imports OK; 13/13 Stage A tests PASS; layout, config schema, 5 presets |
| B | v1.1 AI engine (`summarizer.py`) | **done** | 2026-11-30 | `py_compile` + imports OK; 22/22 tests PASS (13 Stage A + 9 mocked Stage B) |
| C | v1.1 PDF & Mermaid (`pdf_exporter.py`) | **done** | 2026-11-30 | `py_compile` + imports OK; 35/35 tests PASS; live Edge PDF 94,427 B with rendered Mermaid |
| D | v1.1 UI & pipeline (`gui.py`, `orchestration.py`) | **done** | 2026-11-30 | `py_compile` + imports OK; 48/48 tests PASS; 6 screenshots at 1100x720 / 960x640, zero clipping |
| E | Package & release prep | **done** | 2026-11-30 | 48/48 tests PASS; v1.1 bundle + ZIP built; hygiene audit clean; isolated frozen launch + Mermaid PDF PASS |
| F | `feat/model-dropdown` | **done** | 2026-11-30 | 61/61 tests PASS; editable model combobox + Fetch Models; geometry PASS at 1100x720 / 960x640 |
| G | Edge PDF hardening `9db1f5e` + `65e7461` | **done** | 2026-11-30 | 72/72 tests PASS; isolated profiles, headless fallback, single-warning dedup; live `%PDF-` smoke PASS |
| H | Pure-Python PDF pivot (Stage 1 docs) | **done** | 2026-11-30 | docs-only audit + locked decisions; TDD breakdown below; zero source/test edits |
| P2–P4 | Pivot runtime, packaging & release (`219d4be`, `f54d537`) | **done** | 2026-11-30 | PyMuPDF/PNG Mermaid runtime; Edge JS and heavy extras dropped; ZIP 73,161,106 B |
| P5–P6 | Titles/layout & margins/repair (`f42b7c2`, `9aa4b4d`) | **done** | 2026-11-30 | 82/82 tests PASS; margins, sanitizer, page guards |
| P7 | High-DPI theme, LLM repair, preset refresh (`22bd183`) | **done** | 2026-12-01 | 87/87 tests PASS; `BUILTIN_PROMPTS_VERSION = 2` |
| P8 | Bold/plain titles, quotes, compact pagination (`ca9f879`) | **done** | 2026-12-01 | 91/91 tests PASS; ZIP 73,171,581 B |
| P9 | Atomic cards, heading guard, math/LaTeX (`ccb31ee`) | **done** | 2026-12-01 | 94/94 tests PASS; ZIP 73,175,536 B |
| M1 | Stage 9 merge to `main` (`56b91c6`) + tag move | **done** | 2026-12-01 | 94/94 on `main`; no remote/push |
| M2 | Full-width card / tall TD hotfix (`9b05dfb`) | **done** | 2026-12-02 | 97/97 tests PASS; tall card bbox 589.2 pt; ZIP 73,177,722 B |
| M3 | v1.1 release closure (`c4116cd`) + tag `v1.1` | **done** | 2026-12-02 | `testzip()` clean; SHA-256 `c8cf84dc…bb3`; docs + CHANGELOG committed |
| V1 | v1.2 branch cut + `V1_2_UI_INVENTORY.md` (`d6370c4`) | **done** | 2026-12-02 | branch `feat/v1.2-ui-studio` from tag `v1.1`; inventory committed |
| V2 | Documentation alignment across all 15 docs | **done** | 2026-12-02 | docs-only commits on `feat/v1.2-ui-studio`; no code/artifact changes |
| V2-1 | Stage 1 — `library_index.py`, `ui_bridge.py`, `web_app.py` | **done** | 2026-12-02 | 104/104 tests PASS (97 v1.1 + 7 new); WebView2 smoke exit 0, portable `data/webview/`, no `error.log` |
| V2-2 | Stage 2 — Warm Editorial React Studio (`frontend/`) | **done** | 2026-12-02 | `tsc --noEmit` + Vite build PASS; dist 5.21 MiB / 62 files; headless Edge audit Dark/Light at 1280×800 & 1024×700; 104/104 Python tests PASS |
| V2-3 | Stage 3 — Live bridge integration + loopback serving | **done** | 2026-12-02 | Contract/async PDF/links/roots/dialog/launcher tests: **111/111 PASS**; live `--smoke 3.5` probe `mode=real, ready=true, errors=[]`; no `error.log` |
| V2-4 | Stage 4 — Main cutover, PyInstaller packaging & frozen smoke | **done** | 2026-12-02 | **118/118 PASS**; v1.2 ZIP 76,671,215 B (SHA-256 `498f21bb…`); clean-room `--smoke 4.5` exit 0 with `mode=real, ready=true, version=1.2.0, ytdlp=2026.11.23, presets=5, configKeys=16, errors=[]`; no `error.log`; v1.1 ZIP untouched |
| V2-5 | Release closure — Open Result Folder, final package, merge & tag `v1.2` | **done** | 2026-12-02 | **122/122 PASS**; `result_dir`/`result_path` events + validated `open_result_folder`; ZIP **76,674,754 B** (SHA-256 `63a951f1…e1dc`); clean-room smoke exit 0, `errors=[]`, portable `data/webview/`, no `error.log`; merged `--no-ff` to `main`; annotated tag `v1.2`; v1.1 ZIP byte-identical |
| V2-6 | Post-v1.2 housekeeping — remove Tk UI, roadmap, AGENTS | **done** | 2026-12-02 | `src/gui.py` + Tk-only tests removed; `customtkinter` dropped from `requirements.txt`; **103/103 PASS**; live `--smoke 3.0` `mode=real, ready=true, errors=[]`; pre-push audit clean |
| V2-7 | Auto-dub / multi-audio caption fix (`fix/auto-dub-captions`) | **done** | 2026-12-03 | **121/121 PASS** (103 + 18 new); live `H2nWsau3ItE` selects only `en-orig` (392 cues → 36 paragraphs, 37,427 B MD); no `error.log`; no archive/Output writes |
| V2-8 | Two-rule summary output language (`fix/auto-dub-captions`, 2nd commit) | **done** | 2026-12-03 | **132/132 PASS** (121 + 11 new); `npm run typecheck` PASS; CJK retry verified for English and Indonesian; prompt version 3 -> 4; ADR 0006 added |
| V2-9 | Release closure — merge PR #1, package & tag `v1.2.1` | **done** | 2026-12-04 | **132/132 PASS**; `py_compile` + `npm run typecheck` PASS; PR #1 merged as merge commit `cf02837` (two parents, not squashed); ZIP **76,682,605 B** (SHA-256 `ff2c53cb…1856`), 287 entries, `testzip()` clean; clean-room `--smoke 4.5` exit 0 with `version=1.2.1, errors=[]`, portable `data/webview/`, no `error.log`; annotated tag `v1.2.1`; v1.2/v1.1 ZIPs byte-identical |
| V3-M1 | v1.3 M1 — editorial flowchart schema + layout/SVG engine (`flowchart_spec.py`, `flowchart_render.py`) | **done** | 2026-12-04 | **179/179 PASS** (132 baseline + 24 spec + 23 geometry); `py_compile` OK; ADR 0007; light/dark `pymupdf.Story` PDF probe OK; local commit on `feat/editorial-flowchart-engine`, no push/tag/version bump |
| V3-M2 | v1.3 M2 - flowchart preset, payload codec, validation/retry + CJK guard (`prompt_manager.py`, `summarizer.py`, `flowchart_spec.py`, `config_manager.py`) | **done** | 2026-12-04 | **198/198 PASS** (179 + 19 M2); `py_compile` OK; `flowchart` preset + `yt-flowchart-json` fence; map phase stays plain text; one retry on bad JSON or CJK drift; local commit on `feat/editorial-flowchart-engine`, no push/tag/version bump |
| V3-M3 | v1.3 M3 - vector PDF export + SVG/HTML bridge endpoints + Studio flowchart viewer (`pdf_exporter.py`, `ui_bridge.py`, `exporters.py`, `frontend/`) | **done** | 2026-12-04 | **215/215 PASS** (198 + 17 M3); `py_compile` + `npm run typecheck` + `npm run build` PASS; tall TD 1 page / 202,438 B, wide LR 1 page / 201,995 B, two diagrams 2 pages / 208,089 B (vector, 0 images); M1 probe bloat root cause documented; local commit on `feat/editorial-flowchart-engine`, no push/tag/version bump |
| V3-M3.5 | v1.3 M3.5 - LR readability, A4 landscape pages, Fit/100% zoom + Obsidian sidecar SVGs/hybrid Markdown (`flowchart_render.py`, `pdf_exporter.py`, `prompt_manager.py`, `flowchart_spec.py`, `exporters.py`, `summarizer.py`, `ui_bridge.py`, `frontend/`) | **done** | 2026-12-04 | **221/221 PASS** (215 + 6 M3.5); `py_compile` + `npm run typecheck` + `npm run build` PASS; compact LR 972x536 -> **A4 landscape 842x595**, TD stays 595x842, 2-page hybrid PDF 204,751 B; hybrid `.md` + `[Diagram 1/2].svg` auto-saved in light theme; 100% zoom verified in dev (scrollWidth 880 > 674); local commit on `feat/editorial-flowchart-engine`, no push/tag/version bump |
| V3-M3.6 | v1.3 M3.6 - single-file Mermaid + collapsed JSON hybrid, deterministic `diagram_to_mermaid`, no auto SVG sidecars, tightened auto-orient (`flowchart_spec.py`, `flowchart_render.py`, `summarizer.py`, `pdf_exporter.py`, `frontend/`) | **done** | 2026-12-04 | **230/230 PASS** (226 + 4 M3.6 hardening); `py_compile` + `npm run typecheck` + `npm run build` PASS; preview markers + `<details>` JSON, no SVGs on summarize; PDF/HTML still direct vector (2-page hybrid PDF 204,751 B, portrait+landscape, 0 images); compact 4-node LR 944x240 stays LR; reserved Mermaid ids (`end`, `subgraph`, `class`, `style`) and collisions are sanitized across nodes/edges/focal; fixture refreshed, sidecars removed; local commit on `feat/editorial-flowchart-engine`, no push/tag/version bump |
| V3-REL | v1.3.0 release prep - version bump, CHANGELOG/README, docs, clean verification (`ui_bridge.py`, `frontend/package*.json`, `mockBridge.ts`, `scripts/package_portable.py`, docs, tests) | **done** | 2026-12-04 | Version **1.3.0** in bridge/frontend/mock/packager; `py_compile` OK; **230/230 PASS**; `npm run typecheck` + `npm run build` PASS; real smoke `mode=real, ready=true, presets=6, errors=[]`; `Output/Smoke Test/`, `smoke.json`, `.codegraph/` untracked; local commit only, no merge/push/tag |
| V3-1 | v1.3.1 patch - animated working orbit ring on active pipeline steps (`WorkingOrbitRing.tsx`, `LivePipeline.tsx`, `index.css`) and version bump `1.3.0` -> `1.3.1` | **done** | 2026-12-04 | `py_compile` OK; **230/230 PASS**; `npm run typecheck` + `npm run build` PASS; headless Edge Light/Dark/reduced-motion ring checks; merged as `17e45d5`, annotated tag `v1.3.1` pushed to `origin` |
| V3-2 | v1.3.2 patch - neon-green orbit ring with per-job stage mapping, live version badge beside "YT Studio", version bump `1.3.1` -> `1.3.2` (`WorkingOrbitRing.tsx`, `LivePipeline.tsx`, `index.css`, `Rail.tsx`, version files, tests, docs) | **done** (shipped in v1.4.0) | 2026-12-04 | `py_compile` OK; **230/230 PASS**; `npm run typecheck` + `npm run build` PASS; stage contract check `download`+`summary` complete; headless Edge light/dark: 32% arc, 2.5px round, neon `#00d936`/`#39ff14` with glow, centre delta `0`, no clipping, ring `opacity 0` when paused/done, `1s` rotation sampled; badge `v1.3.2` from bootstrap. Local branch only - no push/merge/tag, awaiting manual visual check |
| V3-P1 | v1.4 Phase 1 - 18-skill registry, multi-diagram visual planner, pure-Python Mermaid parser/dispatcher, 6 Family-1 editorial style variants, inline vector PDF diagrams, shared Studio card (`diagram_skills.py`, `mermaid_to_flowchart.py`, `diagram_dispatcher.py`, `flowchart_render.py`, `pdf_exporter.py`, `summarizer.py`, `prompt_manager.py`, `ui_bridge.py`, `orchestration.py`, `frontend/`, `tests/test_diagram_suite_p1.py`) | **done (local)** | 2026-12-05 | `py_compile` OK; **276/276 PASS** (230 + 46 new); `npm run typecheck` + `npm run build` PASS; real WebView2 smoke `mode:"real", ready:true, presets:6, errors:[]`; Exhaustive-style 3-diagram PDF = 2 pages / ~89 KB / **0 raster images** / 0 network calls, prose preserved around every inline diagram |
| V3-P2 | v1.4 Phase 2 - shared primitives, Family-1 layout polish, Families 2-3 (12/18 live), Studio/PDF `infer=True` parity (`editorial_svg.py`, `diagram_family_flow.py`, `diagram_family_hierarchy.py`, `diagram_family_structural.py`, `flowchart_render.py`, `diagram_skills.py`, `diagram_dispatcher.py`, `pdf_exporter.py`, `tests/test_diagram_suite_p2.py`) | **done (local)** | 2026-12-05 | `py_compile` OK; **309/309 PASS** (276 + 33 new); `npm run typecheck` + `npm run build` PASS; real WebView2 smoke `mode:"real", ready:true, errors:[]`; 7-skill PDF = **5 pages / 107,666 B / 0 raster images / 0 `fetch_mermaid_png` calls**; zone rects provably disjoint; swimlane nodes provably inside their lane bands; 7-stage strip wraps to 2 rows at 756px |
| V3-P3 | v1.4 Phase 3 - Families 4-6 (`sequence`, `state_machine`, `er_schema`, `xy_chart`, `line_chart`, `quadrant`), 18/18 registry, xychart inference (`diagram_family_interaction.py`, `diagram_family_schema.py`, `diagram_family_quant.py`, `diagram_skills.py`, `diagram_dispatcher.py`, `tests/test_diagram_suite_p3.py`) | **done (local)** | 2026-12-05 | `py_compile` OK; **348/348 PASS** (309 + 39 new); `npm run typecheck` + `npm run build` PASS; real WebView2 smoke `mode:"real", ready:true, errors:[]`; 6-skill PDF = **5 pages / 112,512 B / 0 raster images / 0 `fetch_mermaid_png` calls**; 18-skill gallery renders vector in Light+Dark and converts through MuPDF with 0 images |
| V3-REL14 | v1.4.0 release - merge `feat/editorial-diagram-suite-p3` (`--no-ff`, merge commit `9ce31ef`), version bump `1.3.2` -> `1.4.0`, CHANGELOG/README/PROGRESS, annotated tag `v1.4.0` | **released (local)** | 2026-12-05 | `py_compile` OK; **348/348 PASS**; `npm run typecheck` + `npm run build` PASS; real WebView2 smoke `mode:"real", ready:true, version:"1.4.0", errors:[]`; tag `v1.4.0` on the bump commit; feature branches p1-p3 deleted; pushed to `origin`; portable ZIP **76,929,795 B**, SHA-256 `4fa7b20e...d8d6c`; clean-room frozen smoke exit `0`, `version:"1.4.0"`, `errors:[]` |
| V5-P1 | v1.5 Phase 1 - `src/html_exporter.py` (self-contained editorial HTML reader), `UiBridge.export_markdown_to_html`, `ai_export_html` config + auto-export hooks, Studio Export HTML action, Settings toggle (`html_exporter.py`, `ui_bridge.py`, `config_manager.py`, `orchestration.py`, `summarizer` path, frontend, `tests/test_html_export.py`) | **done (local)** | 2026-12-07 | `py_compile` OK; **366/366 PASS** (348 + 18 new); `npm run typecheck` + `npm run build` PASS; real WebView2 smoke `mode:"real", ready:true, version:"1.4.0", configKeys:17, errors:[]`; 18 skills + legacy flowchart render into `.html` with 0 fallback and 0 external URLs |
| V5-P2 | v1.5 Phase 2 - batch editorial rendering, bundle writer, unified Export menu, Rail quick actions, FlowchartCard toolbar (`ui_bridge.py`, `exporters.py`, `MarkdownView.tsx`, `DocumentStudio.tsx`, `Rail.tsx`, `FlowchartCard.tsx`, `tests/test_diagram_suite_p4.py`) | **done (local)** | 2026-12-07 | **372/372 PASS** (7 new); `npm run typecheck` + `npm run build` PASS; 10-diagram document resolves in one batch call; Bundle writes consistent `.md`+`.html`+`.pdf` (0 raster PDF images) into one validated folder |
| V5-P3 | v1.5 Phase 3 - five diagram polish fixes: quadrant margin leaders, state-machine outer-gutter return edges, dark gridlines, compact sequences + wrapped grouped pipelines, ER verb wrapping (`diagram_family_quant.py`, `diagram_family_interaction.py`, `diagram_family_flow.py`, `diagram_family_schema.py`, `tests/test_diagram_polish_v15.py`) | **done (local)** | 2026-12-07 | **381/381 PASS** (8 new, Light + Dark); `npm run typecheck` PASS; cross-format check: Studio batch → HTML → PDF with 0 raster images |
| V5-FIX1 | Security fix on `fix/v1.5.1-html-sanitize` (from the Claude-BugHunter review): HTML reader escapes all raw LLM HTML, drops remote images and defuses dangerous link schemes; `open_path`/`reveal_in_explorer` enforce the shell output-root allowlist (`html_exporter.py`, `ui_bridge.py`, `web_app.py`, `tests/test_html_export.py`, `tests/test_stage_v12_integration.py`) | **released in v1.5.1** | 2026-12-07 | TDD red→green; **388/388 PASS** (4 new); `npm run typecheck` PASS; hostile payloads (`<img onerror>`, `<svg onload>`, `javascript:` href, external image beacon) render inert |
| V5-REL151 | v1.5.1 security patch release - version bump `1.5.0` -> `1.5.1` in all version-bearing files, CHANGELOG/README/PROGRESS, portable ZIP + clean-room smoke | **released** | 2026-12-07 | `py_compile` OK; **388/388 PASS**; `npm run typecheck` + `npm run build` PASS; portable ZIP **76,954,335 B**, SHA-256 `f034f639...9774`; clean-room frozen smoke exit `0`, `version:"1.5.1"`, `configKeys:17`, `errors:[]` |
| V5-REL15 | v1.5.0 release - golden-corpus parity (`tests/test_release_parity.py`), version bump `1.4.0` -> `1.5.0` in all 7 version-bearing files, CHANGELOG/README/PROGRESS/ARCHITECTURE/AGENTS/ROADMAP, merge `--no-ff` (`24d6e08`), annotated tag `v1.5.0` | **released** | 2026-12-07 | `py_compile` OK; **384/384 PASS**; `npm run typecheck` + `npm run build` PASS; real WebView2 smoke `mode:"real", ready:true, version:"1.5.0", configKeys:17, errors:[]`; portable ZIP **76,953,778 B**, SHA-256 `1a55a188...3191`; clean-room frozen smoke exit `0`, `version:"1.5.0"`, `errors:[]`, portable `data/webview/`, no `error.log` |

| V6 | Multi-provider AI profiles + DPAPI vault on `feat/multi-provider-secure-vault` (ADR 0009; schema v2, `ai_providers.py` protocols incl. NVIDIA NIM, blank default models, Quick Switcher) | **done** | 2026-12-11 | TDD per phase; manual Windows QA passed; **444/444 PASS** |
| V6-REL160 | v1.6.0 release - version bump `1.5.1` -> `1.6.0` in all version-bearing files, CHANGELOG/README/PROGRESS/ARCHITECTURE, portable ZIP + clean-room smoke | **released** | 2026-12-11 | `py_compile` OK; **444/444 PASS**; `npm run typecheck` + `npm run build` PASS; portable ZIP **76,994,119 B**, SHA-256 `039b9415...0a78`; clean-room frozen smoke exit `0`, `version:"1.6.0"`, `configKeys:22`, `errors:[]` |
| V7-S1 | v1.7.0 Stage 1 - ADR 0010 + implementation plan + In-App Update Checker (GitHub Releases, no auto-install; yt-dlp updater untouched) on `feat/v1.7.0-workflow-suite` | **done** | 2026-12-11 | TDD red → green; **471/471 PASS** (444 + 27 new); `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real", ready:true, version:"1.6.0", configKeys:24, errors:[]`, no `error.log`; no version bump/tag/push |
| V7-S2 | v1.7.0 Stage 2 - Obsidian vault + Notion export (DPAPI write-only `integration:notion` token; YAML frontmatter + asset copy; markdown → Notion blocks with 2000-char/100-block limits; auto-export warn-only) on `feat/v1.7.0-workflow-suite` | **done** | 2026-12-11 | TDD red → green; **502/502 PASS** (471 + 31 new); `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real", ready:true, version:"1.6.0", configKeys:32, errors:[]`, no `error.log`; no version bump/tag/push |
| V7-S3 | v1.7.0 Stage 3 - Watched channels/playlists sync (`data/watchlist.json` store; metadata-only `--flat-playlist` with cookies passthrough; archive+dismissed diff; 429 halt; batch-cap selection counter) on `feat/v1.7.0-workflow-suite` | **done** | 2026-12-11 | TDD red → green; **531/531 PASS** (502 + 29 new); `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real", ready:true, version:"1.6.0", configKeys:32, errors:[]`, no `error.log`; `watchlist.json`+`secrets.dat` excluded from git/ZIP; no version bump/tag/push |
| V7-REL170 | v1.7.0 release - version bump `1.6.0` -> `1.7.0` in all version-bearing files, CHANGELOG/README/ROADMAP/PROGRESS/ARCHITECTURE/HANDOFF/plan, portable ZIP + clean-room smoke, merge `--no-ff`, annotated tag `v1.7.0` | **released** | 2026-12-11 | `py_compile` OK; **531/531 PASS**; `npm run typecheck` + `npm run build` PASS; portable ZIP **77,058,977 B**, SHA-256 `8877c012...57f69f3`; clean-room frozen smoke exit `0`, `version:"1.7.0"`, `configKeys:32`, `errors:[]`, no `error.log`; manual Windows QA approved |
| V8-S1 | v1.8.0 Stage 1 - ADR 0011 + V1_8 plan + on-demand ffmpeg sidecar (BtbN/gyan.dev, ZipSlip guard, atomic `bin/ffmpeg.exe`), `ffmpeg -i` duration parsing, voice-only mono 16 kHz/32 kbps, 25-min/18-MB chunking with exact offsets, bridge status/install under the engine lock, Settings Audio Engine card, git/ZIP exclusions | **done** | 2026-12-12 | TDD red → green; **571/571 PASS** (531 + 40 new); `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real", ready:true, version:"1.7.0", configKeys:32, errors:[]`, no `error.log`; real BtbN install + 150 s audio E2E (3 chunks, offsets sum 150.0); no version bump/tag/push |
| V8-S2 | v1.8.0 Stage 2 - cloud STT engine (Gemini/Speechmatics/Deepgram/AssemblyAI, pure REST), 8 non-secret STT config keys (38 schema / 40 safe payload), write-only DPAPI `stt:<provider>` keys + Gemini AI-key reuse, `Retry-After`/5xx backoff, atomic per-chunk checkpoints with resume/cleanup, `set_stt_api_key`/`clear_stt_api_key`/`test_stt_connection`, Settings → Transcription STT panel + `?demo=stt` | **done** | 2026-12-12 | TDD red → green; **613/613 PASS** (571 + 42 new); typecheck/build PASS; real smoke `mode:"real", ready:true, version:"1.7.0", configKeys:40, errors:[]`, no `error.log`, no checkpoint dir at bootstrap; Dark + Light STT audit; no version bump/tag/push |
| V8-S3 | v1.8.0 Stage 3 - YouTube no-caption fallback + meeting/local-media intake + `meeting_mom` preset + Meetings & Media view | **done** | 2026-12-12 | TDD red → green; **672/672 PASS** (613 + 59 new); typecheck/build PASS; real smoke `mode:"real", ready:true, version:"1.7.0", presets:7, configKeys:41, errors:[]`, no `error.log`; Dark + Light visual audit; no version bump/tag/push |
| V8-S4 | v1.8.0 Stage 4 - Live QA fixes (picker cancel/filter, STT chunk cancel/MAX_PATH/archive guard, STT readiness sync + staged key, AI Provider snap-back), manual QA checklist, version bump `1.7.0` → `1.8.0`, PyInstaller + portable ZIP audit, clean-room frozen smoke | **done** | 2026-12-12 | `py_compile` OK; **704/704 PASS**; `npm test` 8/8; typecheck/build PASS; PyInstaller + package PASS; ZIP **77,150,741 B**, SHA-256 `676bcf14...4fd8df64`, 287 entries, zero forbidden files/dirs, modules bundled; clean-room smoke exit 0, `version:"1.8.0"`, `presets:7`, `configKeys:41`, `errors:[]`, no `error.log` |
| V8-REL180 | v1.8.0 release - commit release chain, `--no-ff` merge to `main`, annotated tag `v1.8.0`, push, GitHub Release + Issue #5 + milestone/project close | **released** | 2026-12-12 | Released on `main`; tag `v1.8.0`; GitHub Release with portable ZIP; clean-room smoke PASS |
| V8.1-RC | v1.8.1 patch - sequential AI Provider UX, unified model binding, staged-key auto-save, dark elevation, CI release guard; version bump `1.8.0` → `1.8.1`, PyInstaller + portable ZIP audit, clean-room smoke | **released** | 2026-12-12 | **706/706** backend + **16/16** frontend; typecheck/build PASS; PyInstaller + package PASS; ZIP **77,153,028 B**, SHA-256 `7f010cdc...c699a900`; zero ffmpeg/user state; clean-room smoke PASS; commit `997bfa3`, merge `eafdd46`, tag/release `v1.8.1`; Issue #8 closed/Done |

| V8.2-B1 | Phase B Slice B1 - ADR 0012, `src/whisper_local.py` (pinned `b5907` sidecar + GGML model manager, keyless pipeline), Settings local panel + Meetings readiness, state-sync audit; Slice B2 (NIM Riva gRPC) **Deferred** | **released** | 2026-12-12 | **752/752** backend + **29/29** frontend; typecheck/build PASS; PyInstaller + package PASS; ZIP **77,200,410 B**, SHA-256 `d139cc38...25c51`; zero Whisper/user payload; live isolated `%TEMP%` E2E PASS; merge `acbaadf`, tag `v1.8.2` |

| V9.0-C | Phase C Live Meeting Audio Recorder - ADR 0013, `src/audio_recorder.py` + `src/meeting_recorder_pipeline.py`, bridge/RecorderController, Live Recorder UI + persistent REC pill, crash recovery + dual-track STT | **prepared** | 2026-12-13 | **849/849** backend + **52/52** frontend; typecheck/build PASS; PyInstaller + package PASS; ZIP **77,384,914 B**, SHA-256 `d96b228e8596076be408918fd9ee66e94ed6ef332062fdcccc4a8860faf32305`; positive `_portaudiowpatch` bundle; zero numpy/Whisper/user payload; clean-room exe ready for manual hardware QA; no merge/tag/push |

**Resume here:** **v1.9.0 is prepared on `feat/phase-c-live-recorder`** (HEAD `458fc8a` plus the uncommitted version-bump/docs/build working tree). Phase C (dual-track WASAPI live recorder, dual-track STT, Live Recorder UI) is complete at **849/849** backend + **52/52** frontend. Portable ZIP `dist/YTTranscript-v1.9.0-Portable-win64.zip` (**77,384,914 B**, SHA-256 `d96b228e8596076be408918fd9ee66e94ed6ef332062fdcccc4a8860faf32305`) is built/audited and extracted at `D:\WingAI\Cleanroom\YTTranscript\YTTranscript.exe` for manual hardware QA. **Next: manual clean-room hardware QA, then merge/tag only with explicit approval. Phase B Slice B2 (NVIDIA NIM Riva gRPC) remains Deferred (ADR 0012 §7).** v1.8.2 is the previous released version on `main` (tag `v1.8.2`, merge `acbaadf`). Do not move the `v1.8.2`/`v1.8.1`/`v1.8.0`/`v1.7.0`/`v1.6.0`/`v1.5.1`/`v1.5.0` tags.

**Previous resume note (Phase 3):** **Phase 3 completes the Editorial Diagram Suite on local branch `feat/editorial-diagram-suite-p3`** (cut from `feat/editorial-diagram-suite-p2` @ `41dd626`). **18/18 skills are implemented.** New: `src/diagram_family_interaction.py` (sequence + state machine), `src/diagram_family_schema.py` (ER schema with explicit crow's feet), `src/diagram_family_quant.py` (xychart bars/trends + quadrant). The dispatcher infers `line_chart` vs `xy_chart` for a bare `xychart-beta`; `gantt`/`gitGraph`/`journey`/`pie`/`classDiagram` still fall back to Mermaid. Verification: `py_compile` OK; **348/348 PASS**; `npm run typecheck` + `npm run build` PASS; real WebView2 smoke `mode:"real", ready:true, errors:[]`; 6-skill PDF 5 pages / 112,512 B / 0 raster images; 18-skill gallery vector in Light+Dark. **Next:** manual visual check of the full multi-diagram PDF and the Document Studio preview, then merge to `main` on approval. Do not move the `v1.3.1`/`v1.3.2` tags.

**Previous resume note (Phase 2):** **Phase 2 of the Editorial Diagram Suite is complete on local branch `feat/editorial-diagram-suite-p2`** (cut from `feat/editorial-diagram-suite-p1` @ `617dda7`). New: `src/editorial_svg.py` (shared primitives), `src/diagram_family_flow.py` (zone packing / swimlanes / serpentine strip), `src/diagram_family_hierarchy.py` (tree, concept_map, fishbone, treemap), `src/diagram_family_structural.py` (layer_stack, flywheel). Family 1 polish: non-overlapping group containers, lane-locked swimlanes, wrapped strips. PDF parity: `export_markdown_to_pdf(editorial_mermaid=True)` now uses `infer=True`, so unlabeled ```` ```mermaid ```` flowcharts render as vector (pass `editorial_mermaid=False` to pin the legacy PNG path). Verification: `py_compile` OK; **309/309 PASS**; `npm run typecheck` + `npm run build` PASS; real WebView2 smoke `mode:"real", ready:true, errors:[]`.

**Previous resume note (Phase 1):** **Phase 1 of the Editorial Diagram Suite is complete on local branch `feat/editorial-diagram-suite-p1`** (cut from `main` @ `e23a3d3`). New: `src/diagram_skills.py` (18 skills, Family 1 implemented), `src/mermaid_to_flowchart.py`, `src/diagram_dispatcher.py`, the transcript-aware visual planner + selective prompt injection in `src/summarizer.py` (opt-in `visual_planner=True`, `BUILTIN_PROMPTS_VERSION = 7`), Family-1 style variants in `src/flowchart_render.py`, inline-vector diagram slots in `src/pdf_exporter.py`, `UiBridge.render_mermaid_editorial`, and the shared `FlowchartCard` used by both Studio viewers. Verification: `py_compile` OK; **276/276 PASS**; `npm run typecheck` + `npm run build` PASS; real WebView2 smoke `mode:"real", ready:true, presets:6, errors:[]`.

**Previous resume note (v1.3.2):** **v1.3.2 is prepared on local branch `feat/v1.3.2-ring-and-version`** (cut from `main` @ `45bb087`, the `v1.3.1` release commit) and the app version is **1.3.2** in `src/ui_bridge.py`, `frontend/package.json` + `package-lock.json`, `frontend/src/lib/mockBridge.ts`, `scripts/package_portable.py`, and the bridge/packaging tests. The patch makes the working orbit ring high-visibility neon green, fixes the per-job stage -> stepper mapping (summary jobs used to light `Export PDF` while summarizing and lost the ring during PDF export), and renders `v1.3.2` beside "YT Studio" from `bootstrap.version`. Verification: `py_compile` OK; **230/230 PASS**; `npm run typecheck` + `npm run build` PASS; headless Edge light/dark/paused/done/reduced-motion ring measurements; stage contract check clean. **Next:** manual visual check of the running ring and the version badge, then bump docs/README for release, merge, tag and push when the user approves. Do not move the `v1.3.1` tag.

**Stage 0 kickoff notes:** three implementation details supplied by the user (private font registration in `main.py`, glob-based caption discovery in `ytdlp_engine.py`, and `--no-playlist` handling for `watch?v=` URLs) are recorded in [`IMPLEMENTATION_DECISIONS.md`](IMPLEMENTATION_DECISIONS.md) Round 6 and folded into the relevant stage contracts of [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md).

---

## How to resume after an interruption

1. Read this file top to bottom — especially the **Resume here** line and the first `pending` stage below.
2. Read [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) for that stage's scope and module contract.
3. Read [`IMPLEMENTATION_DECISIONS.md`](IMPLEMENTATION_DECISIONS.md) for the locked decisions; do not re-litigate them.
4. Inspect the filesystem and compare against the "Files" list of the first pending stage. Anything already present is done work — treat it as user work, do not overwrite blindly.
5. Continue from the first pending stage. Update this file at the end of the stage, and again if interrupted mid-stage.

---

## Release checklist (mandatory for every release)

A release is only finished when **all** of these have run locally, in order, on
the release commit:

1. `npm run build` in `frontend/` (so `frontend/dist` matches the release version).
2. `py -3.12 -m PyInstaller --noconfirm --clean YTTranscript.spec`.
3. `py -3.12 scripts/package_portable.py` (writes `dist/YTTranscript-v<version>-Portable-win64.zip`).
4. Clean-room frozen smoke from the extracted ZIP: `YTTranscript.exe --smoke 4.5 --smoke-out smoke.json`
   must report `mode:"real"`, `ready:true`, the release `version`, `errors:[]`, create a portable
   `data/webview/`, and leave no `error.log`; delete `smoke.json` afterwards.
5. Record the artifact filename, byte size and `Get-FileHash -Algorithm SHA256` value in
   `CHANGELOG.md` for that version, and note the prior artifacts were left untouched.
6. Commit and push `main`; move the release tag **only** if `YTTranscript.spec` had to change.

---

## Stage D — Documentation batch — **done**

- **Date:** 2026-11-30
- **Files created:**
  - `docs/README.md`
  - `docs/PROGRESS.md`
  - `docs/IMPLEMENTATION_PLAN.md`
  - `docs/IMPLEMENTATION_DECISIONS.md`
  - `docs/adr/0001-portable-storage-and-root-resolution.md`
  - `docs/adr/0002-external-swappable-ytdlp-binary.md`
  - `docs/adr/0003-anti-429-queue-policy.md`
  - `docs/adr/0004-original-language-only-captions.md`
  - `docs/adr/0005-taste-skill-as-design-spec.md`
- **Files updated:**
  - `docs/portable_windows_11_youtube_transcript_downloader_prd.md` — added a "Resolved decisions" header note; normative PRD text unchanged.
  - `AGENTS.md` — corrected the PRD filename reference; added a documentation section.
- **Verification:** all 9 new files written; both edits applied; index links resolve to real files.
- **Deviations from plan:** none.
- **Blockers:** none.
- **Next action:** Stage 0, after user confirmation.

---

## Stage 0 — Setup + design spec — **done**

- **Date:** 2026-11-30
- **Files created:**
  - `bin/yt-dlp.exe` — official Windows x64 binary, 23,627,865 bytes, version `2026.11.23`
  - `data/`, `data/temp/`, `Output/`, `.taste-skill/` directories
  - `assets/fonts/HostGrotesk-Variable.ttf` (81,784 bytes), `assets/fonts/JetBrainsMono-Variable.ttf` (187,208 bytes)
  - `.taste-skill/taste-skill/` — cloned taste-skill 2.5.1, dev-only, excluded from the package
  - `.taste-skill/history.json`, `.taste-skill/layout-history.json`
  - `.taste-skill/site/index.html`, `.taste-skill/site/app-window.png`, `.taste-skill/site/share.jpg`, `.taste-skill/site/assets/` (copied kit)
  - `.taste-skill/tokens.json`, `.taste-skill/waivers.json`
- **Files modified:** none in `src/` (no source code written yet)
- **Verification:**
  - `python -m pip install customtkinter` → `customtkinter 6.0.0` (with `darkdetect 0.8.0`); `import customtkinter` OK
  - yt-dlp SHA-256 expected `622ed48023cac1daa52a3bf3a6ac38f03514de214b5f0fa069389fd0f6d17e5c`, actual identical; `bin\yt-dlp.exe --version` → `2026.11.23`
  - Deals: palette `walnut-tan` (first), type `host` = Host Grotesk + JetBrains Mono (first), hero `triptych`, moment `letters-assemble`, buttons `solid`, radius `soft`, ground `sand`, close `close--type`
  - Gate: `GATE: PASS`; 1 waiver (`hero-lines`, stress-fill uses 47 chars while shipped h1 is 40 and fits); 9 non-blocking WARNs
- **Deviations from plan:** none in substance. The HTML mock uses UI panels and one generated window image instead of photographs, because this is a utility app with no client photography. `assets/fonts/` was created at repo root in Stage 0 rather than only at package time.
- **Blockers:** none. Note: `customtkinter 6.0.0` is installed (API should be checked against 5.x assumptions in Stage 6).
- **Next action:** Stage 1 — `config_manager.py`.

---

## Stage 1 — `config_manager.py` — **done**

- **Date:** 2026-11-30
- **Files created:** `src/config_manager.py`
- **Files modified:** `docs/PROGRESS.md`
- **Verification:**
  - `python -m py_compile src\config_manager.py` → exit 0
  - `import config_manager` → `app_root() = D:\WingAI\Projects\YT-Transcript`
  - Temporary-folder round-trip script: defaults on missing config; corrupt JSON restores defaults with a warning; inverted cooldowns clamped (`100/50 → 50/50`); `max_batch_size 99 → 10`; string booleans normalized; negative `paragraph_pause_sec → 0`; valid round-trip; archive append/dedupe/invalid-ID filtering; `error.log` line matches PRD §3.2 exactly; atomic UTF-8 write; temp cleanup; relative `output_dir` resolution. **PASS**
- **Deviations from plan:** none. `atomic_write_text()` is provided as a shared helper for later exporters. `cleanup_temp()` lives here so the engine and GUI can both call it.
- **Blockers:** none.
- **Next action:** Stage 2 — `ytdlp_engine.py`.

---

## Stage 2 — `ytdlp_engine.py` — **done**

- **Date:** 2026-11-30
- **Files created:** `src/ytdlp_engine.py`
- **Files modified:** `docs/PROGRESS.md`
- **Verification:**
  - `python -m py_compile src\config_manager.py src\ytdlp_engine.py` → exit 0
  - `import ytdlp_engine` → `BASE_FLAGS = ['--sleep-requests', '1.5', '--sleep-subtitles', '5']`
  - Mock test suite: URL parsing (watch with `&list=`, youtu.be, shorts, live, bare ID, comments, dedupe), container detection, playlist expansion/cap/archive filter, track selection (manual / `*-orig` / plain auto / no captions), single-flag exclusivity, glob discovery, cookies flags, and 429 circuit breaker. **PASS**
- **Deviations from plan:** none. Added `resolve_queue()` as the orchestration entry point for the GUI; `discard_temp()` delegates to `config_manager.cleanup_temp()`.
- **Blockers:** none. No live network call was made in Stage 2; all checks are mocked.
- **Next action:** Stage 3 — `caption_parser.py`.

---

## Stage 3 — `caption_parser.py` — **done**

- **Date:** 2026-11-30
- **Files created:** `src/caption_parser.py`
- **Files modified:** `docs/PROGRESS.md`
- **Verification:**
  - `python -m py_compile` on all three modules → exit 0
  - `import caption_parser` → OK
  - Unit suite: json3 window-setup skip / embedded newline / missing `dDurationMs` fallbacks (next `tStartMs`, then +2.0); rolling VTT tag stripping + HTML entity unescape + overlap dedup; non-speech cleanup enabled/disabled; chapters starting at 15s with a synthetic `Introduction` bucket and zero cue loss; paragraph breaks on pause > 1.5s and 550-char hard cap; clock/slug/jump helpers. **PASS**
- **Deviations from plan:** none. Added `parse_caption_file()` as the format dispatcher and `jump_url()` for exporters.
- **Blockers:** none. No live network or yt-dlp call was made.
- **Next action:** Stage 4 — `exporters.py`.

---

## Stage 4 — `exporters.py` — **done**

- **Date:** 2026-11-30
- **Files created:** `src/exporters.py`
- **Files modified:** `docs/PROGRESS.md`
- **Verification:**
  - `python -m py_compile` on all four modules → exit 0; `import exporters` → OK
  - Unit suite: forbidden-character/trailing-dot/reserved-name/empty/length sanitization; YAML escaping of quotes, backslashes, Unicode and newlines; `.srt` 2-digit hours + comma milliseconds + zero-duration clamp; `.md` frontmatter/TOC/thumbnail/description and no-chapter layout; `.txt` header and chapter stamps; RGBA/RGB → JPEG conversion and `[WARN]` on failure; `write_all` still writes all three files and archives when thumbnails fail. **PASS**
- **Deviations from plan:** none. `log_warning()` writes `[WARN]` to `data/error.log` so a failed thumbnail is not recorded as an error. Component cap is 80 chars (below the PRD's 100) to keep full Windows paths well under `MAX_PATH`.
- **Blockers:** none. No live network call was made; thumbnail HTTP was mocked.
- **Next action:** Stage 5 — `updater.py`.

---

## Stage 5 — `updater.py` — **done**

- **Date:** 2026-11-30
- **Files created:** `src/updater.py`
- **Files modified:** `docs/PROGRESS.md`
- **Verification:**
  - `python -m py_compile` on all five modules → exit 0; `import updater` → OK
  - Mocked suite: numeric version tuples including `.postN`; exact SHA2-256SUMS filename match (rejects `yt-dlp_x86.exe`, honors `*yt-dlp.exe` marker); SHA-256 valid match and tampered rejection; full update flow with valid hash; `PermissionError` on locked binary; download failure mid-stream; already-up-to-date no-op; GitHub 403/429 rate-limit message. `.new` file removed in every failure path. **PASS**
- **Deviations from plan:** none. Added `find_asset()`, `parse_checksums()` and `download_file()` as named helpers.
- **Blockers:** none. No live network call was made; GitHub API, checksum and binary responses were mocked.
- **Next action:** Stage 6 — `gui.py`.

---

## Stage 6 — `gui.py` — **done**

- **Date:** 2026-11-30
- **Files created:** `src/gui.py`
- **Files modified:** `docs/PROGRESS.md`
- **Verification:**
  - `python -m py_compile` on all six modules → exit 0; `import gui` → OK with CustomTkinter 6.0.0 (widget APIs verified by introspection: `CTkTabview.add/tab`, `CTkButton`, `CTkTextbox`, `CTkProgressBar`)
  - Headless smoke: token load (`#2b2216` / `#bda38b`), font resolution with fallbacks (`Segoe UI` / `Consolas` before registration), two tabs, geometry, `after()` callback delivery, maintenance lock, mocked two-video worker with 1s cooldown and completion callback, cancel short-circuit, clean close. **PASS**
- **Deviations from plan:** none functionally. **Important fix:** direct `after()` calls from a worker thread block in Tkinter's `_register`. Implemented a thread-safe `queue.Queue` that the main thread drains every 100ms and re-schedules each callback via `after(0, ...)`, so no worker ever calls Tk.
- **Blockers:** none. Fonts resolve to system fallbacks until Stage 7 registers the bundled TTFs; the real app will use Host Grotesk / JetBrains Mono.
- **Next action:** Stage 7 — `main.py`.

---

## Stage 7 — `main.py` — **done**

- **Date:** 2026-11-30
- **Files created:** `src/main.py`
- **Files modified:** `docs/PROGRESS.md`
- **Verification:**
  - `python -m py_compile` on all seven modules → exit 0; `import main` → OK with `FR_PRIVATE = 16`
  - DPI awareness call and private registration of both TTFs → OK
  - `tkinter.font.families()` after registration contains **both** `Host Grotesk` and `JetBrains Mono`; `App` resolves to those exact names (no fallbacks)
  - With `.taste-skill/tokens.json` temporarily absent, `gui.load_design_tokens()` and `App.colors` produce the exact walnut-tan palette (`#2b2216`, `#382d1e`, `#e4e2da`, `#a39a8b`, `#bda38b`, `#bda38b`); file restored afterwards
  - Crash guard: synthetic startup failure logged to `error.log` with traceback and shown in `messagebox.showerror`; `main()` returned 1
  - Real launch path with auto-close timer: `main()` returned 0
- **Deviations from plan:** none. Font registration happens before `App()` as required; `src/` is prepended to `sys.path` at module import for both dev and frozen runs.
- **Blockers:** none.
- **Next action:** Stage 8 — PyInstaller packaging.

---

## Stage 8 — Package `dist/YTTranscript/` — **done**

- **Date:** 2026-11-30
- **Commands used:**
  `pyinstaller --noconfirm --clean --onedir --windowed --name YTTranscript --collect-all customtkinter --paths src --exclude-module numpy src/main.py`
  `python scripts/package_portable.py`
- **Reproducible packaging script:** `scripts/package_portable.py` — copies `bin/yt-dlp.exe`, `assets/fonts/*.ttf` and root `README.md` into the portable folder, creates fresh `data/` and `Output/`, audits exclusions, zips with a top-level `YTTranscript/`, and verifies `YTTranscript/README.md` plus `testzip()`.
- **Files created:** `dist/YTTranscript/` (exe + `_internal/` + clean `bin/`, `data/`, `Output/`, `assets/fonts/`), `dist/YTTranscript-Portable-win64.zip`, `YTTranscript.spec`, `build/`
- **Verification:**
  - Top-level entries: `Output`, `README.md`, `YTTranscript.exe`, `_internal`, `assets`, `bin`, `data`
  - Exclusions audit: no `src`, `docs`, `.taste-skill`, `build` or `__pycache__` anywhere inside the portable folder
  - `data/` contains only `config.json` (218 bytes, defaults) and empty `archive.txt` (0 bytes); no `error.log`, no dev logs, no `data/temp/` in the final folder or zip
  - `bin/yt-dlp.exe` 23,627,865 bytes; both TTFs copied; `YTTranscript.exe` 4,831,217 bytes
  - 1044 files, 78,355,188 bytes (74.7 MiB); ZIP 48,171,141 bytes (45.9 MiB), 1115 entries, all under top-level `YTTranscript/`, including `YTTranscript/README.md`; `testzip()` clean
  - Frozen exe launch: still running after 6 seconds, then terminated cleanly
  - Cosmetic polish rebuild (2026-11-30): all secondary buttons restyled with walnut-tan `surface`/`muted` tokens from `.taste-skill/tokens.json`, Start Batch remains the sole accent primary; archived count now pluralizes correctly (`1 video`). Rebuilt with the same `--exclude-module numpy --clean` flags; frozen exe launch re-verified.
- **Deviations from plan:** added `--exclude-module numpy` (and `--clean`) because PyInstaller pulled NumPy in via an optional Pillow hook; NumPy is not imported by the app, and excluding it removed third-party license `src` folders that a strict name-based exclusion audit flagged. The runtime launch still succeeds.
- **Blockers:** none. The launch created `data/temp/` at runtime; it was removed so the delivered folder and zip stay fresh.
- **Next action:** Stage 9 — final verification.

---

## Stage 9 — Final verification — **done**

- **Date:** 2026-11-30
- **Verification 1 — isolated test copy:** the ZIP was extracted to `C:\Users\user\AppData\Local\Temp\opencode\stage9_test\YTTranscript`. `dist/YTTranscript/` was never used as the test workspace.
- **Verification 2 — live one-video pipeline:** real video `dQw4w9WgXcQ` (Rick Astley - Never Gonna Give You Up, manual English captions, no chapters).
  - Metadata → manual `en` track → `--write-subs` → json3 caption (8,325 bytes, 61 cues) → export.
  - `Output/Rick Astley/2009-10-25 - Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster).md` (3,906 B), `.txt` (2,628 B), `.srt` (4,400 B), `assets/dQw4w9WgXcQ.jpg` (87,279 B, 1280x720 RGB JPEG).
  - `.md`: complete frontmatter, relative `![Thumbnail](assets/dQw4w9WgXcQ.jpg)`, `## Transcript`, clickable `**[MM:SS](https://youtu.be/dQw4w9WgXcQ?t=N)**` links; no TOC because the video has no chapters.
  - `.srt`: strict `HH:MM:SS,mmm` timecodes; `.txt`: header + `[MM:SS]` paragraphs.
  - `data/archive.txt` recorded `dQw4w9WgXcQ`; a second `resolve_queue()` on the same URL returned `[]`; `data/temp/` was empty after the run.
- **Verification 3 — visual review:** frozen app screenshots at 1100x720 and 1440x900, both tabs, saved under `stage9_shots/`. Crisp DPI scaling; app log confirms `Host Grotesk / JetBrains Mono`; walnut-tan dark background with tan dominant Start Batch button; equal left/right margins; no clipped labels. The two cosmetic findings from the original review (default-blue secondary buttons and "1 videos" pluralization) were fixed and the package rebuilt afterward.
- **Verification 4 — release audit:** test process stopped and temp copy deleted; `dist/YTTranscript/data/` still holds only `config.json` + 0-byte `archive.txt`, `Output/` empty, no forbidden directories; ZIP SHA-256 `c901d7581ae556c07d26f30cfc6b4a06182d4e65f7d6f86bcb9d5e818fdd401e`, 48,171,409 bytes, `testzip()` clean, and `YTTranscript/README.md` confirmed inside with Python's `zipfile` (after the README addition and the "wrong exe" troubleshooting note). A user-reported `python312.dll` load error was traced to launching the intermediate `build/YTTranscript/YTTranscript.exe`; README and packaging notes now call this out explicitly.
- **Deviations from plan:** none blocking. The live pipeline was executed with the exact shipped module code redirected to the isolated extracted copy (the frozen GUI exe was launched separately for the visual review and for the Stage 8 launch check); this kept `dist/` pristine.
- **Blockers:** none.
- **Status:** **release ready.**

## Post-release change — Markdown-only exports — **done**

- **Date:** 2026-11-30
- **Files modified:** `src/exporters.py`, `src/gui.py`, `README.md`, `docs/IMPLEMENTATION_PLAN.md`, `docs/IMPLEMENTATION_DECISIONS.md`, PRD header note, `docs/PROGRESS.md`
- **Change:** removed `render_text`, `render_srt`, `srt_time`, the `LINE` constant and the `.txt`/`.srt` writes. `write_all()` now takes `metadata, grouped, config, video_id` and writes only `{date} - {title}.md` plus the optional thumbnail. `gui.py` updated to the new signature.
- **Verification:** `py_compile` + import OK; mocked `write_all` test produced exactly one `.md` plus the optional `.jpg`, archived the ID despite a thumbnail failure, and left no `.txt`/`.srt`. Live one-video re-run produced only `2009-10-25 - Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster).md` (3,906 B) and `dQw4w9WgXcQ.jpg` (87,279 B), with the same frontmatter/link structure, archive entry, second-pass skip, and empty temp folder. Package rebuilt with the standard PyInstaller command and `scripts/package_portable.py`; frozen exe launched; `data/` clean, `Output/` empty, no forbidden directories; ZIP SHA-256 `1eb1dac925da5f3dffb0f93ee7a1b3df091952ee7bad290e4e40ee3a43041b62`, 48,169,479 bytes, `YTTranscript/README.md` present and `testzip()` clean (before the Round 8 verbatim addition).
- **Blockers:** none.
- **Status:** **release ready (Markdown-only).**
- **Follow-up (Round 8):** the rich `.md` layout was kept unchanged and a `## Verbatim Transcript` section with raw `[MM:SS] text` cues was appended inside the same file; the package was rebuilt again after that change.
  - Verification: `py_compile` + import OK; unit check confirmed frontmatter/TOC/heading/link layout unchanged and 2/2 raw cues appended; live video re-run produced one `.md` (6,755 B) with all 61 cues in the verbatim section plus one `.jpg`. Final package rebuilt; frozen exe launched; clean data/Output/audits; ZIP SHA-256 `4909e764f6cba49f4b2cbfc757a03ef46a0cabb8f9e0612c6646d6d497b94f3f`, 48,169,522 bytes, `YTTranscript/README.md` present, `testzip()` clean.

---

## v1.1 — Stage A — Foundation — **done** (`0657261`)

- **Date:** 2026-11-30
- **Prep commit `ff1c984`:** `.gitignore` hardened (`data/prompts.json`, `error.log`), `docs/PRD_v1.1_AI_Summary.md` created, `AGENTS.md` v1.1 guardrails added.
- **Files created/modified:** `src/exporters.py` (segregated `Transcript/`, `Summary/`, shared `assets/`; `../assets/` thumbnail links; sanitized ≤240-char `[Tag]` paths; legacy + new transcript discovery), `src/config_manager.py` (8 AI defaults, normalization/clamps, legacy key migration, `PROMPTS_PATH`), `src/prompt_manager.py` (5 built-in presets, load/edit/save/reset, auto-created `data/prompts.json`), `tests/test_stage_a.py`.
- **Verification:** `py_compile` all `src/*.py` OK; imports OK; `unittest discover` **13/13 PASS**.
- **Notes:** legacy v1.0 `Output/<Channel>/*.md` transcripts are never moved or rewritten; `data/prompts.json` is gitignored with defaults in code.
- **Next:** Stage B.

---

## v1.1 — Stage B — AI Engine — **done** (this commit)

- **Date:** 2026-11-30
- **Files created:** `src/summarizer.py`, `tests/test_stage_b.py`.
- **Files modified:** `docs/PROGRESS.md`.
- **Scope:** `ParsedTranscript`, `SummaryResult`, `ConnectionTestResult`; generic OpenAI-compatible `requests` client with secret-safe errors; `test_connection()` probe; transcript `.md` reader for new/legacy/plain layouts; paragraph/timestamp-aware chunking with hard-slice fallback; single-pass and Map-Reduce with bounded hierarchical reduce (max 2 extra levels); strict same-language instruction in map and reduce prompts; cancellation checks before every API call and before writing; overwrite/skip before any HTTP call; atomic UTF-8 summary writer; `summarize_file()` and batch `summarize_paths()`.
- **Verification:** `py_compile` all `src/*.py` OK; imports OK; `unittest discover` **22/22 PASS** (13 Stage A + 9 Stage B); 100% mocked HTTP — no live network calls; sentinel API key never appears in returned messages or callback logs.
- **Edge cases handled:** YAML-quoted frontmatter, timestamped chunk boundaries, transient `429/500/502/503/504` retry with backoff and fast-fail `400/401/403/404`, empty API key for Ollama/LM Studio, already-complete `/chat/completions` URLs, missing thumbnails, event/callable/bool cancellation, legacy and new channel layouts in batch discovery.
- **Not touched:** `gui.py`, `pdf_exporter.py` (Stage C), `requirements.txt`, and all Stage A contracts.
- **Next (at the time):** Stage C — PDF & Mermaid Engine, after review.

---

## v1.1 — Stage C — PDF & Mermaid Engine — **done** (this commit)

- **Date:** 2026-11-30
- **Files created:** `src/pdf_exporter.py`, `tests/test_stage_c.py`, four Carlito OFL TTFs in `assets/fonts/`, pinned offline `assets/js/mermaid.min.js` (Mermaid 8.14.0 UMD/IIFE, classic `<script>` compatible), `requirements.txt` (adds pure-Python `markdown==3.11.4`, installed in the active environment).
- **Files modified:** `docs/PROGRESS.md`.
- **Scope:** `PdfExportResult`; resource resolution with `sys._MEIPASS` / `app_root()` fallback; Markdown → styled HTML via `markdown` (`fenced_code`, `tables`, `sane_lists`, `attr_list`); absolute `file:///` rewriting of existing relative thumbnails; six bundled `@font-face` declarations (Host Grotesk / Carlito × 4 / JetBrains Mono) with Segoe UI + Microsoft YaHei fallbacks and no Times New Roman; print CSS (`@page`, wrapping tables, break-avoid rules); Mermaid script + boot injected only for diagram blocks with per-diagram `try/catch` fallback to a styled code block; headless Edge export with isolated temp profile, `CREATE_NO_WINDOW`, timeout, `%PDF-` validation and atomic target replacement; `[WARN]` fallback that never modifies the `.md`.
- **Verification:** `py_compile` all `src/*.py` OK; imports OK; full `unittest discover` **35/35 PASS** (13 Stage A + 9 Stage B + 13 Stage C). Live Edge tests **ran** (msedge.exe found at the standard Windows 11 path): valid bilingual Markdown + table + `[MM:SS]` + thumbnail + flowchart produced a **94,427-byte** PDF; DOM dump confirmed `<div class="mermaid"><svg…>` and no surviving raw Mermaid code block; intentionally broken Mermaid still produced a **93,543-byte** PDF; no temporary profile directories remained.
- **Edge cases handled:** missing/broken thumbnails, no-diagram summaries, malformed Mermaid, missing Edge, non-zero exit, timeout, empty/invalid PDF output, unreadable Markdown, cross-drive atomic copy, frozen-bundle asset locations.
- **Not touched:** `gui.py`, `src/summarizer.py`, `src/exporters.py`, `src/config_manager.py`, `src/prompt_manager.py`, PyInstaller `.spec`/build scripts.
- **Next (at the time):** Stage D — UI & Pipeline Wiring, after review.

---

## v1.1 — Stage D — UI & Pipeline Wiring — **done** (this commit)

- **Date:** 2026-11-30
- **Files created:** `src/orchestration.py` (shared `JobController`, cooldown-window runner, secret-safe AI/PDF failure isolation, prompt/chunk helpers), `tests/test_stage_d.py`.
- **Files modified:** `src/gui.py`, `docs/PROGRESS.md`.
- **Scope:** one thread-safe job lock across Tab 1 downloads, Tab 3 summaries and Tab 2 updates with defensive rejection and `finally` release; every UI change routed through the existing `schedule()`/`after(0, ...)` queue; Tab 1 `Auto-Summarize` + preset selector running inside the remaining 45–75 s cooldown (no trailing cooldown for the last video); Tab 2 wrapped in `CTkScrollableFrame` with AI provider/export settings, masked API key + Show/Hide toggle, background Test Connection, clamped chunk limit, PDF checkbox; new Tab 3 with file/folder discovery, 5 presets, editable prompt with Save/Reset Default, unsaved-prompt pass-through, overwrite checkbox, progress/status/log and Stop; `minsize(960, 640)` and private font/palette language preserved.
- **Verification:** `py_compile` all `src/*.py` OK; imports OK; full `unittest discover` **48/48 PASS** (13 Stage A + 9 Stage B + 13 Stage C + 13 Stage D); zero live network calls in Stage D tests. Real Tk geometry test at **1100×720** and **960×640** across all 3 tabs: `minsize=(960,640)`, all key controls mapped with positive dimensions and no right/bottom clipping (Tab 2 checked against its scroll canvas), fixed CTkTabview row-weight drift so the tab strip stays at the top. Six PNG captures in gitignored `data/temp/stage_d_screenshots/` were visually reviewed: clean alignment, readable hierarchy, no clipped text/buttons.
- **Edge cases handled:** summary error or `[WARN]` PDF never aborts the download batch; cancellation across cooldown, chunks and window close; overlapping job starts rejected; API key scrubbed from logs/status; lock released on exceptions; stale `after()` callbacks cancelled on close.
- **Not touched:** PyInstaller `.spec`/build scripts, `README.md`, and Stage A–C modules (`exporters.py`, `config_manager.py`, `prompt_manager.py`, `summarizer.py`, `pdf_exporter.py`).
- **Next (at the time):** Stage E — Package & Merge, after review.

---

## v1.1 — Stage E — Packaging & Release Prep — **done** (this commit)

- **Date:** 2026-11-30
- **Files modified:** `requirements.txt`, `README.md`, `YTTranscript.spec` (now explicitly tracked via a `!YTTranscript.spec` exception in `.gitignore`), `scripts/package_portable.py`, `src/gui.py` and `src/updater.py` (v1.1 title / User-Agent only), `docs/PROGRESS.md`.
- **Requirements audit:** `customtkinter`, `Pillow`, `requests`, `markdown==3.11.4` cover every third-party import; `yt-dlp` remains the external swappable `bin/yt-dlp.exe`, not a pip dependency.
- **Build:** `pyinstaller --noconfirm --clean YTTranscript.spec` (spec bundles all 6 fonts, offline `mermaid.min.js`, and hiddenimports for `fenced_code`, `tables`, `sane_lists`, `attr_list`), then `python scripts/package_portable.py`.
- **Artifacts:** `dist/YTTranscript/` — 1,063 files / 90,587,863 bytes (86.4 MiB), exe 6,923,534 bytes; `dist/YTTranscript-v1.1-Portable-win64.zip` — 54,294,122 bytes (51.8 MiB), 1,140 entries, `testzip()` clean.
- **Hygiene audit:** all four `Carlito-*.ttf`, `HostGrotesk-Variable.ttf`, `JetBrainsMono-Variable.ttf` and `assets/js/mermaid.min.js` present (both at portable root and in `_internal/`); zero `config.json`, `prompts.json`, `error.log`, `archive.txt`, screenshots, `Output/` files, `tests/` or `.git/` entries. `data/` and `Output/` ship empty.
- **Isolated frozen verification (outside the repo, `%TEMP%\yttranscript_v11_smoke\`, deleted afterward):** frozen exe stayed running for 10 s with window title `YT Transcript Downloader (Portable) v1.1`, no `error.log`, auto-created `data/config.json` (all 8 v1.1 defaults) and `data/prompts.json` (5 preset IDs). Bundled-asset PDF smoke resolved fonts/Mermaid from `_internal/assets/`, exported a valid bilingual summary PDF with table, `[02:15]` and thumbnail (**74,950 bytes**, `%PDF-1.4`), and Edge DOM confirmed `<div class="mermaid"><svg…>` with no surviving raw code block.
- **Verification:** `py_compile` all `src/*.py` OK; full suite **48/48 PASS** (13 A + 9 B + 13 C + 13 D).
- **Status:** ready for final review. **Not merged to `main`, no tag created.**

---

## `feat/model-dropdown` — Fetch Models + editable model dropdown — **done**

- **Date:** 2026-11-30
- **Branch:** `feat/model-dropdown` from `main` (`v1.1`); change commit `8d64268`, approved for merge into `main` on 2026-11-30.
- **Files modified:** `src/summarizer.py` (`FetchModelsResult`, `_build_models_url`, `fetch_models`), `src/gui.py` (editable `CTkComboBox` for Model + `Fetch Models` button, background fetch with shared busy-state and secret-safe inline status), `docs/PROGRESS.md`.
- **Files created:** `tests/test_model_dropdown.py` (13 mocked/Tk tests).
- **Verification:** `py_compile` all `src/*.py` OK; full suite **61/61 PASS** (48 existing + 13 new). Geometry checks at **1100×720** and **960×640** confirm the Model combobox and Fetch Models button map with positive dimensions and no right-edge clipping inside the scrollable Tab 2; a visual capture of the scrolled AI settings row confirmed clean alignment.
- **Notes:** `_build_models_url()` handles OpenAI, OpenRouter, Gemini, Ollama, LM Studio, trailing slashes and stray `/chat/completions`; model IDs are normalized (`models/` prefix stripped), deduplicated and case-insensitively sorted; blank API keys omit `Authorization`; all errors are scrubbed before reaching the UI. Fetch is disabled during any active job or Test Connection, and preserves typed custom models on success.

---

## AI settings persistence UX — **done** (on `main`)

- **Files modified:** `src/gui.py`, `docs/PROGRESS.md`; **tests updated:** `tests/test_model_dropdown.py` (+2 persistence cases, +2 controls in geometry check).
- **Change:** added a visible **Save AI Settings** button in the AI Provider & Export card next to **Test Connection**, calling the same `_apply_settings()` / `save_config()` path as all other Tab 2 saves; wired the editable Model combobox `command` so dropdown selection persists immediately (with chunk-limit clamping) and shows a secret-safe `Saved AI settings` inline confirmation. Existing save behavior is unchanged.
- **Verification:** `py_compile` all `src/*.py` OK; full suite **63/63 PASS**; geometry checks at **1100×720** and **960×640** pass with zero clipping; visual capture of the scrolled AI card confirmed clean alignment.

---

## Close-button fix + AI persistence regression — **done** (on `main`)

- **Files modified:** `src/gui.py`, `docs/PROGRESS.md`; **tests updated:** `tests/test_model_dropdown.py` (+3 close/daemon tests).
- **Root cause:** cancelling *all* pending `after()` scripts broke CustomTkinter's `destroy()` (`can't delete Tcl command`), and `quit()` was never called. Fix: track only our own `after(0, ...)` IDs, cancel those defensively, then call `quit()` followed by `destroy()` unconditionally at the end of `on_close()`; every teardown step is wrapped in `try/except`. All five worker types (`BatchWorker`, `SummaryWorker`, update, Test Connection, Fetch Models) are `daemon=True`.
- **Verified:** the registered `WM_DELETE_WINDOW` handler destroys the window both idle and busy; full suite **66/66 PASS**; `py_compile` OK; 1100×720 / 960×640 geometry still clean. `Save AI Settings` + dropdown auto-save persist key/model with chunk clamping and no key leakage. Portable bundle rebuilt after the fix.

---

## Headless Edge PDF hardening — **done** (on `main`)

- **Files modified:** `src/pdf_exporter.py`, `src/gui.py`, `src/orchestration.py`, `docs/PROGRESS.md`; **tests updated:** `tests/test_stage_c.py` (+5 cases).
- **Investigation:** Edge can return `returncode=0` almost immediately without writing a PDF (startup boost / an already-open Edge hijacking the print), and the old code checked the output instantly and omitted `stderr` diagnostics. Two callers also re-logged the already `[WARN]`-prefixed PDF message, producing `[WARN] [WARN] ...` and `[WARN] [PDF] [WARN] ...`.
- **Fix:** brand-new isolated `--user-data-dir` per attempt, HTML temp filename preserves the source stem so `Path.resolve().as_uri()` encodes spaces/brackets, explicit modern flags (`--headless`, `--disable-gpu`, `--disable-extensions`, `--print-to-pdf-no-header`, ...), primary `--headless=new` with automatic fallback to `--headless`, short polling for the PDF file after process exit, and `returncode`/`stderr` diagnostics written to `data/error.log`. Callers now strip the prefix and emit exactly one warning line.
- **Verified:** `py_compile` OK; full suite **71/71 PASS**; live smoke with a background Edge window and the exact `... [Exhaustive].md` filename produced a 55,876-byte `%PDF-` file in ~0.94 s with zero warnings. Portable bundle rebuilt.
- **Follow-up commits:** `9db1f5e` folded in a per-attempt fresh profile; `65e7461` added `test_gui_pdf_failure_emits_one_clean_warning`. Final suite **72/72 PASS**; rebuilt ZIP 54,298,779 bytes.

---

## Pure-Python PDF pivot — Stage 1: audit + docs (docs-only commit)

- **Branch:** `feat/AI-Summary` from `main` (`65e7461`), zero unmerged commits, fast-forwarded cleanly.
- **Audit findings:** `ERROR_LOG_PATH = DATA_DIR / "error.log"` resolves from `app_root()` (frozen → `Path(sys.executable).resolve().parent`, dev → repo root), so it is already portable-root correct but currently lives under `data/`; `log_error()` calls `ensure_layout()` and appends with `"a"` (lazy file creation, but no scrubbing and no centralized WARN/ERROR API). Writers: `config_manager.log_error`, `exporters.log_warning`, `gui` (batch/startup/crash), `main` (crash guard), `updater`, `ytdlp_engine`, and `pdf_exporter` diagnostics. No `_sanitize_error()` call on that path. Edge/mermaid assets are referenced in `src/pdf_exporter.py`, `tests/test_stage_c.py`, `YTTranscript.spec`, `scripts/package_portable.py`, `README.md`, and this PRD/PROGRESS. `py -3.12` reports `fitz`/`pymupdf` **not installed** (read-only check; install deferred to Stage 2).
- **Locked decisions:** remove Edge entirely; PyMuPDF `fitz.Story`/`fitz.Archive` with bundled Carlito fonts; PNG-only Mermaid via `mermaid.ink` → `POST kroki.io/mermaid/png` → styled code fallback; lazy, portable-root, secret-scrubbed `error.log`; single-warning dedup preserved.
- **Files modified (docs only):** `docs/PRD_v1.1_AI_Summary.md`, `AGENTS.md`, `docs/PROGRESS.md`.
- **Stop gate:** no `src/`, `tests/`, `requirements.txt`, `YTTranscript.spec`, or packaging edits in this commit. The Stage 2 & Stage 3 TDD breakdown is in the commit report for Architect review.

---

## Pure-Python PDF pivot — Stage 2 (complete runtime, TDD)

- **Branch:** `feat/AI-Summary`; installed `pymupdf==2.2` via `py -3.12 -m pip install pymupdf` and pinned it in `requirements.txt`. All six bundled TTFs confirmed in `assets/fonts/`.
- **Files added:** `src/secret_safety.py`, `src/error_log.py`, `tests/test_error_log.py`.
- **Files modified:** `src/summarizer.py` (alias to `secret_safety.sanitize`), `src/config_manager.py` and `src/exporters.py` (delegate to `error_log`), `src/pdf_exporter.py` (full pure-Python rewrite), `tests/test_stage_c.py` (Edge tests replaced by PNG/PyMuPDF tests), `tests/test_stage_d.py` (fixture message), `docs/PROGRESS.md`.
- **Interfaces:** `error_log.log_path()/record_warn()/record_error()` are lazy, portable-root and scrubbed; `fetch_mermaid_png()` is injectable and PNG-only; `PdfExportResult` / `export_markdown_to_pdf()` are preserved.
- **Verification:** `py -3.12 -m py_compile` OK; full suite **71/71 PASS**; literal grep of `src/` + `tests/` shows zero Edge/headless/user-data-dir/browser-JS references. Packaging files (`YTTranscript.spec`, `scripts/package_portable.py`, `assets/js/mermaid.min.js`) untouched at Stage 2.

---

## Pure-Python PDF pivot — Stage 3 (packaging + release) — **done**

- **Cleanup:** uninstalled full `pymupdf` plus `pymupdf-layout`, `pymupdf4llm`, `onnxruntime`, `flatbuffers`; installed/pinned `pymupdf-lite==2.2` (19.9 MB wheel, no layout deps). Replaced `import pymupdf as fitz` with `import pymupdf` in `src/pdf_exporter.py` and `tests/test_stage_c.py`. Repo-wide grep for `edge_path` → zero matches.
- **Files modified:** `requirements.txt`, `src/pdf_exporter.py`, `tests/test_stage_c.py`, `YTTranscript.spec`, `scripts/package_portable.py`, `README.md`, `docs/PROGRESS.md`.
- **Files deleted:** `assets/js/mermaid.min.js` (obsolete browser harness).
- **Spec:** bundles all six fonts and PyMuPDF's native `_mupdf.pyd`/`mupdfcpp64.dll` via `collect_dynamic_libs`; excludes `numpy`, `onnxruntime`, `networkx`, `pymupdf_layout`, `pymupdf4llm`, plus optional `pandas`/`pyarrow`/`jedi`/`pydantic` helpers that PyMuPDF's `to_pandas()` would otherwise drag in (initial `collect_all` produced 228 MiB / 8,291 files; final spec 90.7 MiB).
- **Verification:** `py -3.12 -m py_compile` OK; full suite **71/71 PASS**; built bundle has 1,056 files / 90.7 MiB in `_internal`, zero onnx/pandas/pyarrow; no `assets/js/`.
- **Frozen verification:** extracted ZIP copy launched `YTTranscript.exe` cleanly (auto-created `config.json` + `prompts.json`, no `error.log`); bundled `_MEIPASS` fonts resolved and a bracketed Indonesian Markdown + table + timestamp + thumbnail + Mermaid PNG rendered to a valid **1,476,974-byte `%PDF-`** in 0.11 s with **no `error.log`** created.
- **Artifacts:** `dist/YTTranscript/` (1,065 files / 124.0 MiB) and `dist/YTTranscript-v1.1-Portable-win64.zip` (**73,161,106 bytes**), `testzip()` clean, hygiene audit PASS (empty `Output/` ZIP entry only).

---

## Stage 4 — PDF diagram titles, layout hygiene & prompt rules — **done**

- **Files modified:** `src/prompt_manager.py`, `src/pdf_exporter.py`, `tests/test_stage_c.py`, `docs/PROGRESS.md`.
- **Prompt rules:** the built-in `Exhaustive` (and `Study Notes`) presets now require **one workflow per `mermaid` block**, a mandatory `### <Judul Diagram>` heading immediately above every block, vertical `flowchart TD` with short labels (<=12 nodes), and a blank line before every list. Existing `data/prompts.json` is never overwritten — users who customized prompts must click **Reset Default** in Tab 3 to receive the updated built-in text.
- **Exporter:** a preceding `###`/`####` heading (or Mermaid frontmatter `title:`, or `%% title:` comment) is consumed and rendered as a `<figcaption class="mermaid-title">` inside one `<figure class="mermaid-figure">` together with the PNG/fallback code — atomic, `break-inside: avoid`, A4-sized (`max-height: 210mm`). Untitled diagrams get `Diagram Alur` (single) or `Diagram 1`, `Diagram 2`, ... (multiple). Headings gained `break-after: avoid`; tight lists are normalized with a blank line outside fenced code; body font stack gained explicit symbol fallbacks after Carlito.
- **Verification:** `py -3.12 -m py_compile` OK; full suite **78/78 PASS** (+7 new TDD cases). Live smoke on a two-diagram Indonesian fixture with `≠` and tight lists: valid **758,355-byte `%PDF-`**, both titles rendered above their diagrams on the same page, `≠` extractable, no `error.log`.
- **Note (superseded by Stage 6):** `mermaid.ink` now requests `?type=png&bgColor=FFFFFF&scale=2` with an executive theme directive and `kroki.io` fallback.

---

## Stage 5 — PDF margins, Mermaid auto-repair & diagram page guards — **done**

- **Files modified:** `src/pdf_exporter.py`, `src/prompt_manager.py` (the actual preset module; there is no `src/prompts.py`), `tests/test_stage_c.py`, `docs/PROGRESS.md`.
- **Margins:** `MEDIABOX = pymupdf.paper_rect("a4")`, `MARGIN_X = 54`, `MARGIN_Y = 52`; `WHERE = Rect(54, 52, 541, 790)` is now passed to `story.place()` on every page (full A4 goes to `begin_page`). Body 10.5pt / 1.48 line height, 8pt paragraph spacing, list indentation/margins, `.meta-box` card and bounded hero image added.
- **Sanitizer:** `sanitize_mermaid_source()` collapses newlines inside `[...]/{...}/(...)` into `<br/>`, rewrites `X Ya --> Y` and `0 -- Tidak --> J` into `-->|Label|` form, removes `B1 [Label]` spacing, and preserves valid `A -->|Ya| B`. Applied before PNG encoding; the source `.md` is never mutated.
- **Figures:** consecutive `## 5. Diagram Alur` + `### Diagram Alur` with matching normalized text collapse to one caption; `.mermaid-figure` now forces a fresh page (`break-before: page`), clamps images to `max-height: 165mm`, and compacts fallback `<pre>` blocks, so caption + diagram stay together.
- **Verification:** `py -3.12 -m py_compile` OK; full suite **82/82 PASS** (+4 new TDD cases + prompt assertions). Live-style smoke on the exact broken Indonesian fixture: valid **2,078,260-byte `%PDF-`**, single `Diagram Alur` title, `≠` extractable, tight list rendered, sanitized source verified at the fetch seam, `min x0 = 54.0 pt` and `min right space = 162.9 pt` on all text blocks, no `error.log`.

---

## Stage 6 — Crisp diagrams, one-shot LLM repair & preset auto-refresh — **done**

- **Files modified:** `src/pdf_exporter.py`, `src/summarizer.py`, `src/orchestration.py`, `src/gui.py`, `src/prompt_manager.py`, `tests/test_stage_c.py`, `docs/PROGRESS.md`; **created:** `tests/test_stage_6_diagrams.py`.
- **Theme/high-DPI:** injects a single `%%{init:...}%%` executive theme (blue-slate palette, Arial 14px, basis curves) and requests `type=png&bgColor=FFFFFF&scale=2`; figure cards use `#E2E8F0` borders, centered captions, `max-height: 155mm`, `break-inside: avoid`, and only tall PNGs (>350 px) force a fresh page so compact diagrams can share one page.
- **Sanitizer:** now repairs post-arrow bare labels, unclosed `|...|` pipes, orphan continuation arrows (attaching prior source/target), `$...$` LaTeX wrappers, stray single-token lines and inner double quotes in labels, on top of all Stage 5 rules; Mermaid header lines are exempt.
- **One-shot repair:** `repair_fn(source, error)` is called at most once on HTTP 400/invalid syntax (never offline), supplied by `summarizer.repair_mermaid()` via `temperature=0`, `max_retries=0`, 10–15 s timeout; wired from Tab 3 and cooldown auto-summarize exports.
- **Preset auto-refresh:** `BUILTIN_PROMPTS_VERSION = 2` stored in `prompts.json`; unmodified built-ins refresh to new 6–10-node / 3–6-word rules with a valid `flowchart TD` template, while customized built-ins and user-created presets are preserved. Reset Default clears the customized flag.
- **Verification:** `py -3.12 -m py_compile` OK; full suite **87/87 PASS** (+5 new TDD cases). Mocked high-DPI smoke (1280×720 PNG) produced a 2,858,099-byte PDF with no `error.log`; two-diagram fixture embedded two PNG figures with no `<pre>` fallback and `min x0 = 54.0 pt`. Live `mermaid.ink`/`kroki.io` were unreachable in this environment, so live PNG dimensions came from the mocked `scale=2`-sized fixture; URL/theme parameters are asserted in unit tests.

---

## Stage 7 — Bound diagram titles, literal quotes & compact pagination — **done**

- **Date:** 2026-12-01
- **Branch:** `feat/AI-Summary`; strict TDD red → green → refactor (8 red failures first, then all green).
- **Files modified:** `src/pdf_exporter.py`, `src/prompt_manager.py`, `tests/test_stage_c.py`, `tests/test_stage_6_diagrams.py`, `docs/PROGRESS.md`.
- **Title capture:** `_diagram_title_before()` now consumes the line immediately before a `mermaid` fence (blank lines ignored) when it is a `##`/`###`/`####` heading, a standalone `**bold**`/`__bold__` line, or a short (<=100 char) colon-titled `Diagram ...`/`Alur ...` label; a duplicate preceding `##` heading is collapsed. The full title is emitted as `<figcaption>` inside the same `<figure>`, never orphaned and never duplicated. Built-in `Exhaustive`/`Study Notes` prompts now demand `### <Judul Diagram>` and explicitly forbid bold-only/bare-label titles; `BUILTIN_PROMPTS_VERSION = 3` refreshes unmodified built-ins.
- **Quote fix:** `sanitize_mermaid_source()` keeps valid outer `["..."]` labels, downgrades only nested double quotes to `'...'`, and unwraps LLM-emitted outer `['...']` labels — no literal apostrophes around node text. `QUOTED_LABEL_RE` is now non-greedy so multiple labels on one line are handled independently.
- **Compact sizing:** `.mermaid-figure` uses `8pt 0 10pt 0` margins and `6pt 8pt` padding; images use `max-width: 96%; max-height: 105mm` and no forced `page-break-before`. Story ignores `max-height`, so a `.tall` class (added only when the scaled PNG genuinely exceeds 105 mm) supplies `height: 105mm` — compact figures keep their natural size and two can share an A4 page. Mermaid theme tightened to `nodeSpacing: 28`, `rankSpacing: 32`, `padding: 10`, `fontSize: 13px`; `scale=2` preserved.
- **Glyphs/prose:** before Story layout, `≠ → !=`, `÷ → /`, `≈ → ~` and inline `$...$` wrappers are stripped, so math stays visible and no raw dollar signs leak into body text.
- **Verification:** `py -3.12 -m py_compile` OK (13 files); full suite **91/91 PASS** (+4 new Stage 7 TDD cases). Mocked `scale=2` smoke (3 diagrams with `###`/`**bold**`/`Diagram 3:` titles, nested/outer quotes, `≠`/`÷`/`$L/C$`) rendered a valid **1,046,728-byte** PDF: all 3 titles inside their cards, double-quoted labels intact, no literal outer apostrophes, two compact diagrams on page 1 and the tall one intact on page 2, visible `!=`/`/`/`~`/`L/C`, zero `error.log` bytes added.
- **Release rebuild:** `py -3.12 -m PyInstaller --noconfirm --clean YTTranscript.spec` + `py -3.12 scripts/package_portable.py` → `dist/YTTranscript/` 1,065 files / 124.0 MiB and `dist/YTTranscript-v1.1-Portable-win64.zip` **73,171,581 bytes**; `testzip()` clean, 6 fonts at portable root, no `assets/js/`, no `config.json`/`prompts.json`/`error.log`/`archive.txt`, no `src/`/`tests/`/`docs/` or heavy optional deps.
- **Stop gate:** one commit on `feat/AI-Summary`; no merge to `main`, no tag move, no push.

---

## Stage 8 — Atomic diagram cards, orphan heading guard & math/LaTeX cleanup — **done**

- **Date:** 2026-12-02
- **Branch:** `feat/AI-Summary`; strict TDD red → green → refactor (3 red failures first, then all green).
- **Files modified:** `src/pdf_exporter.py`, `tests/test_stage_c.py`, `docs/PROGRESS.md`.
- **Atomic cards:** new `compose_diagram_card_png(diagram_png_bytes, title)` rasterizes title banner + divider + scale=2 PNG into one PNG at `Matrix(2,2)` using bundled `Carlito-Bold.ttf` (fallback `hebo`). `build_html` embeds only the composited PNG inside `<figure class="mermaid-figure">` (no separate `<figcaption>` on PNG success); the `<figcaption>` is retained only for the offline `<pre>` fallback. Story can no longer split a caption from its image because they are one replaced element.
- **Section heading guard:** an H2 immediately preceding a diagram (e.g. `## 5. Diagram`) gets `class="diagram-section-heading"` with `page-break-before: always; break-before: page;`, but only when it is not the first content, so no blank page is created. The heading therefore opens the same page as Diagram 1.
- **Math/LaTeX cleanup:** `_normalize_html_prose` is now code/pre-aware and expands the glyph map (`×→x`, `÷→/`, `≠→!=`, `≈→~`, `≤→<=`, `≥→>=`, `→→->`, `←→<-`). `_strip_inline_latex` (via `_translate_latex`) unwraps `$...$` while translating `\\rightarrow/\\to`, `\\times`, `\\div`, `\\approx`, `\\neq`, `\\le/\\ge`, `\\text{...}` and `~`, and preserves lone currency values like `$50`/`$100` (no matching closing `$`).
- **CSS:** `.mermaid-figure img` tightened to `max-height: 96mm`.
- **Verification:** `py -3.12 -m py_compile` OK (13 files); full suite **94/94 PASS** (+3 new Stage 8 TDD cases). Live smoke (long text + `## 5. Diagram` + 3 compact diagrams + `×` and `$gr\rightarrow50,7~USD/kg$`) rendered a valid **3,570,375-byte** PDF: `5. Diagram` on page 2 with all 3 cards, every card ~141 pt tall (title banner composited), `Persentase x total`, `gr -> 50,7 USD/kg -> 50.700`, `$50`/`$100` preserved, `min x0 = 54.0`, zero `error.log` bytes added.
- **Stop gate:** one commit on `feat/AI-Summary`; no merge to `main`, no tag move, no push.

---

## v1.1 — Final release record — **done**

- **Scope:** this section closes out the pure-Python PDF pivot and AI-summary work on `feat/AI-Summary` before the final merge to `main`.
- **Pivot commits:** Stage 1 `033419f` (docs/spec alignment), Stage 2 `219d4be` (pure-Python PyMuPDF runtime, PNG Mermaid, scrubbed `error.log`), Stage 3 `f54d537` (packaging, drop Edge JS + heavy extras).
- **Refinement commits:** Stage 4 `f42b7c2` (per-diagram titles, orphan heading guard, prompt/layout polish), Stage 5 `9aa4b4d` (PDF margins, Mermaid sanitizer, page guards), Stage 6 `22bd183` (high-DPI theme, one-shot LLM repair, preset auto-refresh), Stage 7 `ca9f879` (bound bold/plain titles, literal single-quote fix, compact pagination), Stage 8 `ccb31ee` (atomic composited diagram cards, diagram-section heading guard, full math/LaTeX cleanup).
- **Final verification:** `py -3.12 -m py_compile` on all 13 `src/*.py` OK; full suite `py -3.12 -m unittest discover -s tests -p "test*.py"` **94/94 PASS** with zero skips.
- **Release artifact:** `dist/YTTranscript-v1.1-Portable-win64.zip` — **73,175,536 bytes**, `testzip()` clean; `dist/YTTranscript/` = 1,065 files / 124.0 MiB. Hygiene: 6 fonts at portable root, no `assets/js/`, no `config.json`/`prompts.json`/`error.log`/`archive.txt`, no `src/`/`tests/`/`docs/`, no onnx/pandas/pyarrow. Frozen exe embeds the Stage 8 compositor and heading guard.
- **Known limitation:** live `mermaid.ink`/`kroki.io` endpoints were unreachable in this environment; PNG rendering was verified with mocked `scale=2` fixtures and exact URL/theme unit assertions. Live rendering still needs a network-enabled machine.

---

## v1.1 hotfix (on `main`) — Full-width diagram cards, tall TD scaling & `$B/L$` cleanup — **done**

- **Branch:** `main` (after Stage 9 merge `56b91c6`). Strict TDD red → green → refactor: 1 red failure first (full-width card assertion), then all green.
- **Files modified:** `src/pdf_exporter.py`, `tests/test_stage_c.py`, `docs/PROGRESS.md`.
- **Root cause:** Stage 8 sized the composited card to the skinny PNG's width and capped image height at `96mm` (`~272 pt`), shrinking tall vertical flowcharts into tiny unreadable strips and wrapping titles into narrow multi-line banners.
- **Fix:** `_trim_white_padding()` crops Mermaid.ink white borders (non-white `< 248`, 4 px safety margin, pure PyMuPDF). `compose_diagram_card_png()` now locks `CARD_WIDTH_PT = 480` with `PAD = 12` (`inner_w = 456`), assumes `scale=2` PNG pixels, and scales with `min(inner_w/nat_w, 550/nat_h, 1.35)` so tall diagrams expand up to `550 pt` while cards stay under `~605 pt` / one A4 page. CSS `.mermaid-figure img` is now `width: 100%; max-width: 100%; height: auto; max-height: 220mm;`, and `build_html` no longer sets inline dimensions — cards render 1:1 from the CSS. `_translate_latex` also tightens whitespace around `/` so `$B/L$` unwraps to `B/L` while `$50`/`$100` stay intact.
- **Verification:** `py -3.12 -m py_compile` OK (13 files); full suite **97/97 PASS** (+3 new hotfix TDD cases). Live smoke (`320x1600` tall TD + two `900x320` compact LR diagrams + `$B/L$` prose): valid **6,593,990-byte** PDF; `5. Diagram Alur` on page 1 with the tall card bbox **589.2 pt** high; both compact cards on page 2 at **200.3 pt** each; `min x0 = 54.0`; `B/L`/`$50`/`$100` visible, no raw `$B/L$`; zero `error.log` bytes added.
- **Release rebuild:** `py -3.12 -m PyInstaller --noconfirm --clean YTTranscript.spec` + `py -3.12 scripts/package_portable.py` → `dist/YTTranscript-v1.1-Portable-win64.zip` **73,177,722 bytes**, `testzip()` clean; 1,065 files / 124.0 MiB; 6 fonts at portable root, no `assets/js/`, no user state, no `src/`/`tests/`/`docs/`.


---

## v1.1 — Closed / Released — **2026-12-02**

- **Status:** frozen baseline on `main`. `v1.1` is the final annotated tag; no further feature work will land on this line. Next work happens on `feat/v1.2-ui-studio`.
- **Final verification:** `py -3.12 -m py_compile` OK (13 `src/*.py`); `py -3.12 -m unittest discover -s tests -p "test*.py"` **97/97 PASS**, zero skips. Working tree clean; stale gitignored `error.log` removed from the repo root.
- **Milestones:** portable Windows 11 YouTube transcript downloader (v1.0 baseline); AI Summary with 5 presets, Map-Reduce, secret-scrubbed errors and single-job lock (v1.1 Stages A–E); pure-Python PyMuPDF exporter with PNG Mermaid (`mermaid.ink` → `kroki.io` → styled-code fallback), one-shot LLM repair, preset auto-refresh, atomic composited diagram cards, and portable packaging (pivot Stages 1–8); final full-width card canvas and tall vertical flowchart scaling hotfix on `main`.
- **Release artifact:** `dist/YTTranscript-v1.1-Portable-win64.zip` — **73,177,722 bytes**, `zipfile.testzip()` clean.
- **SHA-256:** `c8cf84dcad9060e07ca2a4d97a20a17c9606d4882460a80642ea53e938bffbb3`
- **Hygiene:** 1,065 files / 124.0 MiB in `dist/YTTranscript/`; 6 fonts at portable root; no `assets/js/`, no `config.json`/`prompts.json`/`error.log`/`archive.txt`, no `src/`/`tests/`/`docs/`, no heavy optional deps.
- **Known limitation:** live `mermaid.ink`/`kroki.io` were unreachable during development; PNG rendering was validated with mocked `scale=2` fixtures plus exact URL/theme unit assertions.
- **Remote:** none configured (`git remote -v` empty); no push performed.


---

## v1.2 Stage 1 — Library indexer, PyWebView bridge & portable WebView2 launcher — **done**

- **Date:** 2026-12-02. **Branch:** `feat/v1.2-ui-studio` (from frozen tag `v1.1`); `src/gui.py` and all 97 v1.1 tests remain intact.
- **Files created:** `src/library_index.py`, `src/ui_bridge.py`, `src/web_app.py`, `tests/test_stage_v12_bridge.py`.
- **Files modified:** `requirements.txt` (pins `pywebview==6.2.1`, `pythonnet==3.2.1`), `.gitignore` (`data/webview/`), `docs/PROGRESS.md`.
- **Environment:** installed `pywebview 6.2.1` + `pythonnet 3.2.1` + `pymupdf`-backed Python 3.12.9. `import webview, clr` succeeds. Note: pywebview 6.2.1 does **not** expose `webview.__version__`; version is read via `importlib.metadata.version("pywebview")`.
- **Library index:** `scan_library(config, query, channel)` read-only scans `Output/<Channel>/Transcript/*.md`, `Summary/*.md` (+ sibling `.pdf`), `assets/<video_id>.jpg` and legacy `Output/<Channel>/*.md`. Records expose `id/title/channel/date/url/video_id`, `transcript_path`, `thumbnail_path`, `summaries[]` (`preset_tag/md_path/pdf_path/mtime`) and `updated_at`; newest-first. `read_document()` validates paths under the configured output root (or explicit `allowed_roots`) and `thumbnail_data_url()`/`file_data_url()` return compact base64 data URLs.
- **Bridge:** `UiBridge` exposes bootstrap/config, URL inspection, download batch, pause/cancel, summary batch, single-PDF re-export, preset CRUD, library reads, AI test/models, yt-dlp update, archive clear, native shell/dialogs and shutdown. Every method returns `{"ok": ...}` and all events (`job_state`, `log`, `library_updated`) are scrubbed through `secret_safety.sanitize()` before reaching JS. The single `JobController` lock rejects concurrent download/summary/update/AI-test calls. Background work uses an injectable thread factory; dialogs/events are injectable for headless tests.
- **Launcher:** `src/web_app.py` forces `gui="edgechromium"` and `storage_path=app_root()/data/webview` (never `%APPDATA%`), wires `window.events.closing += bridge.shutdown`, and serves a placeholder HTML page (or `--dev-url http://localhost:5173`). `--smoke N` starts a pre-GUI timer that exits deterministically for CI.
- **Verification:** `py -3.12 -m py_compile` OK (16 `src/*.py`); full suite **104/104 PASS** (97 existing + 7 new Stage 1 tests). WebView2 timed launch: exit **0**, `data/webview/EBWebView` created inside the repo, **no `error.log`**, profile removed after the smoke. This non-interactive session logs pywebview COM/accessibility warnings while creating the hidden window; they are environmental and do not affect the portable profile or error log.
- **Known gaps for Stage 2:** `read_document()` intentionally restricts reads to the Output root until the picker flow tracks explicitly selected files; the smoke uses a process-timer exit because `window.destroy()` from a helper thread is not COM-safe. The React shell, real bridge calls and Stage 4 cutover remain.


---

## v1.2 Stage 2 — Warm Claude/Notion Editorial React Studio — **done**

- **Date:** 2026-12-02. **Branch:** `feat/v1.2-ui-studio`; `src/gui.py` and all 104 Python tests untouched/working.
- **Files created:** `frontend/` (Vite 6 + React 18 + TypeScript + Tailwind 3 + lucide-react + react-markdown/remark-gfm + bundled Mermaid), `frontend/README.md`, `frontend/src/lib/{types,bridge,mockBridge,mockData}.ts`, `frontend/src/components/{ui,Rail,MermaidDiagram,MarkdownView}.tsx`, `frontend/src/views/{NewBatch,LivePipeline,DocumentStudio,ManualSummarize,SettingsModal}.tsx`, `frontend/src/App.tsx`, `frontend/src/main.tsx`, `frontend/src/index.css`, plus the six local TTFs copied under `frontend/src/assets/fonts/`.
- **Files modified:** `.gitignore` (`frontend/node_modules/`, `frontend/dist/`), `docs/PROGRESS.md`.
- **Design system:** semantic CSS variables for the exact Dark (warm charcoal/espresso) and Light (alabaster/paper) palettes, 1-click persisted theme, 276 px rail, 24–32 px canvas padding, 1 px hairlines, 8–12 px radii, zero neons/heavy shadows, 150 ms transitions, thin themed scrollbars, tabular counters, offline Host Grotesk/JetBrains Mono/Carlito + Georgia/Iowan serif fallback for editorial headings.
- **Bridge client:** typed wrapper over every `UiBridge` method; real mode uses `window.pywebview.api` and `window.__ytEvent`; standalone `vite dev`/static preview uses an in-memory mock with 4 seeded items (Indonesian export guide with Mermaid + table + `[MM:SS]`, English tech talk with 2 presets, transcript-only item, legacy v1.0 item), all 5 presets, all 16 config keys, and simulated download/summary/update/AI-test jobs emitting real `job_state`/`log`/`library_updated` events.
- **Feature parity:** New Batch (URL composer, paste/load/clear, auto-summarize, preset, PDF, guardrails), Live 4-stage pipeline stepper + pause/cancel + stat chips + collapsible technical log, Document Studio (summary/transcript tabs, preset switching, Re-summarize popover, Export/Open/Re-export PDF, Copy Markdown, Show in Folder, Mermaid SVG + GFM tables + timestamp pills), Manual Summarize (files/folders, discovered list, editable prompt with saved/unsaved states, overwrite/PDF, Generate), and the grouped 4-section Settings modal (AI provider, transcription/archive, prompt master-detail, engine/appearance) with dirty-state footer.
- **Visual audit:** headless Edge (`--headless=new`) screenshots at **1280×800** and **1024×700** across both themes for Batch, Document Studio (table + Mermaid in Dark/Light), Live Pipeline (expanded logs), Manual Summarize, and Settings (AI/Transcription/Presets/Engine). Fixes applied after inspection: clipped rail brand replaced by `YT Studio` + `yt-dlp` line; `Detected` and `Manual Summarize` badges set to no-wrap; New Batch textarea/padding tightened so **Start Batch is visible at 1024×700**; disabled primary contrast fixed; `Fetch Models` no longer wraps; Manual source list expanded to show all four rows; preset editor height made responsive so Save Prompt/Reset Default stay above the footer at 1024×700. Mermaid renders warm-themed SVG in both Dark and Light; tables/timestamps/blockquotes verified.
- **Build gate:** `npm run typecheck` (`tsc --noEmit`) PASS; `npm run build` PASS; `frontend/dist` = **62 files / 5,465,254 bytes (5.21 MiB)**. No CDN fonts/icons/scripts; all fonts and Mermaid are bundled locally. `frontend/node_modules/` and `frontend/dist/` are gitignored.
- **Verification:** `py -3.12 -m unittest discover -s tests -p "test*.py"` **104/104 PASS**. Temporary audit screenshots lived in `%TEMP%` and were removed before commit.


---

## v1.2 Stage 3 — Live React Studio ↔ PyWebView Bridge integration — **done**

- **Date:** 2026-12-02. **Branch:** `feat/v1.2-ui-studio`; `src/gui.py`/`src/main.py` untouched; 104 existing tests still green.
- **Files created:** `tests/test_stage_v12_integration.py` (7 TDD cases).
- **Files modified:** `src/ui_bridge.py`, `src/web_app.py`, `frontend/src/lib/{types,bridge,mockBridge}.ts`, `frontend/src/components/MarkdownView.tsx`, `frontend/src/views/DocumentStudio.tsx`, `frontend/src/App.tsx`, `frontend/src/main.tsx`, `frontend/src/vite-env.d.ts`, `frontend/README.md`, `docs/PROGRESS.md`.
- **Contract audit:** parsed every `this.call("…")` in `frontend/src/lib/bridge.ts` against `UiBridge`; method names, parameter order/counts and envelopes now match. Mismatches fixed: `open_external_url` and `read_clipboard` existed only / were missing on each side; `export_single_pdf` changed from sync `{pdf_path}` to async `{started}`; Document Studio now shows exporting feedback and relies on `library_updated` to refresh.
- **Bridge hardening:** `export_single_pdf` runs on a background thread under the `"summary"` lock, emits `job_state exporting_pdf → done/error`, scrubbed `log`, `library_updated`, and always releases the lock; `open_external_url` accepts only `http(s)://` and opens the system browser via `webbrowser.open`; `_allowed_read_roots` tracks picked files (exact files) and picked folders so external transcripts are readable while siblings/system paths stay blocked; dialogs use `webview.FileDialog.OPEN/FOLDER` with a legacy fallback and explicit `file_types`; `read_clipboard()` uses Win32 `ctypes` (no tkinter) as the paste fallback.
- **Launcher:** `web_app.py` now resolves `frontend/dist` in source (`app_root()/frontend/dist`) and frozen (`sys._MEIPASS/frontend/dist`) builds, serves it on an ephemeral `127.0.0.1` loopback HTTP server with explicit MIME types for `.js/.mjs/.css/.ttf/.svg/.woff2/.wasm`, and opens a 1280×820 (min 1024×700) window titled `YT Transcript Studio` with `background_color="#191817"` and `storage_path=<app_root>/data/webview`. `--smoke N` loads the real build with `?probe=1`, waits for the real bridge, prints a `SMOKE_PROBE:{…}` JSON line and exits.
- **Frontend safety:** all YouTube/timestamp links route through `bridge.openExternalUrl()` (never navigate the WebView), paste falls back to `readClipboard()`, and a probe object reports mode/ready/version/presets/library/config keys plus captured runtime errors.
- **Verification:** `py -3.12 -m py_compile` OK (16 files); full suite **111/111 PASS** (104 + 7 Stage 3). Frontend `tsc --noEmit` + `vite build` PASS; `frontend/dist` 62 files / 5,466,578 bytes (5.21 MiB). Live smoke:
  `SMOKE_PROBE:{"mode": "real", "ready": true, "version": "1.2.0-dev", "ytdlp": "2026.11.23", "presets": 5, "library": 0, "configKeys": 16, "errors": []}` — exit 0, `data/webview/EBWebView` inside the project, **zero `error.log`**, smoke profile removed.


---

## v1.2 Stage 4 — Main entry cutover, PyInstaller packaging & frozen `.exe` — **done**

- **Date:** 2026-12-02. **Branch:** `feat/v1.2-ui-studio`; `src/gui.py` left intact; `main`/tag `v1.1`/v1.1 ZIP untouched.
- **Files modified:** `src/main.py`, `src/web_app.py`, `src/ui_bridge.py`, `tests/test_stage_v12_bridge.py`, `tests/test_stage_v12_integration.py`, `YTTranscript.spec`, `scripts/package_portable.py`, `README.md`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/lib/mockBridge.ts`, `docs/PROGRESS.md`, `docs/V1_2_UI_INVENTORY.md`; **created:** `tests/test_stage_v12_packaging.py`.
- **Version/entry:** `UiBridge.VERSION = "1.2.0"`; `src/main.py` now only imports `web_app` lazily and calls `web_app.run(argv)` (`--dev-url`, `--smoke`, `--smoke-out` forwarded). DPI awareness runs before the window; no `gui`/`customtkinter` import at runtime. A windowed-build stdio guard (`devnull` streams) fixed pythonnet/PyWebView callbacks in `console=False` builds.
- **Launcher hardening:** the PyWebView native window is stored privately (`_window`) — exposing it as a public `bridge.window` attribute made `get_bootstrap()` hang; the real-bridge probe now reports via `report_probe()` from React, and smoke mode waits for it then writes `--smoke-out` atomically. PyWebView's local `http_server=True` serves `frontend/dist` with correct ES-module/font MIME handling.
- **Packaging:** `YTTranscript.spec` bundles `frontend/dist` → `sys._MEIPASS/frontend/dist`, collects `webview`/`pythonnet`/`clr_loader` data/binaries (WebView2Loader, Python.Runtime, WebView2 .NET DLLs, `webview/js`), keeps `console=False`, and excludes `customtkinter`/`tkinter`/`tcl`/`tk`. `scripts/package_portable.py` targets `YTTranscript-v1.2-Portable-win64.zip`, writes files only (no empty `data/`/`Output/` entries), and audits user state, `node_modules`, and stray `.pyc`.
- **Verification:** `py -3.12 -m py_compile` OK (16 files); full suite **118/118 PASS** (111 + 7 Stage 4). `frontend`: `tsc --noEmit` + `vite build` PASS (dist 5.21 MiB / 62 files, no CDN refs). PyInstaller build + package PASS: `dist/YTTranscript/` 127.9 MiB; `dist/YTTranscript-v1.2-Portable-win64.zip` **76,671,215 bytes**, SHA-256 `498f21bb6976875b3aba178e40eb895b8f3afc25d2a5fb016a80952826cb3cd0`, `testzip()` clean, zero state/Output/node_modules/stray-pyc entries. v1.1 ZIP remains **73,177,722 bytes** / SHA-256 `c8cf84dc…bb3` (untouched).
- **Clean-room frozen smoke:** extracted the v1.2 ZIP to a fresh `%TEMP%` folder and ran `YTTranscript.exe --smoke 4.5 --smoke-out <probe>.json`: exit **0**; probe `{"mode":"real","ready":true,"version":"1.2.0","ytdlp":"2026.11.23","presets":5,"library":0,"configKeys":16,"errors":[]}`; `data/webview/EBWebView` created inside the extracted folder; `bin/yt-dlp.exe` located; **zero `error.log`**. Extraction/probe cleaned up.
- **Stop gate:** cleared — manually approved; release closure followed in Stage 5.

---

## v1.2 Release closure — Open Result Folder, final package, merge & tag — **done**

- **Date:** 2026-12-02. **Branch:** `feat/v1.2-ui-studio` at feature commit `ae3e144` (after `a64ca13`); then merged into `main` with `--no-ff` and annotated tag `v1.2`.
- **Open Result Folder:** `_run_summary`, `_run_download` (including auto-summarize) and `_run_export_pdf` now emit `result_dir` (and `result_path` for a single produced file) on the final `status="done"` `job_state`. Directories are de-duplicated; multiple folders collapse to their common parent. `run_post_download_ai` gained an optional `on_summary` callback so auto-summary outputs participate.
- **Safe reveal:** new `open_result_folder(path="")` resolves a file to its parent, requires an existing directory, and only opens it when it is inside the configured `Output/` root or a folder/file the user picked this session; `C:\Windows`-style paths are rejected. Opens with `os.startfile`.
- **UI:** typed `JobState.result_dir/result_path`, `Bridge.open_result_folder`, real/mock adapters; Live Pipeline shows a prominent **Open Result Folder** button on successful completion; a dismissible completion banner with the same action appears on New Batch / Document Studio / Manual Summarize.
- **Tests added:** `ResultFolderEventTests` (single summary, multi-directory common parent, PDF export) and `OpenResultFolderTests` (allowed output/picked dirs, file path, default, rejected system path); bridge TS↔Python contract parity now includes `open_result_folder`.
- **Verification:** `py_compile` OK (16 files); full suite **122/122 PASS**. Frontend `tsc --noEmit` + `vite build` PASS. PyInstaller + package PASS.
- **Release artifact:** `dist/YTTranscript-v1.2-Portable-win64.zip` — **76,674,754 bytes**, SHA-256 `63a951f1c8bb21199781212d002886421edcc1f0cb2e70886c24925bf6e8e1dc`, `testzip()` clean, 287 entries, zero user state/dev files. v1.1 ZIP byte-identical (73,177,722 B / `c8cf84dc…bb3`).
- **Clean-room frozen smoke:** fresh `%TEMP%` extraction of the final ZIP, `--smoke 4.5 --smoke-out`: exit **0**; `{"mode":"real","ready":true,"version":"1.2.0","ytdlp":"2026.11.23","presets":5,"library":0,"configKeys":16,"errors":[]}`; `data/webview/EBWebView` inside the portable folder; **zero `error.log`**; extraction removed.
- **Release:** merged into `main`, tests re-run on `main` (**122/122 PASS**), annotated tag `v1.2` created. No remote configured — no push.

---

## Post-v1.2 housekeeping — legacy Tk removal, roadmap, AGENTS — **done**

- **Date:** 2026-12-02. **Branch:** `main` (direct housekeeping; no tags moved).
- **Isolation check:** no module under `src/` imported `gui`, and `gui.py`'s module-level helpers were only used by its own Tk UI/tests — nothing needed extraction.
- **Removed:** `src/gui.py`; the Tk-only classes/tests in `tests/test_stage_d.py` (`GuiLogicTests`, `GeometryAndScreenshotTests`), the GUI-log test in `tests/test_stage_c.py`, and the widget/geometry/close-button tests in `tests/test_model_dropdown.py` (its `fetch_models` backend tests were kept).
- **Dependencies:** `customtkinter>=5.2` removed from `requirements.txt`; v1.2 deps (`pywebview`, `pythonnet`, Pillow, requests, markdown, pymupdf-lite) intact.
- **Docs:** added `docs/ROADMAP.md` (v1.3–v1.5 with scope, architecture notes and TDD criteria); rewrote `AGENTS.md` for the PyWebView architecture and removed-legacy policy; updated `docs/README.md`/`CHANGELOG.md`.
- **Verification:** `py_compile` OK (15 files); full suite **103/103 PASS**; live `py -3.12 src/web_app.py --smoke 3.0` exit **0** with `{"mode":"real","ready":true,"version":"1.2.0","ytdlp":"2026.11.23","presets":5,"library":0,"configKeys":16,"errors":[]}`; `data/webview/` cleaned up; no root `error.log`.
- **Pre-push audit:** 81 tracked files; zero tracked `data/config.json`, `data/archive.txt`, `data/prompts.json`, `data/webview/`, `Output/`, `.env`, `error.log`, `dist/*.zip`, `frontend/node_modules/`, or `frontend/dist/`; zero tracked files > 10 MB.

---

## Auto-dub / multi-audio caption fix - **done** (branch `fix/auto-dub-captions`)

- **Date:** 2026-12-03. **Trigger:** `H2nWsau3ItE` was skipped as `no original captions` even though yt-dlp listed 176 automatic tracks, 20 of them `*-orig`.
- **Root cause:** `info["language"]` is `en-US`, while YouTube emits `en-orig` / `en`; the old selector compared the regional tag with exact dict keys only (`en-US-orig`, `en-US`), so it never saw the original track. `detect_language()` also ignored `formats` and, when `language` was missing, returned the first `*-orig` key in dict order (Bengali for this video).
- **Files modified:** `src/ytdlp_engine.py`, `src/ui_bridge.py`, `docs/PROGRESS.md`; **created:** `tests/test_caption_selection.py`.
- **Selection:** base-aware language matching (`en-US` matches `en` and `en-orig`; legacy `iw`/`in`/`ji`/`jw`/`mo`/`tl` aliases mapped). Original language resolved from `info["language"]`, then the original audio format whose `format_note` contains `original` (highest `language_preference`, audio-bearing formats preferred), then a single `*-orig` language. Priority: manual original language, `{lang}-orig`, lone `*-orig` (also used when the language is unknown; user decision), plain automatic only when the video has **zero** `*-orig` tracks - never a multi-language list or wildcard. `live_chat` is excluded from caption maps.
- **Download honesty:** exactly one `--sub-langs` key per call; stale caption artifacts are cleared first; `find_caption_file(folder, sub_langs)` matches the resolved key case-insensitively; `CaptionsUnavailable` (yt-dlp reports no such track), `CaptionDownloadError` (other failures / missing file) and `RateLimitError` (429) are distinct. The bridge now logs the selected `source`/`track`/`original_language`, reports `Skipped <id>: no captions available`, `Skipped <id>: <track unavailable>`, `Failed <id>: caption download failed: ...`, and `Failed <id>: HTTP 429 rate-limited by YouTube` (queue still halts on 429).
- **Tests:** 18 new tests (`tests/test_caption_selection.py`) covering manual-first, single `*-orig` with unknown language, the 20-track `H2nWsau3ItE` shape (selects `en-orig` only), regional `en-US-orig`, zero captions, `live_chat` only, no plain-auto fallback when `*-orig` exists, format-based language detection, plain automatic when no `*-orig`, case-insensitive file matching, the three download errors, 429 detection in `run_ytdlp`, and bridge reporting.
- **Verification:** `py_compile` OK (16 files); full suite **121/121 PASS** (103 + 18). Live `H2nWsau3ItE`: detected `en-US`, selected `auto-orig 'en-orig'`, downloaded a single 231,226 B `.en-orig.json3` file, parsed **392 cues / 36 paragraphs**, and wrote a 37,427 B Markdown transcript with `language: "en-US"` / `caption_source: "auto-generated"` to a temp output root; no repo `Output/`, `data/archive.txt` or `error.log` writes.
- **Scope:** backend only - no Settings UI, no Whisper, no new dependencies, no spec/packaging changes. Not merged yet.

---

## Two-rule summary output language - **done** (2nd commit on `fix/auto-dub-captions`)

- **Date:** 2026-12-03. **Trigger:** an English `en-US` transcript produced a fully Chinese AI summary via `deepseek-v4.1-flash:free` (`tokenharbor.ai`), which ignored the old "same language" rule.
- **Files modified:** `src/prompt_manager.py`, `src/summarizer.py`, `tests/test_stage_a.py`, `tests/test_stage_b.py`, `docs/PROGRESS.md`; **created:** `tests/test_summary_language.py`, `docs/adr/0006-output-language-policy.md`.
- **Policy:** original language Indonesian (`id`, `id-ID`, legacy `in`, or `Indonesian`) -> summary in Bahasa Indonesia; every other original language -> summary in English; missing/unknown -> English. Transcripts remain verbatim and are never translated.
- **Resolution:** `parse_transcript_markdown()` reads `language:` from frontmatter and strips surrounding quotes/whitespace; `summary_language()` normalises the code. The rule is embedded in all built-in presets (`BUILTIN_PROMPTS_VERSION` 3 -> 4 so unmodified `data/prompts.json` presets refresh), the appended system block, and the final user-message directive.
- **CJK retry:** any predominantly-CJK response triggers exactly one corrective retry for both English and Indonesian targets; if the retry is still CJK, a single `[WARN]` is logged and the retry output is returned - no loop.
- **UI safety:** no frontend, bridge, settings or config-schema changes; `npm run typecheck` PASS.
- **Verification:** `py_compile` OK (16 files); full suite **132/132 PASS** (121 + 11 new) including CJK retry for both targets, frontmatter quote stripping, end-to-end Chinese->English retry, and Indonesian prompt targeting.

---

## UI polish - working orbit ring on active pipeline steps - **done** (branch `feat/ui-working-ring-polish`)

- **Date:** 2026-12-04. **Branch:** `feat/ui-working-ring-polish` cut from `main` at `050c570` (the requested `3876f91` was the v1.3.0 merge two commits earlier). Merged into `main` as merge commit `17e45d5` and shipped in **v1.3.1**.
- **Files created:** `frontend/src/components/WorkingOrbitRing.tsx`. **Files modified:** `frontend/src/views/LivePipeline.tsx`, `frontend/src/index.css`, `docs/PROGRESS.md`.
- **Design:** the four Live Pipeline step circles now render a shared concentric SVG orbit only while `job.status === "running"`. The ring is `+8px` in diameter (40px around the 32px circle), absolutely positioned and `pointer-events-none`, so it never affects layout; the inner circle/icon/number never rotates. Track = 16% terracotta, arc = 30% circumference in a lighter tint, 2px round cap, `1.2s linear infinite` CSS rotation with a `200ms` opacity fade. `prefers-reduced-motion: reduce` replaces rotation with a gentle 2.4s opacity pulse. The old static `ring-4` glow was removed to avoid a double ring.
- **Tokens:** `--working-orbit-base` is `#bf4520` in Light and `var(--accent)` (`#d97757`) in Dark; `--working-orbit-track` = base mixed 16% with transparent; `--working-orbit-arc` = base mixed with white (Light: 62% base -> `#d78c75`; Dark: 70% base -> `#e4a089`).
- **Verification:** `npm run typecheck` + `npm run build` PASS; `py_compile` OK; **230/230 PASS**; headless Edge at 1280x820 through Vite + MockBridge (Light/Dark/reduced-motion): centre delta `0`, ring box 40px, arc `34.87/116.24` (30%), stroke 2px/round, no overflow clipping, inner circle rect identical while running/paused/done, opacity `0` after pause/done, reduced-motion pulse with `transform: none`.
- **Release:** merged with `--no-ff` as `17e45d5`; local branch deleted; app version bumped to **1.3.1**; annotated tag `v1.3.1` created on the bump commit and pushed with `main` to `origin`.
