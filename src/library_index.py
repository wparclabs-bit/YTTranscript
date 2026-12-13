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

from config_manager import atomic_write_text, resolve_output_dir
from exporters import sanitize_component, split_frontmatter, unquote_yaml_scalar, yaml_quote
from summarizer import parse_transcript_markdown

DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\s+-\s+(.*)$")
TAG_SUFFIX_RE = re.compile(r"^(?P<title>.+?)\s*\[(?P<tag>[^\]]+)\]\s*$")
# v1.8.0 Stage 3: each meeting/local-media event is its own document group
# (Transcript/ + Summary/ + assets/), exactly like a channel folder.
EVENT_ROOT_NAMES = {"_meetings", "_localmedia"}
# v1.11 Wave 1: meta-summaries live in an isolated folder, never a channel.
META_SUMMARIES_DIR_NAME = "_MetaSummaries"
META_CHANNEL_NAME = "Meta-Summaries"
VALID_SOURCE_TYPES = {"youtube", "meeting", "local_media", "meta_summary"}
META_ID_RE = re.compile(r"meta-[A-Za-z0-9_-]+")
META_MODE_LABELS = {
    "master_guide": "Master Guide",
    "comparison_matrix": "Comparison Matrix",
    "actionable_playbook": "Actionable Playbook / SOP",
    "consensus_debate": "Consensus vs. Debate",
    "study_qa": "Study / Q&A Pack",
}
META_MODE_LABEL_BY_TAG = {
    "Master Guide": "Master Guide",
    "Comparison Matrix": "Comparison Matrix",
    "Actionable Playbook": "Actionable Playbook / SOP",
    "Actionable Playbook / SOP": "Actionable Playbook / SOP",
    "Consensus vs Debate": "Consensus vs. Debate",
    "Consensus vs. Debate": "Consensus vs. Debate",
    "Study QA": "Study / Q&A Pack",
    "Study / Q&A Pack": "Study / Q&A Pack",
    "Study Q&A Pack": "Study / Q&A Pack",
}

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


def _detect_source_type(frontmatter_value: Any, hint_path: Path | str | None) -> str:
    """Frontmatter ``source_type:`` wins, then path segments, else youtube."""
    normalized = str(frontmatter_value or "").strip().strip("\"'").lower()
    if normalized in VALID_SOURCE_TYPES:
        return normalized
    parts = {part.casefold() for part in Path(hint_path).parts} if hint_path else set()
    if "_metasummaries" in parts:
        return "meta_summary"
    if "_meetings" in parts:
        return "meeting"
    if "_localmedia" in parts:
        return "local_media"
    return "youtube"


def _yaml_scalar(raw: str) -> str:
    return unquote_yaml_scalar(raw)


def _parse_meta_frontmatter(path: Path) -> tuple[dict[str, str], list[dict[str, str]]]:
    """Parse flat keys plus the nested ``sources:`` list of a meta document."""
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}, []
    if not lines or lines[0].strip() != "---":
        return {}, []
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return {}, []
    flat: dict[str, str] = {}
    sources: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    in_sources = False
    for line in lines[1:end]:
        stripped = line.strip()
        if stripped.startswith("- ") or stripped == "-":
            if in_sources:
                current = {}
                sources.append(current)
                rest = stripped[1:].strip()
                if rest:
                    key, sep, value = rest.partition(":")
                    if sep:
                        current[key.strip()] = _yaml_scalar(value)
                continue
        if line and not line[0].isspace():
            current = None
            key, sep, value = line.partition(":")
            if not sep:
                in_sources = False
                continue
            key = key.strip()
            in_sources = key == "sources"
            if key != "sources":
                flat[key] = _yaml_scalar(value)
            continue
        if in_sources and current is not None and stripped:
            key, sep, value = stripped.partition(":")
            if sep:
                current[key.strip()] = _yaml_scalar(value)
    return flat, sources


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
    frontmatter_source_type = ""
    try:
        parsed = parse_transcript_markdown(path)
        title = parsed.title
        date = parsed.date_str
        url = parsed.video_url
        video_id = parsed.video_id
        channel = parsed.channel
        frontmatter_source_type = getattr(parsed, "source_type", "") or ""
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
        "source_type": _detect_source_type(frontmatter_source_type, channel_dir),
        "_channel_dir": str(channel_dir),
    }


def _meta_summary_record(path: Path) -> dict[str, Any]:
    resolved = path.resolve()
    flat, raw_sources = _parse_meta_frontmatter(path)
    stem_for_split = path.stem
    copy_match = re.search(r"\s*\(\d+\)\s*$", stem_for_split)
    if copy_match and "[" in stem_for_split[: copy_match.start()]:
        stem_for_split = stem_for_split[: copy_match.start()].rstrip()
    date_from_name, base_title, tag = _split_summary_stem(stem_for_split)
    # Strip a trailing collision suffix "(2)" from the base title if present.
    copy_match = re.search(r"\s*\(\d+\)\s*$", base_title)
    if copy_match:
        base_title = base_title[: copy_match.start()].strip()
    title = flat.get("title", "").strip() or base_title or path.stem
    date = flat.get("date", "").strip() or flat.get("published", "").strip() or date_from_name
    meta_id = flat.get("meta_id", "").strip()
    item_id = meta_id if META_ID_RE.fullmatch(meta_id or "") else "meta-" + hashlib.sha1(str(resolved).encode("utf-8")).hexdigest()[:16]
    mode = flat.get("mode", "").strip()
    file_tag = tag.strip()
    mode_label = (
        flat.get("mode_label", "").strip()
        or META_MODE_LABELS.get(mode, "")
        or META_MODE_LABEL_BY_TAG.get(file_tag, "")
        or file_tag
        or "Meta Summary"
    )
    pdf_path = path.with_suffix(".pdf")
    pdf_resolved = str(pdf_path.resolve()) if pdf_path.is_file() else None
    summary = {
        "preset_tag": mode_label,
        "md_path": str(resolved),
        "pdf_path": pdf_resolved,
        "mtime": _mtime(path),
        "updated_at": max(_mtime(path), _mtime(pdf_path if pdf_path.is_file() else None)),
    }

    def _as_int(value: str) -> Any:
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return value

    sources: list[dict[str, str]] = []
    for entry in raw_sources:
        sources.append(
            {
                "ref": str(entry.get("ref", "")).strip(),
                "id": str(entry.get("id", "")).strip(),
                "title": str(entry.get("title", "")).strip(),
                "channel": str(entry.get("channel", "")).strip(),
                "date": str(entry.get("date", "")).strip(),
                "source_type": str(entry.get("source_type", "")).strip(),
                "url": str(entry.get("url", "")).strip(),
            }
        )
    meta = {
        "mode": mode,
        "mode_label": mode_label,
        "focus_topic": flat.get("focus_topic", "").strip(),
        "output_language": flat.get("output_language", "").strip(),
        "strategy": flat.get("strategy", "").strip(),
        "source_count": _as_int(flat.get("source_count", "")) if flat.get("source_count", "") != "" else len(sources),
        "invalid_citations_stripped": _as_int(flat.get("invalid_citations_stripped", "")) if flat.get("invalid_citations_stripped", "") != "" else 0,
        "sources": sources,
    }
    return {
        "id": item_id,
        "title": title,
        "channel": META_CHANNEL_NAME,
        "date": date,
        "url": "",
        "video_id": "",
        "transcript_path": "",
        "thumbnail_path": "",
        "summaries": [summary],
        "updated_at": summary["updated_at"],
        "source_type": "meta_summary",
        "meta": meta,
        "_channel_dir": str(path.parent),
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
    frontmatter_source_type = ""
    try:
        frontmatter_source_type = getattr(parse_transcript_markdown(Path(summary["md_path"])), "source_type", "") or ""
    except Exception:
        flat, _sources = _parse_meta_frontmatter(Path(summary["md_path"]))
        frontmatter_source_type = flat.get("source_type", "")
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
        "source_type": _detect_source_type(frontmatter_source_type, channel_dir),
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
        if entry.name.lower() == META_SUMMARIES_DIR_NAME.lower():
            continue  # isolated: indexed separately in scan_library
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
        meta_dir = root / META_SUMMARIES_DIR_NAME
        if meta_dir.is_dir():
            for md_path in sorted(meta_dir.glob("*.md")):
                if md_path.is_file():
                    items.append(_meta_summary_record(md_path))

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


def _renamed_meta_summary_stem(md_path: Path, safe_title: str) -> str:
    stem = md_path.stem
    copy_suffix = ""
    copy_match = re.search(r"\s*\((\d+)\)\s*$", stem)
    working = stem
    if copy_match and "[" in stem[: copy_match.start()]:
        copy_suffix = f" ({copy_match.group(1)})"
        working = stem[: copy_match.start()].rstrip()
    date, _base, tag = _split_summary_stem(working)
    renamed = f"{date} - {safe_title}" if date else safe_title
    if tag:
        renamed += f" [{tag}]"
    renamed += copy_suffix
    return renamed


def _is_in_meta_summaries(path: Path, root: Path) -> bool:
    meta_dir = (root / META_SUMMARIES_DIR_NAME).resolve()
    return _norm_key(Path(path).resolve().parent) == _norm_key(meta_dir)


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


def _rename_meta_summary_item(
    config: dict[str, Any], root: Path, item: dict[str, Any], title: str
) -> dict[str, Any]:
    safe_title = sanitize_component(title, fallback="Untitled")
    operations: list[tuple[Path, Path]] = []
    updated_summaries: list[dict[str, Any]] = []
    md_sources: list[Path] = []

    def plan_meta(src_value: Any, new_stem: str) -> Path:
        src = _assert_inside_output(Path(src_value), root)
        if not _is_in_meta_summaries(src, root):
            raise PermissionError(f"Meta-summary file is outside _MetaSummaries: {src}")
        dst = _assert_inside_output(src.parent / f"{new_stem}{src.suffix}", root)
        if not _is_in_meta_summaries(dst, root):
            raise PermissionError(f"Meta-summary destination is outside _MetaSummaries: {dst}")
        if _norm_key(dst) != _norm_key(src):
            operations.append((src, dst))
        return dst

    for summary in item.get("summaries", []):
        md_path = Path(summary["md_path"])
        new_stem = _renamed_meta_summary_stem(md_path, safe_title)
        new_md = plan_meta(summary["md_path"], new_stem)
        md_sources.append(_assert_inside_output(md_path, root))
        new_pdf = None
        pdf_value = summary.get("pdf_path")
        if not pdf_value:
            sibling = md_path.with_suffix(".pdf")
            if sibling.is_file():
                pdf_value = str(sibling)
        if pdf_value:
            new_pdf = plan_meta(pdf_value, new_stem)
        updated_summaries.append(
            {
                "md_path": str(new_md),
                "pdf_path": str(new_pdf) if new_pdf is not None else None,
            }
        )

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

    for src in md_sources:
        text = src.read_text(encoding="utf-8", errors="replace")
        rewritten = _rewrite_transcript_title(text, title)
        if rewritten != text:
            atomic_write_text(src, rewritten)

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
    updated["title"] = title
    updated["transcript_path"] = ""
    updated["summaries"] = [
        {**summary, **renamed}
        for summary, renamed in zip(item.get("summaries", []), updated_summaries)
    ]
    return _find_renamed_item(config, updated)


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
    if item.get("source_type") == "meta_summary":
        return _rename_meta_summary_item(config, root, item, title)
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
            atomic_write_text(src, rewritten)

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
    if item.get("source_type") == "meta_summary":
        meta_files: list[Path] = []
        seen: set[str] = set()

        def add_meta(value: Any) -> None:
            if not value:
                return
            candidate = _assert_inside_output(Path(value), root)
            if not _is_in_meta_summaries(candidate, root):
                raise PermissionError(f"Meta-summary file is outside _MetaSummaries: {candidate}")
            key = _norm_key(candidate)
            if key not in seen:
                seen.add(key)
                meta_files.append(candidate)

        for summary in item.get("summaries", []):
            add_meta(summary.get("md_path"))
            add_meta(summary.get("pdf_path"))
            md_value = summary.get("md_path")
            if md_value:
                add_meta(str(Path(md_value).with_suffix(".pdf")))
        files = meta_files
    else:
        # A source item's own files never include _MetaSummaries documents:
        # scan isolation means they are not attached to source records.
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


#: Frontmatter keys written by v1.13.0 (actual provider-reported usage).
USAGE_FRONTMATTER_KEYS = (
    "ai_provider", "ai_model", "input_tokens", "output_tokens",
    "total_tokens", "ai_calls", "usage_partial",
)


def _usage_count(front: dict[str, Any], key: str) -> int | None:
    """Parse a non-negative integer field; ``None`` when absent or invalid."""
    raw = front.get(key)
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    text = str(raw).strip()
    if not text.isdigit():
        return None
    return int(text)


def usage_metadata(front: dict[str, Any] | None) -> dict[str, Any] | None:
    """Validate an extracted frontmatter map into the public usage contract.

    Only non-negative integers survive; a document without a complete token
    triplet yields ``None`` (never a fabricated zero-usage record).
    """
    data = dict(front or {})
    if not data:
        return None
    input_tokens = _usage_count(data, "input_tokens")
    output_tokens = _usage_count(data, "output_tokens")
    total_tokens = _usage_count(data, "total_tokens")
    if input_tokens is None or output_tokens is None or total_tokens is None:
        return None
    calls = _usage_count(data, "ai_calls")
    partial = str(data.get("usage_partial") or "").strip().lower() in {"true", "yes", "1"}
    return {
        "provider": str(data.get("ai_provider") or "").strip(),
        "model": str(data.get("ai_model") or "").strip(),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "calls": 0 if calls is None else calls,
        "partial": partial,
    }


def read_usage_metadata(path: Path | str) -> dict[str, Any] | None:
    """Read the validated usage block of one Markdown document (best effort)."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return None
    front, _body = split_frontmatter(text)
    return usage_metadata(front)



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
