"""Local meeting / media intake, output routing and STT transcript rendering.

Stage 3 (ADR 0011 §5–§6) turns any supported audio/video file into the same
Library document shape as a YouTube transcript:

``Output/_Meetings/<YYYY-MM-DD_Title>/Transcript/<Title>.md``
``Output/_LocalMedia/<Title>/Transcript/<Title>.md``

The event folder behaves exactly like a channel folder (``Transcript/`` +
``Summary/`` + ``assets/``), so the Library scanner, Document Studio and every
exporter work without special-casing. Nothing here uploads audio; the
orchestration layer owns the provider call.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date as date_cls
from pathlib import Path
from typing import Any

import audio_engine
from audio_engine import SUPPORTED_MEDIA_SUFFIXES, AudioChunk
from caption_parser import format_duration
from config_manager import atomic_write_text
from exporters import MAX_PATH_LEN, sanitize_component, yaml_quote
from prompt_manager import normalize_participants

MEETINGS_DIR = "_Meetings"
LOCAL_MEDIA_DIR = "_LocalMedia"
MEDIA_MODES = ("meeting", "local_media")
MODE_LABELS = {"meeting": "Meeting", "local_media": "Local Media"}

# A small native audio file can go to the provider untouched when ffmpeg is
# missing; anything else needs extraction and/or chunking.
DIRECT_PASSTHROUGH_SUFFIXES = {".mp3", ".m4a", ".wav"}
MAX_DIRECT_BYTES = 18 * 1024 * 1024
MAX_MEDIA_BYTES = 8 * 1024 * 1024 * 1024  # generous guard, not a provider limit
MAX_TITLE_LEN = 80
# Longest preset id the summary target can append (`<title>_<preset>.md`).
MAX_PRESET_ID_LEN = 40

_EXT_SPLIT_RE = re.compile(r"[_\-.]+")


class MediaIntakeError(RuntimeError):
    """Actionable intake failure (missing file, unsupported type, no ffmpeg)."""


@dataclass(frozen=True)
class PreparedAudio:
    """Ordered chunks plus how they were produced."""

    chunks: list[Any]
    workdir: Path
    direct: bool
    duration_sec: float


def supported_extensions() -> list[str]:
    return sorted(SUPPORTED_MEDIA_SUFFIXES)


def clean_title(value: Any, *, fallback: str = "Untitled") -> str:
    """Turn a file stem into a readable, Windows-safe document title."""
    text = str(value or "").strip()
    text = _EXT_SPLIT_RE.sub(" ", text)
    text = " ".join(text.split())
    if text.lower() in ("", "untitled", "audio", "video"):
        text = fallback
    return sanitize_component(text, fallback=fallback, max_len=MAX_TITLE_LEN)


def validate_media_file(path: Path | str) -> dict[str, Any]:
    """Validate one picked file and return its display metadata."""
    target = Path(path)
    if not str(path or "").strip():
        raise MediaIntakeError("No media file was selected.")
    if not target.is_file():
        raise MediaIntakeError(f"Media file not found: {target}")
    suffix = target.suffix.lower()
    if suffix not in SUPPORTED_MEDIA_SUFFIXES:
        supported = ", ".join(supported_extensions())
        raise MediaIntakeError(
            f"Unsupported media type '{suffix or 'none'}'. Supported: {supported}"
        )
    try:
        size = int(target.stat().st_size)
    except OSError as exc:
        raise MediaIntakeError(f"Could not read the media file: {exc}") from exc
    if size <= 0:
        raise MediaIntakeError("The selected media file is empty.")
    if size > MAX_MEDIA_BYTES:
        raise MediaIntakeError("The selected media file is unexpectedly large.")
    return {
        "path": str(target.resolve()),
        "name": target.name,
        "ext": suffix,
        "size_bytes": size,
        "title": clean_title(target.stem),
    }


def resolve_mode(value: Any) -> str:
    mode = str(value or "").strip().lower()
    if mode not in MEDIA_MODES:
        raise MediaIntakeError(
            f"Unknown intake mode '{value}'. Expected 'meeting' or 'local_media'."
        )
    return mode


def mode_label(value: Any) -> str:
    return MODE_LABELS.get(str(value or "").strip().lower(), "")


def _fitted_safe_title(
    root: Path, mode: str, safe_title: str, when: date_cls
) -> str:
    """Trim a title so the worst-case summary path stays under MAX_PATH.

    The event folder repeats the title and the summary name appends it again:
    ``<root>/<root_dir>/<YYYY-MM-DD_><title>/Summary/<title>_<preset>.md``.
    """
    container = root / (MEETINGS_DIR if mode == "meeting" else LOCAL_MEDIA_DIR)
    prefix = f"{when.strftime('%Y-%m-%d')}_" if mode == "meeting" else ""
    fixed = (
        len(str(container)) + 1 + len(prefix) + 1 + len("Summary") + 1
        + 1 + MAX_PRESET_ID_LEN + len(".md")
    )
    budget = (MAX_PATH_LEN - fixed) // 2
    if budget < 1:
        return "X"
    return safe_title[:budget].rstrip(". ") or "X"


def media_output_plan(
    output_root: Path | str,
    mode: Any,
    title: Any,
    *,
    day: Any = None,
) -> dict[str, Any]:
    """Resolve the event folder and transcript/summary paths for one intake."""
    resolved_mode = resolve_mode(mode)
    when = day if isinstance(day, date_cls) else date_cls.today()
    root = Path(output_root)
    safe_title = _fitted_safe_title(
        root, resolved_mode, clean_title(title), when
    )
    if resolved_mode == "meeting":
        event = f"{when.strftime('%Y-%m-%d')}_{safe_title}"
        document_dir = root / MEETINGS_DIR / event
    else:
        event = safe_title
        document_dir = root / LOCAL_MEDIA_DIR / event
    return {
        "mode": resolved_mode,
        "date": when.strftime("%Y-%m-%d"),
        "event": event,
        "safe_title": safe_title,
        "document_dir": document_dir,
        "transcript_path": document_dir / "Transcript" / f"{safe_title}.md",
        "summary_dir": document_dir / "Summary",
        "assets_dir": document_dir / "assets",
    }


def prepare_audio(
    source: Path | str,
    workdir: Path | str,
    *,
    ffmpeg_available: bool,
    chunk_minutes: int = 25,
    ffmpeg_path: Path | str | None = None,
) -> PreparedAudio:
    """Normalize/chunk a media file, or allow a small native-audio passthrough.

    With ffmpeg available every file goes through the voice-only extractor
    (ADR 0011 §4). Without ffmpeg only a small ``.mp3``/``.m4a``/``.wav`` may
    be uploaded as-is; anything requiring extraction or chunking fails with a
    Settings -> Engine pointer.
    """
    path = Path(source)
    folder = Path(workdir)
    folder.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        raise MediaIntakeError(f"Media file not found: {path}")
    if ffmpeg_available:
        minutes = max(5, min(45, int(chunk_minutes or 25)))
        voice = audio_engine.extract_voice_audio(path, folder, ffmpeg_path=ffmpeg_path)
        chunks = audio_engine.split_audio_chunks(
            voice.path,
            folder,
            max_chunk_sec=minutes * 60,
            ffmpeg_path=ffmpeg_path,
        )
        return PreparedAudio(
            chunks=list(chunks),
            workdir=folder,
            direct=False,
            duration_sec=float(voice.duration_sec or 0.0),
        )
    suffix = path.suffix.lower()
    size = path.stat().st_size
    if suffix in DIRECT_PASSTHROUGH_SUFFIXES and size <= MAX_DIRECT_BYTES:
        chunk = AudioChunk(
            index=0,
            path=path,
            start_sec=0.0,
            duration_sec=0.0,
            size_bytes=size,
        )
        return PreparedAudio(
            chunks=[chunk], workdir=folder, direct=True, duration_sec=0.0
        )
    raise MediaIntakeError(
        "ffmpeg is required to extract or chunk this media file. "
        "Open Settings → Engine and install the audio engine."
    )


def _details_block(
    *,
    day: str,
    mode: str,
    participants: list[str],
    provider: str,
    model: str,
    duration_sec: float,
    source_name: str,
) -> list[str]:
    rows = [f"- **Date:** {day}"]
    if mode:
        rows.append(f"- **Mode:** {mode_label(mode)}")
    if participants:
        rows.append(f"- **Participants:** {', '.join(participants)}")
    if provider:
        model_text = f" ({model})" if model else ""
        rows.append(f"- **STT:** {provider}{model_text}")
    if duration_sec:
        rows.append(f"- **Duration:** {format_duration(duration_sec)}")
    if source_name:
        rows.append(f"- **Source file:** {source_name}")
    return rows


def render_stt_transcript_markdown(
    *,
    title: Any,
    date: Any,
    channel: Any,
    body: str,
    mode: Any = "",
    participants: Any = None,
    provider: str = "",
    model: str = "",
    duration_sec: float = 0.0,
    video_id: str = "",
    url: str = "",
    language: str = "",
    source_type: str = "meeting",
    source_name: str = "",
) -> str:
    """Build a transcript ``.md`` that the whole existing stack understands."""
    clean = clean_title(title)
    when = str(date or "").strip()[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", when):
        when = date_cls.today().strftime("%Y-%m-%d")
    names = normalize_participants(participants)
    resolved_mode = str(mode or "").strip().lower()
    lines = [
        "---",
        f"title: {yaml_quote(clean)}",
        f"video_id: {yaml_quote(video_id)}",
        f"channel: {yaml_quote(str(channel or '').strip())}",
        f"url: {yaml_quote(url)}",
        f"published: {when}",
        f"duration: {yaml_quote(format_duration(duration_sec) if duration_sec else '')}",
        f"language: {yaml_quote(language)}",
        f"caption_source: {yaml_quote('stt:' + provider if provider else 'stt')}",
        f"transcribed_via: {yaml_quote(provider)}",
        f"stt_model: {yaml_quote(model)}",
        f"source_type: {yaml_quote(source_type)}",
    ]
    if resolved_mode:
        lines.append(f"mode: {yaml_quote(resolved_mode)}")
    if names:
        lines.append(f"participants: {yaml_quote(', '.join(names))}")
    if source_name:
        lines.append(f"source_file: {yaml_quote(source_name)}")
    lines.extend(["---", "", f"# {clean}", "", "## Details", ""])
    lines.extend(
        _details_block(
            day=when,
            mode=resolved_mode,
            participants=names,
            provider=provider,
            model=model,
            duration_sec=duration_sec,
            source_name=source_name,
        )
    )
    lines.extend(["", "## Transcript", "", str(body or "").strip(), ""])
    return "\n".join(lines).rstrip() + "\n"


def write_transcript(path: Path | str, markdown: str) -> Path:
    """Write one transcript atomically and return its resolved path."""
    target = Path(path)
    atomic_write_text(target, markdown)
    return target.resolve()


__all__ = [
    "DIRECT_PASSTHROUGH_SUFFIXES",
    "LOCAL_MEDIA_DIR",
    "MAX_DIRECT_BYTES",
    "MEDIA_MODES",
    "MEETINGS_DIR",
    "MediaIntakeError",
    "PreparedAudio",
    "clean_title",
    "media_output_plan",
    "mode_label",
    "prepare_audio",
    "render_stt_transcript_markdown",
    "resolve_mode",
    "supported_extensions",
    "validate_media_file",
    "write_transcript",
]
