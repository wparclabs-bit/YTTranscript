"""Entry point for the portable YTTranscript desktop application.

v1.2 launches the PyWebView React Studio. DPI awareness is enabled before any
window is created; the v1.1 CustomTkinter GUI is intentionally not imported.
CLI flags (``--dev-url``, ``--smoke``, ``--smoke-out``) are forwarded to
``web_app.run``.
"""

from __future__ import annotations

import ctypes
import os
import sys
import traceback
from pathlib import Path

# Frozen PyInstaller and `python src/main.py` both need src/ importable.
SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from config_manager import app_root, ensure_layout  # noqa: E402
from error_log import record_error  # noqa: E402

FR_PRIVATE = 0x10


def enable_dpi_awareness() -> None:
    """Make the UI crisp on Windows 11 scaled displays."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def register_portable_fonts() -> list[str]:
    """Register bundled TTFs for native dialogs (kept for v1.1 compatibility).

    The React Studio loads its fonts from the bundled CSS; this helper remains
    available for any native surface that still needs private font registration.
    """
    if os.name != "nt":
        return []
    folder = app_root() / "assets" / "fonts"
    registered: list[str] = []
    if not folder.is_dir():
        return registered
    for font_path in sorted(folder.glob("*.ttf")):
        try:
            result = ctypes.windll.gdi32.AddFontResourceExW(str(font_path), FR_PRIVATE, 0)
            if result > 0:
                registered.append(font_path.name)
        except Exception:
            continue
    return registered


def _report_crash(exc: BaseException) -> None:
    detail = traceback.format_exc()
    ensure_layout()
    try:
        record_error(f"Unhandled exception: {detail.replace(chr(10), ' | ')}")
    except Exception:
        pass
    try:
        if sys.stderr:
            print(detail, file=sys.stderr)
    except Exception:
        pass


def _ensure_standard_streams() -> None:
    """PyInstaller windowed builds have no std streams; pythonnet needs them."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    if sys.stdin is None:
        sys.stdin = open(os.devnull, "r", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    try:
        _ensure_standard_streams()
        enable_dpi_awareness()
        import web_app  # imported after DPI setup; no tkinter/customtkinter here

        return web_app.run(argv)
    except Exception as exc:
        _report_crash(exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
