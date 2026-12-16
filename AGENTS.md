# AGENTS.md — YTTranscript (v1.14.0)

Portable Windows 11 YouTube transcript + AI summary desktop app. This file is the first thing an agent should read; [`ROADMAP.md`](ROADMAP.md) is the canonical forward plan.

## 1. Current architecture

- **Shell:** **PyWebView 6.2.1 (`edgechromium`) + React 18 / TypeScript / Tailwind + `@radix-ui/react-select`** in `frontend/`. UI primitives live in `frontend/src/components/ui.tsx` (Radix `Select` with empty-value sentinel via `frontend/src/lib/selectState.ts`, themed `Checkbox`, accessible `Modal`); Settings sections live in `frontend/src/views/settings/`; fonts are self-hosted (Doppio One display `font-normal` only, Fog Sans body, JetBrains Mono numbers).
- **Entry point:** `src/main.py` → `web_app.run(argv)` in `src/web_app.py`.
- **Bridge:** `src/ui_bridge.py` exposes the JS API via `window.pywebview.api`; the native window is kept private as `_window`.
- **Serving:** PyWebView's built-in local HTTP server (`http_server=True`) serves the bundled `frontend/dist`; keep this path unless you re-verify frozen mode.
- **Backend modules:** `config_manager`, `ytdlp_engine`, `audio_engine`, `stt_engine`, `whisper_local`, `meeting_intake`, `audio_recorder`, `meeting_recorder_pipeline`, `caption_parser`, `exporters`, `summarizer`, `ai_providers`, `secret_vault`, `pdf_exporter`, `orchestration`, `library_index`, `prompt_manager`, `updater`, `error_log`, `secret_safety`, `obsidian_exporter`, `notion_exporter`, `watchlist_manager`.
- **Diagram engine (v1.4.0):** `diagram_skills`, `diagram_dispatcher`, `mermaid_to_flowchart`, `editorial_svg`, `flowchart_spec`, `flowchart_render`, and `diagram_family_{flow,hierarchy,structural,interaction,schema,quant}`.
- **Artifacts:** v1.14.0 (Preset Packs, in-app User Guide launcher, Light hover contrast) is **released** on `main` at merge `3e26336`, tagged `v1.14.0` (portable ZIP built by the mandatory release chain; see [`CHANGELOG.md`](CHANGELOG.md)). v1.13.0 (actual token usage tracking + Meta-Summary discoverability) is released on `main` at `64a88cb` and tagged `v1.13.0`. v1.12.0 (UI dual-language EN ↔ ID), v1.11.0 (multi-video meta-summary), v1.10.0 (UI/UX overhaul), v1.9.0 (Phase C live recorder), v1.8.2 (`acbaadf`), v1.8.1, v1.8.0, v1.7.0, v1.6.0, v1.5.1, v1.5.0, v1.4.0, v1.3.2, v1.3.1, v1.3.0, v1.2.1, v1.2 and v1.1 are immutable.
- **Full module map and data flow:** [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## 2. Removed legacy code

- The v1.1 **CustomTkinter UI (`src/gui.py`) has been permanently removed** after the v1.2 merge.
- **Never recreate a Tkinter/CustomTkinter UI or import `customtkinter`/`tkinter`** in app code. Historical reference only: git tag `v1.1`.
- The v1.1 worker classes (`BatchWorker`, `SummaryWorker`, `UpdateWorker`) are gone; use `orchestration.py` + `ui_bridge.py`.
- `YTTranscript.spec` still excludes `tkinter`/`customtkinter` as a packaging guard; leave those exclusions.

## 3. Non-negotiable invariants

- **100% offline frontend:** zero CDN fonts/scripts/styles; Mermaid, fonts, and all assets are bundled in `frontend/dist`. No runtime network dependency for the UI.
- **Portable storage:** every writable path resolves from `app_root()` — next to `YTTranscript.exe` when frozen, repo root in dev. The WebView2 profile lives at `app_root()/data/webview/`. Never write to `%APPDATA%`, `LocalAppData`, `ProgramData`, or the registry.
- **Frozen asset resolution:** `app_root()` is the executable's folder; bundled static assets resolve from `sys._MEIPASS` (PyInstaller), with `_internal/frontend/dist` as the frozen fallback.
- **Secret safety:** never print, log, emit, or persist `ai_api_key`/bearer tokens/Notion tokens/STT keys in `error.log`, `job_state`, `log` events, the console, or test fixtures. STT keys live only in the DPAPI vault under `stt:<provider>`; payloads expose status + 4-char hint + `reused_from_ai`, never plaintext. `data/config.json` and `data/prompts.json` stay out of Git.
- **Single-job lock:** one `JobController` lock shared by downloads, summaries, PDF export, meta-summary, transcription, sync and `yt-dlp` updates. Never run them concurrently.
- **Live recorder (Phase C):** recordings are local user state under `data/recordings/` (gitignored, never packaged); the `RecorderController` is independent of `JobController`, so a global cancel never stops a live recording. No capture stream opens while idle; transcription is always an explicit action after Stop; `numpy` stays in the PyInstaller `excludes` and PyAudioWPatch is the only Phase C runtime dependency. Never delete a recording unless the user opted in and the job fully succeeded.
- **Anti-429 protection:** process videos sequentially; hard cap 10 new videos per run; skip archived IDs; pass `--sleep-requests 1.5 --sleep-subtitles 5`; randomized 45–75 s inter-video cooldown; native/original captions only (manual first, then original automatic); on HTTP 429 pause the queue and notify — never tight-loop retry.
- **Zero heavy dependencies:** Node.js and Deno are never required at runtime. `ffmpeg.exe` is an **optional on-demand audio sidecar** (ADR 0011): never bundled in release ZIPs, installed by the user into `bin/`, and only used for meeting/local-media preprocessing. Thumbnails are fetched over HTTP; `.webp` (Shorts) converts to `.jpg` with Pillow. Node/npm is dev/build tooling only.
- **Windows process rules:** network/subprocess work off the UI thread; `creationflags=subprocess.CREATE_NO_WINDOW` for `yt-dlp`; UTF-8 on all file and pipe I/O; sanitize `\ / : * ? " < > |` and stay under `MAX_PATH` (260 chars).
- **Pure-Python export:** render in-process with PyMuPDF; never invoke `msedge.exe`, `--headless`, `--user-data-dir`, or `assets/js/mermaid.min.js`.
- **Editorial diagrams are vector, never raster.** Studio and PDF both go through `diagram_dispatcher.render_mermaid_editorial_svg()`. A diagram SVG must have no `<script>`, `<foreignObject>`, `<marker>` or `dominant-baseline`, must use explicit `<polygon>` arrowheads and numeric baselines, must carry at most two accent elements, and must convert through `pymupdf.open(stream=…, filetype="svg")` with **0 raster images** and selectable text.
- **PDF diagram placement:** editorial fences are placed by the atomic single-cell table slot + `show_pdf_page` overlay (the heading and diagram share one row). `pymupdf.Story` rasterizes inline SVG, so never hand a diagram to Story. Legacy Mermaid PNG (`mermaid.ink` → `kroki.io` → styled code fallback) is only for unsupported/malformed blocks: one concise `[WARN]`, never fail the PDF on a diagram error.
- **The dedicated preset is frozen:** `Editorial Flowchart` keeps `yt-flowchart-json`, `MAX_NODES = 9`, `MAX_DIAGRAMS = 2`, its repair rules and the zero-plugin Obsidian hybrid `.md`.
- **`error.log`:** resolve at the portable root (never `_internal/`), create lazily on the first `[WARN]`/`[ERROR]`, sanitize every line, keep single-warning dedup.
- **On-demand audio sidecar:** `bin/ffmpeg.exe`/`bin/ffprobe.exe` are user state, never bundled; `.gitignore` and `scripts/package_portable.py` must keep rejecting them plus `data/audio_tmp/` and `data/stt_checkpoints/`. Duration comes from `ffmpeg -i` stderr (no ffprobe). Voice audio is mono 16 kHz/32 kbps and chunked at 25 min/18 MB with exact offsets.
- **Cloud STT:** four pure-REST adapters only (Gemini, Speechmatics, Deepgram, AssemblyAI) with zero new dependencies. STT settings are non-secret config; keys are write-only DPAPI entries `stt:<provider>` with `configured | missing | locked_other_pc | reusing_ai_profile` status. Checkpoints are atomic, credential-free, resume-skipping and deleted on completion; 429/5xx retries honor `Retry-After` and are bounded.
- **Tags are immutable:** never move, overwrite, or rebuild the `v1.14.0`/`v1.13.0`/`v1.12.0`/`v1.11.0`/`v1.10.0`/`v1.9.0`/`v1.8.1`/`v1.8.0`/`v1.7.0`/`v1.6.0`/`v1.5.1`/`v1.5.0`/`v1.4.0`/`v1.3.2`/`v1.3.1`/`v1.3.0`/`v1.2.1`/`v1.2`/`v1.1` tags or their release ZIPs; checksums must stay reproducible.

## 4. Commands (Windows 11)

Python is 3.12 via `py -3.12` (bare `python` is not on PATH).

```powershell
# Run the app
py -3.12 src/main.py

# Dev frontend (Vite) + PyWebView
cd frontend; npm run dev
py -3.12 src/web_app.py --dev-url http://localhost:5173

# Live smoke (real bridge, React probe)
py -3.12 src/web_app.py --smoke 3.5

# Compile + full backend suite (v1.14.0 baseline: 1020 tests)
py -3.12 -c "import glob, py_compile; [py_compile.compile(f, doraise=True) for f in glob.glob('src/*.py')]"
py -3.12 -m unittest discover -s tests -p "test*.py"

# Frontend checks / production bundle
cd frontend
npm run typecheck
npm run build

# Frozen package (mandatory release chain)
py -3.12 -m PyInstaller --noconfirm --clean YTTranscript.spec
py -3.12 scripts/package_portable.py
```

- External engine: `bin/yt-dlp.exe` — always an external swappable binary, never a Python import.
- `YTTranscript.spec` is the single source of truth for datas/hidden imports/exclusions.

## 5. Documentation map

- [`docs/HANDOFF.md`](docs/HANDOFF.md) — the v1.5.0 session handoff, consumed by the release and kept as a record. For a new session start from `docs/PROGRESS.md` and `ROADMAP.md`.
- [`ROADMAP.md`](ROADMAP.md) — **canonical** forward plan: released v1.14.0, the Cross-Platform & AI Hardening milestones (ADR 0014), the deferred backlog and the mandatory release chain. `docs/ROADMAP.md` is a historical pointer.
- [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) — task-oriented end-user guide with deterministic mock-bridge screenshots (`docs/screenshots/`).
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — shipped module map, data flow, render seam, PDF pipeline, bridge surface.
- `docs/PROGRESS.md` — authoritative stage history + "Resume here"; update at the end of every stage and on interruption.
- `docs/adr/` — 14 decision records; `0007` (Flowchart JSON engine), `0008` (18-skill suite + vector-native PDF), `0011` (v1.8 Audio & Meeting Engine), `0012` (Phase B local whisper.cpp; NIM gRPC Deferred), `0013` (Phase C live WASAPI recorder + dual-track pipeline) cover the diagram and audio engines, and `0014` (Cross-Platform Standalone Architecture) records the upcoming Android → Apple direction.
- [`docs/V1_8_IMPLEMENTATION_PLAN.md`](docs/V1_8_IMPLEMENTATION_PLAN.md) — v1.8.0 Phase A Stages 1–4 (all `[DONE]`; v1.8.0 released 2026-12-12).
- [`docs/MANUAL_QA_CHECKLIST.md`](docs/MANUAL_QA_CHECKLIST.md) — perpetual pre-release manual regression checklist (core v1.7.0 baseline + Audio & Meeting QA-1…QA-5 + Live Recorder QA-6 + clean-room portable smoke).
- `docs/plans/editorial-flowchart-engine.md` — working handoff for the diagram engine (v1.3 M1 → v1.4.0).
- `docs/V1_2_UI_INVENTORY.md` — zero-feature-loss contract for the Studio.
- `docs/IMPLEMENTATION_DECISIONS.md` — locked decisions.
- `docs/PRD_v1.1_AI_Summary.md`, `docs/portable_windows_11_youtube_transcript_downloader_prd.md` — normative specs (v1.0/v1.1 history).
- `CHANGELOG.md` — release records and checksums.
- `frontend/README.md` — frontend commands, bridge modes, audit URL params.

## 6. Workflow

1. Branch from `main` (`feat/phase-c-...`); never commit directly to a released tag.
2. Follow strict TDD (`red → green → refactor`), one stage per commit, verify `py_compile`, imports, tests, and frontend checks.
3. Keep the invariants in §3; update `docs/PROGRESS.md` with a "Resume here" line and keep `ROADMAP.md` current.
4. Before tagging, run the **mandatory release chain**: `npm run build` → PyInstaller (`YTTranscript.spec`) → `scripts/package_portable.py` → clean-room frozen `.exe` smoke (`--smoke 4.5 --smoke-out`) with exit `0`, `mode:"real"`, `ready:true`, the release `version`, `errors:[]`, portable `data/webview/`, and no `error.log`, then record the ZIP byte size and SHA-256 in `CHANGELOG.md`.
5. `origin` is configured; push `main` and the release tag only with the user's explicit approval.

## 7. Next tasks

See [`ROADMAP.md`](ROADMAP.md). **v1.14.0 is released** (Preset Packs, in-app User Guide launcher, Light hover contrast; backend **1020/1020**, frontend **156/156**, typecheck/build PASS, portable ZIP + clean-room smoke done; merge `3e26336`, tag `v1.14.0`). Next: Milestone 1 `v1.15.0` (repo hygiene, `SecretStore`/DPAPI hardening, shared catalogs, `PlatformCapabilities`) per ADR 0014, then Milestones 2–4. Deferred backlog retained: Phase B Slice B2 NVIDIA NIM Riva gRPC stays **Deferred** per ADR 0012 §7; manual Phase C hardware QA. Do not move the released tags.
