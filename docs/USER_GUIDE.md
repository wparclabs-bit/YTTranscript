# YTTranscript User Guide

**Applies to YTTranscript v1.13.0 · Windows 10 (1809+) / Windows 11, 64-bit**

YTTranscript is a portable YouTube transcript, AI-summary, meeting-recording and
document-export studio. It runs as a native Windows window (PyWebView + React) and
keeps every setting, key, recording and output beside `YTTranscript.exe` — never in
`%APPDATA%` and never in the registry.

This guide is task-oriented: each chapter walks through one workflow with the exact
UI path and a screenshot of the shipped v1.13.0 interface. All screenshots were
captured from the offline mock bridge, so they contain no API keys, DPAPI state,
personal paths or real `Output/` documents.

> **Quick navigation:** the Rail on the left switches between New Batch, Live
> Pipeline, Document Studio, Manual Summarize, Watchlist and Meetings & Media.
> Settings opens from the gear at the bottom of the Rail.

---

## 1. Install, First Launch & the Portable Folder

### 1.1 Extract and run

1. Download `YTTranscript-v1.13.0-Portable-win64.zip` from the GitHub Releases page.
2. Extract the ZIP to a normal folder or a USB drive. Do not run the executable
   from a PyInstaller `build/` folder.
3. Double-click `YTTranscript.exe`. On first launch the app creates its portable
   state from safe defaults.
4. Windows SmartScreen may warn because the executable is unsigned:
   **More info → Run anyway**.
5. On Windows 10, install the Microsoft Edge WebView2 Evergreen runtime once if it
   is missing. Windows 11 already ships it.

No installer, administrator rights, Node.js, online account or cloud service is
needed to launch the app.

### 1.2 Folder architecture

```text
YTTranscript/
├── YTTranscript.exe          # the only executable you launch
├── _internal/                # Python runtime, PyMuPDF, PyWebView, bundled React Studio
├── bin/
│   ├── yt-dlp.exe            # swappable external downloader engine
│   └── ffmpeg.exe            # OPTIONAL, installed on demand
├── assets/fonts/             # bundled editorial fonts
├── data/                     # portable writable state (see below)
├── Output/                   # transcripts, summaries, PDFs, diagrams, assets
└── README.md
```

`data/` holds `config.json`, `prompts.json`, `archive.txt`, the DPAPI vault
`secrets.dat`, the WebView2 profile `webview/`, `recordings/`, `models/whisper/`,
`watchlist.json`, `audio_tmp/` and `stt_checkpoints/`. Treat the whole folder as
your application profile: moving it keeps your settings, moving it to another PC
keeps everything except DPAPI-protected keys, which must be pasted again there.

`Output/` is organized per channel or meeting event:

```text
Output/<Channel>/
├── Transcript/YYYY-MM-DD - Video Title.md
├── Summary/YYYY-MM-DD - Video Title [Exhaustive].md
├── Summary/YYYY-MM-DD - Video Title [Exhaustive].pdf
└── assets/<video_id>.jpg
```

Meetings and local media use the same shape under
`Output/_Meetings/<YYYY-MM-DD_Title>/` and `Output/_LocalMedia/<Title>/`.
Meta-summaries are isolated in `Output/_MetaSummaries/`.

![New Batch in Mauve Dark](screenshots/01-new-batch-dark.png)

![The same workspace in Light mode](screenshots/02-new-batch-light.png)

### 1.3 Themes and language at a glance

The Rail carries a theme toggle (Mauve Dark + Tomato accent, or the warm Light
theme) and a language switcher (English ↔ Bahasa Indonesia). Both apply instantly
and persist in `data/config.json`. See chapter 12 for details.

---

## 2. AI Provider Setup & the DPAPI Vault

Open **Rail → Settings (gear) → AI Provider**. AI summaries, manual summaries and
meta-summaries need one working provider profile; downloads and local Whisper do
not.

![Settings → AI Provider](screenshots/11-settings-ai-profiles.png)

### 2.1 Create a profile

1. Pick a quick-add template: **OpenAI**, **NVIDIA NIM**, **Anthropic Claude**,
   **Google Gemini**, **OpenRouter**, **Ollama (Local)** or a custom
   OpenAI-compatible profile.
2. Set the **API Base URL**, for example:
   - OpenAI: `https://api.openai.com/v1`
   - NVIDIA NIM: `https://integrate.api.nvidia.com/v1`
   - OpenRouter: `https://openrouter.ai/api/v1`
   - Anthropic: `https://api.anthropic.com/v1`
   - Gemini: `https://generativelanguage.googleapis.com/v1beta`
   - Ollama: `http://localhost:11434/v1`
   - LM Studio: `http://localhost:1234/v1`
3. Paste the **API Key** once. It is write-only: the app stores it encrypted with
   Windows DPAPI in `data/secrets.dat` and only shows a status such as
   `Configured · sk-p••••`. There is deliberately no Show/Hide button.
4. Click **Fetch Models**, choose a model, and optionally pin it under
   **Saved & Recent Models**.
5. Click **Test Connection** to verify URL, authentication and model together.
6. Set this profile active. The active profile/model also appears in the AI
   switcher on New Batch and Manual Summarize.

### 2.2 Multi-profile workflow

Profiles are independent: you can keep a cloud profile for heavy summaries, a
local Ollama profile for offline work, and a second cloud profile for a different
vendor. Switching the active profile in Settings or from the workspace switcher
changes only which credentials/model the next AI call uses. Saved and recent
models are reminders, not credentials.

### 2.3 Vault rules you should know

- Keys never appear in `data/config.json`, logs, job state or the distributed ZIP.
- DPAPI keys are bound to the Windows user and PC that saved them. On another PC
  the status becomes **Locked to another PC**; paste the key again and everything
  else keeps working.
- Local servers (Ollama, LM Studio) accept an empty key.
- **Chunk Char Limit** is clamped to `8,000–120,000` and controls when
  Map-Reduce summarization starts.
- `[x] Also export PDF` is enabled by default for summary jobs.

---

## 3. Transcription: Cloud STT & Local Whisper

Open **Settings → Transcription & Archive** for speech-to-text (STT) options used by
meetings, local media, Live Recorder tracks and YouTube videos without captions.

![Settings → Transcription](screenshots/12-settings-transcription.png)

### 3.1 Cloud STT providers

Supported adapters are **Gemini**, **Speechmatics**, **Deepgram** and
**AssemblyAI**. For each provider:

1. Select the provider and model.
2. Paste its key once and click **Save Key**. Keys live in the DPAPI vault as
   `stt:<provider>` and are write-only, with a 4-character hint and a status
   (`configured`, `missing`, `locked_other_pc` or `reusing_ai_profile`).
3. Choose the language mode (Indo–English code-switch, Indonesian, English or
   auto-detect), region where applicable, chunk size and diarization.
4. Click **Test Connection**.
5. Optionally enable **Auto-transcribe YouTube videos without captions**.

Gemini can reuse the active AI profile key, shown as `reusing_ai_profile`.
Audio leaves the machine only when you explicitly start a transcription job.
Temporary audio and checkpoints are deleted after a complete run.

### 3.2 Local Whisper (offline, keyless)

Select **Local (whisper.cpp)** as the STT provider. No API key is used and audio
never leaves the PC.

![Settings → Transcription: Local whisper.cpp](screenshots/13-settings-whisper-local.png)

1. **Runtime:** install **OpenBLAS CPU** (recommended for CPU), **Standard CPU**,
   **NVIDIA CUDA 12.4** or **CUDA 11.8**. The app verifies SHA-256 and swaps
   atomically into `bin/whisper/`. A failed CUDA run retries on CPU.
2. **Model:** download one GGML model into `data/models/whisper/`: `tiny`, `base`,
   `small` (default), `large-v3-turbo-q5_0` or `medium`. Downloads are cancelable
   and verified; deletion is a two-step action.
3. **FFmpeg:** install `ffmpeg.exe` from **Settings → Engine & Appearance** if
   the readiness checklist asks for it. Whisper needs 16 kHz mono input.
4. Confirm the **Runtime / Model / FFmpeg** checklist is green before starting a
   job.

Local Whisper does not diarize speakers; use a cloud provider when you need
speaker labels. Long recordings are chunked and resumed from checkpoints.

---

## 4. YouTube Batch Download & the Anti-429 Queue

Open **Rail → New Batch**.

1. Paste YouTube video, Shorts, playlist or channel URLs, or load a `.txt` file.
2. Review the detected count (maximum 10 new videos per run).
3. Choose whether to **Auto-Summarize** during the cooldown window, pick a preset
   and decide whether to export PDF.
4. Click **Start Batch**. **Pause / Resume** and **Cancel** stay available in the
   view and Rail.

Queue guarantees:

- Videos are processed **sequentially**, never concurrently.
- A randomized **45–75 s cooldown** runs between videos; the last video has no
  trailing cooldown.
- `--sleep-requests 1.5` and `--sleep-subtitles 5` are always passed to yt-dlp.
- Native/original captions only: manual captions first, then original automatic
  captions.
- Already-downloaded video IDs are skipped using `data/archive.txt`.
- An HTTP 429 pauses the queue and notifies you; the app never tight-loop retries.
- A summary or PDF failure is logged as `[WARN]` and never stops the download.
- Only one job (download, summary, PDF, transcription, sync or update) can run at a
  time through the shared job lock.

![Live Pipeline with logs and the token usage pill](screenshots/04-live-pipeline-token-usage.png)

The **Live Pipeline** shows the stage stepper, counters and a collapsible technical
log. When a job finishes, the completion banner offers **Open Result Folder** and,
for AI work, the v1.13 token usage pill (chapter 9). Each transcript is written as
Markdown with frontmatter, chapter headings, clickable `[MM:SS]` links and a
verbatim section.

---

## 5. Watchlist: Channels & Playlists

Open **Rail → Watchlist**. Watchlist monitoring persists sources in
`data/watchlist.json` and only reads metadata during a check.

![Watchlist](screenshots/09-watchlist.png)

1. Add a playlist or channel URL and give it a label.
2. Click **Check All** (or check one source) to fetch new uploads with yt-dlp's
   flat-playlist listing. Cookies configured in Settings are honored for private or
   unlisted sources.
3. New videos appear under the source with an unseen-count badge in the Rail.
4. Select the videos you want, or dismiss the ones you do not.
5. Download the selection: it reuses the normal batch pipeline, skips archived IDs
   and respects the per-batch cap. Unselected videos stay listed.

A 429 during a check halts that sync instead of retrying aggressively. Watchlist
checks share the same single-job lock as downloads.

---

## 6. Live WASAPI Meeting Recorder

Open **Rail → Meetings & Media → Live Recorder**.

![Live Recorder](screenshots/07-live-recorder.png)

### 6.1 Capture setup

1. Choose **Dual Track**, **Mic Only** or **System Audio Only**.
2. Pick the WASAPI microphone and/or the loopback twin of the default output.
3. Optionally run the 10-second **Test Audio** to check level meters.

No capture stream opens while idle. Nothing is uploaded while recording.

### 6.2 Record, pause, recover

- **Record** starts the session. The timer, segment count and two level meters
  update live, and the topbar pill marks **REC** or **PAUSED** on every page.
- **Pause** releases the hardware streams; **Resume** reopens them.
- **Stop** only finalizes the files. Transcription is always an explicit next
  action.
- Recordings are written in 60-second crash-safe segments with an atomic
  manifest. If the app or PC crashes, a recovery banner offers **Recover** or
  **Discard** on the next launch.
- Recordings stay in `data/recordings/` until you transcribe or delete them.

### 6.3 Transcribe a session

Select a finished session, set title, participants, local speaker name and preset,
then click **Transcribe & Generate MoM**. The microphone is labelled `You` and the
loopback `Remote` / `Remote 1..N`. The result lands under `Output/_Meetings/`.
**Delete local recording after successful transcription** is opt-in and never runs
after a partial or cancelled job.

---

## 7. Import Local Audio & Video Meetings

Open **Rail → Meetings & Media → Import Media**.

![Import Media](screenshots/08-import-media.png)

1. Choose **Meeting (MoM)** or **Local Media**.
2. Click **Choose Audio / Video File**. Supported: `.mp4`, `.mkv`, `.webm`,
   `.mov`, `.m4a`, `.mp3`, `.wav`, `.ogg`, `.opus`, `.flac`.
3. Set the title (auto-filled), optional participants and the summary preset
   (Minutes of Meeting is the meeting default).
4. Optionally enable **Auto-Summarize**.
5. Review the pre-flight strip: active STT provider, key status and audio-engine
   status, with shortcuts to Settings.
6. Click **Transcribe & Summarize** or **Transcribe Only**.

The pipeline extracts audio, transcribes chunk N/M, writes the transcript, then
summarizes and exports. Because the transcript is written first, a failed summary
never costs you the transcript; you can re-summarize later in Document Studio.
Long files are chunked with exact offsets, and diarization depends on the selected
provider. `ffmpeg.exe` is installed on demand and is never bundled in the ZIP.

---

## 8. Manual Summarize & Prompt Presets

Open **Rail → Manual Summarize** to summarize existing transcripts, including
legacy v1.0 Markdown files from any channel or folder.

![Manual Summarize](screenshots/10-manual-summarize.png)

1. Click **Select File(s)** or **Select Folder**; the discovered count appears.
2. Choose a preset. Seven presets ship built in:

   | Preset | File tag | Purpose |
   |---|---|---|
   | Exhaustive Analyst | `[Exhaustive]` | Executive summary, in-depth breakdown with timestamps, data points, checklist, conditional Mermaid. |
   | Executive Brief | `[Brief]` | Core thesis, 3–5 pillars, implications, top 3 actions. |
   | Deep Study Notes | `[Study Notes]` | Concepts, mental models, examples, glossary, optional concept map. |
   | Actionable SOP | `[SOP]` | Prerequisites, tools, timestamped steps, verification checklist. |
   | Minutes of Meeting | `[MoM]` | Decisions, action table with PIC/deadline, open questions. |
   | Editorial Flowchart | `[Flowchart]` | 1–2 validated vector Flowchart JSON diagrams. |
   | Custom Prompt | `[Custom]` | Editable starter template. |

3. Optionally edit the system prompt. Unsaved edits are still used for this run;
   **Save Prompt** persists them to `data/prompts.json`, **Reset Default** restores
   the built-in text.
4. Decide on **Overwrite existing** (off by default: the same preset tag is skipped
   with zero API calls) and click **Generate Summary**.

Long transcripts are summarized with Map-Reduce above the configured character
limit (default 30,000, clamped 8,000–120,000), preserving timestamps and figures.
Output language follows a fixed policy: Indonesian transcripts summarize in
Bahasa Indonesia, every other language in English. Text is never translated.

![Settings → Presets](screenshots/14-settings-presets.png)

Settings → Prompt Presets is the master-detail editor for the same seven presets,
with **Customized** badges, Save, Reset Default and Reset All.

---

## 9. Document Studio, Editorial Diagrams & Token Usage

Open **Rail → Document Studio** or click a completion banner result.

![Document Studio with an editorial diagram and token usage](screenshots/05-document-studio-diagram.png)

- **Summary / Transcript tabs** switch between the summary and the source text.
- **Preset switcher** changes which saved summary is displayed.
- **Re-summarize** re-runs the selected preset with optional overwrite and PDF.
- **Export / Open / Re-export PDF**, **Copy Markdown** and **Show in Folder** act on
  the current document.
- **Rename / Delete** are guarded: titles are validated, delete needs a two-step
  confirmation, and the selection falls back safely afterward.
- Flowchart summaries add an inline diagram viewer plus **Export SVG**, **Export
  HTML** and **Copy JSON**.

### 9.1 Editorial diagrams

Mermaid fences are rendered editorial-first through the deterministic Python
engine (18 diagram skills: flow, hierarchy, structural, interaction, schema and
quantitative families). The result is a vector SVG with selectable text, at most
two accent elements and explicit polygon arrowheads. Unsupported Mermaid types
fall back to the bundled Mermaid viewer or a styled source block. The same render
seam feeds the Studio, the HTML Reader and the PDF.

### 9.2 Token usage tracking (v1.13)

Every AI summary and meta-summary records the usage actually reported by the
provider in the Markdown frontmatter: `ai_provider`, `ai_model`, `input_tokens`,
`output_tokens`, `total_tokens` and `ai_calls`. Nothing is estimated.

The neutral JetBrains Mono `tabular-nums` pill appears in three places:

- the **Document Studio** metadata row,
- the **job completion banner**, and
- the **Live Pipeline** done header.

It shows the grouped total, while its tooltip and `aria-label` expose provider,
model, input/output tokens and call count. Legacy documents without usage render
no pill at all. A `*` marker means the total is partial because one call reported
no usage.

---

## 10. Cross-Source Meta-Summary

Select **2–10 eligible library items** in the Rail (YouTube transcripts or
summaries, meetings, local media). Meta-summaries themselves are outputs and are
never inputs. The expanded Rail always shows the Meta-Summary select entry and
explains the 2-source minimum; the collapsed 60 px Rail exposes one compact icon
that expands the Rail and enters selection mode. Click **Synthesize** when ready.

![Meta-Summary modal with two sources and a preflight](screenshots/06-meta-summary-modal.png)

1. **Choose a synthesis mode:** Master Guide, Comparison Matrix, Actionable
   Playbook / SOP, Consensus vs. Debate, or Study / Q&A Pack. Each has an English
   and Bahasa Indonesia section blueprint.
2. **Read the preflight inspector.** Every source is measured (words, characters,
   estimated tokens, detected language) and flagged when empty/too short, music
   or lyrics, a likely duplicate, or summary-only. Uncheck flagged sources in one
   click, or use **Uncheck flagged**. The sources · tokens · strategy pill updates
   live.
3. Optionally set a focus topic, output language, advanced instructions and title.
4. Click **Generate**. The app chooses Direct or 2-Pass Map-Reduce based on size.

Safeguards: off-topic or music sources are moved to a **Skipped & Outlier Sources**
section, duplicates merge their citations, only `[S1]..[SN]` citations survive,
invented URLs are rejected, and a deterministic Source Index is appended from the
original metadata. The result is written to the isolated `Output/_MetaSummaries/`
folder and opened in Document Studio with mode/strategy/source provenance.
Frontmatter is stripped from the visible document and the PDF.

---

## 11. Export Suite

Every export starts from the document or the batch that produced it. Destinations
are configured in **Settings → Exports**.

![Settings → Exports](screenshots/16-settings-exports.png)

| Export | Where | What you get |
|---|---|---|
| PDF | Document Studio, batch `[x] Also export PDF` | Pure-Python vector PDF: selectable text, inline editorial diagrams, zero raster images for supported diagrams. |
| HTML Reader | Document Studio → Export | One self-contained offline `.html` with inline CSS/JS, Light/Dark diagram slots, TOC, copy buttons and print stylesheet. |
| Bundle | Document Studio → Export | A folder with the Markdown, HTML Reader and PDF together. |
| Obsidian | Document Studio or Settings → Exports | Vault-ready `.md` with YAML frontmatter, copied assets and rewritten image links under your vault/subfolder. |
| Notion | Document Studio or Settings → Exports | A Notion page created through the REST API with chunked blocks; the integration token stays in the DPAPI vault. |

Obsidian and Notion can auto-export after a successful summary if you enable that
option. A failed export is reported as a warning and never corrupts the source
Markdown. PDF failures never change the `.md` summary.

---

## 12. Appearance, Bilingual UI & Maintenance

### 12.1 Language and theme

![Bahasa Indonesia interface](screenshots/03-new-batch-bahasa-indonesia.png)

- Switch language from the Rail switcher or **Settings → Engine & Appearance →
  Interface language**. The value is validated (`en` or `id`, unknown values
  normalize to English), persists as `ui_language`, and applies without restart.
- UI language is **not** content language: it never changes preset tags, system
  prompts or the output language of transcripts and summaries.
- Theme switches between **Mauve Dark + Tomato accent** and the warm Light theme
  from the Rail or Settings. Both themes meet WCAG AA contrast; diagrams re-render
  with theme-matched tokens.

### 12.2 Maintenance

![Settings → Engine & Appearance](screenshots/15-settings-engine-appearance.png)

- **yt-dlp updater:** checks the version, verifies the new binary with SHA-256 and
  atomically replaces `bin/yt-dlp.exe`. It cannot run during another job.
- **App update checker:** checks GitHub Releases and shows release notes, but
  never downloads or installs automatically. A dismissible pill appears when an
  update exists.
- **Audio Engine (ffmpeg):** installs the official static build on demand into
  `bin/ffmpeg.exe`.
- **Archive:** view or clear `data/archive.txt` (two-step clear) so previously
  downloaded videos can be fetched again.
- **Output folder:** open it from the Rail or from the completion banner.

---

## 13. Keyboard Navigation, Security & Privacy

### 13.1 Keyboard navigation

![Collapsed Rail in Document Studio](screenshots/17-library-collapsed-rail.png)

- **Tab / Shift+Tab** move through controls; modals trap focus and restore it on
  close. **Enter / Space** activate buttons, checkboxes and toggles.
- Radix Selects support arrow keys, Home/End, Enter to choose and Escape to close.
- The Rail is a normal focusable navigation list; collapse/expand lives on the
  panel button at its top.
- The settings modal scrolls its right pane so every control is reachable at the
  minimum window size.

There is no global single-key shortcut that can trigger a job; destructive actions
always require an explicit focused activation.

### 13.2 Security and privacy guarantees

- **Portable storage:** nothing is written to `%APPDATA%`, `LocalAppData`,
  `ProgramData` or the registry. Config, prompts, archive, WebView2 profile, logs
  and outputs live beside the executable.
- **Secret safety:** AI keys, STT keys and the Notion token live only in
  `data/secrets.dat`, encrypted with Windows DPAPI. They are write-only in the UI
  and scrubbed from logs, error messages and job state.
- **Explicit network egress:** YouTube fetches and AI/STT calls happen only when
  you start that action. Local Whisper, recording and all Studio/PDF/HTML rendering
  are offline.
- **Temporary audio:** `data/audio_tmp/` and `data/stt_checkpoints/` are deleted
  after a complete run; a partial run keeps them only to resume. Neither is ever
  shipped.
- **One job at a time:** the shared lock prevents overlapping network or disk jobs.
  A global cancel never stops a live recording.
- **Release hygiene:** the ZIP contains no config, prompts, `secrets.dat`, keys,
  WebView2 profile or generated output.

---

## 14. Troubleshooting & FAQ

### The app does not start

- Confirm WebView2 is installed (Windows 10).
- Extract the full ZIP; do not run from `build/`.
- Try **More info → Run anyway** on SmartScreen.
- Check `error.log` beside `YTTranscript.exe` for a scrubbed error line.

### My API key says “Locked to another PC”

DPAPI keys are tied to the Windows user and PC. Paste the key again on this machine. Profiles, models, prompts and outputs are unaffected.

### AI summaries fail

- Open Settings → AI Provider and click **Test Connection**.
- Verify base URL, protocol, model and key.
- Check whether the model exists at that provider with **Fetch Models**.
- A local server must be running (Ollama/LM Studio) and usually needs no key.

### YouTube downloads stall or stop

- An HTTP 429 is expected behavior: the queue halts to protect your IP. Wait and retry later.
- Keep the cooldown range and 10-video cap at their defaults.
- Update `yt-dlp.exe` from Settings → Engine if URLs stop parsing.
- Playlists are processed sequentially; large playlists simply take time.

### A video is skipped

It may already be in `data/archive.txt`. Clear the archive entry (two-step) if you really want it again.

### No captions

Enable **Auto-transcribe YouTube videos without captions** in Settings →
Transcription, configure a cloud STT key or Local Whisper, and make sure
`ffmpeg.exe` is installed for audio extraction.

### Meetings or local media fail

- Check the pre-flight strip: STT provider, key status and audio engine.
- Install `ffmpeg.exe` from Settings → Engine.
- For Local Whisper, verify the Runtime / Model / FFmpeg checklist.
- Very long files are chunked; a partial run resumes from `data/stt_checkpoints/`.

### Recording has no sound

- Pick the correct WASAPI device and run **Test Audio**.
- For system audio choose the loopback twin of the default output.
- Check the Windows volume and the app's level meters before recording.

### A recording was interrupted

Use the recovery banner on the next launch: **Recover** keeps the crash-safe
segments and rebuilds the session; **Discard** deletes it.

### PDF export falls back to a code block

The diagram type may be unsupported or malformed. One `[WARN]` is recorded and the
PDF still completes with a styled fallback. Try the Editorial Flowchart preset or
a supported Mermaid type.

### Where are the logs?

`error.log` beside `YTTranscript.exe`. It is created lazily on the first warning or
error, is deduplicated, and every line is scrubbed of secrets.

---

## Appendix: Ringkasan Cepat (ID)

YTTranscript adalah aplikasi portabel Windows untuk mengunduh transkrip YouTube,
meringkas dengan AI, merekam rapat langsung (WASAPI), mengimpor media lokal,
menyusun diagram editorial, dan mengekspor dokumen. Semua pengaturan disimpan di
folder aplikasi, bukan di AppData atau registry. Kunci API bersifat write-only dan
terenkripsi DPAPI di `data/secrets.dat`.

Alur cepat:

1. Ekstrak ZIP, jalankan `YTTranscript.exe`.
2. Isi profil AI di Settings → AI Provider, lalu **Test Connection**.
3. Untuk STT awan lakukan hal yang sama di Settings → Transcription, atau pilih
   **Local (whisper.cpp)** untuk transkripsi offline tanpa API key.
4. Tempel URL di New Batch, atau rekam/impor rapat di Meetings & Media.
5. Buka Document Studio untuk melihat hasil, diagram, dan pill token usage.
6. Ekspor ke PDF, HTML Reader, bundle, Obsidian, atau Notion.

Bahasa antarmuka dapat diganti EN ↔ ID dari Rail atau Settings → Engine &
Appearance; bahasa ini tidak mengubah bahasa keluaran ringkasan.

---

*Screenshots are generated deterministically from the offline mock bridge by
`scripts/capture_user_guide_screens.mjs` (dev tooling, never packaged). The
accompanying `docs/screenshots/manifest.json` records the app commit, viewport,
DPR, route parameters and file sizes for this set.*
