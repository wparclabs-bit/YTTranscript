# Changelog

## v1.3.1 — 2026-12-04 (Released)

Patch release on top of v1.3.0: the active Live Pipeline step now carries a subtle animated outer orbit ring, so long-running work visibly reads as active without disturbing the calm Light/Dark aesthetic. Purely visual — no backend, config-schema, dependency or packaging behaviour changes. Merged from `feat/ui-working-ring-polish` into `main` as merge commit `17e45d5`; annotated tag `v1.3.1`.

### Added
- Reusable **`WorkingOrbitRing`** component: a `+8px` concentric SVG around the 32px step circle, a 16% terracotta track, a 30% circumference arc in a lighter accent tint, 2px round caps, `1.2s linear infinite` rotation and a `200ms` opacity fade.
- The orbit runs only on the current step while `job.status === "running"`; paused, cancelled, completed and errored states fade it out. The inner circle, icon and number stay stationary, and the ring is absolutely positioned with `pointer-events-none`, so there is zero layout shift.
- Light/Dark `--working-orbit-*` tokens: Light base `#bf4520`, Dark base `#d97757`, arc mixed toward white, and a gentle opacity pulse fallback under `prefers-reduced-motion: reduce`.

### Verification
- `py_compile` on all `src/*.py`: OK.
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **230/230 PASS**.
- Frontend: `npm run typecheck` and `npm run build` PASS.
- Headless Edge at 1280×820 in Light, Dark and reduced-motion: concentric (centre delta `0`), 40px ring around the 32px circle, no clipping, inner circle rect unchanged while running/paused/done, and ring opacity `0` after pause/done.

## v1.3.0 — 2026-12-04 (Released)

Feature release on top of v1.2.1: the **Editorial Flowchart Engine** turns a video transcript into validated `yt-flowchart-json` diagrams, renders them as deterministic Light/Dark editorial SVGs in the Studio, and exports them as direct vector PDFs, standalone SVGs or a self-contained HTML page. Summaries are still one portable `.md` file, now with a zero-plugin Obsidian Mermaid preview above the collapsed JSON source. Released on `main` as merge commit `3876f91`, annotated tag `v1.3.0`; v1.2.1/v1.2/v1.1 tags and ZIPs remain untouched.

### Added
- **Editorial Flowchart preset** (`flowchart`, file tag `Flowchart`) with a strict Flowchart JSON v1 schema (`yt-flowchart-json` fence): 1–2 diagrams, 4–9 nodes each, at most 2 focal nodes, semantic kinds, real decisions/branches/loops. Map/reduce phases stay plain text; only the final synthesis emits JSON, with exactly one targeted retry for malformed output or CJK drift.
- **Deterministic editorial SVG engine** (pure Python + PyMuPDF text measurement): paper/ink/accent tokens baked in, explicit arrow polygons, orthogonal routing, chamfered decisions, light/dark themes, and auto-orientation that flips wide `LR` ribbons to `TD` (>5 ranks, >1250 px, or >1050 px with aspect >2.4) while compact 3–5 stage rows stay horizontal.
- **Document Studio viewer upgrades:** live theme-synced SVG cards, **Fit / 100%** zoom, **Copy JSON**, **Export SVG** and self-contained **Export HTML** alongside the existing PDF actions. Malformed payloads fall back to the raw JSON with a subtle notice.
- **Direct vector SVG-to-PDF export:** `convert_to_pdf()` + `show_pdf_page(keep_proportion=True)` on one page per diagram, with automatic **A4 Portrait / Landscape** selection (aspect > 1.35 → landscape), selectable text and zero raster images (~198–203 KB per 9-node diagram vs the ~4.4 MB M1 Story probe).
- **Zero-plugin Obsidian hybrid `.md`:** `<!-- yt-flowchart-preview:start/end -->` Mermaid preview (`flowchart TD|LR`, kind-specific shapes, escaped labels, `classDef focal`, reserved/collision-safe node IDs) above `<details><summary>Flowchart Source (YT-Transcript)</summary>` with the canonical `yt-flowchart-json` fence. No `.svg` sidecars are written on summarize; manual **Export SVG** still writes `[Diagram N].svg` beside the `.md`.

### Changed
- App version is now **1.3.0** in the bridge, frontend package/lockfile, mock bridge, portable packager and packaging tests; the portable archive target is `YTTranscript-v1.3.0-Portable-win64.zip`.
- Built-in prompt version 6 (TD-first guidance; `LR` reserved for compact 3–5 stage flows). Unmodified `data/prompts.json` presets refresh; customized/user presets are preserved.
- Legacy Mermaid summaries and Markdown PDFs keep their previous rendering/export path unchanged; flowchart documents auto-detect through the `yt-flowchart-json` fence (legacy bare-fence, M3.5 image hybrid and M3.6 Mermaid hybrid all decode).

### Verification
- `py_compile` on all `src/*.py`: OK (17 files).
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **230/230 PASS**.
- Frontend: `npm run typecheck` and `npm run build` PASS (offline bundle, no new packages).
- Real WebView2 smoke probe (`py -3.12 src/web_app.py --smoke 4.5 --smoke-out smoke.json`): exit `0`, `{"mode":"real","ready":true,"version":"1.3.0","ytdlp":"2026.11.23","presets":6,"library":0,"configKeys":16,"errors":[]}`; no `error.log`.
- PDF spot checks: 9-node `TD` 1 page / 202,442 B portrait; compact `LR` 1 page / 198,659 B landscape; two-diagram hybrid 2 pages / 204,751 B (portrait + landscape, 0 raster images).
- Released: merged to `main` as `3876f91` and annotated tag `v1.3.0`.

## v1.2.1 — 2026-12-04 (Released)

Patch release on top of v1.2: original-caption resolution for auto-dubbed / multi-audio videos, plus a deterministic two-rule summary language policy. No UI, config-schema, dependency or packaging changes. Released from `fix/auto-dub-captions` into `main` as merge commit `cf02837` and annotated tag `v1.2.1`; the `v1.2` tag and its ZIP remain untouched.

### Fixed
- Auto-dubbed / multi-audio videos were skipped as `no original captions` because the metadata language (`en-US`) was compared against YouTube's base caption keys (`en`, `en-orig`) as exact strings. The original spoken language is now resolved from `info["language"]`, then from the original audio format's language, and caption keys are matched base-aware (legacy `iw`/`in`/`ji`/`jw`/`mo`/`tl` aliases mapped). Exactly one track is requested per video, plain automatic captions are never substituted when `*-orig` tracks exist, and `live_chat` is ignored.
- Caption failures are now reported separately and honestly: *no captions*, *track unavailable*, *HTTP 429 rate-limited*, and download errors no longer collapse into one message.
- English transcripts could be summarised in whatever language the model preferred (a free provider returned a fully Chinese summary for an `en-US` transcript). Summaries now follow exactly two rules: Indonesian originals → Bahasa Indonesia, every other original language → English, missing/unknown → English. Transcripts stay verbatim and are never translated.
- A predominantly-CJK summary triggers exactly one corrective retry for both targets; a second CJK response is kept with a single `[WARN]` — the retry loop is hard-bounded.
- Built-in presets bumped to prompt version 4 so unmodified `data/prompts.json` presets refresh with the language policy.

### Changed
- Removed the retired v1.1 CustomTkinter UI (`src/gui.py`), its worker classes and all Tk-only widget/geometry tests. Core backend tests that lived in the same files were kept.
- Dropped `customtkinter` from `requirements.txt`; `YTTranscript.spec` still excludes `tkinter`/`customtkinter` as a packaging guard.
- Added `docs/ROADMAP.md` (v1.3–v1.5 milestones), rewrote the root `AGENTS.md` for the PyWebView + React architecture, and added the Windows build/release workflow (`.github/workflows/release.yml`).
- Added `docs/adr/0006-output-language-policy.md` recording the two-rule language decision and its trade-offs.

### Verification
- `py -3.12 -m py_compile` on all `src/*.py`: OK (16 files).
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **132/132 PASS** (103 baseline + 18 caption-selection + 11 summary-language).
- `frontend`: `npm run typecheck` PASS.
- Live run on `H2nWsau3ItE`: detected `en-US`, selected `auto-orig` `en-orig` only, 392 cues → 36 paragraphs → 37,427 B Markdown; no `error.log`, no `Output/` or `data/archive.txt` writes.
- Live frozen `.exe` QA pass: `mode=real`, `ready=true`, `errors=[]`, portable `data/webview/` inside the app folder.
- Post-Tk-removal check (pre-release): `py_compile` OK; **103/103 PASS**; live `--smoke 3.0` probe `mode=real, ready=true, errors=[]`.
- Clean-room frozen smoke from a fresh `%TEMP%` extraction of the release ZIP: exit `0`, `{"mode":"real","ready":true,"version":"1.2.1","ytdlp":"2026.11.23","presets":5,"library":0,"configKeys":16,"errors":[]}`, portable `data/webview/EBWebView` created inside the folder, `error.log` absent.
- Release artifact: `dist/YTTranscript-v1.2.1-Portable-win64.zip` — **76,682,605 bytes**, `testzip()` clean, 287 entries, zero user state/dev files, `bin/yt-dlp.exe` included.
- SHA-256: `ff2c53cbb249a293b5b89e1ecfe63b100bf588157cd181b6c059cf93c3911856`
- Prior artifacts untouched: v1.2 ZIP **76,674,754 bytes** / `63a951f1c8bb21199781212d002886421edcc1f0cb2e70886c24925bf6e8e1dc`; v1.1 ZIP **73,177,722 bytes** / `c8cf84dcad9060e07ca2a4d97a20a17c9606d4882460a80642ea53e938bffbb3`.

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
