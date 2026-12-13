# Manual QA Checklist — Windows Portable

Use this checklist before **every** portable Windows release. It is the manual counterpart to the automated suite and covers the `v1.7.0` baseline, the `v1.8.0` Audio & Meeting Engine, the `v1.9.0` Phase C Live Recorder, and the `v1.10.0` UI/UX overhaul.

- **Branch used for this revision:** `feat/v1.10-ui-ux-overhaul` (release prep) -> `main`
- **App version string:** `1.10.0`; the clean-room smoke must report `version:"1.10.0"`.
- **Rule:** never print, paste into a ticket, or commit API keys, Notion tokens, or `data/secrets.dat`. Keys are write-only (DPAPI); only the 4-character hint may appear.
- **Result legend:** mark `[x]` only when the item's **PASS** statement is true. Record failures with the exact toast, log line, and file path.

Session record:

| Field | Value |
| --- | --- |
| Date / tester | |
| Commit | |
| Windows build | |
| Build type | dev (`py -3.12 src/main.py`) / frozen `YTTranscript.exe` |
| STT provider under test | Gemini / Speechmatics / Deepgram / AssemblyAI / Local Whisper |
| Result | PASS / FAIL (link notes) |

---

## 1. Pre-Flight Setup

### 1.1 Automated gate

- [ ] Backend suite is green: `py -3.12 -m unittest discover -s tests -p "test*.py"` → `OK` (859 tests).
- [ ] Frontend state tests are green: `cd frontend; npm test` → 90/90 pass (Node 22.18+ for built-in TypeScript test support).
- [ ] Typecheck and production bundle are green: `cd frontend; npm run typecheck; npm run build`.
- [ ] Working tree contains only the intended QA changes: `git status --porcelain` / `git diff --stat`.

### 1.2 Clean state

- [ ] `error.log` is absent before launch: `Remove-Item -LiteralPath .\error.log -ErrorAction SilentlyContinue`.
- [ ] Transient STT state is absent:
  ```powershell
  Remove-Item -Recurse -Force .\data\stt_checkpoints, .\data\audio_tmp -ErrorAction SilentlyContinue
  ```
- [ ] You are testing a **copy** of `data/` and `Output/` (or have a backup), so QA cannot destroy the maintainer's real profiles, keys, or archive.
- [ ] `data/config.json` has no secret-shaped values (see §4) before the run.

### 1.3 Launch

- [ ] Dev launch succeeds: `py -3.12 src\main.py` → window opens, library loads, no traceback in the console.
- [ ] Optional live smoke: `py -3.12 src\web_app.py --smoke 3.5` → exit `0`, `ready:true`, `errors:[]`.
- [ ] `error.log` still absent after a clean launch.

### 1.4 Fixtures

Prepare these outside the repo (e.g. `C:\QA\fixtures`):

| Fixture | Purpose | How to verify |
| --- | --- | --- |
| 1 public YouTube video with manual captions | Caption path, summary, PDF/HTML | `bin\yt-dlp.exe --list-subs <url>` shows manual subs |
| 1 YouTube playlist (2–3 videos) | Playlist expansion, archive skip, cooldown | Playlist URL loads in New Batch |
| 1 public YouTube video with **no** captions | No-caption fallback (QA-4) | `--list-subs` shows no subtitle rows |
| 1 unlisted/private YouTube URL | Gemini direct-URL failure → Path B | Signed-in browser sees it; API may not |
| 1 meeting audio, 5–10 min (MP3/M4A) | Meeting MoM, Deepgram, exports | Plays locally |
| 1 long audio, **>30 min or >18 MB** | Chunking, cancel, resume (QA-3) | File size/duration visible in Explorer |
| 2–3 participant names (e.g. `Budi, Sari, Andi`) | `meeting_mom` participant context | Used in QA-2 |
| A second mic/headset + a speaker/FxSound output | Phase C device matrix (QA-6) | Both appear in the Live Recorder pickers |
| A short local video/audio played through the default output | Loopback signal for QA-6 | The system meter moves while it plays |

---

## 2. Core Regression (`v1.7.0` Baseline)

### 2.1 YouTube single-video caption download

- [ ] **New Batch** → paste one captioned URL → badge shows `Detected: 1 / 10 max`.
- [ ] Enable **Auto-Summarize after download**, pick a preset, click **Start Batch**.
- [ ] Live Pipeline shows download → transcript → summary → PDF/HTML stages with no stuck spinner.
- [ ] Transcript and summary exist together in the event folder under `Output/`.
- [ ] The video ID appears exactly once in `data/archive.txt`.
- [ ] Re-running the same URL is skipped by the archive (no second download).

**PASS:** a complete transcript + summary + PDF/HTML for one video, archive updated once, no `error.log`.

### 2.2 YouTube playlist download

- [ ] Paste a playlist URL → **Start Batch**.
- [ ] Videos run **sequentially**, never in parallel; the batch hard cap is `10` new videos.
- [ ] Inter-video cooldown is visible and in the 45–75 s range.
- [ ] Already archived IDs are skipped without a network fetch.
- [ ] Cancel during the cooldown stops the queue cleanly (status `cancelled`, lock released).

**PASS:** playlist expands correctly, respects the cap/cooldown/archive, and cancel leaves no partial job lock.

### 2.3 AI Provider profile switching (1/2/3) — **no snap-back**

This is the regression fixed in this revision. The profile row selects the profile **for editing**; **Set Active** changes the provider used by jobs.

- [ ] Add three profiles with **+ Add Profile** (e.g. `OpenAI`, `Anthropic Claude`, `Google Gemini`). They appear as slots 1, 2, 3.
- [ ] Select slot 3 → click **Set Active** → the `Active` badge is on slot 3.
- [ ] Click the slot 1 row → the highlight moves to slot 1 and **stays there** (it must not jump back to slot 3).
- [ ] With slot 1 still selected, click **Save Profile** → selection stays on slot 1.
- [ ] With slot 1 still selected, save an API key (**Save Key**) → selection stays on slot 1; the profile shows `Configured · <hint>`.
- [ ] Click **Set Active** on slot 1 → the `Active` badge moves to slot 1; `data/config.json` contains `"ai_active_profile_id": "<slot-1-id>"`.
- [ ] Repeat 1 → 2 → 3 → 1; every switch persists after closing and reopening Settings.
- [ ] With three profiles, use the top-bar **AI Provider / Model** switcher → the same profile/model becomes active and Document Studio/New Batch use it.

**PASS:** selecting slot 1 never snaps back to slot 3; the saved active profile survives save, key save, modal reopen, and app restart.

### 2.4 Write-only provider key

- [ ] The key input is `type="password"` and clears immediately after a successful save.
- [ ] Reopening Settings shows only `Configured · <4-char hint>`; there is no way to reveal the key.
- [ ] `data/config.json` contains no `ai_api_key`, no `api_key`, and no secret-shaped value (§4).
- [ ] **Clear** (then **Confirm clear key**) flips the badge to `Missing Key` and jobs fail with an actionable message.
- [ ] A key encrypted on another Windows user/PC shows `Locked to another PC`; re-pasting the key recovers it without losing profile settings.

**PASS:** the key is never echoed, never persisted in JSON, and the locked state is actionable.

### 2.5 Prompt presets and `v7 → v8` migration

- [ ] Settings → **Prompt Presets** lists all built-ins, including **Minutes of Meeting (MoM)** (`meeting_mom`) and **Custom Prompt**.
- [ ] Edit a built-in preset (add a sentinel line like `QA SENTINEL 2026`) → **Save Prompt** → `data/prompts.json` marks it `"customized": true`.
- [ ] Back up `data/prompts.json`, set `"builtin_version": 7`, relaunch.
- [ ] The sentinel survives, the custom preset survives, `builtin_version` becomes `8`, and the new MoM preset appears without duplicating existing presets.
- [ ] **Reset Default** on an edited built-in restores the shipped prompt; **Reset All** keeps user-created presets.

**PASS:** unmodified built-ins refresh to v8, customized/user presets are preserved, and no duplicate IDs appear.

### 2.6 Watchlist

- [ ] **Watchlist** → paste a playlist/channel URL → the hint shows `Playlist detected` or `Channel detected`.
- [ ] Add the source and run **Check** (or **Check All**) → new-video count updates in the rail badge.
- [ ] Select videos → **Download & Summarize Selected** → the normal batch pipeline starts.
- [ ] **Mark as seen** removes the new badge but keeps the source.
- [ ] A forced HTTP 429 stops the check with the 429 message instead of tight-loop retrying.

**PASS:** metadata-only checks work, downloads route through the batch pipeline, and 429 is handled gracefully.

### 2.7 Library and Document Studio

- [ ] Search and channel filter narrow the rail list; MD/PDF badges match the files on disk.
- [ ] Open an item → **Summary** and **Transcript** tabs render Markdown, timestamps, and Mermaid/flowchart diagrams offline.
- [ ] **Export** menu: **Export PDF**, **Export HTML**, **Export Bundle**, **Export to Obsidian**, **Export to Notion** all succeed or show a clear actionable error.
- [ ] PDF has selectable text and vector diagrams (no rasterized Mermaid page).
- [ ] Light and dark themes both render without invisible text.

**PASS:** library discovery, document rendering, and all export targets work for a normal YouTube item.

### 2.8 Re-summarize

- [ ] Document Studio → **Re-summarize** → choose a preset different from the original → run.
- [ ] A second summary is produced beside the first, with the expected overwrite behavior.
- [ ] The original transcript is untouched and remains readable.

**PASS:** re-summarize creates a usable summary without corrupting the transcript.

### 2.9 Update checker

- [ ] Settings → **Engine & Appearance** → **Check for Updates** → `Up to date` or `Update available: vX.Y.Z`; no crash when offline.
- [ ] **View GitHub release** opens the release page in the default browser (no in-app download).
- [ ] Dismissing the update pill hides that version until a newer one ships.

**PASS:** update check is informative, offline-safe, and never installs anything automatically.

---

## 3. Audio & Meeting Engine (`v1.8.0` Suite)

### 3.1 Settings → Engine & Appearance → Audio Engine (ffmpeg)

- [ ] On a machine without the sidecar, the card shows `Audio Engine (ffmpeg)` + `Not Installed` + `ffmpeg not found`.
- [ ] Click **Download Audio Engine** → progress messages appear (`Requesting the audio engine download…`, then install progress); the app stays responsive.
- [ ] After install: badge `Installed`, the version and `bin/ffmpeg.exe` path are shown, and `bin\ffmpeg.exe` exists beside the app.
- [ ] **Reinstall** replaces the binary atomically; a failed download leaves the previous binary usable.
- [ ] `bin\ffprobe.exe` is **not** required or installed; duration comes from `ffmpeg -i`.

**PASS:** on-demand install works, status is accurate, and no `ffmpeg.exe` is expected in the repository or release ZIP.

### 3.2 Settings → Transcription & Archive → cloud STT

Test each provider: **Google Gemini**, **Speechmatics**, **Deepgram**, **AssemblyAI**.

- [ ] Provider dropdown switches the subtitle text, default model, region field (Speechmatics), and key badge without stale values.
- [ ] **Save Key** (write-only) → toast `STT API key saved securely`, badge `Configured · <hint>`, input clears.
- [ ] Open **Meetings & Media** immediately (no restart): **Pre-flight readiness** shows `Speech-to-text <provider>` + `Key ready`.
- [ ] Return to Settings, type a new key but do **not** click Save Key; click the footer **Save Settings** → toast `Settings and STT API key saved`, badge stays configured, readiness stays `Key ready`.
- [ ] **Replace** → new hint; **Clear** → **Confirm clear key** → badge `No key` and readiness `Key missing` without restart.
- [ ] **Test Connection** returns `✓ 200`/success for a valid key and a scrubbed failure for an invalid one.
- [ ] Gemini: enable **Reuse the Gemini AI key when no dedicated STT key is set** → badge `Reusing Gemini AI key`; a dedicated STT key takes precedence.
- [ ] Speechmatics: region `EU1/US1/AU1` is persisted and used in the request.
- [ ] Language **Indo–English (Code-Switch)** maps to `id_en`; changing it changes the transcript language behavior.
- [ ] No key value appears in `data/config.json`, `error.log`, toasts, or the activity log.

**PASS:** all four providers save/clear write-only keys through both paths, and readiness syncs immediately without restarting.

### QA-1 — Native media picker + Deepgram `nova-3`

Picker:

- [ ] Meetings & Media → **Choose Audio / Video File** opens a native Windows dialog.
- [ ] Press **Cancel** → dialog closes, **no error toast**, the file card stays empty, and the app remains usable.
- [ ] Reopen and choose a valid MP3/M4A → card shows name, size, and type; the title field prefills.
- [ ] Choosing an unsupported extension (e.g. `.txt`) is rejected with an actionable message and no job starts.

Deepgram:

- [ ] Settings → Transcription: provider **Deepgram**, language **Indo–English (Code-Switch)**, model override `nova-3` (or blank, which defaults to `nova-3`).
- [ ] Save the Deepgram key and run a 5–10 min meeting.
- [ ] Provider request returns **HTTP 200 OK** (visible in the activity log; the key must never be logged).
- [ ] Transcript uses `[MM:SS] **[Speaker N]**`; consecutive utterances from the same speaker are **merged**, not repeated as alternating `Speaker 1` lines.
- [ ] Speaker count matches the recording; no empty or duplicated labels at chunk boundaries.

**PASS:** Cancel is silent, valid picks start the job, and Deepgram receives `nova-3` + `id_en` with merged speakers.

### QA-2 — End-to-end Meeting MoM

- [ ] Meetings & Media → mode **Meeting (MoM)** → choose the 5–10 min meeting → title prefills.
- [ ] Participants: enter `Budi, Sari, Andi` (comma-separated) → **Transcribe & Summarize**.
- [ ] Pre-flight readiness was green before starting (STT key + ffmpeg as needed).
- [ ] Live Pipeline runs extract → transcribe → save → summarize → export; cancel is available throughout.
- [ ] Output lands in `Output\_Meetings\<YYYY-MM-DD>_<Title>\` with the transcript and summary together.
- [ ] Transcript frontmatter has `video_id: ""`, `caption_source: stt:<provider>`, `transcribed_via: <provider>`, and the participant context.
- [ ] The MoM summary references only the supplied participants (plus speaker labels); **no hallucinated names**.
- [ ] The item appears in the Library; Document Studio opens it; **Summary** and **Transcript** tabs render.
- [ ] **Re-summarize** writes the new summary to the **same event folder and stem** (no duplicate folder or `_2` title drift).
- [ ] **Export PDF**, **Export HTML**, **Export to Obsidian**, **Export to Notion** all work without a YouTube `video_id`.
- [ ] Obsidian note has valid YAML frontmatter and copied assets; Notion page is created under the configured parent.

**PASS:** a local meeting becomes a Library-native MoM document with correct participants and every export path works without `video_id`.

### QA-3 — Long media chunking, cancel, resume

Use the >30 min or >18 MB fixture with **Auto-delete temp audio** ON.

- [ ] The run logs multiple `Transcribing chunk N/M…` lines (M > 1) and offsets increase monotonically.
- [ ] During the run, `data\stt_checkpoints\*.json` contains one checkpoint per completed chunk and `data\audio_tmp\<workdir>\chunk_*.mp3` exists.
- [ ] Click **Cancel** in the Live Pipeline at a **chunk boundary**.
- [ ] Final job status is `cancelled`; the single-job lock is released (start another job successfully).
- [ ] The checkpoint file **remains** in `data\stt_checkpoints\` and the temp audio remains in `data\audio_tmp\`.
- [ ] No partial transcript is written for a cancel before the save stage (the log says the checkpoint/temp audio is kept for resume).
- [ ] Start the same file again → logs show resume-skipping of completed chunks (fewer `Transcribing chunk` calls).
- [ ] On successful completion: the checkpoint is deleted, `data\audio_tmp\<workdir>` is removed, and `data\stt_checkpoints` is empty.

**PASS:** chunking is bounded and offset-correct; cancel keeps resume state; resume completes and cleans up.

### QA-4 — YouTube no-caption dual-path fallback

**Path A (Gemini direct URL):**

- [ ] Provider `Google Gemini`, STT key configured, **Cookies path** empty, no-caption video.
- [ ] Run through New Batch with auto-transcribe enabled (Settings → Transcription → **Auto-transcribe YouTube videos without captions** ON).
- [ ] Log shows `Transcribing the public YouTube URL directly with Gemini…`; no audio download is needed.
- [ ] Transcript has `caption_source: stt:gemini` and a `[MM:SS]` speaker-labelled body.
- [ ] `data/archive.txt` gains the video ID only after the transcript is saved.

**Path B (audio-only download + STT):**

- [ ] Use a provider without a direct-URL path (e.g. Deepgram), or a private/unlisted URL that Gemini cannot fetch.
- [ ] Log shows the Path A warning and then `Downloading the original audio track…` followed by chunked STT.
- [ ] Transcript is saved normally; archive gains the ID only on full completion.
- [ ] Cancel mid-fallback → no transcript is written, `archive.txt` is **unchanged**, and checkpoint/temp audio remain for resume.
- [ ] A partial transcription warns that the archive was not updated; re-running resumes.

**Captioned videos bypass STT:**

- [ ] Download the captioned single video with the same STT provider configured.
- [ ] Logs contain no `Transcribing chunk` and no STT request; transcript `caption_source` is `manual`/`automatic`, not `stt:*`.
- [ ] Archive gains the ID once and the normal summary path runs.

**PASS:** Path A avoids downloads, Path B always saves a complete transcript, cancel/partial never poisons `archive.txt`, and captioned videos never call STT.

### QA-5 — Concurrency lock mutual exclusion

- [ ] Start a YouTube batch (2–3 videos) → while it runs, open Meetings & Media and click **Transcribe & Summarize**.
- [ ] The media job is rejected with `Another job is active (download)`; no second job starts and no second lock is taken.
- [ ] Start a media job → while it runs, click **Start Batch** in New Batch → rejected with `Another job is active (media)`.
- [ ] Cancel the running job → the lock releases and the other job type can start.
- [ ] Activity log shows exactly one `active_job` at a time; no interleaved download/STT stages.

**PASS:** the single `JobController` lock prevents every overlap in both directions and always releases on cancel/error.

---

## 3A. Live Recorder (`v1.9.0` Phase C)

Run these on the clean-room frozen app (§5) and repeat the device matrix on dev hardware.

### QA-6 — Live Recorder, privacy, dual-track capture and handoff

**Privacy / idle**
- [ ] Open **Meetings & Media → Live Recorder** and leave it idle for 30 s: no Windows microphone-in-use indicator, no stream, no `data/recordings/` files. Only device enumeration happens.
- [ ] Click **Test Audio (10s)** explicitly → levels move for ~10 s and stop (or press **Stop Test** earlier); no session files are written. In `System Audio Only` + Auto, the live card shows `Auto → <actual loopback name>` (e.g. the FxSound/Speakers twin of the current Windows output) and the System meter follows the audio actually playing to that output.
- [ ] Click **Import File** and back to **Live Recorder** while recording → timer/levels continue and the tab resumes (no reset, no lost event subscription).

**Device matrix**
- [ ] Dual Track with the built-in mic + default speaker/FxSound loopback → `Start Recording` succeeds and both meters show signal (play a local video for the system side).
- [ ] Test a **USB headset** (mic + output) and a **Bluetooth hands-free** profile if available; the device picker lists the WASAPI endpoints and the native channels/rate are shown.
- [ ] Test **Mic Only** and **System Audio Only**; the unused device picker hides and the other track is skipped in the transcript.
- [ ] **Refresh Devices** while the tab is open updates the list; an unplugged endpoint produces a clean error, not a crash.
- [ ] **Auto (Active Windows Output):** System audio defaults to Auto. With Auto selected, switch the Windows default output (Speakers ↔ FxSound ↔ headset) **without restarting the app**, then refresh / start again → Auto follows the new output (the Hz/ch caption and the captured system track/meter use the new twin). A manually picked concrete loopback stays unchanged when the default moves. If System stays silent in Auto, matching the Windows output (or picking the specific device) restores signal.
- [ ] Unplug/disable the concretely picked loopback, then **Refresh Devices** → the selection falls back to Auto instead of keeping a stale/silent pick.

**Recording lifecycle**
- [ ] Record ~90 s with a pause/resume: the timer excludes paused time, the segment count increases, and `data/recordings/<session>/manifest.json` ends with `status:"completed"`.
- [ ] Stop → the app does **not** start transcription automatically; the session appears in **Local recordings** and is selected in **Ready to transcribe**.
- [ ] The topbar **REC/PAUSED** pill is visible on New Batch, Watchlist, Document Studio and Settings; clicking it returns to Live Recorder with the live timer.
- [ ] Trigger the mic-silence detector (mute the mic for >5 s) → inline *"No microphone signal detected"* warning; unmute clears it.
- [ ] (If safely reproducible) lower free disk below 2 GB → warning; below 250 MB → graceful auto-stop with a completed session. Restore disk afterwards.

**Crash recovery**
- [ ] Start a recording, wait for audio, then kill `YTTranscript.exe` from Task Manager.
- [ ] Relaunch → the Meetings & Media badge and the crash-recovery banner list the interrupted session; **Recover** repairs the WAV/header and makes it transcribable; **Discard** requires a second click and removes it.
- [ ] Recover a session whose first segment was never rotated (crash within the first 60 s) → audio is present in the transcript.

**Transcription / handoff**
- [ ] Transcribe a dual-track session with a cloud diarizing provider → `You` for the microphone and `Remote` / `Remote 1..N` for the loopback; timestamps are chronological.
- [ ] Repeat with `whisper_local` → microphone `You`, loopback `Remote` (diarization warning), no vault access.
- [ ] A fully silent track is skipped (one STT call, informative warning); both tracks silent fails before any billable call.
- [ ] Remove/rename `binfmpeg.exe` in the clean-room copy → a short dual-track session still transcribes via the pure-Python fallback; a >18 MB passthrough attempt points to **Settings → Engine**.
- [ ] `whisper_local` without ffmpeg on a 48 kHz session fails fast with the `Settings → Engine` message; a 16 kHz mono session still works.
- [ ] Leave **Delete local recording after successful transcription** unchecked → the session remains with its `Transcribed` badge and output folder; check it on a re-run → the session folder is removed only after full success.
- [ ] Cancel a post-recording transcription from the panel/Live Pipeline → the local recording remains; a partial/failed job never deletes it.
- [ ] The produced `Output/_Meetings/<date>_<title>/Transcript/<title>.md` and optional MoM summary open in Document Studio, the Library and PDF/HTML export.
- [ ] **Ready to transcribe:** the **Summary preset** dropdown shows the full preset name without right-edge clipping at the panel width (check the longest preset name, e.g. Editorial Flowchart).

**PASS:** live audio is captured and transcribed locally on both tracks, crash recovery is reliable, the UI never opens a stream while idle or auto-transcribes on Stop, and no recording/user state leaks into the ZIP or `%APPDATA%`.

## 4. Post-QA Hygiene & Security Commands

Run from the repo root after closing the app. Every command must produce **no secret-shaped output**.

### 4.1 Runtime errors

```powershell
Test-Path .\error.log
```

- [ ] `False` when no intentional warning path was exercised. Cancel/partial and QA-4 Path A fallback legitimately emit `[WARN]` lines and therefore create the file; in that case open it and confirm every line is expected and scrubbed (no key, token, or full path to `secrets.dat`).

### 4.2 Secret scan (config / prompts / logs)

```powershell
Select-String -Path .\data\config.json, .\data\prompts.json `
  -Pattern '"ai_api_key"\s*:|"api_key"\s*:|"notion_token"\s*:|"stt_api_key"\s*:|sk-[A-Za-z0-9]{8,}|AIza[0-9A-Za-z_-]{10,}|ntn_[A-Za-z0-9]{10,}'
if (Test-Path .\error.log) {
  Select-String -Path .\error.log -Pattern 'sk-[A-Za-z0-9]{8,}|AIza[0-9A-Za-z_-]{10,}|ntn_[A-Za-z0-9]{10,}'
}
```

- [ ] No matches. (Only the 4-character hint such as `sk-B••••` may appear in UI/config-adjacent output.)
- [ ] `data\secrets.dat` exists after saving a key, is an encrypted DPAPI blob, and is never printed, copied into a report, or committed.

### 4.3 STT checkpoints and temp audio

```powershell
@(Get-ChildItem .\data\stt_checkpoints -File -ErrorAction SilentlyContinue).Count
@(Get-ChildItem .\data\audio_tmp -Recurse -File -ErrorAction SilentlyContinue).Count
```

- [ ] Both counts are `0` after all jobs complete with **Auto-delete temp audio** ON.
- [ ] After an intentional cancel/partial run, both may be non-zero; the resume run must return them to `0`.

### 4.4 Archive integrity

```powershell
(Get-Content .\data\archive.txt -ErrorAction SilentlyContinue | Where-Object { $_.Trim() }).Count
Sort-Object (Get-Content .\data\archive.txt -ErrorAction SilentlyContinue) | Group-Object | Where-Object Count -gt 1
```

- [ ] Count matches the number of fully completed downloads; the duplicate check returns no groups.
- [ ] Cancelled/partial videos are absent.

### 4.5 Portable paths

```powershell
Get-ChildItem .\data -Force | Select-Object Name
Get-ChildItem $env:APPDATA, $env:LOCALAPPDATA -Directory -Filter "*YTTranscript*" -ErrorAction SilentlyContinue
```

- [ ] `data\webview`, `data\config.json`, `data\prompts.json`, `data\archive.txt` (when used), and `error.log` (only on warn/error) live beside the app.
- [ ] The `%APPDATA%` / `%LOCALAPPDATA%` search returns nothing app-created.

---

## 5. Portable Release Clean-Room Smoke Test

Release engineer only; requires an explicit version bump and release approval.

### 5.1 Build and package

```powershell
cd frontend; npm run build; cd ..
py -3.12 -m PyInstaller --noconfirm --clean YTTranscript.spec
py -3.12 scripts/package_portable.py
```

- [ ] PyInstaller exits `0`; `dist\YTTranscript\YTTranscript.exe` exists.
- [ ] `package_portable.py` prints the ZIP byte size and SHA-256; record both in `CHANGELOG.md`.
- [ ] `docs/MANUAL_QA_CHECKLIST.md` is **not** copied into the portable folder (`docs` is a forbidden directory and only explicit files are assembled).

### 5.2 Extract outside the repo

```powershell
$root = "C:\QA\YTTranscript-cleanroom"
Remove-Item -Recurse -Force $root -ErrorAction SilentlyContinue
$zip = Get-ChildItem .\dist\YTTranscript-v*-Portable-win64.zip |
  Sort-Object LastWriteTime | Select-Object -Last 1
$zip | Select-Object Name, Length, LastWriteTime
Expand-Archive -LiteralPath $zip.FullName -DestinationPath $root
Get-ChildItem "$root\YTTranscript" -Force | Select-Object Name
```

- [ ] Exactly one freshly built ZIP is selected; its name carries the intended release version.
- [ ] Top level is `YTTranscript\` with `YTTranscript.exe`, `_internal\`, `bin\yt-dlp.exe`, `README.md`, plus empty `data\` / `Output\`.

### 5.3 Forbidden files and folders

```powershell
$app = "$root\YTTranscript"
Get-ChildItem $app -Recurse -File -Force |
  Where-Object { $_.Name -in @('ffmpeg.exe','ffprobe.exe','config.json','prompts.json','secrets.dat','error.log','archive.txt','watchlist.json') } |
  Select-Object FullName
Get-ChildItem $app -Recurse -Directory -Force |
  Where-Object { $_.Name -in @('audio_tmp','stt_checkpoints','webview','node_modules','docs','tests') } |
  Select-Object FullName
```

- [ ] Both commands return **no output**.
- [ ] `bin\ffmpeg.exe` and `bin\ffprobe.exe` are absent.
- [ ] `data\webview` and `data\temp` are absent before first launch.

### 5.4 Frozen runtime

- [ ] Launch `"$app\YTTranscript.exe"` from Explorer → app loads with no console window and no missing-asset error.
- [ ] The version shown in the rail matches the release version.
- [ ] Settings → **Engine & Appearance** → **Download Audio Engine** → `bin\ffmpeg.exe` appears **inside the extracted folder**.
- [ ] Run one quick transcription (short meeting clip) → transcript + summary land under the extracted folder's `Output\_Meetings\...`.
- [ ] `data\webview`, `data\config.json`, and `data\secrets.dat` (after saving a key) are created beside the `.exe`, not under `%TEMP%`, `%APPDATA%`, or the repo.
- [ ] Repeat the §4 secret scan against the extracted folder's `data\`; no matches.
- [ ] `error.log` is absent after the smoke run; if present, every line is scrubbed and the run fails QA.
- [ ] Close the app, re-launch once, and confirm settings/keys persist from the portable folder.

### 5.5 Frozen Live Recorder (`v1.9.0`)

- [ ] Launch the extracted app, open **Live Recorder**, and confirm `data\recordings\` appears beside the `.exe` only after the first explicit Record.
- [ ] Run the QA-6 dual-track + pause/resume + stop + transcribe flow once on the frozen app.
- [ ] Confirm `_internal\_portaudiowpatch*.pyd` exists in the extracted tree and the app never prompts for a separate PortAudio DLL.
- [ ] Confirm `_internal` contains **no** `numpy` directory and the extracted tree has no `bin\whisper\`, `data\models\`, `*.gguf`, `ggml-*.bin`, `*.wav`, `ffmpeg.exe`/`ffprobe.exe`, `config.json` or `secrets.dat`.
- [ ] Close the app mid-recording → relaunch shows the recovery banner; **Recover** produces a playable/transcribable session.

**PASS:** the frozen app captures and recovers live meetings self-contained beside the `.exe`, with no hardware-handle leak and no forbidden payload.

**PASS:** the frozen app runs entirely self-contained beside the `.exe`, installs ffmpeg on demand, completes a real transcription, and leaks no user state into the ZIP, `%APPDATA%`, or the repo.

---

## 8. v1.10 UI/UX Overhaul Visual QA

- [ ] **Radix Selects are never blank:** open Live Recorder (System audio shows `Auto (Active Windows Output)`), New Batch / Manual Summarize / Meetings & Media preset pickers, and every Settings dropdown - each shows a valid default label immediately, before any click; long labels truncate with `...` and never touch the chevron.
- [ ] **Select popup layering:** open a dropdown inside Settings (modal) - the popup renders above the modal surface in both Dark and Light, highlights in burnt-orange soft, and shows the accent check on the current item.
- [ ] **Themed checkbox:** the *Delete local recording after successful transcription* control is a dark themed box (burnt orange when checked), never a white native checkbox.
- [ ] **Fonts:** page titles and the Rail brand render in Doppio One at normal weight (no synthetic bold); body text is Fog Sans; timers/levels/logs stay JetBrains Mono with tabular figures.
- [ ] **Live Recorder above the fold (1280x820):** `Capture setup` and the top of `Local recordings` are both visible without resizing; mode segmented control is one row with one hint line; Dual Track shows Microphone and System audio side by side; Test Audio and Start Recording share the footer row.
- [ ] **Stop handoff:** record briefly, Stop - the new session appears selected in the right-hand Review & Transcribe panel beside the capture stage (no scroll hunt); the form fields are ready for title/participants/preset.
- [ ] **Library rename/delete:** in Document Studio, rename via the pencil (Enter saves, Escape cancels, empty title is rejected inline); delete via the two-step inline confirmation - the item disappears from the Rail, selection lands on the next item (or empty state), and unrelated items/files are untouched.
- [ ] **Settings modal:** all five sections load and save; the footer toggles `Unsaved changes` / `All changes saved` without shifting layout; only one solid primary CTA is active per section; keyboard closes with Escape and focus returns to the invoking control.
- [ ] **Small window:** at the 960x640 minimum size there is no horizontal overflow in Live Recorder, Document Studio or Settings.
- [ ] **Reduced motion:** with OS reduced-motion on, panel/toast entrances do not animate.


---

## Sign-off

- [ ] All sections above are checked or have an approved, documented exception.
- [ ] `CHANGELOG.md` records the ZIP size and SHA-256 (release only).
- [ ] No version bump, tag, or push without the maintainer's explicit approval.
