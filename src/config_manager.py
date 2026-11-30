"""Portable configuration, archive and error-log storage for YTTranscript.

Every path is resolved from the application root, never from the current
working directory and never from a Windows user-profile location.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

# Distribution convention only: the packaged folder is named YTTranscript.
# Paths are always relative to the actual folder the app runs from.
APP_FOLDER_NAME = "YTTranscript"

HARD_MAX_BATCH = 10
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
AI_PRESET_IDS = ("exhaustive", "brief", "study", "sop", "custom")
AI_CHUNK_MIN = 8000
AI_CHUNK_MAX = 120000

DEFAULT_CONFIG: dict[str, Any] = {
    "cooldown_min_sec": 45,
    "cooldown_max_sec": 75,
    "max_batch_size": 10,
    "use_archive": True,
    "cookies_path": "",
    "output_dir": "Output",
    "strip_non_speech": True,
    "paragraph_pause_sec": 1.5,
    # v1.1 AI summary settings. Old config.json files stay valid: missing keys
    # are defaulted here and legacy keys are migrated in normalize_config().
    "ai_auto_summarize": False,
    "ai_api_base_url": "https://api.openai.com/v1",
    "ai_api_key": "",
    "ai_model": "gpt-4o-mini",
    "ai_selected_preset": "exhaustive",
    "ai_chunk_char_limit": 30000,
    "ai_export_pdf": True,
    "ai_overwrite_existing": False,
}


def is_frozen() -> bool:
    """True when running from a PyInstaller build."""
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    """Folder containing YTTranscript.exe (frozen) or the project root (dev)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


BIN_DIR = app_root() / "bin"
DATA_DIR = app_root() / "data"
TEMP_DIR = DATA_DIR / "temp"
CONFIG_PATH = DATA_DIR / "config.json"
PROMPTS_PATH = DATA_DIR / "prompts.json"
ARCHIVE_PATH = DATA_DIR / "archive.txt"
ERROR_LOG_PATH = DATA_DIR / "error.log"
YTDLP_PATH = BIN_DIR / "yt-dlp.exe"


def ensure_layout() -> None:
    """Create every portable folder the app writes to."""
    for directory in (BIN_DIR, DATA_DIR, TEMP_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def resolve_output_dir(config: dict[str, Any]) -> Path:
    """Resolve the configured output folder relative to the app root."""
    raw = str(config.get("output_dir", DEFAULT_CONFIG["output_dir"]) or "Output")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = app_root() / candidate
    return candidate


def atomic_write_text(path: Path, text: str) -> None:
    """Write UTF-8 text via a sibling temp file, then replace atomically."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(tmp, path)


def normalize_config(raw: Any) -> tuple[dict[str, Any], list[str]]:
    """Coerce a loaded config into valid values, returning warnings."""
    if not isinstance(raw, dict):
        raw = {}

    warnings: list[str] = []
    config = dict(DEFAULT_CONFIG)

    for key in DEFAULT_CONFIG:
        if key in raw:
            config[key] = raw[key]

    # Migrate early v1.1 config keys without dropping or breaking old files.
    if "ai_auto_summarize" not in raw and "ai_summary_enabled" in raw:
        config["ai_auto_summarize"] = raw["ai_summary_enabled"]
        warnings.append("ai_summary_enabled was migrated to ai_auto_summarize")
    if "ai_api_base_url" not in raw and "ai_api_endpoint" in raw:
        endpoint = str(raw["ai_api_endpoint"] or "").strip()
        config["ai_api_base_url"] = (
            endpoint.removesuffix("/chat/completions").rstrip("/")
            or DEFAULT_CONFIG["ai_api_base_url"]
        )
        warnings.append("ai_api_endpoint was migrated to ai_api_base_url")

    for key in ("cooldown_min_sec", "cooldown_max_sec"):
        try:
            config[key] = int(config[key])
        except (TypeError, ValueError):
            config[key] = DEFAULT_CONFIG[key]
            warnings.append(f"{key} was not a number; reset to default")
        if config[key] < 1:
            config[key] = 1
            warnings.append(f"{key} was below 1; clamped to 1")

    if config["cooldown_min_sec"] > config["cooldown_max_sec"]:
        config["cooldown_min_sec"] = config["cooldown_max_sec"]
        warnings.append("cooldown_min_sec exceeded cooldown_max_sec; clamped to max")

    try:
        config["max_batch_size"] = int(config["max_batch_size"])
    except (TypeError, ValueError):
        config["max_batch_size"] = HARD_MAX_BATCH
        warnings.append("max_batch_size was not a number; reset to default")
    if config["max_batch_size"] < 1:
        config["max_batch_size"] = 1
        warnings.append("max_batch_size was below 1; clamped to 1")
    if config["max_batch_size"] > HARD_MAX_BATCH:
        config["max_batch_size"] = HARD_MAX_BATCH
        warnings.append(f"max_batch_size exceeded the hard cap of {HARD_MAX_BATCH}; clamped")

    for key in ("use_archive", "strip_non_speech", "ai_auto_summarize", "ai_export_pdf", "ai_overwrite_existing"):
        value = config[key]
        if isinstance(value, bool):
            continue
        if isinstance(value, str):
            config[key] = value.strip().lower() in {"1", "true", "yes", "on"}
        else:
            config[key] = bool(value)

    for key in ("cookies_path", "output_dir"):
        config[key] = str(config[key] or "").strip()
        if not config[key]:
            config[key] = DEFAULT_CONFIG[key]

    try:
        config["paragraph_pause_sec"] = float(config["paragraph_pause_sec"])
    except (TypeError, ValueError):
        config["paragraph_pause_sec"] = DEFAULT_CONFIG["paragraph_pause_sec"]
        warnings.append("paragraph_pause_sec was not a number; reset to default")
    if config["paragraph_pause_sec"] < 0:
        config["paragraph_pause_sec"] = 0.0
        warnings.append("paragraph_pause_sec was negative; clamped to 0")

    for key in ("ai_api_base_url", "ai_api_key", "ai_model"):
        config[key] = str(config[key] or "").strip()
    config["ai_api_base_url"] = config["ai_api_base_url"].rstrip("/") or DEFAULT_CONFIG["ai_api_base_url"]
    config["ai_model"] = config["ai_model"] or DEFAULT_CONFIG["ai_model"]
    # The API key may legitimately be empty (local Ollama / LM Studio). It is
    # never included in a warning or log message.

    preset = config["ai_selected_preset"].strip().lower() if isinstance(config["ai_selected_preset"], str) else ""
    if preset in AI_PRESET_IDS:
        config["ai_selected_preset"] = preset
    else:
        config["ai_selected_preset"] = DEFAULT_CONFIG["ai_selected_preset"]
        if preset:
            warnings.append(
                f"ai_selected_preset was unknown; reset to {DEFAULT_CONFIG['ai_selected_preset']}"
            )

    try:
        config["ai_chunk_char_limit"] = int(config["ai_chunk_char_limit"])
    except (TypeError, ValueError):
        config["ai_chunk_char_limit"] = DEFAULT_CONFIG["ai_chunk_char_limit"]
        warnings.append("ai_chunk_char_limit was not a number; reset to default")
    if config["ai_chunk_char_limit"] < AI_CHUNK_MIN:
        config["ai_chunk_char_limit"] = AI_CHUNK_MIN
        warnings.append(f"ai_chunk_char_limit was below {AI_CHUNK_MIN}; clamped")
    elif config["ai_chunk_char_limit"] > AI_CHUNK_MAX:
        config["ai_chunk_char_limit"] = AI_CHUNK_MAX
        warnings.append(f"ai_chunk_char_limit exceeded {AI_CHUNK_MAX}; clamped")

    return config, warnings


def load_config() -> tuple[dict[str, Any], list[str]]:
    """Load config.json, regenerating defaults when missing or corrupt."""
    ensure_layout()
    warnings: list[str] = []
    raw: Any = {}

    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            warnings.append(f"config.json could not be read ({exc}); defaults restored")
            raw = {}

    config, config_warnings = normalize_config(raw)
    warnings.extend(config_warnings)

    if not CONFIG_PATH.exists() or warnings:
        atomic_write_text(
            CONFIG_PATH,
            json.dumps(config, indent=2, ensure_ascii=False) + "\n",
        )
    return config, warnings


def save_config(config: dict[str, Any]) -> dict[str, Any]:
    """Persist a normalized copy of the config and return what was written."""
    ensure_layout()
    normalized, _ = normalize_config(config)
    atomic_write_text(
        CONFIG_PATH,
        json.dumps(normalized, indent=2, ensure_ascii=False) + "\n",
    )
    return normalized


def read_archive() -> set[str]:
    """Return the set of valid video IDs already archived."""
    ensure_layout()
    if not ARCHIVE_PATH.exists():
        return set()
    ids: set[str] = set()
    with open(ARCHIVE_PATH, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            video_id = line.strip()
            if VIDEO_ID_RE.fullmatch(video_id):
                ids.add(video_id)
    return ids


def append_archive(video_id: str) -> bool:
    """Append a video ID once. Returns True if it was newly added."""
    if not VIDEO_ID_RE.fullmatch(str(video_id).strip()):
        return False
    ensure_layout()
    video_id = video_id.strip()
    if video_id in read_archive():
        return False
    with open(ARCHIVE_PATH, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(video_id + "\n")
    return True


def log_error(video_id: str, message: str) -> None:
    """Append one timestamped UTF-8 error record."""
    ensure_layout()
    safe_id = str(video_id).strip() or "-"
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] [ERROR] [{safe_id}] {message}\n"
    with open(ERROR_LOG_PATH, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)


def cleanup_temp(video_id: str | None = None) -> None:
    """Delete a video's temp folder, or every temp folder."""
    target = TEMP_DIR / str(video_id) if video_id else TEMP_DIR
    if not target.exists():
        return
    if target.is_dir():
        for child in target.iterdir():
            if child.is_dir():
                for file in child.iterdir():
                    if file.is_file():
                        file.unlink()
                child.rmdir()
            elif child.is_file():
                child.unlink()
        if not video_id:
            return
        target.rmdir()
    elif target.is_file():
        target.unlink()
