# YTTranscript v1.1 — Portable YouTube Transcript & AI Summary Downloader

A zero-install Windows 11 desktop app that saves a video's **original-language captions** as a rich Markdown transcript and can generate **AI summaries** with an optional PDF export. Everything stays inside one folder you can copy, move, or share.

---

## Requirements

- Windows 11 (x64)
- No administrator rights, no install, no `ffmpeg`, no Node.js, no cloud service
- Internet access for YouTube and, optionally, an OpenAI-compatible AI provider
- Microsoft Edge (already on Windows 11) only if you enable PDF export

---

## 1. Quick start

1. Extract **`YTTranscript-v1.1-Portable-win64.zip`** anywhere (local disk or USB drive).
2. Use the folder containing `_internal\`, `bin\`, `data\`, `Output\`, `assets\`, and `README.md`. Do **not** run the `.exe` from a `build\` folder — that is a PyInstaller intermediate and will fail with `python312.dll` errors.
3. Double-click **`YTTranscript.exe`**. On first launch, `data/config.json`, `data/prompts.json`, and `data/archive.txt` are created from safe defaults; no API key is ever shipped.
4. Windows SmartScreen may warn about an unsigned portable executable: **More info → Run anyway**.

```text
YTTranscript/
├── YTTranscript.exe
├── _internal/python312.dll          <-- must exist here
├── bin/yt-dlp.exe                   # swappable external engine
├── assets/fonts/*.ttf               # Host Grotesk, Carlito x4, JetBrains Mono
├── assets/js/mermaid.min.js         # offline diagram renderer
├── data/                            # created at first launch; stays local
├── Output/
└── README.md
```

---

## 2. Output layout (v1.1)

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

---

## 3. Download Queue tab (Tab 1)

Paste YouTube URLs (videos, Shorts, playlists, channels) or load a `.txt` file. Up to **10 new videos** are processed **sequentially** with a randomized **45–75 s cooldown**, `--sleep-requests 1.5 --sleep-subtitles 5`, native-language captions only (manual first), and an archive-based skip list. A 429 response halts the queue immediately.

- `[ ] Auto-Summarize` (unchecked by default) runs the selected preset during the existing cooldown window; only the unused cooldown time remains before the next video. The last video has no trailing cooldown.
- Summary or PDF failures are logged as `[WARN]` and never stop the download batch.
- **Pause**, **Cancel**, and **Open Output Folder** behave as before. Only one job (download, summary, or update) can run at a time.

Each transcript is a clean `.md` with frontmatter, chapter headings, clickable `[MM:SS]` links, and a `## Verbatim Transcript` section. Plain-text and `.srt` files are not produced.

---

## 4. AI Summary tab (Tab 3)

Select transcript **File(s)** or a **Folder** (a channel folder or `Output/` root); the app shows the discovered count. Choose a preset, optionally edit its prompt, then click **Generate Summary**.

| Preset | File tag | Purpose |
|---|---|---|
| Exhaustive Analyst | `[Exhaustive]` | Auto-classifies Instructional / Discussion / Keynote; executive summary, in-depth breakdown with `[MM:SS]` citations, 5–10 data points, action checklist, conditional Mermaid. |
| Executive Brief | `[Brief]` | Core thesis, 3–5 key pillars, strategic implications, top 3 actions. |
| Deep Study Notes | `[Study Notes]` | Concepts, mental models, examples, glossary, optional concept map. |
| Actionable SOP / Playbook | `[SOP]` | Prerequisites, exact tools/commands, timestamped steps, verification checklist. |
| Custom Prompt | `[Custom]` | Editable starter template. |

- **Save Prompt** writes your edit to `data/prompts.json`; **Reset Default** restores the built-in text. Unsaved edits are still used when you click Generate.
- **Map-Reduce** summarization kicks in automatically above the configurable character limit (default `30,000`, clamped to `8,000–120,000`), preserving `[MM:SS]` timestamps and exact figures.
- Output strictly matches the **transcript's language** — never translated.
- `[ ] Overwrite existing` is unchecked by default: an existing summary with the same tag is skipped with zero API calls; a different tag creates a new file.
- Progress, per-file results, `[WARN]` fallbacks, and a `Succeeded / Skipped / Failed / Cancelled` summary appear in the AI activity log. **Stop** cancels between chunks.

---

## 5. Settings & Maintenance tab (Tab 2)

The settings tab scrolls so every control is reachable at small window sizes. New v1.1 section: **AI Provider & Export Settings**.

- **API Base URL** — point at any OpenAI-compatible endpoint, e.g.:
  - OpenAI `https://api.openai.com/v1`
  - OpenRouter `https://openrouter.ai/api/v1`
  - Gemini (OpenAI compatibility) `https://generativelanguage.googleapis.com/v1beta/openai`
  - Local Ollama `http://localhost:11434/v1` or LM Studio `http://localhost:1234/v1`
- **API Key** — masked by default with a **Show/Hide** toggle. Local servers accept a blank key. Your key is never written to logs, status messages, or the distributed archive.
- **Model** — any model id offered by the chosen provider (default `gpt-4o-mini`).
- **Test Connection** — a tiny background probe that verifies URL, auth, and model together without freezing the UI.
- **Chunk Char Limit** — clamped to `8,000–120,000` on save; the clamped value is shown back in the field.
- **`[x] Also export PDF`** — enabled by default.

The built-in updater still verifies `yt-dlp.exe` with SHA-256 before replacing it; updates cannot overlap downloads or summaries.

---

## 6. Offline PDF export

When enabled, each successful `.md` summary is printed with built-in Windows 11 **Microsoft Edge** in headless mode (`--headless=new`, isolated temporary profile, `CREATE_NO_WINDOW`). Styling uses bundled `Host Grotesk`, `Carlito`, and `JetBrains Mono` fonts, plus offline `assets/js/mermaid.min.js` for diagrams — no CDN, no downloads, no extra binaries.

A malformed Mermaid diagram falls back to a styled code block; if Edge is missing, times out, or produces an invalid file, a `[WARN]` is logged and the `.md` summary remains intact.

---

## 7. Privacy and portability

- Nothing is written to `%APPDATA%`, `LocalAppData`, `ProgramData`, or the Windows Registry.
- Bundled fonts are registered privately for the process only; no system font install occurs.
- Settings, prompts, archive, logs, and outputs live beside `YTTranscript.exe`. The release ZIP contains **no** config, prompts, API keys, screenshots, or generated output.

---

## 8. Build from source (developers)

```powershell
python -m pip install -r requirements.txt
pyinstaller --noconfirm --clean --onedir --windowed --name YTTranscript --collect-all customtkinter --paths src --exclude-module numpy src/main.py
python scripts/package_portable.py
```

The spec (`YTTranscript.spec`) bundles all fonts, `assets/js/mermaid.min.js`, and hidden imports for the Markdown extensions. `scripts/package_portable.py` creates a clean `dist/YTTranscript/`, audits exclusions, and writes **`dist/YTTranscript-v1.1-Portable-win64.zip`**.

Run tests with `python -m unittest discover -s tests`. Source layout: `src/` modules, `docs/` specifications and progress, `tests/` unit suites, `assets/` bundled fonts and Mermaid script.
