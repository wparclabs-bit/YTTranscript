# Documentation Index

Project: **Portable Windows 11 YouTube Transcript Downloader**
Deliverable folder name: **`YTTranscript`**

## Read in this order

1. [`../AGENTS.md`](../AGENTS.md) — guardrails: portable storage, zero heavy dependencies, anti-429, Windows subprocess/UI rules, v1.1 closure and v1.2 branch rules (§6).
2. [`portable_windows_11_youtube_transcript_downloader_prd.md`](portable_windows_11_youtube_transcript_downloader_prd.md) — original PRD (v1.0-era normative text; header notes which parts are superseded).
3. [`PRD_v1.1_AI_Summary.md`](PRD_v1.1_AI_Summary.md) — normative v1.1 spec: AI summary, pure-Python PDF, schemas, UI and stage scope (delivered/closed).
4. [`IMPLEMENTATION_DECISIONS.md`](IMPLEMENTATION_DECISIONS.md) — decisions resolved after the original PRD was frozen (Rounds 1–8 plus v1.1 pivot, closure and v1.2 direction).
5. [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) — original build plan, v1.1 stage summary and v1.2 planned phases.
6. [`adr/`](adr/) — 5 architectural decision records, each annotated with its v1.1/v1.2 status.
7. [`PROGRESS.md`](PROGRESS.md) — authoritative stage status, verification detail and "Resume here".
8. [`V1_2_UI_INVENTORY.md`](V1_2_UI_INVENTORY.md) — zero-feature-loss baseline for the PyWebView + React redesign.
9. [`../CHANGELOG.md`](../CHANGELOG.md) — release record, v1.1 checksum and v1.2 placeholder.

## Current status (2026-12-02)

- **v1.1 is closed and frozen** on `main` at `c4116cd`, annotated tag `v1.1`. No remote configured; nothing pushed.
- **Release artifact:** `dist/YTTranscript-v1.1-Portable-win64.zip` — 73,177,722 bytes, `testzip()` clean, SHA-256 `c8cf84dcad9060e07ca2a4d97a20a17c9606d4882460a80642ea53e938bffbb3`.
- **Verification:** `py -3.12 -m py_compile` OK (13 `src/*.py`); `py -3.12 -m unittest discover -s tests -p "test*.py"` **97/97 PASS**, zero skips.
- **Shipped behaviour:** one rich `.md` per video with a `## Verbatim Transcript` section, optional thumbnail, AI summaries in `Output/<Channel>/Summary/`, and a pure-Python PyMuPDF PDF with PNG Mermaid cards. `.txt`/`.srt` exports were removed (decisions Rounds 7–8).
- **v1.2 released (2026-12-02):** Warm Editorial PyWebView + React Studio merged into `main` and tagged `v1.2`; tag `v1.1` and both release ZIPs are recorded in `PROGRESS.md`/`CHANGELOG.md`. `V1_2_UI_INVENTORY.md` remains the zero-feature-loss contract.

## Conventions

- All documentation lives in `docs/`, except the root `README.md`, `CHANGELOG.md` and `AGENTS.md`.
- `PROGRESS.md` is updated at the end of every stage and immediately on any interruption; its top section is the authoritative "Resume here". Older entries are archival and remain untouched.
- ADRs are short by design; they carry a status line and only the context/decision/why needed to avoid re-litigation.
- Any decision that refines or deviates from the PRD must be recorded in `IMPLEMENTATION_DECISIONS.md` and linked from the relevant PRD header note.
- The app binary (`bin/yt-dlp.exe`), Node/npm design tooling and the WebView2/Edge runtime are dev/build concerns; none ship in `YTTranscript/` except `bin/yt-dlp.exe`.
