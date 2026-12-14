# Changelog

## v1.14.0 - 2026-12-15

Minor release: **Preset Packs, In-App User Guide & Light-mode Hover Contrast**
(`feat/v1.14.0`). Custom prompt presets move between installations as a
bounded, schema-validated JSON Preset Pack; the offline User Guide opens from
the app in the active interface language; and the Light theme's accent hover now
meets WCAG AA. Security invariants (single-job lock, DPAPI write-only vault,
portable storage, path containment) are unchanged, and there are no new runtime
dependencies.

### Added
- **Preset Packs JSON export/import** (`src/prompt_manager.py`,
  `src/ui_bridge.py`): `build_preset_pack`, `export_preset_pack`,
  `parse_preset_pack_bytes` and `import_preset_pack` exchange a versioned
  `{schema_version: 1, app: "YTTranscript", presets: [...]}` document. Import is
  bounded (512 KB, 50 entries per pack, 64 presets total, 80/40/16000 character
  field limits, strict id regex, duplicate-id rejection) and merges safely:
  unmodified built-ins from a pack are skipped, customized built-ins update,
  custom presets update or append. Everything is written atomically.
- **Custom preset lifecycle** (`src/prompt_manager.py`,
  `src/ui_bridge.py`): `delete_custom_preset` + bridge `delete_preset` remove a
  user preset (built-ins are read-only), and an active selection falls back to
  `exhaustive`. `reset_all_presets` now restores the seven built-ins while
  keeping custom presets.
- **In-app User Guide launcher** (`src/ui_bridge.py`): `open_user_guide(lang?)`
  resolves `UserGuide/YTTranscript-User-Guide-{EN,ID}.html` (frozen) or
  `dist/guide/...` (dev) with a symlink-safe containment guard, then opens the
  file in the default browser. Reachable from the Rail footer and from
  Settings → Engine & Appearance.
- **Bilingual copy**: the eight new bridge error codes and every new UI string
  ship in English and Bahasa Indonesia.

### Changed
- `ai_selected_preset` now accepts a built-in id or a valid custom preset id
  present in `prompts.json`; unknown or deleted ids still fall back to
  `exhaustive`.
- Custom presets are normalized to the allowlisted keys (`id`, `name`,
  `file_tag`, `system_prompt`, `customized`), dropping hand-edited extras.
- `update_preset` enforces the name/file-tag/prompt length limits and rejects an
  empty system prompt.

### Fixed
- **Light mode hover contrast** (`frontend/src/index.css`): `--accent-hover`
  changed from `#b35434` to `#d46d4a`, raising `text-on-accent` contrast from
  3.69:1 to 5.31:1 (WCAG AA) and locked by `themeTokens.test.ts`.

### Verification
- Backend: **1020/1020 PASS** (`py -3.12 -m unittest discover -s tests -p "test*.py"`); `py_compile` OK.
- Frontend: **156/156 PASS** (`npm test`); `npm run typecheck` and `npm run build` PASS; zero exact `bg-accent` tokens in `Rail.tsx`.
- Portable artifact: `dist/YTTranscript-v1.14.0-Portable-win64.zip` — **97,900,802 bytes**, 295 ZIP entries, SHA-256 `b248c7873470f880d6372bc7d9c11fed3e20159f3dfe36c6e0f61b40872321ca` (built by `scripts/package_portable.py` after PyInstaller; audited for zero forbidden payload and 4/4 non-empty User Guide files; clean-room smoke exit 0).

## v1.13.0 - 2026-12-14

Minor release: **Actual Token Usage Tracking & Meta-Summary Discoverability**
(`feat/v1.13-token-usage-meta-ux`). Every AI summary and meta-summary now
records the actual usage reported by the provider (never an estimate), so
the Studio, the completion banner, and the live pipeline can show what each
document consumed. The Meta-Summary entry is also discoverable from the
collapsed rail and explains its 2-source minimum instead of disappearing.
Security invariants (single-job lock, DPAPI write-only vault, portable
storage, path containment) are unchanged, and there are no new runtime
dependencies.

### Added
- **Provider-reported token usage** (`src/ai_providers.py`): pure parsers for
  OpenAI-compatible (including Ollama), Anthropic, and Gemini responses
  extract input, output, and total tokens; cached Anthropic input tokens are
  included. A thread-safe multi-call accumulator sums every map/reduce call
  and records `partial: true` when any call reports no usage, so the UI never
  presents an incomplete total as exact.
- **Portable usage metadata** (`src/summarizer.py`, `src/meta_summarizer.py`,
  `src/exporters.py`): summaries persist `ai_provider`, `ai_model`,
  `input_tokens`, `output_tokens`, `total_tokens`, and `ai_calls` in the
  leading YAML block, plus `usage_partial` only when the total is incomplete.
  Legacy documents without these keys remain fully valid.
- **Bridge contract** (`src/ui_bridge.py`, `src/library_index.py`):
  `read_library_document` returns `metadata.usage` (provider, model, input,
  output, total, calls, partial) and the terminal `done` `job_state` frame
  carries `token_usage` when usage is known. Both fields are omitted or null
  for legacy output and for jobs that never reported usage.
- **Token usage pills** (`frontend/src/components/TokenUsagePill.tsx`,
  `frontend/src/lib/tokenUsage.ts`): one neutral, read-only pill in the
  Document Studio metadata row, the job completion banner, and the Live
  Pipeline `done` header. Numbers use JetBrains Mono `tabular-nums`; a `*`
  marks a partial total; the full provider/model/input/output/calls detail is
  available in the tooltip and `aria-label`. The pill renders nothing when
  usage is absent, so legacy documents stay clutter-free.
- **Meta-Summary discoverability** (`frontend/src/components/Rail.tsx`,
  `frontend/src/App.tsx`): the expanded Select entry is always visible and
  disables itself with a bilingual tooltip below 2 eligible sources; the
  collapsed 60px rail exposes one compact Meta-Summary icon that expands the
  rail and enters selection mode. Synthesize explains the 2-item minimum, and
  select mode exits safely if the library drops below 2 eligible sources.
- **Full EN/ID copy** (`frontend/src/lib/i18n.ts`): every new usage label,
  tooltip, hint, and aria-label ships in both English and Bahasa Indonesia.

### Changed
- Token counts are always exact grouped decimals (for example `1,420`) with
  no locale-dependent separators, keeping the mono pill width stable.
- The mock bridge mirrors the real contract: demo summaries carry usage
  frontmatter (including one partial example), meta-summary runs write usage
  metadata, and terminal job frames include `token_usage`.

### Verification
- Backend: **968/968 PASS** (`py -3.12 -m unittest discover -s tests -p "test*.py"`); `py_compile` OK.
- Frontend: **142/142 PASS** (`npm test`, incl. new token-usage and i18n tests); `npm run typecheck` and `npm run build` PASS; zero exact `bg-accent` tokens in `Rail.tsx`.
- Portable artifact: `dist/YTTranscript-v1.13.0-Portable-win64.zip` (built by `scripts/package_portable.py` after PyInstaller; audited for zero forbidden payload).

## v1.12.0 - 2026-12-14

Minor release: **UI Dual-Language EN <-> ID** (`feat/v1.12-ui-dual-language`).
The entire Studio interface switches instantly between English and Bahasa
Indonesia, persisted as the non-secret `ui_language` config key. Interface
language never changes preset file tags, system prompts, or transcript /
summary output language. Security invariants (single-job lock, DPAPI
write-only vault, portable storage, path containment) are unchanged, and
there are no new runtime dependencies.

### Added
- **Persistent `ui_language`** (`src/config_manager.py`,
  `src/ui_bridge.py::set_ui_language`, `frontend/src/lib/I18nContext.tsx`):
  `ui_language` accepts only `en` | `id` (default `en`; unknown values
  normalize back to `en`). Writes are strict — anything else is rejected
  with `INVALID_INPUT` and nothing is persisted — and valid values save
  atomically through the normal config path (the secret vault is never
  touched). The frontend applies a switch optimistically with rollback on
  bridge failure, and caches a localStorage first-paint hint that is
  reconciled from the backend config on load.
- **Instant switchers in the Rail and Settings**: an EN/ID segmented toggle
  in the left Rail (a single toggle button when the rail is collapsed) and
  a UI-language control in the Settings → Engine & Appearance section.
  Switching re-renders every surface immediately, with no restart or reload.
- **Full EN/ID localization** (`frontend/src/lib/i18n.ts`): all workspace
  views (New Batch, Live Pipeline, Manual Summarize, Document Studio,
  Meetings & Media / Live Recorder, Watchlist, Rail/library), the
  Meta-Summary modal (through the `metaSummaryI18n` adapter), all Settings
  sections, toasts, job stage labels, and bridge error messages. The mock
  bridge mirrors the real `set_ui_language` / `error_code` contract.
- **Dark Mode upgraded to Radix Colors v3 (Mauve Dark + Tomato accent)**:
  dark neutrals remapped onto the Mauve dark steps (app canvas `#121113`,
  rail/input `#1a191b`, surface/card `#232225`, hover `#2b292d`, elevated
  `#323035`, secondary `#b5b2bc`, primary `#eeeef0`) with Tomato as the
  accent — solid Tomato-9 `#e54d2e` for filled controls paired with dark
  `on-accent` text, Tomato-11 `#ff977d` for accent text/links via the new
  `accent-text` tokens. The alpha-aware token architecture (including
  `surface-elevated` and `border-strong`) is preserved, the Mermaid
  fallback theme is synced, and every contrast pair covered by
  `themeTokens.test.ts` keeps passing WCAG AA >= 4.5:1. Light Mode is
  unchanged apart from the new shared accent-text tokens.

### Changed
- **Standardized backend `error_code`s** (`src/ui_bridge.py`): library,
  recorder, settings, watchlist, and job-lock failures now return stable
  machine codes (`BUSY`, `INVALID_INPUT`, `NOT_FOUND`, `PATH_DENIED`,
  `WRITE_FAILED`, `VAULT_LOCKED`, `NETWORK_ERROR`,
  `PROVIDER_NOT_CONFIGURED`) alongside the pre-existing `META_*` codes.
  English `error` messages are preserved verbatim; the frontend localizes
  by code (`formatBridgeError`) and localizes job stage labels
  (`formatStageLabel`).
- **UI language vs. content language are separate**: `ui_language` controls
  only the interface. Summary output language, preset/system-prompt
  language, and the Meta-Summary output language remain independent.

### Verification
- Backend: **929/929 PASS** (`py -3.12 -m unittest discover -s tests -p "test*.py"`); `py_compile` OK.
- Frontend: **124/124 PASS** (`npm test`, incl. `i18n` and `themeTokens`); `npm run typecheck` and `npm run build` PASS.
- Portable artifact: `dist/YTTranscript-v1.12.0-Portable-win64.zip` (built by `scripts/package_portable.py` after PyInstaller; audited for zero forbidden payload).

## v1.11.0 - 2026-12-14

Minor release: **Multi-Video Meta-Summary** (`feat/v1.11-meta-summary`).
Synthesize 2-10 library sources (YouTube, meetings, local media) into one
cited document under `Output/_MetaSummaries/`, with outlier triage instead
of forced synthesis. Security invariants (single-job lock, DPAPI write-only
vault, portable storage, path containment) are unchanged.

### Added
- **Meta-summary engine** (`src/meta_summarizer.py`): five synthesis modes
  (Master Guide, Comparison Matrix, Actionable Playbook / SOP, Consensus
  vs. Debate, Study / Q&A Pack) with a deterministic preflight inspector
  (`empty_or_too_short`, `music_or_lyrics`, `possible_duplicate`,
  `summary_only` warnings), Direct and 2-Pass Map-Reduce execution, a strict
  Pass-1 signal-filter prompt (song/lyrics/noise are classified, never
  metaphorically bridged into the topic), and a synthesis prompt with
  anti-forced-synthesis outlier triage, duplicate/series citation merging,
  consensus-vs-conflict separation, and multi-topic fallback handling.
- **Citation integrity**: bracket citations are sanitized to the valid
  `[S1]..[SN]` range (invalid refs stripped and counted in frontmatter), any
  model-written Source Index is removed, and a deterministic Source Index
  table is appended from the original source metadata.
- **Library `source_type` + meta documents** (`src/library_index.py`): every
  scan record carries `source_type` (`youtube` / `meeting` / `local_media` /
  `meta_summary`, frontmatter first, then path), and `Output/_MetaSummaries/`
  is indexed in isolation (never matched into YouTube channels) with parsed
  frontmatter provenance (`mode`, `strategy`, `source_count`, per-source
  briefs). Rename/delete for meta documents touches only their own
  Markdown + sibling PDF and rewrites frontmatter title/H1.
- **Studio UI**: Library multi-select (dark `Checkbox`, 2-10 cap, meta items
  disabled), the Meta-Summary Studio modal (live preflight with warning
  badges and one-click "Uncheck flagged (K)", real-time metrics pill, mode /
  output-language / focus / advanced options, progress + explicit Cancel
  under the single-job lock), a typed EN/ID dictionary
  (`frontend/src/lib/metaSummaryI18n.ts`) with localized `error_code`
  messages, and a batch-completion shortcut that offers a meta-summary over
  just-finished download/summary items.
- **Document Studio Meta Mode**: header mode badge + source-count pill and a
  collapsible "Synthesized from N sources" provenance bar listing each
  `[SN]` source with its external link; Transcript tab and Re-summarize are
  hidden for meta documents while Export/Copy/Rename/Delete keep working.

### Changed
- Batch completion events (`download` / `summary` done) now carry
  `created_item_ids` (deduplicated, chronological) alongside the existing
  `result_dir` / `result_path` / `counts`, resolved via a light
  `scan_library` lookup in `src/orchestration.py`.
- `export_single_pdf` validates the Markdown path inside the output root
  (same containment guard as `read_library_document`) before spawning the
  PDF job.

### Fixed
- **PDF/viewer frontmatter**: PDF export strips a leading YAML frontmatter
  block before rendering (mid-document `---` rules are preserved), and the
  Studio viewer strips it for meta documents, so internal keys such as
  `source_type: meta_summary` and the `sources:` list no longer render on
  page 1 / in the document body.

### Verification
- Backend: **907/907 PASS** (`py -3.12 -m unittest discover -s tests -p "test*.py"`); `py_compile` OK.
- Frontend: **108/108 PASS** (`npm test`, incl. `themeTokens`, `typographyTokens`, `selectRadix`); `npm run typecheck` and `npm run build` PASS.
- Portable artifact: `dist/YTTranscript-v1.11.0-Portable-win64.zip` (built by `scripts/package_portable.py` after PyInstaller; audited for zero forbidden payload).

## v1.10.0 - 2026-12-13

Minor release: **UI/UX Overhaul** (Waves 1-3 on `feat/v1.10-ui-ux-overhaul`).
No backend behavior changes beyond safe Library rename/delete; security
invariants (DPAPI write-only vault, keyless `whisper_local`, local-only
recorder) are unchanged.

### Added
- **Library rename/delete** (`src/library_index.py`, `src/ui_bridge.py`): `rename_library_item` (title validation, filename-collision preflight, consistent transcript/summary/PDF renames + frontmatter/H1 title rewrite so summary linkage survives) and `delete_library_item` (only the item's own files; strict output-root containment with `PermissionError` on traversal). Document Studio gains inline rename (Enter/Escape) and a two-step inline delete confirmation (no `window.confirm`); selection falls back cleanly after delete.
- **Self-hosted fonts**: Doppio One (display, always weight 400 - no faux bold) and Fog Sans (body, regular + italic) bundled offline under `frontend/src/assets/fonts/` with license/provenance files; JetBrains Mono retained for timers/logs (`2,684`-line Settings monolith split aside, see Changed).
- **Radix controls**: every dropdown migrated to `@radix-ui/react-select` (truncating trigger, themed popup at `z-[70]` above the modal, empty-value sentinel + first-option fallback in `frontend/src/lib/selectState.ts`, `<ItemText>`), plus a themed `Checkbox` primitive replacing native white checkboxes.
- **Accessible `Modal` primitive** (`role="dialog"`, focus trap via `nextTrapIndex`, focus restoration, Escape/backdrop dismissal) with tab semantics in the Document Studio and `aria-current="page"` in Settings navigation.

### Changed
- **Left rail**: collapsible four-zone rail (60px <-> 268px), five flat entrances, inline REC/PAUSED/TEST status at zero layout shift, lazy IntersectionObserver thumbnails, zero solid CTAs in the rail; one-primary-CTA discipline enforced in every view; `min_size=(960, 640)`.
- **Live Recorder**: two-column desktop handoff (Capture left, Review & Transcribe right; stopped session auto-selects), one-row segmented mode control, side-by-side Dual Track device grid, unified Test/Record footer, compact right column, dynamic `Live Recorder` / `Import Media` H1s - Local recordings visible above the fold at 1280x820.
- **Settings decomposed**: `SettingsModal.tsx` 2,684 -> 305 lines plus five section modules under `frontend/src/views/settings/`; footer reports Unsaved changes vs All changes saved; staged AI/STT keys flush through the footer Save and are never dropped.
- Typography consolidated to the measured scale {11, 12, 13, 14, 16, 20, 26, 42}px (locked by `typographyTokens.test.ts`); jargon copy replaced with plain product language in New Batch, Manual Summarize, Watchlist, Live Pipeline and Settings.

### Fixed
- **Blank Radix triggers**: an option value of `""` previously rendered as the unselected state; the wrapper now maps it to an internal sentinel (and falls back to the first enabled option when a value matches nothing and no placeholder owns the empty state), so every dropdown shows its default label on first open.

### Verification
- Backend: **859/859 PASS** (`py -3.12 -m unittest discover -s tests -p "test*.py"`); `py_compile` OK.
- Frontend: **90/90 PASS** (`npm test`, incl. `themeTokens`, `typographyTokens`, `selectRadix`, `a11yState`); `npm run typecheck` and `npm run build` PASS.
- PyInstaller (`YTTranscript.spec`) + `scripts/package_portable.py`: PASS.
- Portable artifact: `dist/YTTranscript-v1.10.0-Portable-win64.zip` - **77,630,555 bytes** (74.03 MiB), 291 entries, `testzip()` clean.
- SHA-256: `1c91e82868087811e98066c439cf84b74af223928fc4b66113cde55cece80346`
- Clean-room smoke (`D:\WingAI\Cleanroom\YTTranscript\YTTranscript.exe --smoke 4.5 --smoke-out D:\WingAI\Cleanroom\smoke-v110-final.json`): exit `0`, `{"mode":"real","ready":true,"version":"1.10.0","ytdlp":"2026.12.06","presets":7,"library":0,"configKeys":42,"errors":[]}`, portable `data/webview/` created beside the `.exe`, no `error.log`; frontend asset parity 65/65.
- Audit: zero user state/dev files; zero `numpy`, Whisper payload, recordings/models, `*.wav`/`*.gguf`, `secrets.dat`, `ffmpeg.exe`, `config.json`, `prompts.json`, `error.log`; positive bundle checks for `_portaudiowpatch*.pyd` and the Doppio One / Fog Sans fonts under `_internal/frontend/dist/assets/`.

## v1.9.0 - 2026-12-13

Minor release: **Phase C — Live Meeting Audio Recorder** (ADR 0013, issue #7).
The Meetings & Media workspace gains a local **Live Recorder** tab that captures
the Windows system output (WASAPI loopback) and the microphone on two
independent tracks, then transcribes them explicitly into the standard
`Output/_Meetings/` document shape. Everything stays local until the user
clicks Transcribe.

### Added
- **Dual-track Windows WASAPI recorder** (`src/audio_recorder.py`): `PyAudioWPatch==0.2.12.9` (single ~100 KB wheel, zero runtime dependencies, `numpy` remains excluded from `YTTranscript.spec`) with a dedicated non-STA worker thread for all COM/PortAudio calls, device enumeration and native multi-channel/native-rate stream opens, `paInt16` → `paFloat32` fallback, and wall-clock silence padding so an idle loopback endpoint never stalls the timeline.
- **Crash-safe recording sessions** under `data/recordings/`: 60-second per-track WAV segments, atomic `manifest.json`, WAV header repair + orphan-segment adoption after a crash, pause/resume with hardware stream release, disk guard (<2 GB warn / <250 MB auto-stop), microphone-silence detection, and graceful finalize on window close (bounded 5 s).
- **Post-recording dual-track STT pipeline** (`src/meeting_recorder_pipeline.py`): separate microphone (`You`) and system (`Remote` / `Remote 1..N`) transcription with per-track diarization and isolated checkpoint keys, silent-track skipping to save STT quota, pure-Python WAV concatenation/downmix fallback without ffmpeg (18 MB passthrough guard, actionable `Settings → Engine` message), chronological merge into `Output/_Meetings/<YYYY-MM-DD_Title>/` with the `meeting_mom` preset, and an optional `delete_recording_after` safety delete that only runs after a fully successful transcription.
- **Bridge/API + lifecycle** (`src/ui_bridge.py`, `src/web_app.py`): an independent `RecorderController` (global cancel never stops a live recording), device/status/start/pause/resume/stop/audio-test/session/recover/delete/transcribe methods, sanitized `recorder_level` (~7 Hz) and `recorder_state` events, `scope="recorder"` logs, bootstrap recovery summaries, and `window.events.closing` → `shutdown_recorder()`.
- **Live Recorder UI** (`frontend/src/views/LiveRecorderPanel.tsx`): a clean segmented **Import File / Live Recorder** tab in Meetings & Media, local-only privacy banner, crash-recovery banner with 2-step discard, device pickers + Refresh, 10-second Test Audio, dual level meters, large `mm:ss` timer, contextual mic/disk warnings, and the post-recording handoff form (title, participants, local speaker, `meeting_mom`, auto-summarize, delete-after-success). A persistent **REC/PAUSED** pill in the sidebar header jumps to the recorder from any page and a recovery count badge marks the Meetings & Media nav.
- **Auto system-audio output**: the loopback picker defaults to `Auto (Active Windows Output)` (`loopback_device_index: null`), resolved by the backend to the twin of the current Windows output at Start/Test time; a concrete pick that disappears on refresh falls back to Auto. Because PortAudio caches the default output at `Pa_Initialize()`, the recorder re-initialises `PyAudio()` (terminate + start) while idle/stopped/error before listing devices or starting, so switching Speakers/headphones/FxSound without restarting the app is picked up; recording/paused/testing never re-initialise. Auto resolution now uses the exact WASAPI references (`get_default_wasapi_loopback()` / `get_default_wasapi_device()`) instead of the MME defaults, whose 31-char-truncated names previously made Auto fall back to the first (possibly silent) loopback; the live card also shows the actually tapped device as `Auto → <name>`. **Test Audio now runs 10 seconds** (bridge/controller accept 1–30s, default 10s; Stop Test still ends it anytime).

### Fixed
- **Live level meters:** the bar fill had no width, so `scaleX()` scaled an empty box and any non-silent level read ~0%. Both meters now use a shared `-56..0 dBFS → 0..100%` scale (`levelMeterPercent`) — e.g. `-34 dBFS ≈ 39%`, `-19 dBFS ≈ 66%` — consistent with the `Signal` badge.
- **Tailwind theme alpha utilities:** theme colors in `tailwind.config.js` now use `rgb(var(--<token>-rgb) / <alpha-value>)` backed by `R G B` channel variables in both `index.css` themes, so `bg-accent/75`, `bg-ink/70`, `bg-warning/10`, `border-accent/40` (and 80+ other tinted utilities) are generated instead of silently dropped. The System Audio fill is `bg-accent/75`; `accent-soft` keeps its per-theme base alpha via `calc(<alpha-value> * var(--accent-soft-alpha))`. Locked by `frontend/tests/themeTokens.test.ts`.
- **System-only device line:** the live card no longer falls back to “Mic only” for `System Audio Only`; it shows the resolved loopback (`Auto → <name>`) and the testing line names the active mode (`captureModeShortLabel`).

### Verification
- Backend: **849/849 PASS** (`py -3.12 -m unittest discover -s tests -p "test*.py"`).
- Frontend: **52/52 state tests PASS** (`npm test`); `npm run typecheck` and `npm run build` PASS.
- `py_compile` on all `src/*.py`: OK.
- PyInstaller (`YTTranscript.spec`) + `scripts/package_portable.py`: PASS.
- Portable artifact: `dist/YTTranscript-v1.9.0-Portable-win64.zip` — **77,384,914 bytes** (73.80 MiB), 288 entries, `testzip()` clean.
- SHA-256: `d96b228e8596076be408918fd9ee66e94ed6ef332062fdcccc4a8860faf32305`
- Clean-room smoke (`D:\WingAI\Cleanroom\YTTranscript\YTTranscript.exe --smoke 4.5 --smoke-out D:\WingAI\Cleanroom\smoke-v190.json`): exit `0`, `{"mode":"real","ready":true,"version":"1.9.0","ytdlp":"2026.12.06","presets":7,"library":0,"configKeys":42,"errors":[]}`, portable `data/webview/` created beside the `.exe`, no `error.log`.
- Audit: zero user state/dev files; **zero** `numpy`, `bin/whisper/`, `data/models/`, `data/recordings/`, `*.gguf`, `ggml-*.bin`, `*.wav`, `secrets.dat`, `ffmpeg.exe`, `ffprobe.exe`, `config.json`, `prompts.json`, `watchlist.json`, `archive.txt`, `error.log`, `docs/`, `tests/`, `stt_checkpoints/`, `audio_tmp/`, `data/webview/` or a non-empty `Output/`; **positive** bundle check for `_portaudiowpatch*.pyd` under `_internal/`.
- Clean-room extraction prepared at `D:\WingAI\Cleanroom\YTTranscript\YTTranscript.exe` for manual hardware QA (initial tree: portable artifacts only, no `data/`, no `bin/whisper/`, no `secrets.dat`).

## v1.8.2 - 2026-12-12 (Release candidate)

Minor release: **Phase B — Local Offline `whisper.cpp` STT** (ADR 0012, Slice B1;
issue #6). An on-demand `whisper.cpp` sidecar plus a pinned GGML model manager
make speech-to-text available 100% offline and keyless, beside the four Phase A
pure-REST cloud providers. Slice B2 (NVIDIA NIM Riva gRPC) is **Deferred /
Out of Scope** for this release (see ADR 0012 §7): the cloud lineup plus local
whisper.cpp already cover the product's STT needs without `grpcio`/`protobuf`
bloat, PyInstaller `roots.pem` risk, or `function-id` UUID friction.

### Added
- **Local whisper.cpp sidecar** (`src/whisper_local.py`): pinned `b5907` binary variants `cpu` / `blas` / `cuda12` / `cuda11` installed on demand into `bin/whisper/` — `nvidia-smi` hardware detection (≤2 s, cached, advisory only), mandatory SHA-256 verification, ZipSlip guard, allowlisted extraction (`whisper-cli.exe` + `*.dll`, never the deprecated `main.exe` shim), and atomic folder swap. `bin/whisper/` is gitignored user state.
- **GGML model manager**: five pinned models (`tiny`, `base`, `small`, `large-v3-turbo-q5_0`, `medium`) in `data/models/whisper/` with streaming `.part` downloads, SHA-256 verification before atomic rename, cancelable downloads, and a two-step delete confirm. `data/models/` is gitignored user state.
- **Keyless local execution**: `whisper_local` never touches the DPAPI vault. Chunks convert to WAV 16 kHz mono PCM via the ffmpeg sidecar, run through `whisper-cli.exe -oj` with `CREATE_NO_WINDOW`, and parse `offsets.from/to` into the standard segment/checkpoint contracts (`data/stt_checkpoints/`, resume/cancel unchanged). CUDA launch failures retry once with `--no-gpu`; the lack of speaker diarization is surfaced as an explicit warning (speaker labels stay empty).
- **Setup UI**: `Settings -> Transcription & Archive` gains a sequential local panel (runtime variant + hardware line, model list, three-part readiness checklist, offline **Test Local Engine**) while cloud-only key/region controls hide for the local provider; **Meetings & Media** shows a live `Local Whisper (Offline)` readiness badge with the specific missing prerequisite. Draft model selection updates readiness and the offline test before Save.

### Fixed
- **Windows 8.3 short-path test/CI compatibility** (landed after v1.8.1): temp-root resolution in the test suite and the `windows-latest` CI gate, so backend tests pass regardless of `RUNNER_TEMP` short names.

### Portable artifact
- Release candidate: `dist/YTTranscript-v1.8.2-Portable-win64.zip` — **77,200,410 bytes** (73.62 MiB), `testzip()` clean, 287 entries.
- SHA-256: `d139cc38d5c729524867af7026de3fce01da73ed83705605a7db96f143a25c51`
- Audit: zero user state/dev files and **zero** Whisper payload (`bin/whisper/`, `data/models/`, `*.gguf`, `ggml-*.bin`, `whisper-cli.exe`) alongside the usual exclusions (no `ffmpeg.exe`, `ffprobe.exe`, `config.json`, `prompts.json`, `secrets.dat`, `watchlist.json`, `archive.txt`, `error.log`, `docs/`, `tests/`, `data/audio_tmp/`, `data/stt_checkpoints/`, `data/webview/`, non-empty `Output/`, or stray `.pyc`).
- Clean-room extraction prepared at `%TEMP%\yttranscript-v182-cleanroom\YTTranscript\YTTranscript.exe` for manual smoke (initial tree: portable artefacts only, no `data/`, no `bin/whisper/`, no `secrets.dat`).

### Verification
- `py_compile` on all `src/*.py`: OK.
- Backend: **752/752 PASS**.
- Frontend: **29/29 state tests PASS**; `npm run typecheck` and `npm run build` PASS.
- PyInstaller (`YTTranscript.spec`) + `scripts/package_portable.py`: PASS.
- Live isolated E2E in `%TEMP%` (blas sidecar + `ggml-tiny.bin` downloads SHA-verified, offline connection test, WAV transcription with diarization warning) PASS; temp workspace deleted afterwards.
- Manual clean-room smoke of the frozen `.exe` remains pending before merge/tag.

## v1.8.1 - 2026-12-12 (Release candidate)

Patch release: **Sequential AI Provider Settings UX & CI Release Guard**. Builds
on v1.8.0 without changing the caption, STT, meeting, export or DPAPI contracts.

### Changed
- **`Settings -> AI Provider` sequential flow:** compact profile strip with `ACTIVE` + `New`; section **01 Connection & Auth** (label/protocol/URL, key-required toggle, write-only key row); **02 Model Selection** (single Model ID control, Fetch Models, inline result feedback, Pinned & Recent chips); **03 Verify & Activate** (Test Connection, Save Profile, Save & Set Active, Delete); **04 Advanced** (Chunk Char Limit + export toggles).
- **Unified model binding:** the duplicate Default Model / Model inputs are gone. The single visible Model ID becomes the profile’s persisted `default_model`; when the profile is active it also updates `ai_active_model`.
- **Auto-save staged keys:** Fetch Models persists a non-empty staged key when the profile requires one, then fetches using the edited draft URL/protocol/model. Save Profile, Save & Set Active and footer Save Settings all persist the staged key + profile + unified model atomically; the key input clears on success.
- **Write-only contract guard:** `profileSavePayload()` / `fetchModelsPayload()` never attach `transient_api_key` when `requires_key: false`; `canClearProfileKey()` disables Clear for missing/local keys.
- **Dark surface elevation:** added the `--bg-card` tier (modal shell -> section card -> recessed input) while preserving the warm charcoal/burnt-orange identity; only Save & Set Active is the primary in-card CTA.

### Fixed
- `Test Connection` bridge failures now render with the `×` danger prefix.
- Clear API key is disabled unless a configured/locked key can actually be cleared.

### CI
- Release workflow runs `npm test` and the backend suite before packaging.
- New `Check existing GitHub Release` step prevents automated overwrites; publishing is skipped when a curated release exists and otherwise creates a draft with `overwrite_files: false`.
- `$LASTEXITCODE` from a missing `gh release view` is contained so the check step exits `0`.

### Portable artifact
- Release candidate: `dist/YTTranscript-v1.8.1-Portable-win64.zip` — **77,153,028 bytes** (73.58 MiB), `testzip()` clean, 287 entries.
- SHA-256: `7f010cdc03623ec873fbe209ace2205f49c1e98e9f5cf86560bbbc64c699a900`
- Audit: zero user state/dev files; **no** `ffmpeg.exe`, `ffprobe.exe`, `config.json`, `prompts.json`, `secrets.dat`, `watchlist.json`, `archive.txt`, `error.log`, `docs/`, `tests/`, `data/audio_tmp/`, `data/stt_checkpoints/`, `data/webview/`, non-empty `Output/`, or stray `.pyc`.
- Clean-room extraction prepared at `%TEMP%\yttranscript-v181-cleanroom\YTTranscript\YTTranscript.exe` for manual smoke.

### Verification
- `py_compile` on all `src/*.py`: OK.
- Backend: **706/706 PASS**.
- Frontend: **16/16 state tests PASS**; `npm run typecheck` and `npm run build` PASS.
- PyInstaller (`YTTranscript.spec`) + `scripts/package_portable.py`: PASS.
- Manual clean-room smoke remains pending before merge/tag.

## v1.8.0 - 2026-12-12 (Released)

Minor release: **Audio & Meeting Engine (Phase A)** (ADR 0011). Meetings and
local media become first-class inputs beside YouTube: an on-demand audio engine,
four cloud STT providers with write-only DPAPI keys, a no-caption YouTube
fallback, and the built-in Minutes of Meeting preset. The core caption pipeline,
the offline frontend and the single-job lock are unchanged.

### Added
- **Audio engine on demand** (`src/audio_engine.py`): Settings → Engine installs `bin/ffmpeg.exe` from an official static Windows build (BtbN primary, gyan.dev fallback) with a ZipSlip guard, size/PE checks and atomic replace. The portable ZIP never bundles it. Voice-only mono 16 kHz/32 kbps extraction, `ffmpeg -i` duration parsing without `ffprobe.exe`, and 25-minute/18-MB chunking with cumulative offsets for long meetings.
- **Cloud speech-to-text** (`src/stt_engine.py`): four pure-REST adapters — Google Gemini (inline ≤10 MB, Files API upload/poll/DELETE, direct public YouTube URL), Speechmatics (`enhanced`, regional batch v2), Deepgram (`nova-3`, same-speaker merging, `id_en` language hints) and AssemblyAI (`universal-2`) — with timestamped speaker segments, `[MM:SS] **[Speaker N]**` Markdown, `Retry-After`/5xx backoff, a 3 s inter-chunk throttle, and atomic per-chunk checkpoints at `data/stt_checkpoints/` with resume/cleanup. Keys are write-only DPAPI entries under `stt:<provider>`; Gemini can reuse an existing AI-profile key. Settings → Transcription exposes provider/language/model/region/chunk/diarization/temp-audio controls, Test Connection, and immediate pre-flight readiness.
- **Meeting & local-media intake** (`src/meeting_intake.py`, `orchestration.run_media_pipeline`): native file picker and **Meetings & Media** view route recordings to `Output/_Meetings/<YYYY-MM-DD>_<Title>/` or `Output/_LocalMedia/<Title>/` with transcript + summary + assets, participant context, and Library/Studio/HTML/PDF/Obsidian/Notion parity without a YouTube `video_id`. The built-in `meeting_mom` preset writes Executive Summary, Key Takeaways, Key Decisions, a PIC/Deadline action table and Open Questions & Risks; participants are mapped to speaker labels only when the dialogue supports it.
- **YouTube no-caption fallback**: public videos can go straight to Gemini (`fileData.fileUri`); otherwise the app downloads audio only, extracts/chunks voice, runs chunked STT, writes the transcript and appends the archive only on full completion. Videos with captions keep the fast caption path untouched. Cancel/partial runs keep checkpoints and never poison `data/archive.txt`.
- **Manual regression checklist** (`docs/MANUAL_QA_CHECKLIST.md`): perpetual pre-release checks for the v1.7.0 baseline plus QA-1…QA-5 (picker/Deepgram, Meeting MoM, long-media cancel/resume, no-caption dual path, concurrency lock) and the portable clean-room smoke.

### Fixed
- **Settings → AI Provider snap-back:** selecting profile slot 1 while slot 3 was active no longer reverts to slot 3 on a save/status refresh. The modal now seeds its draft only on the closed→open transition, preserves the profile being edited across config refreshes, and App merges only STT/ffmpeg status fields instead of replacing the whole bootstrap config. Regression-covered by 8 frontend state tests.
- **STT readiness sync:** saving/clearing an STT key or using the main Save Settings button updates `Pre-flight readiness` immediately without a restart; a staged STT key is never silently dropped.
- **Media/STT guards:** native picker cancel is silent and correctly filtered; chunk cancellation, MAX_PATH fitting, and fallback archive protection are covered by regression tests.

### Portable artifact
- Release artifact: `dist/YTTranscript-v1.8.0-Portable-win64.zip` — **77,150,741 bytes** (73.58 MiB), `testzip()` clean, 287 entries, zero user state/dev files (`secrets.dat`, `watchlist.json`, `config.json`, `prompts.json`, `archive.txt`, `error.log`, `bin/ffmpeg.exe`, `bin/ffprobe.exe`, `data/audio_tmp/`, `data/stt_checkpoints/`, `docs/`, `tests/`, non-empty `Output/` all excluded), `bin/yt-dlp.exe` included, `README.md` present (v1.8.0).
- SHA-256: `676bcf14377690ad758d8da6afb2f97c05da7497d11ecb0b4dc67d1e4fd8df64`
- Clean-room frozen smoke from the extracted ZIP (outside the repo, fresh `data/`): exit `0`, `mode:"real"`, `ready:true`, `version:"1.8.0"`, `presets:7`, `configKeys:41`, `errors:[]`, portable `data/webview/`, no `error.log`.
- Prior artifacts untouched: the v1.7.0, v1.6.0, v1.5.1, v1.5.0, v1.4.0, v1.3.2, v1.3.1, v1.3.0, v1.2.1, v1.2 and v1.1 ZIPs.

### Verification
- `py_compile` on all `src/*.py`: OK.
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **704/704 PASS**.
- Frontend `npm test`: **8/8 PASS**; `npm run typecheck` and `npm run build` PASS.
- PyInstaller (`YTTranscript.spec`) and `scripts/package_portable.py`: PASS; `audio_engine`, `stt_engine` and `meeting_intake` present in the frozen archive.
- Merge, annotated tag `v1.8.0` and push: released on `main` with the GitHub Release attached.

## v1.7.0 - 2026-12-11 (Released)

Minor release: **Workflow Suite - In-App Update Checker, Obsidian & Notion
Export, Watched Channels & Playlists Sync** (ADR 0010). Three opt-in workflow
features land on the unchanged v1.6.0 backend; the frontend stays 100% offline
and no Python dependencies were added.

### Added
- **In-app update checker** (`src/updater.py`, Stage 1): one bounded GitHub Releases check (`timeout=(5, 10)`) returning a structured `up_to_date | update_available | error` result. Tags must be strict `vX.Y.Z` (numeric compare, so `v1.10.0 > v1.6.0`); the release URL is only handed out when it matches `github.com/wparclabs-bit/YTTranscript/releases/...`. The checker never raises, never writes `error.log`, and **never downloads or installs** — the existing SHA-256-verified `yt-dlp.exe` updater is untouched. Settings → Engine gains the App Updates card; a dismissible pill (bottom-centre + Rail) shows only undismissed newer versions; config gains `app_update_check_on_startup` / `app_update_dismissed_version`.
- **Obsidian export** (`src/obsidian_exporter.py`, Stage 2): one vault-ready `.md` per summary with YAML frontmatter (title/channel/video_id/source_url/preset/exported_at/tags), referenced local images copied into `<vault>/<subfolder>/assets/` with links rewritten, atomic writes; bridge export validates the source against the library roots and runs under the single-job lock. Settings → Exports vault picker + subfolder + auto-export toggle; Document Studio gains one-click **Export to Obsidian**.
- **Notion export** (`src/notion_exporter.py`, Stage 2): Notion REST via the existing `requests` dependency only - markdown to blocks (headings, paragraphs with bold/italic/code/links, lists, quotes, dividers, fenced code with `mermaid` becoming `plain text`), 2000-char rich-text splits, 100-block create/PATCH batching, database title-property discovery, and a `test_notion_connection` probe. The Integration Token lives **only** in the DPAPI vault (`integration:notion`, write-only status/hint, no Show/Hide, never in `config.json`); `ntn_`/`secret_` shapes are scrubbed everywhere. One-click **Export to Notion** in the Studio with a clickable page link; warn-only auto-export after summaries.
- **Watched channels & playlists sync** (`src/watchlist_manager.py` + `ytdlp_engine.list_watch_source`, Stage 3): persist watched playlists/channels in `data/watchlist.json` (atomic saves, corrupt-file fallback, gitignored and ZIP-excluded like `secrets.dat`), then run metadata-only `--flat-playlist` checks through the external `yt-dlp.exe` - honoring the configured cookies file so private/unlisted sources (e.g. Watch Later) work. Discovered videos are diffed against `data/archive.txt` plus per-source dismissed IDs; sync is sequential under the single-job lock and halts on HTTP 429. The Watchlist view (Rail → **Watchlist**, with an unseen-count badge) caps selection at `max_batch_size` per batch with a visible counter - unselected videos stay listed for the next run - and downloads through the existing batch pipeline (`mark as seen` dismisses without downloading).

### Changed
- Config schema v2 grows 24 to **30 keys** (`obsidian_vault_dir`, `obsidian_subfolder`, `obsidian_auto_export`, `notion_parent_id`, `notion_parent_type`, `notion_auto_export` plus the two Stage 1 keys from the 22-key v1.6.0 baseline; the safe bootstrap payload carries 32, adding the write-only `notion_token_status`/`notion_token_hint`).
- `open_external_url` is hardened (http(s) only, host required, no embedded credentials or whitespace); the GitHub-only allowlist applies to the validated app-release URL.

### Portable artifact
- Release artifact: `dist/YTTranscript-v1.7.0-Portable-win64.zip` - **77,058,977 bytes** (73.5 MiB), `testzip()` clean, 287 entries, zero user state/dev files (`secrets.dat`, `watchlist.json`, `config.json`, `prompts.json`, `archive.txt`, `error.log` all excluded), `bin/yt-dlp.exe` included, `README.md` present (v1.7.0).
- SHA-256: `8877c0124e17e655920f05d672e34ffc52cda595ca644fc1985f352bc57f69f3`
- Clean-room frozen smoke from the extracted ZIP (outside the repo): exit `0`, `mode:"real"`, `ready:true`, `version:"1.7.0"`, `presets:6`, `configKeys:32`, `errors:[]`, portable `data/webview/`, no `error.log`.
- Prior artifacts untouched: the v1.6.0, v1.5.1, v1.5.0, v1.4.0, v1.3.2, v1.3.1, v1.3.0, v1.2.1, v1.2 and v1.1 ZIPs.

### Verification
- `py_compile` on all `src/*.py`: OK.
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **531/531 PASS** (87 new since v1.6.0's 444: app-update checker, Obsidian/Notion exporters + DPAPI token contract, watchlist store/engine/bridge/packaging).
- Frontend `npm run typecheck` and `npm run build` PASS.
- Real WebView2 smoke: `mode:"real"`, `ready:true`, `version:"1.7.0"`, `configKeys:32`, `errors:[]`.
- Manual Windows QA approved before release.

## v1.6.0 - 2026-12-11 (Released)

Minor release: **Multi-Provider AI Profiles, Saved/Recent Models & DPAPI Vault**
(ADR 0009). One flat OpenAI-compatible endpoint becomes named Provider Profiles
across three native protocols, with write-only encrypted credentials.

### Added
- **Multi-provider AI profiles** (`src/ai_providers.py`, `src/config_manager.py` schema v2): OpenAI-compatible (OpenAI, NVIDIA NIM, OpenRouter, Ollama/LM Studio, custom), Anthropic (`x-api-key` + `anthropic-version`, top-level `system`, 8192 default `max_tokens`) and Google Gemini (`x-goog-api-key` header only — never `?key=`; `models/` prefix normalized). Every LLM path (summaries, visual planner, CJK/flowchart retries, Mermaid repair, test connection, Fetch Models) routes through a once-per-job `ResolvedProviderConfig` snapshot.
- **Saved & Recent Models**: pinned `(profile, model)` favorites plus a deduplicated newest-first history (max 20), recorded automatically on successful summaries and connection tests; one-click **AI Provider / Model Quick Switcher** (`AiModelSwitcher`) in New Batch and Manual Summarize, and a Saved & Recent list in Settings.
- **DPAPI credential vault** (`src/secret_vault.py`): API keys encrypted at rest in `data/secrets.dat` via Windows `crypt32.CryptProtectData` (stdlib `ctypes`, zero new dependencies); write-only bridge contract — the frontend only ever receives `api_key_status` (`configured`/`missing`/`locked_other_pc`) and a 4-character `api_key_hint` (`sk-p••••`), with Replace/Clear only and no Show/Hide. Legacy v1 plaintext keys auto-migrate to the vault on first load and are stripped from `config.json` permanently; `secret_safety` scrubbing now covers OpenRouter/Anthropic/Gemini/Groq/xAI/NVIDIA (`nvapi-`) shapes plus every stored/transient secret.

### Changed
- Config schema is now **22 keys** (`config_schema_version: 2`, `ai_profiles`, `ai_active_profile_id`, `ai_active_model`, `ai_saved_models`, `ai_recent_models`); templates and fresh installs ship a **blank default model** — Fetch Models populates the pick, and chat calls fail fast with an actionable message while no model is selected (model discovery works with `""`). Prompt Presets are unchanged.
- Moving the portable folder to another PC keeps all profiles/history; DPAPI keys report `locked_other_pc` and prompt for re-entry without losing settings.

### Portable artifact
- Release artifact: `dist/YTTranscript-v1.6.0-Portable-win64.zip` - **76,994,119 bytes** (73.4 MiB), `testzip()` clean, 287 entries, zero user state/dev files (`secrets.dat` excluded), `bin/yt-dlp.exe` included, `README.md` present (v1.6.0).
- SHA-256: `039b94153deb76a594ea025bf624c0d5e7ff4702980e9b03dafbf87c71520a78`
- Clean-room frozen smoke from the extracted ZIP: exit `0`, `mode:"real"`, `ready:true`, `version:"1.6.0"`, `presets:6`, `configKeys:22`, `errors:[]`, portable `data/webview/`, no `error.log`.
- Prior artifacts untouched: the v1.5.1, v1.5.0, v1.4.0, v1.3.2, v1.3.1, v1.3.0, v1.2.1, v1.2 and v1.1 ZIPs.

### Verification
- `py_compile` on all `src/*.py`: OK.
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **444/444 PASS** (56 new: DPAPI vault, schema-v2 migration, provider protocols/routing, bridge write-only contract, blank-model flows).
- Frontend `npm run typecheck` and `npm run build` PASS.
- Real WebView2 smoke: `mode:"real"`, `ready:true`, `version:"1.6.0"`, `configKeys:22`, `errors:[]`.

## v1.5.1 - 2026-12-07 (Released)

Security patch on top of v1.5.0, from a source-first review that applied the
Claude-BugHunter `hunt-llm-ai`/`hunt-xss` checklists and the security-audit
discipline to this repo's trust boundaries.

### Fixed
- **HTML Reader treated LLM output as trusted markup** (`src/html_exporter.py`). Raw HTML outside code fences is now escaped, so `<img onerror>`, `<svg onload>`, `<style>` and similar payloads render as inert text; rendered Markdown images are replaced by their alt text (`[image: …]`), removing the zero-click external beacon; `javascript:`/`vbscript:`/`data:` link targets are defused; and only `http(s)` source URLs become header links. (ASI09 / hunt-xss markdown-renderer class.)
- **`open_path` / `reveal_in_explorer` bypassed the output-root allowlist** (`src/ui_bridge.py`). Both now validate through `_validated_shell_path()` against `_allowed_shell_roots()`, matching `open_result_folder`; library files still open, arbitrary local executables do not.
- `web_app.py` argparse description no longer hard-codes an old version string.

### Portable artifact
- Release artifact: `dist/YTTranscript-v1.5.1-Portable-win64.zip` - **76,954,335 bytes** (73.4 MiB), `testzip()` clean, 287 entries, zero user state/dev files, `bin/yt-dlp.exe` included, `README.md` present (v1.5.1).
- SHA-256: `f034f639898280f470e8b36fd1d6528430478a13f0eb69c5a9536ce1b9879774`
- Clean-room frozen smoke from the extracted ZIP: exit `0`, `mode:"real"`, `ready:true`, `version:"1.5.1"`, `presets:6`, `configKeys:17`, `errors:[]`, portable `data/webview/`, no `error.log`.
- Prior artifacts untouched: the v1.5.0, v1.4.0, v1.3.2, v1.3.1, v1.3.0, v1.2.1, v1.2 and v1.1 ZIPs.

### Verification
- `py_compile` on all `src/*.py`: OK.
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **388/388 PASS** (4 new regression tests: hostile HTML payloads and shell path allowlist).
- Frontend `npm run typecheck` and `npm run build` PASS.
- Real WebView2 smoke: `mode:"real"`, `ready:true`, `version:"1.5.1"`, `configKeys:17`, `errors:[]`.

## v1.5.0 - 2026-12-07 (Released)

Minor release: **Editorial HTML Export, Studio Speed & Diagram Polish**. One
summary now becomes one self-contained offline `.html` reader, the Studio
resolves every diagram with a single batch call, exports are unified in one menu
(with a `.md` + `.html` + `.pdf` bundle), and the five v1.4.0 diagram visual-debt
items are fixed.

### Added
- `src/html_exporter.py`: `export_markdown_to_html(md_path, theme, destination=None, *, output_root=None)` returns an `HtmlExportResult` (`ok`, `path`, `message`). Output is one file with inline `<style>`/`<script>` only: `:root` + `[data-theme="dark"]` tokens, `prefers-color-scheme` default with `localStorage` persistence and a toggle, collapsible TOC from `##`/`###`, copy buttons, metadata header (title, channel, date, source URL, preset, export timestamp), and a print stylesheet that forces the light palette. Every Mermaid fence goes through `diagram_dispatcher.render_mermaid_editorial_svg` with paired Light/Dark inline SVG slots; unsupported types become a styled `<pre>`; `yt-flowchart-json` payloads render as vector diagrams with the preview/details chrome stripped. Zero external URLs except the video's own source link.
- `UiBridge.export_markdown_to_html(md_path, theme)` - validates through `library_index.read_document`, holds the single-job lock, emits `exporting_html` then `done`/`error`, and `library_updated`.
- `UiBridge.render_mermaid_editorial_batch(items, theme)` - order-preserving `{results: [{id, supported, skill, svg, width, height}]}`; one bad fence never fails the batch. `MarkdownView` issues exactly one batch call per document.
- `exporters.write_summary_bundle()` + `UiBridge.export_document_bundle(md_path, folder)` - writes `.md` + `.html` + `.pdf` into one validated folder and reports it through `result_dir`.
- `ai_export_html` config key (default **off**), auto-export hooks in `orchestration.run_post_download_ai` and `UiBridge._run_summary`, a Settings toggle, and a Studio **Export** menu (PDF / HTML / Markdown / Bundle), Rail quick exports and a `FlowchartCard` hover toolbar (Copy SVG / Save .svg / View Source).
- New suites: `tests/test_html_export.py`, `tests/test_diagram_suite_p4.py`, `tests/test_diagram_polish_v15.py`, `tests/test_release_parity.py`.

### Fixed
- **Quadrant labels** now fall back to nearest-first margin slots with hairline leaders instead of being dropped.
- **State-machine return edges** spanning multiple ranks route through outer gutters, so no connector crosses a state card.
- **Dark-theme gridlines** use 0.52 opacity instead of 0.35.
- **Density fallbacks:** sequences support up to 10 participants with a compact 6+ layout, and wide grouped `dp_integration` columns wrap into stacked rows within the editorial width budget.
- **ER polish:** long relationship verbs wrap/ellipsize inside the 64 px gutter; `+N more` reports the exact remainder.

### Changed
- App version bumped `1.4.0 -> 1.5.0` in `src/ui_bridge.py`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/lib/mockBridge.ts`, `scripts/package_portable.py` and the bridge/packaging tests. Config schema is now **17 keys**.

### Portable artifact
- Release artifact: `dist/YTTranscript-v1.5.0-Portable-win64.zip` - **76,953,778 bytes** (73.4 MiB), `testzip()` clean, 287 entries, zero user state/dev files, `bin/yt-dlp.exe` included, `README.md` present (v1.5.0).
- SHA-256: `1a55a18841b05e90961a8be4cddcc6a558468c6cfaca3116219202e85b253191`
- Clean-room frozen smoke from the extracted ZIP: exit `0`, `mode:"real"`, `ready:true`, `version:"1.5.0"`, `presets:6`, `configKeys:17`, `errors:[]`, portable `data/webview/`, no `error.log`.
- Prior artifacts untouched: the v1.4.0, v1.3.2, v1.3.1, v1.3.0, v1.2.1, v1.2 and v1.1 ZIPs.

### Verification
- `py_compile` on all `src/*.py`: OK.
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **384/384 PASS**.
- Frontend `npm run typecheck` and `npm run build` PASS.
- Real WebView2 smoke: `mode:"real"`, `ready:true`, `version:"1.5.0"`, `configKeys:17`, `errors:[]`.
- Golden corpus (18 skills + legacy flowchart + prose): identical diagram counts across the Studio batch, HTML (19 Light + 19 Dark slots, no fallback, no external assets) and PDF (19 editorial slots, 0 raster images).

## v1.4.0 - 2026-12-05 (Released)

Minor release: the offline editorial diagram suite is complete. Every summary
preset that asks for a diagram now renders deterministic, pure-Python vector SVG
in the Document Studio and in the PDF, with no Node, Deno, browser or network
dependency. Merged from `feat/editorial-diagram-suite-p3` into `main` with
`--no-ff` as merge commit `9ce31ef`; annotated tag `v1.4.0` on the version-bump
commit.

### Added
- **18-skill offline editorial vector diagram suite**, across six families:
  - **Flow:** `flowchart`, `architecture`, `swimlane`, `dp_integration`, `process`, `procedure_chart`
  - **Hierarchy & Radial:** `tree`, `concept_map`, `fishbone`, `treemap`
  - **Structural & Cyclic:** `layer_stack`, `flywheel`
  - **Interaction & Lifecycle:** `sequence`, `state_machine`
  - **Relational Schema:** `er_schema`
  - **Quantitative Axis & Matrix:** `xy_chart`, `line_chart`, `quadrant`
- `src/editorial_svg.py` shared primitives (theme tokens, text measurement, explicit polygon arrowheads, rounded orthogonal paths, label pills, editorial headers) and the per-family modules `diagram_family_flow`, `diagram_family_hierarchy`, `diagram_family_structural`, `diagram_family_interaction`, `diagram_family_schema`, `diagram_family_quant`.
- Transcript-aware **visual planner** plus selective per-skill prompt injection for the `exhaustive` and `study` presets (`BUILTIN_PROMPTS_VERSION = 7`). Summaries emit standard Mermaid with a `%% editorial: <skill>` directive, so the `.md` stays portable to Obsidian and GitHub.
- `src/diagram_dispatcher.py` render seam shared by `UiBridge.render_mermaid_editorial` and `pdf_exporter`, including `line_chart` vs `xy_chart` inference for a bare `xychart-beta` block.

### Changed
- **MuPDF vector-native PDF export.** Editorial diagrams are placed inline in their own section as true vector art (0 raster images, selectable text) through a reserved single-cell table slot plus `show_pdf_page`; the heading and diagram share one atomic row so a heading can never be stranded above a diagram on the next page. Font subsetting keeps a multi-diagram summary around 100-115 KB.
- **Studio/PDF parity.** PDF export now infers editorial diagrams exactly like the Document Studio, so existing saved `.md` flowcharts upgrade to vector on load/export and fall back to Mermaid only when the block cannot be parsed or its type is unsupported (`gantt`, `gitGraph`, `journey`, `pie`, `classDiagram`).
- Family 1 layout polish: non-overlapping packed `subgraph` zones, true lane-constrained swimlanes, and a 2-row serpentine wrap for wide `process` strips.
- App version bumped `1.3.2 -> 1.4.0` in `src/ui_bridge.py`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/lib/mockBridge.ts`, `scripts/package_portable.py` and the bridge/packaging tests.

### Portable artifact
- Release artifact: `dist/YTTranscript-v1.4.0-Portable-win64.zip` - **76,929,795 bytes** (73.4 MiB), `testzip()` clean, 287 entries, zero user state/dev files, `bin/yt-dlp.exe` included, `README.md` present.
- SHA-256: `4fa7b20e4b8e4036632241c5c8236bb099e8ecc933e3ccbc85b0340a023d8d6c`
- Clean-room frozen smoke from the extracted ZIP: exit `0`, `mode:"real"`, `ready:true`, `version:"1.4.0"`, `presets:6`, `errors:[]`, portable `data/webview/`, no `error.log`.
- Bundle audit: `editorial_svg`, `diagram_skills`, `diagram_dispatcher`, `mermaid_to_flowchart`, `flowchart_render`, `flowchart_spec` and all six `diagram_family_*` modules are present in the embedded PYZ, and `_internal/frontend/dist` is the 1.4.0 build (no `YTTranscript.spec` change was needed).
- Prior artifacts untouched: the v1.3.1, v1.3.0, v1.2.1, v1.2 and v1.1 ZIPs.

### Verification
- `py_compile` on all `src/*.py`: OK.
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **348/348 PASS**.
- Frontend `npm run typecheck` and `npm run build` PASS.
- Real WebView2 smoke: `mode:"real"`, `ready:true`, `version:"1.4.0"`, `errors:[]`.
- 18-skill gallery (Light and Dark) converts through MuPDF with 0 raster images; a 6-skill Exhaustive summary exports as 5 pages / ~112 KB / 0 `fetch_mermaid_png` calls.

## v1.3.2 — 2026-12-04 (Released as part of v1.4.0)

Patch on top of v1.3.1: the working orbit ring is now unmistakably visible and always tracks the step that is actually working, and the sidebar brand lockup shows the live app version. Shipped as part of v1.4.0 on `main`.

### Fixed
- **Ring was easy to miss and sometimes on the wrong step.** The orbit only rendered when the stage-to-stepper index happened to line up: a summary batch lit `Export PDF` while `AI Summarize` was running and dropped the ring entirely during the real PDF export (`exporting_pdf` mapped to index 3 in a 3-step stepper). Each job type now has its own `stage -> step` map (`DOWNLOAD_STAGE_INDEX`, `SUMMARY_STAGE_INDEX`) covering every stage the bridge emits, and a per-video `stage: "done"` event no longer completes the whole stepper mid-batch.
- **Working state now requires agreement.** The ring animates only when `job.status === "running"` and `job.paused` is false, so the paused toggle can never leave a spinning ring behind.

### Changed
- **Neon green, high-visibility ring.** Dark theme: `#39ff14` arc at `2.5px` with `drop-shadow(0 0 4px rgba(57, 255, 20, 0.7))` over a `rgba(57, 255, 20, 0.22)` track. Light theme: `#00d936` arc at `2.5px` with `drop-shadow(0 0 3px rgba(0, 217, 54, 0.55))` over a `rgba(0, 217, 54, 0.22)` track.
- **Geometry rebuilt around a 32% arc.** Viewport, `r` and the dash pattern are derived so the painted arc is exactly 32% of `2 * PI * r` (34.87px of 116.24px), the stroke stays a true 2.5px, and the glow can paint outside the SVG (`overflow: visible`) without clipping.
- **Spin is a plain `1s linear infinite` rotation** with `transform-origin: 50% 50%` on the SVG; `prefers-reduced-motion: reduce` still swaps rotation for a 2.4s opacity pulse.

### Added
- **Live version badge beside "YT Studio"** in the sidebar, rendered from `bootstrap.version` (the `UiBridge.VERSION` payload) so future releases update automatically; no hardcoded frontend string.
- App version bumped `1.3.1 -> 1.3.2` in `src/ui_bridge.py`, `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/lib/mockBridge.ts`, `scripts/package_portable.py` and the bridge/packaging tests.

### Verification
- `py_compile` on all `src/*.py`: OK. `py -3.12 -m unittest discover -s tests -p "test*.py"`: **230/230 PASS**.
- Frontend `npm run typecheck` and `npm run build` PASS.
- Headless Edge (Vite + MockBridge, 1280x820), ring measured on every download stage: 40px ring around the 32px circle, centre delta `0`, arc fraction `0.32`, stroke `2.5px`/round, light `rgb(0, 217, 54)` / dark `rgb(57, 255, 20)`, glow `drop-shadow(...)`, no clipped overflow ancestor, ring `opacity: 0` when paused/done, `1s` rotation confirmed by sampled transform matrices, reduced-motion pulse with `transform: none`.
- Stage contract check: every stage emitted by `ui_bridge.py` for `download` and `summary` jobs has a mapping in `LivePipeline.tsx`.

## v1.3.1 — 2026-12-04 (Released)

Patch release on top of v1.3.0: the active Live Pipeline step now carries a subtle animated outer orbit ring, so long-running work visibly reads as active without disturbing the calm Light/Dark aesthetic. Purely visual — no backend, config-schema, dependency or packaging behaviour changes. Merged from `feat/ui-working-ring-polish` into `main` as merge commit `17e45d5`; annotated tag `v1.3.1`.

### Added
- Reusable **`WorkingOrbitRing`** component: a `+8px` concentric SVG around the 32px step circle, a 16% terracotta track, a 30% circumference arc in a lighter accent tint, 2px round caps, `1.2s linear infinite` rotation and a `200ms` opacity fade.
- The orbit runs only on the current step while `job.status === "running"`; paused, cancelled, completed and errored states fade it out. The inner circle, icon and number stay stationary, and the ring is absolutely positioned with `pointer-events-none`, so there is zero layout shift.
- Light/Dark `--working-orbit-*` tokens: Light base `#bf4520`, Dark base `#d97757`, arc mixed toward white, and a gentle opacity pulse fallback under `prefers-reduced-motion: reduce`.

### Verification
- `py_compile` on all `src/*.py`: OK.
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **230/230 PASS**.
- Frontend: `npm run typecheck` and `npm run build` PASS.
- Headless Edge at 1280×820 in Light, Dark and reduced-motion: concentric (centre delta `0`), 40px ring around the 32px circle, no clipping, inner circle rect unchanged while running/paused/done, and ring opacity `0` after pause/done.

## v1.3.0 — 2026-12-04 (Released)

Feature release on top of v1.2.1: the **Editorial Flowchart Engine** turns a video transcript into validated `yt-flowchart-json` diagrams, renders them as deterministic Light/Dark editorial SVGs in the Studio, and exports them as direct vector PDFs, standalone SVGs or a self-contained HTML page. Summaries are still one portable `.md` file, now with a zero-plugin Obsidian Mermaid preview above the collapsed JSON source. Released on `main` as merge commit `3876f91`, annotated tag `v1.3.0`; v1.2.1/v1.2/v1.1 tags and ZIPs remain untouched.

### Added
- **Editorial Flowchart preset** (`flowchart`, file tag `Flowchart`) with a strict Flowchart JSON v1 schema (`yt-flowchart-json` fence): 1–2 diagrams, 4–9 nodes each, at most 2 focal nodes, semantic kinds, real decisions/branches/loops. Map/reduce phases stay plain text; only the final synthesis emits JSON, with exactly one targeted retry for malformed output or CJK drift.
- **Deterministic editorial SVG engine** (pure Python + PyMuPDF text measurement): paper/ink/accent tokens baked in, explicit arrow polygons, orthogonal routing, chamfered decisions, light/dark themes, and auto-orientation that flips wide `LR` ribbons to `TD` (>5 ranks, >1250 px, or >1050 px with aspect >2.4) while compact 3–5 stage rows stay horizontal.
- **Document Studio viewer upgrades:** live theme-synced SVG cards, **Fit / 100%** zoom, **Copy JSON**, **Export SVG** and self-contained **Export HTML** alongside the existing PDF actions. Malformed payloads fall back to the raw JSON with a subtle notice.
- **Direct vector SVG-to-PDF export:** `convert_to_pdf()` + `show_pdf_page(keep_proportion=True)` on one page per diagram, with automatic **A4 Portrait / Landscape** selection (aspect > 1.35 → landscape), selectable text and zero raster images (~198–203 KB per 9-node diagram vs the ~4.4 MB M1 Story probe).
- **Zero-plugin Obsidian hybrid `.md`:** `<!-- yt-flowchart-preview:start/end -->` Mermaid preview (`flowchart TD|LR`, kind-specific shapes, escaped labels, `classDef focal`, reserved/collision-safe node IDs) above `<details><summary>Flowchart Source (YT-Transcript)</summary>` with the canonical `yt-flowchart-json` fence. No `.svg` sidecars are written on summarize; manual **Export SVG** still writes `[Diagram N].svg` beside the `.md`.

### Changed
- App version is now **1.3.0** in the bridge, frontend package/lockfile, mock bridge, portable packager and packaging tests; the portable archive target is `YTTranscript-v1.3.0-Portable-win64.zip`.
- Built-in prompt version 6 (TD-first guidance; `LR` reserved for compact 3–5 stage flows). Unmodified `data/prompts.json` presets refresh; customized/user presets are preserved.
- Legacy Mermaid summaries and Markdown PDFs keep their previous rendering/export path unchanged; flowchart documents auto-detect through the `yt-flowchart-json` fence (legacy bare-fence, M3.5 image hybrid and M3.6 Mermaid hybrid all decode).

### Verification
- `py_compile` on all `src/*.py`: OK (17 files).
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **230/230 PASS**.
- Frontend: `npm run typecheck` and `npm run build` PASS (offline bundle, no new packages).
- Real WebView2 smoke probe (`py -3.12 src/web_app.py --smoke 4.5 --smoke-out smoke.json`): exit `0`, `{"mode":"real","ready":true,"version":"1.3.0","ytdlp":"2026.11.23","presets":6,"library":0,"configKeys":16,"errors":[]}`; no `error.log`.
- PDF spot checks: 9-node `TD` 1 page / 202,442 B portrait; compact `LR` 1 page / 198,659 B landscape; two-diagram hybrid 2 pages / 204,751 B (portrait + landscape, 0 raster images).
- Released: merged to `main` as `3876f91` and annotated tag `v1.3.0`.

## v1.2.1 — 2026-12-04 (Released)

Patch release on top of v1.2: original-caption resolution for auto-dubbed / multi-audio videos, plus a deterministic two-rule summary language policy. No UI, config-schema, dependency or packaging changes. Released from `fix/auto-dub-captions` into `main` as merge commit `cf02837` and annotated tag `v1.2.1`; the `v1.2` tag and its ZIP remain untouched.

### Fixed
- Auto-dubbed / multi-audio videos were skipped as `no original captions` because the metadata language (`en-US`) was compared against YouTube's base caption keys (`en`, `en-orig`) as exact strings. The original spoken language is now resolved from `info["language"]`, then from the original audio format's language, and caption keys are matched base-aware (legacy `iw`/`in`/`ji`/`jw`/`mo`/`tl` aliases mapped). Exactly one track is requested per video, plain automatic captions are never substituted when `*-orig` tracks exist, and `live_chat` is ignored.
- Caption failures are now reported separately and honestly: *no captions*, *track unavailable*, *HTTP 429 rate-limited*, and download errors no longer collapse into one message.
- English transcripts could be summarised in whatever language the model preferred (a free provider returned a fully Chinese summary for an `en-US` transcript). Summaries now follow exactly two rules: Indonesian originals → Bahasa Indonesia, every other original language → English, missing/unknown → English. Transcripts stay verbatim and are never translated.
- A predominantly-CJK summary triggers exactly one corrective retry for both targets; a second CJK response is kept with a single `[WARN]` — the retry loop is hard-bounded.
- Built-in presets bumped to prompt version 4 so unmodified `data/prompts.json` presets refresh with the language policy.

### Changed
- Removed the retired v1.1 CustomTkinter UI (`src/gui.py`), its worker classes and all Tk-only widget/geometry tests. Core backend tests that lived in the same files were kept.
- Dropped `customtkinter` from `requirements.txt`; `YTTranscript.spec` still excludes `tkinter`/`customtkinter` as a packaging guard.
- Added `docs/ROADMAP.md` (v1.3–v1.5 milestones), rewrote the root `AGENTS.md` for the PyWebView + React architecture, and added the Windows build/release workflow (`.github/workflows/release.yml`).
- Added `docs/adr/0006-output-language-policy.md` recording the two-rule language decision and its trade-offs.

### Verification
- `py -3.12 -m py_compile` on all `src/*.py`: OK (16 files).
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **132/132 PASS** (103 baseline + 18 caption-selection + 11 summary-language).
- `frontend`: `npm run typecheck` PASS.
- Live run on `H2nWsau3ItE`: detected `en-US`, selected `auto-orig` `en-orig` only, 392 cues → 36 paragraphs → 37,427 B Markdown; no `error.log`, no `Output/` or `data/archive.txt` writes.
- Live frozen `.exe` QA pass: `mode=real`, `ready=true`, `errors=[]`, portable `data/webview/` inside the app folder.
- Post-Tk-removal check (pre-release): `py_compile` OK; **103/103 PASS**; live `--smoke 3.0` probe `mode=real, ready=true, errors=[]`.
- Clean-room frozen smoke from a fresh `%TEMP%` extraction of the release ZIP: exit `0`, `{"mode":"real","ready":true,"version":"1.2.1","ytdlp":"2026.11.23","presets":5,"library":0,"configKeys":16,"errors":[]}`, portable `data/webview/EBWebView` created inside the folder, `error.log` absent.
- Release artifact: `dist/YTTranscript-v1.2.1-Portable-win64.zip` — **76,682,605 bytes**, `testzip()` clean, 287 entries, zero user state/dev files, `bin/yt-dlp.exe` included.
- SHA-256: `ff2c53cbb249a293b5b89e1ecfe63b100bf588157cd181b6c059cf93c3911856`
- Prior artifacts untouched: v1.2 ZIP **76,674,754 bytes** / `63a951f1c8bb21199781212d002886421edcc1f0cb2e70886c24925bf6e8e1dc`; v1.1 ZIP **73,177,722 bytes** / `c8cf84dcad9060e07ca2a4d97a20a17c9606d4882460a80642ea53e938bffbb3`.

## v1.2 — 2026-12-02 (Released)

Warm Editorial **PyWebView + React Studio** shell on top of the unchanged v1.1 portable backend. Released from `feat/v1.2-ui-studio` into `main` as annotated tag `v1.2`; tag `v1.1` and its ZIP remain untouched.

### Added
- PyWebView bridge (`src/ui_bridge.py`) exposing config, download queue, summaries, presets, library, PDF export, dialogs, clipboard and maintenance to the React frontend over `window.pywebview.api`; native window kept private as `_window`.
- React 18 + TypeScript + Vite + Tailwind Studio (`frontend/`) with warm editorial typography, **Dark default + one-click Light theme** persisted in `localStorage`.
- Master-Detail **Library rail** with channel/search filters, thumbnails, summaries and legacy v1.0 transcript discovery.
- Four views: **New Batch**, **Live Pipeline**, **Document Studio**, **Manual Summarize**, plus a grouped Settings modal (AI, Transcription & Archive, Presets, Engine & Appearance).
- Live four-stage pipeline stepper, counters, collapsible technical log, Pause/Resume/Cancel.
- **Open Result Folder** on job completion: finished download/summary/PDF jobs report `result_dir`/`result_path`, the pipeline shows a one-click folder button, and a dismissible completion banner keeps it one click away from any other view. The handler validates the target against `Output/` and session-picked roots.
- Offline Markdown + bundled Mermaid rendering in Document Studio; async single-file PDF re-export.
- Portable WebView2 profile at `data/webview/` inside the app folder.

### Changed
- `src/main.py` cut over to `web_app.run(argv)`; PyWebView's built-in local HTTP server serves the bundled `frontend/dist`. The v1.1 CustomTkinter app remains in source for tests only and is excluded from the package.
- PyInstaller spec bundles the React Studio, PyWebView/pythonnet/clr_loader, WebView2 native DLLs and fonts; excludes Tk/CustomTkinter.
- Portable packager writes a files-only v1.2 ZIP with a stricter hygiene audit and SHA-256 report.

### Verification
- `py -3.12 -m py_compile` on all `src/*.py`: OK (16 files).
- `py -3.12 -m unittest discover -s tests -p "test*.py"`: **122/122 PASS**, zero skips (97 v1.1 baseline + 25 v1.2 bridge/UI/packaging/result-folder tests).
- Frontend: `npm run typecheck` and `npm run build` PASS; `frontend/dist` 62 files / 5.21 MiB with zero CDN references.
- Clean-room frozen smoke from a fresh `%TEMP%` extraction of the release ZIP: exit `0`, `{"mode":"real","ready":true,"version":"1.2.0","ytdlp":"2026.11.23","presets":5,"library":0,"configKeys":16,"errors":[]}`, portable `data/webview/EBWebView` created inside the folder, `error.log` absent.
- Release artifact: `dist/YTTranscript-v1.2-Portable-win64.zip` — **76,674,754 bytes**, `testzip()` clean, 287 entries, zero user state/dev files.
- SHA-256: `63a951f1c8bb21199781212d002886421edcc1f0cb2e70886c24925bf6e8e1dc`
- v1.1 artifact untouched: `dist/YTTranscript-v1.1-Portable-win64.zip` — 73,177,722 bytes, SHA-256 `c8cf84dcad9060e07ca2a4d97a20a17c9606d4882460a80642ea53e938bffbb3`.

### Known limitation
- Live `mermaid.ink`/`kroki.io` PDF diagram fetches still require a network-enabled machine; client-side Mermaid in Document Studio is bundled and works offline. Diagram failures fall back to a styled code block and never fail the PDF.

## v1.1 — 2026-12-02 (Closed / Released)

Stable baseline on `main`, annotated tag `v1.1` at commit `c4116cd`.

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
