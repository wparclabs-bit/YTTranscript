"""Portable PyWebView launcher for the v1.3 React Studio.

Forces the Edge WebView2 backend and serves the bundled ``frontend/dist`` via
PyWebView's local loopback HTTP server (correct handling of ES modules, fonts
and Mermaid lazy imports). The WebView2 profile stays in
``<app_root>/data/webview`` — never in ``%APPDATA%`` or ``%LOCALAPPDATA%``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from config_manager import app_root
from ui_bridge import UiBridge

PLACEHOLDER_HTML = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<title>YT Transcript Studio</title>
<style>
  :root { color-scheme: dark; }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center;
         background: #191817; color: #f3efea;
         font-family: 'Segoe UI', system-ui, sans-serif; }
  main { max-width: 720px; padding: 32px; border: 1px solid #3a352f;
         border-radius: 12px; background: #22201e; }
  h1 { margin: 0 0 8px; font-size: 24px; }
  p { color: #aba398; line-height: 1.5; }
  code { color: #d97757; }
</style>
</head>
<body>
<main>
  <h1>YT Transcript Studio</h1>
  <p>The React build was not found. Run <code>npm run build</code> in
     <code>frontend/</code>, then relaunch this window.</p>
  <p id="status">Bridge: waiting…</p>
</main>
<script>
  window.addEventListener('pywebviewready', async () => {
    try {
      const boot = await window.pywebview.api.get_bootstrap();
      document.getElementById('status').textContent =
        'Bridge: ' + (boot.ok ? 'ready (v' + boot.data.version + ')' : 'error');
    } catch (err) {
      document.getElementById('status').textContent = 'Bridge: unavailable';
    }
  });
</script>
</body>
</html>
"""


def storage_path() -> Path:
    """WebView2 profile/cache root, always inside the portable app folder."""
    return app_root() / "data" / "webview"


def ensure_storage_path() -> Path:
    path = storage_path()
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_frontend_dist() -> Path:
    """Locate the built React app in source checkouts and frozen bundles."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "frontend" / "dist")
    candidates.append(app_root() / "frontend" / "dist")
    candidates.append(app_root() / "_internal" / "frontend" / "dist")
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return candidates[0]


def create_window(bridge: UiBridge, url: str | None = None, html: str | None = None):
    """Create the native desktop window and wire the closing event."""
    import webview

    window = webview.create_window(
        "YT Transcript Studio",
        url=url,
        html=html,
        js_api=bridge,
        width=1280,
        height=820,
        # Below this the fixed Rail + view grids get squeezed; never let the
        # user resize the workspace into a broken layout (Wave 1 UI overhaul).
        min_size=(960, 640),
    )
    bridge.set_window(window)

    def on_closing() -> None:
        # Graceful recorder finalize (flush segments + manifest) within the
        # bounded wait owned by shutdown_recorder (ADR 0013 §7).
        bridge.shutdown_recorder()

    try:
        window.events.closing += on_closing
    except Exception:
        pass
    return window


def write_smoke_report(path: str | Path, payload: Any) -> Path:
    """Write the smoke probe JSON atomically (windowed exe has no stdout)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, target)
    return target


def _smoke_probe(
    window: Any,
    seconds: float,
    smoke_out: str | Path | None,
    probe_event: threading.Event,
    probe_payload: dict[str, Any],
) -> None:
    """Wait for the React probe; never touch WebView2 from this thread."""
    deadline_at = time.time() + float(seconds)
    while time.time() < deadline_at and not probe_event.is_set():
        time.sleep(0.05)
    if probe_event.is_set():
        result: Any = dict(probe_payload)
    else:
        result = {
            "mode": "unknown",
            "ready": False,
            "error": "React probe did not arrive before timeout",
            "errors": [],
        }
        if smoke_out:
            try:
                write_smoke_report(smoke_out, result)
            except Exception:
                pass
        watchdog = threading.Timer(4.0, lambda: os._exit(2))
        watchdog.daemon = True
        watchdog.start()
        try:
            diagnostics = window.evaluate_js(
                "({title: document.title,"
                " body: (document.body ? document.body.innerText : '').slice(0, 240),"
                " errors: (window.__ytStudioErrors || []),"
                " probe: window.__ytStudioProbe || null,"
                " hasApi: !!(window.pywebview && window.pywebview.api),"
                " apiCount: (window.pywebview && window.pywebview.api) ? Object.keys(window.pywebview.api).length : 0})"
            )
            if isinstance(diagnostics, dict):
                result["diagnostics"] = diagnostics
        except Exception as exc:
            result["diagnostics_error"] = str(exc)
    if smoke_out:
        try:
            write_smoke_report(smoke_out, result)
        except Exception as exc:
            try:
                write_smoke_report(smoke_out, {"error": f"report write failed: {exc}"})
            except Exception:
                pass
    print("SMOKE_PROBE:" + json.dumps(result, ensure_ascii=False), flush=True)
    os._exit(0)


def start(
    dev_url: str | None = None,
    smoke_seconds: float | None = None,
    smoke_out: str | Path | None = None,
):
    """Start the portable WebView2 shell. ``smoke_seconds`` probes and exits."""
    import webview

    probe_event = threading.Event()
    probe_payload: dict[str, Any] = {}

    def probe_sink(payload: dict[str, Any]) -> None:
        probe_payload.update(payload)
        if smoke_out:
            try:
                write_smoke_report(smoke_out, probe_payload)
            except Exception:
                pass
        probe_event.set()

    bridge = UiBridge(probe_sink=probe_sink if smoke_seconds else None)
    dist = resolve_frontend_dist()
    if dev_url:
        url: str | None = dev_url
    elif (dist / "index.html").is_file():
        url = str((dist / "index.html").resolve())
    else:
        url = None
    html = None if url else PLACEHOLDER_HTML

    deadline = max(float(smoke_seconds), 12.0) if smoke_seconds else 0.0
    ensure_storage_path()
    window = create_window(bridge, url=url, html=html)

    if smoke_seconds:
        probe = threading.Thread(
            target=_smoke_probe,
            args=(window, deadline, smoke_out, probe_event, probe_payload),
            daemon=True,
        )
        probe.start()

    webview.start(
        gui="edgechromium",
        storage_path=str(storage_path()),
        debug=False,
        http_server=True,
    )
    return window


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="YTTranscript PyWebView shell")
    parser.add_argument("--dev-url", default=None, help="e.g. http://localhost:5173")
    parser.add_argument("--smoke", type=float, default=None, help="probe and exit after N seconds")
    parser.add_argument("--smoke-out", default=None, help="write smoke probe JSON to this path")
    args = parser.parse_args(argv)
    start(
        dev_url=args.dev_url,
        smoke_seconds=args.smoke,
        smoke_out=args.smoke_out,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    return run(argv)


if __name__ == "__main__":
    raise SystemExit(run())
