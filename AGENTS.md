# AGENTS.md — Portable Windows 11 YouTube Transcript Downloader

## 1. Source of Truth & Build Workflow
- Follow `docs/portable_windows_11_youtube_transcript_downloader_prd.md` for all architecture, data schemas, UI layouts, and module specifications.
- Implement strictly in the 6-module sequence defined in the PRD. Verify syntax and imports after each module before moving to the next.

## 2. Environment & Commands (Windows 11)
- **Language:** Python 3.12 via the `py -3.12` launcher (`customtkinter`, `Pillow`, `requests`, `markdown`, `PyMuPDF`). Use `py -3.12 ...` for all checks/installs; bare `python` is not on PATH.
- **Run App:** `py -3.12 src/main.py`
- **External Engine:** `bin/yt-dlp.exe` (must remain an external swappable binary; never bundle into Python imports).
- **Package Portable Build:** `pyinstaller --noconfirm --clean YTTranscript.spec` (the spec is the single source of truth for datas/hiddenimports), then `py -3.12 scripts/package_portable.py` (copies `bin/`, `assets/fonts/`, `README.md`, creates fresh `data/` + `Output/`, audits exclusions, and writes the ZIP).

## 3. Non-Negotiable Guardrails
- **100% Portable Storage:** Resolve all base paths from `sys.executable` (when frozen) or the project root. **NEVER** write config, logs, caches, or outputs to `%APPDATA%`, `LocalAppData`, `ProgramData`, or the Windows Registry.
- **Zero Heavy Dependencies:** Do **NOT** require `ffmpeg.exe`, Node.js, or Deno. Fetch `.jpg` thumbnails directly via HTTP and convert `.webp` thumbnails (Shorts) to `.jpg` using `Pillow`.
- **Strict Anti-429 Protection:**
  - Process videos **sequentially** (1 worker thread; never parallelize video fetches).
  - Enforce the hard **10-video batch cap** and skip IDs already present in `data/archive.txt`.
  - Always pass `--sleep-requests 1.5 --sleep-subtitles 5` to `yt-dlp.exe`, plus a randomized inter-video cooldown (default `45–75s`).
  - **NEVER** pass language wildcards (`en.*`) or request auto-translated captions. Only fetch the video's native/original language (`manual` first, fallback to original `automatic_captions`).
  - On `HTTP Error 429`, immediately pause the queue and notify the user—never auto-retry in a tight loop.
- **Windows 11 Subprocess & UI Rules:**
  - Never block the CustomTkinter UI thread; run all network/subprocess tasks in `threading.Thread` and update widgets via `after()`.
  - Pass `creationflags=subprocess.CREATE_NO_WINDOW` on Windows when invoking `bin/yt-dlp.exe` so terminal windows do not flash on screen.
  - Enforce `encoding="utf-8"` on all file I/O and `subprocess` pipes.
  - Sanitize `\ / : * ? " < > |` from channel/video titles and keep full paths safely under Windows `MAX_PATH` (260 chars).

## 4. Documentation (all docs live in `docs/`)
- Index: `docs/README.md`
- Source spec: `docs/portable_windows_11_youtube_transcript_downloader_prd.md` (normative text preserved; header note links the decisions below)
- Locked decisions: `docs/IMPLEMENTATION_DECISIONS.md`; ADRs: `docs/adr/`
- Complete build plan: `docs/IMPLEMENTATION_PLAN.md`
- Progress tracker: `docs/PROGRESS.md` — update at the end of **every** stage and on any interruption; it contains the authoritative "Resume here" line.

## 5. v1.1 — `feat/AI-Summary` (additive; all v1.0 rules above still apply)
- **Source spec:** follow `docs/PRD_v1.1_AI_Summary.md` for all AI-summary architecture, schemas, UI and stage scope. The v1.0 PRD and the guardrails in sections 1–4 remain in force where v1.1 does not supersede them.
- **Output folder rules:** write new transcripts to `Output/<Channel>/Transcript/<YYYY-MM-DD - Title>.md`, summaries to `Output/<Channel>/Summary/<YYYY-MM-DD - Title [Tag]>.md` (+ optional `.pdf`), and keep thumbnails shared at `Output/<Channel>/assets/<video_id>.jpg` with `../assets/<video_id>.jpg` links from transcripts. Never move, rename or rewrite legacy v1.0 `Output/<Channel>/*.md` transcripts; they must stay discoverable and readable.
- **Secret safety:** NEVER print, log, or write `ai_api_key` to `error.log`, GUI logs, the console, or test fixtures. Keep `data/config.json` and `data/prompts.json` out of Git (see `.gitignore`); built-in prompt defaults live in code.
- **Single active job:** one job lock shared across downloads (Tab 1), AI summaries (Tab 3), and `yt-dlp` updates. Never run a summary or an update concurrently with a download.
- **Staged commit discipline:** implement one stage at a time (A → E), verify it (`py_compile`, imports, tests), commit only that stage's files, and stop for review. Do not jump ahead to future stages or touch modules belonging to a later stage.
- **Pure-Python PDF (approved pivot):** NEVER use `msedge.exe`, `--headless`, `--user-data-dir`, or `assets/js/mermaid.min.js` in `src/`, tests, spec or packaging. Render PDFs in-process with PyMuPDF (`fitz.Story` + `fitz.Archive`) and bundled Carlito TTFs.
- **PNG-only Mermaid:** request PNG from `mermaid.ink`, fall back to `POST https://kroki.io/mermaid/png`, then to a styled code block on timeout/HTTP error/invalid syntax. Validate PNG magic bytes; never use SVG (MuPDF loses `<foreignObject>` labels), never fail the PDF on a diagram error, and emit one concise `[WARN]` only.
- **`error.log` invariants:** resolve at the portable root (`Path(sys.executable).resolve().parent` frozen, else repo root), never inside `_internal/`; create lazily on first `[WARN]`/`[ERROR]` only (not at startup or on clean runs); pass every line through `_sanitize_error()` so API keys/bearer headers never leak; keep the single-warning dedup from `9db1f5e` / `65e7461`.
