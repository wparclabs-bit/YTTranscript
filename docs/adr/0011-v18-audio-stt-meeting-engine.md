# v1.8 audio & meeting engine: on-demand ffmpeg, cloud STT and meeting intake

Status: accepted — Phase A staged implementation on
`feat/v1.8.0-audio-meeting-suite` (Stage 1 implemented in this cycle; Stages 2–4
planned, no version bump or tag yet).

## Context

v1.7.0 shipped the workflow suite (ADR 0010). The deferred backlog carried an
"Audio & Meeting Engine" direction that changes the product from a
YouTube-transcript tool into a super-app intake pipeline: YouTube, meetings and
local media all become transcripts, with speaker labels and a meeting-focused
summary preset.

Two constraints shaped the design:

1. The shipped portable ZIP must stay small (~77 MB) and dependency-free at
   runtime. Bundling `ffmpeg.exe` (~80–150 MB) would triple the download and
   contradict the zero-heavy-dependency packaging guard.
2. Every additional Python dependency increases the PyInstaller surface and the
   portable-runtime risk. Phase A must stay pure REST over the existing
   `requests` dependency.

A CLI benchmark of candidate STT providers was run before this ADR. The
results below are the finalized Phase A lineup and the rejected candidates.

## Decision

### 1. Relax the "No ffmpeg" rule into on-demand portable sidecars

The old invariant **"no `ffmpeg.exe` at runtime"** is replaced by:

- **The core portable ZIP never contains `bin/ffmpeg.exe` or
  `bin/ffprobe.exe`.** `scripts/package_portable.py` explicitly excludes and
  audits both, so the release stays ~77 MB.
- **Users install `ffmpeg.exe` on demand** from Settings → Engine, exactly like
  the external, swappable `yt-dlp.exe` (ADR 0002). The installer downloads an
  official lightweight Windows essentials build (gyan.dev static release;
  BtbN is an acceptable equivalent), verifies the archive, extracts **only
  `ffmpeg.exe`** into `bin/ffmpeg.exe` through a temp file + `os.replace`, and
  deletes the temporary ZIP.
- **`bin/ffmpeg.exe` is gitignored** (as is `bin/ffprobe.exe`, `data/audio_tmp/`
  and `data/stt_checkpoints/`). It is user state, not source.
- **No `ffprobe.exe` dependency.** Duration is parsed from the `Duration:`
  line that `ffmpeg -i` writes to stderr. One binary, one installer.
- **Resolution order:** portable `bin/ffmpeg.exe` first, then an optional system
  `PATH` fallback. Status reports `source` ∈
  `bundled_sidecar | system_path | missing` plus the parsed version.
- **Archive safety is non-negotiable:** reject absolute paths, `..` traversal,
  drive-letter paths, NUL bytes and symlink entries (ZipSlip guard); accept only
  the expected `.../bin/ffmpeg.exe` member; require the PE (`MZ`) signature;
  cap the archive size; run `ZipFile.testzip()` before extraction.
- **Voice-only preprocessing:** any local audio/video (`.mp4`, `.mkv`, `.webm`,
  `.mov`, `.m4a`, `.mp3`, `.wav`, `.ogg`, `.opus`, `.flac`) is converted to a
  mono 16 kHz MP3 at 32 kbps (`-vn -ac 1 -ar 16000 -b:a 32k`). This is roughly
  14 MB per hour, so a 2-hour meeting stays small enough for cloud upload.
- **Long-file chunking:** voice audio over 25 minutes (or over 18 MB) is split
  with `ffmpeg -f segment` into ordered chunks, with exact cumulative offsets
  measured from the produced chunks. The offsets are the stitching contract for
  Stage 2 timestamps.

### 2. Phase A cloud STT lineup (pure REST, zero new Python dependencies)

| Provider | Model / mode | Why it is in Phase A |
|---|---|---|
| **Google Gemini** | `gemini-3.8-flash`, fallback `gemini-2.5-flash` | Best Indo-English accuracy and diarization. Inline audio up to 10 MB, Files API above 10 MB. A public no-caption YouTube video can be sent directly as `fileData.fileUri` (no audio download) — the Stage 3 fallback path. |
| **Speechmatics** | Batch v2, `enhanced`, `diarization: speaker`, configurable region (default `eu1`) | Best all-rounder: fast and accurate diarization. |
| **Deepgram** | `nova-3`, `diarize=true&smart_format=true&utterances=true` | Fastest and highest free quota; requires post-processing to merge consecutive same-speaker utterances into readable turns. |
| **AssemblyAI** | `universal-2`, `speaker_labels=true` | Long-file async backup (submit → poll → fetch). |

All four are plain HTTPS/JSON. No SDK, no gRPC, no new Python package.

**Rejected Phase A candidates (CLI benchmark):**

- **Mistral** — HTTP `402`; a billing method is required, so it cannot be a
  default free-tier option.
- **Cloudflare Whisper** — hallucination loop on music/silence intros.
- **Gladia** — `SSLEOFError` during upload in the benchmark environment.
- **ElevenLabs** — monthly quota too small for meeting-length audio.
- **NVIDIA NIM Whisper / Nemotron** — Riva gRPC and/or download-only models;
  incompatible with the Phase A pure-REST constraint → **deferred to Phase B**
  (issue #6).
- **Local whisper.cpp** — model/binary weight and GPU detection → **Phase B**.

The provider is a user choice, not an automatic "best" ranking: accuracy on
Indo-English, latency, quota and region all matter differently per user.

### 3. Separate STT settings and write-only DPAPI keys

- STT configuration is **decoupled from AI Summarizer provider profiles**.
  Users can summarize with one provider and transcribe with another, and can
  switch either independently.
- STT API keys live **only** in the DPAPI vault (`src/secret_vault.py`,
  ADR 0009), under reserved entry ids such as `stt:gemini`,
  `stt:speechmatics`, `stt:deepgram`, `stt:assemblyai`.
- The UI is **write-only**: it shows `configured | missing | locked_other_pc`
  plus the 4-character hint. A stored key is never returned, displayed, logged,
  written to `config.json`, or included in an event payload.
- Moving the portable folder to another PC keeps the non-secret settings and
  flags every key `locked_other_pc` for re-entry, exactly like AI keys.
- `config.json` stores only non-secret choices (provider id, model, region,
  language, diarization on/off, chunk limits).
- The existing scrubber cache (`secret_vault.list_active_secrets`) is extended
  to STT keys so every log/error path is automatically redacted.

### 4. Long-meeting resilience

- **Always preprocess** through the voice-only extractor. Never upload video or
  full-quality audio.
- **Chunk before upload** using the Stage 1 splitter. Default 25 minutes and
  18 MB, whichever binds first.
- **Auto-throttle:** sequential provider calls, a minimum interval between
  requests, and a per-provider concurrency of one.
- **Exponential backoff on HTTP 429** (and 5xx): bounded retries with jitter;
  pause the queue and notify instead of tight-looping. This mirrors the
  anti-429 policy for YouTube (ADR 0003), applied to STT endpoints.
- **Persist per-chunk checkpoints** under `data/stt_checkpoints/` (gitignored,
  portable, ZIP-excluded). Each checkpoint records provider, model, chunk hash,
  chunk offset and the finished transcript segment. A retry resumes from the
  first unfinished chunk; completed chunks are never re-billed or re-sent.
- **Timestamp stitching:** chunk-local timestamps are shifted by the chunk's
  `start_sec` from Stage 1, then speaker turns are merged across boundaries.
- **Failure is soft:** a partially transcribed meeting still produces a
  transcript with an explicit warning, and the temporary audio workspace is
  cleaned up unless the user opted to keep it.

### 5. Super App output convention

- **The repository and binary stay `YTTranscript`.** "Super App" is a product
  direction, not a rename; the frozen file names, updater URL and release tags
  remain valid.
- **Meeting outputs:**
  `Output/_Meetings/<YYYY-MM-DD_Title>/` containing transcript, summary,
  PDF/HTML and assets.
- **General local media:**
  `Output/_LocalMedia/<Title>/` using the same document layout.
- Both roots are automatically visible to Document Studio, the HTML/PDF
  exporters, Obsidian and Notion because they live under the configured
  `Output/` root and reuse the existing frontmatter/path builders.
- **Built-in `meeting_mom` preset** (a "moment of meeting" / minutes):
  Executive Summary, Key Takeaways, Decisions, Action Items with PIC and
  Deadline, Open Questions. An optional Participant List is injected as
  context; the output-language policy (ADR 0006) still applies.
- YouTube videos with captions keep the existing caption path unchanged.
  Only no-caption videos fall back to audio download + STT.

## Consequences

- The portable ZIP stays ~77 MB and offline-first. Two explicit, user-initiated
  network features are added: sidecar download and cloud STT upload.
- `ffmpeg.exe` becomes optional portable user state, so first-run audio features
  show a clear "Not Installed" state and a one-click installer instead of a
  hidden failure.
- The package audit gains hard assertions against `bin/ffmpeg.exe`,
  `bin/ffprobe.exe`, `stt_checkpoints` and `audio_tmp`; a future refactor cannot
  silently bloat the ZIP.
- The frontend remains 100 % offline (no CDN assets); audio processing and
  uploads happen in the Python backend.
- Phase A introduces cloud egress of meeting audio. The UI must state this
  explicitly, default to the user's chosen provider, and never upload anything
  without a user action.
- Phase B (local whisper.cpp + NVIDIA NIM Riva gRPC) and Phase C (WASAPI
  loopback live recorder) are separate milestones with their own ADRs if their
  dependency/profile assumptions change.

## Alternatives considered

- **Bundle ffmpeg in the ZIP** — rejected: triples the download and breaks the
  ~77 MB release budget.
- **Ship `ffprobe.exe` too** — rejected: duration parsing from `ffmpeg -i`
  stderr covers every supported container, and one binary is simpler to
  install/audit.
- **Use a Python audio library** (e.g. `pydub`/`av`) — rejected: it still needs
  ffmpeg underneath and adds a dependency.
- **Use provider SDKs** — rejected: new dependencies, larger PyInstaller
  surface, and no benefit over raw REST for four simple endpoints.
- **Auto-select a "best" STT provider by language** — rejected for Phase A:
  benchmark results are workload-specific; the user chooses, with sensible
  defaults and clear descriptions.
- **Upload full-quality audio** — rejected: bandwidth, cost and latency; voice
  mono 16 kHz is sufficient for STT and diarization.

## References

- ADR 0002 — external, swappable yt-dlp binary (the sidecar pattern).
- ADR 0003 — anti-429 queue policy (reused for STT backoff).
- ADR 0006 — output-language policy (applies to `meeting_mom`).
- ADR 0009 — DPAPI vault and write-only keys (reused for STT keys).
- ADR 0010 — v1.7 workflow suite (the immediately preceding milestone).
- [`../V1_8_IMPLEMENTATION_PLAN.md`](../V1_8_IMPLEMENTATION_PLAN.md) — stages,
  file lists and acceptance criteria.
- GitHub issues #2–#7 (Stage 1–4, Phase B, Phase C).
