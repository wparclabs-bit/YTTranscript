# Documentation Index

Project: **Portable Windows 11 YouTube Transcript Downloader**
Deliverable folder name: **`YTTranscript`**

## Read in this order

1. [`../AGENTS.md`](../AGENTS.md) — agent guardrails: portable storage, zero heavy dependencies, anti-429, Windows subprocess/UI rules.
2. [`portable_windows_11_youtube_transcript_downloader_prd.md`](portable_windows_11_youtube_transcript_downloader_prd.md) — source-of-truth PRD, **v1.1 (Markdown-only)**: architecture, schemas, UI layouts, module blueprint.
3. [`IMPLEMENTATION_DECISIONS.md`](IMPLEMENTATION_DECISIONS.md) — every decision resolved after the PRD was written (8 rounds), including Rounds 7–8 for the Markdown-only output.
4. [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) — complete final build plan, module contracts, stages, verification.
5. [`adr/`](adr/) — 5 architectural decision records (short: title + context/decision/why).
6. [`PROGRESS.md`](PROGRESS.md) — stage status, what has been done, how to resume after interruption.

## Current status

- All 9 stages: **done** (2026-11-30). Release is ready.
- Current spec: **PRD v1.1 — one rich `.md` per video with a `## Verbatim Transcript` section, plus an optional thumbnail**; `.txt`/`.srt` removed.
- See [`PROGRESS.md`](PROGRESS.md) for the authoritative stage status and verification details.

## Conventions

- All documentation lives in `docs/`. No duplicate copies at the repo root.
- `PROGRESS.md` is updated at the end of every stage and immediately on any interruption.
- ADRs are short by design; status/considered options/consequences are added only when they carry real information.
- Any decision that refines or deviates from the PRD must be recorded in `IMPLEMENTATION_DECISIONS.md` and linked from the PRD header note.
- The app binary (`bin/yt-dlp.exe`), Node/Chrome design tooling, and the HTML design mock are dev/build concerns; none ship inside the app except `bin/yt-dlp.exe`.
