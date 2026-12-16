# ARCHITECTURE - YTTranscript (v1.14.0)

**Status:** v1.14.0 released (merge `3e26336` on `main`, tagged `v1.14.0`, 2026-12-15; Preset Packs, in-app User Guide launcher, Light hover contrast). v1.13.0 (token usage tracking + Meta-Summary discoverability, `main` @ `64a88cb`, tagged `v1.13.0`, 2026-12-14), v1.12.0 (dual-language UI), v1.11.0 (multi-video Meta-Summary), v1.10.0 (UI/UX overhaul) and v1.9.0 (Phase C live recorder) are the preceding releases. The next track is Milestone 1 (`v1.15.0` contracts) under [ADR 0014](adr/0014-cross-platform-standalone-architecture.md) — see §18. End-user workflows are documented in [`USER_GUIDE.md`](USER_GUIDE.md); the forward plan lives in
[`../ROADMAP.md`](../ROADMAP.md); decisions live in [`adr/`](adr/); stage
history in [`PROGRESS.md`](PROGRESS.md).

---

## 1. Runtime shape

```
YTTranscript.exe (PyInstaller onedir)
├── src/main.py            entry point → web_app.run(argv)
├── src/web_app.py         PyWebView window, loopback static server, smoke probe
├── src/ui_bridge.py       UiBridge — every JS ↔ Python call
├── src/*.py               pure-Python backend (no Node, no browser; ffmpeg is optional)
├── _internal/frontend/dist   built React Studio (offline, no CDN)
├── assets/fonts/*.ttf     Host Grotesk, Carlito ×4, JetBrains Mono
├── bin/yt-dlp.exe         external, swappable engine
├── bin/ffmpeg.exe         OPTIONAL on-demand audio sidecar (ADR 0011, never bundled)
└── data/ Output/          portable writable state (never %APPDATA%, never the registry)
```

- **Shell:** PyWebView 6.2.1 (`edgechromium`) + React 18 / TypeScript / Tailwind + `@radix-ui/react-select`. UI primitives (`Select` with empty-value sentinel, `Checkbox`, accessible `Modal`, `Toggle`, `Badge`) live in `frontend/src/components/ui.tsx`; pure helpers in `frontend/src/lib/selectState.ts` / `a11yState.ts`; Settings sections in `frontend/src/views/settings/`; fonts are self-hosted (Doppio One display at weight 400 only, Fog Sans body, JetBrains Mono numbers).
- **Bridge:** `window.pywebview.api` is the `UiBridge` instance; the native window stays private as
  `_window`. Events (`job_state`, `log`, `library_updated`) are pushed through `UiBridge.emit`.
- **Storage:** everything resolves from `config_manager.app_root()` — next to `YTTranscript.exe`
  when frozen, the repo root in dev. Bundled read-only assets resolve from `sys._MEIPASS`.

---

## 2. Module map

### Shell & infrastructure

| Module | Responsibility |
|---|---|
| `src/main.py` | Entry point, DPI awareness, private font registration, crash guard |
| `src/web_app.py` | Window creation, loopback static server for `frontend/dist`, WebView2 profile at `data/webview/`, `--smoke` / `--dev-url` probes |
| `src/ui_bridge.py` | The whole public API surface (see §6), job spawning, stage/event emission |
| `src/config_manager.py` | `app_root()`, config schema + normalisation, `atomic_write_text`, archive, prompt/archive paths, temp cleanup |
| `src/orchestration.py` | `JobController` single-job lock, cooldown windows, `run_post_download_ai`; **v1.8.0 Stage 3:** `transcribe_video_fallback`, `transcribe_media_source`, `run_media_pipeline` |
| `src/error_log.py` / `src/secret_safety.py` | Lazy, scrubbed `error.log`; API-key redaction used by every logger |

### Ingestion

| Module | Responsibility |
|---|---|
| `src/ytdlp_engine.py` | URL/playlist parsing, metadata, caption-track selection (manual → original automatic), `yt-dlp` invocation with anti-429 flags |
| `src/audio_engine.py` | **v1.8.0 Stage 1 (ADR 0011):** on-demand `bin/ffmpeg.exe` sidecar (portable-first, PATH fallback, mirror download, ZipSlip guard, atomic replace), `ffmpeg -i` duration parsing (no ffprobe), voice-only mono 16 kHz extraction, long-meeting chunk splitting with exact offsets, temp-workspace cleanup |
| `src/stt_engine.py` | **v1.8.0 Stage 2 (ADR 0011):** four pure-REST cloud STT adapters (Gemini inline/Files API/direct YouTube, Speechmatics batch v2, Deepgram nova-3 with utterance merging, AssemblyAI universal-2), uniform timestamped speaker segments/markdown, `Retry-After`/5xx backoff, inter-chunk throttle, atomic per-chunk checkpoints with resume, cheap connection probes; **Stage 3:** boundary exact-value error scrubbing + nova-3 `language_hint` |
| `src/meeting_intake.py` | **v1.8.0 Stage 3 (ADR 0011 §5-§6):** media validation (10 extensions), title/mode resolution, `Output/_Meetings/` + `Output/_LocalMedia/` routing, ffmpeg-aware audio preparation with native passthrough, STT transcript renderer with metadata frontmatter |
| `src/audio_recorder.py` | **v1.9.0 Phase C (ADR 0013):** PyAudioWPatch WASAPI backend (mic + loopback), dedicated COM worker thread, native channel/rate opens with `paFloat32` fallback, wall-clock silence padding, 60 s crash-safe segments + atomic manifest, recovery, disk/mic-silence guards, `RecorderController` state machine |
| `src/meeting_recorder_pipeline.py` | **v1.9.0 Phase C (ADR 0013 §6):** per-track stitching (pure-Python WAV concat/downmix fallback), isolated diarization/checkpoint keys, `You`/`Remote`/`Remote 1..N` attribution, silent-track skip, chronological merge into `Output/_Meetings/`, `meeting_mom` summary, opt-in delete-after-success |
| `src/caption_parser.py` | json3/VTT parsing, non-speech stripping, chapter buckets, paragraph assembly, `[MM:SS]` helpers |
| `src/exporters.py` | Transcript/summary path building (`_fitted_path`), Markdown rendering, thumbnail download, atomic `write_all`, `save_flowchart_svgs` |

### Summarisation

| Module | Responsibility |
|---|---|
| `src/prompt_manager.py` | Seven built-in presets (`BUILTIN_PROMPTS_VERSION = 8`), including **`meeting_mom`** (MoM + PIC/Deadline action table); edit/reset/persist `data/prompts.json`; participant normalization + prompt context |
| `src/summarizer.py` | AI summary engine (language retry, Map-Reduce, **two-stage visual planner**, flowchart JSON retry); routes every call through the provider seam; **Stage 3:** participant context + media-aware summary targets (`<Title>_<preset>.md`) |
| `src/ai_providers.py` | **ADR 0009 multi-provider seam:** `ResolvedProviderConfig` snapshot + native HTTP for `openai_compatible`, `anthropic` (`x-api-key`, `anthropic-version`) and `gemini` (`x-goog-api-key` header, never `?key=`), with the legacy retry/timeout/scrub policy. `summarizer._chat_completion` is the choke point (tests patch it) and delegates here |
| `src/secret_vault.py` | **ADR 0009 DPAPI vault:** `data/secrets.dat` (JSON wrapper, atomic write); `crypt32.CryptProtectData` via `ctypes` (`CRYPTPROTECT_UI_FORBIDDEN`); hint stored outside ciphertext; statuses `configured`/`missing`/`locked_other_pc`; injectable cipher backend for tests |
| `src/library_index.py` | Read-only library scan (channel folders plus `_Meetings`/`_LocalMedia` event groups), document reads with output-root validation, thumbnail data URLs |

### Editorial diagram engine (v1.4.0)

| Module | Responsibility |
|---|---|
| `src/diagram_skills.py` | Registry of **18 skills** (`id`, `name`, `family`, `implemented`, `triggers`, `mermaid_kind`, `prompt_rules`), planner trigger table, selective rule injection |
| `src/editorial_svg.py` | Shared visual system: `ThemeTokens` (`LIGHT`/`DARK`), `TextMeasurer`, `svg_open`/`svg_header`, `draw_arrowhead`, `draw_rounded_ortho_path`, `draw_label_pill`, `draw_text_lines`, `draw_rect`, geometry primitives |
| `src/diagram_dispatcher.py` | **The render seam**: `detect_editorial_skill`, `can_render_editorial`, `parse_mermaid_for_skill`, `render_mermaid_editorial_svg`; family dispatch + `xychart` inference |
| `src/mermaid_to_flowchart.py` | Plain Mermaid → Flowchart-Spec dict parser (shapes, edge labels, `subgraph` groups, `classDef` focal, ≤12 nodes); `strip_mermaid_decorations` |
| `src/flowchart_spec.py` | Flowchart JSON v1 schema, deterministic repair, canonical codec (`yt-flowchart-json`), `flowchart_markdown` hybrid, `diagram_to_mermaid` |
| `src/flowchart_render.py` | Family-1 layout engine (Sugiyama-style) + SVG emitter; `RENDER_STYLES`, `MAX_NODES = 9`, `MAX_DIAGRAMS = 2` for the dedicated preset |
| `src/diagram_family_flow.py` | Zone-packed `architecture`/`dp_integration`, lane-constrained `swimlane`, 2-row serpentine `process` |
| `src/diagram_family_hierarchy.py` | `tree` (Reingold–Tilford), `concept_map` (mindmap/flowchart), `fishbone` (subgraph/`ishikawa`), squarified `treemap` |
| `src/diagram_family_structural.py` | `layer_stack` (grouped tiers or linear) and `flywheel` (elliptical cycle, tangent arrowheads) |
| `src/diagram_family_interaction.py` | `sequence` (participants, notes, `loop`/`alt` frames, `autonumber`) and `state_machine` (`[*]` dot/bullseye, bidirectional offsets, LR→TB auto-wrap) |
| `src/diagram_family_schema.py` | `er_schema`: entity cards, PK/FK/UK tags, explicit crow's-foot glyphs, grid packing |
| `src/diagram_family_quant.py` | Shared `xychart-beta` parser (1-2-5 ticks), peak-accented bars, multi-series trends, quadrant matrix |

### Export

| Module | Responsibility |
|---|---|
| `src/pdf_exporter.py` | Pure-Python PDF: Story for prose, **vector slots** for editorial diagrams, PNG Mermaid fallback, header block, atomic save |
| `src/html_exporter.py` | **v1.5.0:** one self-contained offline `.html` per summary - inline CSS/JS, paired light/dark vector SVG diagrams through the dispatcher seam, collapsible TOC, copy buttons, metadata header, print stylesheet, atomic write |
| `src/obsidian_exporter.py` | **v1.7.0 Stage 2:** one Obsidian-ready `.md` per summary into `<vault>/<subfolder>/` - YAML frontmatter (title/channel/video_id/source_url/preset/exported_at/tags), referenced local images copied into `<subfolder>/assets/` with links rewritten, atomic writes, structured `ObsidianExportResult` (never raises) |
| `src/notion_exporter.py` | **v1.7.0 Stage 2:** Notion REST (`2022-06-28`) via `requests` only - markdown → blocks (headings/paragraphs with bold/italic/code/links, lists, quotes, dividers, fenced code incl. `mermaid` → `plain text`), 2000-char rich-text splits, 100-block create/PATCH batching, database title-property discovery, `test_notion_connection`; token resolved from the DPAPI vault (`integration:notion`) and scrubbed from every message |
| `src/watchlist_manager.py` | **v1.7.0 Stage 3:** watched-playlist/channel store at `data/watchlist.json` (schema v1, atomic saves, corrupt-file fallback) + sync engine - metadata-only listing via `ytdlp_engine.list_watch_source`, diffed against `data/archive.txt` and per-item `dismissed_video_ids`; downloads reuse the batch pipeline unchanged |
| `src/updater.py` | `yt-dlp.exe` version check, SHA-256 verification, atomic replace; **v1.7.0 Stage 1:** additive read-only app-version check (`check_for_app_update`, GitHub Releases, `(5, 10)` timeout, never logs/downloads) — see §10 |

### Frontend (`frontend/src`)

| Path | Responsibility |
|---|---|
| `App.tsx` | Shell, theme, view routing, event subscription |
| `views/NewBatch.tsx`, `views/LivePipeline.tsx`, `views/ManualSummarize.tsx`, `views/Watchlist.tsx`, `views/MeetingsMedia.tsx`, `views/DocumentStudio.tsx`, `views/SettingsModal.tsx` | The seven Studio surfaces (Meetings & Media added in v1.8.0 Stage 3) |
| `components/MarkdownView.tsx` | Markdown renderer; routes `language-yt-flowchart-json` and `language-mermaid`; strips hybrid chrome |
| `components/MermaidDiagram.tsx` | Editorial-first viewer: asks the bridge, falls back to bundled Mermaid (`mermaid@^11`) |
| `components/FlowchartDiagram.tsx` | Dedicated `yt-flowchart-json` viewer |
| `components/FlowchartCard.tsx` | Shared editorial card (Fit / 100 %, safe-SVG check) |
| `components/{Rail,WorkingOrbitRing,ui}.tsx` | Library rail, working ring, design-system primitives |
| `lib/{bridge,types,mockBridge,mockData}.ts` | `RealBridge` over `pywebview.api`, typed contract, offline mock bridge + fixtures |
| `lib/auditParams.ts` | Dev-only `?lang=` / `?demo=meta` helpers for the User Guide capture; mock mode only, never persisted |

---

## 3. End-to-end data flow

```
Preset selection (6 presets)
   │
   ▼
UiBridge.start_summary_batch(paths, preset_id, …)
   │  acquires the single JobController lock, spawns a worker
   ▼
summarizer.summarize_file()
   ├─ parse_transcript_markdown()          → title / channel / date / language / body
   ├─ build_summary_path()                 → Output/<Channel>/Summary/<date> - <title> [Tag].md
   ├─ [exhaustive|study] plan_diagrams()   → 0-4 skills chosen from the 18-skill registry
   ├─ LLM call(s)                          → prose Markdown (single pass or Map-Reduce)
   └─ flowchart preset only                → Flowchart JSON v1 → encode_flowchart_payload()
   ▼
_summary_markdown()  (header + body)  →  atomic_write_text(.md)
   ▼
pdf_exporter.export_markdown_to_pdf()    (optional / on demand)
   ▼
Document Studio: read_library_document() → MarkdownView → diagram viewer
   ▼
Export actions: Export PDF · Export SVG · Export HTML (per-diagram) · Copy JSON / Markdown
```

**Portable Markdown contract.** Every prose summary keeps standard Mermaid. When the planner picks
a skill, the fence carries a comment on line 1:

````markdown
```mermaid
%% editorial: architecture
flowchart TD
  subgraph edge [Client Edge]
    A["Browser"] --> B["CDN"]
  end
```
````

Obsidian and GitHub ignore the comment and render the Mermaid; YT-Transcript reads it and draws the
matching editorial vector SVG. The dedicated `Editorial Flowchart` preset instead emits the
`yt-flowchart-json` fence, which is unchanged since v1.3.

---

## 4. The render seam (`diagram_dispatcher`)

Both the Studio and the PDF call **one** function, so they can never disagree about which fences
are editorial:

```python
detect_editorial_skill(source, *, infer=True)  # directive first, then header inference
can_render_editorial(source, *, infer)         # implemented skill only
render_mermaid_editorial_svg(source, theme, title)
    → {"skill", "title", "direction", "svg", "width", "height"} | None
```

| Family | Skills | Renderer |
|---|---|---|
| 1 | `flowchart`, `architecture`, `swimlane`, `dp_integration`, `process`, `procedure_chart` | `mermaid_to_flowchart` → `flowchart_render` (style variants) |
| 2 | `tree`, `concept_map`, `fishbone`, `treemap` | `diagram_family_hierarchy.render` |
| 3 | `layer_stack`, `flywheel` | `diagram_family_structural.render` |
| 4 | `sequence`, `state_machine` | `diagram_family_interaction.render` |
| 5 | `er_schema` | `diagram_family_schema.render` |
| 6 | `xy_chart`, `line_chart`, `quadrant` | `diagram_family_quant.render` |

Header inference also covers a bare `xychart-beta`: **line-only** data resolves to `line_chart`,
anything with a `bar` series to `xy_chart`. `gantt`, `gitGraph`, `journey`, `pie` and `classDiagram`
return `None`, so callers fall back to the bundled Mermaid preview (Studio) or the PNG path (PDF).

**Inference policy.** `UiBridge` and PDF export both use `infer=True`, so an older saved `.md`
upgrades to editorial vector on load/export. `build_html()` keeps the strict opt-in
(`editorial_mermaid=False`) for the legacy Mermaid-PNG pipeline, and
`export_markdown_to_pdf(..., editorial_mermaid=False)` pins it explicitly in tests.

---

## 5. Vector-native PDF export

`pymupdf.Story` **rasterizes** an inline `<svg>` (and an `<img src="*.svg">`) into a bitmap, which is
why the v1.3 M1 probe produced 4.4 MB files and multi-page splits. v1.4.0 avoids Story for diagrams:

1. `build_html_document()` walks the ```` ```mermaid ```` fences. A fence that
   `can_render_editorial()` accepts is replaced by a **reserved single-cell table slot** with a
   6 pt white anchor inside; the section heading is moved into the same row so the two can never be
   separated by a page break.
2. Story renders the prose around the slots and paginates normally.
3. `_place_editorial_slots()` finds each anchor, redacts the invisible marker text
   (`images=NONE, graphics=NONE, text=REMOVE`), and overlays the SVG-derived PDF with
   `page.show_pdf_page(rect, diagram_pdf, 0, keep_proportion=True)` — true vector, 0 raster images.
4. `_finalise_slots()` runs `Document.subset_fonts()` before the compact save, which is what keeps a
   three-diagram document near 100 KB instead of ~780 KB.

The dedicated `yt-flowchart-json` preset keeps its own path (`_export_flowchart_pdf`): a native
base-14 header block plus one vector page per diagram, with A4 landscape when the diagram aspect
exceeds 1.35. Legacy Mermaid still uses the PNG path (`mermaid.ink` → `kroki.io` → styled code
fallback) only when the block is unsupported or malformed.

---

## 6. Bridge surface (`UiBridge`)

| Group | Methods |
|---|---|
| Bootstrap / settings | `get_bootstrap`, `save_settings`, `report_probe` |
| Download | `inspect_urls`, `start_download_batch`, `toggle_pause_download`, `cancel_active_job` |
| Summarise | `discover_transcripts_from_paths`, `start_summary_batch`, `test_ai_connection`, `fetch_ai_models` |
| Presets | `list_presets`, `save_preset`, `reset_preset`, `reset_all_presets`, `delete_preset`, `export_presets_pack`, `import_presets_pack` (v1.14.0: bounded JSON packs; built-ins read-only) |
| Library / Studio | `get_library`, `read_library_document`, `get_thumbnail_data_url`, `rename_library_item`, `delete_library_item` (output-root contained, collision-checked) |
| Diagrams | `render_flowchart`, `render_mermaid_editorial`, `export_flowchart_svg`, `export_flowchart_html` |
| Export | `export_single_pdf`, `export_markdown_to_html`, `export_document_bundle` |
| Exports (v1.7.0) | `pick_obsidian_vault_dir`, `export_summary_to_obsidian`, `set_notion_token`, `clear_notion_token`, `test_notion_connection`, `export_summary_to_notion` (exports synchronous under the `summary` job lock, returning the vault path / Notion page URL in `data`) |
| Shell / OS | `open_output_folder`, `open_result_folder`, `open_archive_file`, `open_path`, `reveal_in_explorer`, `open_external_url`, `open_user_guide(lang?)` (contained to `app_root()/UserGuide` or `dist/guide`), `read_clipboard`, `pick_url_txt_file`, `pick_cookies_file`, `pick_transcript_files`, `pick_transcript_folder` |
| Maintenance | `update_ytdlp`, `clear_archive`, `emit`, `set_window`, `shutdown` |
| Audio engine (v1.8.0) | `get_ffmpeg_status`, `install_ffmpeg` (runs under the same `"update"` engine lock as `update_ytdlp`; status also rides `get_bootstrap()` as `ffmpeg_status`) |
| Cloud STT (v1.8.0) | `set_stt_api_key`, `clear_stt_api_key`, `test_stt_connection` (write-only; `stt_key_statuses` + STT config ride `get_bootstrap()`/`save_settings`) |
| Meetings & media (v1.8.0) | `pick_media_file` (native `OPEN_DIALOG`), `start_media_job(payload)` under the `"media"` single-job lock; progress rides `job_state` with `job:"media"` and the `extracting_audio → transcribing → saving_transcript → summarizing → exporting_*` stages |
| Live recorder (v1.9.0) | `list_audio_devices`, `get_recorder_status`, `start_recording`, `pause_recording`, `resume_recording`, `stop_recording`, `start_audio_test`, `stop_audio_test`, `list_recording_sessions`, `recover_recording_session`, `delete_recording_session`, `transcribe_recording_session`, `shutdown_recorder`; `recorder_level` (~7 Hz) and `recorder_state` events, `job_state` with `job:"recorder"`, bootstrap `recorder_status` + `recoverable_sessions` |
| App updates (v1.7.0) | `check_app_update`, `dismiss_app_update` (`open_external_url` is hardened: http(s) only, no embedded credentials/whitespace) |
| Watchlist (v1.7.0) | `list_watchlist`, `add_watch_item`, `update_watch_item`, `delete_watch_item`, `dismiss_watch_videos`, `sync_watchlist(item_id?)` (sync synchronous under the `sync` job lock; state also rides `get_bootstrap()` as `watchlist`/`watchlist_new_count`) |

Every method returns the `{"ok": bool, "data"?: …, "error"?: str, "error_code"?: str}` envelope and every path argument
is validated against the configured `Output/` root (or an explicitly picked root) before reading or
writing.

---

## 7. Invariants (non-negotiable)

- **Offline UI:** zero CDN fonts/scripts/styles; Mermaid, fonts and assets are bundled.
- **Portable storage:** no `%APPDATA%`, `LocalAppData`, `ProgramData` or registry writes.
- **Secret safety:** API keys and bearer tokens never reach logs, events, `job_state` or `error.log`. STT keys live only in the DPAPI vault under `stt:<provider>`; payloads expose status + 4-char hint + `reused_from_ai` only, and Gemini can transparently reuse a configured AI-profile key.
- **STT checkpoints:** per-chunk progress lives in `data/stt_checkpoints/` (gitignored, ZIP-excluded), contains no credentials, is written atomically after every chunk, survives partial failures, is skipped on resume and deleted on completion.
- **Write-only credentials (ADR 0009):** keys live only in the DPAPI vault (`data/secrets.dat`, gitignored, excluded from the ZIP); `data/config.json` (schema v2) holds non-secret Provider Profiles (`ai_profiles`, `ai_active_profile_id`, `ai_active_model`) and Saved/Recent Models only. `get_bootstrap`/`save_settings` return `api_key_status` + `api_key_hint` (`sk-p••••`), never a raw key; there is no Show/Hide for a saved key. Moving the folder to another PC keeps all profiles/history and flags keys `locked_other_pc` for re-entry. The v1.7.0 Notion Integration Token follows the identical contract under the vault entry `integration:notion`: `config.json`/`save_config`/`save_settings` strip any stray token field, payloads carry only `notion_token_status`/`notion_token_hint` (blank hint unless `configured`), there is no Show/Hide, and `ntn_`/`secret_` shapes are scrubbed by `secret_safety.TOKEN_RE` plus the active-secret cache in `UiBridge._scrub` and `orchestration.scrub`.
- **Single job:** one `JobController` lock across downloads, summaries, PDF/HTML export, transcription, sync and `yt-dlp` updates.
- **Recorder independence (v1.9.0):** `RecorderController` is separate from `JobController`; a global cancel never stops a live recording. Capture never opens a stream while idle, transcription is always explicit after Stop, and `data/recordings/` is gitignored/ZIP-excluded user state. `numpy` stays excluded; PyAudioWPatch is the only Phase C runtime dependency.
- **Anti-429:** sequential processing, 10-video cap, archive skip, `--sleep-requests 1.5 --sleep-subtitles 5`, randomized 45–75 s cooldown, halt-and-notify on 429.
- **Pure-Python export:** no Node, Deno, Playwright or browser at runtime; `ffmpeg.exe` is an **optional on-demand audio sidecar only** (ADR 0011), never used by HTML/PDF rendering and never bundled in the portable ZIP.
- **Editorial SVG invariants:** no `<script>`, `<foreignObject>`, `<marker>` or `dominant-baseline`; explicit polygon arrowheads; numeric baselines; one accent per diagram; valid XML; 0 raster images through MuPDF; natural width ≤ 840 px.

---

## 8. v1.5.0 additions (released)

- **`src/html_exporter.py`** shares the same seam (`diagram_dispatcher.render_mermaid_editorial_svg`)
  and output-root validation as the PDF exporter, producing a **single self-contained `.html`**:
  inline CSS/JS, paired light/dark inline vector `<svg>` diagrams, `:root`/`[data-theme="dark"]`
  tokens with `prefers-color-scheme` + `localStorage`, a print stylesheet, collapsible TOC and copy
  buttons. Bridge method: `UiBridge.export_markdown_to_html(md_path, theme)`.
- **Batch Studio rendering:** `UiBridge.render_mermaid_editorial_batch([{id, source}], theme)` -
  `MarkdownView` issues one call per document and distributes `{id, supported, skill, svg, width,
  height}` results to each diagram.
- **Bundle export:** `exporters.write_summary_bundle()` writes `.md` + `.html` + `.pdf` into one
  validated folder; `UiBridge.export_document_bundle(md_path, folder)` runs it under the single-job
  lock and reports the folder through the existing `result_dir` event.
- **Config:** `ai_export_html` (default off) auto-exports the HTML reader after a summary; the
  config schema now has 17 keys.

---

## 9. Multi-provider profiles + DPAPI vault (ADR 0009, v1.6.0)

- **Config schema v2:** `config_schema_version: 2`, `ai_profiles` (Provider Profiles:
  `id`, `label`, `kind`, `base_url`, `default_model`, `requires_key`), `ai_active_profile_id`,
  `ai_active_model`, `ai_saved_models` (pinned), `ai_recent_models` (max 20, newest first).
  Legacy v1 flat keys (`ai_api_base_url`/`ai_model`/`ai_api_key`) auto-migrate on first load:
  the kind is inferred from the URL, a profile is created, the key moves into the vault and the
  plaintext is stripped from `config.json` permanently. `save_config` strips any stray legacy key.
- **Bridge:** profiles are enriched with `api_key_status`/`api_key_hint` (never raw keys).
  New methods: `upsert_ai_profile`, `delete_ai_profile`, `set_profile_api_key`,
  `clear_profile_api_key`, `set_active_ai_selection`, `toggle_saved_model`, `remove_recent_model`.
  `test_ai_connection`/`fetch_ai_models` accept `{profile_id, kind?, base_url?, model?,
  transient_api_key?}` (legacy positional form still works) and resolve the saved key in Python.
  Successful summaries and connection tests record a Recent Model; the selection is snapshotted
  per job so mid-job profile switches cannot affect a running job.
- **UI:** the Settings AI tab lists Provider Profiles with protocol/key-status badges, quick-add
  templates (OpenAI, Anthropic Claude, Google Gemini, OpenRouter, Ollama (Local), Custom),
  a write-only key control (Replace/Clear, no Show/Hide), Fetch Models, Pin/Save Model and a
  Saved & Recent Models list. `AiModelSwitcher` (NewBatch + ManualSummarize) switches the active
  profile/model in one click, including a locked/missing-key warning.

---

## 10. In-app update checker (ADR 0010, v1.7.0 Stage 1)

- **Flow:** `App.tsx` fires `bridge.check_app_update(false)` after bootstrap
  when `app_update_check_on_startup` is on (fire-and-forget; rendering never
  waits). `UiBridge.check_app_update(force)` passes the canonical
  `UiBridge.VERSION` to `updater.check_for_app_update()`, which performs one
  bounded `GET` (`timeout=(5, 10)`) against
  `api.github.com/repos/wparclabs-bit/YTTranscript/releases/latest`.
  Settings → Engine → **App Updates** calls it with `force=True` and renders
  the same result; both views share `AppUpdateResult` state via `App.tsx`.
- **Result contract:** `AppUpdateResult{status: up_to_date | update_available |
  error, current_version, latest_version, release_url, release_notes_excerpt
  (≤500 chars), published_at, checked_at, message}`. The checker **never
  raises and never writes `error.log`** — offline/timeout/403/429/malformed
  payloads become `status="error"`. It takes **no job lock** (read-only,
  writes nothing) and never downloads or executes a binary; installation is
  manual via the validated GitHub release page.
- **Trust boundary:** tags must parse as strict `vX.Y.Z` (numeric tuple
  compare, so `v1.10.0 > v1.6.0`); draft/prerelease payloads are not stable
  updates; `release_url` is only returned for
  `https://github.com/wparclabs-bit/YTTranscript/releases/...`
  (`is_github_release_url`), otherwise `status="error"` with an empty URL.
  A missing `html_url` is constructed from the validated tag, never trusted.
  `open_external_url` stays generic for library/Markdown links but rejects
  non-http(s), credential-bearing, port-invalid and whitespace URLs.
- **Config/UI:** `app_update_check_on_startup` (default `true`) and
  `app_update_dismissed_version` (default `""`) in schema v2 (24 keys).
  `dismiss_app_update(version)` persists the dismissal; the bottom-centre
  pill (`App.tsx`) and the Rail "vX available" pill show only for
  `update_available` versions differing from the dismissed one.
- **yt-dlp updater untouched:** `API_URL`, `TIMEOUT = 20`,
  `verify_and_replace` and its SHA-256 flow are byte-identical; a regression
  test in `tests/test_app_update_checker.py` pins them.

---

## 11. Obsidian & Notion export (ADR 0010, v1.7.0 Stage 2)

- **Obsidian (local-only):** `obsidian_exporter.export_summary_to_obsidian()`
  reads one summary `.md`, strips any stale frontmatter, and writes
  `<vault>/<subfolder>/<stem>.md` atomically with YAML frontmatter
  (`title`, `channel`, `video_id`, `source_url`, `preset`, `exported_at`,
  `tags: [youtube, transcript-summary]`; summary header fields win over
  stale frontmatter). Referenced local images (thumbnail, diagram
  sidecars) are copied into `<subfolder>/assets/` and their links rewritten
  to `assets/<name>`; remote targets and missing files are left untouched.
  A missing vault or a traversing subfolder is a structured
  `ObsidianExportResult{ok:false}` — the exporter never raises.
- **Notion (opt-in network):** `notion_exporter` talks to
  `https://api.notion.com/v1` with `Notion-Version: 2022-06-28` and a
  `(5, 15)` timeout, retrying transient statuses/network errors with the
  `ai_providers.py` backoff policy and scrubbing the token from every error.
  `markdown_to_notion_blocks()` converts headings, paragraphs (bold /
  italic / code / link inline annotations), bulleted/numbered lists,
  quotes, dividers and fenced code (`mermaid` and unknown languages become
  `plain text` so content is preserved). Hard limits: rich-text segments
  ≤2000 chars (code blocks split into multiple blocks), children batched
  ≤100 per request — page creation carries the first 100, the rest go
  through `PATCH /blocks/{id}/children`. Database parents discover their
  title property with `GET /databases/{id}`. `test_notion_connection()`
  verifies `GET /users/me` plus parent accessibility and never raises.
- **Token storage (DPAPI, write-only):** the Integration Token is stored
  only under the vault entry `integration:notion`
  (`notion_exporter.NOTION_VAULT_KEY`). `set_notion_token`/`clear_notion_token`
  accept a transient value from the UI; `get_bootstrap`/`save_settings`
  return only `notion_token_status` (`configured|missing|locked_other_pc`)
  and `notion_token_hint` (`ntn_••••`, blank unless configured) — there is
  no Show/Hide and the token never enters `config.json` (both
  `normalize_config` and `save_config` strip stray fields).
  `secret_safety.TOKEN_RE` covers `ntn_`/`secret_` shapes, and the active
  token joins the scrubber through `secret_vault.list_active_secrets()`
  (bridge secret cache refreshed on set/clear).
- **Bridge/UI:** `pick_obsidian_vault_dir` (folder dialog),
  `export_summary_to_obsidian(summary_path)` and
  `export_summary_to_notion(summary_path)` run synchronously under the
  `summary` single-job lock after library-root source validation, returning
  the exporter result dict (vault `path` / Notion `page_url`) in the
  envelope; `test_notion_connection(payload)` mirrors `test_ai_connection`
  and accepts a transient (unsaved) token without persisting it. Settings →
  **Exports** holds the vault picker/subfolder/auto-export toggle and the
  Notion parent ID/type + write-only token control + Test Connection;
  Document Studio's Export menu has one-click Obsidian/Notion actions (the
  Notion page link renders in the header on success). Config keys
  (schema v2, 30 total): `obsidian_vault_dir`, `obsidian_subfolder`
  (default `YTTranscript`), `obsidian_auto_export`, `notion_parent_id`
  (id/UUID/URL-normalized), `notion_parent_type` (`page|database`),
  `notion_auto_export`.
- **Auto-export:** `orchestration.auto_export_after_summary()` runs after
  successful summaries on both the download (`run_post_download_ai`) and
  manual (`UiBridge._run_summary`) paths when the toggles are on. Failures
  (missing vault/token, offline, rate-limited) emit one scrubbed `[WARN]`
  and never mark a successful summary failed.

---

## 12. Watched channels & playlists sync (ADR 0010, v1.7.0 Stage 3)

- **Store:** `src/watchlist_manager.py` persists
  `{version: 1, items: [{id (wl-…), label, url, kind: playlist|channel,
  max_items (1–100, default 25), enabled, last_checked_at, last_new_count,
  dismissed_video_ids, new_videos}]}` at `data/watchlist.json` — portable
  user state like `archive.txt`/`secrets.dat` (gitignored, excluded by
  `scripts/package_portable.py` `FORBIDDEN_FILES`/`audit_zip`, never
  created by a read). Saves are atomic (`config_manager.atomic_write_text`);
  a missing/corrupt/misshapen file loads as an empty store and bad items
  are dropped/clamped on load. URLs must be youtube.com playlist/channel
  links; duplicate URLs are rejected.
- **Listing (metadata-only):** `ytdlp_engine.list_watch_source(url,
  max_items, cookies_path)` runs the external `bin/yt-dlp.exe` with
  `--flat-playlist --dump-single-json --playlist-end N` through `base_args`
  (throttling flags + the configured cookies file when present, so
  private/unlisted sources such as Watch Later work), `CREATE_NO_WINDOW`,
  UTF-8 pipes. `parse_flat_playlist` normalizes playlist and channel
  payloads to `{video_id, title, url, channel, duration_sec, upload_date}`
  and never raises on malformed entries. No media or captions download.
- **Diff & sync:** `check_watch_item` subtracts `data/archive.txt`
  (`config_manager.read_archive`) and the item's `dismissed_video_ids` from
  the discovered IDs, persists the unseen remainder as `new_videos` with a
  fresh `last_checked_at`, and returns a structured result (per-item
  failures never abort the sweep, except HTTP 429 which halts it via
  `RateLimitError`). `check_all_watch_items` is sequential and skips
  disabled items. Bridge `sync_watchlist(item_id?)` runs synchronously
  under the `sync` single-job lock, emits `syncing_watchlist`/`done` stages
  and a `watchlist_updated` event.
- **Queueing:** the Watchlist view's selection is capped at
  `max_batch_size` with a visible `Selected: X / N max per batch` counter;
  unselected videos simply stay in `new_videos` for the next run (no silent
  loss). **Download & Summarize Selected** sends the chosen watch URLs
  through the existing `start_download_batch` pipeline (archive skip,
  sequential processing, cooldowns, 429 halt, configured auto-summarize /
  preset / PDF settings all unchanged) and only then marks them dismissed;
  **Mark as Seen** dismisses without downloading. `get_bootstrap()` carries
  `watchlist` + `watchlist_new_count` so the Rail badge is correct at
  startup; the full mock bridge (`?demo=watchlist`) mirrors every method.

---

## 13. Audio engine: on-demand ffmpeg sidecar & voice preprocessor (ADR 0011, v1.8.0 Stage 1)

Stage 1 is isolated from Cloud STT and meeting UI: it only guarantees that the
app can acquire a portable ffmpeg and turn any supported media into compact
voice audio for later transcription.

- **Resolution:** `audio_engine.locate_ffmpeg()` checks the portable
  `bin/ffmpeg.exe` **first** and only then falls back to `shutil.which("ffmpeg")`.
  `get_ffmpeg_status()` returns
  `{available, source: bundled_sidecar | system_path | missing, path, version,
  can_install}`; the version is parsed from the `ffmpeg -version` banner.
  `get_bootstrap()` carries the same payload as `ffmpeg_status`.
- **On-demand install:** `install_ffmpeg_sidecar(progress_cb)` streams an
  official static Windows build (BtbN GitHub release primary, gyan.dev
  essentials mirror fallback), enforces HTTP/rate-limit and size limits,
  `ZipFile.testzip()`-verifies the archive, rejects absolute/`..`/drive/NUL/
  symlink entries (ZipSlip guard), accepts only `.../bin/ffmpeg.exe`, checks
  the PE (`MZ`) magic, then writes `bin/ffmpeg.exe.tmp` and `os.replace()`s it
  atomically. The staging ZIP/folder is always removed and a failed install
  never replaces an existing binary.
- **Voice preprocessing:** `extract_voice_audio()` runs
  `-vn -map_metadata -1 -ac 1 -ar 16000 -b:a 32k` to a mono 16 kHz MP3
  (~14 MB/hour) and returns `AudioAsset(path, duration_sec, size_bytes,
  mime_type)`. Duration comes from parsing the `Duration:` line on
  `ffmpeg -i` stderr, so **`ffprobe.exe` is not needed**.
- **Long meetings:** `split_audio_chunks()` returns one chunk for short audio
  and otherwise uses the `segment` muxer (stream-copy first, re-encode
  fallback), clearing stale `chunk_*.mp3` files first. Chunk limits are
  25 min / 18 MB (whichever binds first, floor 60 s). Offsets are cumulative
  measured chunk durations, giving Stage 2 the exact `start_sec` needed for
  timestamp stitching. `create_audio_workdir()`/`cleanup_audio_workdir()` keep
  temporary audio under `data/audio_tmp` (or the system temp root) and refuse
  to delete anything outside those roots.
- **Bridge/UI:** `get_ffmpeg_status()` and `install_ffmpeg()`; the installer
  runs on a worker thread under the existing `"update"` engine lock (so it can
  never collide with downloads, summaries, sync or a yt-dlp update), emits
  `audio-engine` log/job events, and finishes with `ffmpeg_status`. Settings →
  Engine renders an **Audio Engine (ffmpeg)** card beside yt-dlp/App Updates
  with an `Installed | System PATH | Not Installed` badge, version/path, a
  download/reinstall button and live progress; the full mock bridge mirrors it.
- **Packaging/git safety:** `bin/ffmpeg.exe`, `bin/ffprobe.exe`,
  `data/audio_tmp/` and `data/stt_checkpoints/` are gitignored and explicitly
  forbidden/audited by `scripts/package_portable.py`, so the portable ZIP stays
  at the v1.8.0 ~77 MB size.
- **Verification:** 571/571 backend tests (531 + 40 new), `py_compile` OK,
  frontend typecheck/build PASS, real smoke `mode:"real", ready:true,
  errors:[]`, no `error.log`. A real BtbN install followed by a 150 s
  video → 600,561 B voice MP3 → 3 chunks (`0.0 / 59.98 / 119.99`, durations
  summing to 150.0) was verified locally. No version bump, tag or push.

---

## 14. Cloud STT engine, DPAPI STT vault & checkpointing (ADR 0011, v1.8.0 Stage 2)

Stage 2 is engine-only: it turns one voice chunk into speaker-labelled segments
and makes long meetings resumable, but does **not** wire meeting intake or the
YouTube no-caption pipeline (Stage 3).

- **Config:** eight additive schema-v2 keys — `stt_provider` (`gemini` default),
  `stt_model` (`""` = provider default; validated against `[A-Za-z0-9._:-]`),
  `stt_language` (`id_en` default, `id`, `en`, `auto`), `stt_diarize`,
  `stt_speechmatics_region` (`eu1` default, `us1`, `au1`), `stt_chunk_minutes`
  (5–45, default 25), `stt_reuse_gemini_ai_key`, `stt_delete_temp_audio`.
  Schema stays v2: 30 → 38 keys; `get_bootstrap()` safe config is 40 fields.
  Any `stt_api_key`/`stt_*_api_key` in a loaded or saved config is dropped
  with a warning and never serialized.
- **Write-only keys:** `stt:gemini`, `stt:speechmatics`, `stt:deepgram`,
  `stt:assemblyai` in `data/secrets.dat` (DPAPI). `stt_key_statuses()` returns
  `{status, hint, reused_from_ai}` with statuses
  `configured | missing | locked_other_pc | reusing_ai_profile`. The bridge
  never receives a plaintext key. When Gemini has no dedicated key and
  `stt_reuse_gemini_ai_key` is on, `resolve_stt_key()` transparently uses a
  configured Gemini AI Provider Profile key from the same vault; locked keys
  are never silently bypassed.
- **Adapters (`src/stt_engine.py`, pure REST):**
  - **Gemini:** `gemini-3.8-flash`, one 404 fallback to `gemini-2.5-flash`;
    ≤10 MB inline `inlineData`, larger files through the Files API
    (`multipart/related` upload → poll `ACTIVE` → `generateContent` →
    `DELETE in finally`); direct public YouTube URLs via
    `fileData.fileUri` (`transcribe_youtube_url_gemini`, host-allowlisted).
  - **Speechmatics:** batch v2 `enhanced`, `diarization: speaker`, region
    `eu1|us1|au1`, multipart `data_file` + `config`, poll, `json-v2`
    word/punctuation → speaker-turn grouping.
  - **Deepgram:** `nova-3`, `diarize=true&smart_format=true&utterances=true`,
    `language=multi` for `id_en`/`auto`, same-speaker utterances merged within
    1.2 s (eliminates 1–2-word fragmentation).
  - **AssemblyAI:** raw upload → `/v2/transcript` with
    `speech_models:["universal-2"]`, `speaker_labels`, `language_code`
    (or `language_detection` for `auto`), poll → utterance normalization.
- **Uniform output:** `TranscriptSegment(start_sec, end_sec, speaker, text)` and
  `SttResult(provider, model, segments, markdown, duration_sec,
  chunks_completed, chunks_total, partial, checkpoint_path, warnings)`.
  Speakers normalize to `Speaker N` (`S1`, `Speaker A`, `0`, …); markdown is
  `[MM:SS] **[Speaker N]**: text` (`HH:MM:SS` for hour-long starts). Chunk-local
  timestamps shift by the measured `AudioChunk.start_sec`.
- **Resilience:** `_request_with_retry` honors numeric and HTTP-date
  `Retry-After`, backs off exponentially on 429/5xx/network, fails 401/403
  immediately, and bounds every retry. Chunks run sequentially with a 3 s
  polite inter-chunk delay. After each successful chunk, an atomic checkpoint
  (`data/stt_checkpoints/<fingerprint>.json`, no credentials) records the
  segments and offsets. A failed chunk keeps the checkpoint and returns a
  `partial` result (or raises `SttPartialError` with `.result` when
  `allow_partial=False`); a re-run skips completed chunks and deletes the
  checkpoint only after all chunks finish. `transcribe_audio()` adds
  split → transcribe → cleanup and keeps temp audio on partial runs for resume.
- **Connection tester:** one cheap metadata GET per provider — Gemini
  `/v1beta/models`, Speechmatics `/v2/jobs?limit=1`, Deepgram `/v1/projects`,
  AssemblyAI `/v2/transcript?limit=1`; zero audio cost and every error is
  scrubbed.
- **Bridge/UI:** `stt_key_statuses` in `get_bootstrap()`, plus
  `set_stt_api_key`, `clear_stt_api_key`, `test_stt_connection`. Settings →
  Transcription renders the STT card (provider roles, language mode, model,
  region, chunk size, diarization, temp-audio deletion, Gemini AI-key reuse,
  write-only Replace/Clear key control and Test Connection). The offline mock
  bridge mirrors every method (`?demo=stt`).
- **Verification:** 613/613 backend tests (571 + 42 new), `py_compile` OK,
  frontend typecheck/build PASS, real smoke `mode:"real", ready:true,
  version:"1.7.0", configKeys:40, errors:[]`, no `error.log`, no
  `data/stt_checkpoints/` at bootstrap; Dark + Light visual audit at
  1280×820. No version bump, tag or push.

---

## 16. Stage 4 packaging & release readiness (v1.8.0)

The Stage 4 gate adds the manual regression checklist, the Live QA fixes and the
release artifacts:

- **Snap-back fix:** `Settings → AI Provider` selection is seeded only on the
  closed→open transition; config refreshes preserve the edited profile, and
  `App.onSaved` merges only STT/ffmpeg status fields so the bootstrap config
  identity stays stable.
- **Manual QA:** [`MANUAL_QA_CHECKLIST.md`](MANUAL_QA_CHECKLIST.md) covers the
  v1.7.0 baseline plus QA-1…QA-5 (picker/Deepgram, Meeting MoM, long-media
  cancel/resume, no-caption dual path, concurrency lock) and the clean-room
  portable smoke.
- **Artifact invariants:** the ZIP excludes `bin/ffmpeg.exe`, `bin/ffprobe.exe`,
  `data/audio_tmp/`, `data/stt_checkpoints/`, `config.json`, `prompts.json`,
  `secrets.dat`, `watchlist.json`, `archive.txt`, `error.log`, `docs/` and
  non-empty `Output/`; `tests/` and `node_modules/` stay out. The v1.8.0 build
  is 77,150,741 bytes (287 entries, SHA-256 `676bcf14…4fd8df64`) with
  `audio_engine`, `stt_engine` and `meeting_intake` in the frozen archive.
- **Release chain:** frontend build → PyInstaller (`YTTranscript.spec`) →
  `scripts/package_portable.py` → clean-room frozen smoke (`version:"1.8.0"`,
  `presets:7`, `configKeys:41`, `errors:[]`, no `error.log`) → merge/tag/push.
  v1.8.0 was released on `main` with annotated tag `v1.8.0` on 2026-12-12.

---

## 15. Meeting / local-media intake & the no-caption fallback (ADR 0011, v1.8.0 Stage 3)

Stage 3 connects the audio engine and the cloud STT adapters to the Library,
without changing the YouTube caption path.

- **Config:** `auto_transcribe_no_caption` (default `true`) joins the STT keys;
  the safe bootstrap payload is now 41 fields (schema stays v2).
- **YouTube fallback (`UiBridge._run_download`):** a video with a usable
  caption track takes the unchanged `download_captions → parse → write_all`
  path. Only `select_caption_track() is None` plus the toggle on enters
  `orchestration.transcribe_video_fallback()`:
  - **Path A:** Gemini + no cookies file → `transcribe_youtube_url_gemini`
    (`fileData.fileUri`, zero download). Any `SttError` logs one `[WARN]` and
    falls through.
  - **Path B:** `ytdlp_engine.download_audio_only` (`-f bestaudio/best`,
    anti-429 flags and cookies), voice extract + chunk, `transcribe_chunks`,
    transcript save to `Output/<Channel>/Transcript/`, `append_archive`, then
    the existing auto-summary and warn-only export hooks.
  - A missing STT key skips the video with one actionable Settings →
    Transcription warning. Finished runs delete the temp workspace
    (`stt_delete_temp_audio`), partial runs keep it + the checkpoints.
- **Local intake (`meeting_intake` + `orchestration.run_media_pipeline`):**
  validate the file, resolve `meeting` vs `local_media`, route the event folder,
  prepare audio (ffmpeg always extracts/chunks; without ffmpeg only a ≤18 MB
  `.mp3`/`.m4a`/`.wav` passes through, otherwise Settings → Engine), transcribe,
  save the transcript, optionally summarize, warn-only export. Progress order is
  fixed and drives the media stepper.
- **Output convention:** each event folder is a channel-shaped document group:

  ```text
  Output/_Meetings/<YYYY-MM-DD_Title>/
  ├── Transcript/<Title>.md            # YAML: title/date/mode/participants/STT/duration
  ├── Summary/<Title>_<preset>.md      # e.g. Weekly Sync_meeting_mom.md
  └── assets/
  ```

  `library_index._document_groups` scans the event children, attaches summaries
  by `<Title>_` prefix, and `exporters.discover_transcripts` accepts the deeper
  `.../Transcript/*.md` layout. Documents with an empty `video_id`/`source_url`
  export through HTML/PDF/Obsidian/Notion unchanged.
- **Preset:** `meeting_mom` ("Minutes of Meeting (MoM)", tag `MoM`) with
  Executive Summary, Key Takeaways, Key Decisions, an action-items table
  (`Task | PIC / Owner | Deadline | Status/Notes`) and Open Questions & Risks.
  `prompt_manager.normalize_participants` (≤12 names, ≤60 chars) and
  `participant_context` instruct the model to map `[Speaker N]` only when the
  dialogue supports it; the list also lives in the transcript frontmatter so a
  later Studio re-summary reuses it.
- **Frontend:** Rail → **Meetings & Media** (`views/MeetingsMedia.tsx`): mode
  switch, native picker card, editable title, participants, preset, auto-summarize,
  STT/ffmpeg readiness strip with Settings links, Transcribe & Summarize /
  Transcribe Only. Live Pipeline has a five-stage media stepper; Settings →
  Transcription exposes the no-caption toggle. Mock parity: `?demo=meetings`
  and `?demo=meetingdoc`.
- **Security:** adapter errors are re-wrapped with exact-value scrubbing at
  `_transcribe_chunk` (Deepgram/Speechmatics/AssemblyAI keys match no token
  pattern); Deepgram nova-3 + `id_en` sends repeated
  `language_hint=id&language_hint=en` beside `language=multi`.
- **Verification:** 672/672 backend tests (59 new), real smoke
  `presets:7, configKeys:41, errors:[]`, no `error.log`; Dark + Light audits.

---

## 17. Live Meeting Audio Recorder (ADR 0013, v1.9.0 Phase C)

- **Capture:** `PyAudioWPatch==0.2.12.9` (single ~100 KB wheel, zero runtime
  dependencies; `numpy` remains excluded in `YTTranscript.spec`). All
  `PyAudio()`/COM work — enumeration, stream open/close, callbacks, terminate —
  runs on one dedicated non-STA recorder worker thread. Device enumeration never
  opens a stream; the microphone/loopback are only opened by an explicit Start
  or Test.
- **Auto output:** a `null` loopback index (`Auto (Active Windows Output)`)
  resolves at Start/Test time to the twin of the then-current default WASAPI
  output, using the exact WASAPI references from the backend enumeration
  (`get_default_wasapi_loopback()` / `get_default_wasapi_device()`) rather
  than the MME defaults, whose names are truncated to 31 chars (twin matching
  also accepts that truncation). PortAudio caches that default at
  `Pa_Initialize()`, so listing
  devices, starting a recording and starting an audio test first
  re-initialise `PyAudio()` (terminate + start) while idle/stopped/error with
  no open stream handle; recording/paused/testing never re-initialise or
  re-resolve the stored runtime devices.
- **Formats:** streams open at the device's native `maxInputChannels` and
  `defaultSampleRate`; `paInt16` is preferred, `paFloat32` is converted to
  int16 while writing. The default loopback is the twin of the default WASAPI
  output, never "the first loopback device".
- **Timeline:** each track is padded with silence to the wall-clock
  (`time.monotonic()`) elapsed time after the pending queue is drained, so an
  idle loopback that delivers zero callbacks cannot stall or desynchronise the
  session. `active_elapsed_sec` excludes paused time.
- **Sessions:** `data/recordings/<session_id>/` with 60 s `mic_NNN.wav` /
  `sys_NNN.wav` segments, a recording manifest written before the first stream
  opens, atomic JSON rewrites, WAV header repair + orphan-segment adoption on
  recovery, pause/resume with stream release, disk guards and a bounded
  `shutdown()` finalize on window close.
- **Post-recording pipeline:** independent `RecorderController`; the bridge
  binds `transcribe_recording_session` to the `"media"` job lock and refuses an
  active/paused session. `meeting_recorder_pipeline` stitches each track
  (format-validated; broken segments padded with silence), uses the existing
  ffmpeg intake when available (mono 16 kHz/32 kbps + 25 min/18 MB chunks) or a
  pure-Python mono downmix/passthrough ≤18 MB, transcribes with per-track
  diarization/checkpoint keys, maps `You` vs `Remote`/`Remote 1..N`, merges by
  `(start_sec, end_sec, track_order)`, and writes the standard `_Meetings`
  document + `meeting_mom` summary. `delete_recording_after` is opt-in and only
  runs after a fully successful, non-partial job.
- **UI:** `MeetingsMedia` segmented **Import File / Live Recorder** tabs;
  `LiveRecorderPanel` privacy banner, device pickers + Refresh, Test Audio,
  dual meters (~7 Hz via a dedicated `recorder_level` event), timer, warnings,
  crash-recovery banner, session list/handoff and one-primary-per-state CTA
  rule; `App` keeps a lightweight `recorderStatus` and the sidebar renders the
  persistent REC/PAUSED pill + recovery badge. `?demo=recorder` opens the mock
  Live Recorder for visual audits.
- **Packaging:** `PyAudioWPatch`/`_portaudiowpatch` are explicit PyInstaller
  hidden imports; `numpy` is excluded. `data/recordings/`, raw `*.wav` under
  `data/`, `secrets.dat`, `config.json`, ffmpeg sidecars and whisper payloads
  are all rejected by `scripts/package_portable.py`.

---

## 18. Cross-platform direction (ADR 0014, planned — not shipped)

The forward direction is recorded in
[`adr/0014-cross-platform-standalone-architecture.md`](adr/0014-cross-platform-standalone-architecture.md):
one React codebase (`frontend/`) behind the strict `Bridge` seam
(`frontend/src/lib/types.ts` type; `RealBridge` in `bridge.ts`), a planned
`PlatformCapabilities` contract gating desktop-only features (local Whisper,
`yt-dlp` fallback, WASAPI loopback, native PDF/HTML export), a platform-
agnostic `SecretStore` (`get`/`set`/`delete`/`status`) over DPAPI today and
Android Keystore / iOS + macOS Keychain later, shared
`shared/providers.json` + `shared/models.json` catalogs for Python and
TypeScript, and Capacitor mobile shells (Android first, then iOS via SPM;
macOS via PyWebView). Nothing in this section is implemented yet; Milestones
1–4 are planned in [`../ROADMAP.md`](../ROADMAP.md).
