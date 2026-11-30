# YTTranscript — Portable YouTube Transcript Downloader

A zero-install Windows 11 desktop app that saves a YouTube video's **original-language captions** as a rich Markdown transcript and a local JPG thumbnail. Everything stays inside one folder you can copy, move, or share.

---

## Requirements

- Windows 11 (x64)
- No administrator rights, no install, no `ffmpeg`, no Node.js, no cloud service
- Internet access for YouTube and for the optional `yt-dlp.exe` updater

---

## 1. Run the app

1. Extract `YTTranscript-Portable-win64.zip` anywhere — a local disk or a USB drive.
2. **Use the folder that contains `_internal\`, `bin\`, `data\`, `Output\`, and `README.md`.** Do **not** run the `YTTranscript.exe` found in a `build\` folder — that is a PyInstaller intermediate and will fail with `Failed to load Python DLL ... python312.dll`.
3. **Keep the folder intact.** `YTTranscript.exe` looks for `bin/`, `data/`, `Output/`, `assets/`, and `_internal/` beside itself. Do not move the `.exe` out of the folder.
3. Double-click **`YTTranscript.exe`**.
4. Windows SmartScreen may say "Windows protected your PC". Click **More info → Run anyway**. This is expected for a new, unsigned portable executable.

Correct layout check before launching:

```text
YTTranscript/
├── YTTranscript.exe
├── _internal/python312.dll   <-- must exist here
├── bin/yt-dlp.exe
├── data/config.json
├── Output/
├── assets/fonts/
└── README.md
```

### Folder layout

```text
YTTranscript/
├── README.md                # this file
├── YTTranscript.exe         # the application
├── bin/
│   └── yt-dlp.exe           # swappable download engine
├── assets/fonts/            # bundled fonts (private, no system install)
├── data/
│   ├── config.json          # your settings
│   ├── archive.txt          # downloaded video IDs (auto-resume)
│   ├── error.log            # warnings and failures
│   └── temp/                # short-lived caption downloads (created at runtime)
└── Output/
    └── {Channel Name}/
        ├── assets/
        │   └── {video_id}.jpg
        └── YYYY-MM-DD - Video Title.md
```

Open **Output** from the Download Queue tab with **Open Output Folder**, or browse to `Output/<Channel Name>/` directly.

### Basic use

1. On the **Download Queue** tab, paste YouTube URLs (videos, Shorts, playlists, channels) or use **Load .txt File** (one URL per line; `#` lines are ignored).
2. Click **Start Batch**. Up to 10 new videos are processed sequentially.
3. Use **Pause** to hold after the current video finishes, **Cancel** to stop immediately, and the activity log to follow progress.

Each video produces one `.md` file: a clean, readable transcript with frontmatter, chapter headings (when the video has chapters), a local thumbnail link, and clickable `[MM:SS]` timestamps that jump back to that moment on YouTube. At the end, a `## Verbatim Transcript` section keeps every original cue as a line-by-line `[MM:SS] text` record, so no caption detail is lost. Plain-text and `.srt` files are not produced.

---

## 2. Update `bin/yt-dlp.exe`

### Built-in updater (recommended)

1. Open the **Settings & Maintenance** tab.
2. Click **Check & Update yt-dlp.exe**.
3. The app reads the installed version, checks the latest GitHub release, downloads the new binary, verifies its **SHA-256** against the official `SHA2-256SUMS`, and atomically replaces `bin/yt-dlp.exe`.
4. Nothing is replaced if the checksum does not match. If the file is locked, close any running `yt-dlp.exe` process and try again.

The update button is disabled while a batch is running so the engine cannot be replaced mid-download.

### Manual replacement

1. Close the app.
2. Download `yt-dlp.exe` (Windows x64) from <https://github.com/yt-dlp/yt-dlp/releases/latest>.
3. Replace `bin/yt-dlp.exe` with the downloaded file. Keep the filename exactly `yt-dlp.exe`.
4. Restart the app; the version shown in the title bar updates automatically.

Optionally verify the download yourself: compare its SHA-256 to the `yt-dlp.exe` line in the release's `SHA2-256SUMS` file.

---

## 3. Use a `cookies.txt` file (optional)

Some videos need a signed-in session. To supply cookies safely:

1. Open a **private window** (Chrome/Edge InPrivate or Firefox Private Window) and sign in to YouTube with the account that can access the captions you want.
2. Install a cookie-export extension that writes the **Netscape `cookies.txt`** format (for example "Get cookies.txt LOCALLY" or "cookies.txt").
3. While still on `youtube.com` in that private window, export the cookies and save the file as **`data/cookies.txt`** inside the YTTranscript folder.
4. In the app, open **Settings & Maintenance → Optional Authentication**, set **Cookies Path** to `data/cookies.txt` (use **Browse** or type the path), then click **Start Batch**.

Notes:

- Only a file that exists is used; a missing path is ignored with a log entry.
- A cookies file contains session credentials. Keep it private and never share it inside a distributed archive. A private window limits what gets written to disk.

---

## 4. Rate-limit protection and troubleshooting

The app is deliberately gentle with YouTube:

- **10-video cap** per batch — no more than 10 new videos at a time.
- **Sequential queue** — one worker thread, never parallel downloads.
- **45–75 second randomized cooldown** between videos (adjustable, never inverted, maximum stays 10).
- **Sub-request throttling** — every engine call includes `--sleep-requests 1.5 --sleep-subtitles 5`.
- **Original language only** — creator captions first, then native auto-generated captions; no wildcards and no machine translations.
- **Auto-resume** — successful IDs are written to `data/archive.txt` and skipped on later runs. Clearing the archive in Settings lets you re-download them.
- **HTTP 429 circuit breaker** — a 429 response immediately halts the queue and alerts you. Do not retry in a tight loop; wait a while before starting again.

### Where to look when something goes wrong

| Symptom | What to do |
|---|---|
| `Failed to load Python DLL ... python312.dll` | You launched the intermediate `build\YTTranscript\YTTranscript.exe`. Delete that copy and run the exe from the extracted ZIP / `dist\YTTranscript\`, which must contain `_internal\python312.dll`. |
| "No original captions" | The video has no original-language track; it is skipped, not failed. |
| HTTP 429 / queue halted | Wait several minutes, then retry with fewer videos. Check `data/error.log`. |
| Private or deleted video | Cannot be fetched; the error is logged and the queue continues. |
| Thumbnail missing | The image is best-effort; the `.md` transcript is still saved. Check `data/error.log` for `[WARN]`. |
| Update says "file is locked" | Close any running `yt-dlp.exe`, then retry. |
| Settings look wrong | `data/config.json` is regenerated from defaults if missing or corrupt. |

All warnings and failures go to **`data/error.log`** with a timestamp, severity, video ID, and message. Share that file when reporting a problem.

---

## Privacy and portability

- Nothing is written to `%APPDATA%`, `LocalAppData`, `ProgramData`, or the Windows Registry.
- The bundled fonts are registered privately for this process only; no system font install occurs.
- Settings, archive, logs, and outputs all live beside `YTTranscript.exe`.
