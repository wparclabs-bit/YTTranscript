# YTTranscript

**Download YouTube transcripts, record meetings, transcribe offline, and turn everything into AI summaries and editorial diagrams - from one portable Windows folder.**

No installer. No account. No cloud required.

[![Download v1.14.0 Portable ZIP](https://img.shields.io/badge/Download-v1.14.0%20Portable%20ZIP-e54d2e?style=for-the-badge&logo=windows11&logoColor=white)](https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.14.0)
[![User Guide (English)](https://img.shields.io/badge/User%20Guide-English-232225?style=for-the-badge&logo=readthedocs&logoColor=white)](docs/USER_GUIDE.md)
[![Panduan Pengguna (Indonesia)](https://img.shields.io/badge/Panduan%20Pengguna-Indonesia-232225?style=for-the-badge)](docs/USER_GUIDE.id.md)
[![Changelog](https://img.shields.io/badge/Changelog-v1.14.0-b5b2bc?style=for-the-badge&logo=git&logoColor=white)](CHANGELOG.md)

<p align="center">
  <img src="docs/screenshots/01-new-batch-dark.png" alt="The YTTranscript New Batch workspace in the Mauve Dark theme, with the left Rail, URL input and AI provider switcher" width="920">
</p>

---

## What You Can Do

- **Save YouTube transcripts in bulk.** Paste videos, Shorts, playlists or channels; YTTranscript downloads the original-language captions one at a time with a polite anti-rate-limit queue, skips what you already have, and writes clean Markdown with clickable timestamps.
- **Turn anything into an AI summary or diagram.** Seven ready presets (Exhaustive, Executive Brief, Study Notes, SOP, Minutes of Meeting, Editorial Flowchart, Custom) plus an editable prompt, automatic long-transcript splitting, and 18 editorial diagram styles rendered as crisp vector art. Export your presets as a JSON Preset Pack and import them on another installation.
- **Capture meetings as they happen.** Record microphone and system audio on separate tracks, pause safely, recover after a crash, then transcribe and generate Minutes of Meeting with decisions, action items, owners and deadlines.
- **Transcribe offline when privacy matters.** Local Whisper runs entirely on your PC with no API key and no upload - CPU by default, NVIDIA CUDA if you have it. Or use one of four cloud speech-to-text providers when you need speed or speaker labels.
- **Research across many sources.** Select 2-10 videos, meetings or documents and synthesize them into one cited Master Guide, Comparison Matrix, Playbook, Debate map or Study Pack.
- **Take the results anywhere.** Export PDF, a self-contained HTML Reader, a Markdown bundle, Obsidian or Notion - and switch the whole interface between English and Bahasa Indonesia. The offline User Guide opens in-app in your current language. Everything stays in one folder you can copy to a USB drive.

## Visual Tour

| | |
|:--|:--|
| ![Document Studio showing a summary with an editorial vector diagram and the token usage pill](docs/screenshots/05-document-studio-diagram.png) | ![Live Recorder with capture mode controls, device pickers and level meters](docs/screenshots/07-live-recorder.png) |
| **Document Studio** - read, re-summarize, inspect diagrams and export in one place. | **Live Recorder** - capture microphone and system audio with a 10-second audio test. |
| ![Meta-Summary modal with two selected sources and the preflight inspector](docs/screenshots/06-meta-summary-modal.png) | ![The YTTranscript workspace in Bahasa Indonesia](docs/screenshots/03-new-batch-bahasa-indonesia.png) |
| **Meta-Summary** - combine 2-10 sources; the preflight flags weak or duplicate inputs. | **Bilingual UI** - switch the entire interface between English and Bahasa Indonesia. |

## Quick Start

1. **Download and extract.** Grab `YTTranscript-v1.14.0-Portable-win64.zip` from [GitHub Releases](https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.14.0) and extract it to any folder or USB drive.
2. **Run `YTTranscript.exe`.** If SmartScreen warns because the app is unsigned, choose **More info → Run anyway**. On Windows 10, install the free WebView2 runtime once if prompted.
3. **Paste a YouTube link - or start recording.** Drop URLs into **New Batch**, or open **Meetings & Media** to record a meeting or import an audio/video file. The first summary asks you to add an AI provider key in Settings.

## Privacy & Portability

- **One folder, no installation.** Settings, keys, recordings, models and output live beside `YTTranscript.exe` - never in AppData or the Windows registry. Copy the folder to another PC or USB drive and keep working.
- **Keys are encrypted.** AI, speech-to-text and Notion credentials are write-only and protected by Windows DPAPI. They are scrubbed from logs and never shipped in the ZIP.
- **Local means local.** Recording, offline Whisper transcription and PDF/HTML rendering never leave your PC. Network access happens only when you start a YouTube fetch, AI call or cloud transcription.
- **No lock-in.** Transcripts and summaries are plain Markdown; diagrams stay portable Mermaid in the saved file.

## System Requirements

| | |
|---|---|
| **OS** | Windows 10 (version 1809 or newer) or Windows 11, 64-bit |
| **WebView2** | Microsoft Edge WebView2 Runtime - included in Windows 11, free one-time install on Windows 10 |
| **Disk space** | About 130 MB for the app, plus room for outputs, recordings and optional Whisper models (up to ~1.5 GB each) |
| **GPU (optional)** | NVIDIA CUDA 12.4+ or 11.8+ for faster local Whisper; any 64-bit CPU works without it |
| **API keys (optional)** | An AI provider key for summaries; a cloud speech-to-text key for cloud transcription. Local Whisper and downloads need none |
| **Not required** | Administrator rights, an installer, Node.js, an online account or a cloud service |

---

<details>
<summary><strong>Build from Source (developers)</strong></summary>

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

The spec (`YTTranscript.spec`) bundles the React Studio (`frontend/dist` →
`_internal/frontend/dist`), all fonts, PyMuPDF, PyWebView/pythonnet/clr_loader and
the WebView2 native DLLs, with hidden imports for Markdown and the WebView2
platform. Tk/CustomTkinter are excluded. `scripts/package_portable.py` creates a
clean `dist/YTTranscript/`, audits user-state exclusions, and writes
**`dist/YTTranscript-v1.14.0-Portable-win64.zip`** without touching earlier
release ZIPs.

Run the backend tests with `py -3.12 -m unittest discover -s tests -p "test*.py"`;
the frontend suite is `cd frontend; npm test`, plus `npm run typecheck` and
`npm run build`. Source layout: `src/` modules and bridge, `frontend/` React
Studio, `docs/` specifications/progress/ADRs, `tests/` unit suites,
`assets/` bundled fonts only. The GitHub Actions `release.yml` workflow builds
and publishes the portable ZIP from each `v*` tag.

The portable folder that ships in the ZIP:

```text
YTTranscript/
├── YTTranscript.exe
├── _internal/
├── bin/yt-dlp.exe
├── assets/fonts/
├── UserGuide/            # offline User Guide: EN/ID HTML + PDF
├── data/
├── Output/
└── README.md
```

</details>

<details>
<summary><strong>Architecture Overview</strong></summary>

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
| Studio | `frontend/src/` - `views/` (New Batch, Live Pipeline, Manual Summarize, Document Studio, Meetings & Media / Live Recorder, Watchlist, split Settings sections), `components/` (`Rail`, `MetaSummaryModal`, `TokenUsagePill`, `MarkdownView`, `MermaidDiagram`, `FlowchartDiagram`, `FlowchartCard`), `lib/` (`bridge`, `types`, `mockBridge`, `i18n`) |

**Data flow:** preset → `start_summary_batch` → `summarize_file` (planner + LLM) →
portable `.md` → `export_markdown_to_pdf` → Studio viewer via
`read_library_document` → `diagram_dispatcher` renders the same fence for Studio
and PDF.

Full detail - including the `diagram_dispatcher` seam, the Story-rasterization
rationale and the atomic-slot PDF pipeline - is in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

</details>

<details>
<summary><strong>Complete Feature Matrix</strong></summary>

| Capability | What you get | Since |
|---|---|---|
| Portable Windows shell | PyWebView + React Studio in one folder; no installer, no Node runtime, no registry writes | v1.0 / v1.2 |
| YouTube ingestion | Videos, Shorts, playlists and channels; native captions; archive skip list; sequential anti-429 queue | v1.0 |
| Transcript output | Markdown with frontmatter, chapter headings, clickable `[MM:SS]` links, verbatim section and shared thumbnail | v1.0 |
| AI summaries | Preset prompts, editable system prompt, Map-Reduce for long transcripts, optional PDF | v1.1 |
| Library & Document Studio | Summary/Transcript tabs, preset switcher, re-summarize, export, open and reveal | v1.2 |
| Editorial diagram suite | 18 diagram skills across 6 families, deterministic vector SVG, vector-native PDF with selectable text | v1.4.0 |
| Self-contained HTML Reader | Offline `.html` with inline CSS/JS, light/dark diagram slots, TOC, copy buttons and print stylesheet | v1.5.0 |
| Unified export bundle | Markdown + HTML Reader + PDF written into one validated folder | v1.5.0 |
| Multi-provider AI | OpenAI-compatible (OpenAI, NVIDIA NIM, OpenRouter, Ollama, LM Studio, custom), Anthropic and Gemini; provider profiles; saved/recent models | v1.6.0 |
| Encrypted key vault | Write-only API keys in `data/secrets.dat` with Windows DPAPI; legacy plaintext auto-migrated; locked on another PC | v1.6.0 |
| Updates | In-app GitHub release checker plus SHA-256-verified `yt-dlp.exe` updater; never downloads the app automatically | v1.7.0 |
| Obsidian & Notion export | Vault-ready Markdown with local assets; Notion page via REST API with a vault-held token | v1.7.0 |
| Watchlist | Track playlists/channels, metadata-only checks, select and download new uploads | v1.7.0 |
| Cloud speech-to-text | Gemini, Speechmatics, Deepgram and AssemblyAI adapters with diarization and resumable checkpoints | v1.8.0 |
| On-demand audio engine | Official static `ffmpeg.exe` installed into `bin/` only when needed; never bundled | v1.8.0 |
| No-caption fallback | Public YouTube videos go to Gemini by URL; other cases download audio and run chunked STT | v1.8.0 |
| Meetings & Media intake | Local audio/video files become library documents under `Output/_Meetings/` or `Output/_LocalMedia/` | v1.8.0 |
| Minutes of Meeting preset | Executive summary, decisions, action items with PIC/owner/deadline/status, open questions | v1.8.0 |
| Local Whisper | `whisper.cpp` CPU (OpenBLAS/standard) or NVIDIA CUDA runtimes, downloadable GGML models, fully offline and keyless | v1.8.0 |
| Live Recorder | Dual-track WASAPI microphone + system loopback, crash-safe segments, pause/resume, recovery, explicit transcription | v1.9.0 |
| UI/UX overhaul | Collapsible Rail, WCAG AA themes, self-hosted fonts, themed Radix selects, split Settings modules, safe library rename/delete | v1.10.0 |
| Multi-video Meta-Summary | 2-10 sources, five synthesis modes, preflight triage, citation integrity, deterministic Source Index | v1.11.0 |
| Dual-language UI | Instant English ↔ Bahasa Indonesia switching across workspace, Settings, toasts and errors; persists in the portable config | v1.12.0 |
| Actual token usage | Provider-reported input/output/total tokens and call count in frontmatter, with a partial flag and one neutral pill in three surfaces | v1.13.0 |
| Meta-Summary discoverability | Always-visible Rail entry with a bilingual 2-source explanation, compact collapsed-Rail icon, safe selection exit | v1.13.0 |
| Preset Packs & custom presets | JSON export/import with schema validation, 512 KB / 50 / 64 caps, Custom badge, two-click delete; built-ins read-only | v1.14.0 |
| In-app User Guide | Opens the offline EN/ID HTML guide from the Rail footer or Settings → Engine & Appearance | v1.14.0 |
| Light-mode hover contrast | `accent-hover` tuned so on-accent text stays above WCAG AA (5.31:1), locked by a token test | v1.14.0 |

</details>

<details>
<summary><strong>Artifact Checksum SHA-256 (v1.14.0)</strong></summary>

Current release: **v1.14.0**, released on `main` at merge commit `3e26336`
and tagged `v1.14.0` (2026-12-15).

| Artifact | Value |
|---|---|
| File | `YTTranscript-v1.14.0-Portable-win64.zip` |
| Size | 97,900,802 bytes |
| SHA-256 | `b248c7873470f880d6372bc7d9c11fed3e20159f3dfe36c6e0f61b40872321ca` |

Verify after download with PowerShell:

```powershell
Get-FileHash .\YTTranscript-v1.14.0-Portable-win64.zip -Algorithm SHA256
```

The [GitHub Release](https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.14.0)
publishes this artifact together with the English and Indonesian User Guide
PDFs. All earlier tags and release artifacts are untouched.

</details>

---

<p align="center"><sub>Windows 10/11 · Portable · Offline-friendly · English & Bahasa Indonesia</sub></p>
