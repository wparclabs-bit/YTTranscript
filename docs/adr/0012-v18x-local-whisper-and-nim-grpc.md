# v1.8.x Phase B: local whisper.cpp sidecar, GGML model manager, and NVIDIA NIM gRPC

Status: accepted — Slice B1 shipped in v1.8.2 (release candidate on
`feat/phase-b1-local-whisper`, based on `main` `942dd42`). **Slice B2
(NVIDIA NIM Riva gRPC) is Deferred / Out of Scope for Phase B (`v1.8.2`)** —
see §7. No Phase B tag yet.

## Context

ADR 0011 shipped Phase A cloud STT (four pure-REST providers) and explicitly
deferred two candidates to Phase B (issue #6):

- **Local whisper.cpp** — binary/model weight and GPU detection.
- **NVIDIA NIM (Riva gRPC)** — incompatible with the Phase A pure-REST rule.

Phase B removes the pure-REST constraint for these two slices only, in a fixed
order, without weakening any ADR 0011 invariant: the portable ZIP stays
~77 MB, sidecars/models are on-demand user state, keys stay write-only in the
DPAPI vault, and the single-job lock still serializes every network/subprocess
job.

### Recon evidence (verified 2026-12-12, downloads in `%TEMP%` only, deleted after)

- **Upstream moved:** `ggerganov/whisper.cpp` now resolves to
  `ggml-org/whisper.cpp`. All pinned URLs use `ggml-org`.
- **Release `b5907`** (published 2026-11-20) Windows x64 assets are
  `whisper-bin-x64.zip` (CPU), `whisper-blas-bin-x64.zip` (BLAS),
  `whisper-bin-win-cuda-12.4.0-x64.zip`, and
  `whisper-bin-win-cuda-11.8.0-x64.zip`. There is no asset literally named
  "cuda12". GitHub's asset `digest` field (SHA-256) matches the locally
  computed hash of both small ZIPs downloaded for recon.
- **Both ZIPs are flat:** every entry sits under one `Release/` prefix.
  `whisper-cli.exe` (500,736 bytes) is the canonical CLI; `main.exe` is a
  28,160-byte deprecated shim that prints *"The binary 'main.exe' is
  deprecated. Please use 'whisper-cli.exe' instead."* — never invoke it.
  `--version` reports `whisper.cpp version: 1.9.6`.
- **CPU ZIP DLLs (15):** `ggml.dll`, `ggml-base.dll`, `ggml-cpu-alderlake.dll`,
  `ggml-cpu-cannonlake.dll`, `ggml-cpu-cascadelake.dll`, `ggml-cpu-haswell.dll`,
  `ggml-cpu-icelake.dll`, `ggml-cpu-sandybridge.dll`, `ggml-cpu-skylakex.dll`,
  `ggml-cpu-sse42.dll`, `ggml-cpu-x64.dll`, `llama.dll`, `parakeet.dll`,
  `SDL2.dll`, `whisper.dll`. Extracted `Release/` totals 23,943,680 bytes.
- **BLAS ZIP** adds `ggml-blas.dll` + `libopenblas.dll` (17 DLLs total);
  extracted total 75,125,126 bytes. The ZIP also carries unrelated experiment
  exes (`test-*`, `parakeet-*`, `stream`, `command`, `wchess`).
- **`whisper-cli.exe --help` (both variants, exit 0):** supported audio
  `flac, mp3, ogg, wav`; `-oj`/`--output-json`, `-ojf`/`--output-json-full`,
  `-of`/`--output-file`, `-l`/`--language` (default `en`, `auto` detects),
  `-t`/`--threads` (default `4`), `-ng`/`--no-gpu`, `-m`/`--model`,
  `-f`/`--file`, `-nt`, `-np`. `-di` is *stereo* diarization only and `-tdrz`
  requires a tdrz model — whisper.cpp has no cloud-style speaker diarization.
- **HF catalog (`ggerganov/whisper.cpp/tree/main`, recursive):** the official
  SHA-256 of each LFS file is **`lfs.oid`** (64 hex). The top-level `oid`
  (40 hex) is the git blob id and is **not** the file hash — implementers must
  use `lfs.oid`. Sizes and hashes for the five locked models are in §3.
- **Existing contracts (verified in source):** `TranscriptSegment`
  `{start_sec, end_sec, speaker, text}`; `ChunkTranscript {segments, model,
  warnings}`; checkpoints `data/stt_checkpoints/<fingerprint>.json`
  (version 1, atomic write, deleted on completion) written by
  `stt_engine.transcribe_chunks` with per-chunk
  `{start_sec, duration_sec, segments}` entries; `audio_engine` chunks are
  mono 16 kHz MP3 voice files; `UiBridge.install_ffmpeg` acquires the shared
  `JobController`, emits `job_state` via `_stage(...)` plus `log` events from
  a thread, and releases in `finally`; `STT_PROVIDERS` (config_manager) is
  `("gemini", "speechmatics", "deepgram", "assemblyai")` with vault keys
  `stt:<provider>` and readiness derived from `resolve_stt_key`.

## Decision

### 1. Two-slice delivery, in this order

| Slice | Provider id | Transport | New Python deps |
|---|---|---|---|
| **B1** | `whisper_local` | local `whisper-cli.exe` subprocess | **0** |
| **B2** | `nvidia_nim` | NVIDIA Riva gRPC → `grpc.nvcf.nvidia.com:443` | **Deferred / Out of Scope for v1.8.2** (§7) |

B1 ships alone. B2 starts only after B1 passes its gates (§6). Neither slice
changes the four Phase A providers, their vault entries, or their defaults.

### 2. B1 sidecar: `bin/whisper/` (pinned `b5907`, user state, never packaged)

- **Variants** (single active variant installed at a time):

  | Variant | Asset | Bytes | SHA-256 (GitHub `digest`, locally re-verified for cpu/blas) |
  |---|---|---|---|
  | `cpu` | `whisper-bin-x64.zip` | 9,168,428 | `ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b` |
  | `blas` | `whisper-blas-bin-x64.zip` | 21,955,392 | `98a4691eb23a3a2afe91b0773bea5b2b4bcd5e7432a49e588724e84268711f11` |
  | `cuda12` | `whisper-bin-win-cuda-12.4.0-x64.zip` | 735,571,214 | `34f872ce724ca1ff0a4afca481853e5ee74250f8cb22153e499f953562846039` |
  | `cuda11` | `whisper-bin-win-cuda-11.8.0-x64.zip` | 766,166,703 | `0ac127220f4f2f97b93a183327a67d177cdbd8c755f0d5c91b56fda7196eff77` |

  Download URL pattern:
  `https://github.com/ggml-org/whisper.cpp/releases/download/b5907/<asset>`.
  CUDA listings were verified by HTTP `Range` central-directory inspection
  (tail read only, no full download): `cuda12` has 48 entries / 22 DLLs
  (`ggml-cuda.dll` plus `cublas64_12.dll`, `cublasLt64_12.dll`,
  `cudart64_12.dll`, `nvblas64_12.dll`, `nvrtc64_120_0.dll`,
  `nvrtc-builtins64_124.dll`); `cuda11` has 50 entries / 24 DLLs (CUDA 11.8
  runtime set incl. `cudart64_110.dll`, `cuinj64_118.dll`). Both use the same
  flat `Release/whisper-cli.exe` + `*.dll` layout as CPU/BLAS, so all four
  variants share one installer.
- **Install layout:** `bin/whisper/whisper-cli.exe` with all DLLs alongside it
  (Windows DLL search finds siblings), plus `bin/whisper/.installed.json`
  manifest `{variant, tag, asset, sha256, bytes, installed_at}`. Extraction
  is an allowlist — only `whisper-cli.exe` and `*.dll` members are installed;
  the deprecated `main.exe` shim and the experiment/test/parakeet exes are
  ignored. (This supersedes the earlier "verbatim payload" idea: the DLL set
  of all four variants is now recon-verified, so the allowlist is complete.)
- **Safety (mirrors `audio_engine.install_ffmpeg_sidecar`, ADR 0011 §1):**
  stream to a staging dir under `bin/`, enforce a per-variant size cap,
  verify the pinned SHA-256 *before* extraction, `testzip()`, ZipSlip guard
  (reject absolute/`..`/drive-letter/NUL/symlink), require the `MZ` signature
  on `whisper-cli.exe`, then swap folders (rename old aside, rename staging
  in, delete old). A failed or cancelled install never replaces a working
  binary. `bin/whisper/` is gitignored user state.
- **No silent downloads.** Nothing (binary or model) downloads without an
  explicit button click. The ~700 MB CUDA variants show their size on the
  button/card before the user commits.
- **Hardware detection is advisory only:** `nvidia-smi --query-gpu=name,memory.total --format=csv,noheader`
  with a hard timeout < 2 s, run off the UI thread, result cached in the
  status payload. It *suggests* a variant; it never blocks a CPU install,
  never auto-downloads, and a missing/failing `nvidia-smi` is a normal state.
- **Runtime fallback:** a CUDA variant that fails to launch with a DLL/GPU
  load error is retried once per job with `-ng`/`--no-gpu` and a warning;
  CPU/BLAS variants always pass `-ng` is omitted (they have no GPU path) —
  `-ng` is only meaningful for CUDA builds.

### 3. B1 model manager: `data/models/whisper/` (official catalog only)

| Model file | Bytes | MiB | SHA-256 (`lfs.oid`, HF `ggerganov/whisper.cpp`) |
|---|---|---|---|
| `ggml-tiny.bin` | 77,691,713 | 74.1 | `be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21` |
| `ggml-base.bin` | 147,951,465 | 141.1 | `60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe` |
| `ggml-small.bin` | 487,601,967 | 465.0 | `1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b` |
| `ggml-large-v3-turbo-q5_0.bin` | 574,041,195 | 547.4 | `394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2` |
| `ggml-medium.bin` | 1,533,763,059 | 1,462.7 | `6c14d5adee5f86394037b4e4e8b59f1673b6cee10e3cf0b11bbdbee79c156208` |

Download URL pattern:
`https://huggingface.co/ggerganov/whisper.cpp/resolve/main/<file>`.
All five are multilingual `.bin` models (no `.en`-only models in B1).

- **Download:** stream to `<file>.part` under `data/models/whisper/`,
  verify size **and** SHA-256 against this table, then atomic `os.replace`
  to the final name. A mismatch deletes the `.part` and reports an error;
  a half-downloaded model is never presented as installed.
- **Cancelable:** the download loop checks the job cancel event; cancel
  deletes `.part` and leaves any previously installed model untouched.
- **Delete:** removing a model is a plain file delete from the Settings card;
  deleting the *selected* model falls the selection back to `ggml-base.bin`
  in non-secret config (the transitional default, even if not yet downloaded
  — readiness then correctly shows "model missing").
- **Allowlist:** `stt_model` for `whisper_local` must be one of these five
  filenames. Anything else (including path separators) is rejected at config
  normalization and at the bridge — users cannot point the app at arbitrary
  `.bin` paths in B1. **Provider-switch isolation:** switching *to*
  `whisper_local` with a leftover cloud model value falls back to the local
  default `ggml-small.bin`; switching *away* from local resets a `ggml-*.bin`
  value to `""` (the cloud provider default) so neither side inherits the
  other's model namespace.
- `data/models/` is gitignored user state and never packaged (§6).

### 4. B1 pipeline integration: new `src/whisper_local.py`, `stt_engine` stays lean

- **New module** `src/whisper_local.py` owns: sidecar status/install, model
  catalog/download/delete, hardware probe, per-chunk conversion + subprocess
  run + JSON parsing. `src/stt_engine.py` gains only a dispatch branch and
  the keyless-provider handling below — no whisper logic leaks into the cloud
  adapters.
- **Per chunk:** `ffmpeg.exe` converts the chunk to WAV 16 kHz mono
  `pcm_s16le` (the binary also accepts mp3/flac/ogg, but WAV is the locked
  wire format: deterministic rate, exact offsets, no decoder variance).
  ffmpeg is therefore a B1 prerequisite with the same actionable
  "install the audio engine" error as the meeting pipeline. Then:
  `whisper-cli.exe -m <model> -f <chunk.wav> -oj -of <tmp-prefix> -l <lang> -t <threads>`
  with `creationflags=CREATE_NO_WINDOW`, UTF-8 pipes, fully off the UI thread.
  The `-of` output prefix lives in an isolated per-chunk temp directory that
  is deleted after parsing.
- **Language mapping** (config `stt_language` → CLI): `id` → `-l id`,
  `en` → `-l en`, `id_en`/`auto` → `-l auto`. **Threads:**
  `-t max(1, min(4, os.cpu_count() or 4))`.
- **Parsing:** read the `-oj` JSON (`<tmp-prefix>.json`) the command just
  wrote and map each `transcription[]` entry to a `TranscriptSegment` —
  `offsets.from`/`offsets.to` milliseconds → seconds is the primary contract
  (B1 locks the parser to these two fields, covered by a fixture test), with
  the `HH:MM:SS.mmm` timestamp strings only as a defensive fallback.
  `speaker` is always `""`: B1 has **no speaker diarization** (verified `-di`
  limitation above). When `diarize=True` is requested, the chunk result
  carries an explicit warning (*"Local transcription does not support
  speaker diarization; speaker labels omitted."*) and UI copy must not
  promise labels for this provider.
- **Checkpoint reuse, unchanged schema:** segments flow through the existing
  `transcribe_chunks` loop into `data/stt_checkpoints/` (version 1, atomic,
  resume-skipping, deleted on completion). For `whisper_local` the effective
  `diarize` written to the fingerprint is `False` (toggling the cloud
  diarization setting must not invalidate local checkpoints), and
  `resolved_model` is the GGML filename.
- **Cancel:** the job cancel event terminates the running `whisper-cli.exe`
  (terminate → brief wait → kill), keeps the checkpoint for resume, and
  returns a partial result exactly like cloud providers. No orphan
  subprocesses, no partial JSON adopted.
- **Zero-API-key readiness:** `whisper_local` never touches the DPAPI vault.
  `resolve_stt_key("whisper_local")` returns `("", "configured", False)`
  without any vault read; `stt_key_statuses` emits a synthetic
  `{status: "configured", hint: "local", reused_from_ai: false}` entry;
  `stt_readiness` computes local readiness from *binary + selected model
  present* (via `whisper_local` status), not from a key. The api-key guards
  in `transcribe_chunks` / `transcribe_audio` /
  `orchestration.transcribe_media_source` / `transcribe_video_fallback`
  become keyless-aware for this provider only. All other providers keep
  byte-identical behavior.
- **Offline permanence:** once binary + model are installed, `whisper_local`
  runs fully offline and is the fallback when a cloud provider is
  unconfigured, locked (`locked_other_pc`), or unreachable. No telemetry,
  no update checks from this module.

### 5. B1 bridge + UX (`Settings → Transcription & Archive`)

- **Bridge APIs** (same `_ok/_err` envelope, same `job_state`/`log` events):
  `get_whisper_status()` → `{hardware, variant, binary, manifest, models[]}`
  (paths relative to the portable root, no secrets anywhere);
  `install_whisper(variant)`, `download_whisper_model(model_id)`,
  `delete_whisper_model(model_id)`. Installs/downloads run on a spawned
  thread under the shared `JobController` (`try_acquire` → `_stage(...)` →
  release in `finally`, mirroring `install_ffmpeg`), report through
  `progress_cb` log lines with percentages, and finish by emitting a
  `job_state` carrying the refreshed status payload so cards re-render
  without a manual refresh.
- **Config (non-secret only):** `stt_provider` may be `whisper_local`;
  `stt_model` holds the GGML filename; one new key
  `stt_whisper_variant ∈ {cpu, blas, cuda12, cuda11}` (default `cpu`),
  validated at normalization like the other STT keys.
- **UX, one primary CTA:** the provider list gains a single **Local
  (whisper.cpp)** card — no key field, no gradient hero, no AI-slop chrome.
  Selecting it reveals three compact rows: *Hardware* (GPU name/VRAM or "No
  NVIDIA GPU detected"), *Engine* (variant + binary status + Install), and
  *Model* (the five catalog models with size, Installed/Missing badge,
  Download/Delete). The existing cloud cards are unchanged.

### 6. Packaging & security invariants (new hard rules)

- `scripts/package_portable.py` must reject, in both folder audit and ZIP
  audit: `bin/whisper/`, `data/models/`, any `*.gguf`, and any `ggml-*.bin`
  (on top of the ADR 0011 ffmpeg/checkpoint rules). `assemble()` already
  copies only `bin/yt-dlp.exe`, so exclusion is by construction *and* by
  assertion.
- `.gitignore` gains `bin/whisper/` and `data/models/` in the B1
  implementation stage.
- No secret (cloud key, HF/GitHub credential, filesystem path outside the
  portable root) is ever written to `config.json`, checkpoints, logs, or
  bridge payloads. Subprocess stderr is scrubbed before surfacing.
- **Verification before B1 is called done:** strict TDD (red → green) for
  catalog/download-verify, ZipSlip/staging swap, JSON parsing against the
  golden fixture, keyless readiness, cancel-kills-subprocess, and packaging
  rejection; then the mandatory release chain incl. a clean-room frozen
  smoke (`--smoke` exit 0, `mode:"real"`, no `error.log`) and a manual
  end-to-end local transcription of a short Indonesian/English clip.

### 7. Slice B2 (`nvidia_nim` via Riva gRPC): Deferred / Out of Scope for v1.8.2

**Decision (v1.8.2):** Slice B2 is deferred. The four Phase A pure-REST cloud
providers plus B1 local offline whisper.cpp (CPU/BLAS/CUDA) already cover the
product's STT needs, so v1.8.2 ships without the costs B2 would add: new
`grpcio`/`protobuf` dependencies (plus generated stubs) bloating the portable
ZIP, PyInstaller `roots.pem`/native-extension risk in the frozen build, and
the UX friction of per-model `function-id` UUIDs. The blueprint below is kept
as a future spike record; it is not part of v1.8.2 and no `nvidia_nim`
provider, vault entry, or UI exists in the shipped app.

Recon facts (NVIDIA docs/build.nvidia.com, 2026-12-12): cloud NIM ASR is
gRPC at `grpc.nvcf.nvidia.com:443` with TLS; per-call metadata carries
`authorization: Bearer <nvapi-key>` and `function-id: <model function id>`;
function ids are per-model and discoverable via
`GET https://api.nvcf.nvidia.com/v2/nvcf/functions?visibility=public,authorized`
or the model's build.nvidia.com API page, so they are resolved at runtime,
never hardcoded blind. Wire audio is 16 kHz mono PCM16. Not every model
supports offline `Recognize` (e.g. Nemotron ASR Streaming is streaming-only),
so B2 first picks an offline-capable function (Whisper Large v3 class) or
commits to the streaming path — decided in the B2 spike, not here.

Locked B2 decisions:

- **Vault:** key under `stt:nvidia_nim` (status + 4-char hint only, ADR 0009
  write-only semantics); `nvidia_nim` joins `STT_PROVIDERS` only in B2.
- **Dependencies:** prefer the minimal surface — `grpcio` + `protobuf` with
  generated stubs vendored from `nvidia-riva/common` protos — over the
  heavier `nvidia-riva-client` package. The B2 spike must prove the choice
  produces working results from a *frozen* build.
- **PyInstaller risk gate:** grpcio's native extension and its `roots.pem`
  CA bundle must be collected (`collect_data_files('grpc')` or a spec hook)
  and the ZIP growth measured. If frozen TLS or size fails, B2 stops at the
  spike report instead of shipping a broken provider.
- **Contract reuse:** same `transcribe_chunks` loop, checkpoints, backoff
  (bounded, `Retry-After`-aware where the server sends it), and cancel
  semantics as Phase A; per-chunk audio is the existing WAV conversion.

## Consequences

- Users gain a fully offline STT provider: install ~9–22 MB (CPU/BLAS) + a
  74–1,463 MB model once, then transcribe with zero egress and zero keys —
  the air-gapped counterpart to ADR 0011's cloud egress warning.
- The release ZIP remains ~77 MB; all Phase B weight is opt-in user state
  under `bin/whisper/` and `data/models/`, hard-excluded by packaging audits.
- `stt_engine` grows a provider whose readiness has nothing to do with
  keys; the keyless seams are narrow and provider-scoped so the four cloud
  paths cannot regress silently (covered by existing + new tests).
- Local output has timestamps but no speaker labels; meeting summaries from
  local transcripts must tolerate a single-speaker transcript (they already
  do — `SpeakerMapper` passes `""` through).
- B2 is the first slice that adds Python dependencies since Phase A; its
  spike gate (§7) exists so that risk is measured in a frozen build before
  any provider ships.

## Alternatives considered

- **Bundle whisper.cpp + a model in the ZIP** — rejected: even `tiny` is
  ~74 MB and BLAS ~75 MB extracted; it would break the ~77 MB portable
  budget exactly as bundling ffmpeg would have (ADR 0011 §1).
- **Verbatim `Release/` extraction** — superseded during B1-A: HTTP Range
  central-directory inspection verified the complete DLL set of all four
  variants, so the installer extracts an allowlist (`whisper-cli.exe` +
  `*.dll`) and ignores shims/experiments instead of shipping dead exes.
- **`main.exe` as the entry point** — rejected: upstream-deprecated shim
  (recon-verified warning); `whisper-cli.exe` is canonical.
- **Auto-download the "best" variant/model for the detected GPU** — rejected:
  ~700 MB silent downloads and wrong-variant installs are worse than one
  explicit click. Detection advises; the user decides.
- **Shell out to a Python `whisper` package instead of the C++ CLI** —
  rejected: new heavy Python deps (torch ecosystem) violate the
  zero-new-dependency B1 rule that the subprocess sidecar satisfies.
- **`nvidia-riva-client` for B2 by default** — deferred, not rejected: it is
  the documented client, but its dependency weight vs. vendored stubs is a
  frozen-build measurement, so the spike (§7) decides with data.
- **Local diarization via `-di`/`-tdrz`** — rejected: `-di` is stereo-channel
  diarization (our chunks are mono) and tdrz models are outside the locked
  catalog. Honest single-speaker output beats fake labels.

## References

- ADR 0002 — external, swappable yt-dlp binary (the sidecar pattern).
- ADR 0003 — anti-429 queue policy (reused for B2 backoff).
- ADR 0009 — DPAPI vault and write-only keys (B2 `stt:nvidia_nim`).
- ADR 0010 — v1.7 workflow suite.
- ADR 0011 — v1.8 audio & meeting engine (Phase A; Phase B deferred there).
- [`../V1_8_IMPLEMENTATION_PLAN.md`](../V1_8_IMPLEMENTATION_PLAN.md) — Phase A
  stages and acceptance criteria.
- ggml-org/whisper.cpp release `b5907` and `ggerganov/whisper.cpp` HF repo —
  asset digests, `lfs.oid` model hashes (§§2–3, verified 2026-12-12).
- NVIDIA NIM speech docs / build.nvidia.com API pages — Riva gRPC endpoint,
  `function-id` + `authorization` metadata, function-id discovery (§7).
- GitHub issue #6 (Phase B), tracked on Project #3 (`wparclabs-bit`).
