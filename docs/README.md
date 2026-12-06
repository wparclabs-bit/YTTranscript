# Documentation Index

Project: **Portable Windows 11 YouTube Transcript & AI Summary Studio**
Deliverable folder name: **`YTTranscript`**

## Read in this order

1. [`HANDOFF.md`](HANDOFF.md) — **new-session entry point**: what to read, current git/test state, the `v1.5.0` mission, branch protocol, traps and the first-session checklist.
2. [`../AGENTS.md`](../AGENTS.md) — current PyWebView architecture, removed legacy policy, invariants and commands.
3. [`../ROADMAP.md`](../ROADMAP.md) — **canonical roadmap**: the shipped `v1.4.0` baseline, the `v1.5.0` plan (HTML export, Studio speed, diagram polish), the deferred backlog and the mandatory release chain.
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

## Current status (2026-12-05)

- **v1.4.0 released on `main`** (merge `9ce31ef`, bump `6cd6034`, annotated tag `v1.4.0`); `main` and the tag are pushed to `origin`.
- **18 diagram skills across 6 families** render deterministic offline vector SVG in the Studio and the PDF; the saved `.md` stays portable Mermaid with a `%% editorial: <skill_id>` comment.
- **Vector-native PDF** — 0 raster images, selectable text, atomic heading + diagram rows, ~100–115 KB for a multi-diagram summary.
- **Studio/PDF parity** — older saved `.md` flowcharts upgrade to editorial vector on load/export and fall back to Mermaid only for unparseable or unsupported types.
- **Verification:** `py_compile` OK, **348/348** unit tests, `npm run typecheck` + `npm run build` PASS, clean-room frozen smoke `mode:"real", ready:true, version:"1.4.0", errors:[]`.
- **Artifact:** `dist/YTTranscript-v1.4.0-Portable-win64.zip` — 76,929,795 bytes, SHA-256 `4fa7b20e…d8d6c` (see [`../CHANGELOG.md`](../CHANGELOG.md)).
- **Next:** [`../ROADMAP.md`](../ROADMAP.md) — v1.5.0 Editorial HTML Export, Studio Speed & Diagram Polish.

## Conventions

- All documentation lives in `docs/`, except the root `README.md`, `CHANGELOG.md`, `AGENTS.md` and `ROADMAP.md`.
- [`ROADMAP.md`](../ROADMAP.md) is the single forward plan; [`PROGRESS.md`](PROGRESS.md) is the historical record.
- `PROGRESS.md` is updated at the end of every stage and immediately on any interruption; its top section is the authoritative "Resume here". Older entries are archival and remain untouched.
- ADRs are short by design; they carry a status line and only the context/decision/why needed to avoid re-litigation.
- Any decision that refines or deviates from the PRD must be recorded in `IMPLEMENTATION_DECISIONS.md` and linked from the relevant PRD header note.
- The app binary (`bin/yt-dlp.exe`), Node/npm design tooling and the WebView2/Edge runtime are dev/build concerns; none ship in `YTTranscript/` except `bin/yt-dlp.exe`.
