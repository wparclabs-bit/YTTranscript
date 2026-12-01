"""Lazy, portable-root, secret-scrubbed ``error.log``.

The file lives beside the executable (or the dev repo root), never under
``data/`` or ``_internal/``. Importing this module or asking for ``log_path()``
does not create the file; only a recorded WARN/ERROR does.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from config_manager import app_root
from secret_safety import sanitize

LEVELS = ("WARN", "ERROR")


def log_path() -> Path:
    """Resolve the writable log at the portable root without creating it."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "error.log"
    return app_root() / "error.log"


def _strip_level_prefixes(text: str) -> str:
    """Remove repeated leading [WARN]/[ERROR] tags so one level remains."""
    cleaned = text.strip()
    while True:
        for level in LEVELS:
            prefix = f"[{level}] "
            if cleaned.startswith(prefix):
                cleaned = cleaned[len(prefix):].strip()
                break
        else:
            return cleaned


def _record(level: str, message: str, video_id: str, api_key: str) -> Path:
    safe = _strip_level_prefixes(sanitize(message, api_key))
    safe_id = sanitize(str(video_id).strip() or "-", api_key)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] [{level}] [{safe_id}] {safe}\n"

    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)
    return path


def record_warn(message: str, video_id: str = "-", api_key: str = "") -> Path:
    """Append one sanitized WARN line, creating the file lazily."""
    return _record("WARN", message, video_id, api_key)


def record_error(message: str, video_id: str = "-", api_key: str = "") -> Path:
    """Append one sanitized ERROR line, creating the file lazily."""
    return _record("ERROR", message, video_id, api_key)
