# v1.7 workflow suite: app updates, Obsidian/Notion export, watchlist sync

Status: accepted — staged implementation on `feat/v1.7.0-workflow-suite`
(Stage 1 implemented in this cycle; Stages 2–3 planned, no version bump or tag yet).

## Context

v1.6.0 shipped Multi-Provider AI Profiles + DPAPI vault (ADR 0009). The
v1.6.0 deferred backlog ([`ROADMAP.md`](../../ROADMAP.md)) carried three
workflow items that were explicitly "not scheduled — write an ADR first":

- an **in-app update checker** (GitHub Releases, never auto-install),
- **Obsidian / Notion export** (vault-ready Markdown; Notion via a
  user-supplied integration token),
- **watched channels / playlists sync** (persist sources, fetch only new uploads).

This ADR schedules all three as milestone **v1.7.0** in three checkpointed
stages (one stage per session/commit series) and records the decisions each
stage must obey before its code is written. The preset-pack half of the old
backlog bullet ("in-app update checker + preset packs") is **out of scope**
for v1.7.0 and stays deferred.

Verified starting points (v1.6.0, `main` @ `9be7551`):

- `src/updater.py` is **yt-dlp-only**: `verify_and_replace()` checks, downloads,
  SHA-256-verifies and atomically replaces `bin/yt-dlp.exe` against
  `yt-dlp/yt-dlp` releases (`TIMEOUT = 20`, errors via `log_error`). It must
  stay 100% intact.
- `UiBridge.VERSION = "1.6.0"` is the canonical app version (mirrored in
  `frontend/package.json`, `mockBridge.ts`, `scripts/package_portable.py`).
- Releases are published by `.github/workflows/release.yml` on `v*` tags to
  `wparclabs-bit/YTTranscript` (the `origin` remote), attaching
  `YTTranscript-v<version>-Portable-win64.zip`. `releases/latest` therefore
  points at this repository.
- `src/secret_vault.py` (ADR 0009) already provides write-only DPAPI secrets
  with a 4-character hint outside the ciphertext (`set_secret`,
  `get_status_and_hint`, `list_active_secrets` for scrubbing).
- `open_external_url` already exists and is **generic http(s)** by design: it
  opens library source-video links (`DocumentStudio`) and Markdown links
  (`MarkdownView`) in the system browser, never in WebView2.

## Decision

### 1. App Update Checker (Stage 1 — Feature #5)

- **Source of truth:** `GET https://api.github.com/repos/wparclabs-bit/YTTranscript/releases/latest`
  via the existing `requests` dependency. No new Python dependencies, no SDK.
- **Never auto-execute or auto-install.** The checker only reports; the user
  clicks through to the GitHub Release page in their browser and installs
  manually. There is no download path for the app binary in this feature.
- **Structured result, never raises:** a dataclass
  (`AppUpdateResult`: `status` ∈ `up_to_date | update_available | error`,
  `current_version`, `latest_version`, `release_url`,
  `release_notes_excerpt`, `published_at`, `checked_at`, `message`).
  Offline, timeout, HTTP 403/429 (rate limit), malformed JSON, malformed
  tags and untrusted release URLs all become `status="error"` with a human
  message — no exception escapes, and **nothing is written to `error.log`**
  (an offline startup check must stay silent in the log).
- **Short, bounded network use:** connect/read timeout `(5, 10)` — distinct
  from the yt-dlp path's `TIMEOUT = 20`, which is untouched. The check is a
  single read-only GET; it does not take the single-job lock (it writes
  nothing and conflicts with no job — same class as `test_ai_connection`),
  and it is fired fire-and-forget from the frontend so rendering never waits.
- **Strict semver:** tags must match `vX.Y.Z` (optional leading `v`,
  optional `-`/`+` suffix ignored for comparison). Comparison is numeric
  tuple comparison, so `v1.10.0 > v1.6.0`. Anything unparseable is an
  `error`, never silently "up to date".
- **Release-URL allowlist (the GitHub-only guard):** a `release_url` is only
  handed to the frontend if it parses as
  `https://github.com/wparclabs-bit/YTTranscript/releases/...`. A payload
  whose `html_url` fails this (wrong host, `github.com.evil.example`,
  credentials-in-URL, non-https) yields `status="error"` and an empty URL.
  If `html_url` is absent, the URL is *constructed* from the validated tag
  under the canonical repo prefix — never trusted from the payload.
  Draft/prerelease payloads are not treated as stable updates.
- **`open_external_url` keeps its existing generic contract.** The Stage 1
  brief asked for a GitHub-only allowlist on this method, but restricting it
  would break two shipped features (source-video links and Markdown links,
  both covered by existing tests). The GitHub-only rule therefore applies
  where it belongs: to the *app-update* release URL (validated in the
  backend before it ever reaches the UI). `open_external_url` is hardened
  instead: http(s) only, host required, no embedded credentials, no
  whitespace/control characters. Rejected alternative: a separate
  `open_release_url` bridge method (extra surface for no benefit — the
  validated `release_url` is already safe to pass through the generic one).
- **Config (opt-out, dismissible):** `app_update_check_on_startup: bool`
  (default `true`) and `app_update_dismissed_version: str` (default `""`)
  join the schema-v2 config (22 → 24 keys) with full normalisation and
  frontend/mock parity. The startup banner/pill shows only when
  `status == "update_available"` and the latest version differs from the
  dismissed one; dismissing persists the version server-side so it stays
  dismissed across restarts until a newer release appears.
- **Bridge:** `check_app_update(force=False)` (passes the canonical
  `UiBridge.VERSION` into the checker) and `dismiss_app_update(version)`.
  Payloads are scrubbed through the standard envelope; no secrets exist on
  this path and none are introduced.

### 2. Obsidian & Notion Export (Stage 2 — Feature #4)

- **Obsidian:** local-only. One Markdown file per summary document with YAML
  frontmatter (title, channel, date, source URL, preset, tags/backlinks) and
  a copy of the document's local assets (thumbnail/diagram sidecars where
  present) into the chosen vault folder. Writes stay inside the
  user-picked/output-validated root through the existing atomic-write and
  path-fitting helpers; a preview step lists exactly what will be written
  before any file lands (per the backlog's "preview before writing").
- **Notion:** Notion REST API via the existing `requests` dependency — zero
  new Python dependencies. The Integration Token is stored **strictly** in
  the DPAPI vault (`src/secret_vault.py`, a reserved entry id such as
  `notion-integration-token`), write-only from the UI with the existing
  4-character hint and `configured | missing | locked_other_pc` statuses.
  The token never enters `config.json`, events, logs or `error.log`
  (it joins the scrubber's secret cache automatically via
  `list_active_secrets`). Moving the portable folder to another PC keeps
  all settings and flags the token `locked_other_pc` for re-entry, exactly
  like AI keys (ADR 0009 trade-off).
- Export runs under the single-job lock like every other write job, is
  sequential (no parallel page creation), and fails soft: an offline or
  rate-limited Notion call reports a concise message and writes nothing
  halfway.

### 3. Watched Channels & Playlists Sync (Stage 3 — Feature #2)

- **Metadata-only polling:** watched channels/playlists are polled with the
  external `bin/yt-dlp.exe` using `--flat-playlist` (no caption download, no
  format download) under the single-job lock, sequentially, subject to the
  existing anti-429 policy and the hard cap of 10 new videos per run.
- **State:** `data/watchlist.json` (sources + last-seen markers) is portable
  user state: gitignored (`data/config.json`-class) and excluded from the
  portable ZIP by `scripts/package_portable.py` audits, like
  `archive.txt`/`secrets.dat`. New-video detection diffs polled IDs against
  `data/archive.txt` (already-downloaded videos are never re-queued).
- Polling only *discovers*; downloading still goes through the existing
  batch pipeline, so caption selection (manual → original automatic),
  cooldowns and the 429 halt-and-notify behaviour are unchanged.

## Consequences

- v1.7.0 is implemented in three checkpointed stages on
  `feat/v1.7.0-workflow-suite`; no stage bumps the version, tags, or pushes.
  Stage boundaries are the commit boundaries, coordinated through
  `docs/V1_7_IMPLEMENTATION_PLAN.md`, `docs/PROGRESS.md` and `docs/HANDOFF.md`.
- The offline-first invariant gains one explicit, bounded exception class:
  three user-visible, opt-in network features (release check, Notion
  export, metadata polling), each single-shot and failure-silent at startup.
  The frontend itself stays 100% offline (no CDN/runtime fetches added).
- `src/updater.py` grows a second, independent responsibility (app-version
  check) beside the yt-dlp updater; the two share only `requests` and the
  numeric version-tuple idea. The yt-dlp constants, URLs and behaviour are
  frozen for v1.7.0.
- Config schema stays v2; adding two keys is backward compatible (missing
  keys default on load, exactly like `ai_export_html` in v1.5.0).
