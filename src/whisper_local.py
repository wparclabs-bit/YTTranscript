"""Local whisper.cpp STT (Phase B Slice B1, ADR 0012).

On-demand sidecar at ``bin/whisper/`` plus a pinned GGML model catalog under
``data/models/whisper/``. Zero new Python dependencies: downloads stream
through the existing ``requests`` dependency, transcription runs the external
``whisper-cli.exe`` subprocess, and results are mapped onto the standard
``stt_engine`` segment/checkpoint contracts.

Security invariants (ADR 0012): the installer verifies the pinned SHA-256
before extraction, rejects ZipSlip entries, extracts an allowlist
(``whisper-cli.exe`` + ``*.dll`` only), and swaps folders atomically. This
module never reads or writes the DPAPI vault and never logs secrets.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import wave
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import requests

from config_manager import BIN_DIR, DATA_DIR, app_root

WHISPER_RELEASE_TAG = "b5907"
_RELEASE_BASE = "https://github.com/ggml-org/whisper.cpp/releases/download/b5907"
_MODEL_BASE = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main"

BIN_WHISPER_DIR = BIN_DIR / "whisper"
MODELS_DIR = DATA_DIR / "models" / "whisper"
MANIFEST_NAME = ".installed.json"
CLI_NAME = "whisper-cli.exe"
USER_AGENT = "YTTranscript/1.10.0 (whisper-local; +https://github.com/wparclabs-bit/YTTranscript)"
DOWNLOAD_TIMEOUT = (10, 120)

_CREATE_NO_WINDOW = (
    subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0
)
_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_CUDA_VERSION_RE = re.compile(r"CUDA Version:\s*([0-9]+(?:\.[0-9]+)*)")

ProgressCallback = Callable[[str], None]


class WhisperLocalError(RuntimeError):
    """Recoverable local-whisper failure with a user-facing message."""


class WhisperCancelledError(WhisperLocalError):
    """The caller cancelled an install/download/transcription."""


# Pinned binary variants (ADR 0012 §2). SHA-256 values are the GitHub release
# asset digests for tag b5907; cpu/blas were re-verified locally in recon.
BINARY_VARIANTS: dict[str, dict[str, Any]] = {
    "cpu": {
        "variant": "cpu",
        "asset": "whisper-bin-x64.zip",
        "url": f"{_RELEASE_BASE}/whisper-bin-x64.zip",
        "size": 9168428,
        "sha256": "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b",
    },
    "blas": {
        "variant": "blas",
        "asset": "whisper-blas-bin-x64.zip",
        "url": f"{_RELEASE_BASE}/whisper-blas-bin-x64.zip",
        "size": 21955392,
        "sha256": "98a4691eb23a3a2afe91b0773bea5b2b4bcd5e7432a49e588724e84268711f11",
    },
    "cuda12": {
        "variant": "cuda12",
        "asset": "whisper-bin-win-cuda-12.4.0-x64.zip",
        "url": f"{_RELEASE_BASE}/whisper-bin-win-cuda-12.4.0-x64.zip",
        "size": 735571214,
        "sha256": "34f872ce724ca1ff0a4afca481853e5ee74250f8cb22153e499f953562846039",
    },
    "cuda11": {
        "variant": "cuda11",
        "asset": "whisper-bin-win-cuda-11.8.0-x64.zip",
        "url": f"{_RELEASE_BASE}/whisper-bin-win-cuda-11.8.0-x64.zip",
        "size": 766166703,
        "sha256": "0ac127220f4f2f97b93a183327a67d177cdbd8c755f0d5c91b56fda7196eff77",
    },
}

# Pinned GGML model catalog (ADR 0012 §3). SHA-256 is the Hugging Face LFS
# ``lfs.oid`` — never the 40-hex git blob id.
WHISPER_MODELS: dict[str, dict[str, Any]] = {
    "tiny": {
        "id": "tiny",
        "file": "ggml-tiny.bin",
        "url": f"{_MODEL_BASE}/ggml-tiny.bin",
        "size": 77691713,
        "sha256": "be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21",
    },
    "base": {
        "id": "base",
        "file": "ggml-base.bin",
        "url": f"{_MODEL_BASE}/ggml-base.bin",
        "size": 147951465,
        "sha256": "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe",
    },
    "small": {
        "id": "small",
        "file": "ggml-small.bin",
        "url": f"{_MODEL_BASE}/ggml-small.bin",
        "size": 487601967,
        "sha256": "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b",
    },
    "medium": {
        "id": "medium",
        "file": "ggml-medium.bin",
        "url": f"{_MODEL_BASE}/ggml-medium.bin",
        "size": 1533763059,
        "sha256": "6c14d5adee5f86394037b4e4e8b59f1673b6cee10e3cf0b11bbdbee79c156208",
    },
    "large-v3-turbo-q5_0": {
        "id": "large-v3-turbo-q5_0",
        "file": "ggml-large-v3-turbo-q5_0.bin",
        "url": f"{_MODEL_BASE}/ggml-large-v3-turbo-q5_0.bin",
        "size": 574041195,
        "sha256": "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2",
    },
}

DEFAULT_MODEL_ID = "small"
DEFAULT_MODEL_FILE = WHISPER_MODELS[DEFAULT_MODEL_ID]["file"]
CUDA_VARIANTS = ("cuda12", "cuda11")


@dataclass(frozen=True)
class WhisperBinaryStatus:
    """Structured sidecar availability for the bridge and Settings card."""

    available: bool
    variant: str
    path: str
    version: str = ""
    manifest: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "variant": self.variant,
            "path": self.path,
            "version": self.version,
            "manifest": dict(self.manifest),
        }


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _report(progress_cb: ProgressCallback | None, message: str) -> None:
    if progress_cb is None:
        return
    try:
        progress_cb(message)
    except Exception:
        pass


def _cancelled(cancel_event: Any) -> bool:
    if cancel_event is None:
        return False
    probe = getattr(cancel_event, "is_set", None)
    return bool(probe()) if callable(probe) else bool(cancel_event)


def _check_cancel(cancel_event: Any, message: str) -> None:
    if _cancelled(cancel_event):
        raise WhisperCancelledError(message)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _last_line(text: str) -> str:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _portable_rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(app_root().resolve()).as_posix()
    except (OSError, ValueError):
        return str(path)


def _popen_kwargs() -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    return kwargs


def _run_kwargs() -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    return kwargs


def canonical_model_id(value: Any) -> str | None:
    """Return the catalog id for an id (``small``) or filename, else None."""
    text = str(value or "").strip().lower()
    if text in WHISPER_MODELS:
        return text
    if text.startswith("ggml-") and text.endswith(".bin"):
        candidate = text[len("ggml-"):-len(".bin")]
        if candidate in WHISPER_MODELS:
            return candidate
    return None


def canonical_model_file(value: Any) -> str | None:
    model_id = canonical_model_id(value)
    return WHISPER_MODELS[model_id]["file"] if model_id else None


def model_entry(value: Any) -> dict[str, Any]:
    model_id = canonical_model_id(value)
    if model_id is None:
        raise WhisperLocalError(f"unknown whisper model: {value!r}")
    return dict(WHISPER_MODELS[model_id])


def whisper_language(value: Any) -> str:
    """Map the shared STT language setting onto a whisper.cpp ``-l`` value."""
    text = str(value or "").strip().lower()
    return {"id": "id", "en": "en"}.get(text, "auto")


def default_threads() -> int:
    return max(1, min(4, os.cpu_count() or 4))


# ---------------------------------------------------------------------------
# Hardware detection (advisory only, never raises, hard timeout)
# ---------------------------------------------------------------------------

def _cuda_tuple(text: str | None) -> tuple[int, ...]:
    parts: list[int] = []
    for piece in str(text or "").split("."):
        try:
            parts.append(int(piece))
        except ValueError:
            break
    return tuple(parts) or (0,)


def _detect_whisper_hardware_uncached(timeout_sec: float = 2.0) -> dict[str, Any]:
    threads = os.cpu_count() or 4
    info: dict[str, Any] = {
        "cpu_threads": threads,
        "gpu_name": None,
        "driver_version": None,
        "cuda_version": None,
        "nvidia_smi": False,
        "recommended_variant": "blas" if threads >= 4 else "cpu",
    }
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,driver_version",
             "--format=csv,noheader"],
            timeout=timeout_sec, **_run_kwargs())
    except Exception:
        return info
    if result.returncode != 0:
        return info
    info["nvidia_smi"] = True
    line = (result.stdout or "").strip().splitlines()[0] if (result.stdout or "").strip() else ""
    fields = [part.strip() for part in line.split(",")]
    if fields and fields[0]:
        info["gpu_name"] = fields[0]
    if len(fields) > 1 and fields[1]:
        info["driver_version"] = fields[1]
    try:
        plain = subprocess.run(["nvidia-smi"], timeout=timeout_sec, **_run_kwargs())
        match = _CUDA_VERSION_RE.search(plain.stdout or "")
        if match:
            info["cuda_version"] = match.group(1)
    except Exception:
        pass
    cuda = _cuda_tuple(info["cuda_version"])
    if info["gpu_name"] and cuda >= (12, 4):
        info["recommended_variant"] = "cuda12"
    elif info["gpu_name"] and cuda >= (11, 8):
        info["recommended_variant"] = "cuda11"
    elif info["gpu_name"]:
        info["recommended_variant"] = "blas"
    return info


_HARDWARE_CACHE: dict[str, Any] | None = None


def reset_whisper_hardware_cache() -> None:
    """Drop the process-level hardware probe cache (tests/lifecycle hooks)."""
    global _HARDWARE_CACHE
    _HARDWARE_CACHE = None


def detect_whisper_hardware(
    timeout_sec: float = 2.0,
    *,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Cached hardware probe: ``get_whisper_status`` must not re-spawn
    ``nvidia-smi`` on every settings refresh (ADR 0012 B1-A refinement)."""
    global _HARDWARE_CACHE
    if _HARDWARE_CACHE is not None and not force_refresh:
        return dict(_HARDWARE_CACHE)
    info = _detect_whisper_hardware_uncached(timeout_sec)
    _HARDWARE_CACHE = dict(info)
    return dict(info)


# ---------------------------------------------------------------------------
# Downloads (shared by binary + model installers)
# ---------------------------------------------------------------------------

def _stream_download(
    url: str,
    part_path: Path,
    expected_size: int,
    label: str,
    progress_cb: ProgressCallback | None,
    cancel_event: Any,
) -> None:
    """Stream ``url`` into ``part_path`` with size cap, progress and cancel."""
    cap = expected_size + max(1024 * 1024, expected_size // 20) if expected_size > 0 else 0
    try:
        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=DOWNLOAD_TIMEOUT,
            stream=True,
        )
    except requests.RequestException as exc:
        raise WhisperLocalError(f"could not download {label}: {exc}") from exc
    with response:
        status_code = int(getattr(response, "status_code", 200) or 0)
        if status_code >= 400:
            raise WhisperLocalError(
                f"{label} download failed (HTTP {status_code})")
        headers = getattr(response, "headers", {}) or {}
        try:
            content_length = int(headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            content_length = 0
        if cap and content_length > cap:
            raise WhisperLocalError(f"{label} download is unexpectedly large")
        step = max(1, expected_size // 10) if expected_size else 0
        next_report = step
        written = 0
        with open(part_path, "wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                _check_cancel(cancel_event, f"{label} download cancelled")
                if not chunk:
                    continue
                handle.write(chunk)
                written += len(chunk)
                if cap and written > cap:
                    raise WhisperLocalError(f"{label} download exceeded the size limit")
                if step and written >= next_report:
                    percent = min(99, int(written * 100 / expected_size)) if expected_size else 99
                    _report(progress_cb, f"Downloading {label}… {percent}%")
                    next_report += step
        _check_cancel(cancel_event, f"{label} download cancelled")


def _verify_download(part_path: Path, expected_sha256: str, expected_size: int, label: str) -> None:
    actual_size = part_path.stat().st_size
    if expected_size > 0 and actual_size != expected_size:
        raise WhisperLocalError(
            f"{label} download size mismatch (got {actual_size}, expected {expected_size})")
    if _sha256_file(part_path) != expected_sha256.lower():
        raise WhisperLocalError(f"{label} checksum mismatch; download rejected")


# ---------------------------------------------------------------------------
# Binary sidecar
# ---------------------------------------------------------------------------

def get_whisper_binary_status(binary_dir: Path | str | None = None) -> WhisperBinaryStatus:
    directory = Path(binary_dir) if binary_dir is not None else BIN_WHISPER_DIR
    cli = directory / CLI_NAME
    manifest: dict[str, Any] = {}
    manifest_path = directory / MANIFEST_NAME
    if manifest_path.is_file():
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            payload = {}
        if isinstance(payload, dict):
            manifest = {
                key: payload[key]
                for key in ("tag", "variant", "asset", "sha256", "bytes", "installed_at")
                if key in payload
            }
    available = cli.is_file()
    variant = str(manifest.get("variant") or "")
    if not variant and available:
        variant = "unknown"
    return WhisperBinaryStatus(
        available=available,
        variant=variant,
        path=_portable_rel(cli),
        version=str(manifest.get("tag") or ""),
        manifest=manifest,
    )


def _validate_zip_members(archive: zipfile.ZipFile) -> None:
    """Reject ZipSlip paths, drive-letter paths, NULs and symlink entries."""
    seen: set[str] = set()
    for info in archive.infolist():
        name = str(info.filename or "")
        if not name or "\x00" in name:
            raise WhisperLocalError("unsafe archive entry rejected")
        normalized = name.replace("\\", "/")
        if normalized.startswith("/") or _DRIVE_RE.match(normalized):
            raise WhisperLocalError("unsafe archive path rejected")
        parts = [part for part in normalized.split("/") if part not in ("", ".")]
        if any(part == ".." for part in parts):
            raise WhisperLocalError("unsafe archive path rejected")
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            raise WhisperLocalError("symlink archive entry rejected")
        key = normalized.lower()
        if not info.is_dir() and key in seen:
            raise WhisperLocalError("duplicate archive entry rejected")
        seen.add(key)


def install_whisper_binary(
    variant: str,
    progress_cb: ProgressCallback | None = None,
    cancel_event: Any = None,
    *,
    download_url: str | None = None,
    binary_dir: Path | str | None = None,
    destination_dir: Path | str | None = None,
) -> WhisperBinaryStatus:
    """Download, verify and atomically install one pinned sidecar variant.

    Only ``whisper-cli.exe`` and ``*.dll`` members are extracted (the
    deprecated ``main.exe`` shim and experiment exes are ignored). A failed
    or cancelled install never replaces a working binary.
    """
    key = str(variant or "").strip().lower()
    entry = BINARY_VARIANTS.get(key)
    if entry is None:
        raise WhisperLocalError(f"unknown whisper variant: {variant!r}")
    chosen_dir = destination_dir if destination_dir is not None else binary_dir
    destination = Path(chosen_dir) if chosen_dir is not None else BIN_WHISPER_DIR
    parent = destination.parent
    parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".whisper-install-", dir=str(parent)))
    try:
        _check_cancel(cancel_event, "whisper engine install cancelled")
        part_path = staging / "whisper.zip.part"
        _report(progress_cb, f"Downloading whisper.cpp engine ({key})…")
        _stream_download(
            download_url or entry["url"], part_path, int(entry["size"]),
            "whisper engine", progress_cb, cancel_event)
        _report(progress_cb, "Verifying whisper engine archive…")
        _verify_download(part_path, str(entry["sha256"]), int(entry["size"]), "whisper engine")
        archive_path = staging / "whisper.zip"
        os.replace(part_path, archive_path)

        payload_dir = staging / "payload"
        payload_dir.mkdir(parents=True, exist_ok=True)
        try:
            with zipfile.ZipFile(archive_path) as archive:
                if archive.testzip() is not None:
                    raise WhisperLocalError("whisper engine archive failed its integrity test")
                _validate_zip_members(archive)
                cli_members: list[zipfile.ZipInfo] = []
                dll_members: list[zipfile.ZipInfo] = []
                for info in archive.infolist():
                    if info.is_dir():
                        continue
                    basename = info.filename.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
                    if basename.lower() == CLI_NAME:
                        cli_members.append(info)
                    elif basename.lower().endswith(".dll"):
                        dll_members.append(info)
                if len(cli_members) != 1:
                    raise WhisperLocalError(
                        "archive does not contain exactly one whisper-cli.exe")
                _report(progress_cb, "Installing whisper-cli.exe…")
                written: set[str] = set()
                for info in [cli_members[0], *dll_members]:
                    basename = info.filename.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
                    if basename in written:
                        raise WhisperLocalError(f"duplicate archive file: {basename}")
                    written.add(basename)
                    with archive.open(info) as source, open(payload_dir / basename, "wb") as handle:
                        shutil.copyfileobj(source, handle, 1024 * 1024)
        except zipfile.BadZipFile as exc:
            raise WhisperLocalError("whisper engine archive is not a valid ZIP") from exc

        cli_path = payload_dir / CLI_NAME
        if not cli_path.is_file() or cli_path.stat().st_size == 0:
            raise WhisperLocalError("whisper engine archive did not yield whisper-cli.exe")
        with open(cli_path, "rb") as handle:
            if handle.read(2) != b"MZ":
                raise WhisperLocalError("extracted whisper-cli.exe is not a Windows executable")

        manifest = {
            "tag": WHISPER_RELEASE_TAG,
            "variant": key,
            "asset": entry["asset"],
            "sha256": entry["sha256"],
            "bytes": entry["size"],
            "installed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        (payload_dir / MANIFEST_NAME).write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        backup: Path | None = None
        if destination.exists():
            backup = parent / f".whisper-old-{uuid.uuid4().hex[:8]}"
            destination.rename(backup)
        try:
            payload_dir.rename(destination)
        except OSError:
            if backup is not None and backup.exists():
                backup.rename(destination)
            raise
        if backup is not None:
            shutil.rmtree(backup, ignore_errors=True)
        status = get_whisper_binary_status(binary_dir=destination)
        _report(progress_cb, f"Local whisper engine installed ({key}).")
        return status
    finally:
        shutil.rmtree(staging, ignore_errors=True)


# ---------------------------------------------------------------------------
# Model manager
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class WhisperModelStatus:
    model_id: str
    file: str
    size: int
    sha256: str
    url: str
    downloaded: bool
    path: str
    size_bytes: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.model_id,
            "file": self.file,
            "size": self.size,
            "sha256": self.sha256,
            "url": self.url,
            "downloaded": self.downloaded,
            "path": self.path,
            "size_bytes": self.size_bytes,
        }


def _model_status(entry: dict[str, Any], models_dir: Path) -> WhisperModelStatus:
    path = models_dir / entry["file"]
    downloaded = path.is_file()
    return WhisperModelStatus(
        model_id=entry["id"],
        file=entry["file"],
        size=int(entry["size"]),
        sha256=str(entry["sha256"]),
        url=str(entry["url"]),
        downloaded=downloaded,
        path=_portable_rel(path),
        size_bytes=path.stat().st_size if downloaded else 0,
    )


def list_whisper_models(models_dir: Path | str | None = None) -> list[dict[str, Any]]:
    directory = Path(models_dir) if models_dir is not None else MODELS_DIR
    return [_model_status(WHISPER_MODELS[key], directory).to_dict()
            for key in ("tiny", "base", "small", "large-v3-turbo-q5_0", "medium")]


def install_whisper_model(
    model_id: str,
    progress_cb: ProgressCallback | None = None,
    cancel_event: Any = None,
    *,
    download_url: str | None = None,
    models_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Stream one catalog model to ``.part``, verify SHA-256, atomic rename."""
    entry = model_entry(model_id)
    directory = Path(models_dir) if models_dir is not None else MODELS_DIR
    directory.mkdir(parents=True, exist_ok=True)
    part_path = directory / f"{entry['file']}.part"
    final_path = directory / entry["file"]
    try:
        _check_cancel(cancel_event, "whisper model download cancelled")
        _report(progress_cb, f"Downloading whisper model {entry['file']}…")
        _stream_download(
            download_url or entry["url"], part_path, int(entry["size"]),
            "whisper model", progress_cb, cancel_event)
        _report(progress_cb, "Verifying whisper model checksum…")
        _verify_download(part_path, str(entry["sha256"]), int(entry["size"]), "whisper model")
        os.replace(part_path, final_path)
        _report(progress_cb, f"Whisper model installed ({entry['file']}).")
        return _model_status(entry, directory).to_dict()
    finally:
        try:
            if part_path.exists():
                part_path.unlink()
        except OSError:
            pass


def delete_whisper_model(
    model_id: str,
    models_dir: Path | str | None = None,
) -> bool:
    """Delete one catalog model; traversal/unknown ids are rejected."""
    entry = model_entry(model_id)  # raises for traversal and unknown ids
    directory = Path(models_dir) if models_dir is not None else MODELS_DIR
    target = (directory / entry["file"]).resolve()
    if target.parent != directory.resolve():
        raise WhisperLocalError("refusing to delete outside the whisper models directory")
    if not target.is_file():
        return False
    target.unlink()
    return True


# ---------------------------------------------------------------------------
# Readiness / connection verification (keyless, offline)
# ---------------------------------------------------------------------------

def _ffmpeg_available() -> bool:
    try:
        import audio_engine
        return bool(audio_engine.get_ffmpeg_status().available)
    except Exception:
        return False


def _readiness_breakdown(config: dict[str, Any] | None = None) -> dict[str, bool]:
    cfg = dict(config or {})
    model_file = canonical_model_file(cfg.get("stt_model")) or DEFAULT_MODEL_FILE
    return {
        "binary": bool(get_whisper_binary_status().available),
        "model": bool((MODELS_DIR / model_file).is_file()),
        "ffmpeg": bool(_ffmpeg_available()),
    }


def local_readiness(config: dict[str, Any] | None = None) -> dict[str, bool]:
    """Four-key readiness entry mirroring the cloud providers (ADR 0012 §4)."""
    parts = _readiness_breakdown(config)
    return {
        "ready": bool(parts["binary"] and parts["model"] and parts["ffmpeg"]),
        "configured": True,
        "reused_from_ai": False,
        "locked": False,
    }


def verify_local_installation(model: Any = "") -> tuple[bool, str]:
    """Offline connection test: binary runs ``--version`` and model exists."""
    model_file = canonical_model_file(model) or DEFAULT_MODEL_FILE
    cli = BIN_WHISPER_DIR / CLI_NAME
    if not cli.is_file():
        return False, (
            "Local whisper.cpp engine is not installed. "
            "Install it in Settings → Transcription & Archive.")
    if not (MODELS_DIR / model_file).is_file():
        return False, f"Whisper model {model_file} is not installed. Download it in Settings."
    try:
        result = subprocess.run(
            [str(cli), "--version"], timeout=10, **_run_kwargs())
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Could not run whisper-cli.exe --version: {exc}"
    if result.returncode != 0:
        detail = _last_line(result.stderr or "") or f"exit {result.returncode}"
        return False, f"whisper-cli.exe --version failed: {detail}"
    return True, f"Local whisper.cpp engine is ready ({model_file})."


def whisper_status_payload(
    config: dict[str, Any] | None = None,
    *,
    include_hardware: bool = False,
) -> dict[str, Any]:
    cfg = dict(config or {})
    parts = _readiness_breakdown(cfg)
    readiness = {
        "ready": bool(parts["binary"] and parts["model"] and parts["ffmpeg"]),
        "binary": parts["binary"],
        "model": parts["model"],
        "ffmpeg": parts["ffmpeg"],
    }
    payload: dict[str, Any] = {
        "binary": get_whisper_binary_status().to_dict(),
        "models": list_whisper_models(),
        "readiness": readiness,
        "active_model": canonical_model_file(cfg.get("stt_model")) or DEFAULT_MODEL_FILE,
        "active_variant": str(cfg.get("stt_whisper_variant") or "") or "cpu",
    }
    if include_hardware:
        payload["hardware"] = detect_whisper_hardware()
    return payload


def get_whisper_status(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Full bridge payload: hardware + binary + models + readiness."""
    payload = whisper_status_payload(config, include_hardware=True)
    binary = payload["binary"]
    if not str(payload.get("active_variant") or "") and binary.get("variant"):
        payload["active_variant"] = binary["variant"]
    return payload


# ---------------------------------------------------------------------------
# Per-chunk runner
# ---------------------------------------------------------------------------

def build_wav_convert_command(
    ffmpeg_path: Path | str,
    source_path: Path | str,
    output_path: Path | str,
) -> list[str]:
    return [
        str(ffmpeg_path), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(source_path), "-vn", "-ac", "1", "-ar", "16000",
        "-c:a", "pcm_s16le", str(output_path),
    ]


def _is_wav_16k_mono(path: Path) -> bool:
    try:
        with wave.open(str(path), "rb") as handle:
            return (
                handle.getframerate() == 16000
                and handle.getnchannels() == 1
                and handle.getsampwidth() == 2
            )
    except (OSError, wave.Error, EOFError):
        return False


def _convert_to_wav(source: Path, output: Path, ffmpeg_path: Path | str | None) -> Path:
    if ffmpeg_path is not None:
        binary = Path(ffmpeg_path)
    else:
        import audio_engine
        status = audio_engine.get_ffmpeg_status()
        if not status.available:
            raise WhisperLocalError(
                "Local transcription needs the audio engine (ffmpeg) to convert "
                "audio to WAV. Install it in Settings → Engine.")
        binary = Path(status.path)
    command = build_wav_convert_command(binary, source, output)
    try:
        result = subprocess.run(command, **_run_kwargs())
    except (OSError, subprocess.SubprocessError) as exc:
        raise WhisperLocalError(f"audio conversion failed: {exc}") from exc
    if result.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
        detail = _last_line(result.stderr or "") or f"ffmpeg exited with {result.returncode}"
        raise WhisperLocalError(f"audio conversion failed: {detail}")
    return output


def _parse_timestamp_ms(text: Any) -> float | None:
    raw = str(text or "").strip()
    if not raw:
        return None
    parts = raw.split(":")
    try:
        values = [float(part) for part in parts]
    except ValueError:
        return None
    seconds = 0.0
    for value in values:
        seconds = seconds * 60 + value
    return seconds


def parse_whisper_json(payload: Any) -> list[tuple[float, float, str]]:
    """Map ``-oj`` JSON to ``(start_sec, end_sec, text)`` rows (ADR 0012 §4)."""
    if not isinstance(payload, dict):
        return []
    entries = payload.get("transcription")
    if not isinstance(entries, list):
        return []
    rows: list[tuple[float, float, str]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        text = str(entry.get("text") or "").strip()
        if not text:
            continue
        start_sec: float | None = None
        end_sec: float | None = None
        offsets = entry.get("offsets")
        if isinstance(offsets, dict):
            try:
                start_sec = float(offsets.get("from")) / 1000.0
                end_sec = float(offsets.get("to")) / 1000.0
            except (TypeError, ValueError):
                start_sec = end_sec = None
        if start_sec is None or end_sec is None:
            stamps = entry.get("timestamps")
            if isinstance(stamps, dict):
                start_sec = _parse_timestamp_ms(stamps.get("from"))
                end_sec = _parse_timestamp_ms(stamps.get("to"))
        if start_sec is None or end_sec is None:
            continue
        rows.append((round(start_sec, 3), round(end_sec, 3), text))
    return rows


def transcribe_chunk_whisper_local(
    chunk: Any,
    *,
    model: str = "",
    language: str = "id_en",
    diarize: bool = False,
    cancel_event: Any = None,
    progress_cb: ProgressCallback | None = None,
    ffmpeg_path: Path | str | None = None,
    binary_dir: Path | str | None = None,
    models_dir: Path | str | None = None,
):
    """Transcribe one audio chunk with the local sidecar.

    Returns a standard ``stt_engine.ChunkTranscript`` (lazy import keeps the
    module graph acyclic: ``stt_engine`` dispatches here).
    """
    import stt_engine

    source = Path(getattr(chunk, "path", chunk))
    if not source.is_file():
        raise WhisperLocalError(f"audio chunk not found: {source}")
    model_file = canonical_model_file(model) or DEFAULT_MODEL_FILE
    models_root = Path(models_dir) if models_dir is not None else MODELS_DIR
    model_path = models_root / model_file
    if not model_path.is_file():
        raise WhisperLocalError(
            f"Whisper model {model_file} is not installed. "
            "Download it in Settings → Transcription & Archive.")
    status = get_whisper_binary_status(binary_dir=binary_dir)
    cli = (Path(binary_dir) if binary_dir is not None else BIN_WHISPER_DIR) / CLI_NAME
    if not status.available or not cli.is_file():
        raise WhisperLocalError(
            "Local whisper.cpp engine is not installed. "
            "Install it in Settings → Transcription & Archive.")

    warnings: list[str] = []
    if diarize:
        warnings.append(
            "Local transcription (whisper_local) does not support speaker "
            "diarization; speaker labels omitted.")

    tmp_dir = Path(tempfile.mkdtemp(prefix="whisper-local-"))
    try:
        _check_cancel(cancel_event, "Local transcription cancelled")
        wav_path = source if _is_wav_16k_mono(source) else _convert_to_wav(
            source, tmp_dir / "chunk.wav", ffmpeg_path)
        prefix = tmp_dir / "chunk"

        def run_once(extra_args: list[str]) -> tuple[int, str]:
            command = [
                str(cli), "-m", str(model_path), "-f", str(wav_path),
                "-oj", "-of", str(prefix),
                "-l", whisper_language(language), "-t", str(default_threads()),
                *extra_args,
            ]
            _report(progress_cb, "Transcribing locally with whisper.cpp…")
            proc = subprocess.Popen(command, **_popen_kwargs())
            while True:
                returncode = proc.poll()
                if returncode is not None:
                    break
                if _cancelled(cancel_event):
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                        try:
                            proc.wait(timeout=2)
                        except Exception:
                            pass
                    raise WhisperCancelledError("Local transcription cancelled")
                time.sleep(0.05)
            _stdout, stderr = proc.communicate()
            return int(proc.returncode or 0), str(stderr or "")

        returncode, stderr = run_once([])
        if returncode != 0:
            if status.variant in CUDA_VARIANTS:
                returncode, stderr = run_once(["--no-gpu"])
                if returncode == 0:
                    warnings.append(
                        "GPU execution failed; retried without GPU (--no-gpu).")
                else:
                    detail = _last_line(stderr) or f"whisper-cli exited with {returncode}"
                    raise WhisperLocalError(f"local transcription failed: {detail}")
            else:
                detail = _last_line(stderr) or f"whisper-cli exited with {returncode}"
                raise WhisperLocalError(f"local transcription failed: {detail}")

        json_path = Path(f"{prefix}.json")
        if not json_path.is_file():
            raise WhisperLocalError("whisper-cli produced no JSON output")
        try:
            payload = json.loads(json_path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError) as exc:
            raise WhisperLocalError(f"could not read whisper output: {exc}") from exc
        segments = [
            stt_engine.TranscriptSegment(
                start_sec=start, end_sec=end, speaker="", text=text)
            for start, end, text in parse_whisper_json(payload)
        ]
        return stt_engine.ChunkTranscript(
            segments=segments, model=model_file, warnings=warnings)
    finally:
        import shutil as _shutil
        _shutil.rmtree(tmp_dir, ignore_errors=True)


__all__ = [
    "BIN_WHISPER_DIR", "BINARY_VARIANTS", "CUDA_VARIANTS", "DEFAULT_MODEL_FILE",
    "DEFAULT_MODEL_ID", "MODELS_DIR", "WHISPER_MODELS", "WHISPER_RELEASE_TAG",
    "WhisperBinaryStatus", "WhisperCancelledError", "WhisperLocalError",
    "WhisperModelStatus", "build_wav_convert_command", "canonical_model_file",
    "canonical_model_id", "default_threads", "delete_whisper_model",
    "detect_whisper_hardware", "get_whisper_binary_status", "get_whisper_status",
    "install_whisper_binary", "install_whisper_model", "list_whisper_models",
    "local_readiness", "model_entry", "parse_whisper_json",
    "reset_whisper_hardware_cache",
    "transcribe_chunk_whisper_local", "verify_local_installation",
    "whisper_language", "whisper_status_payload",
]
