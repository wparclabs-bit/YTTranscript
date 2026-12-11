"""yt-dlp subprocess wrapper, input resolution and caption-track selection.

The external binary is invoked as a subprocess; it is never imported. Each
invocation carries throttling flags and a single purpose. Only the exact
original-language track is requested -- no wildcards and no translations.

Language matching is base-aware: a video tagged ``en-US`` must still match the
base-language keys YouTube emits (``en`` / ``en-orig``). On auto-dubbed videos
the true original language is resolved from metadata (top-level ``language``,
then the ``format_note`` of the original audio track) before any track is
chosen, and exactly one track key is sent to yt-dlp so multi-track requests
cannot trigger HTTP 429.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from config_manager import (
    HARD_MAX_BATCH,
    TEMP_DIR,
    YTDLP_PATH,
    cleanup_temp,
    log_error,
    read_archive,
)

BASE_FLAGS = ["--sleep-requests", "1.5", "--sleep-subtitles", "5"]
RATE_LIMIT_RE = re.compile(
    r"(HTTP\s*Error\s*429|429\s+Too\s+Many\s+Requests|Too\s+Many\s+Requests)",
    re.IGNORECASE,
)
NO_SUBTITLES_RE = re.compile(r"there are no subtitles", re.IGNORECASE)
VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
ORIG_SUFFIX = "-orig"
WATCH_RE = re.compile(r"[?&]v=(?P<id>[A-Za-z0-9_-]{11})")
SHORT_RE = re.compile(r"(?:youtu\.be/|/shorts/|/live/)(?P<id>[A-Za-z0-9_-]{11})")
LIST_RE = re.compile(r"(?:[?&]list=|/playlist)")
CHANNEL_RE = re.compile(r"/(?:channel/|c/|user/|@)")

GENERIC_LANGUAGES = {"", "und", "zxx", "none"}
# YouTube still emits ISO-639-1 legacy codes for a few languages.
LEGACY_LANGUAGE_ALIASES = {
    "iw": "he",
    "in": "id",
    "ji": "yi",
    "jw": "jv",
    "mo": "ro",
    "tl": "fil",
}
CAPTION_SUFFIXES = {".json3", ".vtt", ".srt", ".ttml", ".ass", ".lrc"}

StatusCallback = Callable[[str], None]


class RateLimitError(RuntimeError):
    """Raised when yt-dlp reports HTTP 429; the queue must halt."""


class CaptionsUnavailable(RuntimeError):
    """Raised when yt-dlp reports the selected caption track does not exist."""


class CaptionDownloadError(RuntimeError):
    """Raised when the caption subprocess fails for a reason other than 429."""


class AudioDownloadError(RuntimeError):
    """Raised when the audio-only download for the STT fallback fails."""


class CancelledError(RuntimeError):
    """Raised when the user cancels while a subprocess is running."""


ACTIVE_PROCESS: subprocess.Popen[str] | None = None
CANCEL_REQUESTED = False


def youtube_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def base_args(cookies_path: str = "") -> list[str]:
    """Throttling flags plus optional cookies, on every yt-dlp call."""
    args = list(BASE_FLAGS)
    if cookies_path and Path(cookies_path).is_file():
        args.extend(["--cookies", str(cookies_path)])
    return args


def cancel() -> None:
    """Terminate the active child process and mark cancellation."""
    global CANCEL_REQUESTED
    CANCEL_REQUESTED = True
    process = ACTIVE_PROCESS
    if process is not None and process.poll() is None:
        try:
            process.terminate()
        except OSError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
            except OSError:
                pass


def run_ytdlp(
    args: list[str],
    *,
    video_id: str = "",
    cwd: Path | None = None,
    on_status: StatusCallback | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run yt-dlp with UTF-8 pipes and no Windows console flash."""
    global ACTIVE_PROCESS, CANCEL_REQUESTED

    if not YTDLP_PATH.is_file():
        raise FileNotFoundError(f"yt-dlp binary not found: {YTDLP_PATH}")
    if CANCEL_REQUESTED:
        raise CancelledError("Batch cancelled before subprocess start")

    command = [str(YTDLP_PATH), *args]
    if on_status:
        on_status("Fetching data..." if "--dump-json" in args else "Processing captions...")

    kwargs: dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if cwd is not None:
        kwargs["cwd"] = str(cwd)
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    CANCEL_REQUESTED = False
    process = subprocess.Popen(command, **kwargs)
    ACTIVE_PROCESS = process
    try:
        stdout, stderr = process.communicate()
    finally:
        ACTIVE_PROCESS = None

    if CANCEL_REQUESTED or process.returncode in (-15, -9):
        raise CancelledError("Batch cancelled during subprocess")
    if RATE_LIMIT_RE.search(stderr or ""):
        log_error(video_id or "-", "HTTP 429 detected; queue halted")
        raise RateLimitError("HTTP 429 detected; queue halted")
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def _iter_input_lines(text: str) -> list[str]:
    return [
        line.strip()
        for line in str(text).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def is_container_url(url: str) -> bool:
    """True for playlist/channel URLs; watch URLs with &list= are not containers."""
    if WATCH_RE.search(url) or "youtu.be/" in url or "/shorts/" in url or "/live/" in url:
        return False
    return bool(LIST_RE.search(url) or CHANNEL_RE.search(url))


def extract_video_ids(text: str) -> list[str]:
    """Extract direct video IDs in first-seen order, ignoring containers."""
    found: list[str] = []
    for line in _iter_input_lines(text):
        if is_container_url(line):
            continue
        match = WATCH_RE.search(line) or SHORT_RE.search(line)
        candidate = match.group("id") if match else (line if VIDEO_ID_RE.fullmatch(line) else "")
        if candidate and candidate not in found:
            found.append(candidate)
    return found


def extract_container_urls(text: str) -> list[str]:
    """Extract playlist/channel URLs in first-seen order."""
    found: list[str] = []
    for line in _iter_input_lines(text):
        if is_container_url(line) and line not in found:
            found.append(line)
    return found


def expand_playlists(
    urls: list[str],
    *,
    archive: set[str] | None = None,
    cap: int = HARD_MAX_BATCH,
    cookies_path: str = "",
    on_status: StatusCallback | None = None,
) -> list[str]:
    """Expand containers with --flat-playlist, then filter and cap."""
    archived = set() if archive is None else archive
    ids: list[str] = []

    def add(video_id: str) -> None:
        if VIDEO_ID_RE.fullmatch(video_id) and video_id not in ids:
            ids.append(video_id)

    for url in urls:
        if len(ids) >= cap:
            break
        if on_status:
            on_status("Expanding playlist...")
        args = [
            *base_args(cookies_path),
            "--flat-playlist",
            "--dump-single-json",
            "--no-playlist",
            url,
        ]
        try:
            result = run_ytdlp(args, on_status=None)
        except RateLimitError:
            raise
        except (CancelledError, OSError) as exc:
            log_error("-", f"Playlist expansion failed for {url}: {exc}")
            continue
        if result.returncode != 0:
            log_error("-", f"Playlist expansion failed for {url}: exit {result.returncode}")
            continue
        try:
            payload = json.loads(result.stdout or "{}")
        except json.JSONDecodeError:
            log_error("-", f"Playlist expansion returned invalid JSON for {url}")
            continue
        for entry in payload.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            candidate = str(entry.get("id") or "")
            if not candidate:
                match = VIDEO_ID_RE.search(str(entry.get("url") or ""))
                candidate = match.group(0) if match else ""
            if candidate and candidate not in archived:
                add(candidate)

    return ids[:cap]


def detect_container_kind(url: str) -> str:
    """Classify a container URL: ``playlist``, ``channel`` or ``""``."""
    text = str(url or "")
    if "?list=" in text or "&list=" in text or "/playlist" in text:
        return "playlist"
    if CHANNEL_RE.search(text):
        return "channel"
    return ""


def _normalize_upload_date(value: Any) -> str:
    text = str(value or "").strip()
    if re.fullmatch(r"\d{8}", text):
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    if re.match(r"\d{4}-\d{2}-\d{2}", text):
        return text[:10]
    return ""


def _flat_entry_video(entry: Any) -> dict[str, Any] | None:
    """Normalize one --flat-playlist entry, or None when it has no video id."""
    if not isinstance(entry, dict):
        return None
    video_id = str(entry.get("id") or "").strip()
    if not VIDEO_ID_RE.fullmatch(video_id):
        match = VIDEO_ID_RE.search(str(entry.get("url") or "")) or VIDEO_ID_RE.search(
            str(entry.get("webpage_url") or "")
        )
        video_id = match.group(0) if match else ""
    if not VIDEO_ID_RE.fullmatch(video_id):
        return None
    raw_url = str(entry.get("url") or entry.get("webpage_url") or "").strip()
    if raw_url.startswith("/"):
        url = "https://www.youtube.com" + raw_url
    elif raw_url and "://" not in raw_url and "watch?v=" in raw_url:
        url = "https://www.youtube.com/" + raw_url.lstrip("/")
    elif raw_url.startswith("http"):
        url = raw_url
    else:
        url = youtube_url(video_id)
    duration = entry.get("duration")
    duration_sec: int | None = None
    if isinstance(duration, (int, float)) and not isinstance(duration, bool) and duration >= 0:
        duration_sec = int(round(duration))
    return {
        "video_id": video_id,
        "title": str(entry.get("title") or video_id).strip() or video_id,
        "url": url,
        "channel": str(entry.get("channel") or entry.get("uploader") or "").strip(),
        "duration_sec": duration_sec,
        "upload_date": _normalize_upload_date(entry.get("upload_date")),
    }


def parse_flat_playlist(payload: Any) -> dict[str, Any]:
    """Parse a ``--flat-playlist --dump-single-json`` payload (playlist or channel).

    Returns ``{"title": str, "videos": [{video_id, title, url, channel,
    duration_sec, upload_date}]}``; never raises on malformed payloads.
    """
    if not isinstance(payload, dict):
        return {"title": "", "videos": []}
    title = str(payload.get("title") or payload.get("channel") or "").strip()
    videos: list[dict[str, Any]] = []
    seen: set[str] = set()
    entries = payload.get("entries")
    if isinstance(entries, list):
        for entry in entries:
            video = _flat_entry_video(entry)
            if video and video["video_id"] not in seen:
                seen.add(video["video_id"])
                videos.append(video)
    return {"title": title, "videos": videos}


def list_watch_source(
    url: str,
    *,
    max_items: int = 25,
    cookies_path: str = "",
    on_status: StatusCallback | None = None,
) -> dict[str, Any]:
    """List a watched playlist/channel's recent videos without downloading.

    Metadata-only ``--flat-playlist --dump-single-json --playlist-end N``
    call (ADR 0010 §3). Honors the configured cookies file so private or
    unlisted sources (e.g. Watch Later) work. Raises ``RateLimitError`` on
    HTTP 429 and ``RuntimeError`` on any other listing failure.
    """
    try:
        limit = int(max_items)
    except (TypeError, ValueError):
        limit = 25
    limit = max(1, min(limit, 100))
    args = [
        *base_args(cookies_path),
        "--flat-playlist",
        "--dump-single-json",
        "--playlist-end",
        str(limit),
        str(url or "").strip(),
    ]
    result = run_ytdlp(args, on_status=on_status)
    if result.returncode != 0:
        detail = _last_error_line(result.stderr or "") or f"yt-dlp exited with {result.returncode}"
        raise RuntimeError(detail)
    try:
        payload = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"yt-dlp returned invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("yt-dlp returned an unexpected listing payload")
    return parse_flat_playlist(payload)


def resolve_queue(
    text: str,
    *,
    use_archive: bool = True,
    cap: int = HARD_MAX_BATCH,
    cookies_path: str = "",
    on_status: StatusCallback | None = None,
) -> list[str]:
    """Direct IDs + expanded containers, deduped, archive-filtered, capped."""
    effective_cap = max(1, min(int(cap), HARD_MAX_BATCH))
    archived = read_archive() if use_archive else set()
    direct = extract_video_ids(text)
    expanded = expand_playlists(
        extract_container_urls(text),
        archive=archived,
        cap=effective_cap,
        cookies_path=cookies_path,
        on_status=on_status,
    )

    ids: list[str] = []
    for candidate in [*direct, *expanded]:
        if candidate in ids:
            continue
        if use_archive and candidate in archived:
            continue
        ids.append(candidate)
    return ids[:effective_cap]


def fetch_metadata(
    video_id: str,
    *,
    cookies_path: str = "",
    on_status: StatusCallback | None = None,
) -> dict[str, Any]:
    """Fetch one video's info JSON without downloading media."""
    args = [
        *base_args(cookies_path),
        "--skip-download",
        "--dump-json",
        "--no-playlist",
        youtube_url(video_id),
    ]
    result = run_ytdlp(args, video_id=video_id, on_status=on_status)
    if result.returncode != 0:
        raise RuntimeError(f"metadata fetch failed: {result.stderr.strip() or result.returncode}")
    for line in (result.stdout or "").splitlines():
        if line.strip():
            payload = json.loads(line)
            if isinstance(payload, dict):
                return payload
    raise RuntimeError("metadata fetch returned no JSON")


def _normalize_language(value: Any) -> str:
    return str(value or "").strip().replace("_", "-").lower()


def _base_language(value: Any) -> str:
    """Primary subtag, with YouTube's legacy ISO-639 codes mapped to modern ones."""
    primary = _normalize_language(value).split("-", 1)[0]
    return LEGACY_LANGUAGE_ALIASES.get(primary, primary)


def _valid_language(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    language = value.strip()
    if _normalize_language(language) in GENERIC_LANGUAGES:
        return None
    return language


def _caption_map(info: dict[str, Any], key: str) -> dict[str, Any]:
    """Read a caption mapping, dropping YouTube's non-caption ``live_chat`` entry."""
    raw = info.get(key) if isinstance(info, dict) else None
    if not isinstance(raw, dict):
        return {}
    tracks: dict[str, Any] = {}
    for name, payload in raw.items():
        name = str(name).strip()
        if not name or name.lower() == "live_chat":
            continue
        tracks[name] = payload
    return tracks


def _orig_language(key: str) -> str | None:
    """Return the language of a ``*-orig`` track key, else ``None``."""
    name = str(key).strip()
    if not name.lower().endswith(ORIG_SUFFIX):
        return None
    return _valid_language(name[: -len(ORIG_SUFFIX)].strip())


def _orig_tracks(automatic: dict[str, Any]) -> dict[str, str]:
    """Map each ``*-orig`` caption key to the language it belongs to."""
    tracks: dict[str, str] = {}
    for key in automatic:
        language = _orig_language(key)
        if language:
            tracks[key] = language
    return tracks


def _best_match(options: dict[str, str], target: str) -> str | None:
    """Pick the key whose language equals ``target``: exact first, then base lang."""
    wanted = _normalize_language(target)
    if not wanted:
        return None
    exact = sorted(key for key, language in options.items()
                   if _normalize_language(language) == wanted)
    if exact:
        return exact[0]
    wanted_base = _base_language(target)
    if not wanted_base:
        return None
    base = sorted(key for key, language in options.items()
                  if _base_language(language) == wanted_base)
    return base[0] if base else None


def _language_from_formats(info: dict[str, Any]) -> str | None:
    """Read the original spoken language from the original audio track's language."""
    formats = info.get("formats") if isinstance(info, dict) else None
    if not isinstance(formats, list):
        return None
    candidates: list[tuple[bool, int, str]] = []
    for fmt in formats:
        if not isinstance(fmt, dict):
            continue
        note = str(fmt.get("format_note") or "").lower()
        if "original" not in note or "dubbed" in note:
            continue
        language = _valid_language(fmt.get("language"))
        if not language:
            continue
        acodec = str(fmt.get("acodec") or "").lower()
        has_audio = bool(acodec) and acodec != "none"
        try:
            preference = int(fmt.get("language_preference") or 0)
        except (TypeError, ValueError):
            preference = 0
        candidates.append((has_audio, preference, language))
    if not candidates:
        return None
    audio = [item for item in candidates if item[0]] or candidates
    best_preference = max(item[1] for item in audio)
    languages = [item[2] for item in audio if item[1] == best_preference]
    counts = Counter(languages)
    return max(counts, key=lambda language: counts[language])


def detect_language(info: dict[str, Any]) -> str | None:
    """Resolve the video's true original spoken language from metadata.

    Order: top-level ``language``, then the original audio format's ``language``
    (multi-audio/auto-dubbed videos), then a single ``*-orig`` auto caption.
    """
    if not isinstance(info, dict):
        return None
    language = _valid_language(info.get("language"))
    if language:
        return language
    inferred = _language_from_formats(info)
    if inferred:
        return inferred
    origins = _orig_tracks(_caption_map(info, "automatic_captions"))
    if not origins:
        return None
    if len(origins) == 1 or len({_base_language(item) for item in origins.values()}) == 1:
        return sorted(origins.values())[0]
    return None


def _make_track(key: str, language: str, kind: str) -> dict[str, str]:
    return {
        "lang": language or _orig_language(key) or key,
        "source": "manual" if kind == "manual" else "auto-generated",
        "source_kind": kind,
        "write_flag": "--write-subs" if kind == "manual" else "--write-auto-subs",
        "sub_langs": key,
        "sub_format": "json3/vtt",
    }


def select_caption_track(info: dict[str, Any]) -> dict[str, str] | None:
    """Pick ONE original-language track; never wildcards or translations.

    Priority: manual track in the original language, ``{lang}-orig`` automatic
    track, a lone ``*-orig`` track, then a plain automatic track only when the
    video has no ``*-orig`` track at all. Returns ``lang``, ``source``,
    ``source_kind``, ``write_flag`` (exactly one of ``--write-subs`` /
    ``--write-auto-subs``), ``sub_langs`` and ``sub_format``.
    """
    if not isinstance(info, dict):
        return None

    language = detect_language(info)
    manual = _caption_map(info, "subtitles")
    automatic = _caption_map(info, "automatic_captions")
    origins = _orig_tracks(automatic)

    if language:
        manual_key = _best_match({name: name for name in manual}, language)
        if manual_key:
            return _make_track(manual_key, language, "manual")
        orig_key = _best_match(origins, language)
        if orig_key:
            return _make_track(orig_key, language, "auto-orig")
        if not origins:
            plain_key = _best_match({name: name for name in automatic}, language)
            if plain_key:
                return _make_track(plain_key, language, "auto")
        return None

    # Unknown original language: a lone *-orig track still identifies the audio.
    if len(origins) == 1:
        key = next(iter(origins))
        return _make_track(key, origins[key], "auto-orig")
    if origins and len({_base_language(item) for item in origins.values()}) == 1:
        key = sorted(origins)[0]
        return _make_track(key, origins[key], "auto-orig")
    return None


def describe_missing_track(info: dict[str, Any]) -> str:
    """Human-readable reason when ``select_caption_track`` returned ``None``."""
    if not isinstance(info, dict):
        return "no captions available"
    manual = _caption_map(info, "subtitles")
    automatic = _caption_map(info, "automatic_captions")
    if not manual and not automatic:
        return "no captions available"
    return "original language could not be determined"


def find_caption_file(temp_dir: Path, sub_langs: str = "") -> Path | None:
    """Locate the downloaded caption: json3 first, then vtt.

    When ``sub_langs`` is given, only files for that exact track are accepted,
    compared case-insensitively.
    """
    folder = Path(temp_dir)
    needle = f".{str(sub_langs).strip().lower()}." if sub_langs else ""
    for pattern in ("*.json3", "*.vtt"):
        matches = sorted(folder.glob(pattern))
        if needle:
            matches = [path for path in matches if needle in path.name.lower()]
        if matches:
            return matches[0]
    return None


def _clear_caption_artifacts(folder: Path) -> None:
    """Drop stale caption files so a previous run cannot satisfy this one."""
    for path in Path(folder).iterdir():
        if path.is_file() and path.suffix.lower() in CAPTION_SUFFIXES:
            try:
                path.unlink()
            except OSError:
                pass


def _last_error_line(stderr: str) -> str:
    lines = [line.strip() for line in str(stderr or "").splitlines() if line.strip()]
    for line in reversed(lines):
        if line.upper().startswith("ERROR:"):
            return line[len("ERROR:"):].strip()
    return lines[-1] if lines else ""


def download_captions(
    video_id: str,
    track: dict[str, str],
    *,
    temp_dir: Path | None = None,
    cookies_path: str = "",
    on_status: StatusCallback | None = None,
) -> Path:
    """Request exactly one subtitle track and return its saved file.

    Raises ``RateLimitError`` on HTTP 429, ``CaptionsUnavailable`` when yt-dlp
    reports the track does not exist, and ``CaptionDownloadError`` otherwise.
    """
    folder = Path(temp_dir) if temp_dir else TEMP_DIR / video_id
    folder.mkdir(parents=True, exist_ok=True)
    _clear_caption_artifacts(folder)
    args = [
        *base_args(cookies_path),
        "--skip-download",
        track["write_flag"],
        "--sub-langs",
        track["sub_langs"],
        "--sub-format",
        track["sub_format"],
        "--no-playlist",
        youtube_url(video_id),
    ]
    result = run_ytdlp(args, video_id=video_id, cwd=folder, on_status=on_status)
    stderr = result.stderr or ""
    if NO_SUBTITLES_RE.search(stderr):
        raise CaptionsUnavailable(
            f"yt-dlp has no '{track['sub_langs']}' caption track"
        )
    if result.returncode != 0:
        raise CaptionDownloadError(
            _last_error_line(stderr) or f"yt-dlp exited with {result.returncode}"
        )
    caption = find_caption_file(folder, track.get("sub_langs", ""))
    if caption is None:
        raise CaptionDownloadError(
            f"yt-dlp did not write a '{track['sub_langs']}' caption file"
        )
    return caption


AUDIO_FORMAT = "bestaudio/best"
AUDIO_SUFFIXES = {
    ".mp4", ".mkv", ".webm", ".mov", ".m4a", ".mp3", ".wav", ".ogg", ".opus", ".flac",
}


def download_audio_only(
    video_id: str,
    *,
    temp_dir: Path | None = None,
    cookies_path: str = "",
    on_status: StatusCallback | None = None,
) -> Path:
    """Download the original audio track for the no-caption STT fallback.

    Uses the same throttling flags and cookie handling as the caption path
    (anti-429 policy, ADR 0003); the video itself is never downloaded. Returns
    the largest media file yt-dlp wrote into ``temp_dir``.
    """
    folder = Path(temp_dir) if temp_dir else TEMP_DIR / video_id
    folder.mkdir(parents=True, exist_ok=True)
    args = [
        *base_args(cookies_path),
        "-f",
        AUDIO_FORMAT,
        "--no-playlist",
        "-o",
        str(folder / "%(id)s.%(ext)s"),
        youtube_url(video_id),
    ]
    result = run_ytdlp(args, video_id=video_id, cwd=folder, on_status=on_status)
    if result.returncode != 0:
        raise AudioDownloadError(
            _last_error_line(result.stderr or "")
            or f"yt-dlp exited with {result.returncode}"
        )
    candidates = [
        path
        for path in folder.iterdir()
        if path.is_file()
        and path.suffix.lower() in AUDIO_SUFFIXES
        and not path.name.endswith(".part")
    ]
    if not candidates:
        raise AudioDownloadError(
            f"yt-dlp did not write an audio file for {video_id}"
        )
    return max(candidates, key=lambda path: path.stat().st_size)


def discard_temp(video_id: str) -> None:
    cleanup_temp(video_id)

