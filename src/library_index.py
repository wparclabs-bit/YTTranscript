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
from exporters import sanitize_component, yaml_quote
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


MAX_LIBRARY_TITLE_LENGTH = 200


def validate_library_title(title: Any) -> str:
    """Return a trimmed library title or raise ``ValueError``."""
    text = str(title or "").strip()
    if not text:
        raise ValueError("Title cannot be empty.")
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        raise ValueError("Title cannot contain control characters.")
    if "/" in text or "\\" in text:
        raise ValueError("Title cannot contain path separators.")
    if len(text) > MAX_LIBRARY_TITLE_LENGTH:
        raise ValueError(f"Title is too long (max {MAX_LIBRARY_TITLE_LENGTH} characters).")
    return text


def _output_root(config: dict[str, Any]) -> Path:
    return resolve_output_dir(config).resolve()


def _assert_inside_output(path: Path, root: Path) -> Path:
    candidate = Path(path).resolve()
    if candidate == root or root not in candidate.parents:
        raise PermissionError(f"Path is outside the library output folder: {candidate}")
    return candidate


def _norm_key(path: Path) -> str:
    return str(Path(path).resolve()).casefold()


def _resolve_library_item(config: dict[str, Any], item_id: Any) -> dict[str, Any]:
    """Resolve a library item by id, or by an exact in-library file path.

    Path-shaped identifiers are only ever matched against files the scan
    already lists inside the resolved output root; anything outside raises
    ``PermissionError`` before any filesystem mutation is considered.
    """
    wanted = str(item_id or "").strip()
    if not wanted:
        raise FileNotFoundError("Library item not found: ")
    items = scan_library(config)["items"]
    for item in items:
        if str(item.get("id")) == wanted:
            return item
    raw = Path(wanted)
    if raw.is_absolute() or "/" in wanted or "\\" in wanted:
        root = _output_root(config)
        _assert_inside_output(raw, root)
        candidate = _norm_key(raw)
        for item in items:
            paths = [item.get("transcript_path")]
            paths += [summary.get("md_path") for summary in item.get("summaries", [])]
            if any(path and _norm_key(Path(path)) == candidate for path in paths):
                return item
        raise FileNotFoundError(f"Library item not found: {wanted}")
    raise FileNotFoundError(f"Library item not found: {wanted}")


def _item_files(item: dict[str, Any]) -> list[Path]:
    files: list[Path] = []
    seen: set[str] = set()

    def add(value: Any) -> None:
        if not value:
            return
        key = _norm_key(Path(value))
        if key not in seen:
            seen.add(key)
            files.append(Path(value))

    add(item.get("transcript_path"))
    for summary in item.get("summaries", []):
        add(summary.get("md_path"))
        add(summary.get("pdf_path"))
    add(item.get("thumbnail_path"))
    return files


def _rewrite_transcript_title(text: str, new_title: str) -> str:
    """Update the frontmatter ``title:`` and/or first H1 (parser precedence)."""
    lines = text.splitlines()
    start = 0
    has_frontmatter = bool(lines) and lines[0].strip() == "---"
    if has_frontmatter:
        for index in range(1, len(lines)):
            if lines[index].strip() == "---":
                for inner in range(1, index):
                    if lines[inner].startswith("title:"):
                        lines[inner] = f"title: {yaml_quote(new_title)}"
                        break
                start = index + 1
                break
    for index in range(start, len(lines)):
        if lines[index].startswith("# "):
            lines[index] = f"# {new_title}"
            break
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def _renamed_summary_stem(md_path: Path, old_title: str, safe_title: str) -> str:
    stem = md_path.stem
    # Media-event layout: `<Transcript Title>_<preset>` inside a
    # `_meetings`/`_localmedia` event folder (see `_attach_summaries`).
    group_dir = md_path.parent.parent
    if group_dir.name in EVENT_ROOT_NAMES and _media_preset_from_stem(stem, old_title) is not None:
        preset = _media_preset_from_stem(stem, old_title) or ""
        return f"{safe_title}_{preset}" if preset else safe_title
    date, _base, tag = _split_summary_stem(stem)
    renamed = f"{date} - {safe_title}" if date else safe_title
    if tag:
        renamed += f" [{tag}]"
    return renamed


def _find_renamed_item(config: dict[str, Any], updated: dict[str, Any]) -> dict[str, Any]:
    items = scan_library(config)["items"]
    wanted_paths = {
        _norm_key(Path(value))
        for value in [updated.get("transcript_path")]
        + [summary.get("md_path") for summary in updated.get("summaries", [])]
        if value
    }
    for item in items:
        paths = [item.get("transcript_path")]
        paths += [summary.get("md_path") for summary in item.get("summaries", [])]
        if any(path and _norm_key(Path(path)) in wanted_paths for path in paths):
            return item
    for item in items:
        if str(item.get("id")) == str(updated.get("id")):
            return item
    raise RuntimeError("Renamed library item could not be found after the rename.")


def rename_library_item(config: dict[str, Any], item_id: Any, new_title: Any) -> dict[str, Any]:
    """Rename a library item: transcript/summary files + transcript title.

    Summary linkage in the scan is filename-derived (``(title, date)``), so
    every artifact file is renamed consistently and the transcript's
    frontmatter/H1 title is rewritten. All collision and containment checks
    run before any mutation.
    """
    title = validate_library_title(new_title)
    root = _output_root(config)
    item = _resolve_library_item(config, item_id)
    old_title = str(item.get("title") or "").strip()
    safe_title = sanitize_component(title, fallback="Untitled")

    operations: list[tuple[Path, Path]] = []

    def plan(src_value: Any, new_stem: str) -> Path:
        src = _assert_inside_output(Path(src_value), root)
        dst = _assert_inside_output(src.parent / f"{new_stem}{src.suffix}", root)
        if _norm_key(dst) != _norm_key(src):
            operations.append((src, dst))
        return dst

    new_transcript: Path | None = None
    transcript_path = item.get("transcript_path")
    if transcript_path:
        stem = Path(transcript_path).stem
        date_match = DATE_PREFIX_RE.match(stem)
        new_stem = f"{date_match.group(1)} - {safe_title}" if date_match else safe_title
        new_transcript = plan(transcript_path, new_stem)

    updated_summaries: list[dict[str, Any]] = []
    for summary in item.get("summaries", []):
        md_path = Path(summary["md_path"])
        new_stem = _renamed_summary_stem(md_path, old_title, safe_title)
        new_md = plan(summary["md_path"], new_stem)
        new_pdf = None
        if summary.get("pdf_path"):
            new_pdf = plan(summary["pdf_path"], new_stem)
        updated_summaries.append(
            {
                "md_path": str(new_md),
                "pdf_path": str(new_pdf) if new_pdf is not None else None,
            }
        )

    # Pre-flight: sources exist, destinations are free and unambiguous.
    seen_dsts: set[str] = set()
    for src, dst in operations:
        if not src.is_file():
            raise FileNotFoundError(str(src))
        dst_key = _norm_key(dst)
        if dst_key in seen_dsts:
            raise FileExistsError(f"A library file with that name already exists: {dst.name}")
        if dst.exists():
            raise FileExistsError(f"A library file with that name already exists: {dst.name}")
        seen_dsts.add(dst_key)

    if transcript_path:
        src = _assert_inside_output(Path(transcript_path), root)
        text = src.read_text(encoding="utf-8", errors="replace")
        rewritten = _rewrite_transcript_title(text, title)
        if rewritten != text:
            src.write_text(rewritten, encoding="utf-8")

    moved: list[tuple[Path, Path]] = []
    try:
        for src, dst in operations:
            src.rename(dst)
            moved.append((src, dst))
    except OSError:
        for src, dst in reversed(moved):
            try:
                dst.rename(src)
            except OSError:
                pass
        raise

    updated = dict(item)
    if new_transcript is not None:
        updated["transcript_path"] = str(new_transcript)
    updated["title"] = title
    updated["summaries"] = [
        {**summary, **renamed}
        for summary, renamed in zip(item.get("summaries", []), updated_summaries)
    ]
    return _find_renamed_item(config, updated)


def delete_library_item(config: dict[str, Any], item_id: Any) -> dict[str, Any]:
    """Delete only the resolved item's own files inside the output root."""
    root = _output_root(config)
    item = _resolve_library_item(config, item_id)
    files = [_assert_inside_output(path, root) for path in _item_files(item)]
    removed = 0
    for path in files:
        if path.is_file():
            path.unlink()
            removed += 1
    return {
        "deleted": True,
        "item_id": item.get("id"),
        "title": item.get("title"),
        "removed_files": removed,
    }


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
