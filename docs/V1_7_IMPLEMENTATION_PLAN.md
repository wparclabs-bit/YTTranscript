# V1_7_IMPLEMENTATION_PLAN — YTTranscript v1.7.0 workflow suite

**Branch:** `feat/v1.7.0-workflow-suite` (from clean `main` @ `9be7551`, v1.6.0).
**Decision record:** [`adr/0010-v17-workflow-suite-updates-export-watchlist.md`](adr/0010-v17-workflow-suite-updates-export-watchlist.md).
**Baseline:** 444/444 backend tests at branch cut; **471/471** after Stage 1,
`npm run typecheck` + `npm run build` PASS, real smoke `mode:"real",
ready:true, version:"1.6.0", configKeys:24, errors:[]`.

Status markers: `[ ]` todo · `[IN PROGRESS]` · `[DONE]`.
One stage per session; update this file, `docs/PROGRESS.md`, `docs/HANDOFF.md`
and `docs/ARCHITECTURE.md` at every checkpoint. No version bump, tag or push
in any stage of this plan.

---

## Stage 1 — In-App Update Checker (Feature #5) — `[DONE]`

Architecture: ADR 0010 §1. GitHub Releases check only — never downloads or
executes an app binary; the existing yt-dlp updater in `src/updater.py` is
untouched (constants, URLs, SHA-256 flow and `log_error` behaviour frozen).

### Backend

- [x] `src/updater.py`: `APP_VERSION` mirror of canonical `1.6.0`,
  `APP_RELEASES_API_URL` (`wparclabs-bit/YTTranscript/releases/latest`),
  `APP_UPDATE_TIMEOUT = (5, 10)`, `parse_semver()`, `is_github_release_url()`,
  `AppUpdateResult` dataclass (`status`, `current_version`, `latest_version`,
  `release_url`, `release_notes_excerpt`, `published_at`, `checked_at`,
  `message`) + `to_dict()`, and `check_for_app_update(current_version=None)`
  that **never raises and never logs** (offline/403/429/malformed → `error`).
- [x] `src/config_manager.py`: `app_update_check_on_startup: True` and
  `app_update_dismissed_version: ""` in `DEFAULT_CONFIG` (+ bool coercion and
  dismissed-version validation in `normalize_config()`). Schema stays v2;
  config keys 22 → 24.

### Bridge

- [x] `src/ui_bridge.py`: `check_app_update(force=False)` →
  `{"ok", "data": AppUpdateResult}` (passes canonical `UiBridge.VERSION`);
  `dismiss_app_update(version)` persists `app_update_dismissed_version` and
  returns the safe config; `open_external_url` hardened (http(s) only, host
  required, no credentials/whitespace) while keeping its generic contract —
  GitHub-only enforcement lives on the validated app-release URL (ADR 0010 §1).

### Frontend

- [x] `frontend/src/lib/types.ts`: `app_update_check_on_startup`,
  `app_update_dismissed_version` on `Config`; `AppUpdateResult` /
  `AppUpdateStatus` types; `check_app_update` / `dismiss_app_update` on `Bridge`.
- [x] `frontend/src/lib/bridge.ts`: real-bridge calls for both methods.
- [x] `frontend/src/lib/mockData.ts` + `mockBridge.ts`: config defaults;
  mock checker (`force` → `update_available` v1.7.0 demo payload, otherwise
  `up_to_date`) and mock dismiss persisting to the mock config.
- [x] `frontend/src/views/SettingsModal.tsx` (Engine section): **App Updates**
  card — current app version, startup-check toggle (saved with Settings),
  **Check for Updates** button (loading/error/result states, `role="status"`),
  release-notes excerpt, and a "View GitHub release" action.
- [x] `frontend/src/App.tsx`: fire-and-forget startup check when enabled;
  non-intrusive dismissible update pill (bottom-centre) shown only for
  `update_available` with `latest_version != app_update_dismissed_version`;
  dismiss persists via the bridge.
- [x] `frontend/src/components/Rail.tsx`: subtle "vX.Y.Z available" pill under
  the version badge when an undismissed update exists (opens Settings → Engine).

### Tests & verification

- [x] `tests/test_app_update_checker.py` (mocked HTTP): up-to-date,
  update-available, numeric semver (`v1.10.0 > v1.6.0`), older-latest,
  offline/timeout, 429, malformed JSON/payload/tag, evil/spoofed release URL,
  draft/prerelease handling, config defaults/normalisation, bridge
  check/dismiss, URL allowlist guard, yt-dlp updater regression
  (`API_URL`/`TIMEOUT`/`fetch_latest_release` unchanged).
- [x] Update `tests/test_stage_v12_integration.py` expected bridge-method set.
- [x] Gates: `py_compile` all `src/*.py`;
  `py -3.12 -m unittest discover -s tests -p "test*.py"`;
  `cd frontend && npm run typecheck && npm run build`; real smoke probe —
  then mark Stage 1 `[DONE]` below with exact files + test count.

**Stage 1 completion notes (2026-12-11):**

- Files changed: `src/updater.py` (additive app-check section only — yt-dlp
  constants/flow byte-identical), `src/config_manager.py` (2 keys),
  `src/ui_bridge.py` (`check_app_update`, `dismiss_app_update`, hardened
  `open_external_url`), `frontend/src/lib/{types,bridge,mockBridge,mockData}.ts`,
  `frontend/src/views/SettingsModal.tsx`, `frontend/src/App.tsx`,
  `frontend/src/components/Rail.tsx`, `tests/test_app_update_checker.py` (new,
  27 tests), `tests/test_stage_v12_integration.py` (method set), ADR 0010,
  this plan, `ROADMAP.md`, `docs/PROGRESS.md`, `docs/HANDOFF.md`,
  `docs/ARCHITECTURE.md`, `AGENTS.md` §7.
- Verification: `py_compile` OK; **471/471** backend tests (444 + 27);
  `npm run typecheck` + `npm run build` PASS; real smoke
  `mode:"real", ready:true, version:"1.6.0", configKeys:24, errors:[]`, exit 0,
  no `error.log`.
- Deviation recorded in ADR 0010 §1: GitHub-only allowlist applies to the
  validated app-release URL; `open_external_url` stays generic http(s) for
  library/Markdown links (existing shipped behaviour + tests).
- Stage 2 must know: config now has 24 keys; `UiBridge.check_app_update`
  signature is exactly `(self, force)`; the job lock is deliberately *not*
  taken by the read-only checker; mock `check_app_update(force=True)` demos
  `update_available` v1.7.0 while the startup check reports up-to-date.

---

## Stage 2 — Obsidian Vault & Notion Export (Feature #4) — `[ ]`

Architecture: ADR 0010 §2. Not started; do not implement before Stage 1 ships.

- [ ] Decide vault layout: one `.md` per summary with YAML frontmatter
  (title/channel/date/source/preset/tags/backlinks) + asset copy (thumbnail,
  diagram sidecars); preview-before-write listing.
- [ ] `src/obsidian_exporter.py` (new) behind the single-job lock with
  output-root validation and atomic writes; bridge `export_*` methods.
- [ ] Notion token in DPAPI vault only (reserved entry id, write-only,
  4-char hint, statuses; scrubbed from every log/event). No token in
  `config.json`.
- [ ] Notion REST via existing `requests` (no new deps): page create from a
  summary document, sequential, soft-fail offline/rate-limited.
- [ ] Frontend: Export → Obsidian / Notion actions + Settings token control
  (replace/clear only, never shown), mock parity, tests.

Entry points for Session 2: `src/secret_vault.py` (`set_secret`,
`get_status_and_hint`, `list_active_secrets`), `src/exporters.py`
(`_fitted_path`, frontmatter helpers), `src/ui_bridge.py` job-lock export
pattern (`export_single_pdf` → `_run_export_pdf`), `frontend/src/lib/*` parity.

---

## Stage 3 — Watched Channels & YouTube Playlists Sync (Feature #2) — `[ ]`

Architecture: ADR 0010 §3. Not started.

- [ ] `data/watchlist.json` store (gitignored; ZIP-excluded via
  `scripts/package_portable.py` forbidden-file audits) holding sources +
  last-seen markers.
- [ ] Metadata-only `--flat-playlist` polling via external `bin/yt-dlp.exe`
  under the single-job lock, sequential, ≤10 new videos/run, diffed against
  `data/archive.txt`; downloads reuse the existing batch pipeline unchanged.
- [ ] Bridge + frontend watchlist management/sync views, mock parity, tests.

Entry points for Session 3: `src/ytdlp_engine.py` (flag building,
`CREATE_NO_WINDOW`, UTF-8), `src/config_manager.py` (`read_archive`),
`src/orchestration.py` (`JobController`), Stage 2's continuity docs.

---

## Security invariants (all stages)

- No auto-execution/install of downloaded binaries; app-update flow never
  downloads at all. yt-dlp SHA-256-verified replacement stays the only
  binary-update path, unchanged.
- Secrets: DPAPI vault only; write-only bridge contract; scrubbed logs
  (`error.log`, `log` events, `job_state`); `data/config.json`,
  `data/prompts.json`, `data/secrets.dat` never committed or zipped.
- Release URLs handed to the UI must pass the GitHub repo allowlist;
  `open_external_url` rejects non-http(s), credential-bearing and
  whitespace-bearing URLs.
- Offline frontend unchanged: zero CDN/runtime network for the UI itself;
  the checker/export/sync network calls are backend, bounded and opt-in.
- Single-job lock for every write/download/export/sync job; anti-429 caps
  (sequential, 10/run, archive skip, sleeps, cooldowns) unchanged.
- Portable storage only (`app_root()`); no `%APPDATA%`/registry writes;
  `error.log` stays lazy, sanitized, deduped — the update checker writes
  nothing to it.
- Released tags `v1.6.0` … `v1.1` and their ZIPs are immutable.

## Release (after Stage 3, separate approval)

Mandatory chain per `ROADMAP.md`: frontend build → PyInstaller
(`YTTranscript.spec`) → `scripts/package_portable.py` → clean-room frozen
smoke (`--smoke 4.5 --smoke-out`, exit 0, `mode:"real"`, `ready:true`,
release version, `errors:[]`, no `error.log`) → record ZIP size + SHA-256 in
`CHANGELOG.md` → merge/tag/push only with explicit approval.
