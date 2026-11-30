"""Entry point for the portable YTTranscript desktop application.

DPI awareness and private font registration happen before the Tk root is
created; all paths are resolved from app_root() so the packaged folder can be
moved anywhere.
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

from config_manager import app_root, ensure_layout, log_error  # noqa: E402
from gui import App  # noqa: E402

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
    """Privately register bundled TTFs for this process only."""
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
    log_error("-", f"Unhandled exception: {detail.replace(chr(10), ' | ')}")
    try:
        import tkinter.messagebox as messagebox
        messagebox.showerror(
            "YTTranscript error",
            f"The application could not continue:\n\n{exc}\n\n"
            "The full traceback was written to data/error.log.",
        )
    except Exception:
        pass
    try:
        if sys.stderr:
            print(detail, file=sys.stderr)
    except Exception:
        pass


def main() -> int:
    try:
        enable_dpi_awareness()
        register_portable_fonts()
        app = App()
        app.mainloop()
        return 0
    except Exception as exc:
        _report_crash(exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
