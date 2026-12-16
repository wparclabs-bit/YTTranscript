"""Shared provider/model catalogs (ADR 0014 §4, M1.3).

Single source of truth in ``shared/providers.json`` + ``shared/models.json``
(repo root), consumed by Python (desktop) and TypeScript (mobile/frontend).
Resolution mirrors ``web_app.resolve_frontend_dist``: ``sys._MEIPASS/shared``
first (PyInstaller one-folder bundles keep datas in ``_internal/``), then
``app_root()/shared``, ``app_root()/_internal/shared`` (frozen fallback),
then the dev checkout at ``<repo>/shared``.

The models catalog is **advisory only**: users may always enter any
free-form model ID. Matching is deterministic — exact ID, then normalized
provider-prefix stripping (``models/...``, ``openai/...``, any ``vendor/``),
then longest prefix, then ``defaults``.
"""

from __future__ import annotations

import copy
import json
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional


def _app_root() -> Path:
    # Mirrors config_manager.app_root() without importing it (avoids cycles:
    # config_manager loads PROVIDER_TEMPLATES from this module).
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def shared_dir() -> Path:
    """Locate the bundled ``shared/`` catalog directory."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "shared")
    root = _app_root()
    candidates.append(root / "shared")
    candidates.append(root / "_internal" / "shared")
    candidates.append(Path(__file__).resolve().parents[1] / "shared")
    for candidate in candidates:
        if (candidate / "providers.json").is_file():
            return candidate
    return candidates[0]


def _load_json(name: str) -> dict[str, Any]:
    path = shared_dir() / name
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"shared catalog {name} must be a JSON object")
    return data


@lru_cache(maxsize=1)
def _providers_cached() -> dict[str, Any]:
    return _load_json("providers.json")


@lru_cache(maxsize=1)
def _models_cached() -> dict[str, Any]:
    return _load_json("models.json")


def clear_catalog_cache() -> None:
    _providers_cached.cache_clear()
    _models_cached.cache_clear()


def load_providers_catalog() -> dict[str, Any]:
    """Parsed ``providers.json`` (deep copy; safe for callers to mutate)."""
    return copy.deepcopy(_providers_cached())


def get_provider_kinds() -> tuple[str, ...]:
    return tuple(str(k) for k in load_providers_catalog().get("provider_kinds") or ())


def get_provider_templates() -> list[dict[str, Any]]:
    templates = load_providers_catalog().get("templates") or []
    return [dict(t) for t in templates if isinstance(t, dict)]


def load_models_catalog() -> dict[str, Any]:
    """Parsed ``models.json`` (deep copy; safe for callers to mutate)."""
    return copy.deepcopy(_models_cached())


@dataclass(frozen=True)
class ModelCapabilities:
    model_id: str
    matched: bool
    matched_id: Optional[str]
    provider_kind: Optional[str]
    context_window_tokens: int
    max_output_tokens: int
    recommended_chunk_chars: int
    supports_streaming: bool


def _variants(normalized: str) -> list[str]:
    variants = [normalized]
    if normalized.startswith("models/"):
        variants.append(normalized[len("models/"):])
    if "/" in normalized:
        variants.append(normalized.split("/", 1)[1])
        variants.append(normalized.rsplit("/", 1)[-1])
    seen: list[str] = []
    for variant in variants:
        if variant and variant not in seen:
            seen.append(variant)
    return seen


def safe_chunk_ceiling_chars(capabilities: ModelCapabilities) -> int:
    """Conservative per-chunk char ceiling for a resolved model (M2.3).

    Leaves room for the system prompt (2000 tokens) and the full output
    reservation inside the context window, at ~3 chars/token. Raw value is
    floored at 0 here; callers clamp into their hard ``[MIN, MAX]`` band so
    tiny/unknown catalog values can never break chunking.
    """
    usable_tokens = (
        int(capabilities.context_window_tokens or 0)
        - int(capabilities.max_output_tokens or 0)
        - 2000
    )
    return max(0, usable_tokens * 3)


def resolve_model_capabilities(
    model_id: str, provider_kind: Optional[str] = None
) -> ModelCapabilities:
    """Resolve advisory capabilities for any (incl. unknown) model ID.

    Order: exact match → normalized prefix-stripped exact → longest
    prefix match → catalog ``defaults``. ``provider_kind`` (when given)
    restricts the entry pool to that kind. Never raises for unknown IDs.
    """
    catalog = _models_cached()
    defaults = catalog.get("defaults") or {}
    entries = [e for e in (catalog.get("models") or []) if isinstance(e, dict)]
    kind_filter = str(provider_kind or "").strip().lower() or None
    pool = [
        e for e in entries
        if kind_filter is None or str(e.get("provider_kind") or "").lower() == kind_filter
    ]
    normalized = str(model_id or "").strip().lower()
    variants = _variants(normalized)

    hit: dict[str, Any] | None = None
    for variant in variants:
        hit = next((e for e in pool if str(e.get("id") or "").lower() == variant), None)
        if hit is not None:
            break
    if hit is None and normalized:
        best: dict[str, Any] | None = None
        best_len = -1
        for entry in pool:
            entry_id = str(entry.get("id") or "").lower()
            if len(entry_id) < 2:
                continue
            for variant in variants:
                if variant.startswith(entry_id) and len(entry_id) > best_len:
                    best = entry
                    best_len = len(entry_id)
        hit = best

    source = hit if hit is not None else defaults
    return ModelCapabilities(
        model_id=str(model_id or ""),
        matched=hit is not None,
        matched_id=str(hit.get("id")) if hit is not None else None,
        provider_kind=str(hit.get("provider_kind")) if hit is not None else None,
        context_window_tokens=int(source.get("context_window_tokens") or 0),
        max_output_tokens=int(source.get("max_output_tokens") or 0),
        recommended_chunk_chars=int(source.get("recommended_chunk_chars") or 0),
        supports_streaming=bool(source.get("supports_streaming", False)),
    )
