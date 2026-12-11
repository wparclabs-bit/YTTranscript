"""Read-only library scanner for the v1.3 Master-Detail Library rail.

Scans the configured ``Output/`` tree without modifying it, grouping the v1.1
``Transcript/`` + ``Summary/`` + ``assets/`` artifacts and legacy v1.0
``Output/<Channel>/*.md`` transcripts into JSON-serializable records.
"""

from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path
from typing import Any, Iterable

from config_manager import resolve_output_dir
from summarizer import parse_transcript_markdown

DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\s+-\s+(.*)$")
TAG_SUFFIX_RE = re.compile(r"^(?P<title>.+?)\s*\[(?P<tag>[^\]]+)\]\s*$")
# v1.8.0 Stage 3: each meeting/local-media event is its own document group
# (Transcript/ + Summary/ + assets/), exactly like a channel folder.
EVENT_ROOT_NAMES = {"_meetings", "_localmedia"}

MIME_BY_SUFFIX = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".md": "text/markdown",
}


def _path_id(path: Path) -> str:
    return "path-" + hashlib.sha1(str(path.resolve()).encode("utf-8")).hexdigest()[:16]


def _mtime(path: Path | None) -> float:
    if path is None:
        return 0.0
    try:
        return float(path.stat().st_mtime)
    except OSError:
        return 0.0


def _split_summary_stem(stem: str) -> tuple[str, str, str]:
    """Return ``(date, base_title, preset_tag)`` for a summary filename."""
    date = ""
    rest = stem
    date_match = DATE_PREFIX_RE.match(stem)
    if date_match:
        date, rest = date_match.group(1), date_match.group(2)
    tag = ""
    tag_match = TAG_SUFFIX_RE.match(rest)
    if tag_match:
        rest, tag = tag_match.group("title").strip(), tag_match.group("tag").strip()
    return date, rest.strip(), tag


def _transcript_record(path: Path, channel_dir: Path) -> dict[str, Any]:
    try:
        parsed = parse_transcript_markdown(path)
        title = parsed.title
        date = parsed.date_str
        url = parsed.video_url
        video_id = parsed.video_id
        channel = parsed.channel
    except Exception:
        stem = path.stem
        date_match = DATE_PREFIX_RE.match(stem)
        date = date_match.group(1) if date_match else ""
        title = date_match.group(2) if date_match else stem
        url = video_id = ""
        channel = channel_dir.name

    thumbnail = None
    if video_id:
        candidate = channel_dir / "assets" / f"{video_id}.jpg"
        if candidate.is_file():
            thumbnail = candidate

    return {
        "id": video_id or _path_id(path),
        "title": title,
        "channel": channel or channel_dir.name,
        "date": date,
        "url": url,
        "video_id": video_id,
        "transcript_path": str(path.resolve()),
        "thumbnail_path": str(thumbnail.resolve()) if thumbnail else None,
        "summaries": [],
        "updated_at": _mtime(path),
        "_channel_dir": str(channel_dir),
    }


def _media_preset_from_stem(stem: str, title: str) -> str | None:
    """Return the ``<title>_<preset>`` suffix, or None for a non-media name."""
    title = str(title or "").strip()
    if not title or len(stem) <= len(title) or stem[len(title)] != "_":
        return None
    if stem[: len(title)].casefold() != title.casefold():
        return None
    return stem[len(title) + 1 :].strip()


def _summary_record(channel_dir: Path, md_path: Path) -> dict[str, Any]:
    date, base_title, tag = _split_summary_stem(md_path.stem)
    pdf_path = md_path.with_suffix(".pdf")
    return {
        "date": date,
        "title": base_title,
        "preset_tag": tag or "Summary",
        "md_path": str(md_path.resolve()),
        "pdf_path": str(pdf_path.resolve()) if pdf_path.is_file() else None,
        "mtime": _mtime(md_path),
        "updated_at": max(_mtime(md_path), _mtime(pdf_path if pdf_path.is_file() else None)),
    }


def _summary_only_record(
    channel_dir: Path, summary: dict[str, Any], fallback_title: str
) -> dict[str, Any]:
    return {
        "id": _path_id(Path(summary["md_path"])),
        "title": summary["title"] or fallback_title,
        "channel": channel_dir.name,
        "date": summary["date"],
        "url": "",
        "video_id": "",
        "transcript_path": None,
        "thumbnail_path": None,
        "summaries": [summary],
        "updated_at": summary["updated_at"],
        "_channel_dir": str(channel_dir),
    }


def _attach_summaries(
    records: list[dict[str, Any]],
    channel_dir: Path,
    *,
    media: bool = False,
) -> list[dict[str, Any]]:
    summary_dir = channel_dir / "Summary"
    if not summary_dir.is_dir():
        return records
    by_title = {
        (record["title"].strip().lower(), record["date"]): record for record in records
    }
    for md_path in sorted(summary_dir.glob("*.md")):
        summary = _summary_record(channel_dir, md_path)
        if media and len(records) == 1:
            preset = _media_preset_from_stem(md_path.stem, records[0]["title"])
            if preset is not None:
                summary["date"] = records[0]["date"]
                summary["title"] = records[0]["title"]
                summary["preset_tag"] = preset or "Summary"
                records[0]["summaries"].append(summary)
                records[0]["updated_at"] = max(
                    records[0]["updated_at"], summary["updated_at"]
                )
                continue
        key = (summary["title"].strip().lower(), summary["date"])
        record = by_title.get(key)
        if record is None:
            record = _summary_only_record(channel_dir, summary, md_path.stem)
            records.append(record)
            by_title[key] = record
        else:
            record["summaries"].append(summary)
            record["updated_at"] = max(record["updated_at"], summary["updated_at"])
    return records


def _document_groups(root: Path) -> list[tuple[Path, bool]]:
    """Yield ``(folder, is_media_event)`` for every document group under Output.

    A normal channel folder is one group. ``_Meetings``/``_LocalMedia`` are
    containers: each immediate event folder is its own group.
    """
    groups: list[tuple[Path, bool]] = []
    for entry in sorted(root.iterdir(), key=lambda item: item.name.lower()):
        if not entry.is_dir():
            continue
        if entry.name.lower() in EVENT_ROOT_NAMES:
            for child in sorted(entry.iterdir(), key=lambda item: item.name.lower()):
                if child.is_dir():
                    groups.append((child, True))
            continue
        groups.append((entry, False))
    return groups


def _channel_transcripts(channel_dir: Path) -> Iterable[Path]:
    seen: set[Path] = set()
    transcript_dir = channel_dir / "Transcript"
    if transcript_dir.is_dir():
        for path in sorted(transcript_dir.glob("*.md")):
            if path.is_file() and path not in seen:
                seen.add(path)
                yield path
    # Legacy v1.0 transcripts live directly under Output/<Channel>/.
    for path in sorted(channel_dir.glob("*.md")):
        if path.is_file() and path not in seen:
            seen.add(path)
            yield path


def scan_library(config: dict[str, Any], query: str = "", channel: str = "") -> dict[str, Any]:
    """Return ``{items, channels, count}`` sorted newest-first."""
    root = resolve_output_dir(config)
    items: list[dict[str, Any]] = []
    if root.is_dir():
        for group_dir, is_media in _document_groups(root):
            records = [
                _transcript_record(path, group_dir)
                for path in _channel_transcripts(group_dir)
            ]
            records = _attach_summaries(records, group_dir, media=is_media)
            items.extend(records)

    channels = sorted({item["channel"] for item in items}, key=str.lower)
    needle = str(query or "").strip().lower()
    wanted_channel = str(channel or "").strip().lower()
    filtered: list[dict[str, Any]] = []
    for item in items:
        if wanted_channel and item["channel"].lower() != wanted_channel:
            continue
        if needle and not any(
            needle in str(item.get(field, "")).lower()
            for field in ("title", "channel", "date", "url", "video_id")
        ):
            continue
        filtered.append(item)

    for item in filtered:
        item.pop("_channel_dir", None)
        item["summaries"].sort(key=lambda summary: summary["mtime"], reverse=True)
    filtered.sort(key=lambda item: (item["updated_at"], item["title"].lower()), reverse=True)
    return {"items": filtered, "channels": channels, "count": len(filtered)}


def _allowed_roots(config: dict[str, Any] | None, allowed_roots: Iterable[Path | str] | None) -> list[Path]:
    roots: list[Path] = []
    if config:
        roots.append(resolve_output_dir(config).resolve())
    for root in allowed_roots or ():
        roots.append(Path(root).resolve())
    return roots


def _validate_path(
    path: str | Path,
    config: dict[str, Any] | None,
    allowed_roots: Iterable[Path | str] | None,
) -> Path:
    candidate = Path(path).resolve()
    roots = _allowed_roots(config, allowed_roots)
    if not roots:
        raise PermissionError("No allowed root supplied for document access")
    if not any(candidate == root or root in candidate.parents for root in roots):
        raise PermissionError(f"Path is outside the allowed library: {candidate}")
    if not candidate.is_file():
        raise FileNotFoundError(str(candidate))
    return candidate


def read_document(
    path: str | Path,
    *,
    config: dict[str, Any] | None = None,
    allowed_roots: Iterable[Path | str] | None = None,
) -> str:
    """Read a UTF-8 Markdown/text document inside the library roots."""
    candidate = _validate_path(path, config, allowed_roots)
    return candidate.read_text(encoding="utf-8", errors="replace")


def file_data_url(
    path: str | Path,
    *,
    config: dict[str, Any] | None = None,
    allowed_roots: Iterable[Path | str] | None = None,
) -> str | None:
    """Return a compact ``data:<mime>;base64,...`` URL for an allowed file."""
    try:
        candidate = _validate_path(path, config, allowed_roots)
    except (PermissionError, FileNotFoundError):
        return None
    mime = MIME_BY_SUFFIX.get(candidate.suffix.lower(), "application/octet-stream")
    payload = base64.b64encode(candidate.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{payload}"


def thumbnail_data_url(
    path: str | Path,
    *,
    config: dict[str, Any] | None = None,
    allowed_roots: Iterable[Path | str] | None = None,
) -> str | None:
    """Data URL helper for thumbnails (JPEG/PNG); ``None`` when unreadable."""
    return file_data_url(path, config=config, allowed_roots=allowed_roots)
