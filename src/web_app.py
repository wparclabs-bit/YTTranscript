"""Portable PyWebView launcher for the v1.2 React Studio.

Serves ``frontend/dist`` from a loopback HTTP server (correct MIME types for
ES modules, fonts and Mermaid's lazy imports) and forces the Edge WebView2
backend. The WebView2 profile stays in ``<app_root>/data/webview`` — never in
``%APPDATA%`` or ``%LOCALAPPDATA%``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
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


class StudioStaticHandler(SimpleHTTPRequestHandler):
    """Static handler with explicit MIME types for bundled modules and fonts."""

    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript",
        ".mjs": "text/javascript",
        ".css": "text/css",
        ".json": "application/json",
        ".map": "application/json",
        ".svg": "image/svg+xml",
        ".ttf": "font/ttf",
        ".woff": "font/woff",
        ".woff2": "font/woff2",
        ".wasm": "application/wasm",
    }

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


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


def start_static_server(root: Path) -> tuple[ThreadingHTTPServer, str]:
    """Serve ``root`` on an ephemeral 127.0.0.1 port for WebView2."""
    handler = partial(StudioStaticHandler, directory=str(root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


def create_window(bridge: UiBridge, url: str | None = None):
    """Create the native desktop window and wire the closing event."""
    import webview

    window = webview.create_window(
        "YT Transcript Studio",
        url=url,
        js_api=bridge,
        width=1280,
        height=820,
        min_size=(1024, 700),
        background_color="#191817",
    )
    bridge.set_window(window)
    window.events.closing += bridge.shutdown
    return window


def _smoke_probe(window: Any, seconds: float) -> None:
    time.sleep(float(seconds))
    result: Any = None
    try:
        result = window.evaluate_js("window.__ytStudioProbe || null")
        if not result:
            result = window.evaluate_js(
                "({mode: (window.pywebview ? 'real' : 'mock'),"
                " ready: !!window.pywebview, probe: null})"
            )
    except Exception as exc:
        result = {"error": str(exc)}
    print("SMOKE_PROBE:" + json.dumps(result, ensure_ascii=False), flush=True)
    os._exit(0)


def start(dev_url: str | None = None, smoke_seconds: float | None = None):
    """Start the portable WebView2 shell. ``smoke_seconds`` probes and exits."""
    import webview

    bridge = UiBridge()
    server: ThreadingHTTPServer | None = None
    dist = resolve_frontend_dist()
    if dev_url:
        url: str | None = dev_url
    elif (dist / "index.html").is_file():
        server, url = start_static_server(dist)
    else:
        url = None

    if smoke_seconds and url:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}probe=1"

    window = create_window(bridge, url=url)
    ensure_storage_path()

    if smoke_seconds:
        probe = threading.Thread(target=_smoke_probe, args=(window, smoke_seconds), daemon=True)
        probe.start()

    try:
        webview.start(
            gui="edgechromium",
            storage_path=str(storage_path()),
            debug=False,
        )
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
    return window


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="YTTranscript v1.2 PyWebView shell")
    parser.add_argument("--dev-url", default=None, help="e.g. http://localhost:5173")
    parser.add_argument("--smoke", type=float, default=None, help="probe and exit after N seconds")
    args = parser.parse_args(argv)
    start(dev_url=args.dev_url, smoke_seconds=args.smoke)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
