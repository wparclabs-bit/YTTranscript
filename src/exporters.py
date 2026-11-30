"""Markdown exporter and best-effort thumbnail conversion.

The Markdown file is the only required output; the thumbnail is optional. A
failed image never costs a transcript or an archive entry.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import requests
from PIL import Image

from config_manager import (
    ERROR_LOG_PATH,
    append_archive,
    atomic_write_text,
    cleanup_temp,
    ensure_layout,
    resolve_output_dir,
)
from caption_parser import Cue, format_clock, format_duration, jump_url, slugify

FORBIDDEN_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
WHITESPACE_RE = re.compile(r"\s+")
RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
MAX_COMPONENT_LEN = 80


def yaml_quote(value: Any) -> str:
    """Quote a YAML scalar, escaping backslashes, quotes and control chars."""
    text = str(value if value is not None else "")
    text = (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'"{text}"'


def sanitize_component(
    name: Any,
    *,
    fallback: str = "Untitled",
    max_len: int = MAX_COMPONENT_LEN,
) -> str:
    """Produce a safe Windows filename component."""
    text = FORBIDDEN_RE.sub(" ", str(name if name is not None else ""))
    text = WHITESPACE_RE.sub(" ", text).strip().rstrip(". ")
    if not text:
        text = fallback
    text = text[:max_len].rstrip(". ")
    if not text:
        text = fallback
    if text.split(".", 1)[0].upper() in RESERVED_NAMES:
        text = "_" + text
    return text


def format_date(upload_date: Any) -> str:
    """Parse YYYYMMDD into YYYY-MM-DD, falling back to today."""
    raw = str(upload_date or "").strip()
    if len(raw) == 8 and raw.isdigit():
        try:
            return datetime.strptime(raw, "%Y%m%d").strftime("%Y-%m-%d")
        except ValueError:
            pass
    return date.today().strftime("%Y-%m-%d")


def _has_chapters(grouped: list[dict[str, Any]]) -> bool:
    return not (len(grouped) == 1 and grouped[0].get("title") == "Transcript")


def _metadata_text(metadata: dict[str, Any], key: str, default: str = "") -> str:
    value = metadata.get(key)
    return str(value).strip() if value is not None and str(value).strip() else default


def render_markdown(
    metadata: dict[str, Any],
    grouped: list[dict[str, Any]],
    video_id: str,
    *,
    thumbnail_saved: bool = False,
    track: dict[str, Any] | None = None,
    cues: list[Cue] | None = None,
) -> str:
    title = _metadata_text(metadata, "title", "Untitled")
    channel = _metadata_text(metadata, "channel", _metadata_text(metadata, "uploader", "Unknown Channel"))
    published = format_date(metadata.get("upload_date"))
    duration_raw = metadata.get("duration")
    duration = format_duration(duration_raw) if duration_raw else ""
    language = (track or {}).get("lang") or _metadata_text(metadata, "language")
    source = (track or {}).get("source") or ""
    url = _metadata_text(metadata, "webpage_url") or f"https://www.youtube.com/watch?v={video_id}"

    frontmatter = [
        "---",
        f"title: {yaml_quote(title)}",
        f"video_id: {yaml_quote(video_id)}",
        f"channel: {yaml_quote(channel)}",
        f"url: {yaml_quote(url)}",
        f"published: {published}",
        f"duration: {yaml_quote(duration)}",
        f"language: {yaml_quote(language)}",
        f"caption_source: {yaml_quote(source)}",
        "---",
        "",
        f"# {title}",
        "",
    ]
    if thumbnail_saved:
        frontmatter.extend([f"![Thumbnail](assets/{video_id}.jpg)", ""])

    chapters = _has_chapters(grouped)
    if chapters:
        frontmatter.append("## Table of Contents")
        for chapter in grouped:
            clock = format_clock(chapter["start_sec"])
            heading = f"{clock} — {chapter['title']}"
            frontmatter.append(f"- [{heading}](#{slugify(heading)})")
        frontmatter.append("")

    description = _metadata_text(metadata, "description")
    if description:
        frontmatter.append("## Description")
        for line in description.splitlines()[:10]:
            frontmatter.append(f"> {line}" if line.strip() else ">")
        frontmatter.extend(["", "---", ""])

    for chapter in grouped:
        clock = format_clock(chapter["start_sec"])
        if chapters:
            heading = f"## [{clock}]({jump_url(video_id, chapter['start_sec'])}) — {chapter['title']}"
        else:
            heading = "## Transcript"
        frontmatter.extend([heading, ""])
        for paragraph in chapter["paragraphs"]:
            stamp = format_clock(paragraph["start_sec"])
            link = jump_url(video_id, paragraph["start_sec"])
            frontmatter.append(f"**[{stamp}]({link})** {paragraph['text']}")
            frontmatter.append("")

    if cues:
        frontmatter.extend(["## Verbatim Transcript", ""])
        for cue in cues:
            frontmatter.append(f"[{format_clock(cue.start_sec)}] {cue.text}")
        frontmatter.append("")

    return "\n".join(frontmatter).rstrip() + "\n"


def log_warning(video_id: str, message: str) -> None:
    """Append a non-fatal warning without using the ERROR severity."""
    ensure_layout()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(ERROR_LOG_PATH, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(f"[{timestamp}] [WARN] [{video_id or '-'}] {message}\n")


def download_thumbnail(
    metadata: dict[str, Any],
    video_id: str,
    dest_dir: Path,
) -> Path | None:
    """Fetch and convert a thumbnail to JPEG. Never raise to the caller."""
    url = _metadata_text(metadata, "thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    destination = Path(dest_dir) / f"{video_id}.jpg"
    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        image = Image.open(BytesIO(response.content))
        if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
            rgba = image.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.getchannel("A"))
            rgb = background
        else:
            rgb = image.convert("RGB")
        destination.parent.mkdir(parents=True, exist_ok=True)
        rgb.save(destination, format="JPEG", quality=90)
        return destination
    except Exception as exc:  # network, decode and filesystem failures are non-fatal
        log_warning(video_id, f"Thumbnail unavailable: {exc}")
        return None


def write_all(
    metadata: dict[str, Any],
    cues: list[Cue],
    grouped: list[dict[str, Any]],
    config: dict[str, Any],
    video_id: str,
    *,
    track: dict[str, Any] | None = None,
    output_root: Path | None = None,
) -> dict[str, Any]:
    """Write the Markdown export (+ optional thumbnail), then archive and clean temp."""
    channel = sanitize_component(
        _metadata_text(metadata, "channel", _metadata_text(metadata, "uploader")),
        fallback="Unknown Channel",
    )
    title = sanitize_component(_metadata_text(metadata, "title"), fallback="Untitled")
    published = format_date(metadata.get("upload_date"))
    base_name = f"{published} - {title}"

    root = Path(output_root) if output_root else resolve_output_dir(config)
    channel_dir = root / channel
    channel_dir.mkdir(parents=True, exist_ok=True)

    thumbnail = download_thumbnail(metadata, video_id, channel_dir / "assets")
    markdown = render_markdown(
        metadata,
        grouped,
        video_id,
        thumbnail_saved=thumbnail is not None,
        track=track,
        cues=cues,
    )

    written = {"md": channel_dir / f"{base_name}.md"}
    atomic_write_text(written["md"], markdown)

    append_archive(video_id)
    cleanup_temp(video_id)
    return {
        **written,
        "thumbnail": thumbnail,
        "channel_dir": channel_dir,
    }
