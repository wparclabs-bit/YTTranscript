# Documentation Index

Project: **Portable Windows 11 YouTube Transcript Downloader**
Deliverable folder name: **`YTTranscript`**

## Read in this order

1. [`../AGENTS.md`](../AGENTS.md) — current PyWebView architecture, removed legacy policy, invariants and commands.
2. [`ROADMAP.md`](ROADMAP.md) — approved v1.3–v1.5 milestones and the milestone kickoff checklist.
3. [`portable_windows_11_youtube_transcript_downloader_prd.md`](portable_windows_11_youtube_transcript_downloader_prd.md) — original PRD (v1.0-era normative text; header notes which parts are superseded).
4. [`PRD_v1.1_AI_Summary.md`](PRD_v1.1_AI_Summary.md) — normative v1.1 spec: AI summary, pure-Python PDF, schemas, UI and stage scope (delivered/closed).
5. [`IMPLEMENTATION_DECISIONS.md`](IMPLEMENTATION_DECISIONS.md) — decisions resolved after the original PRD was frozen (Rounds 1–8 plus v1.1 pivot, closure and v1.2 direction).
6. [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) — original build plan, v1.1 stage summary and v1.2 phases (historical).
7. [`adr/`](adr/) — 6 architectural decision records, each annotated with its v1.1/v1.2 status; 0006 records the 2026-12-03 two-rule summary language policy.
8. [`PROGRESS.md`](PROGRESS.md) — authoritative stage status, verification detail and "Resume here".
9. [`V1_2_UI_INVENTORY.md`](V1_2_UI_INVENTORY.md) — zero-feature-loss contract for the PyWebView + React Studio.
10. [`../CHANGELOG.md`](../CHANGELOG.md) — release records and checksums.

## Current status (2026-12-02)

- **v1.1 is closed and frozen** at `c4116cd`, annotated tag `v1.1`. Artifact: `dist/YTTranscript-v1.1-Portable-win64.zip` — 73,177,722 bytes, SHA-256 `c8cf84dc…bb3`.
- **v1.2 released (2026-12-02):** Warm Editorial PyWebView + React Studio on `main`, annotated tag `v1.2`. Artifact: `dist/YTTranscript-v1.2-Portable-win64.zip` — 76,674,754 bytes, SHA-256 `63a951f1…e1dc`; both ZIPs are `testzip()` clean.
- **Post-v1.2 housekeeping:** the v1.1 CustomTkinter UI (`src/gui.py`) is permanently removed and `customtkinter` is no longer installed; backend suite **103/103 PASS**; live `--smoke 3.0` reports `mode=real, ready=true, errors=[]`.
- **Shipped behaviour:** one rich `.md` per video with a `## Verbatim Transcript` section, optional thumbnail, AI summaries in `Output/<Channel>/Summary/`, and a pure-Python PyMuPDF PDF with PNG Mermaid cards. `.txt`/`.srt` exports were removed (decisions Rounds 7–8).
- **Next:** [`ROADMAP.md`](ROADMAP.md) — v1.3 Studio Editing & Knowledge Search, then v1.4 and v1.5.
- No remote is configured; nothing has been pushed.

## Conventions

- All documentation lives in `docs/`, except the root `README.md`, `CHANGELOG.md` and `AGENTS.md`.
- `PROGRESS.md` is updated at the end of every stage and immediately on any interruption; its top section is the authoritative "Resume here". Older entries are archival and remain untouched.
- ADRs are short by design; they carry a status line and only the context/decision/why needed to avoid re-litigation.
- Any decision that refines or deviates from the PRD must be recorded in `IMPLEMENTATION_DECISIONS.md` and linked from the relevant PRD header note.
- The app binary (`bin/yt-dlp.exe`), Node/npm design tooling and the WebView2/Edge runtime are dev/build concerns; none ship in `YTTranscript/` except `bin/yt-dlp.exe`.
