# YTTranscript v1.13 — Portable YouTube Transcript & AI Summary Studio

A zero-install Windows 10/11 desktop app that saves a video's **original-language captions** as a rich Markdown transcript and can generate **AI summaries** with optional PDF and HTML exports. **v1.8.0 Phase A (released 2026-12-12)** adds on-demand `ffmpeg.exe`, four cloud **speech-to-text** providers, an offline **local `whisper.cpp`** engine (CPU/OpenBLAS or NVIDIA CUDA, no API key), a **YouTube no-caption fallback**, **meeting / local-media intake** to `Output/_Meetings/` and `Output/_LocalMedia/`, and the built-in **Minutes of Meeting (MoM)** preset. v1.5 adds the **Editorial HTML Reader** (one self-contained, offline `.html` per summary with inline vector diagrams, a collapsible TOC, copy buttons and a light/dark toggle), **one-call batch diagram rendering** in the Studio, a unified Export menu with a `.md` + `.html` + `.pdf` bundle, and the five v1.4.0 diagram polish fixes. v1.4 completed the **Editorial Diagram Suite**: 18 diagram skills across six families, rendered as deterministic offline vector SVG in the Studio and as vector-native PDFs (0 raster images, selectable text), while the saved `.md` stays portable Mermaid. The dedicated Editorial Flowchart preset keeps its validated `yt-flowchart-json` path and zero-plugin Obsidian hybrid `.md`. The PyWebView + React Studio (warm editorial Dark/Light themes) and the portable backend are unchanged. Everything stays inside one folder you can copy, move, or share. **v1.11.0 adds Multi-Video Meta-Summary:** select 2–10 library items (YouTube, meetings, or local media) and synthesize one cited document into the isolated `Output/_MetaSummaries/` folder — five synthesis modes, a preflight inspector that triages music/lyrics, duplicates, and too-short sources into a Skipped & Outlier Sources section instead of forcing them into the synthesis, Direct or 2-Pass Map-Reduce execution, strict `[S1]..[SN]` citation integrity, and a deterministic Source Index appended from the original metadata. **v1.12.0 adds a Dual-Language UI (EN ↔ ID):** switch the whole interface between English and Bahasa Indonesia instantly from the Rail or Settings; the choice persists in the portable config (`ui_language`) and never changes preset file tags, system prompts, or transcript/summary output language. **v1.13.0 adds Actual Token Usage Tracking:** every summary and meta-summary records the real input/output/total tokens and call count reported by the provider (never estimated, with a `partial` flag when a call reports no usage), surfaces as a neutral mono pill in the Document Studio, completion banner, and Live Pipeline, and omits the pill entirely for legacy documents. The same release makes Meta-Summary discoverable from both Rails and explains the 2-source minimum in English and Bahasa Indonesia.

> **Release status - v1.13.0.** Actual Token Usage Tracking & Meta-Summary Discoverability on top of the released v1.12.0 UI Dual-Language EN ↔ ID: provider-reported input/output/total tokens and call counts persisted in summary and meta-summary frontmatter, a thread-safe multi-call accumulator with a `partial` flag, and one neutral JetBrains Mono `tabular-nums` pill in the Document Studio, completion banner, and Live Pipeline — rendered only when usage exists, with a `*` on partial totals. The expanded Rail keeps its Meta-Summary Select visible (disabled with a bilingual tooltip below 2 eligible sources), the collapsed 60px Rail gets a compact Meta-Summary icon that expands and enters selection mode, and Synthesize explains the 2-item minimum; select mode exits safely if the library drops below 2 sources. Legacy documents and old job frames show no pill, and security invariants are unchanged. The app version is `1.13.0`; it is released on `main` at `64a88cb` and tagged `v1.13.0`. **v1.12.0 is the previous released version on `main`** (merge `27116f7`, 2026-12-14, UI Dual-Language EN ↔ ID: persistent `ui_language`, instant Rail/Settings switchers, full workspace/Settings/Meta-Summary localization, standardized `error_code`s, and the Radix Mauve Dark + Tomato theme); v1.11.0 shipped earlier (merge `2dd316b`, 2026-12-14, Multi-Video Meta-Summary: Library multi-select with a batch-completion shortcut, a Meta-Summary Studio modal with live preflight, five synthesis modes, `source_type` on every library record, isolated `Output/_MetaSummaries/` documents, and PDF/viewer frontmatter stripping); v1.10.0 shipped earlier (2026-12-13, UI/UX overhaul: collapsible rail, WCAG AA tokens, Live Recorder handoff, safe Library rename/delete, journaled self-hosted Doppio One/Fog Sans fonts, themed Radix `Select` everywhere, split Settings modules); v1.9.0 shipped earlier (merge `7d0ad25`, Phase C Live Meeting Audio Recorder, ADR 0013); v1.8.2 shipped earlier (annotated tag `v1.8.2`, merge `acbaadf`); v1.8.1 and v1.8.0 shipped earlier; v1.7.0, v1.6.0, v1.5.1, v1.5.0, v1.4.0, v1.3.2, v1.3.1 and v1.3.0 shipped earlier; v1.2.1 remains at `cf02837`, and v1.1 is frozen at `c4116cd`. Release artifacts and checksums are recorded in [`CHANGELOG.md`](CHANGELOG.md) and [`docs/PROGRESS.md`](docs/PROGRESS.md).

> **Roadmap:** the deferred backlog is in [`ROADMAP.md`](ROADMAP.md). The shipped module map and data flow are in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md); decisions are in [`docs/adr/`](docs/adr/) (0010 covers the v1.7.0 workflow suite; 0009 covers multi-provider + DPAPI vault; 0012 local whisper.cpp; 0013 the Phase C live recorder). The task-oriented User Guide is [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md).

### v1.3 highlights

- **Editorial Flowchart** preset: the model returns a validated `yt-flowchart-json` schema (1–2 diagrams, up to 9 nodes each); the app renders Light/Dark editorial SVGs deterministically, with automatic orientation for wide horizontal flows.
- **Document Studio upgrades:** live theme-synced SVG cards, **Fit / 100%** zoom, **Copy JSON**, **Export SVG**, and self-contained **Export HTML** alongside the existing PDF export.
- **Direct vector PDF:** SVG → PDF without rasterization, automatic A4 Portrait/Landscape sizing, one page per diagram (≈200 KB for a 9-node diagram, text selectable).
- **Obsidian without plugins:** each summary is one hybrid `.md` with a deterministic Mermaid preview above a collapsed `yt-flowchart-json` source; the Studio shows only the live vector viewer.

### v1.13.0 Actual Token Usage & Meta-Summary Discoverability highlights (2026-12-14)

- **Real usage, never estimates:** OpenAI-compatible/Ollama, Anthropic, and Gemini responses are parsed for provider-reported input/output/total tokens; a thread-safe accumulator sums every call in a summary or meta-summary run and sets `partial: true` when any call reports no usage.
- **Portable metadata:** summary and meta-summary Markdown frontmatter now carries `ai_provider`, `ai_model`, `input_tokens`, `output_tokens`, `total_tokens`, and `ai_calls` (plus `usage_partial` only when incomplete). Legacy documents without those keys remain valid and unchanged.
- **One calm pill everywhere:** the same neutral JetBrains Mono `tabular-nums` pill appears in the Document Studio metadata row, the job completion banner, and the Live Pipeline `done` header. It shows the grouped total, adds `*` for a partial total, puts provider/model/input/output/calls in the tooltip and `aria-label`, and renders nothing when usage is missing.
- **Meta-Summary is discoverable:** the expanded Rail keeps its Select entry visible at all times and disables it with a bilingual 2-source explanation; the collapsed 60px Rail exposes one compact Meta-Summary icon that expands the Rail and enters selection mode; Synthesize explains the 2-item minimum, and selection mode exits safely if the library drops below 2 eligible sources.
- **Bilingual by default:** every new usage label, tooltip, hint, and aria-label is defined in both English and Bahasa Indonesia; UI language remains independent of content language.

### v1.12.0 UI Dual-Language EN/ID highlights (2026-12-14)

- **Persistent interface language:** `ui_language` (`en` | `id`, default `en`) lives in the portable config; invalid values normalize to `en`, writes are strictly validated (`INVALID_INPUT`, nothing persisted on failure), and saves go through the normal atomic config path — the DPAPI vault is never touched.
- **Instant switchers:** an EN/ID toggle in the left Rail (segmented when expanded, single toggle when collapsed) and a UI-language control in Settings → Engine & Appearance. Switching re-renders every surface immediately — no restart, no reload — with optimistic apply and rollback if the backend write fails.
- **Full localization:** every workspace view (New Batch, Live Pipeline, Manual Summarize, Document Studio, Meetings & Media / Live Recorder, Watchlist, Rail/library), the Meta-Summary modal, all five Settings sections, toasts, and job stage labels render in both English and Bahasa Indonesia from one typed dictionary (`frontend/src/lib/i18n.ts`).
- **Localized errors:** backend failures carry stable `error_code`s (`BUSY`, `INVALID_INPUT`, `NOT_FOUND`, `PATH_DENIED`, `WRITE_FAILED`, `VAULT_LOCKED`, `NETWORK_ERROR`, `PROVIDER_NOT_CONFIGURED`, plus the `META_*` family) while English `error` text stays verbatim; the frontend localizes messages by code.
- **UI ≠ content language:** the interface toggle never changes preset file tags, system prompts, or the output language of transcripts/summaries (including the Meta-Summary output language) — those remain their own independent settings.
- **Dark theme, Radix colors:** Dark Mode now uses the Radix Colors v3 Mauve Dark neutrals with a Tomato accent — solid Tomato controls with dark text, Tomato-11 for accent text and links — mapped onto the existing alpha-aware tokens so every opacity utility keeps working and WCAG AA contrast is preserved.

### v1.11.0 Multi-Video Meta-Summary highlights (2026-12-14)

- **Five synthesis modes:** Master Guide, Comparison Matrix, Actionable Playbook / SOP, Consensus vs. Debate, and Study / Q&A Pack — each with its own section blueprint in English or Bahasa Indonesia.
- **Preflight inspector:** every candidate source is measured (words, chars, estimated tokens, detected language) and deterministically flagged when it is empty/too short, music or lyrics, a possible duplicate, or summary-only; flagged sources can be unchecked in one click, and the metrics pill (sources · tokens · strategy) updates live.
- **Outlier triage, never forced synthesis:** a strict signal-filter pass classifies each source, duplicates merge their citations, and off-topic/music sources land in a dedicated Skipped & Outlier Sources section instead of being bridged into the topic; multi-topic source sets are grouped by cluster rather than forced into a fake common thread.
- **Citation integrity:** only `[S1]..[SN]` citations survive (invalid ones are stripped and counted), invented URLs are banned, and a deterministic Source Index table is appended from the original metadata.
- **Library integration:** multi-select in the left rail (meta-summaries are outputs, never inputs), a `Meta-Summary (N)` shortcut on the batch completion banner, `source_type` on every library record, and Document Studio provenance (mode, strategy, source list) for meta documents in `Output/_MetaSummaries/`.
- **Clean rendering:** PDF export and the Studio viewer strip leading YAML frontmatter, so internal keys (`source_type`, `sources:`) never appear on page 1 or in the document body.

### v1.10.0 UI/UX overhaul highlights (2026-12-13)

- **Left rail & focus:** collapsible four-zone rail (60px ↔ 268px) with flat entrances (YouTube Batch, Live Recorder, Import Media, Manual Summarize, Watchlist), inline REC/PAUSED/TEST status at zero layout shift, lazy library thumbnails, and at most one solid primary CTA per panel/state everywhere.
- **Live Recorder above the fold:** dynamic page titles follow the rail, the capture-mode cards became a one-row segmented control, microphone/system dropdowns sit side-by-side in Dual Track, Test Audio and Start Recording share one footer, and the stopped session auto-selects in the Review & Transcribe handoff panel — Local recordings stays visible at 1280×820.
- **Library management:** rename (inline edit, collision-checked file + title updates across transcript/summary/PDF) and delete (two-step inline confirmation, traversal-proof) for every library item, from the Document Studio.
- **Typography & controls:** offline self-hosted Doppio One (display/H1, always weight 400) and Fog Sans (body) with JetBrains Mono for numbers; a measured type scale locked by token tests; all selects are themed Radix selects (truncating trigger, `z-[70]` popup, empty-value sentinel) and checkboxes share one dark themed primitive.
- **Settings, decomposed:** the 2,684-line Settings monolith is now a 305-line shell plus five section modules; the modal traps focus, restores it on close, and reports Unsaved changes vs All changes saved without layout shift.

### v1.9.0 Phase C highlights (2026-12-13)

- **Dual-track live capture:** the Live Recorder tab records the microphone and the Windows system output (WASAPI loopback) on independent tracks, with native device channels/rates, a dedicated COM worker thread and wall-clock silence padding so an idle loopback never stalls the timeline. System audio defaults to **Auto (Active Windows Output)**, so switching speakers/headphones/FxSound is followed without restarting the app.
- **Crash-safe sessions:** 60-second per-track WAV segments under `data/recordings/`, atomic `manifest.json`, pause/resume (streams released while paused), WAV header repair + orphan adoption after a crash, disk guards (<2 GB warn / <250 MB auto-stop), mic-silence detection and a bounded graceful finalize on window close.
- **Explicit dual-track transcription:** microphone becomes `You`, loopback becomes `Remote` / `Remote 1..N` (cloud diarization or offline `whisper_local`), silent tracks are skipped, and the merged chronological transcript lands in `Output/_Meetings/` with the `meeting_mom` preset. Without ffmpeg a pure-Python WAV concat/downmix path is used up to the 18 MB passthrough limit; deleting the local recording is opt-in and only after full success.
- **Live Recorder UI:** Import File / Live Recorder tabs in Meetings & Media, a local-only privacy banner, device pickers + Refresh, 10-second Test Audio, dual level meters (~7 Hz), a large timer, contextual warnings, a crash-recovery banner with 2-step discard, and the post-recording handoff form. A persistent **REC/PAUSED** pill in the sidebar jumps to the recorder from any page.

### v1.8.0 Phase A highlights (released 2026-12-12)

- **Cloud speech-to-text:** four pure-REST providers — Google Gemini, Speechmatics, Deepgram and AssemblyAI — with a write-only DPAPI key per provider (`stt:<provider>`), Indonesian–English code-switch defaults, optional diarization and long-meeting chunking with resumable checkpoints.
- **Audio engine on demand:** Settings → Engine installs `bin/ffmpeg.exe` (never bundled in the ZIP). It powers voice-only 16 kHz extraction and 25-minute/18-MB chunking; a small native `.mp3`/`.m4a`/`.wav` can still be transcribed without it.
- **YouTube no-caption fallback:** when a video has no usable caption track, public videos go straight to Gemini; everything else downloads audio only and runs the chunked STT pipeline. Videos with captions keep the fast caption path untouched.
- **Meetings & Media:** Rail → **Meetings & Media** picks a local audio/video file through the native Windows dialog and writes `Output/_Meetings/<YYYY-MM-DD_Title>/` or `Output/_LocalMedia/<Title>/` — a transcript with metadata (mode, participants, STT model, duration) plus an optional summary. Re-summarize later in Document Studio without re-running STT.
- **Minutes of Meeting (MoM):** the new `meeting_mom` preset produces Executive Summary, Key Takeaways, Key Decisions, an Action Items table with **PIC / Owner / Deadline / Status**, and Open Questions & Risks. An optional participant list is mapped to `[Speaker N]` labels only when the dialogue supports it — never invented.

### v1.7.0 highlights

- **In-app update checker:** optional startup check against GitHub Releases (Settings → Engine → **Check for Updates** for a manual check) with release notes and a dismissible "new version available" pill. It never downloads or installs anything — the existing SHA-256-verified `yt-dlp.exe` updater is unchanged.
- **Obsidian & Notion export:** one-click **Export to Obsidian** writes a vault-ready Markdown note with YAML frontmatter plus its local images under `assets/`; **Export to Notion** creates a page from the summary via the Notion API. Both live in Settings → **Exports** with optional auto-export after each summary. The Notion integration token is stored only in the DPAPI vault (`data/secrets.dat`), write-only — it never appears in `config.json`, the UI, or logs.
- **Watchlist sync:** watch YouTube playlists and channels (Rail → **Watchlist**), hit **Check** or **Check All** to discover new uploads with a metadata-only scan (your configured cookies file is honored, so private/unlisted playlists work), then select up to your batch cap — e.g. `Selected: 3 / 10 max per batch` — and **Download & Summarize Selected**, or **Mark as Seen** to dismiss without downloading. Already-downloaded and dismissed videos never reappear as new, and the Rail badge counts unseen videos across restarts. Watched sources live in `data/watchlist.json` (portable, never committed or shipped in the ZIP).

### v1.6.0 highlights

- **Multi-provider AI:** named Provider Profiles for OpenAI-compatible endpoints (OpenAI, NVIDIA NIM, OpenRouter, Ollama/LM Studio, custom), Anthropic and Google Gemini (native header auth), with Fetch Models per profile.
- **Saved & Recent Models:** pin favorite `(profile, model)` combos and reuse automatically recorded recent ones from Settings or the one-click AI switcher in New Batch / Manual Summarize.
- **DPAPI vault:** API keys are encrypted in `data/secrets.dat`, write-only (Replace/Clear, 4-character hint), auto-migrated from legacy plaintext config; on another PC they show as locked and ask for re-entry while all settings stay intact.
- **Blank model workflow:** templates ship with no preset model — save your key, Fetch Models, pick one; summaries fail fast with a clear message until a model is selected.

### v1.5.1 security patch

- The exported **HTML Reader** now treats summary text as untrusted: raw HTML from the model is escaped, remote images become their alt text (no zero-click beacon), dangerous link schemes are defused, and only `http(s)` source URLs are linked.
- `open_path` / `reveal_in_explorer` now enforce the same output-root allowlist as every other native shell action.

### v1.5 highlights

- **Editorial HTML Reader:** one summary `.md` becomes one self-contained `.html`: inline CSS/JS, paired light/dark vector SVG diagrams, collapsible TOC, copy buttons, metadata header and a print stylesheet. No CDN, no fonts, no images, no external URL except the video's own source link.
- **One batch call per document:** the Studio resolves every Mermaid fence with a single `render_mermaid_editorial_batch` bridge call instead of one round-trip per diagram.
- **Unified Export menu** in the Document Studio (PDF / HTML / Markdown / Bundle), Rail quick exports, and a `FlowchartCard` hover toolbar (Copy SVG / Save .svg / View Source). A Bundle writes consistent `.md` + `.html` + `.pdf` into one validated folder.
- **Diagram polish:** quadrant label leaders, state-machine outer-gutter return edges, higher-contrast dark gridlines, compact 6+ participant sequences and wrapped wide pipelines, and ER verb wrapping.

### v1.4 highlights

- **18 diagram skills, 6 families:** flow/architecture/swimlane/pipeline/process/procedure, tree/concept-map/fishbone/treemap, layer-stack/flywheel, sequence/state-machine, ER schema, and bar/line/quadrant charts.
- **Vector-native PDF:** diagrams are placed inline in their own section as true vector art (0 raster images, selectable text), with the heading and diagram in one atomic row and ~100-115 KB for a multi-diagram summary.
- **Studio/PDF parity:** existing saved `.md` flowcharts upgrade to editorial vector on load and export, falling back to Mermaid only when a block cannot be parsed.
- **Portable `.md`:** summaries keep standard Mermaid plus a `%% editorial: <skill>` comment, so Obsidian and GitHub render them with zero plugins.

---

## Requirements

**System (mandatory)**

- **Windows 10 (version 1809 or newer) or Windows 11, 64-bit.** The portable ZIP targets `win64`.
- The system **Microsoft Edge WebView2 Runtime** (preinstalled on Windows 11; install the free Evergreen runtime once on Windows 10 — no administrator rights are needed for the per-user runtime).
- About **130 MB** for the extracted app, plus room for `Output/`, `data/recordings/`, and optional Whisper models (up to ~1.5 GB per model).
- No administrator rights, no installer, no Node.js runtime, no online account, and no cloud service is required to launch and use the app.

**Optional components**

- **`ffmpeg.exe` (installed on demand)** — Settings → Engine downloads the official static build into `bin/ffmpeg.exe`. It powers meeting/local-media extraction, YouTube no-caption audio download and chunking, Live Recorder stitching beyond the pure-Python 18 MB passthrough limit, and local Whisper input. The portable ZIP never bundles it.
- **NVIDIA CUDA GPU** — only for the `cuda12` / `cuda11` local Whisper runtimes (CUDA 12.4+ or 11.8+ driver). The `blas` and `cpu` runtimes run on any 64-bit CPU.

**API keys (only for the features that need them)**

- **AI provider key** — required only for AI summaries, manual summaries, and meta-summaries. Use any OpenAI-compatible endpoint (OpenAI, NVIDIA NIM, OpenRouter, Ollama, LM Studio, custom), Anthropic, or Google Gemini. Keys are write-only and encrypted in the Windows DPAPI vault.
- **Cloud STT key** — required only for cloud speech-to-text: Gemini, Speechmatics, Deepgram, or AssemblyAI, one write-only DPAPI key per provider (`stt:<provider>`). Gemini can reuse the active AI key.
- **Offline and keyless by design:** YouTube caption downloads, local `whisper.cpp` transcription (CPU or CUDA), live microphone + system-audio recording, and every Studio/PDF/HTML render work with no API key and without uploading audio. Internet is used only for YouTube fetches and the AI/cloud-STT calls you explicitly start.

**Developer build (not needed to run the app)**

- Python **3.12** (`py -3.12`), Node.js **18+** with npm, and the packages in `requirements.txt`; see [Build from source](#8-build-from-source-developers).

---

## 1. Quick start

1. Extract **`YTTranscript-v1.13.0-Portable-win64.zip`** anywhere (local disk or USB drive).
2. Use the folder containing `_internal\`, `bin\`, `data\`, `Output\`, `assets\`, and `README.md`. Do **not** run the `.exe` from a `build\` folder — that is a PyInstaller intermediate and will fail with `python312.dll` errors.
3. Double-click **`YTTranscript.exe`**. On first launch, `data/config.json`, `data/prompts.json`, and `data/archive.txt` are created from safe defaults; `data/webview/` holds the portable WebView2 profile. No API key is ever shipped.
4. Windows SmartScreen may warn about an unsigned portable executable: **More info → Run anyway**.

```text
YTTranscript/
├── YTTranscript.exe
├── _internal/                        # python312.dll, PyMuPDF, PyWebView/WebView2,
│                                     # bundled React Studio (frontend/dist)
├── bin/yt-dlp.exe                    # swappable external engine
├── assets/fonts/*.ttf                # Host Grotesk, Carlito x4, JetBrains Mono
├── data/                             # config, prompts, archive, webview profile
├── Output/                           # transcripts, summaries, PDFs, assets
└── README.md
```

---

## 2. Output layout

```text
Output/<Channel>/
├── Transcript/
│   └── YYYY-MM-DD - Video Title.md          # ALL new transcripts
├── Summary/
│   ├── YYYY-MM-DD - Video Title [Exhaustive].md
│   └── YYYY-MM-DD - Video Title [Exhaustive].pdf   # optional
└── assets/
    └── <video_id>.jpg                       # shared thumbnail
```

- New transcripts link to the shared thumbnail with `![Thumbnail](../assets/<video_id>.jpg)`.
- Each preset writes its own `[Tag]` filename, so different summaries never overwrite each other.
- **Backward compatible:** v1.0 transcripts at `Output/<Channel>/*.md` are never moved or rewritten; the AI Summary tab finds both layouts and skips `Summary/` and `assets/`.

Meeting and local-media intake uses the same document shape in its own roots:

```text
Output/_Meetings/<YYYY-MM-DD_Title>/
├── Transcript/<Title>.md          # YAML: title/date/mode/participants/STT/duration
├── Summary/<Title>_meeting_mom.md # optional (any preset)
└── assets/

Output/_LocalMedia/<Title>/         # same Transcript/ + Summary/ layout
```

The Library, Document Studio and every exporter treat each event folder like a channel, even though these documents have no `video_id` or `source_url`.

---

## 3. New Batch view

The Studio opens on **New Batch**. Paste YouTube URLs (videos, Shorts, playlists, channels) or load a `.txt` file. Up to **10 new videos** are processed **sequentially** with a randomized **45–75 s cooldown**, `--sleep-requests 1.5 --sleep-subtitles 5`, native-language captions only (manual first), and an archive-based skip list. A 429 response halts the queue immediately.

- **Auto-Summarize** (off by default) runs the selected preset inside the existing cooldown window; the last video has no trailing cooldown.
- Summary or PDF failures are logged as `[WARN]` and never stop the download batch.
- **Start Batch**, **Pause/Resume**, **Cancel**, and **Open Output** are in the view/rail. Only one job (download, summary, PDF, or update) can run at a time.
- The **Live Pipeline** view shows the four-stage stepper, counters and a collapsible technical log; when a job finishes, a one-click **Open Result Folder** button opens the exact `Output/` folder that holds the new files (transcripts, summaries, or a re-exported PDF). **Document Studio** renders summaries/transcripts with tables, `[MM:SS]` timestamp pills and live Mermaid diagrams.

Each transcript is a clean `.md` with frontmatter, chapter headings, clickable `[MM:SS]` links, and a `## Verbatim Transcript` section. Plain-text and `.srt` files are not produced.

### Meetings & Media (v1.8.0 Phase A)

Rail → **Meetings & Media** turns a local recording into the same Library document shape:

- Choose **Meeting (MoM)** or **Local Media**, then **Choose Audio / Video File** — the native Windows picker returns the real path (browser drag-and-drop cannot in PyWebView).
- Supported: `.mp4`, `.mkv`, `.webm`, `.mov`, `.m4a`, `.mp3`, `.wav`, `.ogg`, `.opus`, `.flac`.
- Set the title (auto-filled), an optional participant list in Meeting mode, the summary preset (defaults to **Minutes of Meeting (MoM)**) and **Auto-Summarize**.
- The pre-flight strip shows the active STT provider, its key status and the audio-engine status, with one-click links to Settings → **Transcription** / **Engine**.
- **Transcribe & Summarize** (or **Transcribe Only**) streams through the Live Pipeline: extract audio → transcribe chunk *N* / *M* → save transcript → summarize → export. The transcript is written before the summary, so a failed summary never costs the transcript and you can re-summarize in Document Studio later.

### Live Recorder (v1.9.0 Phase C)

The **Live Recorder** tab captures a meeting directly from this PC:

- Choose **Dual Track**, **Mic Only** or **System Audio Only**, pick the WASAPI microphone and/or the loopback twin of the default output, and optionally run a 10-second **Test Audio**. No stream opens until you press Record or Test.
- While recording, the privacy strip states *nothing is uploaded until you click Transcribe*; the timer, segment count and two level meters update in real time, and the topbar pill marks **REC** or **PAUSED** from every page.
- **Pause** releases the hardware streams; **Stop** only finalizes the files. A crash-recovery banner offers **Recover** or **Discard** for interrupted sessions.
- Select a finished session, set the title/participants/local speaker and preset, then **Transcribe & Generate MoM**. The microphone is labelled `You`, the loopback `Remote`/`Remote 1..N`, and the result lands in `Output/_Meetings/` like any other meeting. **Delete local recording after successful transcription** is opt-in (default off) and never runs after a partial or cancelled job.

When a YouTube video has **no caption track**, the download worker uses the same STT provider automatically (toggle in Settings → Transcription). Public videos are sent as a Gemini URL with zero download; other cases download audio only and chunk it. Videos with captions keep the existing fast path, and a missing STT key skips the video with an actionable warning instead of failing the batch.

### Local Whisper (offline, keyless)

Settings → **Transcription & Archive** also offers **Local (whisper.cpp)** as the STT provider for meetings, local media, Live Recorder tracks, and YouTube videos without captions:

- **Runtime:** choose **OpenBLAS CPU** (~21 MB, recommended for CPU), **Standard CPU** (~9 MB), **NVIDIA CUDA 12.4** (~702 MB), or **CUDA 11.8** (~731 MB). It installs into `bin/whisper/` with SHA-256 verification and an atomic swap; a failed CUDA run retries on CPU (`--no-gpu`).
- **Model:** download a GGML model into `data/models/whisper/` — `tiny` (~78 MB), `base` (~148 MB), `small` (~488 MB, default), `large-v3-turbo-q5_0` (~574 MB), or `medium` (~1.5 GB). Downloads are cancelable and verified; deletion is a two-step action.
- **Readiness:** the panel shows a Runtime / Model / FFmpeg checklist with one fix per missing item. `ffmpeg.exe` is required to produce 16 kHz mono input.
- **Privacy:** transcription runs entirely on this PC — no API key, no upload, no per-minute cost. Local Whisper does not diarize; use a cloud provider when speaker labels are required.

---

## 4. Manual Summarize & Document Studio

Use **Manual Summarize** for transcript **File(s)** or a **Folder** (including legacy v1.0 layouts); the Studio shows the discovered count. Choose a preset, optionally edit its system prompt, then click **Generate Summary**. **Document Studio** shows the selected item's Summary/Transcript tabs, preset switching, **Re-summarize**, **Export/Open/Re-export PDF**, **Copy Markdown**, and **Show in Folder**; editorial-flowchart summaries additionally show the inline diagram viewer plus **Export SVG**, **Export HTML** and **Copy JSON**.

| Preset | File tag | Purpose |
|---|---|---|
| Exhaustive Analyst | `[Exhaustive]` | Auto-classifies Instructional / Discussion / Keynote; executive summary, in-depth breakdown with `[MM:SS]` citations, 5–10 data points, action checklist, conditional Mermaid. |
| Executive Brief | `[Brief]` | Core thesis, 3–5 key pillars, strategic implications, top 3 actions. |
| Deep Study Notes | `[Study Notes]` | Concepts, mental models, examples, glossary, optional concept map. |
| Actionable SOP / Playbook | `[SOP]` | Prerequisites, exact tools/commands, timestamped steps, verification checklist. |
| Minutes of Meeting (MoM) | `[MoM]` | Executive Summary, Key Takeaways, Key Decisions, Action Items table (`Task \| PIC / Owner \| Deadline \| Status/Notes`), Open Questions & Risks; optional participant mapping. |
| Editorial Flowchart | `[Flowchart]` | 1–2 validated Flowchart JSON diagrams (4–9 nodes, real decisions/branches) rendered as deterministic vector SVGs in the Studio and PDF. |
| Custom Prompt | `[Custom]` | Editable starter template. |

- **Save Prompt** writes your edit to `data/prompts.json`; **Reset Default** restores the built-in text. Unsaved edits are still used when you click Generate.
- **Map-Reduce** summarization kicks in automatically above the configurable character limit (default `30,000`, clamped to `8,000–120,000`), preserving `[MM:SS]` timestamps and exact figures.
- Output language follows the two-rule policy: Indonesian transcripts summarise in Bahasa Indonesia, every other language in English — never translated.
- `[ ] Overwrite existing` is unchecked by default: an existing summary with the same tag is skipped with zero API calls; a different tag creates a new file.
- Progress, per-file results, `[WARN]` fallbacks, and a `Succeeded / Skipped / Failed / Cancelled` summary appear in the AI activity log. **Stop** cancels between chunks.

### Multi-document meta-summary (v1.11.0)

- **Select 2–10 eligible library items** (YouTube transcripts/summaries, meetings, local media) from the Rail. The expanded Rail always shows the **Meta-Summary** Select entry and explains the 2-source minimum; the collapsed 60px Rail exposes one compact Meta-Summary icon that expands the Rail and enters selection mode. Meta-summaries themselves are outputs and never inputs.
- **Five synthesis modes:** Master Guide, Comparison Matrix, Actionable Playbook / SOP, Consensus vs. Debate, and Study / Q&A Pack, each with an English or Bahasa Indonesia section blueprint.
- **Preflight inspector:** every source is measured (words, chars, estimated tokens, detected language) and flagged when empty/too short, music or lyrics, a likely duplicate, or summary-only. Flagged sources can be unchecked in one click; the sources · tokens · strategy pill updates live.
- **Outlier triage and citation integrity:** off-topic/music sources land in a Skipped & Outlier Sources section instead of being forced into the topic, duplicates merge their citations, only `[S1]..[SN]` citations survive, invented URLs are banned, and a deterministic Source Index is appended from the original metadata.
- **Execution and storage:** Direct or 2-Pass Map-Reduce, written to the isolated `Output/_MetaSummaries/` folder and opened in the Document Studio with mode/strategy/source provenance. The Studio and PDF strip frontmatter, so internal keys never appear in the document body.

### Token usage (v1.13.0)

- Every AI summary and meta-summary records the **actual usage reported by the provider** — `ai_provider`, `ai_model`, `input_tokens`, `output_tokens`, `total_tokens`, and `ai_calls` in the Markdown frontmatter. Nothing is estimated; a `usage_partial` / `*` marker appears only when a call reported no usage.
- The same neutral JetBrains Mono `tabular-nums` pill appears in the **Document Studio** metadata row, the **job completion banner**, and the **Live Pipeline** `done` header. It shows the grouped total; the tooltip and `aria-label` expose provider, model, input/output, and call count.
- Legacy documents and job frames without usage render **no pill**, so old libraries stay clutter-free.

---

## 5. Settings modal

The Settings modal groups five sections: **AI Provider**, **Transcription & Archive**, **Prompt Presets**, **Engine & Appearance**, and **Exports**. The right pane scrolls so every control is reachable at 1024×700.

- **AI Provider** — multiple **Provider Profiles** (OpenAI-compatible, Anthropic, Gemini) with quick-add templates, a write-only encrypted API key per profile, editable model + **Fetch Models**, **Saved & Recent Models**, chunk limit, **Test Connection**, and **Also export PDF**.
- **Transcription & Archive** — cloud STT provider/model/language/region/chunk/diarization, a write-only per-provider key (`stt:<provider>`), **Test Connection**, **Auto-transcribe YouTube videos without captions**, plus cooldown range, archive skip + **Open archive.txt** / clear (2-step), non-speech stripping, paragraph pause, cookies path and output folder.
- **Prompt Presets** - master-detail editor for all seven presets with `Customized` badges, Save/Reset Default/Reset All.
- **Engine & Appearance** — `yt-dlp` version + SHA-256-verified update, the on-demand **Audio Engine (ffmpeg)** installer, app updates, Dark/Light theme, and the portable-storage note.
- **Exports** — Obsidian vault/subfolder + auto-export and the write-only Notion token/parent + auto-export.

- **Provider Profiles** — add OpenAI, NVIDIA NIM, Anthropic Claude, Google Gemini, OpenRouter, Ollama (Local) or a Custom OpenAI-compatible profile, then set its base URL and protocol. Templates ship with a **blank default model** — save your key, then **Fetch Models** and pick one. Switch the active profile/model in the Settings list, or in one click from the **AI Provider / Model** switcher on the New Batch and Manual Summarize views.
- **API Base URL** — point at any provider endpoint, e.g.:
  - OpenAI `https://api.openai.com/v1`
  - NVIDIA NIM `https://integrate.api.nvidia.com/v1`
  - OpenRouter `https://openrouter.ai/api/v1`
  - Anthropic `https://api.anthropic.com/v1` (native `x-api-key` protocol)
  - Gemini `https://generativelanguage.googleapis.com/v1beta` (native `x-goog-api-key` header protocol)
  - Local Ollama `http://localhost:11434/v1` or LM Studio `http://localhost:1234/v1`
- **API Key** — **write-only and encrypted**: keys are stored in `data/secrets.dat` encrypted with Windows DPAPI and are never stored in `data/config.json`, never shown again (no Show/Hide — only a `Configured · sk-p••••` status with **Replace**/**Clear**), and never written to logs, status messages, or the distributed archive. Local servers accept no key. **USB portability note:** profiles and saved/recent models travel with the folder, but DPAPI keys are bound to the Windows user/PC that saved them; on another machine they show as *Locked to another PC* and simply need re-pasting (nothing else is lost).
- **Saved & Recent Models** — pin favorite `(profile, model)` combos and reuse automatically recorded recent ones from Settings or the one-click switcher; Remove clears an entry without touching credentials.
- **Model** — any model id offered by the chosen provider (default `gpt-4o-mini`), or pick from **Fetch Models**.
- **Test Connection** — a tiny background probe that verifies URL, auth, and model together without freezing the UI; a successful test is recorded in Recent Models.
- **Chunk Char Limit** — clamped to `8,000–120,000` on save; the clamped value is shown back in the field.
- **`[x] Also export PDF`** — enabled by default.

### Interface language and theme

- **Dual-language UI (EN ↔ ID):** switch the whole interface with the Rail switcher (segmented when expanded, single toggle when collapsed) or **Settings → Engine & Appearance → Interface language**. The choice persists as `ui_language` in the portable config, applies instantly without a restart, and is validated (`en` | `id`, unknown values normalize to `en`).
- **UI language is not content language:** the toggle never changes preset file tags, system prompts, or the output language of transcripts and summaries (including meta-summaries). Those remain separate settings.
- **Theme:** the Rail theme toggle or **Settings → Engine & Appearance → Theme** switches between the **Radix Mauve Dark + Tomato accent** palette and the warm editorial Light theme. Both meet WCAG AA contrast, and Studio diagrams re-render with theme-matched editorial tokens.

The built-in updater still verifies `yt-dlp.exe` with SHA-256 before replacing it; updates cannot overlap downloads or summaries.

---

## 6. Pure-Python PDF export

When enabled, each successful `.md` summary is rendered **in-process** with PyMuPDF (`fitz.Story` / `fitz.Archive` / `fitz.DocumentWriter`). Styling uses the bundled `Host Grotesk`, `Carlito` (all four weights), and `JetBrains Mono` fonts — no browser, no CDN, no extra binaries.

**Editorial diagram summaries** (v1.4.0) take a dedicated vector path. Both the dedicated `yt-flowchart-json` preset and every diagram-enabled prose preset (`exhaustive`, `study`, or any saved `.md` whose Mermaid parses as one of the 18 skills) are rendered by the deterministic Python engine and converted SVG → PDF without rasterization: text is selectable, there are **zero embedded images**, and a multi-diagram summary is roughly 100–115 KB. Diagrams are placed inline in their section; the section heading and the diagram share one atomic row so a heading can never be stranded above a diagram on the next page. Pages switch to **A4 Landscape** for compact horizontal flows (aspect > 1.35) and stay portrait for tall `TD` diagrams. Any prose outside a diagram fence still renders through `Story`.

**Editorial HTML Reader export** (v1.5.0) writes one self-contained `.html` beside the summary (or into a Bundle folder). It reuses the same render seam as the Studio and the PDF: every ```` ```mermaid ```` fence becomes an inline vector `<svg>` with paired Light/Dark slots, unsupported types become a styled source block, and the page carries inline CSS/JS only - a collapsible TOC, copy buttons, a `localStorage` theme toggle and a print stylesheet that forces the light palette. Zero external assets; the only URL is the video's own source link.

Only genuinely unsupported Mermaid types (`gantt`, `gitGraph`, `journey`, `pie`, `classDiagram`) or an unparseable block fall back to the legacy path: Mermaid is requested as **PNG** from `mermaid.ink`, with `kroki.io` as fallback; on timeout, HTTP error, or invalid syntax a cleanly styled code block is embedded instead and one `[WARN]` is recorded. Each legacy diagram title and its PNG are composited into a **single full-width 480 pt card** (white-border auto-trim, `scale=2`, title banner burned in), so a caption can never split across pages. A PDF failure never changes the `.md` summary. Warnings and errors are written lazily to `error.log` beside `YTTranscript.exe`, with API keys scrubbed.

---

## 7. Privacy and portability

- Nothing is written to `%APPDATA%`, `LocalAppData`, `ProgramData`, or the Windows Registry.
- Bundled fonts load from the bundle (and may be registered privately for native dialogs); no system font install occurs.
- Settings, prompts, archive, WebView2 profile (`data/webview/`), logs, and outputs live beside `YTTranscript.exe`. API keys live only in the DPAPI-encrypted `data/secrets.dat` (never in `data/config.json`). The release ZIP contains **no** config, prompts, `secrets.dat`, API keys, WebView2 profile, screenshots, or generated output.
- **Audio egress is explicit:** meeting/local-media audio or a public YouTube URL is uploaded only when you start a transcription job, through the provider you selected, over HTTPS. Temporary audio stays in `data/audio_tmp/` and is deleted after a complete run; a partial run keeps it (plus `data/stt_checkpoints/`) only to resume. Both folders are gitignored and never shipped in the ZIP.

---

## 8. Build from source (developers)

```powershell
cd frontend
npm install
npm run typecheck
npm run build
cd ..
py -3.12 -m pip install -r requirements.txt
py -3.12 -m PyInstaller --noconfirm --clean YTTranscript.spec
py -3.12 scripts/package_portable.py
```

The spec (`YTTranscript.spec`) bundles the React Studio (`frontend/dist` → `_internal/frontend/dist`), all fonts, PyMuPDF, PyWebView/pythonnet/clr_loader and the WebView2 native DLLs, with hidden imports for Markdown and the WebView2 platform. Tk/CustomTkinter are excluded. `scripts/package_portable.py` creates a clean `dist/YTTranscript/`, audits user-state exclusions, and writes **`dist/YTTranscript-v1.13.0-Portable-win64.zip`** without touching earlier release ZIPs.

Run tests with `py -3.12 -m unittest discover -s tests -p "test*.py"` (v1.13.0: **968/968 PASS**); the frontend suite is `cd frontend; npm test` (**142/142 PASS**), plus `npm run typecheck` and `npm run build`. Source layout: `src/` modules and bridge, `frontend/` React Studio, `docs/` specifications/progress/ADRs, `tests/` unit suites, `assets/` bundled fonts only. The GitHub Actions `release.yml` workflow builds and publishes the portable ZIP from each `v*` tag.

**Where is v1.13.0?** Released on `main` at `64a88cb` (2026-12-14) and tagged `v1.13.0`; the [GitHub Release](https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.13.0) publishes `YTTranscript-v1.13.0-Portable-win64.zip` — 77,725,234 bytes, SHA-256 `447fce510cfd44e9c01d7189f4e50fa9a3db2ec6e5d964092072e69a61db0316`. The local artifact produced by `scripts/package_portable.py` matches that release checksum. **v1.12.0 is the previous released version on `main`** (merge `27116f7`, 2026-12-14); all earlier tags and their GitHub Release artifacts remain untouched.

---

## 9. Architecture at a glance

| Layer | Modules |
|---|---|
| Shell | `src/main.py`, `src/web_app.py` (PyWebView window, loopback static server, smoke probe) |
| Bridge | `src/ui_bridge.py` (every JS ↔ Python call, job spawning, events) |
| Ingestion | `src/ytdlp_engine.py`, `src/caption_parser.py`, `src/exporters.py` |
| AI & secrets | `src/ai_providers.py` (OpenAI-compatible/Anthropic/Gemini protocols + provider-reported token usage), `src/secret_vault.py` (Windows DPAPI), `src/meta_summarizer.py` (5 modes, preflight, citation integrity) |
| Summary | `src/prompt_manager.py` (7 presets), `src/summarizer.py` (LLM, Map-Reduce, two-stage visual planner), `src/orchestration.py` (single-job lock) |
| Audio & STT | `src/audio_engine.py`, `src/stt_engine.py`, `src/whisper_local.py`, `src/meeting_intake.py`, `src/audio_recorder.py`, `src/meeting_recorder_pipeline.py` |
| Diagram engine | `src/diagram_skills.py`, `src/diagram_dispatcher.py`, `src/mermaid_to_flowchart.py`, `src/editorial_svg.py`, `src/flowchart_spec.py`, `src/flowchart_render.py`, `src/diagram_family_{flow,hierarchy,structural,interaction,schema,quant}.py` |
| Export | `src/pdf_exporter.py` (vector-native), `src/html_exporter.py`, `src/obsidian_exporter.py`, `src/notion_exporter.py`, `src/library_index.py` |
| Workflow | `src/watchlist_manager.py`, `src/updater.py`, `src/config_manager.py` |
| Studio | `frontend/src/` — `views/` (New Batch, Live Pipeline, Manual Summarize, Document Studio, Meetings & Media / Live Recorder, Watchlist, split Settings sections), `components/` (`Rail`, `MetaSummaryModal`, `TokenUsagePill`, `MarkdownView`, `MermaidDiagram`, `FlowchartDiagram`, `FlowchartCard`), `lib/` (`bridge`, `types`, `mockBridge`, `i18n`) |

**Data flow:** preset → `start_summary_batch` → `summarize_file` (planner + LLM) → portable `.md` → `export_markdown_to_pdf` → Studio viewer via `read_library_document` → `diagram_dispatcher` renders the same fence for Studio and PDF.

Full detail — including the `diagram_dispatcher` seam, the Story-rasterization rationale and the atomic-slot PDF pipeline — is in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). The standalone HTML Reader (`src/html_exporter.py`) reuses the same dispatcher seam.
