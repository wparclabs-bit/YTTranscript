---
title: "Product Requirements Document: Portable Windows 11 YouTube Transcript Downloader"
version: "1.1.0-final"
status: "Frozen v1.0-era normative text; shipped v1.1 governed by PRD v1.1"
platform: "Windows 11 (x64)"
stack: "Python 3.12 | CustomTkinter | Pillow | External yt-dlp.exe | PyMuPDF"
target_agent: "OpenCode (Tencent Hy4-Flash)"
created: 2026-11-30
closed: 2026-12-02
---

> **Version note (2026-12-02):** This document is the frozen v1.0-era PRD and remains normative for download, caption, anti-429 and portable-storage behaviour. **The shipped v1.1 app also includes AI summaries, an optional pure-Python PyMuPDF PDF export, and PNG Mermaid diagrams — governed by [`PRD_v1.1_AI_Summary.md`](PRD_v1.1_AI_Summary.md) and [`IMPLEMENTATION_DECISIONS.md`](IMPLEMENTATION_DECISIONS.md).** The earlier "zero external APIs / no API keys" constraint in §1 predates that additive feature; the AI provider is optional and the app still works fully offline without it.
>
> **Version 1.1 — Markdown-only (2026-11-30):** one rich `.md` per video, containing a Clean Reader transcript plus a `## Verbatim Transcript` section of raw timestamped cues; `.txt` and `.srt` exports were removed (decisions Round 7 and Round 8). Full decision history is in [IMPLEMENTATION_DECISIONS.md](IMPLEMENTATION_DECISIONS.md), the build plan in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md), status in [PROGRESS.md](PROGRESS.md), release record in [`../CHANGELOG.md`](../CHANGELOG.md), and architectural decisions in [adr/](adr/). v1.2 preparation is documented in [V1_2_UI_INVENTORY.md](V1_2_UI_INVENTORY.md).

# Product Requirements Document (PRD)
## Portable Windows 11 YouTube Transcript Downloader

---

## 1. Executive Summary & Core Goals

Build a **zero-install, portable Windows 11 desktop GUI application** that downloads YouTube transcripts in a video's **original language** and exports one complete offline archive per video: a **Rich Markdown (`.md`)** file with a Clean Reader transcript and a `## Verbatim Transcript` section of raw timestamped cues, accompanied by a locally saved **`.jpg` thumbnail**. Plain Text and SubRip exports were removed in v1.1.

### Non-Negotiable Constraints
1. **100% Portable on Windows 11:** Runs from any local folder or USB drive without administrator rights, Windows Registry edits, or `%APPDATA%` writes.
2. **Zero External APIs & Zero Heavy Binaries:** No OpenAI/Gemini API keys, no `ffmpeg.exe` (~100+ MB), and no Node.js/Deno runtime required. Only `YTTranscript.exe` and `bin/yt-dlp.exe` are needed.
3. **Aggressive Anti-429 Protection:** Hard cap of **10 new videos per batch**, sequential single-threaded fetching, randomized **45–75 second** cooldowns between videos, sub-request throttling, and an automatic HTTP 429 circuit breaker.
4. **Original Language Only:** Prioritize creator manual captions in the video's native language, falling back to native auto-generated captions—never wildcards or machine translations.

---

## 2. Visual System & Portable Architecture

### 2.1 High-Level Component Diagram

```mermaid
flowchart TB
    subgraph PortableRoot["Portable App Folder (YTTranscript/)"]
        GUI["YTTranscript.exe<br/>(CustomTkinter Desktop GUI)"]
        Worker["Background Batch Worker<br/>(Single Daemon Thread)"]
        Parser["Caption & Chapter Engine<br/>(json3 / vtt Parser + Clean Reader)"]
        Exporter["Markdown Exporter<br/>(rich + verbatim .md + Pillow Thumbnail)"]
        Updater["Engine Updater<br/>(GitHub API + SHA-256 Verifier)"]
        
        subgraph BinDir["bin/"]
            YTDLP["yt-dlp.exe<br/>(External Subprocess)"]
        end
        
        subgraph DataDir["data/"]
            Config["config.json"]
            Archive["archive.txt"]
            Log["error.log"]
        end
        
        subgraph OutDir["Output/{Channel Name}/"]
            Assets["assets/{video_id}.jpg"]
            MDFile["YYYY-MM-DD - Title.md"]
        end
    end

    YouTube(("YouTube Servers"))

    GUI <-->|"Thread-safe after() events"| Worker
    GUI <--> Config
    GUI --> Updater
    Updater <-->|"HTTPS Release + SHA2-256SUMS"| GitHub(("GitHub Releases"))
    Updater -->|"Atomic Replace"| YTDLP

    Worker -->|"Check / Append Video ID"| Archive
    Worker -->|"Log Failures"| Log
    Worker -->|"subprocess.Popen"| YTDLP
    YTDLP <-->|"--skip-download --dump-json<br/>--write-subs / --write-auto-subs"| YouTube
    Worker --> Parser
    Parser --> Exporter
    Exporter <-->|"Direct HTTP Image Fetch"| YouTube
    Exporter --> Assets
    Exporter --> MDFile
    Exporter --> TXTFile
    Exporter --> SRTFile
```

### 2.2 Portable Directory Layout

All relative paths **must** resolve from the directory containing `YTTranscript.exe` (`sys.executable` when frozen, or project root during development)—never `os.getcwd()`.

```text
YTTranscript/
├── README.md                     # User guide
├── YTTranscript.exe              # Compiled CustomTkinter desktop app
├── bin/
│   └── yt-dlp.exe                # Swappable official Windows x64 binary (~22.5 MB)
├── data/
│   ├── config.json               # Persistent portable settings
│   ├── archive.txt               # One 11-char video_id per line
│   └── error.log                 # UTF-8 timestamped error records
└── Output/
    └── {Sanitized Channel Name}/
        ├── assets/
        │   └── {video_id}.jpg    # Locally cached thumbnail
        └── 2026-11-30 - Video Title.md
```

---

## 3. Data & Configuration Schemas

### 3.1 `data/config.json` Schema
Auto-created with defaults on first launch if missing or corrupted:

```json
{
  "cooldown_min_sec": 45,
  "cooldown_max_sec": 75,
  "max_batch_size": 10,
  "use_archive": true,
  "cookies_path": "",
  "output_dir": "Output",
  "strip_non_speech": true,
  "paragraph_pause_sec": 1.5
}
```

### 3.2 `data/archive.txt` & `data/error.log`
* **`data/archive.txt`:** Plain UTF-8 text file storing one 11-character YouTube `video_id` per line (e.g., `dQw4w9WgXcQ`).
* **`data/error.log`:** Plain UTF-8 append-only log formatted as:
  `[2026-11-30 14:35:10] [ERROR] [dQw4w9WgXcQ] No original captions available.`

---

## 4. Batch Engine & Anti-429 Workflow

### 4.1 Input Resolution Rules
The input box accepts mixed lines containing:
* Standard watch URLs (`https://www.youtube.com/watch?v=XXXXXXXXXXX`)
* Shortened URLs (`https://youtu.be/XXXXXXXXXXX`)
* YouTube Shorts (`https://www.youtube.com/shorts/XXXXXXXXXXX`)
* Live URLs (`https://www.youtube.com/live/XXXXXXXXXXX`)
* Playlist or Channel URLs (`.../playlist?list=...`, `.../channel/...`, `/@handle`)
* Imported `.txt` files containing URLs (one per line, ignoring blank lines and `#` comments).

**Playlist / Channel Expansion Rule:**
Run `yt-dlp.exe --flat-playlist --dump-single-json "<URL>"` to expand playlists/channels into individual video entries without fetching full metadata for every item. Filter out IDs already present in `data/archive.txt` (when `use_archive` is `true`), then take **at most the first 10 unarchived videos** for the current run.

### 4.2 Batch Execution State Diagram

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> ResolvingQueue: User clicks Start Batch
    ResolvingQueue --> CheckArchive: Expand playlists & extract IDs
    CheckArchive --> CapAtTen: Filter archived IDs
    CapAtTen --> Idle: 0 new videos remaining
    CapAtTen --> FetchingMetadata: Queue up to 10 videos

    FetchingMetadata --> SelectingTrack: JSON metadata received
    FetchingMetadata --> ErrorLogged: Private / Deleted / Network error
    FetchingMetadata --> CircuitBreaker429: HTTP 429 Detected

    SelectingTrack --> DownloadingSubs: Original track found
    SelectingTrack --> ErrorLogged: No captions exist

    DownloadingSubs --> CircuitBreaker429: HTTP 429 Detected
    DownloadingSubs --> ParsingAndExporting: json3 or vtt downloaded

    ParsingAndExporting --> UpdatingArchive: .md + .jpg saved
    UpdatingArchive --> BatchComplete: Last video in queue finished
    UpdatingArchive --> CooldownWait: More videos remain in queue

    ErrorLogged --> BatchComplete: Last video in queue finished
    ErrorLogged --> CooldownWait: More videos remain in queue

    CooldownWait --> Paused: User clicks Pause
    Paused --> CooldownWait: User clicks Resume
    CooldownWait --> FetchingMetadata: Random timer (45-75s) hits 0

    CircuitBreaker429 --> Idle: Queue halted & alert shown
    BatchComplete --> Idle: Summary displayed
    
    FetchingMetadata --> Cancelled: User clicks Cancel
    DownloadingSubs --> Cancelled: User clicks Cancel
    CooldownWait --> Cancelled: User clicks Cancel
    Cancelled --> Idle: Subprocess killed & temp files cleaned
```

### 4.3 Sequence Diagram (Per-Video Execution)

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant GUI as CustomTkinter UI
    participant Worker as Batch Thread
    participant YTDLP as bin/yt-dlp.exe
    participant YT as YouTube
    participant Disk as Output/ & data/

    User->>GUI: Paste URLs & Click "Start Batch"
    GUI->>Worker: Start sequential queue (max 10 videos)
    
    loop For each video (index 1..N)
        Worker->>GUI: Update status: "Fetching metadata..."
        Worker->>YTDLP: --skip-download --dump-json --sleep-requests 1.5 URL
        YTDLP->>YT: Request video info JSON
        YT-->>YTDLP: Metadata + subtitles + automatic_captions
        YTDLP-->>Worker: stdout JSON

        alt HTTP 429 in stderr
            Worker->>Disk: Append 429 event to data/error.log
            Worker->>GUI: Trigger Circuit Breaker & Halt Queue
        else Original Language Track Found
            Worker->>GUI: Update status: "Downloading captions (lang)..."
            Worker->>YTDLP: --skip-download --write-subs/--write-auto-subs --sub-langs {exact_lang} --sub-format json3/vtt --sleep-subtitles 5
            YTDLP->>YT: Fetch exact subtitle track
            YT-->>YTDLP: video_id.{lang}.json3 (or .vtt)
            YTDLP-->>Worker: Saved to temp folder
            Worker->>YT: HTTP GET thumbnail_url
            YT-->>Worker: Image bytes (.jpg or .webp)
            Worker->>Disk: Save assets/{id}.jpg and .md (rich + verbatim)
            Worker->>Disk: Append {id} to data/archive.txt
        else No Captions Available
            Worker->>Disk: Log skip to data/error.log
        end

        opt Video index < N
            Worker->>Worker: Pick random delay D in [45, 75] sec
            loop Every 1 second until D == 0
                Worker->>GUI: Update countdown: "Cooldown: {D}s..."
            end
        end
    end
    Worker->>GUI: Batch Complete!
```

---

## 5. Caption Extraction, Parsing & Alignment Engine

### 5.1 Original-Language Track Selection Algorithm

```mermaid
flowchart TD
    Start["Inspect Metadata JSON"] --> DetectLang["Determine Original Language Code<br/>1. Check metadata['language']<br/>2. Else scan automatic_captions keys for '*-orig'<br/>3. Else check 'subtitles' keys (exclude 'live_chat')"]
    
    DetectLang --> HasLang{"Original language<br/>identified?"}
    HasLang -- "No" --> LogSkip["Log: 'No original captions available'<br/>Skip video"]
    
    HasLang -- "Yes (lang)" --> CheckManual{"Is 'lang' in<br/>metadata['subtitles']?"}
    CheckManual -- "Yes" --> SelectManual["Select MANUAL track: lang<br/>Set caption_source = 'manual'<br/>Flag: --write-subs --sub-langs lang"]
    
    CheckManual -- "No" --> CheckAutoOrig{"Is '{lang}-orig' in<br/>automatic_captions?"}
    CheckAutoOrig -- "Yes" --> SelectAutoOrig["Select AUTO track: {lang}-orig<br/>Set caption_source = 'auto-generated'<br/>Flag: --write-auto-subs --sub-langs {lang}-orig"]
    
    CheckAutoOrig -- "No" --> CheckAuto{"Is 'lang' in<br/>automatic_captions?"}
    CheckAuto -- "Yes" --> SelectAuto["Select AUTO track: lang<br/>Set caption_source = 'auto-generated'<br/>Flag: --write-auto-subs --sub-langs lang"]
    
    CheckAuto -- "No" --> LogSkip
```

> **Critical Anti-429 Rule:** Never pass `--all-subs`, never pass language wildcards (`en.*`), and never request translated tracks. Download into an isolated temporary folder (`data/temp/{video_id}/`) and clean up the temporary folder immediately after exporting.

### 5.2 `json3` & `vtt` Parsing Rules
1. **Primary (`json3`):**
   * Iterate through `data["events"]`. Ignore events without `"segs"`.
   * Concatenate `seg["utf8"]` across `event["segs"]`. Replace internal newlines `\n` with spaces.
   * `start_sec = event["tStartMs"] / 1000.0`
   * `duration_sec = event.get("dDurationMs", 2000) / 1000.0`
   * Ignore empty/whitespace-only cues.
2. **Fallback (`vtt`):**
   * Strip WebVTT headers (`WEBVTT`, `Kind:`, `Language:`), cue numbers, and inline tags (`<00:01:02.300>`, `<c>`, `</c>`, `<b>`, etc.).
   * **Deduplicate rolling lines:** YouTube auto-VTT repeats the previous cue's text on the top line of the next cue. Compare consecutive cues and strip overlapping prefixes so every sentence appears once.

### 5.3 Clean Reader Paragraph & Chapter Merging (`.md`)
Raw segments (`{start_sec, end_sec, text}`) are transformed for the Clean Reader portion of `.md` using these rules:
1. **Non-Speech Cleanup:** If `strip_non_speech` is enabled, remove bracketed/parenthetical sound annotations matching `r"\[(Music|Applause|Laughter|Cheering|Silence|Inaudible|[^\]]{1,25})\]"` (case-insensitive) and normalize extra spaces.
2. **Chapter Bucketing:** If `metadata.get("chapters")` is non-empty (list of `{start_time, end_time, title}`), assign each segment to the chapter whose `[start_time, end_time)` window contains `segment.start_sec`.
3. **Paragraph Grouping:** Inside each chapter (or the entire video if no chapters exist), merge consecutive segments into a paragraph until **any** of these conditions occur:
   * A natural pause occurs: `(next_seg.start_sec - current_seg.end_sec) > 1.5` seconds.
   * The current segment ends with terminal punctuation (`.`, `?`, `!`) **and** the accumulated paragraph length exceeds `280` characters.
   * The accumulated paragraph reaches `550` characters (hard readability cap for unpunctuated auto-captions).
4. **Timestamp Formatting:**
   * Under 1 hour: `MM:SS` (e.g., `03:15`)
   * 1 hour or longer: `HH:MM:SS` (e.g., `1:04:22`)
   * Jump URL format: `https://youtu.be/{video_id}?t={int(start_sec)}`
5. **Verbatim Section:** The same `.md` ends with `## Verbatim Transcript`, containing one raw `[MM:SS] text` line per parsed cue (no non-speech stripping), preserving every original caption detail without a separate subtitle file.

---

## 6. Output File Specifications

The Markdown file and optional thumbnail are saved inside `Output/{Sanitized Channel Name}/` using the base filename:
`{YYYY-MM-DD} - {Sanitized Video Title}` (where `YYYY-MM-DD` is parsed from `metadata["upload_date"]`, e.g., `20261130` becomes `2026-11-30`).

### 6.1 Offline Thumbnail (`assets/{video_id}.jpg`)
* Download `metadata["thumbnail"]` via `requests.get(url, timeout=15)`.
* Open bytes using `Pillow` (`Image.open(BytesIO(content)).convert("RGB")`) and save as JPEG (`quality=90`) to `Output/{Channel Name}/assets/{video_id}.jpg`. This seamlessly handles both `.jpg` and `.webp` thumbnails without `ffmpeg.exe`.

### 6.2 Rich Markdown (`.md`) Template
* **If chapters exist:** Include `## Table of Contents` with anchor links and split the transcript under `## [MM:SS](url) — Chapter Title` headings.
* **If no chapters exist:** Omit `## Table of Contents` and place all paragraphs under a single `## Transcript` heading.
* **Always:** Append `## Verbatim Transcript` with one raw `[MM:SS] text` line per parsed cue.

```markdown
---
title: "How Local-First Apps Work"
video_id: "dQw4w9WgXcQ"
channel: "Example Dev"
url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
published: 2026-11-30
duration: "18:42"
language: "en"
caption_source: "manual"
---

# How Local-First Apps Work

![Thumbnail](assets/dQw4w9WgXcQ.jpg)

## Table of Contents
- [00:00 — Introduction](#0000--introduction)
- [03:15 — Core Architecture](#0315--core-architecture)

## Description
> First line of creator description...
> Second line of creator description...

---

## [00:00](https://youtu.be/dQw4w9WgXcQ?t=0) — Introduction

**[00:00](https://youtu.be/dQw4w9WgXcQ?t=0)** Welcome back to the channel. Today we are breaking down how local-first desktop software avoids external dependencies and runs cleanly from a USB drive.

**[00:42](https://youtu.be/dQw4w9WgXcQ?t=42)** Let us look at why packaging portable Windows tools requires careful handling of file paths and rate limits.

## [03:15](https://youtu.be/dQw4w9WgXcQ?t=195) — Core Architecture

**[03:15](https://youtu.be/dQw4w9WgXcQ?t=195)** The first bottleneck you encounter when building a transcript fetcher is YouTube's HTTP 429 throttling on rapid caption requests.

## Verbatim Transcript

[00:00] Welcome back to the channel.
[00:03] Today we are breaking down how local-first desktop software works.
```

The `## Verbatim Transcript` section uses raw cue text (no sound-annotation stripping) so every original caption detail survives inside the single `.md` file.

### 6.3 Plain Text and SubRip templates — removed in v1.1
Separate `.txt` and `.srt` files are no longer produced. Their content is covered by the Clean Reader paragraphs and the `## Verbatim Transcript` section above.

---

## 7. Desktop GUI Wireframe & UX Requirements

### 7.1 Visual Window Layout (CustomTkinter)

```text
+-----------------------------------------------------------------------------------+
|  YT Transcript Downloader (Portable)                       [ yt-dlp: 2026.11.15 ] |
+-----------------------------------------------------------------------------------+
|  [ Tab: Download Queue ]   [ Tab: Settings & Maintenance ]                        |
+-----------------------------------------------------------------------------------+
|  YouTube URLs (Videos, Shorts, Playlists, Channels — Max 10 new per run):         |
|  +-----------------------------------------------------------------------------+  |
|  | https://www.youtube.com/watch?v=dQw4w9WgXcQ                                 |  |
|  | https://youtu.be/9bZkp7q19f0                                                |  |
|  |                                                                             |  |
|  +-----------------------------------------------------------------------------+  |
|  [ Paste Clipboard ]  [ Load .txt File ]  [ Clear ]         Detected: 2 / 10 max  |
|                                                                                   |
|  +-----------------------------------------------------------------------------+  |
|  | [ Start Batch ]   [ Pause ]   [ Cancel ]              [ Open Output Folder ]|  |
|  +-----------------------------------------------------------------------------+  |
|                                                                                   |
|  Status: Cooldown active — Next video in 58s...                     Batch: 1 / 2  |
|  [===========================>                                      ]  50%        |
|                                                                                   |
|  Activity Log:                                                                    |
|  +-----------------------------------------------------------------------------+  |
|  | [14:35:01] [OK] Saved: Example Dev / 2026-11-30 - How Local-First Apps...   |  |
|  | [14:35:02] [WAIT] Cooling down for 61s to prevent HTTP 429...               |  |
|  +-----------------------------------------------------------------------------+  |
+-----------------------------------------------------------------------------------+
```

### 7.2 Settings & Maintenance Tab Layout

```text
+-----------------------------------------------------------------------------------+
|  Anti-429 Cooldown Settings                                                       |
|  Min Cooldown (sec): [ 45 ]    Max Cooldown (sec): [ 75 ]   (Default: 45s - 75s)  |
|                                                                                   |
|  Transcript & Archive Options                                                     |
|  [x] Skip already downloaded videos using data/archive.txt (Archived: 42 videos)  |
|      [ Open archive.txt ]   [ Clear Archive ]                                     |
|  [x] Strip non-speech cues like [Music] and [Applause] in .md                     |
|                                                                                   |
|  Optional Authentication (cookies.txt)                                            |
|  Cookies Path: [                                         ] [ Browse ] [ Clear ]   |
|                                                                                   |
|  Engine Maintenance (bin/yt-dlp.exe)                                              |
|  Current Version: 2026.11.15                [ Check & Update yt-dlp.exe ]         |
|  Status: Ready.                                                                   |
+-----------------------------------------------------------------------------------+
```

### 7.3 Threading & Subprocess Termination Rules
* **Zero UI Blocking:** All `yt-dlp.exe` calls, HTTP thumbnail downloads, GitHub update checks, and cooldown timers run inside a background `threading.Thread`. UI widgets update strictly via `root.after(0, callback)`.
* **Clean Process Kill:** Store the active `subprocess.Popen` handle on the worker instance. When **Cancel** is clicked or the window closes (`WM_DELETE_WINDOW`), terminate the child `yt-dlp.exe` process immediately (`proc.terminate()`, fallback `proc.kill()`) and delete any incomplete temp directory.
* **Windows Console Suppression:** Pass `creationflags=subprocess.CREATE_NO_WINDOW` to `subprocess.Popen` so black CMD windows never flash on screen during downloads.

---

## 8. Smart Safety Pack (`yt-dlp.exe` Updater Flow)

```mermaid
flowchart LR
    Click["User clicks<br/>Update yt-dlp.exe"] --> LocalVer["Run bin/yt-dlp.exe --version"]
    LocalVer --> FetchAPI["GET https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"]
    FetchAPI --> Compare{"Latest tag ><br/>Local version?"}
    Compare -- "No" --> UpToDate["Show: Already up to date"]
    Compare -- "Yes" --> Download["Download yt-dlp.exe.new<br/>and SHA2-256SUMS"]
    Download --> Verify{"SHA-256 hash<br/>matches?"}
    Verify -- "No" --> Abort["Delete .new file<br/>Show Security Error"]
    Verify -- "Yes" --> Swap["os.replace('yt-dlp.exe.new', 'bin/yt-dlp.exe')"]
    Swap --> Done["Show: Updated to {tag}!"]
```

---

## 9. Windows 11 Edge Cases & Build Specification

### 9.1 Filename & Path Sanitization
* Strip Windows forbidden characters `\ / : * ? " < > |` and ASCII control characters (`0x00–0x1F`) from both `{Channel Name}` and `{Video Title}`, replacing them with a space or hyphen and collapsing repeated whitespace.
* Strip trailing dots and spaces (forbidden by Windows Explorer).
* Guard against reserved Windows device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`).
* Enforce a maximum title length of `100` characters so full file paths stay safely under the Windows `260`-character `MAX_PATH` ceiling.

### 9.2 Packaging to Portable Windows 11 Executable
Use **PyInstaller** in `--onedir` mode (faster startup and fewer Microsoft Defender false positives than `--onefile`):

```bash
pip install customtkinter pillow requests pyinstaller

pyinstaller --noconfirm --onedir --windowed \
  --name "YTTranscript" \
  --collect-all customtkinter \
  src/main.py
```

Copy `bin/yt-dlp.exe` into `dist/YTTranscript/bin/yt-dlp.exe` and zip `dist/YTTranscript/` for distribution.

---

## 10. OpenCode + Tencent Hy4-Flash Implementation Blueprint

To maximize accuracy and speed when generating code with **OpenCode (Hy4-Flash)**, implement the application in the following **6 modular files** in order:

```text
src/
├── main.py                  # Entry point, portable root path resolver, DPI awareness
├── config_manager.py        # Load/save data/config.json, archive.txt, error.log
├── ytdlp_engine.py          # Subprocess wrapper, playlist expansion, language selector
├── caption_parser.py        # json3 & vtt parsers, rolling-line dedup, Clean Reader merger
├── exporters.py             # Markdown exporter (rich + verbatim) + Pillow thumbnail
├── updater.py               # GitHub Releases API check + SHA-256 verified yt-dlp.exe swap
└── gui.py                   # CustomTkinter two-tab window, background worker, countdown UI
```