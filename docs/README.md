# Documentation Index

Project: **Portable Windows 11 YouTube Transcript & AI Summary Studio**
Deliverable folder name: **`YTTranscript`**

## Read in this order

1. [`HANDOFF.md`](HANDOFF.md) — **new-session entry point**: what to read, current git/test state, the `v1.5.0` mission, branch protocol, traps and the first-session checklist.
2. [`../AGENTS.md`](../AGENTS.md) — current PyWebView architecture, removed legacy policy, invariants and commands.
3. [`../ROADMAP.md`](../ROADMAP.md) - **canonical roadmap**: the shipped `v1.5.0` milestone (HTML export, Studio speed, diagram polish), the `v1.4.0` baseline, the deferred backlog and the mandatory release chain.
4. [`ARCHITECTURE.md`](ARCHITECTURE.md) — shipped module map, end-to-end data flow, the diagram render seam, the vector-native PDF pipeline and the bridge surface.
5. [`PROGRESS.md`](PROGRESS.md) — authoritative stage status, verification detail and "Resume here" (its top section only; the rest is archival).
6. [`adr/`](adr/) — **8** architectural decision records. `0006` records the two-rule summary language policy, `0007` the validated Flowchart JSON engine, and `0008` the 18-skill diagram suite and the vector-native PDF pipeline.
7. [`plans/editorial-flowchart-engine.md`](plans/editorial-flowchart-engine.md) — working handoff for the diagram engine (v1.3 M1 → v1.4.0), including the layout notes carried into v1.5.0.
8. [`portable_windows_11_youtube_transcript_downloader_prd.md`](portable_windows_11_youtube_transcript_downloader_prd.md) — original PRD (v1.0-era normative text; header notes which parts are superseded).
9. [`PRD_v1.1_AI_Summary.md`](PRD_v1.1_AI_Summary.md) — normative v1.1 spec: AI summary, pure-Python PDF, schemas, UI and stage scope (delivered/closed).
10. [`IMPLEMENTATION_DECISIONS.md`](IMPLEMENTATION_DECISIONS.md) — decisions resolved after the original PRD was frozen (Rounds 1–8 plus the v1.1 pivot, closure and v1.2 direction).
11. [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) — original build plan, v1.1 stage summary and v1.2 phases (historical).
12. [`V1_2_UI_INVENTORY.md`](V1_2_UI_INVENTORY.md) — zero-feature-loss contract for the PyWebView + React Studio.
13. [`../CHANGELOG.md`](../CHANGELOG.md) — release records and checksums.
14. [`../frontend/README.md`](../frontend/README.md) — frontend commands, bridge modes and audit URL parameters.

## Current status (2026-12-11)

- **v1.7.0 released on `main`** (merge `3eb5f7e`, annotated tag `v1.7.0`); push of `main` + tag pending approval. v1.6.0 shipped earlier.
- **Workflow suite (v1.7.0)** — in-app update checker (GitHub Releases, never auto-installs), Obsidian & Notion export (Notion token only in the DPAPI vault, write-only), and watched channels/playlists sync (metadata-only `--flat-playlist` checks, `data/watchlist.json`; ADR 0010).
- **Multi-provider AI** — Provider Profiles for OpenAI-compatible (incl. NVIDIA NIM), Anthropic and Gemini, Saved & Recent Models with a Quick Switcher, and API keys encrypted in a Windows DPAPI vault (`data/secrets.dat`, write-only; ADR 0009). Templates ship blank models: Fetch Models first.
- **Editorial HTML Reader** — one summary becomes one self-contained offline `.html` with inline vector diagrams, a collapsible TOC, copy buttons, a light/dark toggle and a print stylesheet.
- **Studio speed** — one batch bridge call per document, a unified Export menu (PDF/HTML/Markdown/Bundle), Rail quick exports and a diagram hover toolbar.
- **Diagram polish** — quadrant label leaders, state-machine outer-gutter return edges, higher-contrast dark gridlines, compact dense sequences/pipelines and ER verb wrapping.
- **Verification:** `py_compile` OK, **531/531** unit tests, `npm run typecheck` + `npm run build` PASS, clean-room frozen smoke `mode:"real", ready:true, version:"1.7.0", configKeys:32, errors:[]`.
- **Artifact:** `dist/YTTranscript-v1.7.0-Portable-win64.zip` — 77,058,977 bytes, SHA-256 `8877c012…57f69f3` (see [`../CHANGELOG.md`](../CHANGELOG.md)).
- **Next:** the deferred backlog in [`../ROADMAP.md`](../ROADMAP.md).

## Conventions

- All documentation lives in `docs/`, except the root `README.md`, `CHANGELOG.md`, `AGENTS.md` and `ROADMAP.md`.
- [`ROADMAP.md`](../ROADMAP.md) is the single forward plan; [`PROGRESS.md`](PROGRESS.md) is the historical record.
- `PROGRESS.md` is updated at the end of every stage and immediately on any interruption; its top section is the authoritative "Resume here". Older entries are archival and remain untouched.
- ADRs are short by design; they carry a status line and only the context/decision/why needed to avoid re-litigation.
- Any decision that refines or deviates from the PRD must be recorded in `IMPLEMENTATION_DECISIONS.md` and linked from the relevant PRD header note.
- The app binary (`bin/yt-dlp.exe`), Node/npm design tooling and the WebView2/Edge runtime are dev/build concerns; none ship in `YTTranscript/` except `bin/yt-dlp.exe`.
