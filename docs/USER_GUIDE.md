# YTTranscript User Guide

**English (Current)** | [Bahasa Indonesia](USER_GUIDE.id.md)

**Applies to YTTranscript v1.14.0 · Windows 10 (1809+) / Windows 11, 64-bit**

YTTranscript is a portable Windows studio for YouTube transcripts, AI summaries,
meeting recordings and document exports. Download captions from YouTube, record a
meeting from your microphone and speakers, transcribe audio offline with Whisper,
turn any transcript into an AI summary or an editorial diagram, and export the
result as PDF, HTML, Markdown, Obsidian or Notion.

Everything lives in one folder beside `YTTranscript.exe` - your settings, keys,
recordings and output - so you can copy it to a USB drive and keep working on
another PC. Nothing is written to AppData or the Windows registry.

This guide walks through the shipped v1.14.0 interface one workflow at a time.
All screenshots come from the offline demo mode, so they contain no API keys,
personal paths or real documents. Bahasa Indonesia readers can switch to the
[full Indonesian edition](USER_GUIDE.id.md).

> **Tip:** you only need to read chapters 1-2 before your first run. Every other
> chapter is a self-contained task you can jump to when you need it.

**Contents**

1. [Install, First Launch and the Portable Folder](#1-install-first-launch-and-the-portable-folder)
2. [Set Up Your AI Provider](#2-set-up-your-ai-provider)
3. [Transcription: Cloud STT or Local Whisper](#3-transcription-cloud-stt-or-local-whisper)
4. [Download YouTube Transcripts](#4-download-youtube-transcripts)
5. [Watchlist: Channels and Playlists](#5-watchlist-channels-and-playlists)
6. [Record a Meeting Live](#6-record-a-meeting-live)
7. [Import Meeting Audio and Video](#7-import-meeting-audio-and-video)
8. [Summarize Existing Transcripts](#8-summarize-existing-transcripts)
9. [Document Studio, Diagrams and Token Usage](#9-document-studio-diagrams-and-token-usage)
10. [Meta-Summary Across Sources](#10-meta-summary-across-sources)
11. [Export Your Documents](#11-export-your-documents)
12. [Appearance, Bilingual UI and Maintenance](#12-appearance-bilingual-ui-and-maintenance)
13. [Keyboard, Security and Privacy](#13-keyboard-security-and-privacy)
14. [Troubleshooting and FAQ](#14-troubleshooting-and-faq)

---

## 1. Install, First Launch and the Portable Folder

### 1.1 Extract and run

1. Download `YTTranscript-v1.14.0-Portable-win64.zip` from the
   [GitHub Releases page](https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.14.0).
2. Extract the ZIP to a normal folder or a USB drive. Keep all extracted files
   together - do not run the executable from inside a build folder.
3. Double-click `YTTranscript.exe`. On first launch the app creates its settings
   and working folders from safe defaults.
4. Windows SmartScreen may warn because the executable is unsigned:
   choose **More info → Run anyway**.
5. On Windows 10, install the free Microsoft Edge WebView2 runtime once if the
   app asks for it. Windows 11 already includes it.

No installer, administrator rights, Node.js, online account or cloud service is
needed to launch the app.

### 1.2 The portable folder

```text
YTTranscript/
├── YTTranscript.exe          # the only executable you launch
├── _internal/                # runtime and bundled interface files
├── bin/
│   ├── yt-dlp.exe            # video download engine (updatable in Settings)
│   └── ffmpeg.exe            # OPTIONAL, installed on demand
├── assets/fonts/             # bundled fonts
├── data/                     # your settings, keys, recordings and models
├── Output/                   # transcripts, summaries, PDFs, diagrams, assets
└── README.md
```

`data/` is your application profile: settings, saved prompts, the download
archive, the encrypted key vault, the browser profile, recordings, Whisper
models and the watchlist. Moving the folder keeps your settings. Moving it to
another PC keeps everything except the encrypted keys, which must be pasted again
on that machine.

`Output/` is organized by channel or meeting:

```text
Output/<Channel>/
├── Transcript/YYYY-MM-DD - Video Title.md
├── Summary/YYYY-MM-DD - Video Title [Exhaustive].md
├── Summary/YYYY-MM-DD - Video Title [Exhaustive].pdf
└── assets/<video_id>.jpg
```

Meetings and imported media use the same shape under
`Output/_Meetings/<date_Title>/` and `Output/_LocalMedia/<Title>/`.
Meta-summaries are kept separately in `Output/_MetaSummaries/`.

### 1.3 Two themes, two languages

![New Batch in the Mauve Dark theme](screenshots/01-new-batch-dark.png)

![The same workspace in Light mode](screenshots/02-new-batch-light.png)

The Rail on the left is your main navigation: New Batch, Live Pipeline, Document
Studio, Manual Summarize, Watchlist and Meetings & Media. The theme toggle, the
EN/ID language switcher and the **User Guide** button sit in the Rail; Settings
opens from the gear at its bottom. Both choices apply instantly and are
remembered in your portable folder. See chapter 12 for details.

> **Tip:** the interface language (EN/ID) only changes the menus and labels. It
> never changes the language of the transcripts or summaries you produce.

---

## 2. Set Up Your AI Provider

Open **Rail → Settings (gear) → AI Provider**. AI summaries, manual summaries and
meta-summaries need one working provider profile. Downloads, recording and local
Whisper do not.

![Settings → AI Provider profiles](screenshots/11-settings-ai-profiles.png)

### 2.1 Create a profile

1. Pick a quick-add template: **OpenAI**, **NVIDIA NIM**, **Anthropic Claude**,
   **Google Gemini**, **OpenRouter**, **Ollama (Local)** or a custom
   OpenAI-compatible profile.
2. Set the **API Base URL** (see the table below).
3. Paste the **API Key** once. It is write-only: the app encrypts it with Windows
   DPAPI and only shows a status such as `Configured · sk-p••••`. There is no
   Show/Hide button by design.
4. Click **Fetch Models**, choose a model, and optionally pin it under
   **Saved & Recent Models**.
5. Click **Test Connection** to verify the URL, key and model together.
6. Make the profile active. The active profile and model also appear in the AI
   switcher on New Batch and Manual Summarize.

| Provider | Example API Base URL |
|---|---|
| OpenAI | `https://api.openai.com/v1` |
| NVIDIA NIM | `https://integrate.api.nvidia.com/v1` |
| OpenRouter | `https://openrouter.ai/api/v1` |
| Anthropic | `https://api.anthropic.com/v1` |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta` |
| Ollama (local) | `http://localhost:11434/v1` |
| LM Studio (local) | `http://localhost:1234/v1` |

### 2.2 Work with several profiles

Profiles are independent. You can keep a cloud profile for heavy summaries, a
local Ollama profile for offline work, and a second cloud profile for another
vendor. Switching the active profile only changes which credentials and model the
next AI call uses. Saved and recent models are shortcuts, not credentials.

### 2.3 Vault rules worth knowing

- Keys never appear in your settings file, logs, job status or the distributed ZIP.
- Encrypted keys are tied to the Windows user and PC that saved them. On another
  PC the status becomes **Locked to another PC**: paste the key again and
  everything else keeps working.
- Local servers (Ollama, LM Studio) accept an empty key.
- **Chunk Char Limit** controls when a long transcript is split into chunks
  (allowed range 8,000-120,000 characters).
- `[x] Also export PDF` is enabled by default for summary jobs.

> **Note:** a blank model is intentional on fresh templates. Save your key, click
> **Fetch Models**, and pick a model before the first summary.

---

## 3. Transcription: Cloud STT or Local Whisper

Open **Settings → Transcription & Archive** to configure speech-to-text. It is
used by meetings, imported media, Live Recorder sessions and YouTube videos
without captions.

![Settings → Transcription](screenshots/12-settings-transcription.png)

### 3.1 Cloud STT

Four providers are supported: **Gemini**, **Speechmatics**, **Deepgram** and
**AssemblyAI**. For each provider:

1. Select the provider and model.
2. Paste its key once and click **Save Key**. The key is stored encrypted and is
   write-only, with a 4-character hint and a status (configured, missing, locked
   to another PC, or reusing the AI profile).
3. Choose the language mode (Indonesian-English code-switch, Indonesian, English
   or auto-detect), region where relevant, chunk size and speaker diarization.
4. Click **Test Connection**.
5. Optionally enable **Auto-transcribe YouTube videos without captions**.

Gemini can reuse the active AI profile key. Audio leaves your machine only when
you explicitly start a transcription job. Temporary audio and checkpoints are
deleted after a complete run.

### 3.2 Local Whisper (offline, no key)

Choose **Local (whisper.cpp)** as the provider. No API key is used and audio never
leaves your PC.

![Settings → Transcription with Local Whisper](screenshots/13-settings-whisper-local.png)

1. **Runtime:** install **OpenBLAS CPU** (recommended for CPU), **Standard CPU**,
   **NVIDIA CUDA 12.4** or **CUDA 11.8**. Downloads are verified and swapped in
   atomically; a failed CUDA run retries on CPU.
2. **Model:** download one model into your portable folder: `tiny`, `base`,
   `small` (default), `large-v3-turbo-q5_0` or `medium`. Downloads are cancelable
   and verified; deletion is a two-step action.
3. **FFmpeg:** install `ffmpeg.exe` from **Settings → Engine & Appearance** if the
   readiness checklist asks for it. Whisper needs 16 kHz mono input.
4. Confirm the **Runtime / Model / FFmpeg** checklist is green before starting.

Local Whisper does not label speakers. Long recordings are chunked and resume
from checkpoints.

### 3.3 Which transcription option should I use?

| Situation | Recommended option |
|---|---|
| Fast, accurate transcript with speaker labels | Cloud STT with diarization |
| Offline work, no API key, private audio | Local Whisper |
| Very long meeting on a slow PC | Cloud STT, or Local Whisper with a small model |
| Mixed Indonesian-English speech | Cloud STT with the Indo-English language mode |
| You only need a rough transcript of a clean recording | Local Whisper `small` |

---

## 4. Download YouTube Transcripts

Open **Rail → New Batch**.

1. Paste YouTube video, Shorts, playlist or channel URLs, or load a `.txt` file.
2. Review the detected count (maximum 10 new videos per run).
3. Decide whether to **Auto-Summarize** during the cooldown window, which preset
   to use, and whether to export PDF as well.
4. Click **Start Batch**. **Pause / Resume** and **Cancel** stay available in the
   view and in the Rail.

What the queue does for you:

- Videos are processed **one at a time**, never in parallel.
- A randomized **45-75 second cooldown** runs between videos; the last video has
  no trailing cooldown.
- Requests are gently spaced out to reduce YouTube rate limiting.
- Captions are downloaded in their native language: manual captions first, then
  original automatic captions.
- Videos you already downloaded are skipped using the archive.
- If YouTube returns HTTP 429, the queue pauses and tells you - it never retries
  in a tight loop.
- A failed summary or PDF is logged as a warning and never stops the download.
- Only one job (download, summary, PDF, transcription, sync or update) runs at a
  time.

![Live Pipeline with logs and the token usage pill](screenshots/04-live-pipeline-token-usage.png)

The **Live Pipeline** shows the stage stepper, counters and a collapsible
technical log. When a job finishes, the completion banner offers **Open Result
Folder** and, for AI work, the token usage pill (chapter 9). Each transcript is
saved as Markdown with chapter headings, clickable timestamps and a verbatim
section.

> **Tip:** on a 429, stop for a while and retry later. Keeping the default cap and
> cooldown is the best protection for your IP.

---

## 5. Watchlist: Channels and Playlists

Open **Rail → Watchlist**. Sources are saved in your portable folder and a check
only reads metadata.

![Watchlist with tracked sources](screenshots/09-watchlist.png)

1. Add a playlist or channel URL and give it a label.
2. Click **Check All** (or check one source) to fetch new uploads. Cookies
   configured in Settings are honored for private or unlisted sources.
3. New videos appear under the source with an unseen-count badge in the Rail.
4. Select the videos you want, or dismiss the ones you don't.
5. Download the selection - it reuses the normal batch pipeline, skips archived
   videos and respects the per-batch cap. Unselected videos stay listed.

A 429 during a check halts that sync instead of retrying aggressively. Watchlist
checks share the same one-job-at-a-time rule as downloads.

---

## 6. Record a Meeting Live

Open **Rail → Meetings & Media → Live Recorder**.

![Live Recorder with capture controls](screenshots/07-live-recorder.png)

### 6.1 Capture setup

1. Choose **Dual Track**, **Mic Only** or **System Audio Only**.
2. Pick the WASAPI microphone and/or the loopback twin of the default output.
3. Optionally run the 10-second **Test Audio** and watch the level meters.

No capture stream opens while idle. Nothing is uploaded while recording.

### 6.2 Record, pause, recover

- **Record** starts the session. The timer, segment count and two level meters
  update live, and the top bar marks **REC** or **PAUSED** on every page.
- **Pause** releases the hardware streams; **Resume** opens them again.
- **Stop** only finalizes the files. Transcription is always a separate,
  explicit next step.
- Recordings are written as crash-safe 60-second segments. If the app or PC
  crashes, a recovery banner offers **Recover** or **Discard** on the next
  launch.
- Recordings stay in `data/recordings/` until you transcribe or delete them.

### 6.3 Transcribe a session

Select a finished session, set the title, participants, local speaker name and
preset, then click **Transcribe & Generate MoM**. Your microphone is labelled
`You` and the system audio `Remote` / `Remote 1..N`. The result lands under
`Output/_Meetings/`.

**Delete local recording after successful transcription** is opt-in, off by
default, and never runs after a partial or cancelled job.

> **Tip:** use **Dual Track** for online meetings - you capture both your voice
> and the other participants - and **Mic Only** for an in-person conversation.

---

## 7. Import Meeting Audio and Video

Open **Rail → Meetings & Media → Import Media**.

![Import Media for meeting and local media files](screenshots/08-import-media.png)

1. Choose **Meeting (MoM)** or **Local Media**.
2. Click **Choose Audio / Video File**. Supported: `.mp4`, `.mkv`, `.webm`,
   `.mov`, `.m4a`, `.mp3`, `.wav`, `.ogg`, `.opus`, `.flac`.
3. Set the title (auto-filled), optional participants and the summary preset
   (Minutes of Meeting is the meeting default).
4. Optionally enable **Auto-Summarize**.
5. Review the pre-flight strip: active STT provider, key status and audio engine
   status, with shortcuts to Settings.
6. Click **Transcribe & Summarize** or **Transcribe Only**.

The app extracts audio, transcribes chunk by chunk, writes the transcript, then
summarizes and exports. Because the transcript is written first, a failed summary
never costs you the transcript - you can re-summarize later in Document Studio.
Long files are chunked with exact offsets, and speaker labels depend on the
selected provider. `ffmpeg.exe` is installed on demand and never bundled in the ZIP.

---

## 8. Summarize Existing Transcripts

Open **Rail → Manual Summarize** to summarize transcripts you already have,
including old Markdown files from any channel or folder.

![Manual Summarize](screenshots/10-manual-summarize.png)

1. Click **Select File(s)** or **Select Folder**; the discovered count appears.
2. Choose a preset:

   | Preset | File tag | Best for |
   |---|---|---|
   | Exhaustive Analyst | `[Exhaustive]` | Executive summary, detailed breakdown with timestamps, data points and a checklist. |
   | Executive Brief | `[Brief]` | Core thesis, 3-5 pillars, implications and top 3 actions. |
   | Deep Study Notes | `[Study Notes]` | Concepts, mental models, examples, glossary and an optional concept map. |
   | Actionable SOP | `[SOP]` | Prerequisites, tools, timestamped steps and a verification checklist. |
   | Minutes of Meeting | `[MoM]` | Decisions, an action table with owner and deadline, and open questions. |
   | Editorial Flowchart | `[Flowchart]` | One or two validated vector diagrams. |
   | Custom Prompt | `[Custom]` | Your own editable template. |

3. Optionally edit the system prompt. Unsaved edits are still used for this run;
   **Save Prompt** keeps them, **Reset Default** restores the built-in text.
4. Decide on **Overwrite existing** (off by default: an existing summary with the
   same tag is skipped with zero API calls) and click **Generate Summary**.

Very long transcripts are split and summarized in stages automatically, keeping
timestamps and exact figures. Output language follows a fixed rule: Indonesian
transcripts are summarized in Bahasa Indonesia, everything else in English. Text
is never translated.

![Settings → Prompt Presets](screenshots/14-settings-presets.png)

Settings → Prompt Presets is the editor for the same seven built-in presets,
with **Customized** badges, Save, Reset Default and Reset All. Reset All only
restores the built-ins; imported custom presets are kept.

**Preset Packs (JSON export/import):** use **Export Pack** to save every preset
to a `.json` file and **Import Pack** to bring presets from another installation.
A pack is schema-validated before it is applied (version, entry count, per-field
length limits and a 512 KB cap); a pack never overwrites an unmodified built-in
unless it is marked as customized. Imported presets appear in the same list with
a **Custom** badge and can be edited like any other preset. Select a custom preset
and click **Delete** twice (the button asks for confirmation) to remove it;
built-in presets cannot be deleted. If the deleted preset was active, the app
falls back to Exhaustive Analyst.

---

## 9. Document Studio, Diagrams and Token Usage

Open **Rail → Document Studio**, or click a result in the completion banner.

![Document Studio with an editorial diagram and token usage](screenshots/05-document-studio-diagram.png)

- **Summary / Transcript tabs** switch between the summary and the source text.
- **Preset switcher** changes which saved summary is displayed.
- **Re-summarize** re-runs the selected preset, optionally overwriting and exporting PDF.
- **Export / Open / Re-export PDF**, **Copy Markdown** and **Show in Folder** act
  on the current document.
- **Rename / Delete** are guarded: titles are validated, delete needs a two-step
  confirmation, and the selection falls back safely afterward.
- Flowchart summaries add an inline diagram viewer plus **Export SVG**, **Export
  HTML** and **Copy JSON**.

### 9.1 Editorial diagrams

Mermaid diagrams are rendered by a built-in deterministic engine with 18 diagram
skills (flows, hierarchies, structures, interactions, schemas and quantitative
charts). The result is clean vector art with selectable text and a restrained
accent palette. Unsupported diagram types fall back to the bundled Mermaid viewer
or a styled source block. The same rendering is used in the Studio, the HTML
Reader export and the PDF.

### 9.2 Token usage

Every AI summary and meta-summary records the usage actually reported by the
provider: provider, model, input tokens, output tokens, total tokens and the
number of calls. Nothing is estimated.

The neutral monospaced pill appears in three places:

- the **Document Studio** metadata row,
- the **job completion banner**, and
- the **Live Pipeline** done header.

The pill shows the grouped total; its tooltip exposes provider, model,
input/output tokens and call count. Old documents without usage show no pill. A
`*` means the total is partial because one call reported no usage.

---

## 10. Meta-Summary Across Sources

Select **2-10 eligible library items** in the Rail (YouTube transcripts or
summaries, meetings, local media). Meta-summaries themselves are outputs and are
never inputs. The expanded Rail always shows the Meta-Summary entry and explains
the 2-source minimum; the collapsed Rail exposes one compact icon that expands
the Rail and enters selection mode. Click **Synthesize** when ready.

![Meta-Summary modal with two sources and a preflight](screenshots/06-meta-summary-modal.png)

1. **Choose a synthesis mode:** Master Guide, Comparison Matrix, Actionable
   Playbook / SOP, Consensus vs. Debate, or Study / Q&A Pack. Each has an English
   and Bahasa Indonesia section blueprint.
2. **Read the preflight inspector.** Every source is measured (words, characters,
   estimated tokens, detected language) and flagged when it is empty or too
   short, music or lyrics, a likely duplicate, or summary-only. Uncheck flagged
   sources in one click, or use **Uncheck flagged**. The sources · tokens ·
   strategy pill updates live.
3. Optionally set a focus topic, output language, advanced instructions and title.
4. Click **Generate**. The app chooses Direct or 2-Pass Map-Reduce based on size.

Safeguards: off-topic or music sources move to a **Skipped & Outlier Sources**
section, duplicates merge their citations, only `[S1]..[SN]` citations survive,
invented URLs are rejected, and a deterministic Source Index is appended from the
original metadata. The result is written to `Output/_MetaSummaries/` and opened in
Document Studio with mode, strategy and source provenance.

### 10.1 Normal summary or meta-summary?

| You want to... | Use |
|---|---|
| Summarize one video, meeting or file | A normal summary (New Batch, Import Media or Manual Summarize) |
| Combine notes from several videos into one guide | Meta-Summary → Master Guide |
| Compare several sources point by point | Meta-Summary → Comparison Matrix |
| Find where sources agree and disagree | Meta-Summary → Consensus vs. Debate |
| Turn a course series into study material | Meta-Summary → Study / Q&A Pack |
| Produce a repeatable procedure from many documents | Meta-Summary → Actionable Playbook / SOP |

---

## 11. Export Your Documents

Every export starts from the document or the batch that produced it. Destinations
are configured in **Settings → Exports**.

![Settings → Exports](screenshots/16-settings-exports.png)

| Export | Where | What you get |
|---|---|---|
| PDF | Document Studio, or batch `[x] Also export PDF` | A vector PDF with selectable text and inline editorial diagrams - no browser required. |
| HTML Reader | Document Studio → Export | One self-contained offline `.html` with inline CSS/JS, light/dark diagrams, a table of contents, copy buttons and a print stylesheet. |
| Bundle | Document Studio → Export | A folder with the Markdown, HTML Reader and PDF together. |
| Obsidian | Document Studio or Settings → Exports | A vault-ready `.md` with YAML frontmatter, copied assets and rewritten image links under your vault or subfolder. |
| Notion | Document Studio or Settings → Exports | A Notion page created through the REST API; the integration token stays encrypted in the vault. |

Obsidian and Notion can auto-export after a successful summary if you enable that
option. A failed export is reported as a warning and never corrupts the source
Markdown. A PDF failure never changes the `.md` summary.

---

## 12. Appearance, Bilingual UI and Maintenance

### 12.1 Language and theme

![The interface in Bahasa Indonesia](screenshots/03-new-batch-bahasa-indonesia.png)

- Switch language from the Rail switcher or **Settings → Engine & Appearance →
  Interface language**. Unknown values fall back to English, the choice is
  remembered in your portable settings, and it applies without a restart.
- UI language is **not** content language: it never changes preset tags, system
  prompts or the output language of transcripts and summaries.
- The theme toggle switches between **Mauve Dark + Tomato accent** and a warm
  Light theme from the Rail or Settings. Both meet WCAG AA contrast, and diagrams
  re-render with theme-matched colors.

### 12.2 Maintenance

![Settings → Engine & Appearance](screenshots/15-settings-engine-appearance.png)

- **yt-dlp updater:** checks the version, verifies the new binary with SHA-256 and
  replaces it atomically. It cannot run during another job.
- **App update checker:** checks GitHub Releases and shows release notes, but
  never downloads or installs automatically. A dismissible pill appears when an
  update exists.
- **Audio Engine (ffmpeg):** installs the official static build on demand.
- **Archive:** view or clear the download archive (two-step clear) so previously
  downloaded videos can be fetched again.
- **Output folder:** open it from the Rail or from the completion banner.
- **User Guide:** the book icon in the Rail footer (or **Open User Guide** in
  Settings → Engine & Appearance) opens the offline HTML guide for your current
  interface language (EN or ID) in your default browser. The files live in the
  `UserGuide` folder next to the executable; nothing is downloaded.

---

## 13. Keyboard, Security and Privacy

### 13.1 Keyboard navigation

![Collapsed Rail in Document Studio](screenshots/17-library-collapsed-rail.png)

- **Tab / Shift+Tab** move through controls; modals trap focus and restore it on
  close. **Enter / Space** activate buttons, checkboxes and toggles.
- Dropdowns support arrow keys, Home/End, Enter to choose and Escape to close.
- The Rail is a normal focusable navigation list; collapse/expand is the panel
  button at its top.
- The Settings modal scrolls its right pane so every control is reachable at the
  minimum window size.

There is no global single-key shortcut that can trigger a job; destructive
actions always require an explicit focused activation.

### 13.2 Security and privacy guarantees

- **Portable storage:** nothing is written to AppData, ProgramData or the
  registry. Settings, prompts, archive, browser profile, logs and outputs live
  beside the executable.
- **Secret safety:** AI keys, speech-to-text keys and the Notion token live only
  in the encrypted vault. They are write-only in the interface and scrubbed from
  logs, error messages and job status.
- **Explicit network access:** YouTube fetches and AI/STT calls happen only when
  you start that action. Local Whisper, recording and all Studio/PDF/HTML
  rendering are offline.
- **Temporary audio:** temporary audio and checkpoints are deleted after a
  complete run; a partial run keeps them only to resume. Neither is ever shipped.
- **One job at a time:** the shared lock prevents overlapping network or disk
  jobs. A global cancel never stops a live recording.
- **Release hygiene:** the ZIP contains no settings, prompts, keys, browser
  profile or generated output.

> **Privacy:** your recordings and documents stay local unless you explicitly
> start a cloud transcription or AI request.

---

## 14. Troubleshooting and FAQ

### The app does not start

- Confirm WebView2 is installed (Windows 10).
- Extract the full ZIP; do not run from a build folder.
- Try **More info → Run anyway** on SmartScreen.
- Check `error.log` beside `YTTranscript.exe` for a scrubbed error line.

### My API key says "Locked to another PC"

Encrypted keys are tied to the Windows user and PC. Paste the key again on this
machine. Profiles, models, prompts and outputs are unaffected.

### AI summaries fail

- Open Settings → AI Provider and click **Test Connection**.
- Verify base URL, protocol, model and key.
- Use **Fetch Models** to confirm the model exists at that provider.
- A local server (Ollama/LM Studio) must be running and usually needs no key.

### YouTube downloads stall or stop

- An HTTP 429 is expected behavior: the queue halts to protect your IP. Wait and retry later.
- Keep the cooldown range and 10-video cap at their defaults.
- Update `yt-dlp.exe` from Settings → Engine if URLs stop parsing.
- Playlists are processed sequentially; large playlists simply take time.

### A video is skipped

It may already be in the download archive. Clear that archive entry (two-step)
if you really want it again.

### A video has no captions

Enable **Auto-transcribe YouTube videos without captions** in Settings →
Transcription, configure a cloud STT key or Local Whisper, and make sure
`ffmpeg.exe` is installed for audio extraction.

### Meetings or local media fail

- Check the pre-flight strip: STT provider, key status and audio engine.
- Install `ffmpeg.exe` from Settings → Engine.
- For Local Whisper, verify the Runtime / Model / FFmpeg checklist.
- Very long files are chunked; a partial run resumes from its checkpoints.

### Recording has no sound

- Pick the correct WASAPI device and run **Test Audio**.
- For system audio choose the loopback twin of the default output.
- Check the Windows volume and the app's level meters before recording.

### A recording was interrupted

Use the recovery banner on the next launch: **Recover** keeps the crash-safe
segments and rebuilds the session; **Discard** deletes it.

### PDF export falls back to a code block

The diagram type may be unsupported or malformed. One warning is recorded and the
PDF still completes with a styled fallback. Try the Editorial Flowchart preset or
a supported Mermaid type.

### Where are the logs?

`error.log` beside `YTTranscript.exe`. It is created lazily on the first warning
or error, is deduplicated, and every line is scrubbed of secrets.

---

*Screenshots are generated deterministically from the offline demo mode by
`scripts/capture_user_guide_screens.mjs` (development tooling, never packaged).
`docs/screenshots/manifest.json` records the app commit, viewport, scale factor,
route parameters and file sizes for this set.*
