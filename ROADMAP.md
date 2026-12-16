# ROADMAP — YTTranscript

**Canonical roadmap.** `docs/ROADMAP.md` (the pre-v1.4 plan) now forwards here; the projects that plan described but never scheduled are preserved under [Deferred backlog](#deferred-backlog).

| Item | Value |
|---|---|
| Current release | **v1.14.0 - Preset Packs, In-App User Guide & Light Hover Contrast** (`feat/v1.14.0`, merged to `main` as `3e26336`, tagged `v1.14.0`, released 2026-12-15) |
| Previous release | **v1.13.0 - Actual Token Usage & Meta-Summary Discoverability** (`feat/v1.13-token-usage-meta-ux`, merged to `main` as `64a88cb`, tagged `v1.13.0`, released 2026-12-14) |
| Older release | **v1.12.0 - UI Dual-Language EN/ID** (merge `27116f7` on `main`, released 2026-12-14) |
| Next milestone | **Milestone 1 — v1.15.0: Repo Hygiene, Vault Hardening & Cross-Platform Contracts** (docs/ADR kickoff on `docs/v1.15-cross-platform-foundation`, M1.1 under review), then Milestones 2–4 (v1.16.0 modular bridge → v2.0.0-android standalone → v2.1.0-apple) per [ADR 0014](docs/adr/0014-cross-platform-standalone-architecture.md); deferred backlog: Phase B Slice B2 (NVIDIA NIM Riva gRPC) remains **Deferred** (ADR 0012 §7); Phase C hardware QA sign-off is manual |
| Test baseline | **1020/1020** backend (`py -3.12 -m unittest discover -s tests -p "test*.py"`) + **156/156** frontend tests (`npm test`) at v1.14.0 (968 backend / 147 frontend at v1.13.0) |
| Runtime rule | 100% pure Python at runtime — no Node, Deno, browser or network dependency for rendering/export; `ffmpeg.exe` is an **optional on-demand audio sidecar** (never bundled in the ZIP) |
| Tag rule | `v1.14.0`, `v1.13.0`, `v1.12.0`, `v1.11.0`, `v1.10.0`, `v1.9.0`, `v1.8.2`, `v1.8.1`, `v1.8.0`, `v1.7.0`, `v1.6.0`, `v1.5.1`, `v1.5.0`, `v1.4.0`, `v1.3.2`, `v1.3.1`, `v1.3.0`, `v1.2.1`, `v1.2` and `v1.1` tags are **immutable**; never move or rebuild them |

---

## v1.14.0 - 2026-12-15 (`feat/v1.14.0`, released: merge `3e26336`, tag `v1.14.0`)

Preset Packs, In-App User Guide and Light-mode Hover Contrast in three waves:
Wave 1 backend (bounded Preset Pack JSON export/import, custom preset delete,
`ai_selected_preset` accepting valid custom ids, symlink-safe User Guide path
resolution and `open_user_guide`); Wave 2 frontend (Preset Packs toolbar,
Custom/Delete lifecycle with 2-click confirm, User Guide buttons in the Rail and
Engine & Appearance, bilingual copy, and the WCAG AA Light `accent-hover`
token); Wave 3 version bump, bilingual docs, refreshed 17 screenshots and
regenerated guides, PyInstaller + portable packaging, and the clean-room smoke
test. The portable artifact is built by `scripts/package_portable.py` from the
PyInstaller output; released on `main` as merge `3e26336` and tagged `v1.14.0`
(README download links and SHA-256 refreshed in `1f309a9`).
Local artifact: `dist/YTTranscript-v1.14.0-Portable-win64.zip`
— 97,900,802 bytes, 295 entries, SHA-256
`b248c7873470f880d6372bc7d9c11fed3e20159f3dfe36c6e0f61b40872321ca`; the
clean-room smoke at `D:\WingAI\Cleanroom\YTTranscript\YTTranscript.exe` exited 0
with `mode:"real"`, `ready:true`, `version:"1.14.0"` and `errors:[]`.

---

## Upcoming — Cross-Platform & AI Hardening (Milestones 1–4, ADR 0014)

Decision record: [`docs/adr/0014-cross-platform-standalone-architecture.md`](docs/adr/0014-cross-platform-standalone-architecture.md).
Direction: **Android standalone first → Apple ecosystem (iPhone iOS + macOS)**;
mobile runs 100% on-device (no companion PC/server). One React codebase
(`frontend/`) behind the strict `Bridge` seam (`frontend/src/lib/bridge.ts`,
type in `frontend/src/lib/types.ts`); desktop-only capabilities gated by a
new `PlatformCapabilities` contract. Tracked on GitHub Project #3
*YTTranscript Super App Roadmap* (`wparclabs-bit`).

### Milestone 1 — `v1.15.0`: Repo Hygiene, Vault Hardening & Cross-Platform Contracts

- [ ] **M1.1** Sync v1.14.0 docs & author ADR 0014 (Cross-Platform Standalone Architecture) — *this docs branch*
- [ ] **M1.2** Introduce `SecretStore` interface & harden DPAPI vault (last-4 hints,
  `.bak` + corruption warning, atomic profile+key writes, active-key-only
  scrubbing, strip legacy plaintext fallbacks, preserve Gemini STT key reuse)
- [ ] **M1.3** Extract shared provider templates & model capability catalog
  (`shared/providers.json`, `shared/models.json`) as single source of truth
  for Python & TypeScript
- [ ] **M1.4** Add `PlatformCapabilities` contract to `Bridge` & `MockBridge`
  to cleanly gate desktop-only UI features

### Milestone 2 — `v1.16.0`: Smart Multi-Model & Modular Bridge

- [ ] **M2.1** Split `src/ui_bridge.py` (3,446 lines) into focused domain
  sub-bridges with zero JS API regressions
- [ ] **M2.2** Refactor `src/ai_providers.py` into protocol adapter registry +
  explicit POST retry/idempotency guardrails + soft `/models` discovery fallback UX
- [ ] **M2.3** Model-aware chunking, pre-flight context warnings & rich
  `ai_saved_models` presets (optional chunk limit, temperature, max tokens,
  paired prompt preset)

### Milestone 3 — `v2.0.0-android`: Android Standalone App

- [ ] **M3.1** Responsive mobile UI overhaul (Impeccable skill: bottom
  navigation, slide-over sheets, `safe-area-inset` handling, touch targets,
  zero desktop regression)
- [ ] **M3.2** Capacitor Android project setup & Keystore plugin compatibility
  spike (Capacitor 9 vs. 8 — ADR 0014 §5 gate)
- [ ] **M3.3** TypeScript `CapacitorBridge` core (native `CapacitorHttp` AI
  adapters, store-safe YouTube caption fetcher, shared chunker/summarizer,
  local document store)
- [ ] **M3.4** Android Share Intent ("Share from YouTube → YTTranscript") &
  signed APK/AAB build pipeline

### Milestone 4 — `v2.1.0-apple`: Apple Ecosystem (iPhone & macOS)

- [ ] **M4.1** Capacitor iOS target (Swift Package Manager), iOS Keychain
  `SecretStore` adapter & iOS Share Extension
- [ ] **M4.2** macOS Keychain backend for Python `SecretStore`, PyWebView
  WebKit verification & signed macOS `.app`/`.dmg` packaging

**Non-goals (v2.0):** no cross-device cloud sync server, no system-audio
recording on mobile, no bundled Python/`yt-dlp` or video-stream downloads
on mobile (ADR 0014 §4/§6).

---

## v1.13.0 - 2026-12-14 (`feat/v1.13-token-usage-meta-ux`)

Actual token usage tracking and Meta-Summary discoverability in three waves:
Wave 1 backend extraction (provider-reported usage parsers for
OpenAI-compatible/Ollama, Anthropic, and Gemini; a thread-safe multi-call
accumulator with a `partial` flag; YAML frontmatter persistence; and
`metadata.usage` / terminal `token_usage` bridge fields); Wave 2 frontend
presentation (one neutral JetBrains Mono `tabular-nums` pill in the Document
Studio, completion banner, and Live Pipeline, hidden for legacy documents,
plus the expanded/collapsed Meta-Summary entries and their 2-source
explanation in EN/ID); Wave 3 version/docs/packaging. Released on `main` as
`64a88cb` and tagged `v1.13.0` (annotated tag object `4e2c121`); the
[GitHub Release](https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.13.0)
publishes `YTTranscript-v1.13.0-Portable-win64.zip` — 77,725,234 bytes,
SHA-256 `447fce510cfd44e9c01d7189f4e50fa9a3db2ec6e5d964092072e69a61db0316`
(the local artifact matches the release asset digest). The ZIP is built by
`scripts/package_portable.py` from the PyInstaller output.

---

## v1.12.0 - 2026-12-14 (`feat/v1.12-ui-dual-language`)

UI Dual-Language EN/ID in three waves: Wave 1 core (`ui_language` config
key with strict `en`/`id` validation and atomic persistence, backend
`set_ui_language`, `I18nContext` with optimistic apply + rollback, Rail and
Settings switchers); Wave 2A workspace localization (all views, library /
recorder `error_code` classifiers, localized stage labels); Wave 2B Settings
localization (all five sections, settings `error_code` classifier, mock
bridge synced). Interface language is strictly separate from content
language: preset file tags, system prompts, and summary/transcript output
language are unchanged. Artifact
`dist/YTTranscript-v1.12.0-Portable-win64.zip` is built by
`scripts/package_portable.py` from the PyInstaller output.

---

## v1.11.0 - 2026-12-14 (`feat/v1.11-meta-summary`)

Multi-Video Meta-Summary in three waves: backend `source_type` library
indexing with isolated `Output/_MetaSummaries/` documents and the
`meta_summarizer` engine (5 modes, preflight outlier/music/duplicate/short
warnings, Direct and 2-Pass Map-Reduce, citation sanitization plus a
deterministic Source Index); bridge API + PDF/viewer frontmatter strip +
batch `created_item_ids`; and the Meta-Summary Studio (Library
multi-select, batch-completion shortcut, Document Studio provenance,
typed EN/ID dictionary). Artifact
`dist/YTTranscript-v1.11.0-Portable-win64.zip` is built by
`scripts/package_portable.py` from the PyInstaller output.

---

## v1.10.0 - 2026-12-13 (`feat/v1.10-ui-ux-overhaul`)

UI/UX overhaul in three waves: Wave 1 collapsible left rail, one-CTA
discipline, WCAG AA tokens and error states (`9f28c3d`); Wave 2 Live Recorder
two-column handoff, safe Library rename/delete and copy cleanup (`e6db74a`);
Wave 3 self-hosted Doppio One/Fog Sans, full Radix Select migration with the
empty-value sentinel fix, above-the-fold Live Recorder layout, the 2,684 ->
305 line SettingsModal split behind an accessible Modal, and the measured
typography scale. Artifact `dist/YTTranscript-v1.10.0-Portable-win64.zip` -
77,630,555 bytes, SHA-256 `1c91e82868087811e98066c439cf84b74af223928fc4b66113cde55cece80346`;
291 entries, `testzip()` clean, `_portaudiowpatch` and both font families
bundled, zero forbidden payload. Clean-room smoke `smoke-v110-final.json`:
exit 0, `version: "1.10.0"`, `ready: true`, `errors: []`, no `error.log`.

---

## v1.9.0 — 2026-12-13 (`feat/phase-c-live-recorder`)

Phase C (issue #7, ADR 0013): a dual-track **Live Meeting Audio Recorder**.
`PyAudioWPatch` (pinned, zero runtime dependencies, `numpy` still excluded)
captures the WASAPI microphone and the default-output loopback twin on a
dedicated COM worker thread, at native channels/rates, with wall-clock silence
padding against idle loopback stalls. Sessions are crash-safe under
`data/recordings/`: 60-second per-track WAV segments, atomic `manifest.json`,
header repair + orphan adoption, pause/resume with hardware release, disk
guards, mic-silence detection, and bounded graceful finalize on window close.
The explicit post-recording pipeline stitches each track (pure-Python WAV
concat/downmix fallback when ffmpeg is absent), transcribes the microphone as
`You` and the loopback as `Remote`/`Remote 1..N` (including keyless local
`whisper_local`), skips silent tracks, merges chronologically into
`Output/_Meetings/<YYYY-MM-DD_Title>/` with the `meeting_mom` preset, and offers
an opt-in delete-after-success. The React **Live Recorder** tab adds the
local-only privacy banner, device pickers, Test Audio, dual level meters
(~7 Hz), crash-recovery banner, post-recording handoff and a persistent
`REC`/`PAUSED` pill in the sidebar header. Artifact
`dist/YTTranscript-v1.9.0-Portable-win64.zip` — 77,384,914 bytes,
SHA-256 `d96b228e8596076be408918fd9ee66e94ed6ef332062fdcccc4a8860faf32305`; `_portaudiowpatch` present in `_internal/`, zero
`numpy` and zero forbidden payload. Merged to `main` as `7d0ad25`;
manual hardware QA (mic/headset/speaker/FxSound matrix) remains a
pre-release checklist item.

---

## v1.8.2 — released 2026-12-12 (main `acbaadf`, tag `v1.8.2`)

Phase B Slice B1 (issue #6): local offline `whisper.cpp` STT per ADR 0012 —
pinned `b5907` sidecar variants (`cpu`/`blas`/`cuda12`/`cuda11`) installed on
demand into `bin/whisper/` with SHA-256 verification, ZipSlip guard and atomic
swap; a 5-model GGML manager (`tiny`…`medium`) in `data/models/whisper/` with
cancelable verified downloads and two-step delete; keyless execution through
the existing segment/checkpoint pipeline (WAV 16 kHz mono via ffmpeg, CUDA
`--no-gpu` retry, explicit no-diarization warning); and a sequential local
setup panel + live readiness in Settings → Transcription & Archive and
Meetings & Media. **Slice B2 (NVIDIA NIM Riva gRPC) is Deferred / Out of
Scope for v1.8.2** (ADR 0012 §7). Artifact
`dist/YTTranscript-v1.8.2-Portable-win64.zip` — 77,200,410 bytes, SHA-256
`d139cc38d5c729524867af7026de3fce01da73ed83705605a7db96f143a25c51`; zero
Whisper payload in the ZIP. Merged to `main` as `acbaadf` and tagged `v1.8.2`.

---

## v1.8.1 — released 2026-12-12 (main `eafdd46`)

Focused AI Provider UX patch, released on `main` as merge `eafdd46` with tag
`v1.8.1` and the curated GitHub Release:
sequential `Settings -> AI Provider` sections 01–04, unified model binding,
auto-save of staged write-only API keys, two-step key clear, three-tier dark
surface elevation within the warm charcoal + burnt-orange identity, and a
GitHub Actions release guard that never overwrites a curated release. Version
is `1.8.1`; artifact `dist/YTTranscript-v1.8.1-Portable-win64.zip` —
77,153,028 bytes, SHA-256
`7f010cdc03623ec873fbe209ace2205f49c1e98e9f5cf86560bbbc64c699a900`.
Issue #8 is closed and Done in Project #3. CI `release.yml` run 48936754195
stopped at the backend test gate on Windows 8.3 temp-path assertions before
the guard steps; the curated release is intact and the test fix is tracked on
`fix/ci-windows-shortpath-tests`.

---

## v1.8.0 — previous release (released 2026-12-12)

Phase A is released on `main` with annotated tag `v1.8.0`. Version constants
are `1.8.0` and the portable ZIP is built and audited. The clean-room frozen
smoke from the extracted ZIP (outside the repo, fresh `data/`) returned exit
`0`, `mode:"real"`, `ready:true`, `version:"1.8.0"`, `presets:7`,
`configKeys:41`, `errors:[]`, portable `data/webview/`, and no `error.log`.
Artifact: `dist/YTTranscript-v1.8.0-Portable-win64.zip` — 77,150,741 bytes,
SHA-256 `676bcf14377690ad758d8da6afb2f97c05da7497d11ecb0b4dc67d1e4fd8df64`.
The Live QA fixes landed in Stage 4: native media-picker cancel/filter +
chunk-cancel/MAX_PATH/archive guards, immediate STT readiness sync and
staged-key save, and the Settings → AI Provider snap-back fix. Manual
regression coverage lives in
[`docs/MANUAL_QA_CHECKLIST.md`](docs/MANUAL_QA_CHECKLIST.md).

---

## Previous release — v1.7.0 (shipped)

Workflow Suite per
[`docs/adr/0010-v17-workflow-suite-updates-export-watchlist.md`](docs/adr/0010-v17-workflow-suite-updates-export-watchlist.md):
in-app update checker (GitHub Releases, never auto-installs; the SHA-256-verified
`yt-dlp.exe` updater is untouched), Obsidian vault export (YAML frontmatter + asset
copy) and Notion export (REST via `requests` only; Integration Token strictly in the
DPAPI vault under `integration:notion`, write-only), and watched channels/playlists
sync (`data/watchlist.json`, metadata-only `--flat-playlist` checks honoring the
configured cookies file, archive+dismissed diffing, downloads reuse the batch
pipeline). Config schema v2 now has 30 keys (safe payload 32). Manual Windows QA
passed before release; 531/531 tests; portable ZIP 77,058,977 bytes (see
`CHANGELOG.md` for the SHA-256). v1.6.0 (multi-provider profiles + DPAPI vault,
ADR 0009) remains the previous release.

---

## Milestone v1.8.0 — Audio & Meeting Engine (Phase A, released 2026-12-12)

**Theme:** meetings and local media become first-class inputs, on top of the
YouTube pipeline. Decision record:
[`docs/adr/0011-v18-audio-stt-meeting-engine.md`](docs/adr/0011-v18-audio-stt-meeting-engine.md);
stage checklist: [`docs/V1_8_IMPLEMENTATION_PLAN.md`](docs/V1_8_IMPLEMENTATION_PLAN.md).
GitHub milestone *v1.8.0 — Audio & Meeting Engine (Phase A)*; issues #2–#5.

- **Stage 1 — ADR 0011 + on-demand ffmpeg sidecar + voice preprocessor: DONE
  (2026-12-12).** The portable ZIP never bundles `ffmpeg.exe`; Settings →
  Engine installs an official static Windows build into `bin/ffmpeg.exe`
  (portable-first resolution, PATH fallback, ZipSlip-guarded atomic install).
  Voice-only mono 16 kHz/32 kbps extraction (~14 MB/hr), `ffmpeg -i` duration
  parsing without `ffprobe.exe`, and 25-min/18-MB chunking with exact offsets.
  `bin/ffmpeg.exe`, `bin/ffprobe.exe`, `data/audio_tmp/` and
  `data/stt_checkpoints/` are gitignored and ZIP-audited. **571/571** tests.
- **Stage 2 — Cloud STT engine + DPAPI STT vault + 429 checkpoint resilience:
  DONE (2026-12-12).** Four pure-REST adapters — Gemini (`gemini-3.8-flash` →
  `gemini-2.5-flash`, inline ≤10 MB, Files API, direct YouTube), Speechmatics
  (`enhanced`, `eu1|us1|au1`), Deepgram (`nova-3`, same-speaker merging),
  AssemblyAI (`universal-2`) — with 8 non-secret STT config keys, write-only
  DPAPI `stt:<provider>` keys + Gemini AI-key reuse, `Retry-After`/5xx backoff,
  3 s inter-chunk throttle, and atomic per-chunk checkpoints with partial
  preservation, resume-skip and completion cleanup. Bridge status/keys/test
  methods + Settings → Transcription STT panel (`?demo=stt`). **613/613** tests.
- **Stage 3 — YouTube no-caption fallback, meeting/local media intake,
  `meeting_mom` preset: DONE (2026-12-12).** No-caption videos fall back to
  Gemini direct URL (public) or audio-only download → voice extract/chunk →
  cloud STT, with the caption path untouched; local meetings/media route to
  `Output/_Meetings/<YYYY-MM-DD_Title>/` and `Output/_LocalMedia/<Title>/`;
  the built-in `meeting_mom` preset writes a MoM with a PIC/Deadline action
  table and an optional participant list (no hallucinated names). Library,
  Document Studio, HTML, PDF, Obsidian and Notion all handle the missing
  `video_id`/`source_url`. New **Meetings & Media** view + native file picker,
  media stepper, `auto_transcribe_no_caption` toggle. **672/672** tests.
- **Stage 4 — Windows QA, packaging audit, v1.8.0 portable release: DONE
  (2026-12-12).** Live QA fixes: native media-picker cancel/filter, STT
  chunk-cancel/MAX_PATH/fallback-archive guards, immediate STT readiness sync
  with staged-key save, and the Settings → AI Provider snap-back fix. The
  permanent [`docs/MANUAL_QA_CHECKLIST.md`](docs/MANUAL_QA_CHECKLIST.md) covers
  core + Audio & Meeting regressions. Version bumped to `1.8.0`;
  **704/704** backend + **8/8** frontend state tests; PyInstaller + portable
  ZIP audit PASS; clean-room frozen smoke PASS. Released on `main` with
  annotated tag `v1.8.0`.

**Deferred to later milestones:** NVIDIA NIM Riva gRPC STT (Slice B2) →
**Deferred** per ADR 0012 §7. Local whisper.cpp shipped as Phase B Slice B1
in **v1.8.2** (issue #6); the Windows WASAPI loopback + mic dual-track live
recorder shipped as **v1.9.0 Phase C** (issue #7, ADR 0013) — hardware QA
remains a manual sign-off item.

---

## Historical baseline — v1.4.0 (shipped)

v1.4.0 completes the **offline editorial diagram suite**. A summary that asks for a diagram keeps
portable standard Mermaid in the `.md`, while the app renders the same fence as deterministic,
pure-Python vector SVG in the Document Studio and in the PDF.

### What shipped

- **18 diagram skills across 6 layout families**, all rendered offline in pure Python:
  - **Flow** — `flowchart`, `architecture`, `swimlane`, `dp_integration`, `process`, `procedure_chart`
  - **Hierarchy & Radial** — `tree`, `concept_map`, `fishbone`, `treemap`
  - **Structural & Cyclic** — `layer_stack`, `flywheel`
  - **Interaction & Lifecycle** — `sequence`, `state_machine`
  - **Relational Schema** — `er_schema`
  - **Quantitative Axis & Matrix** — `xy_chart`, `line_chart`, `quadrant`
- **Two-stage transcript visual planner.** For the `exhaustive` and `study` presets a compact
  planner call chooses 0–4 diagrams by length and content, then only the chosen skills' rules are
  injected into the summary prompt. The `.md` stays portable Mermaid plus a `%% editorial: <skill>`
  comment, so Obsidian and GitHub render it with zero plugins.
- **MuPDF vector-native PDF export.** Editorial diagrams are placed inline in their own section as
  true vector art (0 raster images, selectable text) through a reserved single-cell table slot and
  a `show_pdf_page` overlay pass; the heading and diagram share one atomic row, so a heading can
  never strand above a diagram on the next page. Font subsetting keeps a multi-diagram summary at
  roughly 100–115 KB.
- **Studio/PDF parity.** PDF export infers editorial diagrams exactly like the Studio, so older
  saved `.md` flowcharts upgrade to vector on load and export, falling back to Mermaid only when a
  block cannot be parsed or its type is unsupported (`gantt`, `gitGraph`, `journey`, `pie`,
  `classDiagram`).
- **Dedicated `yt-flowchart-json` preset preserved.** `MAX_NODES = 9`, `MAX_DIAGRAMS = 2`, repair
  and canonicalisation unchanged; the hybrid Obsidian `.md` (Mermaid preview above a collapsed JSON
  source) is untouched.
- **Release artifact.** `dist/YTTranscript-v1.4.0-Portable-win64.zip` — 76,929,795 bytes,
  SHA-256 `4fa7b20e4b8e4036632241c5c8236bb099e8ecc933e3ccbc85b0340a023d8d6c`, verified with a
  clean-room frozen `--smoke 4.5`.

### v1.4.0 architecture

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the module map and data flow, and
[`docs/adr/0008-editorial-diagram-suite-and-vector-pdf.md`](docs/adr/0008-editorial-diagram-suite-and-vector-pdf.md)
for the decision record.

---

## Milestone v1.5.0 (released 2026-12-07)

**Theme:** Editorial HTML Export, Studio Speed & Diagram Polish.

**Goal:** publish a summary as a single, self-contained, offline `.html` reader; remove the
per-diagram bridge round-trip cost in Studio; and pay down the visual debt recorded during v1.4.0.

---

### Phase 1 — Standalone Editorial HTML Exporter (headline feature)

**Scope.** A new exporter turns one summary `.md` into one portable `.html` file with inline CSS,
minimal inline vanilla JS, and inline vector `<svg>` diagrams. No CDN, no `http://`/`https://`
references in the output, ever.

**Files**

| Path | Change |
|---|---|
| `src/html_exporter.py` | **new** — Markdown → HTML, theme tokens, TOC, copy buttons, inline SVGs |
| `src/ui_bridge.py` | **new** `UiBridge.export_markdown_to_html(md_path, theme="light")` |
| `src/config_manager.py` | optional `ai_export_html` setting (default off) in the config schema |
| `src/summarizer.py` / `src/orchestration.py` | optional auto-export alongside the `.md` when the setting is on |
| `frontend/src/lib/types.ts` | `ExportHtmlResult`, new `Bridge` method signature |
| `frontend/src/lib/bridge.ts` | `export_markdown_to_html` client call |
| `frontend/src/lib/mockBridge.ts` | mock result + seeded document coverage |
| `frontend/src/views/DocumentStudio.tsx` | **Export HTML** button, Save dialog, "Open in Browser / Show in Folder" toast |
| `frontend/src/views/SettingsModal.tsx` | "Also export HTML" toggle |
| `tests/test_html_export.py` | **new** — exporter + bridge contract tests |

**Checklist**

- [x] `src/html_exporter.py` exposes `export_markdown_to_html(md_path, theme, destination=None)` returning a result object mirroring `PdfExportResult` (`ok`, `path`, `message`).
- [x] Output is one file with inline `<style>` and inline `<script>` only; zero `http://` or `https://` substrings except the video's own source URL, which is rendered as display text with a `rel="noreferrer noopener"` link.
- [x] Every ```` ```mermaid ```` fence is rendered through `src/diagram_dispatcher.render_mermaid_editorial_svg()`; unsupported types fall back to a styled `<pre>` of the source (never raw Mermaid text in the body).
- [x] Theme support: `:root` light tokens plus `[data-theme="dark"]` overrides, `prefers-color-scheme` default, `localStorage` persistence, and a toggle button. Diagram SVGs are theme-aware (regenerated per theme or paired light/dark slots — **no CSS `filter: invert()`**).
- [x] `@media print`: force the light editorial palette, hide the toggle/TOC/copy chrome, and apply `break-inside: avoid` to headings and diagram `<figure>` wrappers.
- [x] Reader ergonomics: collapsible TOC sidebar built from `##`/`###`, smooth anchor scrolling, metadata header (title, channel, date, source URL, export timestamp, preset), and one-click copy on every code block.
- [x] All writes go through `exporters._fitted_path()` + `config_manager.atomic_write_text()`, stay inside the configured `Output/` root, and never touch the source `.md`.
- [x] Bridge method validates the source path with `library_index.read_document()` and returns the standard `{"ok", "data"}` envelope.

**Exit gate**

> All 18 skills **and** legacy flowcharts render into `.html` with **zero raw Mermaid fallback
> text** in the body and **zero external network URLs** (asserted by scanning the generated file).

---

### Phase 2 — Studio performance & unified export experience

**Scope.** One bridge call per document instead of one per diagram, one consolidated Export menu,
and quick exports from the library rail.

**Files**

| Path | Change |
|---|---|
| `src/ui_bridge.py` | **new** `render_mermaid_editorial_batch(items, theme)` — one call, N diagrams |
| `frontend/src/lib/{types,bridge,mockBridge}.ts` | batch signature + mock |
| `frontend/src/components/MarkdownView.tsx` | collect fences and issue a single batch request |
| `frontend/src/views/DocumentStudio.tsx` | unified **Export** menu: PDF / HTML / Markdown / Bundle |
| `frontend/src/components/Rail.tsx` | per-item quick "Export HTML" / "Export PDF" actions |
| `frontend/src/components/FlowchartCard.tsx` | hover toolbar: **Copy SVG**, **Save .svg**, **View Source** |
| `src/exporters.py` | bundle writer (`.md` + `.html` + `.pdf`) with one validated destination folder |
| `tests/test_diagram_suite_p4.py` | **new** — batch endpoint + bundle parity tests |

**Checklist**

- [x] `render_mermaid_editorial_batch` accepts `[{id, source}]` and returns `{results: [{id, supported, skill, svg, width, height}]}`, preserving input order and never raising on one bad fence.
- [x] `MarkdownView` issues exactly **one** bridge call per rendered document and distributes results to each `FlowchartDiagram`/`FlowchartCard`.
- [x] Export menu writes PDF, HTML, Markdown and Bundle from one place; Bundle writes all three into a chosen folder and reports the folder via the existing result-location event.
- [x] Rail quick actions work without opening Studio and respect the single-job lock.
- [x] `FlowchartCard` hover toolbar copies/saves the **current theme** SVG and opens a read-only source view.
- [x] No regression: the dedicated `yt-flowchart-json` viewer and the Mermaid fallback still work.

**Exit gate**

> A **10-diagram** document resolves in **1 bridge call**, and **Export Bundle** writes consistent
> `.md`, `.html` and `.pdf` outputs (identical diagram counts, one folder, atomic writes).

---

### Phase 3 — Diagram engine craft polish (v1.4.0 visual debt)

**Scope.** Fix the five known visual edge cases recorded at the end of v1.4.0.

**Files**

| Path | Change |
|---|---|
| `src/diagram_family_quant.py` | quadrant leader lines into open margin slots; dark gridline contrast |
| `src/diagram_family_interaction.py` | state-machine outer-gutter back-edges; compact 6+ participant sequences |
| `src/diagram_family_flow.py` | wrapped/stacked fallback for wide grouped `dp_integration` |
| `src/diagram_family_schema.py` | long relationship-verb pills inside the 64px gutter; `+N more` truncation |
| `tests/test_diagram_polish_v15.py` | **new** — regression suite for all five cases |

**Checklist**

- [x] **Quadrant labels** (`src/diagram_family_quant.py`): when direct placement candidates are exhausted, draw a hairline leader to an open margin slot instead of dropping the label; assert every point keeps a visible label.
- [x] **State-machine back-edges** (`src/diagram_family_interaction.py`): route multi-rank return transitions through dedicated outer left/right gutters so no connector crosses an intermediate state card.
- [x] **Dark-mode gridlines** (`src/diagram_family_quant.py`): raise gridline contrast from ~35% to ~50–55% of `hairline`; verify in the Studio dark theme (PDF stays light).
- [x] **Density fallbacks** (`src/diagram_family_interaction.py`, `src/diagram_family_flow.py`): compact/wrapped layouts for 6+ participant sequences and wide grouped pipelines, keeping natural width ≤ 840px.
- [x] **ER polish** (`src/diagram_family_schema.py`): wrap long relationship verbs inside the 64px gutter and make `+N more` deterministic when attributes exceed the 8-row cap.
- [x] Every change keeps the invariants: valid XML, no `<script>`/`<foreignObject>`/`<marker>`/`dominant-baseline`, one accent, 0 raster images through MuPDF.

**Exit gate**

> The expanded visual-regression suite covers **all five** edge cases in **Light and Dark** across
> **Studio, HTML and PDF**.

---

### Phase 4 — Cross-format parity verification & v1.5.0 release

**Scope.** Prove Studio, HTML and PDF agree on the same document, then run the release chain.

**Files**

| Path | Change |
|---|---|
| `tests/test_release_parity.py` | **new** — shared golden corpus across all three renderers |
| `src/ui_bridge.py`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/lib/mockBridge.ts`, `scripts/package_portable.py`, `tests/test_stage_v12_bridge.py`, `tests/test_stage_v12_packaging.py` | version bump `1.4.0` → `1.5.0` |
| `CHANGELOG.md`, `README.md`, `docs/PROGRESS.md`, this file | release records |

**Checklist**

- [x] A shared golden Markdown corpus (all 18 skills + legacy flowchart + plain prose) is rendered through the Studio bridge, `src/html_exporter.py` and `src/pdf_exporter.py`; assert identical diagram counts, **0** raster images in the PDF, and **0** external assets in the HTML.
- [x] `py_compile`, the full unit suite, `npm run typecheck` and `npm run build` pass on the release commit.
- [x] Version bumped to `1.5.0` in every version-bearing file, and `CHANGELOG.md` records the release.
- [x] Mandatory local release chain (below) completes and the SHA-256 is recorded in `CHANGELOG.md`.
- [x] `README.md` "Release status", "Where is v1.5.0?" and the ZIP names are updated; `docs/PROGRESS.md` gets the release row.
- [x] Merge `--no-ff` into `main` (merge `24d6e08`), create the annotated tag `v1.5.0`, and push `main` + tag (the tag-triggered workflow publishes the artifact).

**Exit gate**

> The golden corpus passes on all three renderers, the mandatory release chain is green, and the
> tagged artifact is published with its checksum.

---

## Milestone v1.7.0 (workflow suite, shipped)

**Theme:** App updates, Obsidian/Notion export, watched channels/playlists sync.
Decision record: [`docs/adr/0010-v17-workflow-suite-updates-export-watchlist.md`](docs/adr/0010-v17-workflow-suite-updates-export-watchlist.md);
stage checklist: [`docs/V1_7_IMPLEMENTATION_PLAN.md`](docs/V1_7_IMPLEMENTATION_PLAN.md).
Implemented in three checkpointed stages on `feat/v1.7.0-workflow-suite`
(all stages DONE 2026-12-11; manual Windows QA passed, then released as v1.7.0
via version bump, `--no-ff` merge, annotated tag, and the mandatory release chain):

- **Stage 1 — In-App Update Checker (Feature #5): DONE (2026-12-11).** GitHub
  Releases (`releases/latest`) check with a `(5, 10)` timeout, structured
  `up_to_date | update_available | error` result, GitHub-repo release-URL
  allowlist, startup-check + dismissed-version config, Settings → Engine
  App Updates card and a dismissible update pill. Never auto-installs;
  the existing SHA-256-verified `yt-dlp.exe` updater is untouched.
- **Stage 2 — Obsidian Vault & Notion Export (Feature #4): DONE (2026-12-11).**
  Local Markdown + YAML frontmatter + asset copy for Obsidian; Notion REST
  via `requests` (markdown → blocks, 2000-char/100-block limits) with the
  Integration Token strictly in the DPAPI vault (`integration:notion`,
  write-only, 4-char hint, never in `config.json`); Settings → Exports +
  Studio one-click actions; warn-only auto-export. **502/502** tests.
- **Stage 3 — Watched Channels & Playlists Sync (Feature #2): DONE (2026-12-11).**
  Metadata-only `--flat-playlist` listing via `yt-dlp.exe` (configured cookies
  honored for private/unlisted sources), persisted in `data/watchlist.json`
  (gitignored, ZIP-excluded), diffed against `data/archive.txt` + dismissed
  IDs, sequential under the `sync` job lock with a 429 halt; Watchlist view +
  Rail unseen-count badge; selection capped at `max_batch_size` per batch
  with unselected videos left listed; downloads reuse the existing batch
  pipeline unchanged. **531/531** tests.

---

## Planned next — User Guide & Visual Walkthrough (`docs/USER_GUIDE.md` + Screenshots)

**Goal.** Give a first-time user one task-oriented guide that matches the released
v1.13.0 UI, with deterministic screenshots generated from the offline mock bridge —
never from real API keys, DPAPI state, or personal `Output/` folders.

**Deliverables**

| Path | Purpose |
|---|---|
| `docs/USER_GUIDE.md` | English guide (the repo's documentation language), linked from `README.md`; optional short "Ringkasan Cepat (ID)" appendix |
| `docs/screenshots/*.png` | Numbered, consistently sized captures (dark + light, EN + ID) |
| `docs/screenshots/manifest.json` | Capture metadata: app commit, viewport/DPR, URL parameters, theme, language, fixture version |
| `scripts/capture_user_guide_screens.mjs` | Dev-only, zero-runtime-dependency capture driver (Node 24 + headless Edge/Chrome); never part of the release ZIP |

**Chapter outline**

1. Install & first launch (portable folder, WebView2, SmartScreen, `data/` + `Output/`)
2. AI provider setup & the DPAPI vault (profiles, Fetch Models, write-only keys)
3. Cloud STT setup (Gemini, Speechmatics, Deepgram, AssemblyAI)
4. Local Whisper (CPU/OpenBLAS/CUDA runtime, model download, readiness checklist, offline)
5. Single & batch YouTube transcription (limits, cooldown, archive, captions vs no-caption)
6. Channel & playlist Watchlist (scan, select, dismiss, badge)
7. Live Meeting Recorder (dual track, mic/system audio, test, pause/resume, recovery)
8. Meetings & local media import (ffmpeg, MoM preset, participants)
9. Manual Summarize & custom presets (map-reduce, overwrite, language policy)
10. Document Studio (viewer, re-summarize, rename/delete, token usage pill)
11. Multi-document Meta-Summary (selection from both rails, preflight, 5 modes, citations)
12. Exports (PDF, HTML Reader, Obsidian, Notion, bundles)
13. Dual-language UI (EN ↔ ID) and theme (Mauve Dark + Tomato / Light)
14. Troubleshooting & FAQ (error codes, locked vault on another PC, ffmpeg/whisper/model fixes, logs)

**Screenshot set (minimum):** first launch dark; New Batch empty + running job; Settings →
AI Provider; Settings → Transcription (cloud keys); Settings → Transcription (local Whisper
ready); Live Recorder idle + recording; Watchlist; Manual Summarize; Document Studio with
token pill and a diagram; Meta-Summary modal with preflight; Meta-Summary finished document;
Library collapsed rail; light-theme Studio; ID-language Rail + one workspace; Settings →
Engine & Appearance. Every screenshot has a 1-line caption in the guide.

**Deterministic capture strategy**

- **Source:** `npm run build` then `npm run preview` (or `npm run dev`); with no PyWebView,
  `src/lib/mockBridge.ts` serves seven fixed library fixtures (including summaries with
  provider-reported usage), all 7 presets, the full config schema, and simulated jobs. No
  Python bridge, no network, no keys.
- **State via URL:** existing audit parameters `?view=`, `?theme=`, `?settings=`, `?demo=`,
  `?logs=1`. Add two small dev-only parameters in the next session — `?lang=id` (UI language)
  and `?demo=meta` (Meta-Summary selection modal) — with `i18n` / navigation tests; no
  production behavior change. Mirror `token_usage` in the mock download `done` frame (as the
  summary/meta jobs already do) so the completion-banner pill is capturable from `?demo=summary`.
- **Driver:** launch Edge 159 or Chrome 158 headless with an isolated temporary
  `--user-data-dir`; drive CDP through Node 24's built-in `WebSocket` (no new packages).
  Playwright is optional and only a devDependency if a later review prefers it.
- **Determinism:** fixed viewport **1440×900** at DPR 2, `prefers-reduced-motion`,
  animations/transitions/caret disabled, `document.fonts.ready` + diagram batch awaited,
  fixed scroll position, fixed mock fixture version, no hover state unless specified.
- **Privacy:** mock data only; never load `data/config.json`, `data/secrets.dat`, the WebView2
  profile, or any user `Output/`; no usernames, real paths, API-key hints, or recording names
  in the frame.
- **Post-processing:** verify dimensions and non-blank pixel variance, then optimize with
  Pillow (LANCZOS to ~1600 px wide, target ≤300 KB per image); keep originals out of Git.
- **Repeatability:** capture date/commit recorded in `manifest.json`; regenerate the whole set
  with one command after a UI change.

**Acceptance criteria**

- Every chapter has at least one screenshot and an exact UI path (Rail → view → control).
- Captures are reproducible byte-for-byte for a given commit and fixture (modulo PNG encoder).
- No secret, personal path, DPAPI status, or real output appears in any image or manifest.
- The guide is linked from `README.md`; `npm run typecheck`, `npm test`, and the backend suite
  stay green; the release ZIP is unchanged (docs and dev scripts only).
- The screenshot driver is excluded from packaging and never runs at app runtime.

---

## Deferred backlog

Carried forward from the pre-v1.4 plan (`docs/ROADMAP.md` history). **Not scheduled** — pick one
only after the current release ships, and write an ADR before implementation.

- **No-caption audio transcription.** When YouTube has no manual/original automatic captions,
  the app downloads audio and transcribes through a cloud STT provider (Gemini direct URL for
  public videos, then audio + chunked STT). *(Shipped in v1.8.0 Phase A Stage 3 - ADR 0011.
  Local whisper.cpp moves to Phase B / issue #6.)*
- **Local media drag-and-drop.** `.mp3`, `.mp4`, `.m4a`, `.wav` through the same
  transcription → summary → PDF pipeline. *(Scheduled for v1.8.0 per ADR 0011; the on-demand
  ffmpeg sidecar and voice preprocessor landed in Stage 1.)*
- **Multi-video meta-summary.** Select 2–10 library items or a playlist and synthesise one
  comparison or master guide with per-source citations under `Output/<Channel or Meta>/Summary/`.
  *(Shipped in **v1.11.0** — documents land in the isolated `Output/_MetaSummaries/` with
  outlier triage, preflight warnings, and a deterministic Source Index.)*
- **Obsidian / Notion export.** Vault-ready folder with frontmatter and backlinks; Notion pages via
  a user-supplied integration token stored only in portable config. Preview before writing.
  *(Shipped in v1.7.0 Stage 2 — see ADR 0010; token goes to the DPAPI vault, not config.)*
- **Watched channels / playlists sync.** Persist sources and a `data/sync_state.json` marker; fetch
  only uploads newer than the last run, still capped at 10 videos per run with the shared lock.
  *(Shipped in v1.7.0 Stage 3 — ADR 0010 uses `data/watchlist.json`, gitignored and ZIP-excluded.)*
- **In-app update checker + preset packs.** GitHub Releases check with release notes (never
  auto-install), and JSON preset-pack export/import with schema version and merge strategies.
  *(Update checker shipped in v1.7.0 Stage 1; preset packs JSON export/import shipped in **v1.14.0**.)*
- **NVIDIA NIM Riva gRPC STT (Phase B Slice B2).** *(Remains **Deferred** per ADR 0012 §7.)*
- **Dual-Language UI (EN/ID).** The v1.11.0 Meta-Summary surface ships with a typed EN/ID
  dictionary; a full interface language toggle ships in **v1.12.0** — persistent
  `ui_language` config with instant Rail/Settings switchers and full workspace +
  Settings + Meta-Summary localization, kept strictly separate from content language.

---

## Mandatory release chain (every release)

A release is only finished when **all** of these run locally, in order, on the release commit:

1. `cd frontend; npm run build` — `frontend/dist` must match the release version.
2. `py -3.12 -m PyInstaller --noconfirm --clean YTTranscript.spec`.
3. `py -3.12 scripts/package_portable.py` — writes `dist/YTTranscript-v<version>-Portable-win64.zip`; it also rebuilds the bilingual User Guide and bundles `UserGuide/` (EN/ID HTML + PDF) into the portable folder with an audit gate.
4. Clean-room frozen smoke: extract the ZIP outside the repo and run
   `YTTranscript.exe --smoke 4.5 --smoke-out smoke.json`; require exit `0`, `mode:"real"`,
   `ready:true`, the release `version`, `errors:[]`, a portable `data/webview/`, and no `error.log`;
   delete `smoke.json` afterwards.
5. Record the artifact filename, byte size and `Get-FileHash -Algorithm SHA256` value in
   `CHANGELOG.md`, and confirm the prior ZIPs were left untouched.
6. Commit and push `main`; move the release tag **only** if `YTTranscript.spec` had to change.

`.github/workflows/update-guide.yml` refreshes the 17 UI screenshots on a Windows runner (headless Edge), rebuilds the HTML/PDF preview, and can commit the refreshed screenshots to `main` when dispatched with `commit_changes=true`.

---

## How to start a milestone

1. **Branch from `main`:** `git checkout main` → `git checkout -b feat/<milestone>`. Never reuse a released branch and never move a tag.
2. **Record the baseline:** run the unit suite and the frontend checks; note the count in `docs/PROGRESS.md`.
3. **Write the plan:** add the stage breakdown and a "Resume here" line to `docs/PROGRESS.md` before coding.
4. **Strict TDD:** write the failing test first (red), implement the minimum (green), then refactor. One stage per commit; verify `py_compile`, imports, backend tests, and `tsc --noEmit` + `vite build`.
5. **Keep the invariants:** offline frontend (no CDN), portable storage under `app_root()`, bundled assets from `sys._MEIPASS`, secret scrubbing, the single-job lock, sequential 10-capped anti-429 fetching, native-language captions, and the editorial SVG invariants (no `<script>`, `<foreignObject>`, `<marker>` or `dominant-baseline`; one accent; 0 raster images through MuPDF).
6. **Package and smoke:** see the mandatory release chain above.
7. **Close:** update `CHANGELOG.md`, `README.md`, `docs/PROGRESS.md` and this roadmap; merge `--no-ff`, re-run the suite on `main`, then tag.
