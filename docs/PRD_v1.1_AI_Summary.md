# PRD v1.1 — AI Summary

**Status:** **Delivered / closed — 2026-12-02.** Merged from `feat/AI-Summary` to `main` (merge `56b91c6`); final hotfix `9b05dfb`; release closure `c4116cd`; annotated tag `v1.1`. Final verification: **97/97 tests PASS**; artifact `dist/YTTranscript-v1.1-Portable-win64.zip` (73,177,722 bytes, SHA-256 `c8cf84dcad9060e07ca2a4d97a20a17c9606d4882460a80642ea53e938bffbb3`).

This document is the normative reference for the v1.1 AI-summary feature. The v1.0 PRD
(`portable_windows_11_youtube_transcript_downloader_prd.md`) is left untouched and remains
normative for download, caption, anti-429, and portable-storage behaviour not superseded here.
All v1.0 guardrails in `AGENTS.md` still apply.

> **Delivered refinements (2026-12-01/02):** Stage 6 added a high-DPI Mermaid theme, one-shot
> LLM syntax repair and preset auto-refresh; Stages 7–8 added bound diagram titles, literal-quote
> fixes, compact pagination, atomic composited diagram cards, a diagram-section heading guard and
> full math/LaTeX normalization; the final hotfix made cards full-width (480 pt) with tall-`TD`
> scaling and white-border auto-trim. These are recorded in `PROGRESS.md` and
> `IMPLEMENTATION_DECISIONS.md`.

> **Approved pivot (2026-11-30):** PDF export is now **Pure-Python** (`PyMuPDF` / `fitz`),
> not Microsoft Edge. Mermaid diagrams are fetched as **PNG** from `mermaid.ink` with
> `kroki.io` fallback, and never as SVG (MuPDF drops `<foreignObject>` labels). No browser
> harness, `mermaid.min.js`, or `--headless` flags remain in the shipping app.

---

## 1. Scope & principles

- Add AI-generated transcripts summaries to the portable Windows 11 app without changing how
  captions are fetched. Download behaviour (native-language-only captions, sequential queue,
  10-video cap, sleep flags, 45–75 s cooldown) is unchanged.
- One optional, OpenAI-compatible HTTP client using `requests`. **No AI SDKs**, no browser
  runtime, and no heavy binaries. PDF export uses the pure-Python `PyMuPDF` (`fitz`) wheel.
- Everything stays portable: inputs/outputs resolve from `app_root()`; `data/` and `Output/`
  are never written to `%APPDATA%`, `LocalAppData`, `ProgramData`, or the registry.
- The API key is a local secret: never print, log, or persist it anywhere except the ignored
  `data/config.json`. Built-in prompt defaults live in code, not in Git-tracked fixtures.

## 2. Segregated channel output layout

```text
Output/<Channel>/
├── Transcript/
│   └── <YYYY-MM-DD - Video Title>.md          ← ALL new transcripts
├── Summary/
│   ├── <YYYY-MM-DD - Video Title [Tag]>.md    ← always generated
│   └── <YYYY-MM-DD - Video Title [Tag]>.pdf   ← optional
└── assets/
    └── <video_id>.jpg                         ← shared by transcripts + summaries
```

- New transcripts are written to `Output/<Channel>/Transcript/`; thumbnails remain shared at
  `Output/<Channel>/assets/<video_id>.jpg` and transcript image links become
  `![Thumbnail](../assets/<video_id>.jpg)` (relative to `Transcript/`).
- Summaries use a tag-specific filename: `<YYYY-MM-DD - Video Title [Tag]>.md` (and `.pdf`),
  where `Tag` comes from the active prompt preset (e.g. `[Exhaustive]`, `[Brief]`).
  Sanitize forbidden Windows characters and trim titles so the full path stays well under
  240 characters.
- **Legacy compatibility:** v1.0 transcripts at `Output/<Channel>/*.md` are never moved,
  renamed, or rewritten. Discovery for manual summarization accepts a single file, a list of
  files, or a channel/`Output` directory and finds both the new `Transcript/*.md` layout and
  legacy root-level `*.md`, while ignoring anything under `Summary/` or `assets/`. Tab 3 can
  read both.

## 3. AI provider client & connection test

- Generic OpenAI-compatible `POST` to `/v1/chat/completions` via `requests`, with
  `Authorization: Bearer <key>` (empty key allowed for local servers), UTF-8 throughout, and a
  configurable base URL (default `https://api.openai.com/v1`).
- Supported providers through the same client: OpenAI, OpenRouter, Gemini's OpenAI-compatible
  endpoint, and local Ollama / LM Studio servers (optional empty API key). Any other compatible
  endpoint works by editing the base URL and model.
- **Test Connection** button in Settings performs a lightweight, non-billing request and
  reports success/failure in the UI and `[WARN]` in `error.log` on failure — never echoing the
  key. Network/subprocess work runs in a worker thread; UI updates are routed through `after()`.

## 4. Long-video handling & language rule

- Above a configurable character threshold (default `30,000`, clamped to 8,000–120,000), split
  the transcript and run **Map-Reduce**: summarize each chunk, then summarize the combined
  chunk summaries into one final document. Sequential and deterministic; never parallelize.
- **Strict same-language output:** the summary must be written in the exact language of the
  transcript. Language-matching instructions live in code/prompt presets, independent of UI
  language. **Superseded 2026-12-03 by [ADR 0006](adr/0006-output-language-policy.md):**
  Indonesian originals summarize in Indonesian; every other language summarizes in English.

## 5. Prompt presets

Five built-in presets are stored in `data/prompts.json` (auto-created from code defaults,
gitignored). The UI provides **Save** and **Reset Default** for the editable prompt text.

| ID | Name | File tag | Intent |
|---|---|---|---|
| `exhaustive` | Exhaustive Analyst | `Exhaustive` | Auto-classifies Instructional / Discussion / Podcast / Keynote; Executive Summary, in-depth breakdown with `[MM:SS]` citations, 5–10 takeaways/data points, action checklist, conditional Mermaid. |
| `brief` | Executive Brief | `Brief` | Core thesis, 3–5 key pillars with metrics + timestamps, strategic implications, top 3 actions. |
| `study` | Deep Study Notes | `Study Notes` | Core concepts, mental models, real-world examples, glossary, conditional Mermaid concept map. |
| `sop` | Actionable SOP / Playbook | `SOP` | Prerequisites, exact tools/settings/commands, numbered timestamped steps, verification checklist. |
| `custom` | Custom Prompt | `Custom` | Editable starter template that preserves the same-language rule. |

- All prompts write in the transcript's language. LLM prompts contain no file-creation, PDF, or
  font instructions — those are application responsibilities.
- Mermaid diagrams are emitted **only when the content describes a workflow, architecture, or
  structured comparison** (never as decoration).

## 6. Export pipeline (Pure-Python PDF — locked)

- Always generate the rich `.md` summary (with conditional Mermaid fenced blocks).
- Optional `.pdf` export is rendered entirely in-process with **PyMuPDF** (`fitz.Story` +
  `fitz.Archive`), using the bundled `Carlito-Regular/Bold/Italic/BoldItalic.ttf` fonts for
  Unicode/Indonesian text, tables, blockquotes, wrapped code blocks and pagination. No
  `msedge.exe`, no `--headless`, no `--user-data-dir`, no browser discovery.
- Mermaid diagrams are **PNG-only**: request from `https://mermaid.ink/png/<base64>` first,
  fall back to `POST https://kroki.io/mermaid/png`, then to a cleanly styled code block.
  Enforce 10–15 s HTTP timeouts, validate `\x89PNG\r\n\x1a\n` magic bytes, and never fail the
  PDF when a diagram fails — emit one concise `[WARN]` and embed the source fallback. SVG is
  explicitly forbidden because MuPDF drops Mermaid's `<foreignObject>` text labels.
- `assets/js/mermaid.min.js` is obsolete and is removed from the source tree, the spec and the
  packaging script. `Host Grotesk` and `JetBrains Mono` remain for the desktop UI; all four
  Carlito TTFs remain bundled for PDF typography.
- `error.log` invariants: path is the portable root (`Path(sys.executable).resolve().parent`
  when frozen, else repo root) — never inside `_internal/`; the file is created **lazily** only
  when a `[WARN]`/`[ERROR]` is recorded; every line passes through `_sanitize_error()` so API
  keys and bearer headers can never be logged. PDF warnings are emitted once (no
  `[WARN] [WARN]` duplication).
- Any PDF failure keeps the `.md` intact and never aborts the summary or download batch.

## 7. UI changes

- **Tab 1 (Download Queue):** unchecked `[ ] Auto-Summarize` (summaries run inside the existing
  45–75 s inter-video cooldown) plus a preset selector.
- **Tab 2 (Settings & Maintenance):** wrapped in `CTkScrollableFrame`; adds AI Provider settings
  (base URL, API key, model, Test Connection) and PDF settings (enable PDF, overwrite existing).
- **New Tab 3 (AI Summary):** manual single-file/batch summarization from discovered transcripts,
  with `[ ] Overwrite existing` unchecked by default.
- **Concurrency:** a single active job lock is shared across Tab 1 downloads, Tab 3 summaries,
  and `yt-dlp` updates. Only one may run at a time; worker threads never touch widgets directly.

## 8. Configuration schema (backward compatible)

Existing `data/config.json` files keep working; missing keys are defaulted and invalid values
are normalized/clamped by `normalize_config()`.

| Key | Default | Notes |
|---|---|---|
| `ai_auto_summarize` | `false` | Tab 1 checkbox; off by default. |
| `ai_api_base_url` | `https://api.openai.com/v1` | Append `/chat/completions` in the client. |
| `ai_api_key` | `""` | Local secret; never logged. |
| `ai_model` | `gpt-4o-mini` | Any compatible model id. |
| `ai_selected_preset` | `exhaustive` | One of the five preset IDs. |
| `ai_chunk_char_limit` | `30000` | Clamp 8,000–120,000. |
| `ai_export_pdf` | `true` | Graceful fallback keeps `.md`. |
| `ai_overwrite_existing` | `false` | Tab 3 checkbox; off by default. |

## 9. Build plan — one stage at a time

Each stage ends with `py_compile`, import checks and automated tests, a commit on
`feat/AI-Summary`, and a **stop for review** before the next stage starts.

| Stage | Name | Scope (and explicit non-goals) |
|---|---|---|
| **A — Foundation** | Layout, config schema, prompt presets | `exporters.py` path helpers (new `Transcript/`, shared `assets/`, summary `[Tag]` paths, legacy + new discovery), `config_manager.py` AI defaults/normalization, new `prompt_manager.py` with 5 presets + `data/prompts.json` + reset. No `summarizer.py`, PDF, or `gui.py` changes. |
| **B — AI Engine** | Client + Map-Reduce | New `summarizer.py`: generic chat-completions client, connection test, chunking, same-language enforcement, preset rendering. No PDF or UI wiring. |
| **C — PDF & Mermaid Engine** | Pure-Python rendering | (Superseded) Edge + offline JS build; **approved replacement:** PyMuPDF `fitz.Story`/`fitz.Archive` with bundled Carlito fonts, PNG Mermaid via `mermaid.ink` → `kroki.io` → styled code fallback, lazy scrubbed `error.log`. No UI wiring. |
| **D — UI & Pipeline Wiring** | Tabs 1–3, job lock | `gui.py` tabs/settings, auto-summarize during cooldown, manual summarization, shared single-job lock, pipeline integration. |
| **E — Package & Merge** | Portable build + merge | Portable verification and merge `feat/AI-Summary` → `main`; packaging assets updated to drop `assets/js/mermaid.min.js` and bundle PyMuPDF wheels/binaries. |
| **C2 — Pure-Python pivot** | Stage 2 + Stage 3 | TDD breakdown in `docs/PROGRESS.md`: Stage 2 = `error.log` seam + PNG Mermaid fetch fallback; Stage 3 = PyMuPDF rendering, spec/requirements/packaging changes, frozen verification. |
