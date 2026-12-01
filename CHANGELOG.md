# Changelog

## Unreleased — v1.2 (preparation on `feat/v1.2-ui-studio`)

PyWebView + React shell redesign. No runtime code shipped yet; branch cut from frozen `v1.1` (`c4116cd`). The zero-feature-loss baseline and backend bridge surface are documented in [`docs/V1_2_UI_INVENTORY.md`](docs/V1_2_UI_INVENTORY.md); staging is tracked in [`docs/PROGRESS.md`](docs/PROGRESS.md) and [`AGENTS.md`](AGENTS.md) §6.

- Planned: PyWebView bridge exposing config, transcription, summary, presets, PDF, shell and maintenance functions to a React frontend.
- Constraint: every v1.1 guardrail and control must survive; Node/npm and WebView2 remain dev/build-only, never shipped runtime dependencies.

## v1.1 — 2026-12-02 (Closed / Released)

Stable baseline on `main`, annotated tag `v1.1` at commit `9b05dfb`.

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
