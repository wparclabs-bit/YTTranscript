# v1.2 UI Inventory — Zero-Feature-Loss Baseline

**Status:** accepted baseline (2026-12-02). **Branch:** `feat/v1.2-ui-studio`, cut from frozen `v1.1` (`main` at `c4116cd`). This branch is the home of all v1.2 preparation; `main` and tag `v1.1` stay untouched.
**Purpose:** exhaustive inventory of the v1.1 CustomTkinter surface so the PyWebView + React redesign preserves every user-facing control, setting, workflow and backend entry point.
**Related docs:** [`PROGRESS.md`](PROGRESS.md) (stage status + resume), [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) §8 (v1.2 phases), [`IMPLEMENTATION_DECISIONS.md`](IMPLEMENTATION_DECISIONS.md) (v1.2 direction), [`../AGENTS.md`](../AGENTS.md) §6 (branch guardrails).

---

## 1. Current GUI framework & entry files

- **Framework:** CustomTkinter (`customtkinter` + `tkinter`, imports at `src/gui.py:19-22`). Three tabs inside `ctk.CTkTabview`; `ctk.CTkScrollableFrame` for Settings.
- **Entry point:** `src/main.py` → `enable_dpi_awareness()`, `register_portable_fonts()` (Windows `AddFontResourceExW` for the six bundled TTFs), `App().mainloop()`. Frozen via `YTTranscript.spec` to `YTTranscript.exe`.
- **Main window class:** `gui.App(ctk.CTk)` (`src/gui.py:360`), `minsize(960, 640)`, title `YT Transcript Downloader (Portable) v1.1`.
- **Threading rule:** all network/subprocess work runs in `threading.Thread` (`BatchWorker`, `SummaryWorker`, update/test/fetch threads); widgets are touched only on the main thread via `App.schedule()` → `after(0, callback)`, with a 100 ms queue pump.
- **Design tokens:** `.taste-skill/tokens.json` (walnut-tan palette, Host Grotesk / JetBrains Mono), with in-code `DEFAULT_TOKENS` fallback.
- **Keyboard shortcuts:** **none** are bound anywhere in v1.1 (`grep` for `bind`/accelerators returns no UI bindings). Window close goes through `WM_DELETE_WINDOW → App.on_close()`, which sets both cancel events, cancels our own `after()` IDs, then `quit()` + `destroy()`.

---

## 2. User-facing controls by tab

### Header
- Static title label; dynamic `yt-dlp: <version>` label (from `updater.local_version()`).

### Tab 1 — Download Queue
| Control | Type | Handler / behavior |
|---|---|---|
| YouTube URLs | `CTkTextbox` (multiline) | Accepts video URLs/IDs, Shorts, playlists, channels; hard cap 10 new per run |
| Paste Clipboard | secondary button | `on_paste()` → `clipboard_get()` appended to URL box |
| Load .txt File | secondary button | `on_load_file()` → `filedialog.askopenfilename` (UTF-8) |
| Clear | secondary button | `on_clear()` empties URL box |
| Detected: N / 10 max | label | `extract_video_ids()` + `extract_container_urls()`, deduped, capped |
| Start Batch | primary button | `on_start()` → job lock `"download"`, `_apply_settings()`, `resolve_queue()`, `BatchWorker` |
| Pause / Resume | secondary button | `on_pause()` toggles `pause_event`; finishes active video first |
| Cancel | secondary button | `on_cancel()` sets cancel event + `ytdlp_engine.cancel()` |
| Open Output Folder | secondary button | `on_open_output()` → `os.startfile(resolve_output_dir(config))` |
| Auto-Summarize | `CTkCheckBox` (`ai_auto_summarize`) | Runs AI summary inside each post-download cooldown window |
| Preset | `CTkOptionMenu` | Sets `ai_selected_preset`; logs selection in Activity Log |
| Status / Batch labels | labels | `Status: ...`, `Batch: n / n` |
| Progress bar | `CTkProgressBar` | 0–1 batch progress |
| Activity Log | disabled `CTkTextbox` | Scrolling OK/WARN/ERROR/AI log lines |

### Tab 2 — Settings & Maintenance (scrollable)
| Group | Control | Config key / behavior |
|---|---|---|
| Anti-429 Cooldown | Min Cooldown (sec) entry | `cooldown_min_sec` (≥1, clamped to max) |
| | Max Cooldown (sec) entry | `cooldown_max_sec` (≥1) |
| Transcript & Archive | Skip already downloaded videos checkbox | `use_archive` |
| | Archived: N videos label | `read_archive()` count |
| | Open archive.txt button | `os.startfile(ARCHIVE_PATH)` |
| | Clear Archive button | Truncates `data/archive.txt` |
| | Strip [Music] and [Applause] cues checkbox | `strip_non_speech` |
| | Paragraph pause (sec) entry | `paragraph_pause_sec` (float ≥0) |
| Optional Auth | Cookies Path entry | `cookies_path` |
| | Browse / Clear buttons | Choose or blank a `cookies.txt` |
| Engine Maintenance | Current Version label | `updater.local_version()` |
| | Check & Update yt-dlp.exe button | Job lock `"update"` → `updater.verify_and_replace()` with checksum verification |
| | Status label | Update progress/result |
| AI Provider & Export | API Base URL entry | `ai_api_base_url` (OpenAI/OpenRouter/Gemini/Ollama/LM Studio) |
| | API Key entry (masked) + Show/Hide button | `ai_api_key`; never logged (scrubbed) |
| | Model editable combobox + Fetch Models button | `ai_model`; `summarizer.fetch_models()` populates values |
| | Chunk Char Limit entry | `ai_chunk_char_limit` (8,000–120,000, clamped) |
| | Test Connection button | `summarizer.test_connection()` in background thread |
| | Save AI Settings button | Explicit `_apply_settings()` + `save_config()` |
| | Connection status label | `Status: Not tested. / Testing... / ...` |
| | Also export PDF checkbox | `ai_export_pdf` |

Settings are snapshotted into a config dict when Start Batch / Generate / Test / Fetch is pressed; `_apply_settings()` persists every config key at once and rewrites the normalized chunk limit back into the entry.

### Tab 3 — AI Summary
| Control | Handler / behavior |
|---|---|
| Select File(s) button | `filedialog.askopenfilenames` (`*.md`), updates `ai_selection` |
| Select Folder button | `filedialog.askdirectory`, recursive `discover_transcripts()` |
| “N transcript(s) selected” label + per-file discovery lines in AI log | `_refresh_ai_selection()` |
| Preset `CTkOptionMenu` | `on_ai_preset()` replaces prompt textbox with that preset's system prompt |
| Prompt `CTkTextbox` | Editable; unsaved edits are passed through to summarization |
| Save Prompt button | `prompt_manager.update_preset(..., system_prompt=...)` (sets `customized=True`) |
| Reset Default button | `prompt_manager.reset_preset(id)` and reload textbox |
| Overwrite existing checkbox | `ai_overwrite_existing` |
| Generate Summary button | Job lock `"summary"` → `SummaryWorker` → `summarize_paths()` + optional PDF |
| Stop button | Sets `ai_cancel_event`; stops after current chunk |
| Status label / progress bar | Succeeded / Skipped / Failed / Cancelled counts |
| AI Activity Log | Scrolling log lines |

**Presets (5):** `exhaustive` (Exhaustive Analyst), `brief` (Executive Brief), `study` (Deep Study Notes), `sop` (Actionable SOP / Playbook), `custom` (Custom Prompt). Built-ins live in code (`prompt_manager.DEFAULT_PRESETS`, `BUILTIN_PROMPTS_VERSION = 3`); user edits live in `data/prompts.json`.

---

## 3. Config schema, files & output layout

`data/config.json` keys (from `config_manager.DEFAULT_CONFIG`):

| Key | Default | Notes |
|---|---|---|
| `cooldown_min_sec` / `cooldown_max_sec` | `45` / `75` | randomized inter-video cooldown |
| `max_batch_size` | `10` | hard cap `HARD_MAX_BATCH = 10` |
| `use_archive` | `True` | skip IDs in `archive.txt` |
| `cookies_path` | `""` | optional `cookies.txt` |
| `output_dir` | `"Output"` | resolved relative to app root |
| `strip_non_speech` | `True` | drop `[Music]` / `[Applause]` cues |
| `paragraph_pause_sec` | `1.5` | caption paragraph break |
| `ai_auto_summarize` | `False` | legacy `ai_summary_enabled` migrated |
| `ai_api_base_url` | `https://api.openai.com/v1` | legacy `ai_api_endpoint` migrated |
| `ai_api_key` | `""` | may be empty for local servers; never logged |
| `ai_model` | `gpt-4o-mini` | editable |
| `ai_selected_preset` | `exhaustive` | one of the 5 IDs |
| `ai_chunk_char_limit` | `30000` | 8k–120k |
| `ai_export_pdf` | `True` | v1.1 PDF output |
| `ai_overwrite_existing` | `False` | summary overwrite |

Other portable paths: `data/prompts.json` (`{"version":1,"builtin_version":3,"presets":[...]}`), `data/archive.txt` (one 11-char video ID per line), `data/temp/<video_id>/` (caption workspace, cleaned after use), and `error.log` at the **portable root** (lazy, secret-scrubbed).

Output layout: `Output/<Channel>/Transcript/<YYYY-MM-DD - Title>.md`, `Output/<Channel>/Summary/<YYYY-MM-DD - Title [Tag]>.md` (+ optional `.pdf`), shared thumbnails in `Output/<Channel>/assets/<video_id>.jpg`; legacy v1.0 `Output/<Channel>/*.md` stays readable/discoverable.

---

## 4. Workflows that must survive the redesign

1. **Queue → download:** paste/load URLs → extract video IDs and container URLs → expand playlists → drop archived IDs → cap at 10 → sequential `yt-dlp` fetches with `--sleep-requests 1.5 --sleep-subtitles 5`, native-language captions only, randomized 45–75 s cooldown, pause/cancel support, `CREATE_NO_WINDOW`, no `ffmpeg`.
2. **Caption → transcript:** VTT/json3 parse, non-speech stripping, paragraph grouping (pause/chapters), YAML-frontmatter Markdown with `[MM:SS]` jump links and `../assets/<video_id>.jpg` thumbnail, atomic write, archive append.
3. **Auto-summarize:** inside each cooldown window, `orchestration.run_post_download_ai()` summarizes the fresh transcript and optionally exports PDF; failures isolate to one `[WARN]`.
4. **Manual summarize:** file/folder discovery → preset prompt (with unsaved-edit pass-through) → Map-Reduce with the two-rule output language policy (Indonesian → Indonesian, otherwise English) → `Output/<Channel>/Summary/...` → optional PyMuPDF PDF with Mermaid PNG cards and one-shot LLM repair.
5. **Maintenance:** yt-dlp version check and checksum-verified self-update; API connection test; remote model fetch; preset save/reset.
6. **Single active job:** one `JobController` lock shared by download / summary / update; connection test and model fetch reject while any job is active; all UI updates marshalled to the main thread.

---

## 5. Backend surface for the PyWebView bridge

All modules live in `src/` and are importable from the frozen bundle. Suggested bridge namespaces:

### `config` — `src/config_manager.py`
- `load_config() -> tuple[dict, list[str]]`, `save_config(config) -> dict`, `normalize_config(raw)`, `resolve_output_dir(config) -> Path`
- `read_archive() -> set[str]`, `append_archive(video_id) -> bool`, `cleanup_temp(video_id=None)`, `app_root()`, `is_frozen()`

### `queue` / `transcription` — `src/ytdlp_engine.py`, `src/caption_parser.py`, `src/exporters.py`
- `extract_video_ids(text)`, `extract_container_urls(text)`, `expand_playlists(urls, *, archive=None, cap=10, cookies_path="", on_status=None)`, `resolve_queue(text, *, use_archive=True, cap=10, cookies_path="", on_status=None)`
- `fetch_metadata(video_id, *, cookies_path="", on_status=None)`, `detect_language(info)`, `select_caption_track(info)`, `download_captions(video_id, track, *, temp_dir=None, cookies_path="", on_status=None)`, `run_ytdlp(args, *, video_id="", cwd=None, on_status=None)`, `cancel()`, `discard_temp(video_id)`
- `parse_caption_file(path)`, `strip_non_speech(text, enabled=True)`, `chapter_buckets(chapters)`, `build_paragraphs(cues, chapters, config=None)`, `jump_url(video_id, start_sec)`
- `write_all(metadata, cues, grouped, config, video_id, *, track=None, output_root=None)`, `download_thumbnail(metadata, video_id, dest_dir)`, `discover_transcripts(source) -> list[Path]`, `build_transcript_path(...)`, `build_summary_path(...)`

### `summary` — `src/summarizer.py`, `src/orchestration.py`
- `summarize_file(...)`, `summarize_paths(...)`, `parse_transcript_markdown(path)`, `chunk_text(text, limit)`
- `test_connection(base_url, api_key, model, timeout=..., *, cancel_event=None) -> ConnectionTestResult`
- `fetch_models(base_url, api_key="", timeout=...) -> FetchModelsResult`, `repair_mermaid(source, error, config)`
- `JobController` (`try_acquire`, `release`, `is_active`, `active_job`, `scope`), `run_post_download_ai(...)`, `effective_custom_prompt(text, saved_prompt)`, `scrub(message, config)`, `coerce_chunk_limit(value)`

### `presets` — `src/prompt_manager.py`
- `default_presets()`, `load_presets()`, `save_presets(presets)`, `get_preset(id)`, `update_preset(id, *, name=None, file_tag=None, system_prompt=None)`, `reset_preset(id)`, `reset_all_presets()`

### `pdf` — `src/pdf_exporter.py`
- `export_markdown_to_pdf(md_path, pdf_path=None, timeout=60, log_cb=None, repair_fn=None) -> PdfExportResult`
- `fetch_mermaid_png(source, *, http_get=None, http_post=None, repair_fn=None)`, `compose_diagram_card_png(png_bytes, title)`, `sanitize_mermaid_source(source)`

### `shell` — currently inline in `gui.py` (needs an explicit bridge method)
- Open output folder: `os.startfile(resolve_output_dir(config))`
- Open `data/archive.txt`: `os.startfile(ARCHIVE_PATH)`
- File/folder pickers: `tkinter.filedialog.askopenfilename(s)`, `askdirectory`
- **New bridge equivalents required** (e.g. `shell.openPath(path)`, `shell.showInFolder(path)`, `shell.pickFiles(filter)`, `shell.pickFolder()`).

### `maintenance` — `src/updater.py`, `src/secret_safety.py`, `src/error_log.py`
- `local_version()`, `verify_and_replace(on_status=None) -> dict`
- `sanitize(text, api_key="")`, `record_warn(message, video_id="-", api_key="")`, `record_error(...)`, `log_path()`

---

## 6. Local environment check (2026-12-02, this machine)

| Component | Status |
|---|---|
| Python | `3.12.9` (`py -3.12`) |
| Node.js | **v24.20.0** |
| npm | **11.14.1** |
| `pywebview` / `webview` module | **not installed** |
| `pythonnet` / `clr` module | **not installed** |
| WebView2 Runtime | **158.0.4370.45** at `C:\Program Files (x86)\Microsoft\EdgeWebView\Application` |
| Microsoft Edge | **158.0.4370.45** at `C:\Program Files (x86)\Microsoft\Edge\Application` |
| PyInstaller | `6.22.0` |
| CustomTkinter | installed (v1.1 runtime) |

Note: WebView2 runtime is present, so `pywebview` can use the installed Edge Chromium once added to the dev environment and the PyInstaller spec. No Node-side project exists yet; Node/npm are available for a React frontend scaffold.

---

## 7. Zero-feature-loss checklist for v1.2

**Status: all items verified through Stage 4** (2026-12-02): frozen `.exe` clean-room smoke passed with the real bridge; 118/118 Python tests.

- [x] All three tabs and every control/button above have a React equivalent.
- [x] 16 config keys preserved, including legacy key migration and clamp semantics.
- [x] 5 presets, custom edits, `customized` flag and versioned built-in refresh preserved.
- [x] Hard 10-video cap, archive skip, sequential workers, cooldown, pause/cancel, anti-429 flags.
- [x] Native-language caption selection only; no auto-translation or `en.*` wildcards.
- [x] Legacy v1.0 transcript discovery remains readable.
- [x] Output/`Summary`/`Transcript`/`assets` paths and thumbnails unchanged.
- [x] Single-job lock shared across download, summary, update; test/fetch gated on it.
- [x] Secret scrubbing, lazy portable-root `error.log`, one-warning dedup.
- [x] PDF pipeline: PyMuPDF only, PNG Mermaid, atomic cards, one-shot repair, no Edge/subprocess/browser JS.
- [x] No `%APPDATA%`, registry, `ffmpeg`, Node.js or Deno runtime dependency in the shipped app.
- [x] Rebuild and re-verify `dist/YTTranscript-v1.1-Portable-win64.zip` remains the frozen baseline; v1.2 ships a separate artifact.
