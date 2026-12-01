# ROADMAP — YTTranscript post-v1.2

**Status:** approved direction after the `v1.2` release (`main` @ `0cd13fd`, tag `v1.2`).
**Rule:** `v1.1` and `v1.2` tags and their ZIP checksums are immutable. Every milestone below starts on a fresh branch from `main`.

The app is a portable Windows 11 desktop app: **PyWebView 6.2.1 (`edgechromium`) + React/TypeScript/Tailwind** (`frontend/`), wired through `src/web_app.py` and `src/ui_bridge.py`, entry point `src/main.py`, backend modules under `src/`. The v1.1 CustomTkinter UI has been permanently removed.

---

## v1.3 — Studio Editing & Knowledge Search

**Goal:** make the existing library editable and searchable without leaving the Studio.

### Scope

1. **Global full-text search** across every saved transcript and summary.
   - Query the `Output/` tree (including legacy `Output/<Channel>/*.md`) and return ranked hits with channel, date, document type, and a highlighted snippet.
   - Selecting a hit opens the item in Document Studio, switches to the correct tab/summary, scrolls to the first match, and highlights every occurrence.
2. **Inline Markdown editor** in Document Studio.
   - Edit the selected summary (and optionally a transcript) in a CodeMirror/textarea surface with a live **Mermaid preview**.
   - Dirty-state guard (confirm before switching item/tab/closing), explicit **Save** and **Revert**.
   - Saving writes UTF-8 atomically (reuse `config_manager.atomic_write_text`) and refreshes the library index.
   - **One-click PDF re-export** from the editor using the existing async `export_single_pdf` job and job lock.
3. **Side-by-side Split View.**
   - Show transcript and summary at the same time with independent scroll.
   - Clicking a `[MM:SS]` pill in either pane scrolls/highlights the matching timestamp in the other pane.
   - Toggle remembers the last layout per session.
4. **Retry Failed Only.**
   - After a batch completes with `counts.failed > 0` (or skipped items the user opts to retry), offer a single action that re-queues only those video IDs.
   - Retries must still respect the hard 10-video cap, archive skip semantics, sequential fetching, and the shared `JobController` lock.
5. **Diagram export.**
   - Each rendered Mermaid diagram gets **Copy SVG**, **Download SVG**, and **Download PNG** actions.
   - SVG comes from the client-side Mermaid render; PNG is rasterized in-browser via canvas at 2× scale. No CDN, no network round-trip.

### Architecture notes

- New `src/search_index.py` (pure Python, no new dependency): walk allowed roots, build an in-memory index keyed by path + mtime; support case-insensitive substring/phrase search and snippet windows. Keep it read-only; never write outside `Output/`.
- Bridge additions in `src/ui_bridge.py`: `search_library(query, limit)`, `read_document_for_edit(path)`, `save_document(path, text, expected_mtime)`, `get_document_pairs(...)` for split view. Every path must pass the same `Output/` + session-picked-root validation used by `read_library_document`.
- Add `retry_failed` to `start_download_batch` overrides or a dedicated `retry_download_batch(video_ids)` method; reuse `_run_download` without duplicating the anti-429 loop.
- Frontend: extend `frontend/src/lib/types.ts`, `bridge.ts`, `mockBridge.ts`, and `DocumentStudio.tsx`; add `frontend/src/components/SearchPalette.tsx`, `MarkdownEditor.tsx`, `SplitView.tsx`.
- Mermaid SVG/PNG export uses the already bundled `mermaid` package; do not fetch `mermaid.ink` for exports.

### TDD acceptance criteria

- [ ] `search_library` finds title/body matches across `Transcript/`, `Summary/`, and legacy layouts; ranking is deterministic; a query with no hits returns `[]`.
- [ ] Search rejects paths outside `Output/` and picked roots (PermissionError translated to `{ok: false}`).
- [ ] Save writes atomically, refuses a stale `expected_mtime` (optimistic concurrency), and rejects non-UTF-8/oversized payloads.
- [ ] Editor save emits `library_updated`; PDF re-export runs under the single-job lock and reports `result_dir`.
- [ ] Retry Failed Only re-queues exactly the failed IDs, caps at 10, and is refused while another job is active.
- [ ] Frontend typecheck/build pass; mock bridge exercises search, save conflict, retry and diagram downloads.
- [ ] Dark and Light themes at `1024×700` and `1280×800`: no clipped/wrapped action bars.

---

## v1.4 — No-Caption Audio & Multi-Video Synthesis

**Goal:** cover videos without captions and turn several videos into one deliverable.

### Scope

1. **Audio transcription fallback.**
   - When YouTube has no manual/original automatic captions, optionally acquire audio and transcribe via an OpenAI-compatible Whisper endpoint (OpenAI, Groq) using the configured API key/base URL.
   - Optional **local Whisper** is allowed only if it stays lightweight and portable; decide via ADR before implementation (model download size, no system Python packages, no CUDA requirement).
   - Produced transcripts use the same Markdown layout, timestamps, frontmatter, and archive entry as caption-based transcripts.
2. **Local media drag-and-drop.**
   - Accept `.mp3`, `.mp4`, `.m4a`, `.wav` dropped onto New Batch / Manual Summarize.
   - Read duration/metadata without `ffmpeg` (mutagen/PyAV decision in ADR); send the file path through a validated bridge method.
   - Run the same transcription → summary → PDF pipeline with the shared job lock.
3. **Multi-Video Meta-Summary.**
   - Select 2–10 library items (or a playlist) and synthesize one cross-video comparison or master guide.
   - New preset(s): `[Comparison]`, `[Master Guide]` with explicit citation rules to each source video.
   - Output is a new Markdown/PDF artifact under `Output/<Channel or Meta>/Summary/` with links back to all sources.

### Architecture notes

- New `src/audio_transcriber.py`: provider-agnostic HTTP client using `requests`, chunked uploads, retry/backoff, strict secret scrubbing; never log API keys or raw audio paths more than necessary.
- `src/ytdlp_engine.py`: add an audio-only fetch path (`--extract-audio` needs a decoder; prefer downloading the best audio-only stream that needs no `ffmpeg` post-processing, or document the ADR exception explicitly). Anti-429 rules still apply.
- Extend transcript metadata with `source: captions|whisper|local-file` so the library can badge provenance.
- Meta-summary orchestration in `src/summarizer.py` + `src/orchestration.py`; reuse Map-Reduce chunking per source, then a reduce pass across sources.
- Bridge methods: `transcribe_local_files(paths)`, `start_meta_summary(paths, preset_id, ...)`, `pick_media_files()`.
- Frontend: drag-and-drop zone in `NewBatch.tsx`/`ManualSummarize.tsx`; multi-select mode in `Rail.tsx`; Meta-Summary launcher with source list.

### TDD acceptance criteria

- [ ] Caption-less video triggers the fallback only when enabled; a failed transcription becomes one scrubbed `[WARN]` and does not abort the batch.
- [ ] Whisper client tests cover success, 401/429/5xx, timeout, oversized file, and secret redaction (all HTTP mocked).
- [ ] Local file import validates extension/size, rejects paths outside picked roots, and produces the standard Markdown structure.
- [ ] Meta-summary requires 2–10 sources, cites every source video at least once, and writes one combined `.md` (+ optional PDF) with `result_dir`.
- [ ] Job lock prevents download/summary/meta-summary/transcription overlap; cancellation is honoured between chunks/sources.
- [ ] Portable invariants hold: no `ffmpeg`, Node, Deno, or system service required at runtime (or an approved ADR exception).
- [ ] Dark/Light UI at both target sizes; drag-over state is accessible (keyboard alternative exists).

---

## v1.5 — Knowledge Base Sync & Automation

**Goal:** push results into a knowledge base and keep channels/playlists fresh automatically.

### Scope

1. **One-click Obsidian / Notion export.**
   - Obsidian: write a vault-ready folder with YAML frontmatter (title, channel, date, url, video_id, tags, preset), wiki links/backlinks, and asset links.
   - Notion: create/update pages via the Notion API using a user-supplied integration token (stored only in portable config, never logged).
   - Show a preview + destination picker before writing; never overwrite without confirmation.
2. **Watched Channels / Playlists incremental sync.**
   - Save watched sources; on **Sync**, resolve the channel/playlist and fetch only uploads newer than the last successful sync marker.
   - Persist sync state in `data/sync_state.json` (portable, gitignored), including last timestamp and last seen video IDs.
   - Respect the archive, 10-video cap per run, sequential fetching, and cooldowns.
3. **In-app update checker + preset packs.**
   - Check the GitHub Releases API for a newer `YTTranscript` version; show release notes and a link, never auto-install.
   - Export/import a **preset pack** as JSON with schema version, names, tags, and prompts; validate and preview before applying.
   - Backup/restore `data/prompts.json` atomically.

### Architecture notes

- New `src/sync_manager.py` (watched sources + state) and `src/exporters/` extension or `src/knowledge_export.py` for Obsidian/Notion.
- Notion/Obsidian writes must use `Output/` or an explicitly picked vault folder; validate with the same root policy as `open_result_folder`.
- GitHub check uses `requests` with a User-Agent, timeout, and no token; cache the result for the session and fail silently offline.
- Preset pack schema lives in `src/prompt_manager.py` with `PACK_VERSION`, deterministic ordering, and merge strategies (`skip`, `overwrite`, `rename`).
- Bridge methods: `pick_vault_folder()`, `export_to_obsidian(...)`, `export_to_notion(...)`, `list_watched_sources()`, `save_watched_source(...)`, `sync_watched_source(...)`, `check_app_update()`, `export_preset_pack()`, `import_preset_pack(payload, strategy)`.
- Frontend: a **Knowledge** settings section, watched-source manager, sync status/result banner (reuse Open Result Folder), update banner.

### TDD acceptance criteria

- [ ] Obsidian export writes valid YAML frontmatter, stable tags, backlinks, and asset links; a dry-run preview lists exact file paths.
- [ ] Notion client tests cover auth failure, rate limit, pagination, and secret scrubbing (HTTP mocked).
- [ ] Watched-source sync fetches only new IDs, updates `sync_state.json` atomically, and skips unchanged runs with zero network fetches.
- [ ] Sync obeys the 10-video cap and single-job lock; a 429 halts the run and notifies without retrying in a loop.
- [ ] Update check compares semantic versions correctly, handles offline/404/rate-limit, and never downloads or executes anything.
- [ ] Preset pack round-trips all five built-ins + custom presets; import rejects malformed/unknown schema versions without touching existing prompts.
- [ ] Portable storage only: no `%APPDATA%`, registry, or cloud requirement; Notion token never appears in logs/events/error.log.
- [ ] Clean-room frozen `.exe` smoke passes before tagging.

---

## How to Start a Milestone

1. **Branch from `main`:** `git checkout main && git pull` (when a remote exists) → `git checkout -b feat/v1.3-search-editor` (or the milestone's short name). Never reuse `feat/v1.2-ui-studio` or move existing tags.
2. **Record the baseline:** run `py -3.12 -m unittest discover -s tests -p "test*.py"` and the frontend checks; note the count in `docs/PROGRESS.md`.
3. **Write the plan:** update `docs/PROGRESS.md` with the stage breakdown and a "Resume here" line before coding.
4. **Strict TDD:** for each slice write a failing test first (`red`), implement the minimum (`green`), then refactor. One stage per commit; verify `py_compile`, imports, backend tests, and frontend `tsc --noEmit` + `vite build`.
5. **Keep the invariants:** zero-CDN offline frontend (fonts/scripts bundled), portable WebView2 profile at `app_root()/data/webview/`, `app_root()` next to `YTTranscript.exe` vs bundled assets from `sys._MEIPASS`, strict secret scrubbing, single-job lock, sequential 10-capped anti-429 fetching, native-language captions by default.
6. **Package and smoke:** rebuild `frontend/dist`, run PyInstaller (`YTTranscript.spec`), `py -3.12 scripts/package_portable.py`, then a clean-room extraction of the ZIP and `YTTranscript.exe --smoke 4.5 --smoke-out probe.json`. Require exit `0`, `mode:"real"`, `ready:true`, `errors:[]`, portable `data/webview/`, and no `error.log`.
7. **Close:** update `CHANGELOG.md`, `README.md`, `docs/PROGRESS.md`, merge `--no-ff` into `main`, re-run the full suite on `main`, then create the annotated tag. Do not push without the user's explicit approval.
