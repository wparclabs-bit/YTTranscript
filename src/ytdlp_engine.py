"""yt-dlp subprocess wrapper, input resolution and caption-track selection.

The external binary is invoked as a subprocess; it is never imported. Each
invocation carries throttling flags and a single purpose. Only the exact
original-language track is requested -- no wildcards and no translations.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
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
VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
ORIG_SUFFIX_RE = re.compile(r"^(?P<lang>[A-Za-z0-9_-]{2,10})-orig$")
WATCH_RE = re.compile(r"[?&]v=(?P<id>[A-Za-z0-9_-]{11})")
SHORT_RE = re.compile(r"(?:youtu\.be/|/shorts/|/live/)(?P<id>[A-Za-z0-9_-]{11})")
LIST_RE = re.compile(r"(?:[?&]list=|/playlist)")
CHANNEL_RE = re.compile(r"/(?:channel/|c/|user/|@)")

StatusCallback = Callable[[str], None]


class RateLimitError(RuntimeError):
    """Raised when yt-dlp reports HTTP 429; the queue must halt."""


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


def detect_language(info: dict[str, Any]) -> str | None:
    """Use info['language'], else infer it from an automatic '*-orig' key."""
    language = info.get("language")
    if isinstance(language, str):
        language = language.strip()
        if language and language.lower() not in {"und", "zxx"}:
            return language

    automatic = info.get("automatic_captions") or {}
    if isinstance(automatic, dict):
        for key in automatic:
            match = ORIG_SUFFIX_RE.fullmatch(str(key).strip())
            if match:
                return match.group("lang")
    return None


def select_caption_track(info: dict[str, Any]) -> dict[str, str] | None:
    """Pick ONE original-language track; never wildcards or translations.

    Returns a dict with lang, source, write_flag (exactly one of
    --write-subs / --write-auto-subs), sub_langs and sub_format.
    """
    language = detect_language(info)
    if not language:
        return None

    subtitles = info.get("subtitles") or {}
    if isinstance(subtitles, dict) and language in subtitles:
        return {
            "lang": language,
            "source": "manual",
            "write_flag": "--write-subs",
            "sub_langs": language,
            "sub_format": "json3/vtt",
        }

    automatic = info.get("automatic_captions") or {}
    if isinstance(automatic, dict):
        orig_key = f"{language}-orig"
        if orig_key in automatic:
            return {
                "lang": language,
                "source": "auto-generated",
                "write_flag": "--write-auto-subs",
                "sub_langs": orig_key,
                "sub_format": "json3/vtt",
            }
        if language in automatic:
            return {
                "lang": language,
                "source": "auto-generated",
                "write_flag": "--write-auto-subs",
                "sub_langs": language,
                "sub_format": "json3/vtt",
            }
    return None


def find_caption_file(temp_dir: Path) -> Path | None:
    """Locate the downloaded caption: json3 first, then vtt."""
    for pattern in ("*.json3", "*.vtt"):
        matches = sorted(Path(temp_dir).glob(pattern))
        if matches:
            return matches[0]
    return None


def download_captions(
    video_id: str,
    track: dict[str, str],
    *,
    temp_dir: Path | None = None,
    cookies_path: str = "",
    on_status: StatusCallback | None = None,
) -> Path | None:
    """Request exactly one subtitle track and return its saved file."""
    folder = Path(temp_dir) if temp_dir else TEMP_DIR / video_id
    folder.mkdir(parents=True, exist_ok=True)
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
    run_ytdlp(args, video_id=video_id, cwd=folder, on_status=on_status)
    return find_caption_file(folder)


def discard_temp(video_id: str) -> None:
    cleanup_temp(video_id)
