"""Portable configuration, archive and error-log storage for YTTranscript.

Every path is resolved from the application root, never from the current
working directory and never from a Windows user-profile location.
"""

from __future__ import annotations

import copy
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import shared_catalog

# Distribution convention only: the packaged folder is named YTTranscript.
# Paths are always relative to the actual folder the app runs from.
APP_FOLDER_NAME = "YTTranscript"

HARD_MAX_BATCH = 10
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
AI_PRESET_IDS = ("exhaustive", "brief", "study", "sop", "meeting_mom", "flowchart", "custom")
AI_CHUNK_MIN = 8000
AI_CHUNK_MAX = 120000

# M2.3 rich ai_saved_models overrides (all optional; ``None`` = provider
# default). Bounds mirror the frontend editor + sanitizer below.
AI_SAVED_MAX_TOKENS_MIN = 256
AI_SAVED_MAX_TOKENS_MAX = 65536
AI_SAVED_TEMPERATURE_MIN = 0.0
AI_SAVED_TEMPERATURE_MAX = 2.0
SAVED_MODEL_OVERRIDE_FIELDS = (
    "chunk_char_limit", "max_tokens", "temperature", "prompt_preset_id",
)
_PROMPT_PRESET_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

CONFIG_SCHEMA_VERSION = 2
# M1.3 (ADR 0014 §4): kinds + quick-add templates come from the shared
# catalog (shared/providers.json) — single source of truth for Python and
# TypeScript. Exported names/shapes are unchanged for existing callers.
PROVIDER_KINDS = shared_catalog.get_provider_kinds()
AI_RECENT_MODELS_MAX = 20

# v1.8.0 Stage 2 cloud STT (ADR 0011). Non-secret choices only; keys live in
# the DPAPI vault under ``stt:<provider>``.
# Phase B Slice B1 (ADR 0012): ``whisper_local`` is keyless — it never reads
# or writes the vault; readiness comes from the installed binary + model.
STT_PROVIDERS = ("gemini", "speechmatics", "deepgram", "assemblyai", "whisper_local")
STT_LANGUAGES = ("id_en", "id", "en", "auto")
STT_SPEECHMATICS_REGIONS = ("eu1", "us1", "au1")
STT_CHUNK_MIN = 5
STT_CHUNK_MAX = 45
STT_DEFAULT_CHUNK_MINUTES = 25

# v1.12.0 Wave 1: UI dual-language (EN <-> ID). This key only switches the
# application interface language; it never changes preset file tags, system
# prompts, or transcript/summary output language.
UI_LANGUAGES = ("en", "id")

# Built-in Provider Profile quick-add templates (non-secret metadata only).
# API keys for these profiles live in the DPAPI vault (data/secrets.dat),
# never in config.json. See ADR 0009.
# M1.3: template data lives in shared/providers.json (single source of truth
# for Python + TypeScript); this tuple preserves the exact legacy shape.
PROVIDER_TEMPLATES: tuple[dict[str, Any], ...] = tuple(
    shared_catalog.get_provider_templates()
)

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
    # Schema v2 (ADR 0009): provider profiles + saved/recent models are
    # non-secret config; API keys live ONLY in the DPAPI vault
    # (data/secrets.dat) and are never stored here. ai_api_base_url /
    # ai_model remain ONLY as mirrors synced from the active profile on
    # every normalize_config() return (see below) for older in-memory
    # config dicts; live execution paths resolve via ai_profiles /
    # ai_active_model and never read the mirrors.
    "config_schema_version": CONFIG_SCHEMA_VERSION,
    "ai_profiles": [copy.deepcopy(PROVIDER_TEMPLATES[0])],
    "ai_active_profile_id": "openai-default",
    "ai_active_model": "",
    "ai_saved_models": [],
    "ai_recent_models": [],
    "ai_api_base_url": "https://api.openai.com/v1",
    "ai_model": "",
    "ai_selected_preset": "exhaustive",
    "ai_chunk_char_limit": 30000,
    "ai_export_pdf": True,
    "ai_export_html": False,
    "ai_overwrite_existing": False,
    # v1.7.0 app update checker (ADR 0010): opt-out startup check plus the
    # last dismissed release version ("" = nothing dismissed).
    "app_update_check_on_startup": True,
    "app_update_dismissed_version": "",
    # v1.7.0 Stage 2 exports (ADR 0010): non-secret Obsidian/Notion settings.
    # The Notion Integration Token itself lives ONLY in the DPAPI vault
    # (data/secrets.dat, entry "integration:notion") and is never stored here.
    "obsidian_vault_dir": "",
    "obsidian_subfolder": "YTTranscript",
    "obsidian_auto_export": False,
    "notion_parent_id": "",
    "notion_parent_type": "page",
    "notion_auto_export": False,
    # v1.8.0 Stage 2 cloud STT (ADR 0011). Keys are NEVER stored here; they
    # live write-only in the DPAPI vault (stt:<provider>).
    "stt_provider": "gemini",
    "stt_model": "",
    "stt_language": "id_en",
    "stt_diarize": True,
    "stt_speechmatics_region": "eu1",
    "stt_chunk_minutes": STT_DEFAULT_CHUNK_MINUTES,
    "stt_reuse_gemini_ai_key": True,
    "stt_delete_temp_audio": True,
    # Phase B Slice B1 (ADR 0012): installed whisper.cpp sidecar variant.
    "stt_whisper_variant": "cpu",
    # v1.8.0 Stage 3 (ADR 0011 §5): when a YouTube video has no usable caption
    # track, fall back to cloud STT instead of skipping it.
    "auto_transcribe_no_caption": True,
    # v1.12.0 Wave 1: interface language only ("en" | "id"); invalid values
    # normalize safely back to "en" in normalize_config().
    "ui_language": "en",
}


def builtin_provider_templates() -> list[dict[str, Any]]:
    """Deep copies of the built-in Provider Profile quick-add templates."""
    return copy.deepcopy(list(PROVIDER_TEMPLATES))


# Alias kept for callers/tests that use the shorter name.
provider_templates = builtin_provider_templates


def normalize_ui_language(value: Any) -> str:
    """Canonical UI language: trim + lowercase, ``"en"`` unless ``"id"``."""
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in UI_LANGUAGES:
            return lowered
    return "en"


def infer_provider_kind(base_url: Any) -> str:
    """Infer the protocol kind from a legacy/provider base URL."""
    url = str(base_url or "").lower()
    if "anthropic.com" in url:
        return "anthropic"
    if "generativelanguage.googleapis.com" in url:
        return "gemini"
    return "openai_compatible"


def _template_for_kind(kind: str, base_url: str = "") -> dict[str, Any]:
    lowered = str(base_url or "").lower()
    if kind == "openai_compatible" and "openrouter.ai" in lowered:
        for template in PROVIDER_TEMPLATES:
            if template["id"] == "openrouter-default":
                return copy.deepcopy(template)
    for template in PROVIDER_TEMPLATES:
        if template["kind"] == kind:
            return copy.deepcopy(template)
    return copy.deepcopy(PROVIDER_TEMPLATES[0])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slug(text: Any, fallback: str = "profile") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(text or "").strip().lower()).strip("-")
    return slug or fallback


def unique_profile_id(label: Any, existing: Any) -> str:
    taken = {str(item.get("id") or "") for item in (existing or []) if isinstance(item, dict)}
    base = _slug(label)
    candidate = base
    counter = 2
    while candidate in taken:
        candidate = f"{base}-{counter}"
        counter += 1
    return candidate


def normalize_notion_parent_id(value: Any) -> str:
    """Normalize a Notion Page/Database ID pasted as id, UUID or page URL.

    Returns the canonical hyphenated UUID form when a 32-hex id is found,
    otherwise the stripped input (downstream validation reports it clearly).
    """
    raw = str(value or "").strip()
    if not raw:
        return ""
    candidate = raw
    if "://" in candidate:
        try:
            from urllib.parse import urlparse

            segments = [part for part in urlparse(candidate).path.split("/") if part]
            if segments:
                candidate = segments[-1]
        except Exception:
            pass
    candidate = candidate.split("?")[0].split("#")[0].strip()
    hyphenated = re.search(
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        candidate,
    )
    if hyphenated:
        return hyphenated.group(0).lower()
    compact = candidate.replace("-", "")
    if re.fullmatch(r"[0-9a-fA-F]{32}", compact):
        lowered = compact.lower()
        return (
            f"{lowered[:8]}-{lowered[8:12]}-{lowered[12:16]}"
            f"-{lowered[16:20]}-{lowered[20:]}"
        )
    trailing = re.search(r"([0-9a-fA-F]{32})$", compact)
    if trailing and len(compact) > 32:
        lowered = trailing.group(1).lower()
        return (
            f"{lowered[:8]}-{lowered[8:12]}-{lowered[12:16]}"
            f"-{lowered[16:20]}-{lowered[20:]}"
        )
    return candidate


def get_active_profile(config: dict[str, Any] | None) -> dict[str, Any]:
    """Return the active Provider Profile from a (possibly legacy) config."""
    normalized, _ = normalize_config(config or {})
    active_id = normalized.get("ai_active_profile_id")
    for profile in normalized.get("ai_profiles") or []:
        if profile.get("id") == active_id:
            return dict(profile)
    profiles = normalized.get("ai_profiles") or []
    return dict(profiles[0]) if profiles else copy.deepcopy(PROVIDER_TEMPLATES[0])


def profile_by_id(config: dict[str, Any] | None, profile_id: Any) -> dict[str, Any] | None:
    wanted = str(profile_id or "").strip()
    if not wanted or not isinstance(config, dict):
        return None
    for profile in config.get("ai_profiles") or []:
        if isinstance(profile, dict) and profile.get("id") == wanted:
            return profile
    return None


def record_recent_model(config: dict[str, Any], profile_id: Any, model: Any) -> dict[str, Any]:
    """Record a used ``(profile_id, model)`` combo, newest first, capped at 20."""
    profile_id = str(profile_id or "").strip()
    model = str(model or "").strip()
    if not profile_id or not model or not isinstance(config, dict):
        return config
    recent = [item for item in (config.get("ai_recent_models") or [])
              if isinstance(item, dict)
              and not (item.get("profile_id") == profile_id and item.get("model") == model)]
    recent.insert(0, {
        "profile_id": profile_id,
        "model": model,
        "last_used_at": _now_iso(),
    })
    config["ai_recent_models"] = recent[:AI_RECENT_MODELS_MAX]
    return config


def remove_recent_model(config: dict[str, Any], profile_id: Any, model: Any) -> dict[str, Any]:
    profile_id = str(profile_id or "").strip()
    model = str(model or "").strip()
    if isinstance(config, dict):
        config["ai_recent_models"] = [
            item for item in (config.get("ai_recent_models") or [])
            if not (isinstance(item, dict)
                    and item.get("profile_id") == profile_id and item.get("model") == model)
        ]
    return config


def _sanitize_saved_override(field: str, value: Any) -> Any:
    """Clamp/validate one rich saved-model override; ``None`` when unset/invalid."""
    if value is None or isinstance(value, bool):
        return None
    if field == "chunk_char_limit":
        try:
            parsed = int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError, OverflowError):
            return None
        return max(AI_CHUNK_MIN, min(AI_CHUNK_MAX, parsed))
    if field == "max_tokens":
        try:
            parsed = int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError, OverflowError):
            return None
        return max(AI_SAVED_MAX_TOKENS_MIN, min(AI_SAVED_MAX_TOKENS_MAX, parsed))
    if field == "temperature":
        try:
            parsed = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError, OverflowError):
            return None
        if parsed != parsed:  # NaN
            return None
        return max(AI_SAVED_TEMPERATURE_MIN, min(AI_SAVED_TEMPERATURE_MAX, parsed))
    if field == "prompt_preset_id":
        text = str(value or "").strip().lower()
        return text if _PROMPT_PRESET_ID_RE.match(text) else None
    return None


def normalize_saved_model_overrides(item: Any) -> dict[str, Any]:
    """Sanitized non-``None`` override fields from a saved-model entry.

    Legacy entries (no override keys) yield ``{}`` so their persisted shape
    is byte-identical to pre-M2.3 files.
    """
    if not isinstance(item, dict):
        return {}
    overrides: dict[str, Any] = {}
    for field in SAVED_MODEL_OVERRIDE_FIELDS:
        if field not in item:
            continue
        sanitized = _sanitize_saved_override(field, item.get(field))
        if sanitized is not None:
            overrides[field] = sanitized
    return overrides


def update_saved_model_preset(
    config: dict[str, Any], saved_id: Any, updates: Any
) -> dict[str, Any] | None:
    """Apply allowlisted override updates to one saved model; copy or ``None``.

    Only :data:`SAVED_MODEL_OVERRIDE_FIELDS` are honored — credential-shaped
    keys (``api_key`` etc.) are ignored, so overrides can never smuggle a
    secret into ``config.json``. A field present with ``None``/invalid value
    clears that override; absent fields are left unchanged.
    """
    if not isinstance(config, dict) or not isinstance(updates, dict):
        return None
    wanted = str(saved_id or "").strip()
    if not wanted:
        return None
    for entry in config.get("ai_saved_models") or []:
        if not isinstance(entry, dict):
            continue
        pid = str(entry.get("profile_id") or "")
        model = str(entry.get("model") or "")
        if wanted not in (str(entry.get("id") or ""), f"{pid}::{model}"):
            continue
        for field in SAVED_MODEL_OVERRIDE_FIELDS:
            if field not in updates:
                continue
            sanitized = _sanitize_saved_override(field, updates.get(field))
            if sanitized is None:
                entry.pop(field, None)
            else:
                entry[field] = sanitized
        return dict(entry)
    return None


def active_saved_model(
    config: Any, profile_id: Any = None, model: Any = None
) -> dict[str, Any] | None:
    """Saved-model entry for the active (or given) profile/model, if pinned."""
    if not isinstance(config, dict):
        return None
    pid = str(
        profile_id if profile_id is not None else config.get("ai_active_profile_id") or ""
    ).strip()
    wanted_model = str(
        model if model is not None else config.get("ai_active_model") or ""
    ).strip()
    if not pid or not wanted_model:
        return None
    for entry in config.get("ai_saved_models") or []:
        if (
            isinstance(entry, dict)
            and str(entry.get("profile_id") or "") == pid
            and str(entry.get("model") or "") == wanted_model
        ):
            return dict(entry)
    return None


def toggle_saved_model(
    config: dict[str, Any],
    profile_id: Any,
    model: Any,
    label: Any = None,
) -> bool:
    """Pin/unpin a Saved Model combo. Returns True when it is now saved."""
    profile_id = str(profile_id or "").strip()
    model = str(model or "").strip()
    if not isinstance(config, dict) or not profile_id or not model:
        return False
    saved = [item for item in (config.get("ai_saved_models") or []) if isinstance(item, dict)]
    for index, item in enumerate(saved):
        if item.get("profile_id") == profile_id and item.get("model") == model:
            del saved[index]
            config["ai_saved_models"] = saved
            return False
    profile = profile_by_id(config, profile_id) or {}
    default_label = f"{profile.get('label') or profile_id} · {model}"
    saved.append({
        "id": f"{profile_id}::{model}",
        "profile_id": profile_id,
        "model": model,
        "label": str(label or "").strip() or default_label,
        "pinned_at": _now_iso(),
    })
    config["ai_saved_models"] = saved
    return True


def remove_saved_model(config: dict[str, Any], profile_id: Any, model: Any) -> dict[str, Any]:
    profile_id = str(profile_id or "").strip()
    model = str(model or "").strip()
    if isinstance(config, dict):
        config["ai_saved_models"] = [
            item for item in (config.get("ai_saved_models") or [])
            if not (isinstance(item, dict)
                    and item.get("profile_id") == profile_id and item.get("model") == model)
        ]
    return config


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
ERROR_LOG_PATH = app_root() / "error.log"  # portable root, never data/ or _internal/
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


def known_preset_ids() -> set[str]:
    """Built-in preset ids plus custom ids currently saved in prompts.json.

    Read directly from disk (never imported from prompt_manager) to avoid a
    circular import and to keep normalize_config free of preset side effects.
    """
    known = set(AI_PRESET_IDS)
    try:
        raw = json.loads(PROMPTS_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return known
    entries = raw.get("presets") if isinstance(raw, dict) else None
    if isinstance(entries, list):
        for item in entries:
            if isinstance(item, dict):
                preset_id = str(item.get("id") or "").strip()
                if preset_id:
                    known.add(preset_id)
    return known


def normalize_config(raw: Any) -> tuple[dict[str, Any], list[str]]:
    """Coerce a loaded config into valid values, returning warnings."""
    if not isinstance(raw, dict):
        raw = {}

    warnings: list[str] = []
    config = copy.deepcopy(DEFAULT_CONFIG)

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

    for key in ("use_archive", "strip_non_speech", "ai_auto_summarize", "ai_export_pdf", "ai_export_html", "ai_overwrite_existing", "app_update_check_on_startup", "obsidian_auto_export", "notion_auto_export", "stt_diarize", "stt_reuse_gemini_ai_key", "stt_delete_temp_audio", "auto_transcribe_no_caption"):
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

    ui_language_raw = config.get("ui_language")
    config["ui_language"] = normalize_ui_language(ui_language_raw)
    if isinstance(ui_language_raw, str) and ui_language_raw.strip() and (
        ui_language_raw.strip().lower() not in UI_LANGUAGES
    ):
        warnings.append("ui_language was unknown; reset to en")
    elif ui_language_raw is not None and not isinstance(ui_language_raw, str):
        warnings.append("ui_language was unknown; reset to en")

    dismissed_version = str(config.get("app_update_dismissed_version") or "").strip()
    config["app_update_dismissed_version"] = (
        dismissed_version
        if re.fullmatch(r"v?\d+\.\d+\.\d+(?:[-+].*)?", dismissed_version, re.IGNORECASE)
        else ""
    )

    # --- v1.7.0 Stage 2 export settings (ADR 0010) ---------------------------
    # Non-secret only: a stray Notion token field is dropped, never stored.
    if "notion_token" in raw or "notion_api_key" in raw:
        warnings.append(
            "notion token fields are never stored in config.json; "
            "use the Exports token control (DPAPI vault)"
        )
    config.pop("notion_token", None)
    config.pop("notion_api_key", None)
    obsidian_vault_dir = str(config.get("obsidian_vault_dir") or "").strip()
    config["obsidian_vault_dir"] = obsidian_vault_dir
    raw_subfolder = str(config.get("obsidian_subfolder") or "").strip().replace("\\", "/")
    safe_parts = [
        part.strip()
        for part in raw_subfolder.split("/")
        if part.strip() and part.strip() not in (".", "..")
        and not re.fullmatch(r"[A-Za-z]:", part.strip())
    ]
    config["obsidian_subfolder"] = (
        "/".join(safe_parts) if safe_parts else DEFAULT_CONFIG["obsidian_subfolder"]
    )
    config["notion_parent_id"] = normalize_notion_parent_id(config.get("notion_parent_id"))
    parent_type = str(config.get("notion_parent_type") or "").strip().lower()
    config["notion_parent_type"] = parent_type if parent_type in ("page", "database") else "page"

    try:
        config["paragraph_pause_sec"] = float(config["paragraph_pause_sec"])
    except (TypeError, ValueError):
        config["paragraph_pause_sec"] = DEFAULT_CONFIG["paragraph_pause_sec"]
        warnings.append("paragraph_pause_sec was not a number; reset to default")
    if config["paragraph_pause_sec"] < 0:
        config["paragraph_pause_sec"] = 0.0
        warnings.append("paragraph_pause_sec was negative; clamped to 0")

    # --- Schema v2 AI provider profiles (ADR 0009) -------------------------
    # Legacy flat keys (ai_api_base_url / ai_model / ai_api_key) are folded
    # into a Provider Profile. The legacy API key is never copied into the
    # returned config (load_config/save_config move it into the DPAPI vault);
    # its value is never included in a warning or log message.
    legacy_base_url = str(config.get("ai_api_base_url") or "").strip().rstrip("/")
    legacy_model = str(config.get("ai_model") or "").strip()
    if "ai_api_key" in raw:
        warnings.append("legacy ai_api_key was migrated to the DPAPI vault; remove it from config.json")

    def _coerce_bool(value: Any, default: bool) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        if value is None:
            return default
        return bool(value)

    profiles: list[dict[str, Any]] = []
    seen_profile_ids: set[str] = set()
    # Legacy v1 dicts carry no ai_profiles: the flat keys below must win over
    # the schema-v2 default profile copied in from DEFAULT_CONFIG.
    raw_profiles = (
        config.get("ai_profiles")
        if "ai_profiles" in raw and isinstance(config.get("ai_profiles"), list)
        else []
    )
    for item in raw_profiles:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "openai_compatible").strip()
        if kind not in PROVIDER_KINDS:
            kind = "openai_compatible"
        template = _template_for_kind(kind, str(item.get("base_url") or ""))
        profile_id = str(item.get("id") or "").strip() or unique_profile_id(
            item.get("label") or template["label"], profiles
        )
        if profile_id in seen_profile_ids:
            continue
        seen_profile_ids.add(profile_id)
        base_url = str(item.get("base_url") or template["base_url"]).strip().rstrip("/")
        base_url = base_url.removesuffix("/chat/completions").removesuffix("/messages").rstrip("/")
        profiles.append({
            "id": profile_id,
            "label": str(item.get("label") or template["label"]).strip() or template["label"],
            "kind": kind,
            "base_url": base_url or template["base_url"],
            "default_model": str(item.get("default_model") or template["default_model"]).strip()
                               or template["default_model"],
            "requires_key": _coerce_bool(item.get("requires_key"), bool(template["requires_key"])),
        })

    if not profiles:
        kind = infer_provider_kind(legacy_base_url)
        template = _template_for_kind(kind, legacy_base_url)
        profiles = [{
            "id": template["id"],
            "label": template["label"],
            "kind": kind,
            "base_url": legacy_base_url or template["base_url"],
            "default_model": legacy_model or template["default_model"],
            "requires_key": bool(template["requires_key"]),
        }]

    profile_ids = {profile["id"] for profile in profiles}
    active_id = str(config.get("ai_active_profile_id") or "").strip()
    if active_id not in profile_ids:
        active_id = profiles[0]["id"]
    active_profile = next(p for p in profiles if p["id"] == active_id)
    # Blank model is a valid v2 state (templates ship default_model ""):
    # an explicitly present ai_active_model (even "") always wins; only a
    # legacy v1 dict (no ai_profiles) folds its existing ai_model in, and
    # otherwise the active profile's default_model (possibly "") applies.
    if "ai_active_model" in raw:
        active_model = str(raw.get("ai_active_model") or "").strip()
    elif "ai_profiles" not in raw and legacy_model:
        active_model = legacy_model
    else:
        active_model = str(active_profile.get("default_model") or "")

    config["ai_profiles"] = profiles
    config["ai_active_profile_id"] = active_id
    config["ai_active_model"] = active_model
    # Synced legacy mirrors keep older in-memory config dicts working.
    config["ai_api_base_url"] = active_profile["base_url"]
    config["ai_model"] = active_model
    config["config_schema_version"] = CONFIG_SCHEMA_VERSION
    config.pop("ai_api_key", None)

    saved_models: list[dict[str, Any]] = []
    seen_saved: set[tuple[str, str]] = set()
    raw_saved = config.get("ai_saved_models") if isinstance(config.get("ai_saved_models"), list) else []
    for item in raw_saved:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("profile_id") or "").strip()
        model = str(item.get("model") or "").strip()
        key = (pid, model)
        if pid not in profile_ids or not model or key in seen_saved:
            continue
        seen_saved.add(key)
        saved_entry = {
            "id": str(item.get("id") or f"{pid}::{model}").strip() or f"{pid}::{model}",
            "profile_id": pid,
            "model": model,
            "label": str(item.get("label") or f"{pid} · {model}").strip() or f"{pid} · {model}",
            "pinned_at": str(item.get("pinned_at") or "").strip(),
        }
        # M2.3: optional rich overrides (chunk/max_tokens/temperature/prompt
        # preset). Absent/invalid -> omitted, so legacy files load unchanged.
        saved_entry.update(normalize_saved_model_overrides(item))
        saved_models.append(saved_entry)
    config["ai_saved_models"] = saved_models

    recent_models: list[dict[str, Any]] = []
    seen_recent: set[tuple[str, str]] = set()
    raw_recent = config.get("ai_recent_models") if isinstance(config.get("ai_recent_models"), list) else []
    for item in raw_recent:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("profile_id") or "").strip()
        model = str(item.get("model") or "").strip()
        key = (pid, model)
        if pid not in profile_ids or not model or key in seen_recent:
            continue
        seen_recent.add(key)
        recent_models.append({
            "profile_id": pid,
            "model": model,
            "last_used_at": str(item.get("last_used_at") or "").strip(),
        })
        if len(recent_models) >= AI_RECENT_MODELS_MAX:
            break
    config["ai_recent_models"] = recent_models

    preset = config["ai_selected_preset"].strip().lower() if isinstance(config["ai_selected_preset"], str) else ""
    if preset in known_preset_ids():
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

    # --- v1.8.0 Stage 2 cloud STT settings (ADR 0011) -----------------------
    # Non-secret choices only. A stray key field is dropped, never persisted.
    stray_stt = sorted(
        key for key in (raw if isinstance(raw, dict) else {})
        if str(key) == "stt_api_key"
        or (str(key).startswith("stt_") and str(key).endswith("_api_key"))
    )
    for key in stray_stt:
        config.pop(key, None)
    if stray_stt:
        warnings.append(
            "STT API keys are never stored in config.json; "
            "use Settings -> Transcription (DPAPI vault)"
        )

    provider = str(config.get("stt_provider") or "").strip().lower()
    if provider not in STT_PROVIDERS:
        if provider:
            warnings.append(
                f"stt_provider was unknown; reset to {DEFAULT_CONFIG['stt_provider']}"
            )
        provider = DEFAULT_CONFIG["stt_provider"]
    config["stt_provider"] = provider
    config["stt_model"] = str(config.get("stt_model") or "").strip()
    if config["stt_model"] and not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", config["stt_model"]):
        config["stt_model"] = ""
        warnings.append("stt_model was invalid; reset to the provider default")

    # Provider-switch isolation (ADR 0012 §3): the local model namespace is
    # GGML filenames; cloud namespaces never hold a local file (and vice versa).
    if provider == "whisper_local":
        import whisper_local

        canonical = whisper_local.canonical_model_file(config["stt_model"])
        if canonical is None:
            if config["stt_model"]:
                warnings.append(
                    "stt_model was not a local whisper model; "
                    f"reset to {whisper_local.DEFAULT_MODEL_FILE}"
                )
            canonical = whisper_local.DEFAULT_MODEL_FILE
        config["stt_model"] = canonical
    elif config["stt_model"].startswith("ggml-") and config["stt_model"].endswith(".bin"):
        config["stt_model"] = ""
        warnings.append("stt_model held a local whisper model; reset to the provider default")

    language = str(config.get("stt_language") or "").strip().lower()
    if language not in STT_LANGUAGES:
        if language:
            warnings.append(
                f"stt_language was unknown; reset to {DEFAULT_CONFIG['stt_language']}"
            )
        language = DEFAULT_CONFIG["stt_language"]
    config["stt_language"] = language

    region = str(config.get("stt_speechmatics_region") or "").strip().lower()
    if region not in STT_SPEECHMATICS_REGIONS:
        if region:
            warnings.append(
                "stt_speechmatics_region was unknown; "
                f"reset to {DEFAULT_CONFIG['stt_speechmatics_region']}"
            )
        region = DEFAULT_CONFIG["stt_speechmatics_region"]
    config["stt_speechmatics_region"] = region

    whisper_variant = str(config.get("stt_whisper_variant") or "").strip().lower()
    if whisper_variant not in ("cpu", "blas", "cuda12", "cuda11"):
        if whisper_variant:
            warnings.append("stt_whisper_variant was unknown; reset to cpu")
        whisper_variant = "cpu"
    config["stt_whisper_variant"] = whisper_variant

    try:
        minutes = int(config.get("stt_chunk_minutes"))
    except (TypeError, ValueError):
        minutes = DEFAULT_CONFIG["stt_chunk_minutes"]
        warnings.append("stt_chunk_minutes was not a number; reset to default")
    if minutes < STT_CHUNK_MIN:
        minutes = STT_CHUNK_MIN
        warnings.append(f"stt_chunk_minutes was below {STT_CHUNK_MIN}; clamped")
    elif minutes > STT_CHUNK_MAX:
        minutes = STT_CHUNK_MAX
        warnings.append(f"stt_chunk_minutes exceeded {STT_CHUNK_MAX}; clamped")
    config["stt_chunk_minutes"] = minutes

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

    legacy_key = ""
    if isinstance(raw, dict):
        legacy_key = str(raw.get("ai_api_key") or "")
    config, config_warnings = normalize_config(raw)
    warnings.extend(config_warnings)

    # v1 -> v2 migration: move a legacy plaintext key into the DPAPI vault
    # for the migrated active profile, then persist the key-free v2 config
    # so the plaintext disappears from disk on first load.
    if legacy_key.strip():
        try:
            import secret_vault

            secret_vault.set_secret(str(config.get("ai_active_profile_id") or ""), legacy_key)
        except Exception:
            warnings.append("legacy API key could not be migrated to the secure vault")

    if not CONFIG_PATH.exists() or warnings or legacy_key or (isinstance(raw, dict) and "ai_api_key" in raw):
        atomic_write_text(
            CONFIG_PATH,
            json.dumps(config, indent=2, ensure_ascii=False) + "\n",
        )
    return config, warnings


def save_config(config: dict[str, Any]) -> dict[str, Any]:
    """Persist a normalized copy of the config and return what was written.

    Defense in depth: an accidental legacy ``ai_api_key`` in the input is
    migrated into the DPAPI vault and stripped — it is never serialized.
    """
    ensure_layout()
    legacy_key = str((config or {}).get("ai_api_key") or "") if isinstance(config, dict) else ""
    normalized, _ = normalize_config(config)
    normalized.pop("ai_api_key", None)
    # Defense in depth: Notion tokens must never be serialized to config.json.
    normalized.pop("notion_token", None)
    normalized.pop("notion_api_key", None)
    # Defense in depth: STT API keys only ever live in the DPAPI vault.
    for key in list(normalized):
        if key == "stt_api_key" or (key.startswith("stt_") and key.endswith("_api_key")):
            normalized.pop(key, None)
    if legacy_key.strip():
        try:
            import secret_vault

            secret_vault.set_secret(str(normalized.get("ai_active_profile_id") or ""), legacy_key)
        except Exception:
            pass  # key is still stripped; the caller surfaces vault errors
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
    """Append one scrubbed ERROR record (thin adapter to error_log)."""
    from error_log import record_error  # local import avoids a module cycle

    record_error(message, video_id=video_id)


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
