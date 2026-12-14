"""Markdown exporter, v1.1 output layout and best-effort thumbnail conversion.

The Markdown file is the only required output; the thumbnail is optional. A
failed image never costs a transcript or an archive entry.

v1.1 keeps each channel in ``Output/<Channel>/`` with three segregated folders:
``Transcript/`` for new transcripts, ``Summary/`` for AI summaries and
``assets/`` for thumbnails shared by both. Legacy v1.0 ``Output/<Channel>/*.md``
transcripts are never moved or rewritten and remain discoverable.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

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
MAX_PATH_LEN = 240
TRANSCRIPT_SUBDIR = "Transcript"
SUMMARY_SUBDIR = "Summary"
ASSETS_SUBDIR = "assets"
DISCOVERY_EXCLUDED_DIRS = {SUMMARY_SUBDIR.lower(), ASSETS_SUBDIR.lower(), "__pycache__"}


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


# A leading ``---`` block is metadata, never document prose (Studio/PDF/HTML).
LEADING_FRONTMATTER_RE = re.compile(
    r"\A\ufeff?---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|\Z)",
    re.MULTILINE | re.DOTALL,
)


def unquote_yaml_scalar(raw: Any) -> str:
    """Decode a scalar written by :func:`yaml_quote` (double or single quoted)."""
    text = str(raw or "").strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        inner = text[1:-1]
        out: list[str] = []
        index = 0
        escapes = {"n": "\n", "r": "\r", "t": "\t"}
        while index < len(inner):
            char = inner[index]
            if char == "\\" and index + 1 < len(inner):
                nxt = inner[index + 1]
                out.append(escapes.get(nxt, nxt))
                index += 2
                continue
            out.append(char)
            index += 1
        return "".join(out)
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    return text


def split_frontmatter(text: Any) -> tuple[dict[str, str], str]:
    """Return ``(flat scalar keys, body)`` for one leading YAML block.

    Nested lists (``sources:``) are skipped: only ``key: scalar`` lines belong
    to the flat map. Documents without a closed leading block are returned
    unchanged with an empty map.
    """
    raw = str(text or "")
    match = LEADING_FRONTMATTER_RE.match(raw)
    if not match:
        return {}, raw
    flat: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if not line or line[0].isspace() or line.lstrip().startswith("-"):
            continue
        key, separator, value = line.partition(":")
        if separator and key.strip():
            flat[key.strip()] = unquote_yaml_scalar(value)
    return flat, raw[match.end():]


def strip_leading_frontmatter(text: Any) -> str:
    """Drop a leading YAML frontmatter block before HTML/PDF rendering."""
    return LEADING_FRONTMATTER_RE.sub("", str(text or ""), count=1)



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
    """Return YYYY-MM-DD from YYYYMMDD or an already-formatted date."""
    raw = str(upload_date or "").strip()
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        try:
            return datetime.strptime(raw, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            pass
    if len(raw) == 8 and raw.isdigit():
        try:
            return datetime.strptime(raw, "%Y%m%d").strftime("%Y-%m-%d")
        except ValueError:
            pass
    return date.today().strftime("%Y-%m-%d")


def channel_dir_for(root: Path | str, channel: Any) -> Path:
    """Resolve the sanitized channel folder without creating it."""
    return Path(root) / sanitize_component(channel, fallback="Unknown Channel")


def transcript_dir_for(root: Path | str, channel: Any) -> Path:
    """Resolve ``Output/<Channel>/Transcript/``."""
    return channel_dir_for(root, channel) / TRANSCRIPT_SUBDIR


def summary_dir_for(root: Path | str, channel: Any) -> Path:
    """Resolve ``Output/<Channel>/Summary/`` (created by the summary writer)."""
    return channel_dir_for(root, channel) / SUMMARY_SUBDIR


def assets_dir_for(root: Path | str, channel: Any) -> Path:
    """Resolve the shared ``Output/<Channel>/assets/`` folder."""
    return channel_dir_for(root, channel) / ASSETS_SUBDIR


def _fitted_path(
    root: Path | str,
    channel: Any,
    subdir: str,
    published: Any,
    title: Any,
    *,
    tag: str | None = None,
    extension: str = ".md",
    max_len: int = MAX_PATH_LEN,
) -> Path:
    """Build a sanitized dated path, trimming the title to fit ``max_len``."""
    directory = channel_dir_for(root, channel) / subdir
    prefix = f"{format_date(published)} - "
    suffix = f" [{sanitize_component(tag, fallback='Custom', max_len=40)}]" if tag is not None else ""
    ext = extension if str(extension).startswith(".") else f".{extension}"
    title_part = sanitize_component(title, fallback="Untitled", max_len=MAX_COMPONENT_LEN)

    budget = max_len - len(str(directory)) - 1 - len(prefix) - len(suffix) - len(ext)
    if budget < 1:
        # Degenerate root/channel path: keep a minimal name rather than fail.
        title_part = "X"
    else:
        title_part = title_part[:budget].rstrip(". ") or "Untitled"[:budget].rstrip(". ") or "X"
    return directory / f"{prefix}{title_part}{suffix}{ext}"


def build_transcript_path(
    root: Path | str,
    channel: Any,
    published: Any,
    title: Any,
    *,
    extension: str = ".md",
    max_len: int = MAX_PATH_LEN,
) -> Path:
    """Build ``Output/<Channel>/Transcript/<YYYY-MM-DD - Title>.md``."""
    return _fitted_path(
        root, channel, TRANSCRIPT_SUBDIR, published, title,
        extension=extension, max_len=max_len,
    )


def build_summary_path(
    root: Path | str,
    channel: Any,
    published: Any,
    title: Any,
    tag: Any,
    *,
    extension: str = ".md",
    max_len: int = MAX_PATH_LEN,
) -> Path:
    """Build ``Output/<Channel>/Summary/<YYYY-MM-DD - Title [Tag]>.md/.pdf``."""
    return _fitted_path(
        root, channel, SUMMARY_SUBDIR, published, title,
        tag=str(tag if tag is not None else ""), extension=extension, max_len=max_len,
    )


SUMMARY_FIELD_RE = re.compile(r"(?m)^- \*\*(Title|Channel|Date|Source URL|Preset):\*\*\s*(.*?)\s*$")
SUMMARY_TITLE_RE = re.compile(r"(?m)^#\s+Summary:\s*(.+?)\s*$")
STEM_DATE_TITLE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\s+-\s+(.+)$")
SUMMARY_TAG_SUFFIX_RE = re.compile(r"\s+\[[^\[\]]+\]$")


def summary_metadata(text: Any, md_path: Path | str) -> dict[str, str]:
    """Read the standard summary header so exports can rebuild the same stem.

    Falls back to the file name (``<YYYY-MM-DD> - <Title> [Tag].md``), then to the
    containing ``Summary`` folder, so legacy or hand-edited files still export.
    """
    source = Path(md_path)
    body = str(text or "")
    fields = {
        match.group(1).strip().lower(): match.group(2).strip()
        for match in SUMMARY_FIELD_RE.finditer(body)
    }
    title_heading = SUMMARY_TITLE_RE.search(body)

    stem = source.stem
    stem_date = ""
    stem_title = ""
    stem_match = STEM_DATE_TITLE_RE.match(stem)
    if stem_match:
        stem_date = stem_match.group(1)
        stem_title = SUMMARY_TAG_SUFFIX_RE.sub("", stem_match.group(2)).strip()

    title = fields.get("title") or (title_heading.group(1).strip() if title_heading else "") or stem_title or stem
    published = fields.get("date") or stem_date
    channel = fields.get("channel") or ""
    if not channel:
        parent = source.parent
        channel = (parent.parent if parent.name.lower() == SUMMARY_SUBDIR.lower() else parent).name
    return {
        "title": title,
        "channel": channel,
        "date": published,
        "preset": fields.get("preset", ""),
        "url": fields.get("source url", ""),
    }


def _ensure_within_root(path: Path | str, root: Path | str) -> Path:
    """Resolve ``path`` and refuse anything outside ``root`` (traversal guard)."""
    resolved = Path(path).resolve()
    resolved_root = Path(root).resolve()
    if resolved != resolved_root and resolved_root not in resolved.parents:
        raise PermissionError(f"Refusing to write outside the output folder: {resolved}")
    return resolved


def save_flowchart_svgs(
    diagrams: Sequence[Mapping[str, Any]],
    root: Path | str,
    channel: Any,
    published: Any,
    title: Any,
    *,
    theme: str = "light",
    directory: Path | str | None = None,
) -> list[Path]:
    """Write ``<stem> [Diagram N].svg`` sidecars for validated diagrams.

    Shared by the automatic summary writer and the manual bridge export, so both
    produce byte-identical filenames from ``_fitted_path()``. ``directory`` lets
    the caller keep the files beside the ``.md`` (defaults to the canonical
    ``Output/<Channel>/Summary`` folder). Every target must resolve inside
    ``root``; writes are atomic.
    """
    import flowchart_render

    root_path = Path(root).resolve()
    paths: list[Path] = []
    for index, diagram in enumerate(diagrams, start=1):
        svg = flowchart_render.render_svg(diagram, theme, index=index - 1)
        target = _fitted_path(
            root_path, channel, SUMMARY_SUBDIR, published, title,
            tag=f"Diagram {index}", extension=".svg",
        )
        if directory is not None:
            target = Path(directory) / target.name
        safe = _ensure_within_root(target, root_path)
        atomic_write_text(safe, svg)
        paths.append(safe)
    return paths


def discover_transcripts(source: Any) -> list[Path]:
    """Find transcript ``.md`` files from a file, a list of files, or a folder.

    Supports both the v1.1 ``Output/<Channel>/Transcript/*.md`` layout and
    legacy v1.0 ``Output/<Channel>/*.md`` files. A folder may be an ``Output``
    root or a single channel folder. Anything under ``Summary/`` or ``assets/``
    is ignored. Results are de-duplicated and returned in path order.
    """
    if source is None:
        return []
    candidates = source if isinstance(source, (list, tuple, set, frozenset)) else [source]
    found: list[Path] = []
    seen: set[str] = set()

    def add(path: Path) -> None:
        if path.suffix.lower() != ".md" or str(path) in seen:
            return
        seen.add(str(path))
        found.append(path)

    for candidate in candidates:
        path = Path(candidate)
        if path.is_dir():
            for child in sorted(path.rglob("*.md"), key=lambda item: item.as_posix().lower()):
                parts = [part.lower() for part in child.relative_to(path).parts]
                if any(part in DISCOVERY_EXCLUDED_DIRS for part in parts[:-1]):
                    continue
                # <dir>/*.md, <dir>/Transcript/*.md, <Output>/<channel>/*.md,
                # <Output>/<channel>/Transcript/*.md and the deeper
                # <Output>/_Meetings/<event>/Transcript/*.md (Stage 3). Any
                # file whose parent is a Transcript/ folder is a transcript;
                # helper folders are excluded above.
                if len(parts) in (1, 2) or parts[-2] == TRANSCRIPT_SUBDIR.lower():
                    add(child)
        elif path.is_file():
            if not any(part.lower() in DISCOVERY_EXCLUDED_DIRS for part in path.parts[:-1]):
                add(path)
    return found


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
        # Transcripts live in Transcript/; thumbnails stay shared in assets/.
        frontmatter.extend([f"![Thumbnail](../assets/{video_id}.jpg)", ""])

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
    """Append a non-fatal, scrubbed warning (thin adapter to error_log)."""
    from error_log import record_warn  # local import avoids a module cycle

    record_warn(message, video_id=video_id or "-")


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

    root = Path(output_root) if output_root else resolve_output_dir(config)
    transcript_dir = transcript_dir_for(root, channel)
    transcript_dir.mkdir(parents=True, exist_ok=True)

    thumbnail = download_thumbnail(metadata, video_id, assets_dir_for(root, channel))
    markdown = render_markdown(
        metadata,
        grouped,
        video_id,
        thumbnail_saved=thumbnail is not None,
        track=track,
        cues=cues,
    )

    written = {"md": build_transcript_path(root, channel, published, title)}
    atomic_write_text(written["md"], markdown)

    append_archive(video_id)
    cleanup_temp(video_id)
    return {
        **written,
        "thumbnail": thumbnail,
        "channel_dir": channel_dir_for(root, channel),
        "transcript_dir": transcript_dir,
        "summary_dir": summary_dir_for(root, channel),
    }


def write_summary_bundle(
    md_path: Path | str,
    folder: Path | str,
    *,
    root: Path | str,
    theme: str = "light",
    log_cb: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Write consistent ``.md`` + ``.html`` + ``.pdf`` copies into one folder.

    The destination folder and the source summary are both validated against
    ``root``; every file is written atomically and the source ``.md`` is only
    ever read. A failed HTML/PDF render keeps what was already written and
    reports ``ok: False`` with the exporter's own message.
    """
    # Lazy imports: html_exporter/pdf_exporter import this module at load time.
    from html_exporter import export_markdown_to_html
    from pdf_exporter import export_markdown_to_pdf

    files: dict[str, str | None] = {"md": None, "html": None, "pdf": None}
    try:
        source = _ensure_within_root(md_path, root)
        target_dir = _ensure_within_root(folder, root)
        text = source.read_text(encoding="utf-8")
    except Exception as exc:
        return {
            "ok": False,
            "folder": None,
            "files": files,
            "message": f"[WARN] Bundle export skipped: {exc}",
        }

    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        md_target = target_dir / source.name
        if md_target.resolve() != source:
            atomic_write_text(md_target, text)
        files["md"] = str(md_target.resolve())

        html_target = target_dir / f"{source.stem}.html"
        html_result = export_markdown_to_html(
            source,
            destination=html_target,
            output_root=root,
            log_cb=log_cb,
        )
        if not getattr(html_result, "ok", False):
            return {
                "ok": False,
                "folder": str(target_dir),
                "files": files,
                "message": getattr(html_result, "message", "[WARN] HTML export failed"),
            }
        files["html"] = str(Path(html_result.path).resolve())

        pdf_target = target_dir / f"{source.stem}.pdf"
        pdf_result = export_markdown_to_pdf(source, pdf_path=pdf_target, log_cb=log_cb)
        if not getattr(pdf_result, "ok", False):
            return {
                "ok": False,
                "folder": str(target_dir),
                "files": files,
                "message": getattr(pdf_result, "message", "[WARN] PDF export failed"),
            }
        files["pdf"] = str(Path(pdf_result.pdf_path).resolve())
        return {
            "ok": True,
            "folder": str(target_dir),
            "files": files,
            "message": "Bundle exported successfully.",
        }
    except Exception as exc:
        return {
            "ok": False,
            "folder": None,
            "files": files,
            "message": f"[WARN] Bundle export failed: {exc}",
        }
