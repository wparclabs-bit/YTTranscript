"""Portable PyWebView launcher for the v1.2 React shell.

Forces the Edge WebView2 (Chromium) backend and pins its profile/cache to
``<app_root>/data/webview`` so nothing is written to ``%APPDATA%`` or
``%LOCALAPPDATA%``. Stage 1 loads a placeholder page; Stage 2 replaces it with
the built React frontend or ``--dev-url http://localhost:5173``.
"""

from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from config_manager import app_root
from ui_bridge import UiBridge

PLACEHOLDER_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>YTTranscript Studio — v1.2 Stage 1</title>
<style>
  :root { color-scheme: dark; }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center;
         background: #2b2216; color: #e4e2da;
         font-family: 'Segoe UI', system-ui, sans-serif; }
  main { max-width: 720px; padding: 32px; border: 1px solid #4a3c2a;
         border-radius: 12px; background: #382d1e; }
  h1 { margin: 0 0 8px; font-size: 24px; }
  p { color: #a39a8b; line-height: 1.5; }
  code { color: #bda38b; }
</style>
</head>
<body>
<main>
  <h1>YTTranscript Studio</h1>
  <p>v1.2 Stage 1 placeholder — PyWebView + Edge WebView2 is running with a
     portable <code>storage_path</code>. The React shell arrives in Stage 2.</p>
  <p id="status">Bridge: connecting…</p>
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


def create_window(bridge: UiBridge, dev_url: str | None = None):
    """Create the PyWebView window and wire the closing event to shutdown()."""
    import webview

    window = webview.create_window(
        "YTTranscript Studio (v1.2 dev)",
        url=dev_url or None,
        html=None if dev_url else PLACEHOLDER_HTML,
        js_api=bridge,
        width=1280,
        height=820,
        min_size=(960, 640),
        background_color="#2b2216",
    )
    bridge.set_window(window)
    window.events.closing += bridge.shutdown
    return window


def start(dev_url: str | None = None, smoke_seconds: float | None = None):
    """Start the portable WebView2 shell. ``smoke_seconds`` auto-closes it."""
    import webview

    bridge = UiBridge()
    window = create_window(bridge, dev_url)
    ensure_storage_path()

    if smoke_seconds:
        # Smoke-only auto-exit. Starting the timer before the GUI loop means a
        # non-interactive WebView2 session still terminates deterministically;
        # normal closes go through window.events.closing -> bridge.shutdown().
        import os

        timer = threading.Timer(float(smoke_seconds), lambda: os._exit(0))
        timer.daemon = True
        timer.start()

    webview.start(
        gui="edgechromium",
        storage_path=str(storage_path()),
        debug=False,
    )
    return window


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="YTTranscript v1.2 PyWebView shell")
    parser.add_argument("--dev-url", default=None, help="e.g. http://localhost:5173")
    parser.add_argument("--smoke", type=float, default=None, help="auto-close after N seconds")
    args = parser.parse_args(argv)
    start(dev_url=args.dev_url, smoke_seconds=args.smoke)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
