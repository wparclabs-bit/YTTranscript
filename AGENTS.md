# AGENTS.md — YTTranscript (post-v1.2)

Portable Windows 11 YouTube transcript + AI summary desktop app. This file is the first thing an agent should read; `docs/ROADMAP.md` is the approved forward plan.

## 1. Current architecture

- **Shell:** **PyWebView 6.2.1 (`edgechromium`) + React 18 / TypeScript / Tailwind** in `frontend/`.
- **Entry point:** `src/main.py` → `web_app.run(argv)` in `src/web_app.py`.
- **Bridge:** `src/ui_bridge.py` exposes the JS API via `window.pywebview.api`; the native window is kept private as `_window`.
- **Serving:** PyWebView's built-in local HTTP server (`http_server=True`) serves the bundled `frontend/dist`; keep this path unless you re-verify frozen mode.
- **Backend modules:** `config_manager`, `ytdlp_engine`, `caption_parser`, `exporters`, `summarizer`, `pdf_exporter`, `orchestration`, `library_index`, `prompt_manager`, `updater`, `error_log`, `secret_safety`.
- **Artifacts:** v1.2 is released on `main` (`tag v1.2`); `v1.1` is frozen (`tag v1.1` @ `c4116cd`).

## 2. Removed legacy code

- The v1.1 **CustomTkinter UI (`src/gui.py`) has been permanently removed** after the v1.2 merge.
- **Never recreate a Tkinter/CustomTkinter UI or import `customtkinter`/`tkinter`** in app code. Historical reference only: git tag `v1.1`.
- The v1.1 worker classes (`BatchWorker`, `SummaryWorker`, `UpdateWorker`) are gone; use `orchestration.py` + `ui_bridge.py`.
- `YTTranscript.spec` still excludes `tkinter`/`customtkinter` as a packaging guard; leave those exclusions.

## 3. Non-negotiable invariants

- **100% offline frontend:** zero CDN fonts/scripts/styles; Mermaid, fonts, and all assets are bundled in `frontend/dist`. No runtime network dependency for the UI.
- **Portable storage:** every writable path resolves from `app_root()` — next to `YTTranscript.exe` when frozen, repo root in dev. The WebView2 profile lives at `app_root()/data/webview/`. Never write to `%APPDATA%`, `LocalAppData`, `ProgramData`, or the registry.
- **Frozen asset resolution:** `app_root()` is the executable's folder; bundled static assets resolve from `sys._MEIPASS` (PyInstaller), with `_internal/frontend/dist` as the frozen fallback.
- **Secret safety:** never print, log, emit, or persist `ai_api_key`/bearer tokens/Notion tokens in `error.log`, `job_state`, `log` events, the console, or test fixtures. `data/config.json` and `data/prompts.json` stay out of Git.
- **Single-job lock:** one `JobController` lock shared by downloads, summaries, PDF export, meta-summary, transcription, sync and `yt-dlp` updates. Never run them concurrently.
- **Anti-429 protection:** process videos sequentially; hard cap 10 new videos per run; skip archived IDs; pass `--sleep-requests 1.5 --sleep-subtitles 5`; randomized 45–75 s inter-video cooldown; native/original captions only (manual first, then original automatic); on HTTP 429 pause the queue and notify — never tight-loop retry.
- **Zero heavy dependencies:** no `ffmpeg.exe`, Node.js, or Deno at runtime. Thumbnails are fetched over HTTP; `.webp` (Shorts) converts to `.jpg` with Pillow. Node/npm is dev/build tooling only.
- **Windows process rules:** network/subprocess work off the UI thread; `creationflags=subprocess.CREATE_NO_WINDOW` for `yt-dlp`; UTF-8 on all file and pipe I/O; sanitize `\ / : * ? " < > |` and stay under `MAX_PATH` (260 chars).
- **Pure-Python PDF:** render in-process with PyMuPDF (`fitz.Story`/`fitz.Archive`) and bundled Carlito fonts. Never invoke `msedge.exe`, `--headless`, `--user-data-dir`, or `assets/js/mermaid.min.js`.
- **Mermaid for PDF:** PNG only (`mermaid.ink` → `kroki.io` → styled code fallback), validate PNG magic bytes, one concise `[WARN]`, never fail the PDF on a diagram error.
- **`error.log`:** resolve at the portable root (never `_internal/`), create lazily on the first `[WARN]`/`[ERROR]`, sanitize every line, keep single-warning dedup.
- **Tags are immutable:** never move, overwrite, or rebuild `v1.1`/`v1.2` tags or their release ZIPs; checksums must stay reproducible.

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

# Compile + full backend suite
py -3.12 -c "import glob, py_compile; [py_compile.compile(f, doraise=True) for f in glob.glob('src/*.py')]"
py -3.12 -m unittest discover -s tests -p "test*.py"

# Frontend checks / production bundle
cd frontend
npm run typecheck
npm run build

# Frozen package
py -3.12 -m PyInstaller --noconfirm --clean YTTranscript.spec
py -3.12 scripts/package_portable.py
```

- External engine: `bin/yt-dlp.exe` — always an external swappable binary, never a Python import.
- `YTTranscript.spec` is the single source of truth for datas/hidden imports/exclusions.

## 5. Documentation map

- `docs/ROADMAP.md` — approved v1.3–v1.5 milestones and the milestone kickoff checklist. **v1.3 is next.**
- `docs/PROGRESS.md` — authoritative stage history + "Resume here"; update at the end of every stage and on interruption.
- `docs/V1_2_UI_INVENTORY.md` — zero-feature-loss contract for the Studio.
- `docs/IMPLEMENTATION_DECISIONS.md`, `docs/adr/` — locked decisions.
- `docs/PRD_v1.1_AI_Summary.md`, `docs/portable_windows_11_youtube_transcript_downloader_prd.md` — normative specs (v1.0/v1.1 history).
- `CHANGELOG.md` — release records and checksums.
- `frontend/README.md` — frontend commands, bridge modes, audit URL params.

## 6. Workflow

1. Branch from `main` (`feat/v1.3-...`); never commit directly to a released tag.
2. Follow strict TDD (`red → green → refactor`), one stage per commit, verify `py_compile`, imports, tests, and frontend checks.
3. Keep the invariants in §3; update `docs/PROGRESS.md` with a "Resume here" line.
4. Before tagging: rebuild `frontend/dist`, run PyInstaller + `scripts/package_portable.py`, and pass a clean-room frozen `.exe` smoke (`--smoke 4.5 --smoke-out`) with exit `0`, `mode:"real"`, `ready:true`, `errors:[]`, portable `data/webview/`, and no `error.log`.
5. Do not push without the user's explicit approval; no remote is configured by default.

## 7. Next tasks

See `docs/ROADMAP.md`. Start with **v1.3 — Studio Editing & Knowledge Search** (global search, inline Markdown editor, split view, Retry Failed Only, diagram SVG/PNG export), then v1.4 (audio fallback + meta-summary) and v1.5 (Obsidian/Notion sync, watched sources, update checker).
