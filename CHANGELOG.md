# Changelog

## Unreleased — post-v1.2 housekeeping

- Removed the retired v1.1 CustomTkinter UI (`src/gui.py`), its worker classes and all Tk-only widget/geometry tests. Core backend tests that lived in the same files were kept.
- Dropped `customtkinter` from `requirements.txt`; `YTTranscript.spec` still excludes `tkinter`/`customtkinter` as a packaging guard.
- Added `docs/ROADMAP.md` (v1.3–v1.5 milestones) and rewrote the root `AGENTS.md` for the PyWebView + React architecture.
- Verification after removal: `py_compile` OK; **103/103 PASS**; live `--smoke 3.0` probe `mode=real, ready=true, errors=[]`.

## v1.2 — 2026-12-02 (Released)

Warm Editorial **PyWebView + React Studio** shell on top of the unchanged v1.1 portable backend. Released from `feat/v1.2-ui-studio` into `main` as annotated tag `v1.2`; tag `v1.1` and its ZIP remain untouched.

### Added
- PyWebView bridge (`src/ui_bridge.py`) exposing config, download queue, summaries, presets, library, PDF export, dialogs, clipboard and maintenance to the React frontend over `window.pywebview.api`; native window kept private as `_window`.
- React 18 + TypeScript + Vite + Tailwind Studio (`frontend/`) with warm editorial typography, **Dark default + one-click Light theme** persisted in `localStorage`.
- Master-Detail **Library rail** with channel/search filters, thumbnails, summaries and legacy v1.0 transcript discovery.
- Four views: **New Batch**, **Live Pipeline**, **Document Studio**, **Manual Summarize**, plus a grouped Settings modal (AI, Transcription & Archive, Presets, Engine & Appearance).
- Live four-stage pipeline stepper, counters, collapsible technical log, Pause/Resume/Cancel.
- **Open Result Folder** on job completion: finished download/summary/PDF jobs report `result_dir`/`result_path`, the pipeline shows a one-click folder button, and a dismissible completion banner keeps it one click away from any other view. The handler validates the target against `Output/` and session-picked roots.
- Offline Markdown + bundled Mermaid rendering in Document Studio; async single-file PDF re-export.
- Portable WebView2 profile at `data/webview/` inside the app folder.

### Changed
- `src/main.py` cut over to `web_app.run(argv)`; PyWebView's built-in local HTTP server serves the bundled `frontend/dist`. The v1.1 CustomTkinter app remains in source for tests only and is excluded from the package.
- PyInstaller spec bundles the React Studio, PyWebView/pythonnet/clr_loader, WebView2 native DLLs and fonts; excludes Tk/CustomTkinter.
- Portable packager writes a files-only v1.2 ZIP with a stricter hygiene audit and SHA-256 report.

### Verification
- `py -3.12 -m py_compile` on all `src/*.py`: OK (16 files).
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **122/122 PASS**, zero skips (97 v1.1 baseline + 25 v1.2 bridge/UI/packaging/result-folder tests).
- Frontend: `npm run typecheck` and `npm run build` PASS; `frontend/dist` 62 files / 5.21 MiB with zero CDN references.
- Clean-room frozen smoke from a fresh `%TEMP%` extraction of the release ZIP: exit `0`, `{"mode":"real","ready":true,"version":"1.2.0","ytdlp":"2026.11.23","presets":5,"library":0,"configKeys":16,"errors":[]}`, portable `data/webview/EBWebView` created inside the folder, `error.log` absent.
- Release artifact: `dist/YTTranscript-v1.2-Portable-win64.zip` — **76,674,754 bytes**, `testzip()` clean, 287 entries, zero user state/dev files.
- SHA-256: `63a951f1c8bb21199781212d002886421edcc1f0cb2e70886c24925bf6e8e1dc`
- v1.1 artifact untouched: `dist/YTTranscript-v1.1-Portable-win64.zip` — 73,177,722 bytes, SHA-256 `c8cf84dcad9060e07ca2a4d97a20a17c9606d4882460a80642ea53e938bffbb3`.

### Known limitation
- Live `mermaid.ink`/`kroki.io` PDF diagram fetches still require a network-enabled machine; client-side Mermaid in Document Studio is bundled and works offline. Diagram failures fall back to a styled code block and never fail the PDF.

## v1.1 — 2026-12-02 (Closed / Released)

Stable baseline on `main`, annotated tag `v1.1` at commit `c4116cd`.

### Added
- AI Summary workspace (Tab 3) with five presets, Map-Reduce summarization, preset save/reset, and PDF export.
- Auto-summarize during the post-download cooldown under the shared single-job lock.
- Editable model dropdown with **Fetch Models** and **Save AI Settings**.
- Pure-Python PDF export via PyMuPDF `Story`/`Archive`/`DocumentWriter` with bundled Carlito fonts — no headless browser, no `ffmpeg`, no Node.js/Deno.
- PNG Mermaid pipeline: `mermaid.ink` (`scale=2`) → `kroki.io` → styled code fallback, with a one-shot LLM syntax repair.
- Atomic composited diagram cards: title banner + PNG rasterized into a single image so captions can never split across pages.
- Versioned built-in preset auto-refresh that preserves user-edited and custom presets.
- Portable-root, lazy, secret-scrubbed `error.log` with single-warning dedup.

### Changed
- Output layout: `Output/<Channel>/Transcript/`, `Summary/`, and shared `assets/`; legacy v1.0 transcripts remain untouched.
- Diagram sizing: full-width 480 pt card canvas, white-border auto-trim, and tall `TD` flowcharts scaled up to 550 pt.
- Packaging: `pymupdf-lite`, external swappable `bin/yt-dlp.exe`, no browser JS assets or heavy optional dependencies.

### Fixed
- Literal single quotes in Mermaid labels, stranded bold/plain diagram titles, orphan section headings, compact-diagram pagination, math glyphs (`×`, `÷`, `≠`, `→`, …), and inline LaTeX wrappers (`$B/L$`, `$gr\rightarrow…$`).

### Verification
- `py -3.12 -m py_compile` on all 13 `src/*.py`: OK.
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **97/97 PASS**, zero skips.
- Release artifact: `dist/YTTranscript-v1.1-Portable-win64.zip` — 73,177,722 bytes, `testzip()` clean.
- SHA-256: `c8cf84dcad9060e07ca2a4d97a20a17c9606d4882460a80642ea53e938bffbb3`

### Known limitation
- Live `mermaid.ink`/`kroki.io` endpoints were unreachable in the development environment; PNG rendering was validated with mocked `scale=2` fixtures and exact URL/theme unit assertions.
