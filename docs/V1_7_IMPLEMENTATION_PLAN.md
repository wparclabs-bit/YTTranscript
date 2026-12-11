# V1_7_IMPLEMENTATION_PLAN — YTTranscript v1.7.0 workflow suite

**Branch:** `feat/v1.7.0-workflow-suite` (from clean `main` @ `9be7551`, v1.6.0).
**Decision record:** [`adr/0010-v17-workflow-suite-updates-export-watchlist.md`](adr/0010-v17-workflow-suite-updates-export-watchlist.md).
**Baseline:** 444/444 backend tests at branch cut; **471/471** after Stage 1;
**502/502** after Stage 2; **531/531** after Stage 3,
`npm run typecheck` + `npm run build` PASS, real
smoke `mode:"real", ready:true, version:"1.6.0", configKeys:32, errors:[]`
(30 schema-v2 config keys + the 2 write-only Notion token status fields in
the safe bootstrap payload). **All three stages are implemented and v1.7.0 is
released** (manual Windows QA approved; version bump, portable ZIP
77,058,977 B / SHA-256 `8877c012...57f69f3`, `--no-ff` merge, annotated tag
`v1.7.0`; push pending explicit approval).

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

## Stage 2 — Obsidian Vault & Notion Export (Feature #4) — `[DONE]`

Architecture: ADR 0010 §2. Zero new Python dependencies (`requests` + stdlib
only). Vault layout decided: one `.md` per summary at
`<vault>/<subfolder>/<stem>.md` with YAML frontmatter and assets copied to
`<vault>/<subfolder>/assets/` (no separate preview step — the one-click
export writes exactly that one note plus its referenced assets).

- [x] `src/obsidian_exporter.py` (new): `export_summary_to_obsidian()` →
  structured `ObsidianExportResult{ok, path, message, assets}` (never
  raises); frontmatter `title/channel/video_id/source_url/preset/
  exported_at/tags:[youtube, transcript-summary]` (summary header fields win
  over stale frontmatter); local image assets copied atomically and links
  rewritten to `assets/<name>`; missing vault/subfolder-traversal are
  structured errors. Bridge export validates the source against the library
  roots and runs under the single-job lock.
- [x] Notion token in DPAPI vault only: reserved entry `integration:notion`
  (`notion_exporter.NOTION_VAULT_KEY`), write-only bridge
  (`set_notion_token`/`clear_notion_token`); payloads carry only
  `notion_token_status` (`configured|missing|locked_other_pc`) +
  `notion_token_hint` (4-char prefix + `••••`, blank unless configured).
  No Show/Hide anywhere. `TOKEN_RE` now scrubs `ntn_`/`secret_`; the token
  joins `UiBridge._scrub` (secret cache refreshed on set/clear) and
  `orchestration.scrub` (via `list_active_secrets`).
- [x] `src/notion_exporter.py` (new): Notion REST (`Notion-Version:
  2022-06-28`, `(5, 15)` timeout, retry on 429/5xx + network errors mirroring
  `ai_providers.py`, fully scrubbed errors); markdown → blocks (H1–H3,
  paragraphs with bold/italic/code/link inline, lists, quotes, dividers,
  fenced code — `mermaid`/unknown languages become `plain text` code);
  rich-text split at 2000 chars, children batched at 100 (create with the
  first 100, `PATCH /blocks/{id}/children` for the rest); database parents
  discover their title property via `GET /databases/{id}`.
  `test_notion_connection(parent_id, parent_type, token)` verifies
  `GET /users/me` + parent accessibility and never raises.
- [x] Config (schema v2, 24 → 30 keys): `obsidian_vault_dir`,
  `obsidian_subfolder` (default `YTTranscript`), `obsidian_auto_export`,
  `notion_parent_id` (id/UUID/URL-normalized), `notion_parent_type`
  (`page|database`), `notion_auto_export`. `save_config`/`normalize_config`
  strip any `notion_token`/`notion_api_key` field; a stray settings-patch
  token is dropped (scrub-transient only, never stored or echoed).
- [x] Bridge (`src/ui_bridge.py`): `pick_obsidian_vault_dir()`,
  `export_summary_to_obsidian(summary_path)`, `set_notion_token(token)`,
  `clear_notion_token()`, `test_notion_connection(payload)`,
  `export_summary_to_notion(summary_path)` — exports are synchronous under
  the `summary` job lock so results (vault path / Notion `page_url`) return
  in the envelope; test-connection mirrors `test_ai_connection`
  (`{ok, message, status_code}` data, transient token accepted, never saved).
  Auto-export hooks: `orchestration.auto_export_after_summary()` used by
  `run_post_download_ai` and `UiBridge._run_summary` — failures warn only.
- [x] Frontend: Settings **Exports** section (`SettingsSection "exports"`):
  vault picker + subfolder + auto-export toggle; Notion parent ID + type,
  write-only token control (`Configured · ntn_••••` + Replace/Clear, NO
  Show/Hide), **Test Connection**, auto-export toggle. Document Studio
  Export menu gains **Export to Obsidian** / **Export to Notion** with toast
  feedback and a clickable Notion page link. Full mock parity.

**Stage 2 completion notes (2026-12-11):**

- Files changed: `src/{obsidian_exporter,notion_exporter}.py` (new),
  `src/{config_manager,secret_safety,orchestration,ui_bridge}.py`,
  `frontend/src/lib/{types,bridge,mockBridge,mockData}.ts`,
  `frontend/src/views/{SettingsModal,DocumentStudio}.tsx`,
  `tests/test_obsidian_exporter.py` (new, 7 tests),
  `tests/test_notion_exporter.py` (new, 24 tests),
  `tests/test_stage_v12_integration.py` (method set + signatures),
  `tests/test_stage_v12_bridge.py` (safe-config key set),
  `ROADMAP.md`, `docs/{V1_7_IMPLEMENTATION_PLAN,PROGRESS,HANDOFF,ARCHITECTURE}.md`.
- Verification: `py_compile` OK; **502/502** backend tests (471 + 31 new);
  `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real",
  ready:true, version:"1.6.0", configKeys:32, errors:[]`, exit 0, no
  `error.log`. Security invariant: sentinel Notion tokens (`ntn_`/`secret_`)
  asserted absent from every bridge payload, event, saved config and vault
  file on disk in the new tests. No version bump, tag or push.
- Stage 3 must know: config now has 30 schema keys (safe payload 32 with
  `notion_token_status`/`notion_token_hint`); vault entry id is exactly
  `integration:notion`; bridge export signatures are
  `export_summary_to_obsidian(self, summary_path)` /
  `export_summary_to_notion(self, summary_path)` (synchronous, job-locked,
  envelope `data` is the exporter result dict); `test_notion_connection`
  takes `*args/**kwargs` payload form like the AI test methods.
  `orchestration.auto_export_after_summary` is the shared warn-only hook.

---

## Stage 3 — Watched Channels & YouTube Playlists Sync (Feature #2) — `[DONE]`

Architecture: ADR 0010 §3. Final feature stage for v1.7.0.

- [x] `data/watchlist.json` store (gitignored; ZIP-excluded via
  `scripts/package_portable.py` forbidden-file audits) holding sources +
  last-seen markers (`src/watchlist_manager.py`, schema
  `{version: 1, items: [...]}` with `id|label|url|kind|max_items|enabled|
  last_checked_at|last_new_count|dismissed_video_ids|new_videos`; atomic
  saves via `config_manager.atomic_write_text`; corrupt/misshapen files fall
  back to an empty store and loading never creates the file).
- [x] Metadata-only listing in `src/ytdlp_engine.py`
  (`list_watch_source`: `--flat-playlist --dump-single-json
  --playlist-end <1–100>` through `base_args`, so the configured cookies
  file is honored for private/unlisted sources; `parse_flat_playlist` for
  playlist and channel payloads). Sync runs sequentially under the
  `sync` job lock, diffs against `data/archive.txt` + per-item
  `dismissed_video_ids`, halts the sweep on HTTP 429; downloads reuse
  `start_download_batch` unchanged (frontend selection capped at
  `max_batch_size` with a visible counter, unselected videos stay listed).
- [x] Bridge (`list_watchlist`, `add_watch_item`, `update_watch_item`,
  `delete_watch_item`, `dismiss_watch_videos`, `sync_watchlist(item_id?)`;
  state also in `get_bootstrap()` as `watchlist`/`watchlist_new_count` and
  pushed via `watchlist_updated` events) + frontend Watchlist view, Rail
  nav item with unseen-count badge, full mock parity (`?demo=watchlist`),
  tests.

**Stage 3 completion notes (2026-12-11):**

- Files changed: `src/watchlist_manager.py` (new), `src/ytdlp_engine.py`
  (additive listing section), `src/ui_bridge.py` (bootstrap keys + 6
  methods + `syncing_watchlist` stage label), `.gitignore` +
  `scripts/package_portable.py` (`watchlist.json` excluded alongside
  `secrets.dat`), `frontend/src/lib/{types,bridge,mockBridge,mockData}.ts`,
  `frontend/src/views/Watchlist.tsx` (new),
  `frontend/src/components/Rail.tsx`, `frontend/src/App.tsx`,
  `tests/test_watchlist_manager.py` (new, 29 tests),
  `tests/test_stage_v12_integration.py` (method set + signatures),
  `ROADMAP.md`, `docs/{V1_7_IMPLEMENTATION_PLAN,PROGRESS,HANDOFF,ARCHITECTURE}.md`,
  `README.md`, `AGENTS.md` §7.
- Verification: `py_compile` OK; **531/531** backend tests (502 + 29 new);
  `npm run typecheck` + `npm run build` PASS; real smoke `mode:"real",
  ready:true, version:"1.6.0", configKeys:32, errors:[]`, exit 0, no
  `error.log`, and no `data/watchlist.json` created by the read-only
  bootstrap. Packaging exclusion verified for both `watchlist.json` and
  `secrets.dat` (`.gitignore` + `FORBIDDEN_FILES` + `audit_zip`).
- Secure-by-default details: sync never downloads media/captions; the
  configured cookies file is passed only when it exists (`base_args`);
  unseen videos persist in the store so the Rail badge survives restarts;
  queueing selected videos marks them dismissed only after the batch
  starts successfully (the archive is the second line of defence).
- **v1.7.0 released.** Manual Windows QA approved, then the v1.6.0 release
  chain was mirrored exactly: version bump to 1.7.0 (`c862f1e`), full gates
  (531/531, typecheck/build, clean-room frozen smoke), portable ZIP
  77,058,977 B / SHA-256 `8877c0124e17e655920f05d672e34ffc52cda595ca644fc1985f352bc57f69f3`
  recorded in `CHANGELOG.md`, `--no-ff` merge to `main`, annotated tag
  `v1.7.0` on the merge commit. Push pending explicit approval.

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
