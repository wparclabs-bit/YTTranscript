# Implementation Plan — Portable Windows 11 YouTube Transcript Downloader

**Status:** v1.0 plan final/agreed 2026-11-30 and fully delivered; v1.1 delivered and closed 2026-12-02; v1.2 planning on `feat/v1.2-ui-studio`. **Progress:** see [`PROGRESS.md`](PROGRESS.md). **Decisions:** see [`IMPLEMENTATION_DECISIONS.md`](IMPLEMENTATION_DECISIONS.md). **Specs:** [`portable_windows_11_youtube_transcript_downloader_prd.md`](portable_windows_11_youtube_transcript_downloader_prd.md) and [`PRD_v1.1_AI_Summary.md`](PRD_v1.1_AI_Summary.md).

The original stage contracts below are historical and are kept verbatim. Each stage ended with `py_compile` + import verification and a `PROGRESS.md` update; v1.2 stages follow the same discipline plus bridge/frontend tests.

---

## 1. Locked decisions (summary)

| Area | Decision |
|---|---|
| Files | 7 total: `main.py` entry + 6 modules; dependency-order build |
| Flags | Both `--sleep-requests 1.5` and `--sleep-subtitles 5` on every yt-dlp call |
| Metadata | Graceful fallbacks; skip only when no original-language track |
| Cookies | `--cookies` on all engine calls when configured |
| Provisioning | Install `customtkinter`, download + SHA-256-verify `bin/yt-dlp.exe` in Stage 0 |
| Deliverable | One movable folder `YTTranscript/`; dev base = repo root |
| Pause | Deferred: finish current video, then pause before the next |
| Subtitles | One request with `--sub-format json3/vtt`; prefer `.json3` |
| Collision | Atomic overwrite via `.tmp` + `os.replace` |
| Archive | Still append when `use_archive = false` |
| Settings | Snapshotted at batch Start |
| Thumbnails | Best-effort; never block export or archive |
| Chapters | `[start, next_start)` windows with full coverage |
| Limits | Clamp inverted cooldowns; hard cap 10 regardless of config |
| Input | Dedupe → expand → archive-filter → cap |
| Design | taste-skill `software` deal → HTML mock + `GATE: PASS` → tokens into `gui.py` → screenshot check |
| Docs | Documentation-first; ADRs in `docs/adr/`; progress in `docs/PROGRESS.md` |

**Correction:** archive append happens once `.md` succeeds; a failed thumbnail does not block it. `.txt` and `.srt` exports were removed in a post-release change — see `IMPLEMENTATION_DECISIONS.md` Round 7.

---

## 2. Environment facts (verified 2026-12-02)

- Python 3.12.9 via `py -3.12` (bare `python` is not on PATH); PyInstaller 6.22.0 installed.
- Pillow ✓, requests ✓, markdown ✓, PyMuPDF ✓, customtkinter ✓ (all installed in Stage 0/v1.1).
- Node **24.20.0**, npm **11.14.1** ✓ (dev/build only); WebView2 Runtime and Edge **158.0.4370.45** installed; `pywebview` and `pythonnet` **not installed** yet.
- `bin/yt-dlp.exe` present and SHA-256-verified; updater verifies future replacements.
- `D:\WingAI\Projects\YT-Transcript` **is** a git repo: `main` frozen at `c4116cd` with annotated tag `v1.1`; v1.2 branch `feat/v1.2-ui-studio`. No remote configured.

---

## 3. Target layout

```text
Dev repo (unchanged):
D:\WingAI\Projects\YT-Transcript\
├── AGENTS.md
├── docs/
├── src/            ← the 7 files
├── bin/yt-dlp.exe
├── data/{config.json, archive.txt, error.log, temp/}
├── Output/
└── .taste-skill/   ← dev-only design tooling + HTML mock (excluded from package)

Deliverable — dist/YTTranscript/ (copy / move / zip / email):
YTTranscript/
├── YTTranscript.exe
├── bin/yt-dlp.exe
├── data/{config.json, archive.txt, error.log}
├── Output/{Channel}/...
└── assets/fonts/*.ttf
```

Root resolution: `Path(sys.executable).parent` when frozen, else `Path(__file__).resolve().parents[1]`. Never `os.getcwd()`, `%APPDATA%`, `LocalAppData`, `ProgramData`, or the registry.

---

## 4. Stages

### Stage 0 — Setup + design spec
- Install `customtkinter` into Python 3.12.
- Create `bin/`, `data/`, `Output/`, `.taste-skill/`.
- Download latest official Windows x64 `yt-dlp.exe`; verify SHA-256 against published `SHA2-256SUMS`.
- Install taste-skill as dev-only tooling; run `deal --page software`; take the first palette/pairing (no violet); build HTML mock of both tabs; run `copy-lint`, `consistency.mjs`, `gate.mjs` until `GATE: PASS`. Save tokens to `.taste-skill/tokens.json`.
- **Verify:** SHA match, `GATE: PASS`, `import customtkinter`.

### Stage 1 — `config_manager.py`
- `app_root()` and path constants: `bin_dir`, `data_dir`, `output_dir`, `temp_dir`, `config_path`, `archive_path`, `error_log_path`; create dirs.
- `load_config()` / `save_config()`: defaults, corruption repair, cooldown clamp, hard cap 10.
- `read_archive()` → `set[str]`; `append_archive(video_id)`.
- `log_error(video_id, message)`: UTF-8 append, `[YYYY-MM-DD HH:MM:SS] [ERROR] [id] msg`.
- **Verify:** `py_compile`, import, write/read/repair round-trip in a temp folder.

### Stage 2 — `ytdlp_engine.py`
- `run_ytdlp(args, cancel_event, on_stderr)` → `(rc, stdout, stderr)`: `Popen` with `creationflags=subprocess.CREATE_NO_WINDOW`, UTF-8 text pipes, both sleep flags, optional `--cookies`, registered handle for cancel.
- 429 detection: case-insensitive stderr `429|Too Many Requests` → circuit-breaker signal.
- `extract_video_ids(text)`: watch / youtu.be / shorts / live URLs; dedupe first-seen; malformed logged.
- `expand_playlists(urls, archive, cap)`: `--flat-playlist --dump-single-json`; archive filter; cap 10. Pass `--no-playlist` for `watch?v=` URLs even with `&list=`; expand only `/playlist?list=` and channel URLs.
- Caption discovery: glob `data/temp/{id}/*.json3` first, then `*.vtt`, since yt-dlp appends the language suffix.
- `fetch_metadata(video_id)`: `--skip-download --dump-json`; parse JSON.
- `select_caption_track(metadata)`: `metadata['language']` → `*-orig` in `automatic_captions` → plain auto; manual first; no wildcards/translations; returns `(lang, source, write_flag, sub_langs)`.
- `download_captions(video_id, lang, source, temp_dir)`: one call with `--write-subs`/`--write-auto-subs`, `--sub-langs`, `--sub-format json3/vtt`.
- `cancel()`: terminate/kill active child, remove incomplete temp dir.
- **Verify:** `py_compile`, import, ID extraction unit checks, `--version` subprocess call.

### Stage 3 — `caption_parser.py`
- `parse_json3(path)`, `parse_vtt(path)` (strip `WEBVTT`/`Kind:`/`Language:`, cue numbers, inline tags; longest suffix/prefix overlap dedup) → `Cue{start_sec, end_sec, text}`.
- `strip_non_speech(text, enabled)`: PRD §5.3 regex, case-insensitive, normalize spaces.
- `build_paragraphs(cues, chapters, cfg)`: chapter windows `[start, next_start)`; pause from `paragraph_pause_sec`; 280-char terminal-punctuation cap; 550-char hard cap.
- `format_clock(sec)`, `format_duration(sec)`, `slugify(text)`.
- **Verify:** `py_compile`, import, fixture parse with a hand-written json3 + rolling VTT sample.

### Stage 4 — `exporters.py`
- `sanitize_component(name)`: strip `\ / : * ? " < > |` and control chars; collapse whitespace; strip trailing dots/spaces; guard reserved device names; cap 100 chars.
- `format_date(upload_date, fallback=today)`.
- `download_thumbnail(metadata, video_id, dest)`: best-effort `requests.get(timeout=15)` → Pillow `convert("RGB")` → JPEG quality 90; webp handled; on failure log and return `False`.
- `render_markdown(...)` only — rich Clean Reader format with frontmatter, TOC when chapters exist, optional thumbnail line, and clickable `[MM:SS]` links, plus a final `## Verbatim Transcript` section with one line-by-line `[MM:SS] text` cue per parsed caption (Round 8). `.txt` and `.srt` renderers were removed in Round 7.
- `write_all(...)`: atomic write of the single `.md` file; then archive append; then optional thumbnail; then temp cleanup.
- **Verify:** `py_compile`, import, fixture rendering + filename sanitization cases.

### Stage 5 — `updater.py`
- `local_version()` via `bin/yt-dlp.exe --version`; `fetch_latest()` via GitHub Releases API; tuple compare.
- Download `yt-dlp.exe.new` + `SHA2-256SUMS`; parse the `yt-dlp.exe` line; `hashlib.sha256` verify.
- `os.replace` atomic swap; delete `.new` and abort on mismatch.
- **Verify:** `py_compile`, import, hash-check with a known fixture.

### Stage 6 — `gui.py`
- `CTkTabview`: Download Queue / Settings & Maintenance, per PRD §7 wireframe.
- Tokens from `.taste-skill/tokens.json`, bundled local TTFs, 8px grid, equal edges, one dominant Start Batch; Pause/Cancel/Open Output quiet.
- `BatchWorker(threading.Thread)`: settings snapshot; PRD §4.2 state machine; deferred-pause flag; cancel `Event`; 1-second countdown; all widget writes via `root.after(0, cb)`.
- Activity log UI-only; errors also to `error.log`; summary = succeeded/skipped/failed.
- `WM_DELETE_WINDOW` → cancel + kill child + temp cleanup.
- **Verify:** `py_compile`, import, launch window without network calls.

### Stage 7 — `main.py`
- Register `assets/fonts/*.ttf` via `ctypes.windll.gdi32.AddFontResourceExW(str(path), 0x10, 0)` (`FR_PRIVATE`) before CustomTkinter init; resolve the folder via `app_root()`.
- DPI awareness (`windll.shcore.SetProcessDpiAwareness(2)`, fallback `SetProcessDPIAware`).
- Top-level exception guard → `error.log`; `App().mainloop()`.
- **Verify:** `py_compile`, `python src/main.py` launches.

### Stage 8 — Package
- `pyinstaller --noconfirm --clean --onedir --windowed --name YTTranscript --collect-all customtkinter --paths src --exclude-module numpy src/main.py`
- Run `python scripts/package_portable.py` — this reproducible script copies `bin/yt-dlp.exe`, `assets/fonts/*.ttf`, and the root `README.md` into `dist/YTTranscript/`, creates fresh `data/` and `Output/`, audits exclusions, and writes the ZIP.
- Exclude `src/`, `docs/`, `.taste-skill/`, `build/`, `__pycache__`, `.pyc`.
- **Verify:** packaged folder listing matches the target layout exactly; ZIP contains `YTTranscript/README.md` and passes `testzip()`.

### Stage 9 — Final verification
- All modules compile and import.
- HTML design mock `GATE: PASS`.
- One-video smoke test (network + verified yt-dlp).
- Real app screenshots at ~1100×720 and 1440×900 reviewed against the taste checklist.
- Confirm no writes outside the portable folder.

---

## 5. Module contracts (quick reference)

| File | Public surface |
|---|---|
| `config_manager.py` | `app_root`, paths, `load_config`, `save_config`, `read_archive`, `append_archive`, `log_error` |
| `ytdlp_engine.py` | `run_ytdlp`, `extract_video_ids`, `expand_playlists`, `fetch_metadata`, `select_caption_track`, `download_captions`, `cancel` |
| `caption_parser.py` | `parse_json3`, `parse_vtt`, `strip_non_speech`, `build_paragraphs`, `format_clock`, `format_duration`, `slugify` |
| `exporters.py` | `sanitize_component`, `format_date`, `download_thumbnail`, `render_markdown` (rich + verbatim sections), `write_all` |
| `updater.py` | `local_version`, `fetch_latest`, `verify_and_replace` |
| `gui.py` | `App`, `BatchWorker` |
| `main.py` | `main()` with DPI awareness and exception guard |

---

## 6. Explicit exclusions

- No ffmpeg, Node, or Deno inside the app.
- No writes to `%APPDATA%`, `LocalAppData`, `ProgramData`, or registry.
- No parallel video fetches; no language wildcards; no auto-translated captions; no tight retry loop on 429.
- No UI-thread blocking; no CMD window flashes (`CREATE_NO_WINDOW`).
- No editing taste-skill's own kit files to clear a check.

---

## 7. v1.1 delivery summary (closed 2026-12-02)

The v1.1 work extended the v1.0 plan with AI summaries and a pure-Python PDF pipeline. Delivered modules beyond the original seven: `summarizer.py`, `prompt_manager.py`, `orchestration.py`, `pdf_exporter.py`, `secret_safety.py`, `error_log.py`. Final state: `main` at `c4116cd`, annotated tag `v1.1`, **97/97 tests PASS**, artifact `dist/YTTranscript-v1.1-Portable-win64.zip` (73,177,722 bytes, SHA-256 `c8cf84dcad9060e07ca2a4d97a20a17c9606d4882460a80642ea53e938bffbb3`). See `PROGRESS.md` and `CHANGELOG.md` for the full history.

## 8. v1.2 planned phases (PyWebView + React shell)

Branch `feat/v1.2-ui-studio`, cut from tag `v1.1`. Baseline contract: [`V1_2_UI_INVENTORY.md`](V1_2_UI_INVENTORY.md).

1. **Bridge design (V2-1):** define `window.pywebview.api` methods over the existing `src/` functions; keep all guardrails (portable paths, one-job lock, secret scrubbing, anti-429, native captions, lazy `error.log`).
2. **Frontend scaffold (V2-2):** React app (dev via Node/npm) covering all three tabs and the full control inventory; design tokens carried over from `.taste-skill/tokens.json`.
3. **Parity & regression (V2-3):** bridge/frontend tests plus the frozen 97/97 backend suite; verify every config key, preset, output path and cancellation path.
4. **Packaging (V2-4):** PyInstaller spec embeds the built frontend; WebView2 runtime stays a system-installed dev target, never bundled; produce a separate v1.2 portable ZIP without touching `v1.1`.
