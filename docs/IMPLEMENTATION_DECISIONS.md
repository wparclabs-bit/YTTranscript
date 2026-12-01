# Implementation Decisions

Source-of-truth architecture: [`portable_windows_11_youtube_transcript_downloader_prd.md`](portable_windows_11_youtube_transcript_downloader_prd.md) (v1.0) and [`PRD_v1.1_AI_Summary.md`](PRD_v1.1_AI_Summary.md) (v1.1, closed).
Build plan: [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md).
Progress: [`PROGRESS.md`](PROGRESS.md). Release record: [`../CHANGELOG.md`](../CHANGELOG.md). v1.2 baseline: [`V1_2_UI_INVENTORY.md`](V1_2_UI_INVENTORY.md).

This file records every decision resolved during the five review rounds. It exists so the PRD can stay frozen as the specification while implementation refines it. If a decision here conflicts with PRD text, **this file wins for implementation** — the conflict is intentional and documented.

---

## Round 1 — foundation

| # | Decision |
|---|---|
| 1 | Implement exactly **7 files**: `main.py` as entry point plus 6 modules (`config_manager`, `ytdlp_engine`, `caption_parser`, `exporters`, `updater`, `gui`). |
| 2 | Build in dependency order: `config_manager` → `ytdlp_engine` → `caption_parser` → `exporters` → `updater` → `gui` → `main`. Verify syntax and imports after each (AGENTS.md §1). |
| 4 | Pass **both** `--sleep-requests 1.5` and `--sleep-subtitles 5` on every `yt-dlp.exe` invocation, satisfying the AGENTS.md guardrail literally. |
| 5 | Graceful fallbacks: today's date for missing `upload_date`; `https://i.ytimg.com/vi/{id}/hqdefault.jpg` for missing `thumbnail`; omit `duration` from frontmatter. Skip a video only when no original-language track exists. |
| 6 | Pass `--cookies "<path>"` on all engine calls when configured and the file exists; log and continue if missing. |
| 7 | Provision `customtkinter` and the official `bin/yt-dlp.exe` during Stage 0 so import checks and a smoke test are possible. |
| 3 (refined) | Base folder is `YTTranscript`; see Round 2 Q1. |

## Round 2 — structure and runtime behavior

| # | Decision |
|---|---|
| 1 | The **deliverable is one folder** named `YTTranscript` that can be copied, moved, zipped, or emailed. `YTTranscript.exe` sits at its root; `bin/`, `data/`, `Output/` are subfolders as the PRD describes. The folder name is a distribution convention, never a hardcoded path. |
| 2 | **Deferred pause:** clicking Pause during metadata fetch or caption download sets a flag; the current video finishes safely, then the worker pauses before starting the next one, resuming any remaining cooldown. |
| 3 | **One** subtitle request per video using `--sub-format json3/vtt`; parser prefers `.json3` if both appear. Fewer requests is better for anti-429. |
| 4 | **Atomic overwrite** on output collision: write `.tmp`, then `os.replace`. |
| 5 | When `use_archive = false`, successful IDs are **still appended** to `data/archive.txt` — disabling the skip is not erasing history. |
| 6 | A batch **snapshots its settings at Start** (cooldown range, `strip_non_speech`, `paragraph_pause_sec`, cookies, `use_archive`, `output_dir`, cap 10). Edits apply to the next batch. |

## Round 3 — edge cases and safety

| # | Decision |
|---|---|
| 1 | Dev repo stays unchanged: `src/`, `docs/`, `AGENTS.md` at the project root. Packaged `dist/YTTranscript/` contains only `YTTranscript.exe`, `bin/`, `data/`, `Output/`, `assets/fonts/`. |
| 2 | **Thumbnails are best-effort:** if download fails, still export the transcript (originally `.md`/`.txt`/`.srt`; superseded by Round 7), log a warning, and omit the `![Thumbnail]` line. A failed thumbnail never loses a transcript and never blocks the archive append. |
| 3 | **Chapters fully cover the video:** treat them as `[chapter.start_time, next_chapter.start_time)`, first starting at `0`, last running to video end. No "unchaptered" bucket. |
| 4 | Clamp inverted cooldown settings (`min > max`) with a warning. **Hard-cap at 10 regardless of config** — AGENTS.md calls this non-negotiable. |
| 5 | Input resolution order: **dedupe IDs (first-seen order) → expand playlists in place → archive filter → cap 10**. Malformed IDs are skipped and logged. |
| 6 | Verify the initially downloaded `bin/yt-dlp.exe` against the official published `SHA2-256SUMS`, using the same check the updater will use later. |

## Round 4 — design system (taste-skill)

| # | Decision |
|---|---|
| 1 | Use [`taste-skill`](https://github.com/Leonxlnx/taste-skill) as a **design spec**: run its `software` dealers, build a static HTML mock of both tabs, run `copy-lint` / `consistency.mjs` / `gate.mjs` until `GATE: PASS`, then port those exact tokens into `gui.py` and screenshot-check the real app. Node/Chrome are dev-only and never ship in `YTTranscript/`. |
| 2 | App is `software` kind: deal the first palette and pairing, never hand-pick by taste. Dark, technical, one accent, mono for timestamps/IDs, no violet or lavender. |
| 3 | Bundle small local `.ttf` fonts in `YTTranscript/assets/fonts/` to preserve the dealt pairing offline. (Distinct from per-channel `Output/{Channel}/assets/` used for thumbnails.) |
| 4 | **One primary action:** Start Batch is the only visually dominant button; Pause, Cancel, and Open Output Folder are quiet secondary controls. All required controls remain, grouped on an 8px grid with equal left/right edges. |
| 5 | Verify the real app with screenshots at ~1100×720 and 1440×900, reviewed against the taste checklist (contrast, equal edges, focus rings, hover/press feedback, no sparse/overlapping areas). |

## Round 5 — documentation-first

| # | Decision |
|---|---|
| 1 | `PROGRESS.md` lives at `docs/PROGRESS.md` only, with a pointer from root `AGENTS.md`. |
| 2 | Create **5 short ADRs** in `docs/adr/` (0001–0005). UI details like deferred pause go here, not in an ADR. |
| 3 | Keep the PRD's normative text frozen; add a short "Resolved decisions" header note pointing to this file. |
| 4 | Documentation batch = `docs/README.md`, `docs/PROGRESS.md`, `docs/IMPLEMENTATION_PLAN.md`, this file, 5 ADRs, PRD header note, `AGENTS.md` fix. No code or installs before it completes. |
| 5 | `PROGRESS.md` tracks status, date, files, verification, deviations, blockers, and a "Resume here" line; updated at every stage end and on interruption. |
| 6 | Sequencing: docs first, then Stage 0. |

---

## Round 6 — implementation details supplied at Stage 0 kickoff

| # | Decision |
|---|---|
| 1 | **Font registration:** in `main.py`, before initializing CustomTkinter, call `ctypes.windll.gdi32.AddFontResourceExW(str(path), 0x10, 0)` (`FR_PRIVATE = 0x10`) for every `assets/fonts/*.ttf`, resolving that folder via `app_root()`. Bundled fonts then render without a system install, staying portable. |
| 2 | **Caption file discovery:** in `ytdlp_engine.py`, locate the downloaded caption in `data/temp/{id}/` by glob — `*.json3` first, then `*.vtt` — because yt-dlp appends the language suffix to the filename automatically. |
| 3 | **Playlist discrimination:** pass `--no-playlist` for `watch?v=` URLs even when they carry an `&list=` parameter; only expand `/playlist?list=` and channel URLs with `--flat-playlist`. |

## Round 7 — post-release output simplification

| # | Decision |
|---|---|
| 1 | The app now writes **only one file per video**: `Output/{Channel}/{YYYY-MM-DD} - {Title}.md`. The `.txt` and `.srt` exports were removed — `render_text`, `render_srt` and `srt_time` were deleted from `exporters.py`, and `write_all()` no longer accepts the `cues` argument. |
| 2 | The best-effort `assets/{video_id}.jpg` thumbnail is retained because the Markdown file links to it. Archive append still happens once the `.md` is written, regardless of thumbnail success. |
| 3 | `README.md`, `IMPLEMENTATION_PLAN.md`, the PRD header note and the packaged ZIP were updated to match; the app was rebuilt and repackaged. |

## Round 8 — verbatim cues inside the Markdown file

| # | Decision |
|---|---|
| 1 | Keep the rich Clean Reader `.md` layout exactly as it was — no change to frontmatter, thumbnail link, TOC, description, chapter headings, or paragraph links. |
| 2 | Append a `## Verbatim Transcript` section to the same `.md`, containing one plain line per parsed cue in `[MM:SS] text` form, using the raw cue text (no non-speech stripping) so every original caption detail survives without a separate `.srt`. |
| 3 | `render_markdown()` accepts optional `cues`; `write_all()` takes the raw cues again and `gui.py` passes them. No `.txt`/`.srt` files are restored. |

## Minor decisions recorded as assumptions

These were surfaced during grilling and accepted as defaults; they are not ADR material.

- 429 detection: case-insensitive stderr match on `429` or `Too Many Requests`.
- SRT `end_sec = start_sec + duration_sec`.
- Markdown TOC slug: lowercase, strip punctuation, collapse spaces to `-` (so `00:00 — Introduction` → `0000--introduction`).
- A caption file that fails to parse is logged and the video skipped.
- Missing video description → omit the `## Description` section.
- Activity log is UI-only; `data/error.log` is the persisted record, in the exact PRD §3.2 format.
- Completion summary reports succeeded / skipped / failed counts.
- Window ~1100×720 minimum, dark theme.
- Missing or corrupt `config.json` is regenerated from defaults.
- `data/temp/{video_id}/` is cleaned after each video and at startup (crash leftovers).
- `__pycache__` and `.pyc` never ship in the packaged folder.
- PyInstaller command merges AGENTS.md §2 with PRD §9.2's `--collect-all customtkinter`.

---

## Traceability — decisions that refine PRD text

| PRD location | Refined by |
|---|---|
| §2.2 folder name `YT-Transcript-Portable/` | Round 2 Q1 → `YTTranscript` |
| §4.2 `CooldownWait → Paused` only | Round 2 Q2 → deferred pause from any state |
| §4.3 `--sleep-subtitles 5` only on subtitle call | Round 1 Q4 → on every call |
| §3.1 `paragraph_pause_sec` unused in §5.3 | read from config (Round 1 Q5 / plan) |
| §5.1 language detection | Round 3 Q5 unaffected; no wildcards/translations preserved |
| §6 thumbnail treated as required | Round 3 Q2 → best-effort |
| §7.1 wireframe control emphasis | Round 4 Q4 → one dominant action |
| §10 "6 modular files" but 7 listed | Round 1 Q1 → 7 files |


---

## v1.1 closure & v1.2 direction (2026-12-02)

| # | Decision |
|---|---|
| 1 | **Pure-Python PDF is final.** The approved pivot replaced Edge/headless printing with PyMuPDF `Story`/`Archive` and PNG-only Mermaid (`mermaid.ink` → `kroki.io` → styled code fallback). No browser harness, `mermaid.min.js`, or `--headless` may return to `src/`, tests, spec or packaging. |
| 2 | **Atomic diagram cards.** A caption and its diagram are composited into one PNG (full-width 480 pt canvas, white-border auto-trim, title banner burned in, `Matrix(2,2)`). This is the permanent fix for Story splitting captions; do not reintroduce a separate `<figcaption>` on PNG success. |
| 3 | **Tall diagrams scale, not shrink.** Tall `TD` flowcharts expand to 550 pt inside the card; the CSS cap is `max-height: 220mm` with `width: 100%`. Compact diagrams still share pages. |
| 4 | **v1.1 is frozen.** `main` and annotated tag `v1.1` point at `c4116cd`; the release ZIP is immutable (73,177,722 bytes, SHA-256 `c8cf84dc…bb3`). Release-closure and inventory commits are docs-only. |
| 5 | **No remote push by default.** `git remote -v` is empty; pushing `main`/`v1.1` is explicitly a user decision. |
| 6 | **v1.2 lives on `feat/v1.2-ui-studio`.** Branch cut from tag `v1.1`; `V1_2_UI_INVENTORY.md` is the zero-feature-loss baseline. The new PyWebView bridge must call the existing `src/` functions and preserve every v1.0/v1.1 guardrail. |
| 7 | **Node/WebView2 are dev/build-only.** React/npm and the installed WebView2 runtime are allowed for development; the shipped portable app must not require Node or bundle a browser engine. |
| 8 | **Docs-first v1.2.** Bridge design, then React scaffold, then parity tests and packaging; update `PROGRESS.md` at every stage and never modify `main`/tag `v1.1` from the v1.2 branch. |
