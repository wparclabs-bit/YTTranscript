"""On-demand ffmpeg sidecar management and voice-only audio preprocessing.

The portable release never bundles ``ffmpeg.exe``. Users install it into
``bin/ffmpeg.exe`` from Settings -> Engine, exactly like the external
``yt-dlp.exe`` (ADR 0002 / ADR 0011). Resolution prefers the portable sidecar
and falls back to the system ``PATH``.

Everything here is stdlib + ``requests``. Duration is read from the
``Duration:`` line that ``ffmpeg -i`` writes to stderr, so a separate
``ffprobe.exe`` is never required.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import requests

from config_manager import BIN_DIR, DATA_DIR

FFMPEG_NAME = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
FFMPEG_PATH = BIN_DIR / FFMPEG_NAME
AUDIO_TMP_DIR = DATA_DIR / "audio_tmp"

# Official static Windows builds. BtbN (GitHub Releases) is primary; gyan.dev
# is the documented essentials mirror. Never bundled in the portable ZIP.
FFMPEG_DOWNLOAD_URLS = (
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
)
FFMPEG_DOWNLOAD_URL = FFMPEG_DOWNLOAD_URLS[0]
DOWNLOAD_TIMEOUT = (10, 120)
PROBE_TIMEOUT = 60
RUN_TIMEOUT = 1800
MAX_ARCHIVE_BYTES = 400 * 1024 * 1024
MIN_ARCHIVE_BYTES = 64
USER_AGENT = "YTTranscript/1.7 portable audio engine"

CHUNK_PATTERN = "chunk_%03d.mp3"
CHUNK_GLOB = "chunk_*.mp3"
MIN_CHUNK_SEC = 60.0
DEFAULT_CHUNK_SEC = 1500
DEFAULT_CHUNK_MB = 18.0
VOICE_BITRATE_KBPS = 32
VOICE_SAMPLE_RATE = 16000

SUPPORTED_MEDIA_SUFFIXES = {
    ".mp4", ".mkv", ".webm", ".mov", ".m4a", ".mp3", ".wav", ".ogg", ".opus", ".flac",
}

VERSION_RE = re.compile(r"ffmpeg version\s+([^\s,]+)", re.IGNORECASE)
DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d{2}):(\d{2})(?:\.(\d+))?")
INVALID_STEM_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
DRIVE_RE = re.compile(r"^[A-Za-z]:")

ProgressCallback = Callable[[str], None]


class AudioEngineError(RuntimeError):
    """Recoverable audio-engine failure with a user-facing message."""


class FfmpegMissingError(AudioEngineError):
    """Raised when the ffmpeg sidecar is required but not installed."""


@dataclass(frozen=True)
class FfmpegStatus:
    """Structured ffmpeg availability for the bridge and Settings card."""

    available: bool
    source: str  # bundled_sidecar | system_path | missing
    path: str
    version: str
    can_install: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "source": self.source,
            "path": self.path,
            "version": self.version,
            "can_install": self.can_install,
        }


@dataclass(frozen=True)
class AudioAsset:
    """Compact voice-only audio produced for a transcription request."""

    path: Path
    duration_sec: float
    size_bytes: int
    mime_type: str = "audio/mpeg"

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "duration_sec": self.duration_sec,
            "size_bytes": self.size_bytes,
            "mime_type": self.mime_type,
        }


@dataclass(frozen=True)
class AudioChunk:
    """One ordered, timestamp-offset chunk of a long meeting recording."""

    index: int
    path: Path
    start_sec: float
    duration_sec: float
    size_bytes: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "path": str(self.path),
            "start_sec": self.start_sec,
            "duration_sec": self.duration_sec,
            "size_bytes": self.size_bytes,
        }


def _run(command: list[str], *, timeout: float = RUN_TIMEOUT) -> subprocess.CompletedProcess[str]:
    """Run a child process with UTF-8 pipes and no Windows console flash."""
    kwargs: dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(command, timeout=timeout, **kwargs)


def _report(callback: ProgressCallback | None, message: str) -> None:
    if callback is None:
        return
    try:
        callback(message)
    except Exception:
        pass


def locate_ffmpeg(
    portable_path: Path | str | None = None,
    path_env: str | None = None,
) -> tuple[Path | None, str]:
    """Resolve ffmpeg: portable ``bin/`` first, then the system ``PATH``."""
    portable = Path(portable_path) if portable_path is not None else FFMPEG_PATH
    if portable.is_file():
        return portable, "bundled_sidecar"
    found = shutil.which(FFMPEG_NAME, path=path_env)
    if found:
        return Path(found), "system_path"
    return None, "missing"


def parse_ffmpeg_version(text: Any) -> str:
    match = VERSION_RE.search(str(text or ""))
    return match.group(1).strip() if match else ""


def _version_of(binary: Path) -> str:
    try:
        result = _run([str(binary), "-version"], timeout=PROBE_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return ""
    return parse_ffmpeg_version(f"{result.stdout or ''}\n{result.stderr or ''}")


def get_ffmpeg_status(portable_path: Path | str | None = None) -> FfmpegStatus:
    """Return the portable sidecar/system-PATH status without raising."""
    try:
        path, source = locate_ffmpeg(portable_path=portable_path)
    except OSError:
        path, source = None, "missing"
    version = _version_of(path) if path is not None else ""
    return FfmpegStatus(
        available=path is not None,
        source=source,
        path=str(path) if path is not None else "",
        version=version,
        can_install=True,
    )


def _resolve_binary(ffmpeg_path: Path | str | None = None) -> Path:
    if ffmpeg_path is not None:
        binary = Path(ffmpeg_path)
        if binary.is_file():
            return binary
        raise FfmpegMissingError(f"ffmpeg binary not found: {binary}")
    binary, _ = locate_ffmpeg()
    if binary is None:
        raise FfmpegMissingError(
            "ffmpeg is not installed. Open Settings -> Engine and install the audio engine."
        )
    return binary


def parse_duration(text: Any) -> float | None:
    """Parse the first ``Duration: HH:MM:SS.xx`` in ffmpeg output."""
    match = DURATION_RE.search(str(text or ""))
    if not match:
        return None
    hours, minutes, seconds, fraction = match.groups()
    value = int(hours) * 3600 + int(minutes) * 60 + int(seconds)
    if fraction:
        value += float(f"0.{fraction}")
    return round(value, 3)


def probe_audio_duration(
    input_path: Path | str,
    ffmpeg_path: Path | str | None = None,
) -> float:
    """Read a media duration from ``ffmpeg -i`` stderr (no ffprobe.exe)."""
    source = Path(input_path)
    if not source.is_file():
        raise AudioEngineError(f"audio source not found: {source}")
    binary = _resolve_binary(ffmpeg_path)
    try:
        result = _run([str(binary), "-hide_banner", "-i", str(source)], timeout=PROBE_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        raise AudioEngineError(f"could not inspect audio: {exc}") from exc
    duration = parse_duration(result.stderr or "") or parse_duration(result.stdout or "")
    if duration is None:
        detail = _last_line(result.stderr or "")
        raise AudioEngineError(
            "could not read audio duration" + (f": {detail}" if detail else "")
        )
    return duration


def build_extract_command(
    ffmpeg_path: Path | str,
    input_path: Path | str,
    output_path: Path | str,
    *,
    bitrate_kbps: int = VOICE_BITRATE_KBPS,
    sample_rate: int = VOICE_SAMPLE_RATE,
) -> list[str]:
    """Build the voice-only normalization command (mono, 16 kHz, 32 kbps)."""
    return [
        str(ffmpeg_path),
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(input_path),
        "-vn",
        "-map_metadata", "-1",
        "-ac", "1",
        "-ar", str(int(sample_rate)),
        "-b:a", f"{int(bitrate_kbps)}k",
        "-f", "mp3",
        str(output_path),
    ]


def _safe_stem(value: str) -> str:
    stem = INVALID_STEM_RE.sub("_", str(value or "")).strip(" .")
    return (stem or "audio")[:80]


def _last_line(text: str) -> str:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _duration_or_zero(path: Path, binary: Path) -> float:
    try:
        return probe_audio_duration(path, binary)
    except (AudioEngineError, OSError, subprocess.SubprocessError):
        return 0.0


def extract_voice_audio(
    input_path: Path | str,
    output_dir: Path | str,
    *,
    bitrate_kbps: int = VOICE_BITRATE_KBPS,
    sample_rate: int = VOICE_SAMPLE_RATE,
    ffmpeg_path: Path | str | None = None,
) -> AudioAsset:
    """Convert any supported media into compact voice-only mono MP3."""
    source = Path(input_path)
    if not source.is_file():
        raise AudioEngineError(f"audio source not found: {source}")
    if source.suffix.lower() not in SUPPORTED_MEDIA_SUFFIXES:
        supported = ", ".join(sorted(SUPPORTED_MEDIA_SUFFIXES))
        raise AudioEngineError(f"unsupported media type '{source.suffix}'; expected {supported}")
    if int(bitrate_kbps) <= 0 or int(sample_rate) <= 0:
        raise AudioEngineError("bitrate and sample rate must be positive")

    binary = _resolve_binary(ffmpeg_path)
    folder = Path(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / f"{_safe_stem(source.stem)}.voice.mp3"
    command = build_extract_command(
        binary, source, output,
        bitrate_kbps=bitrate_kbps, sample_rate=sample_rate,
    )
    try:
        result = _run(command)
    except (OSError, subprocess.SubprocessError) as exc:
        raise AudioEngineError(f"voice extraction failed: {exc}") from exc
    if result.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
        detail = _last_line(result.stderr or "") or f"ffmpeg exited with {result.returncode}"
        raise AudioEngineError(f"voice extraction failed: {detail}")

    duration = _duration_or_zero(output, binary) or _duration_or_zero(source, binary)
    return AudioAsset(
        path=output,
        duration_sec=round(duration, 3),
        size_bytes=output.stat().st_size,
        mime_type="audio/mpeg",
    )


def _clear_chunk_files(folder: Path) -> None:
    for path in Path(folder).glob(CHUNK_GLOB):
        try:
            path.unlink()
        except OSError:
            pass


def _segment_command(
    binary: Path,
    source: Path,
    pattern: Path,
    chunk_sec: float,
    *,
    stream_copy: bool,
) -> list[str]:
    command = [
        str(binary), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(source), "-vn", "-map_metadata", "-1",
    ]
    if stream_copy:
        command += ["-c", "copy"]
    else:
        command += ["-ac", "1", "-ar", str(VOICE_SAMPLE_RATE), "-b:a", f"{VOICE_BITRATE_KBPS}k"]
    command += [
        "-f", "segment",
        "-segment_time", f"{chunk_sec:.3f}",
        "-reset_timestamps", "1",
        str(pattern),
    ]
    return command


def split_audio_chunks(
    audio_path: Path | str,
    output_dir: Path | str,
    *,
    max_chunk_sec: float = DEFAULT_CHUNK_SEC,
    max_chunk_mb: float = DEFAULT_CHUNK_MB,
    ffmpeg_path: Path | str | None = None,
) -> list[AudioChunk]:
    """Split long voice audio into ordered chunks with exact offsets.

    Short audio (under both limits) is returned as a single chunk pointing at
    the source, so the caller uploads the extracted voice file directly.
    """
    source = Path(audio_path)
    if not source.is_file():
        raise AudioEngineError(f"audio source not found: {source}")
    try:
        max_sec = float(max_chunk_sec)
        max_mb = float(max_chunk_mb)
    except (TypeError, ValueError) as exc:
        raise AudioEngineError("chunk limits must be numbers") from exc
    if max_sec <= 0 or max_mb <= 0:
        raise AudioEngineError("chunk limits must be positive")

    total = probe_audio_duration(source, ffmpeg_path)
    size_bytes = source.stat().st_size
    limit_bytes = max_mb * 1024 * 1024
    if total <= max_sec and size_bytes <= limit_bytes:
        return [AudioChunk(0, source, 0.0, round(total, 3), size_bytes)]

    binary = _resolve_binary(ffmpeg_path)
    folder = Path(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    _clear_chunk_files(folder)

    target = max_sec
    if size_bytes > limit_bytes and total > 0:
        bytes_per_sec = size_bytes / total
        target = min(target, limit_bytes / bytes_per_sec)
    target = max(MIN_CHUNK_SEC, target)
    expected = max(1, math.ceil(total / target))
    pattern = folder / CHUNK_PATTERN

    try:
        result = _run(_segment_command(binary, source, pattern, target, stream_copy=True))
    except (OSError, subprocess.SubprocessError) as exc:
        raise AudioEngineError(f"audio chunking failed: {exc}") from exc
    chunks = sorted(folder.glob(CHUNK_GLOB))
    if result.returncode != 0 or not chunks or len(chunks) != expected:
        _clear_chunk_files(folder)
        try:
            retry = _run(_segment_command(binary, source, pattern, target, stream_copy=False))
        except (OSError, subprocess.SubprocessError) as exc:
            raise AudioEngineError(f"audio chunking failed: {exc}") from exc
        if retry.returncode != 0:
            detail = _last_line(retry.stderr or "") or f"ffmpeg exited with {retry.returncode}"
            raise AudioEngineError(f"audio chunking failed: {detail}")
        chunks = sorted(folder.glob(CHUNK_GLOB))
        if not chunks:
            raise AudioEngineError("audio chunking produced no chunks")

    chunks_info: list[AudioChunk] = []
    start = 0.0
    for index, chunk_path in enumerate(chunks):
        remaining = max(0.0, total - start)
        measured = _duration_or_zero(chunk_path, binary)
        duration = measured if measured > 0 else min(target, remaining)
        duration = min(duration, remaining) if remaining > 0 else duration
        chunks_info.append(
            AudioChunk(
                index=index,
                path=chunk_path,
                start_sec=round(start, 3),
                duration_sec=round(max(0.0, duration), 3),
                size_bytes=chunk_path.stat().st_size,
            )
        )
        start += duration
    return chunks_info


def create_audio_workdir(label: str = "") -> Path:
    """Create a unique temporary workspace under ``data/audio_tmp``."""
    AUDIO_TMP_DIR.mkdir(parents=True, exist_ok=True)
    prefix = f"{_safe_stem(label)}-" if label else "audio-"
    return Path(tempfile.mkdtemp(prefix=prefix, dir=str(AUDIO_TMP_DIR)))


def cleanup_audio_workdir(path: Path | str | None) -> bool:
    """Delete a temporary audio workspace, refusing anything outside temp roots."""
    if path is None or not str(path).strip():
        raise AudioEngineError("cleanup requires a workspace path")
    target = Path(path)
    if not target.exists():
        return False
    if not target.is_dir():
        raise AudioEngineError(f"not a directory: {target}")
    resolved = target.resolve()
    roots = [AUDIO_TMP_DIR.resolve(), Path(tempfile.gettempdir()).resolve()]
    if not any(resolved != root and root in resolved.parents for root in roots):
        raise AudioEngineError("refusing to delete outside the audio temp workspace")
    shutil.rmtree(resolved, ignore_errors=True)
    return not resolved.exists()


def _normalize_member(name: str) -> str:
    return str(name).replace("\\", "/")


def _validate_zip_members(archive: zipfile.ZipFile) -> None:
    """Reject ZipSlip paths, drive-letter paths, NULs and symlink entries."""
    seen: set[str] = set()
    for info in archive.infolist():
        name = str(info.filename or "")
        if not name or "\x00" in name:
            raise AudioEngineError("unsafe archive entry rejected")
        normalized = _normalize_member(name)
        if normalized.startswith("/") or DRIVE_RE.match(normalized):
            raise AudioEngineError("unsafe archive path rejected")
        parts = [part for part in normalized.split("/") if part not in ("", ".")]
        if any(part == ".." for part in parts):
            raise AudioEngineError("unsafe archive path rejected")
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            raise AudioEngineError("symlink archive entry rejected")
        key = normalized.lower()
        if not info.is_dir() and key in seen:
            raise AudioEngineError("duplicate archive entry rejected")
        seen.add(key)


def _find_ffmpeg_member(archive: zipfile.ZipFile) -> zipfile.ZipInfo:
    matches: list[zipfile.ZipInfo] = []
    for info in archive.infolist():
        if info.is_dir():
            continue
        parts = [part for part in _normalize_member(info.filename).split("/") if part]
        if not parts or parts[-1].lower() != "ffmpeg.exe":
            continue
        if len(parts) == 1 or parts[-2].lower() == "bin":
            matches.append(info)
    if len(matches) != 1:
        raise AudioEngineError("archive does not contain exactly one ffmpeg.exe")
    return matches[0]


def _download_archive(
    url: str,
    archive_path: Path,
    progress_cb: ProgressCallback | None,
) -> None:
    """Stream one mirror to disk, validating HTTP status and archive shape."""
    try:
        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=DOWNLOAD_TIMEOUT,
            stream=True,
        )
    except requests.RequestException as exc:
        raise AudioEngineError(f"could not download the audio engine: {exc}") from exc

    status_code = int(getattr(response, "status_code", 200) or 0)
    if status_code in (403, 429):
        raise AudioEngineError(
            f"audio engine download was rate-limited (HTTP {status_code}); try again later"
        )
    if status_code >= 400:
        raise AudioEngineError(f"audio engine download failed (HTTP {status_code})")

    headers = getattr(response, "headers", {}) or {}
    try:
        expected_bytes = int(headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        expected_bytes = 0
    if expected_bytes > MAX_ARCHIVE_BYTES:
        raise AudioEngineError("audio engine archive is unexpectedly large")

    written = 0
    progress_step = max(1, expected_bytes // 10) if expected_bytes else 0
    next_report = progress_step
    with open(archive_path, "wb") as handle:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if not chunk:
                continue
            handle.write(chunk)
            written += len(chunk)
            if written > MAX_ARCHIVE_BYTES:
                raise AudioEngineError("audio engine archive exceeded the size limit")
            if progress_step and written >= next_report:
                percent = min(99, int(written * 100 / expected_bytes))
                _report(progress_cb, f"Downloading audio engine… {percent}%")
                next_report += progress_step
    if written < MIN_ARCHIVE_BYTES or not zipfile.is_zipfile(archive_path):
        raise AudioEngineError("downloaded audio engine archive is invalid")


def install_ffmpeg_sidecar(
    progress_cb: ProgressCallback | None = None,
    *,
    download_url: str | None = None,
    destination: Path | str | None = None,
) -> FfmpegStatus:
    """Download an official build and atomically install ``bin/ffmpeg.exe``.

    The archive is verified, ZipSlip-checked, and only the ``ffmpeg.exe``
    member is extracted. The temporary ZIP and staging folder are always
    removed; a failed install never replaces an existing binary.
    """
    target = Path(destination) if destination is not None else FFMPEG_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".ffmpeg-install-", dir=str(target.parent)))
    archive_path = staging / "ffmpeg.zip"
    temp_exe = target.with_name(target.name + ".tmp")
    try:
        _report(progress_cb, "Downloading audio engine (ffmpeg)…")
        urls = (download_url,) if download_url else FFMPEG_DOWNLOAD_URLS
        errors: list[str] = []
        for url in urls:
            try:
                _download_archive(url, archive_path, progress_cb)
                break
            except AudioEngineError as exc:
                errors.append(str(exc))
                try:
                    archive_path.unlink()
                except OSError:
                    pass
        else:
            detail = errors[-1] if len(errors) == 1 else " | ".join(errors)
            raise AudioEngineError(f"could not download the audio engine: {detail}")

        _report(progress_cb, "Verifying audio engine archive…")
        try:
            with zipfile.ZipFile(archive_path) as archive:
                if archive.testzip() is not None:
                    raise AudioEngineError("audio engine archive failed its integrity test")
                _validate_zip_members(archive)
                member = _find_ffmpeg_member(archive)
                _report(progress_cb, "Installing ffmpeg.exe…")
                with archive.open(member) as source, open(temp_exe, "wb") as handle:
                    shutil.copyfileobj(source, handle, 1024 * 1024)
        except zipfile.BadZipFile as exc:
            raise AudioEngineError("audio engine archive is not a valid ZIP") from exc

        if not temp_exe.is_file() or temp_exe.stat().st_size == 0:
            raise AudioEngineError("audio engine archive did not yield ffmpeg.exe")
        with open(temp_exe, "rb") as handle:
            if handle.read(2) != b"MZ":
                raise AudioEngineError("extracted ffmpeg.exe is not a Windows executable")
        try:
            os.replace(temp_exe, target)
        except OSError as exc:
            raise AudioEngineError(f"could not install ffmpeg.exe: {exc}") from exc
        status = get_ffmpeg_status(portable_path=target)
        _report(
            progress_cb,
            f"Audio engine installed (ffmpeg {status.version or 'unknown'}).",
        )
        return status
    finally:
        try:
            if temp_exe.exists():
                temp_exe.unlink()
        except OSError:
            pass
        shutil.rmtree(staging, ignore_errors=True)
