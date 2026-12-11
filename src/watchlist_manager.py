"""Watched channels & playlists store and sync engine (ADR 0010 §3).

State lives at ``data/watchlist.json`` beside the other portable user state
(gitignored, excluded from the portable ZIP). Sync is metadata-only: the
external ``bin/yt-dlp.exe`` lists a source's recent videos via
``ytdlp_engine.list_watch_source`` and the discovered IDs are diffed against
``data/archive.txt`` plus each item's ``dismissed_video_ids`` to produce the
exact unseen new videos. Downloading stays with the existing batch pipeline.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import ytdlp_engine
from config_manager import DATA_DIR, VIDEO_ID_RE, atomic_write_text, read_archive

WATCHLIST_VERSION = 1
WATCHLIST_PATH = DATA_DIR / "watchlist.json"
DEFAULT_MAX_ITEMS = 25
MIN_MAX_ITEMS = 1
MAX_MAX_ITEMS = 100
MAX_LABEL_CHARS = 120

FetchListing = Callable[..., dict[str, Any]]


def _resolve_path(path: Path | str | None = None) -> Path:
    return Path(path) if path is not None else WATCHLIST_PATH


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_item_id() -> str:
    return f"wl-{uuid.uuid4().hex[:8]}"


def clamp_max_items(value: Any) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return DEFAULT_MAX_ITEMS
    return max(MIN_MAX_ITEMS, min(number, MAX_MAX_ITEMS))


def _coerce_enabled(value: Any, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    if value is None:
        return default
    return bool(value)


def _valid_video_ids(values: Any) -> list[str]:
    found: list[str] = []
    if isinstance(values, list):
        for value in values:
            candidate = str(value or "").strip()
            if VIDEO_ID_RE.fullmatch(candidate) and candidate not in found:
                found.append(candidate)
    return found


def normalize_video(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    video_id = str(raw.get("video_id") or "").strip()
    if not VIDEO_ID_RE.fullmatch(video_id):
        return None
    duration = raw.get("duration_sec")
    duration_sec: int | None = None
    if isinstance(duration, (int, float)) and not isinstance(duration, bool) and duration >= 0:
        duration_sec = int(round(duration))
    url = str(raw.get("url") or "").strip() or ytdlp_engine.youtube_url(video_id)
    return {
        "video_id": video_id,
        "title": str(raw.get("title") or video_id).strip() or video_id,
        "url": url,
        "channel": str(raw.get("channel") or "").strip(),
        "duration_sec": duration_sec,
        "upload_date": str(raw.get("upload_date") or "").strip(),
    }


def _is_youtube_container_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if host != "youtu.be" and not host.endswith("youtube.com"):
        return False
    return bool(ytdlp_engine.detect_container_kind(url))


def normalize_watch_item(raw: Any) -> dict[str, Any] | None:
    """Coerce one stored/proposed item; None when it is not a valid source."""
    if not isinstance(raw, dict):
        return None
    url = str(raw.get("url") or "").strip()
    if not url or not _is_youtube_container_url(url):
        return None
    kind = str(raw.get("kind") or "").strip().lower()
    if kind not in ("playlist", "channel"):
        kind = ytdlp_engine.detect_container_kind(url)
    if kind not in ("playlist", "channel"):
        return None
    label = str(raw.get("label") or "").strip()[:MAX_LABEL_CHARS] or url
    new_videos: list[dict[str, Any]] = []
    seen: set[str] = set()
    raw_new = raw.get("new_videos")
    if isinstance(raw_new, list):
        for entry in raw_new:
            video = normalize_video(entry)
            if video and video["video_id"] not in seen:
                seen.add(video["video_id"])
                new_videos.append(video)
    return {
        "id": str(raw.get("id") or "").strip() or _new_item_id(),
        "label": label,
        "url": url,
        "kind": kind,
        "max_items": clamp_max_items(raw.get("max_items", DEFAULT_MAX_ITEMS)),
        "enabled": _coerce_enabled(raw.get("enabled"), True),
        "last_checked_at": str(raw.get("last_checked_at") or "").strip(),
        "last_new_count": len(new_videos),
        "dismissed_video_ids": _valid_video_ids(raw.get("dismissed_video_ids")),
        "new_videos": new_videos,
    }


def load_watchlist(path: Path | str | None = None) -> dict[str, Any]:
    """Load the store; missing/corrupt/misshapen files yield an empty store."""
    target = _resolve_path(path)
    empty = {"version": WATCHLIST_VERSION, "items": []}
    if not target.is_file():
        return empty
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return empty
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        return empty
    items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for entry in raw["items"]:
        item = normalize_watch_item(entry)
        if item and item["id"] not in seen_ids:
            seen_ids.add(item["id"])
            items.append(item)
    return {"version": WATCHLIST_VERSION, "items": items}


def save_watchlist(data: dict[str, Any], path: Path | str | None = None) -> dict[str, Any]:
    """Persist the store atomically (normalized) and return what was written."""
    items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    raw_items = data.get("items") if isinstance(data, dict) else None
    if isinstance(raw_items, list):
        for entry in raw_items:
            item = normalize_watch_item(entry)
            if item and item["id"] not in seen_ids:
                seen_ids.add(item["id"])
                items.append(item)
    normalized = {"version": WATCHLIST_VERSION, "items": items}
    atomic_write_text(
        _resolve_path(path),
        json.dumps(normalized, indent=2, ensure_ascii=False) + "\n",
    )
    return normalized


def get_watch_item(item_id: str, path: Path | str | None = None) -> dict[str, Any] | None:
    wanted = str(item_id or "").strip()
    for item in load_watchlist(path)["items"]:
        if item["id"] == wanted:
            return item
    return None


def unseen_new_count(items: Any = None, path: Path | str | None = None) -> int:
    """Total cached unseen videos across items (all items when not given)."""
    if items is None:
        items = load_watchlist(path)["items"]
    total = 0
    for item in items or []:
        if isinstance(item, dict):
            total += len(item.get("new_videos") or [])
    return total


def add_watch_item(payload: Any, path: Path | str | None = None) -> dict[str, Any]:
    """Validate and append a watched source. Raises ValueError with a message."""
    if not isinstance(payload, dict):
        raise ValueError("A playlist or channel URL is required")
    candidate = {
        "id": _new_item_id(),
        "label": str(payload.get("label") or "").strip(),
        "url": str(payload.get("url") or "").strip(),
        "kind": str(payload.get("kind") or "").strip().lower(),
        "max_items": payload.get("max_items", DEFAULT_MAX_ITEMS),
        "enabled": payload.get("enabled", True),
    }
    if not candidate["url"]:
        raise ValueError("A playlist or channel URL is required")
    item = normalize_watch_item(candidate)
    if item is None:
        raise ValueError(
            "URL must be a YouTube playlist or channel link "
            "(for example https://www.youtube.com/playlist?list=... or https://www.youtube.com/@channel/videos)"
        )
    data = load_watchlist(path)
    if any(existing["url"].lower() == item["url"].lower() for existing in data["items"]):
        raise ValueError("This source is already on your watchlist")
    data["items"].append(item)
    save_watchlist(data, path)
    return item


def update_watch_item(
    item_id: str, patch: Any, path: Path | str | None = None
) -> dict[str, Any] | None:
    """Apply an edit (label/url/kind/max_items/enabled); None when unknown."""
    wanted = str(item_id or "").strip()
    if not isinstance(patch, dict):
        patch = {}
    data = load_watchlist(path)
    for index, item in enumerate(data["items"]):
        if item["id"] != wanted:
            continue
        merged = dict(item)
        for key in ("label", "url", "kind", "max_items", "enabled"):
            if key in patch:
                merged[key] = patch[key]
        normalized = normalize_watch_item(merged)
        if normalized is None:
            raise ValueError(
                "URL must be a YouTube playlist or channel link "
                "(for example https://www.youtube.com/playlist?list=... or https://www.youtube.com/@channel/videos)"
            )
        normalized["id"] = item["id"]
        normalized["last_checked_at"] = item["last_checked_at"]
        normalized["dismissed_video_ids"] = item["dismissed_video_ids"]
        normalized["new_videos"] = item["new_videos"]
        normalized["last_new_count"] = len(item["new_videos"])
        data["items"][index] = normalized
        save_watchlist(data, path)
        return normalized
    return None


def delete_watch_item(item_id: str, path: Path | str | None = None) -> bool:
    wanted = str(item_id or "").strip()
    data = load_watchlist(path)
    remaining = [item for item in data["items"] if item["id"] != wanted]
    if len(remaining) == len(data["items"]):
        return False
    data["items"] = remaining
    save_watchlist(data, path)
    return True


def dismiss_watch_videos(
    item_id: str, video_ids: Any, path: Path | str | None = None
) -> dict[str, Any] | None:
    """Mark videos seen: remember their IDs and drop them from new_videos."""
    wanted = str(item_id or "").strip()
    data = load_watchlist(path)
    for item in data["items"]:
        if item["id"] != wanted:
            continue
        dismissed = list(item["dismissed_video_ids"])
        for video_id in _valid_video_ids(video_ids):
            if video_id not in dismissed:
                dismissed.append(video_id)
        item["dismissed_video_ids"] = dismissed
        item["new_videos"] = [
            video for video in item["new_videos"] if video["video_id"] not in dismissed
        ]
        item["last_new_count"] = len(item["new_videos"])
        save_watchlist(data, path)
        return item
    return None


def _default_fetch(url: str, max_items: int = DEFAULT_MAX_ITEMS, cookies_path: str = "") -> dict[str, Any]:
    return ytdlp_engine.list_watch_source(url, max_items=max_items, cookies_path=cookies_path)


def diff_unseen(
    videos: Any, *, archive: set[str], dismissed: set[str]
) -> list[dict[str, Any]]:
    """Discovered videos that are neither archived nor dismissed, in order."""
    unseen: list[dict[str, Any]] = []
    seen: set[str] = set()
    if isinstance(videos, list):
        for entry in videos:
            video = normalize_video(entry)
            if not video or video["video_id"] in seen:
                continue
            seen.add(video["video_id"])
            if video["video_id"] in archive or video["video_id"] in dismissed:
                continue
            unseen.append(video)
    return unseen


def _check_result(item_id: str, ok: bool, error: str = "", new_videos: list | None = None,
                  halted: bool = False) -> dict[str, Any]:
    videos = new_videos or []
    return {
        "item_id": item_id,
        "ok": ok,
        "error": error,
        "new_videos": videos,
        "new_count": len(videos),
        "halted": halted,
    }


def check_watch_item(
    item_id: str,
    *,
    cookies_path: str = "",
    archive: set[str] | None = None,
    path: Path | str | None = None,
    fetch: FetchListing | None = None,
) -> dict[str, Any]:
    """List one source and persist its unseen new videos. Never raises."""
    wanted = str(item_id or "").strip()
    data = load_watchlist(path)
    item = next((entry for entry in data["items"] if entry["id"] == wanted), None)
    if item is None:
        return _check_result(wanted, False, f"Unknown watch item: {wanted}")
    archived = read_archive() if archive is None else set(archive)
    listing_fetch = fetch or _default_fetch
    try:
        listing = listing_fetch(
            url=item["url"],
            max_items=item["max_items"],
            cookies_path=cookies_path,
        )
    except ytdlp_engine.RateLimitError as exc:
        return _check_result(wanted, False, str(exc), halted=True)
    except Exception as exc:  # listing failures are per-item, never fatal
        return _check_result(wanted, False, str(exc))
    videos = listing.get("videos") if isinstance(listing, dict) else []
    unseen = diff_unseen(
        videos, archive=archived, dismissed=set(item["dismissed_video_ids"])
    )
    item["new_videos"] = unseen
    item["last_new_count"] = len(unseen)
    item["last_checked_at"] = _now_iso()
    save_watchlist(data, path)
    return _check_result(wanted, True, new_videos=unseen)


def check_all_watch_items(
    *,
    cookies_path: str = "",
    archive: set[str] | None = None,
    path: Path | str | None = None,
    fetch: FetchListing | None = None,
) -> list[dict[str, Any]]:
    """Check every enabled source sequentially; halt the sweep on HTTP 429."""
    results: list[dict[str, Any]] = []
    for item in load_watchlist(path)["items"]:
        if not item["enabled"]:
            continue
        result = check_watch_item(
            item["id"], cookies_path=cookies_path, archive=archive, path=path, fetch=fetch
        )
        results.append(result)
        if result.get("halted"):
            break
    return results
