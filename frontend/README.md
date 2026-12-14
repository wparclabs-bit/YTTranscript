# YT Studio Frontend (v1.13.0 baseline)

Warm editorial React shell for the PyWebView bridge (`src/ui_bridge.py`). Offline by design: fonts,
icons and Mermaid are bundled, and there are no remote font, icon or script URLs. The end-user
walkthrough lives in [`../docs/USER_GUIDE.md`](../docs/USER_GUIDE.md).

Typography: **Fog Sans** is the UI body face and **Doppio One** (single-weight 400 — always used
with `font-normal`, never synthetic bold) is the display face for titles; **JetBrains Mono** stays
for timers, dBFS, code and logs. Selects are Radix-based (`@radix-ui/react-select`) with a themed
popup; checkboxes use the shared `Checkbox` primitive. Settings lives in
`src/views/settings/` (one module per section) behind the accessible `Modal` primitive.

## Commands

```powershell
cd frontend
npm install
npm test           # node:test state + token/source suites (147 tests)
npm run dev        # Vite dev server, mock bridge
npm run typecheck  # tsc --noEmit
npm run build      # tsc --noEmit + vite build -> frontend/dist
```

`vite.config.ts` sets `base: "./"` so `frontend/dist/index.html` loads from the bundled app or a local file server.

## Bridge modes

- **Desktop (live):** after `pywebviewready`, `window.pywebview.api` is used and `window.__ytEvent` feeds `job_state`, `log` and `library_updated` events. Run the built app with:
  ```powershell
  py -3.12 src/web_app.py
  ```
  `web_app.py` serves `frontend/dist` from a loopback HTTP server (correct MIME types for ES modules, fonts and Mermaid lazy imports), pins storage to `data/webview`, and opens the native 1280×820 window.
- **Browser/dev:** when PyWebView is absent, `src/lib/mockBridge.ts` provides **seven** fixed library fixtures (including an Indonesian export guide with Mermaid/tables/timestamps, an editorial-flowchart summary, a meeting MoM, a Meta-Summary and a legacy v1.0 item), all 7 presets, the full config schema, and simulated download/summary/update/AI jobs.
- **Dev URL:** `py -3.12 src/web_app.py --dev-url http://localhost:5173` (run `npm run dev` first).
- **Roundtrip smoke:** `py -3.12 src/web_app.py --smoke 3.5` loads the real `dist`, waits for the real bridge, and prints `SMOKE_PROBE:{...}` (mode/ready/version/presets/library/configKeys/errors).

## Diagram rendering (v1.5.0)

| Component | Role |
|---|---|
| `components/MarkdownView.tsx` | Markdown renderer; routes `language-yt-flowchart-json` to the dedicated viewer and `language-mermaid` to the editorial-first viewer; strips the Obsidian hybrid chrome (preview markers, sidecar images, `<details>` wrapper). Since v1.5.0 it collects every Mermaid fence and issues **one** `bridge.render_mermaid_editorial_batch(items, theme)` call per document, sharing results through `components/editorialBatch.ts` |
| `components/MermaidDiagram.tsx` | Inside `MarkdownView` it reads its own result from the batch map (no per-diagram call); standalone it calls `bridge.render_mermaid_editorial(chart, theme)`. On `supported: true` it renders the returned SVG in the shared card, otherwise it falls back to the bundled `mermaid` package unchanged |
| `components/FlowchartDiagram.tsx` | Dedicated `yt-flowchart-json` viewer via `bridge.render_flowchart` |
| `components/FlowchartCard.tsx` | Shared editorial card: `isSafeSvg` guard, Fit / 100 % zoom, theme-aware frame, and a hover toolbar with Copy SVG / Save .svg / View Source |

Both viewers ask Python for the SVG (no pre-rendered assets), so Light/Dark theme swaps re-render
with the correct editorial tokens.

## Audit URL parameters

Used by the headless visual audit and handy during development:

| Parameter | Values | Effect |
|---|---|---|
| `theme` | `dark` / `light` | Initial theme (also persisted to localStorage) |
| `view` | `batch` / `pipeline` / `document` / `manual` / `watchlist` / `meetings` | Initial view |
| `settings` | `ai` / `transcription` / `presets` / `engine` / `exports` | Opens the Settings modal on that section |
| `logs` | `1` | Expands the technical log |
| `lang` | `en` / `id` | Display-only UI language override in mock mode; never persisted |
| `demo` | `job` / `summary` / `logs` / `watchlist` / `meetings` / `meetingdoc` / `recorder` / `engine` / `stt` / `settings` / `meta` | Starts a simulated mock job, opens Watchlist, Meetings & Media, a mock `_Meetings` MoM in Document Studio, the **Live Recorder** tab, Settings → Engine, Settings → Transcription (STT), or the **Meta-Summary modal** with two sources and a preflight (mock mode only) |

Example: `http://127.0.0.1:4173/?view=document&theme=light`.

## User Guide screenshots

`docs/screenshots/` is generated deterministically from the mock bridge (never from real keys,
DPAPI state or user output):

```powershell
cd frontend
npm run build
cd ..
node scripts/capture_user_guide_screens.mjs
```

The script serves `frontend/dist` with `vite preview`, drives headless Microsoft Edge over CDP
with Node's built-in WebSocket (no extra npm packages), captures 1280×820 at DPR 1.5 (falling
back to DPR 1 above 350 KB per PNG), and writes `docs/screenshots/manifest.json`. It is dev
tooling only and never ships in the release ZIP.

## Notes

- The WebView2 profile is pinned to `<app_root>/data/webview` by `src/web_app.py`; nothing is written to `%APPDATA%` or `%LOCALAPPDATA%`.
- `frontend/dist` is built with `npm run build` and bundled by `YTTranscript.spec`; rebuild it before every release (see the mandatory release chain in [`../ROADMAP.md`](../ROADMAP.md)).
- v1.5.0 shipped the single-file HTML export (`src/html_exporter.py`, `bridge.export_markdown_to_html`), the batched diagram render call, the unified Export menu and the Bundle export; see [`../CHANGELOG.md`](../CHANGELOG.md) and [`../ROADMAP.md`](../ROADMAP.md).
