# Documentation Index

Project: **Portable Windows 11 YouTube Transcript & AI Summary Studio**
Deliverable folder name: **`YTTranscript`**

## Read in this order

1. [`HANDOFF.md`](HANDOFF.md) — **session checkpoints**: the latest v1.9.0 release-candidate block is at the top; older v1.8.2/v1.8.1/v1.8.0/v1.7.0/v1.5.0 entries are historical.
2. [`../AGENTS.md`](../AGENTS.md) — current PyWebView architecture, removed legacy policy, invariants and commands.
3. [`../ROADMAP.md`](../ROADMAP.md) - **canonical roadmap**: released v1.8.0, the v1.7.0 baseline, the deferred backlog and the mandatory release chain.
4. [`ARCHITECTURE.md`](ARCHITECTURE.md) — shipped module map, end-to-end data flow, the diagram render seam, the vector-native PDF pipeline and the bridge surface.
5. [`PROGRESS.md`](PROGRESS.md) — authoritative stage status, verification detail and "Resume here" (its top section only; the rest is archival).
6. [`adr/`](adr/) — **13** architectural decision records. `0006` records the two-rule summary language policy, `0007` the validated Flowchart JSON engine, `0008` the 18-skill diagram suite and the vector-native PDF pipeline, `0011` the v1.8 Audio & Meeting Engine, `0012` local whisper.cpp, and `0013` the Phase C live recorder + dual-track pipeline.
7. [`plans/editorial-flowchart-engine.md`](plans/editorial-flowchart-engine.md) — working handoff for the diagram engine (v1.3 M1 → v1.4.0), including the layout notes carried into v1.5.0.
8. [`portable_windows_11_youtube_transcript_downloader_prd.md`](portable_windows_11_youtube_transcript_downloader_prd.md) — original PRD (v1.0-era normative text; header notes which parts are superseded).
9. [`PRD_v1.1_AI_Summary.md`](PRD_v1.1_AI_Summary.md) — normative v1.1 spec: AI summary, pure-Python PDF, schemas, UI and stage scope (delivered/closed).
10. [`IMPLEMENTATION_DECISIONS.md`](IMPLEMENTATION_DECISIONS.md) — decisions resolved after the original PRD was frozen (Rounds 1–8 plus the v1.1 pivot, closure and v1.2 direction).
11. [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) — original build plan, v1.1 stage summary and v1.2 phases (historical).
12. [`V1_2_UI_INVENTORY.md`](V1_2_UI_INVENTORY.md) — zero-feature-loss contract for the PyWebView + React Studio.
13. [`../CHANGELOG.md`](../CHANGELOG.md) — release records and checksums.
14. [`../frontend/README.md`](../frontend/README.md) — frontend commands, bridge modes and audit URL parameters.
15. [`MANUAL_QA_CHECKLIST.md`](MANUAL_QA_CHECKLIST.md) — perpetual pre-release manual regression checklist (core baseline, Audio & Meeting QA-1…QA-5, Live Recorder QA-6, hygiene and the portable clean-room smoke).

## Current status (2026-12-13)

- **v1.9.0** on `feat/phase-c-live-recorder`: Phase C Live Meeting Audio Recorder (ADR 0013, issue #7) — dual-track WASAPI capture, crash-safe `data/recordings/` sessions, dual-track STT (`You` / `Remote` / `Remote 1..N`), silent-track skip, pure-Python no-ffmpeg fallback, the Live Recorder UI and the persistent REC/PAUSED pill. Version `1.9.0`; portable ZIP built/audited for clean-room hardware QA. **v1.8.2 is the previous released version on `main`** (annotated tag `v1.8.2`, merge `acbaadf`, 2026-12-12).
- **v1.8.0 released 2026-12-12** on `main` (annotated tag `v1.8.0`): on-demand `ffmpeg.exe`, four pure-REST cloud STT providers with write-only DPAPI keys, YouTube no-caption fallback, meeting/local-media intake to `Output/_Meetings/` + `Output/_LocalMedia/`, and the built-in **Minutes of Meeting (MoM)** preset (ADR 0011).
- **Phase B local whisper.cpp** shipped in v1.8.2 (ADR 0012): pinned `b5907` sidecar + five-model GGML manager, keyless execution, sequential setup panel and live readiness; NVIDIA NIM Riva gRPC (Slice B2) remains **Deferred**.
- **Workflow suite (v1.7.0)** — in-app update checker, Obsidian & Notion export (write-only Notion token), watched channels/playlists (ADR 0010); **multi-provider AI** with Provider Profiles and the DPAPI vault (ADR 0009).
- **Verification:** `py_compile` OK, **849/849** backend tests, **52/52** frontend state tests, `npm run typecheck` + `npm run build` PASS.
- **Artifact:** `dist/YTTranscript-v1.9.0-Portable-win64.zip` — 77,384,914 bytes (73.80 MiB), 288 entries, SHA-256 `d96b228e8596076be408918fd9ee66e94ed6ef332062fdcccc4a8860faf32305`; positive `_portaudiowpatch*.pyd` bundle check, zero `numpy`/Whisper payload/user state. Clean-room exe at `D:\WingAI\Cleanroom\YTTranscript\YTTranscript.exe`. v1.8.2 artifact: 77,200,410 bytes, SHA-256 `d139cc38…25c51`.
- **Next:** manual clean-room v1.9.0 hardware QA (mic/headset/speaker/FxSound matrix), then merge/tag with explicit approval; Phase B Slice B2 (NIM gRPC) is Deferred (ADR 0012 §7).

## Conventions

- All documentation lives in `docs/`, except the root `README.md`, `CHANGELOG.md`, `AGENTS.md` and `ROADMAP.md`.
- [`ROADMAP.md`](../ROADMAP.md) is the single forward plan; [`PROGRESS.md`](PROGRESS.md) is the historical record.
- `PROGRESS.md` is updated at the end of every stage and immediately on any interruption; its top section is the authoritative "Resume here". Older entries are archival and remain untouched.
- ADRs are short by design; they carry a status line and only the context/decision/why needed to avoid re-litigation.
- Any decision that refines or deviates from the PRD must be recorded in `IMPLEMENTATION_DECISIONS.md` and linked from the relevant PRD header note.
- The app binary (`bin/yt-dlp.exe`), Node/npm design tooling and the WebView2/Edge runtime are dev/build concerns; none ship in `YTTranscript/` except `bin/yt-dlp.exe`.
