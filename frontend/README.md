# YT Studio — v1.3 Frontend

Warm editorial React shell for the PyWebView bridge (`src/ui_bridge.py`).

## Commands

```powershell
cd frontend
npm install
npm run dev        # Vite dev server, mock bridge
npm run typecheck  # tsc --noEmit
npm run build      # tsc --noEmit + vite build -> frontend/dist
```

`vite.config.ts` sets `base: "./"` so `frontend/dist/index.html` loads from the bundled app or a local file server.

## Offline assets

All fonts are copied from the repo's `assets/fonts/` into `src/assets/fonts/` and bundled by Vite. There are **no remote font, icon or script URLs**; icons come from the bundled `lucide-react` package and Mermaid is bundled locally.

## Bridge modes

- **Desktop (live):** after `pywebviewready`, `window.pywebview.api` is used and `window.__ytEvent` feeds `job_state`, `log` and `library_updated` events. Run the built app with:
  ```powershell
  py -3.12 src/web_app.py
  ```
  `web_app.py` serves `frontend/dist` from a loopback HTTP server (correct MIME types for ES modules, fonts and Mermaid lazy imports), pins storage to `data/webview`, and opens the native 1280×820 window.
- **Browser/dev:** when PyWebView is absent, `src/lib/mockBridge.ts` provides 4 seeded library items (including an Indonesian export guide with Mermaid/tables/timestamps, an editorial-flowchart summary, and a legacy v1.0 item), all 6 presets, all 16 config keys, and simulated download/summary/update/AI jobs.
- **Dev URL:** `py -3.12 src/web_app.py --dev-url http://localhost:5173` (run `npm run dev` first).
- **Roundtrip smoke:** `py -3.12 src/web_app.py --smoke 3.5` loads the real `dist`, waits for the real bridge, and prints `SMOKE_PROBE:{...}` (mode/ready/version/presets/library/configKeys/errors).

## Audit URL parameters

Used by the headless visual audit and handy during development:

| Parameter | Values | Effect |
|---|---|---|
| `theme` | `dark` / `light` | Initial theme (also persisted to localStorage) |
| `view` | `batch` / `pipeline` / `document` / `manual` | Initial view |
| `settings` | `ai` / `transcription` / `presets` / `engine` | Opens the Settings modal on that section |
| `logs` | `1` | Expands the technical log |
| `demo` | `job` / `summary` / `logs` | Starts a simulated mock job (mock mode only) |

Example: `http://127.0.0.1:4173/?view=document&theme=light`.

## Notes

- `src/gui.py` (v1.1 CustomTkinter) is intentionally untouched until the Stage 4 cutover.
- The WebView2 profile is pinned to `<app_root>/data/webview` by `src/web_app.py`; nothing is written to `%APPDATA%` or `%LOCALAPPDATA%`.
