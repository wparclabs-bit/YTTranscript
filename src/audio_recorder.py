"""Live WASAPI meeting recorder core (Phase C, ADR 0013).

Stdlib-only orchestration around an injectable audio backend. The production
backend wraps PyAudioWPatch (PortAudio with WASAPI loopback); tests inject a
fake backend so no test ever opens real audio hardware.

Threading invariant (ADR 0013 §2): **every** backend call — initialization,
device enumeration, stream open/close, terminate — executes on the dedicated
recorder worker thread. Callbacks registered with the backend only enqueue
``(track, raw_bytes, frame_count)`` tuples into a `queue.Queue`; all disk I/O,
padding, and event emission happen on the worker thread.

Recordings are crash-safe: 60-second segments per track under
``data/recordings/<session_id>/`` with an atomically rewritten
``manifest.json``; a wall-clock silence padding keeps the mic and loopback
tracks on one timeline even while an idle loopback endpoint delivers no
packets at all.
"""

from __future__ import annotations

import array
import json
import math
import queue
import re
import shutil
import struct
import threading
import time
import uuid
import wave
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol

from config_manager import DATA_DIR

DEFAULT_RECORDINGS_ROOT = DATA_DIR / "recordings"
DEFAULT_SEGMENT_DURATION_SEC = 60.0
LEVEL_THROTTLE_SEC = 0.14
SILENCE_PEAK_THRESHOLD = 0.01          # normalized (0..1) peak below this counts as silence
SILENCE_PEAK_INT16 = 327               # int16 equivalent of the threshold
MIC_SILENCE_WARN_SEC = 5.0
DISK_WARN_BYTES = 2 * 1024 ** 3
DISK_STOP_BYTES = 250 * 1024 ** 2
_CALLBACK_QUEUE_TIMEOUT = 0.01
_PAD_CHUNK_FRAMES = 32768

TRACK_MIC = "mic"
TRACK_SYSTEM = "system"
_TRACK_PREFIXES = {TRACK_MIC: "mic", TRACK_SYSTEM: "sys"}
_TRACK_FROM_PREFIX = {prefix: track for track, prefix in _TRACK_PREFIXES.items()}
_SEGMENT_FILE_RE = re.compile(r"^(mic|sys)_(\d{3,})\.wav$")


class RecorderError(RuntimeError):
    """Recoverable recorder failure with a user-facing message."""


@dataclass(frozen=True)
class AudioDevice:
    index: int
    name: str
    host_api: str
    max_input_channels: int
    max_output_channels: int
    default_sample_rate: int
    is_loopback: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "name": self.name,
            "host_api": self.host_api,
            "sample_rate": self.default_sample_rate,
            "channels": self.max_input_channels,
            "max_output_channels": self.max_output_channels,
            "is_loopback": self.is_loopback,
        }

    def to_track_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "name": self.name,
            "sample_rate": int(self.default_sample_rate),
            "channels": int(self.max_input_channels),
        }


class StreamHandle(Protocol):
    format_name: str
    channels: int
    rate: int
    device_index: int

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...


class AudioBackend(Protocol):
    """Hardware abstraction; every method must only be called on the worker."""

    def start(self) -> None: ...

    def enumerate_devices(self) -> tuple[list[AudioDevice], int | None, int | None]:
        """Return (devices, default_input_index, default_output_index)."""
        ...

    def open_stream(
        self, device_index: int, channels: int, rate: int, format_name: str, callback: Callable[[bytes, int], None]
    ) -> StreamHandle: ...

    def terminate(self) -> None: ...


# ---------------------------------------------------------------------------
# Pure helpers (levels, device selection, session paths, WAV repair)
# ---------------------------------------------------------------------------

def compute_level(pcm_int16: bytes, channels: int) -> dict[str, float]:
    """Normalized RMS/peak/dBFS for interleaved int16 PCM. No numpy needed."""
    channels = max(1, int(channels or 1))
    samples = array.array("h")
    usable = len(pcm_int16) - (len(pcm_int16) % 2)
    if usable > 0:
        samples.frombytes(pcm_int16[:usable])
    total = len(samples)
    if total == 0:
        return {"rms": 0.0, "peak": 0.0, "dbfs": -120.0}
    stride = 1 if total <= 20000 else (total + 19999) // 20000
    sampled = samples[::stride]
    sum_sq = 0
    peak = 0
    for value in sampled:
        ivalue = int(value)
        sum_sq += ivalue * ivalue
        if abs(ivalue) > peak:
            peak = abs(ivalue)
    rms = math.sqrt(sum_sq / max(1, len(sampled))) / 32768.0
    peak_norm = peak / 32768.0
    dbfs = 20.0 * math.log10(rms) if rms > 0 else -120.0
    return {"rms": rms, "peak": peak_norm, "dbfs": max(-120.0, dbfs)}


def _is_wasapi(device: AudioDevice) -> bool:
    return device.host_api == "Windows WASAPI"


def _loopback_base_name(name: str) -> str:
    suffix = " [Loopback]"
    return name[: -len(suffix)] if name.endswith(suffix) else name


def select_default_mic(
    devices: list[AudioDevice], default_input_index: int | None
) -> AudioDevice | None:
    inputs = [d for d in devices if not d.is_loopback and d.max_input_channels > 0]
    if not inputs:
        return None
    wasapi_inputs = [d for d in inputs if _is_wasapi(d)]
    if wasapi_inputs:
        for device in wasapi_inputs:
            if device.index == default_input_index:
                return device
        default_device = next((d for d in devices if d.index == default_input_index), None)
        if default_device is not None:
            twin = next((d for d in wasapi_inputs if d.name == default_device.name), None)
            if twin is not None:
                return twin
            # MME device names are truncated to 31 chars ("Microphone (Anker
            # PowerConf C20" for "...C200)"), so exact matching misses the
            # WASAPI twin: allow prefix matching in both directions.
            prefix_twin = next(
                (d for d in wasapi_inputs
                 if d.name.startswith(default_device.name)
                 or d.name.startswith(default_device.name[:24])),
                None,
            )
            if prefix_twin is not None:
                return prefix_twin
        return wasapi_inputs[0]
    return next((d for d in inputs if d.index == default_input_index), inputs[0])


def select_default_loopback(
    devices: list[AudioDevice], default_output_index: int | None
) -> AudioDevice | None:
    loopbacks = [d for d in devices if d.is_loopback]
    if not loopbacks:
        return None
    default_device = next((d for d in devices if d.index == default_output_index), None)
    if default_device is not None:
        # The production backend reports the WASAPI loopback index itself as
        # the default (get_default_wasapi_loopback()): that is already exact.
        if default_device.is_loopback:
            return default_device
        base = _loopback_base_name(default_device.name)
        twin = next((d for d in loopbacks if _loopback_base_name(d.name) == base), None)
        if twin is not None:
            return twin
        # MME default-output names are truncated to 31 chars (e.g. "FxSound
        # Speakers (FxSound Audio" vs the full "...Enhancer)"), and the MME
        # default is the common case — prefix matching must not be gated on
        # the default device being WASAPI, or Auto silently falls back to
        # loopbacks[0] (often a silent endpoint).
        prefix_twin = next(
            (d for d in loopbacks
             if _loopback_base_name(d.name).startswith(base)
             or _loopback_base_name(d.name).startswith(base[:24])),
            None,
        )
        if prefix_twin is not None:
            return prefix_twin
    return loopbacks[0]


def _validate_session_id(session_id: Any) -> str:
    text = str(session_id or "")
    parts = text.replace("\\", "/").split("/")
    if (
        not text.strip()
        or text != text.strip()
        or "/" in text
        or "\\" in text
        or "\x00" in text
        or any(part in (".", "..") for part in parts)
        or Path(text).is_absolute()
    ):
        raise RecorderError(f"invalid session id: {session_id!r}")
    return text


def _session_dir(root: Path, session_id: str) -> Path:
    _validate_session_id(session_id)
    root_resolved = Path(root).resolve()
    target = root_resolved / session_id
    if target.is_symlink() or target.resolve().parent != root_resolved:
        raise RecorderError(f"session path escapes the recordings root: {session_id!r}")
    return target


def repair_wav_header(path: Path | str) -> bool:
    """Repair a crash-truncated WAV (RIFF/data sizes) in place.

    The data size is re-derived from the physical file size and aligned down
    to a whole-frame boundary, so no complete audio frame is ever damaged.
    Returns True when the file is a readable WAV afterwards; empty, short or
    structurally malformed files are rejected without raising.
    """
    target = Path(path)
    try:
        raw = target.read_bytes()
    except OSError:
        return False
    if len(raw) < 44 or raw[0:4] != b"RIFF" or raw[8:12] != b"WAVE":
        return False
    # Walk subchunks to find fmt (channels/block align) and the data chunk.
    channels = 1
    block_align = 2
    data_pos: int | None = None
    offset = 12
    try:
        while offset + 8 <= len(raw):
            chunk_id = raw[offset:offset + 4]
            chunk_size = struct.unpack_from("<I", raw, offset + 4)[0]
            if chunk_id == b"fmt ":
                # audioFormat(2) channels(2) rate(4) byteRate(4) align(2) bits(2)
                if offset + 22 > len(raw):
                    return False
                channels = max(1, struct.unpack_from("<H", raw, offset + 10)[0])
                align = struct.unpack_from("<H", raw, offset + 20)[0]
                if align > 0:
                    block_align = align
            elif chunk_id == b"data":
                data_pos = offset
                break
            offset += 8 + chunk_size + (chunk_size % 2)
    except struct.error:
        return False
    if data_pos is None:
        return False
    if block_align <= 0:
        block_align = channels * 2
    physical = len(raw) - (data_pos + 8)
    usable = physical - (physical % block_align)
    riff_size = (data_pos + 8 + usable) - 8
    try:
        with open(target, "r+b") as handle:
            handle.seek(4)
            handle.write(struct.pack("<I", riff_size))
            handle.seek(data_pos + 4)
            handle.write(struct.pack("<I", usable))
    except OSError:
        return False
    return True


def _parse_segment_filename(name: str) -> tuple[int, str] | None:
    """``mic_003.wav`` -> ``(3, "mic")``; returns None for unrelated names."""
    match = _SEGMENT_FILE_RE.match(str(name or ""))
    if match is None:
        return None
    track = _TRACK_FROM_PREFIX.get(match.group(1))
    if track is None:
        return None
    return int(match.group(2)), track


def _safe_segment_name(value: Any) -> str | None:
    """A manifest file entry must be a bare WAV filename inside the session."""
    text = str(value or "")
    if not text or text != text.strip():
        return None
    if "/" in text or "\\" in text or "\x00" in text or Path(text).is_absolute():
        return None
    if text in (".", ".."):
        return None
    return text


def _segment_track_stats(wav_path: Path) -> dict[str, Any] | None:
    """Repair and measure one track segment; None when unreadable/broken."""
    if not wav_path.is_file() or not repair_wav_header(wav_path):
        return None
    try:
        with wave.open(str(wav_path), "rb") as handle:
            frames = handle.getnframes()
            channels = handle.getnchannels()
            rate = handle.getframerate() or 1
            raw = handle.readframes(frames)
    except (OSError, EOFError, wave.Error):
        return None
    level = compute_level(raw, channels)
    return {
        "frames": frames,
        "duration_sec": round(frames / rate, 3) if rate else 0.0,
        "rms": round(level["rms"], 6),
        "peak": round(level["peak"], 6),
        "has_signal": level["peak"] >= SILENCE_PEAK_THRESHOLD,
    }


def _load_manifest(session_dir: Path) -> dict[str, Any] | None:
    path = session_dir / "manifest.json"
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _recover_manifest(manifest: dict[str, Any], session_dir: Path) -> dict[str, Any]:
    """Repair headers, refresh stats, and adopt segments the manifest never saw.

    A crash can happen after the in-flight segment files were opened but before
    the next rotation appended them to ``manifest.json`` (the very first segment
    included). Every ``mic_NNN.wav``/``sys_NNN.wav`` on disk is therefore
    adopted into its segment entry; unreadable files are reported instead of
    raising.
    """
    segments = [segment for segment in (manifest.get("segments") or [])
                if isinstance(segment, dict)]
    referenced: set[str] = set()
    by_index: dict[int, dict[str, Any]] = {}
    for position, segment in enumerate(segments):
        try:
            index = int(segment.get("index"))
        except (TypeError, ValueError):
            index = position
        segment["index"] = index
        by_index.setdefault(index, segment)
        for track in (TRACK_MIC, TRACK_SYSTEM):
            entry = segment.get(track)
            if not isinstance(entry, dict):
                continue
            name = _safe_segment_name(entry.get("file"))
            if name is None:
                continue
            referenced.add(name)
            stats = _segment_track_stats(session_dir / name)
            if stats is not None:
                entry.update(stats)

    orphans = 0
    broken: list[str] = []
    for child in sorted(session_dir.glob("*.wav"), key=lambda path: path.name.lower()):
        if child.name in referenced:
            continue
        parsed = _parse_segment_filename(child.name)
        if parsed is None:
            continue
        index, track = parsed
        stats = _segment_track_stats(child)
        if stats is None:
            broken.append(child.name)
            continue
        segment = by_index.get(index)
        if segment is None:
            segment = {"index": index, TRACK_MIC: None, TRACK_SYSTEM: None}
            segments.append(segment)
            by_index[index] = segment
        if not isinstance(segment.get(track), dict):
            segment[track] = stats
            segment["recovered"] = True
            orphans += 1

    segments.sort(key=lambda segment: int(segment.get("index") or 0))
    manifest["segments"] = segments
    total_duration = 0.0
    for segment in segments:
        seg_duration = 0.0
        for track in (TRACK_MIC, TRACK_SYSTEM):
            entry = segment.get(track)
            if isinstance(entry, dict):
                seg_duration = max(
                    seg_duration, float(entry.get("duration_sec") or 0.0))
        total_duration += seg_duration
    manifest["active_duration_sec"] = round(total_duration, 3)
    manifest["recovery"] = {
        "orphans_added": orphans,
        "broken_files": sorted(broken),
    }
    previous_status = str(manifest.get("status") or "")
    if previous_status not in ("completed", "error", "recovered"):
        manifest["status"] = "recovered"
    if manifest.get("status") == "recovered" and not manifest.get("ended_at"):
        manifest["ended_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return manifest


def list_sessions(recordings_root: Path | str | None = None) -> list[dict[str, Any]]:
    root = Path(recordings_root) if recordings_root is not None else DEFAULT_RECORDINGS_ROOT
    if not root.is_dir():
        return []
    sessions: list[dict[str, Any]] = []
    for child in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not child.is_dir():
            continue
        manifest = _load_manifest(child)
        if manifest is None:
            manifest = {"session_id": child.name, "status": "unknown", "segments": []}
        sessions.append(manifest)
    sessions.sort(key=lambda m: (str(m.get("started_at") or ""), str(m.get("session_id") or "")), reverse=True)
    return sessions


def scan_recoverable_sessions(recordings_root: Path | str | None = None) -> list[dict[str, Any]]:
    return [
        manifest for manifest in list_sessions(recordings_root)
        if manifest.get("status") in ("recording", "paused")
    ]


def resolve_session_dir(
    session_id: str, recordings_root: Path | str | None = None
) -> Path:
    """Validated absolute path for one session (no I/O, traversal-safe)."""
    root = Path(recordings_root) if recordings_root is not None else DEFAULT_RECORDINGS_ROOT
    return _session_dir(root, session_id)


def load_session_manifest(
    session_id: str, recordings_root: Path | str | None = None
) -> dict[str, Any] | None:
    """Read one session manifest (None when absent or unreadable)."""
    return _load_manifest(resolve_session_dir(session_id, recordings_root))


def update_session_manifest(
    session_id: str,
    patch: dict[str, Any],
    recordings_root: Path | str | None = None,
) -> dict[str, Any] | None:
    """Merge non-secret metadata into one session manifest atomically."""
    session_dir = resolve_session_dir(session_id, recordings_root)
    manifest = _load_manifest(session_dir)
    if manifest is None:
        return None
    manifest.update(dict(patch or {}))
    _atomic_write_json(session_dir / "manifest.json", manifest)
    return manifest


def recover_session(
    session_id: str, recordings_root: Path | str | None = None
) -> dict[str, Any] | None:
    root = Path(recordings_root) if recordings_root is not None else DEFAULT_RECORDINGS_ROOT
    session_dir = _session_dir(root, session_id)
    manifest = _load_manifest(session_dir)
    if manifest is None:
        return None
    manifest = _recover_manifest(manifest, session_dir)
    manifest_path = session_dir / "manifest.json"
    tmp = manifest_path.with_name("manifest.json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(manifest_path)
    return manifest


def delete_session(
    session_id: str, recordings_root: Path | str | None = None
) -> bool:
    root = Path(recordings_root) if recordings_root is not None else DEFAULT_RECORDINGS_ROOT
    target = _session_dir(root, session_id)
    if not target.exists():
        return False
    shutil.rmtree(target)
    return True


def _float32_to_int16(raw: bytes) -> bytes:
    count = len(raw) // 4
    if count == 0:
        return b""
    values = struct.unpack("<" + "f" * count, raw[: count * 4])
    clipped = [max(-1.0, min(1.0, float(value))) for value in values]
    return array.array("h", [int(value * 32767) for value in clipped]).tobytes()


# ---------------------------------------------------------------------------
# Production backend (PyAudioWPatch) — worker-thread only, see controller
# ---------------------------------------------------------------------------

class _PyAudioStreamHandle:
    def __init__(self, stream: Any, format_name: str, channels: int, rate: int, device_index: int):
        self._stream = stream
        self.format_name = format_name
        self.channels = channels
        self.rate = rate
        self.device_index = device_index

    def start(self) -> None:
        self._stream.start_stream()

    def stop(self) -> None:
        try:
            self._stream.stop_stream()
        except Exception:
            pass

    def close(self) -> None:
        try:
            self._stream.stop_stream()
        except Exception:
            pass
        try:
            self._stream.close()
        except Exception:
            pass


class PyAudioWPatchBackend:
    """Thin wrapper over pyaudiowpatch; instantiate on the worker thread."""

    def __init__(self):
        self._pyaudio: Any = None
        self._pa: Any = None
        self._handles: list[_PyAudioStreamHandle] = []

    def start(self) -> None:
        import pyaudiowpatch as pyaudio

        self._pyaudio = pyaudio
        # Never leave a half-initialised handle behind: if PyAudio() raises,
        # _pa stays None so enumerate/open report "not started" cleanly.
        self._pa = None
        self._pa = pyaudio.PyAudio()

    def enumerate_devices(self) -> tuple[list[AudioDevice], int | None, int | None]:
        if self._pa is None:
            raise RecorderError("audio backend is not started")
        host_names: dict[int, str] = {}
        devices: list[AudioDevice] = []
        for index in range(self._pa.get_device_count()):
            info = self._pa.get_device_info_by_index(index)
            host_index = int(info.get("hostApi", 0))
            if host_index not in host_names:
                try:
                    host_names[host_index] = self._pa.get_host_api_info_by_index(host_index).get("name", "")
                except Exception:
                    host_names[host_index] = ""
            devices.append(AudioDevice(
                index=index,
                name=str(info.get("name") or ""),
                host_api=host_names[host_index],
                max_input_channels=int(info.get("maxInputChannels") or 0),
                max_output_channels=int(info.get("maxOutputChannels") or 0),
                default_sample_rate=int(info.get("defaultSampleRate") or 0),
                is_loopback=bool(info.get("isLoopbackDevice")),
            ))

        def _default(method: str) -> int | None:
            try:
                return int(getattr(self._pa, method)()["index"])
            except Exception:
                return None

        def _wasapi_default(method: str, *, loopback: bool) -> int | None:
            # Exact WASAPI references: get_default_wasapi_device() is the
            # default WASAPI input, get_default_wasapi_loopback() the
            # loopback twin of the default WASAPI output. The generic
            # get_default_*_device_info() values point at MME devices with
            # 31-char truncated names, which broke twin matching (Auto picked
            # a silent first loopback). Only accept indices that resolve to
            # a plausible device in this enumeration.
            fn = getattr(self._pa, method, None)
            if not callable(fn):
                return None
            try:
                idx = int(fn()["index"])
            except Exception:
                return None
            device = next((d for d in devices if d.index == idx), None)
            if device is None:
                return None
            if loopback:
                return idx if device.is_loopback else None
            if device.is_loopback or device.max_input_channels <= 0:
                return None
            return idx

        default_in = _wasapi_default("get_default_wasapi_device", loopback=False)
        if default_in is None:
            default_in = _default("get_default_input_device_info")
        # May be the loopback device's own index; select_default_loopback
        # treats that as an exact reference.
        default_out = _wasapi_default("get_default_wasapi_loopback", loopback=True)
        if default_out is None:
            default_out = _default("get_default_output_device_info")
        return (devices, default_in, default_out)

    def open_stream(self, device_index, channels, rate, format_name, callback):
        if self._pa is None:
            raise RecorderError("audio backend is not started")
        fmt = getattr(self._pyaudio, format_name)

        def _callback(in_data, frame_count, _time_info, _status_flags):
            try:
                callback(bytes(in_data), int(frame_count))
            except Exception:
                pass
            return (None, self._pyaudio.paContinue)

        stream = self._pa.open(
            format=fmt,
            channels=int(channels),
            rate=int(rate),
            input=True,
            input_device_index=int(device_index),
            frames_per_buffer=1024,
            stream_callback=_callback,
        )
        handle = _PyAudioStreamHandle(stream, format_name, int(channels), int(rate), int(device_index))
        self._handles.append(handle)
        return handle

    def terminate(self) -> None:
        # Idempotent: safe when _pa is already None or handles are closed.
        for handle in list(self._handles):
            try:
                handle.close()
            except Exception:
                pass
        self._handles.clear()
        try:
            if self._pa is not None:
                self._pa.terminate()
        except Exception:
            pass
        finally:
            self._pa = None


# ---------------------------------------------------------------------------
# Recorder controller (worker-owned state machine)
# ---------------------------------------------------------------------------

@dataclass
class _TrackRuntime:
    key: str
    device: AudioDevice
    channels: int
    rate: int
    format_name: str = "paInt16"
    handle: Any = None
    frames_written: int = 0
    seg_frames: int = 0
    seg_sum_sq: float = 0.0
    seg_peak_int: int = 0
    last_level: dict[str, float] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.device.index,
            "name": self.device.name,
            "sample_rate": self.rate,
            "channels": self.channels,
            "format": self.format_name,
        }


class RecorderController:
    """Owns the recorder worker thread and the recording state machine.

    States: idle -> recording <-> paused -> stopping -> stopped / error,
    plus ``testing`` for short level probes that never write files.
    Completely independent of orchestration's JobController (ADR 0013 §7).
    """

    def __init__(
        self,
        backend: AudioBackend | None = None,
        *,
        recordings_root: Path | str | None = None,
        monotonic_fn: Callable[[], float] = time.monotonic,
        time_fn: Callable[[], float] = time.time,
        disk_usage_fn: Callable[[Path], Any] | None = None,
        segment_duration_sec: float = DEFAULT_SEGMENT_DURATION_SEC,
        on_level: Callable[[dict[str, Any]], None] | None = None,
        on_state: Callable[[dict[str, Any]], None] | None = None,
    ):
        self._backend: AudioBackend = backend if backend is not None else PyAudioWPatchBackend()
        self._root = Path(recordings_root) if recordings_root is not None else DEFAULT_RECORDINGS_ROOT
        self._monotonic = monotonic_fn
        self._time_fn = time_fn
        self._disk_usage_fn = disk_usage_fn or (lambda p: shutil.disk_usage(p))
        self._segment_duration = max(1.0, float(segment_duration_sec))
        self._on_level = on_level
        self._on_state = on_state

        self._queue: queue.Queue = queue.Queue()
        self._worker: threading.Thread | None = None
        self._lock = threading.Lock()
        self._snapshot: dict[str, Any] = self._idle_snapshot()

        # Worker-owned state (only touched on the worker thread after start).
        self._state = "idle"
        self._backend_available = True
        self._backend_error: str | None = None
        self._tracks: dict[str, _TrackRuntime] = {}
        self._pending: dict[str, list[bytes]] = {TRACK_MIC: [], TRACK_SYSTEM: []}
        self._pending_frames: dict[str, int] = {TRACK_MIC: 0, TRACK_SYSTEM: 0}
        self._session_id: str | None = None
        self._session_dir: Path | None = None
        self._manifest: dict[str, Any] | None = None
        self._mode = "dual"
        self._active_elapsed = 0.0
        self._seg_start_elapsed = 0.0
        self._seg_index = 0
        self._writers: dict[str, Any] = {}
        self._last_tick: float | None = None
        self._test_duration = 0.0
        self._test_mic_index: int | None = None
        self._test_loopback_index: int | None = None
        self._last_level_emit = 0.0
        self._level_dirty = False
        self._window_peak: dict[str, float] = {TRACK_MIC: 0.0, TRACK_SYSTEM: 0.0}
        self._mic_silent_sec = 0.0
        self._mic_silent_warning = False
        self._disk_warning = False
        self._disk_free: int | None = None
        self._last_disk_check = 0.0
        self._error: str | None = None

    # -- snapshot -----------------------------------------------------------

    def _idle_snapshot(self) -> dict[str, Any]:
        return {
            "state": "idle",
            "session_id": None,
            "mode": None,
            "active_duration_sec": 0.0,
            "levels": {"mic": None, "system": None},
            "devices": {"mic": None, "system": None},
            "mic_silent_warning": False,
            "disk_warning": False,
            "disk_free_bytes": None,
            "error": None,
            "backend_available": True,
            "worker_alive": False,
            "tracks": {},
            "manifest": None,
        }

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            snapshot = json.loads(json.dumps(self._snapshot))
        snapshot["worker_alive"] = bool(self._worker and self._worker.is_alive())
        return snapshot

    def _publish_snapshot(self) -> None:
        levels = {
            TRACK_MIC: (dict(self._tracks[TRACK_MIC].last_level) if TRACK_MIC in self._tracks and self._tracks[TRACK_MIC].last_level else None),
            TRACK_SYSTEM: (dict(self._tracks[TRACK_SYSTEM].last_level) if TRACK_SYSTEM in self._tracks and self._tracks[TRACK_SYSTEM].last_level else None),
        }
        tracks = {
            key: {
                "device_index": track.device.index,
                "format": track.format_name,
                "channels": track.channels,
                "sample_rate": track.rate,
                "frames_written": track.frames_written,
            }
            for key, track in self._tracks.items()
        }
        # Runtime device refs (actual resolved devices, incl. during testing
        # where there is no manifest yet) — bridge/UI display these.
        devices = {
            TRACK_MIC: self._tracks[TRACK_MIC].to_dict() if TRACK_MIC in self._tracks else None,
            TRACK_SYSTEM: self._tracks[TRACK_SYSTEM].to_dict() if TRACK_SYSTEM in self._tracks else None,
        }
        snapshot = {
            "state": self._state,
            "session_id": self._session_id,
            "mode": self._mode if self._session_id or self._state == "testing" else None,
            "active_duration_sec": round(self._active_elapsed, 3),
            "levels": levels,
            "devices": devices,
            "mic_silent_warning": bool(self._mic_silent_warning),
            "disk_warning": bool(self._disk_warning),
            "disk_free_bytes": self._disk_free,
            "error": self._error,
            "backend_available": bool(self._backend_available),
            "worker_alive": bool(self._worker and self._worker.is_alive()),
            "tracks": tracks,
            "manifest": json.loads(json.dumps(self._manifest)) if self._manifest else None,
        }
        with self._lock:
            self._snapshot = snapshot
        if self._on_state is not None:
            try:
                self._on_state(dict(snapshot))
            except Exception:
                pass

    # -- public API (callable from any thread) -------------------------------

    def _ensure_worker(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._worker = threading.Thread(
            target=self._worker_main, name="audio-recorder-worker", daemon=True)
        self._worker.start()

    def _call(self, method: str, *args: Any) -> Any:
        self._ensure_worker()
        reply: queue.Queue = queue.Queue(maxsize=1)
        self._queue.put(("cmd", method, args, reply))
        try:
            kind, payload = reply.get(timeout=15.0)
        except queue.Empty as exc:
            raise RecorderError(f"recorder did not answer {method} in time") from exc
        if kind == "err":
            if isinstance(payload, RecorderError):
                raise payload
            raise RecorderError(str(payload)) from payload
        return payload

    def list_audio_devices(self) -> dict[str, Any]:
        return self._call("list_devices")

    def start_recording(
        self,
        *,
        mode: str = "dual",
        mic_device_index: int | None = None,
        loopback_device_index: int | None = None,
    ) -> dict[str, Any]:
        return self._call("start", mode, mic_device_index, loopback_device_index)

    def pause_recording(self) -> dict[str, Any]:
        return self._call("pause")

    def resume_recording(self) -> dict[str, Any]:
        return self._call("resume")

    def stop_recording(self) -> dict[str, Any]:
        return self._call("stop")

    def start_audio_test(
        self,
        duration_sec: float = 10.0,
        *,
        mode: str = "dual",
        mic_device_index: int | None = None,
        loopback_device_index: int | None = None,
    ) -> dict[str, Any]:
        return self._call("test_start", float(duration_sec), mode, mic_device_index, loopback_device_index)

    def stop_audio_test(self) -> dict[str, Any]:
        return self._call("test_stop")

    def shutdown(self, timeout_sec: float = 5.0) -> bool:
        """Graceful finalize + worker exit (wire to app on_closing in C2)."""
        if self._worker is None or not self._worker.is_alive():
            return True
        try:
            self._call("shutdown")
        except Exception:
            pass
        self._worker.join(timeout=max(0.1, float(timeout_sec)))
        return not self._worker.is_alive()

    # -- session file helpers (module-level API, no worker needed) ----------

    def list_sessions(self) -> list[dict[str, Any]]:
        return list_sessions(self._root)

    def scan_recoverable_sessions(self) -> list[dict[str, Any]]:
        """Crash candidates on disk, excluding the session this worker owns.

        A live ``recording``/``paused`` session would otherwise be offered for
        recovery (and could be deleted) while its own streams are still open.
        """
        sessions = scan_recoverable_sessions(self._root)
        snapshot = self.get_status()
        if snapshot.get("state") not in ("recording", "paused"):
            return sessions
        active = str(snapshot.get("session_id") or "")
        if not active:
            return sessions
        return [
            manifest for manifest in sessions
            if str(manifest.get("session_id") or "") != active
        ]

    def recover_session(self, session_id: str) -> dict[str, Any] | None:
        return recover_session(session_id, self._root)

    def delete_session(self, session_id: str) -> bool:
        return delete_session(session_id, self._root)

    # -- worker thread ---------------------------------------------------------

    def _worker_main(self) -> None:
        try:
            self._backend.start()
            self._backend_available = True
        except Exception as exc:  # noqa: BLE001 - availability is reported, not raised
            self._backend_available = False
            self._backend_error = f"{type(exc).__name__}: {exc}"
        self._last_tick = self._monotonic()
        self._publish_snapshot()
        shutdown_requested = False
        try:
            while not shutdown_requested:
                try:
                    first = self._queue.get(timeout=_CALLBACK_QUEUE_TIMEOUT)
                except queue.Empty:
                    first = None
                batch: list[tuple] = []
                if first is not None:
                    batch.append(first)
                    # Drain everything already queued before padding: a real
                    # packet sitting behind another track's item must be
                    # accounted as pending, not padded over (ADR 0013 §3).
                    while True:
                        try:
                            batch.append(self._queue.get_nowait())
                        except queue.Empty:
                            break
                for item in batch:
                    if item[0] == "frame":
                        _kind, track, raw, frame_count = item
                        # A callback that raced with pause/stop carries audio
                        # from a timeline that is no longer being recorded;
                        # dropping it keeps the segment timeline monotonic.
                        if track in self._pending and self._state in ("recording", "testing"):
                            self._pending[track].append(raw)
                            self._pending_frames[track] += int(frame_count)
                    elif item[0] == "cmd":
                        _kind, method, args, reply = item
                        try:
                            result = self._dispatch(method, *args)
                            reply.put(("ok", result))
                        except Exception as exc:  # noqa: BLE001
                            reply.put(("err", exc))
                        if method == "shutdown":
                            shutdown_requested = True
                self._tick()
        finally:
            if self._state == "recording":
                try:
                    self._finalize_session(status="completed")
                except Exception:
                    pass
            self._close_all_streams()
            try:
                self._backend.terminate()
            except Exception:
                pass
            self._publish_snapshot()

    def _dispatch(self, method: str, *args: Any) -> Any:
        handlers = {
            "list_devices": self._cmd_list_devices,
            "start": self._cmd_start,
            "pause": self._cmd_pause,
            "resume": self._cmd_resume,
            "stop": self._cmd_stop,
            "test_start": self._cmd_test_start,
            "test_stop": self._cmd_test_stop,
            "shutdown": self._cmd_shutdown,
        }
        handler = handlers.get(method)
        if handler is None:
            raise RecorderError(f"unknown recorder command: {method}")
        return handler(*args)

    # -- time accounting -----------------------------------------------------

    def _advance_time(self, now: float) -> float:
        """Accumulate active (non-paused) elapsed; returns the delta."""
        if self._last_tick is None:
            self._last_tick = now
            return 0.0
        delta = max(0.0, now - self._last_tick)
        self._last_tick = now
        if self._state in ("recording", "testing"):
            self._active_elapsed += delta
            return delta
        return 0.0

    # -- device/track plumbing (worker only) ----------------------------------

    def _refresh_backend_if_idle(self) -> None:
        """Re-initialise PortAudio while idle so Auto sees the current output.

        PortAudio caches the default output device at ``Pa_Initialize()``;
        switching Headset <-> Speakers/FxSound is invisible to a long-lived
        ``PyAudio()`` instance. Terminating and starting a fresh instance
        (new ``PyAudio()``) refreshes that cache. Worker-thread only.

        No-op unless the recorder is idle/stopped/error with no open runtime
        stream handle: recording, paused and testing keep their stored
        runtime devices untouched (resume never re-resolves defaults).
        """
        if self._state not in ("idle", "stopped", "error"):
            return
        if any(runtime.handle is not None for runtime in self._tracks.values()):
            return
        was_available = bool(self._backend_available)
        try:
            self._backend.terminate()
            self._backend.start()
        except Exception as exc:  # noqa: BLE001 - reported via snapshot, not raised
            self._backend_available = False
            self._backend_error = f"{type(exc).__name__}: {exc}"
            # Never leave a half-initialised backend behind.
            try:
                self._backend.terminate()
            except Exception:
                pass
            self._publish_snapshot()
            return
        self._backend_available = True
        self._backend_error = None
        if not was_available:
            self._publish_snapshot()

    def _enumerate(self):
        if not self._backend_available:
            raise RecorderError(
                f"audio backend unavailable: {self._backend_error or 'unknown error'}")
        return self._backend.enumerate_devices()

    def _resolve_devices(self, mic_index, loopback_index, mode):
        devices, default_in, default_out = self._enumerate()
        mic = loopback = None
        if mode in ("dual", "mic_only"):
            if mic_index is not None:
                mic = next((d for d in devices if d.index == mic_index and not d.is_loopback), None)
                if mic is None:
                    raise RecorderError(f"microphone device {mic_index} not found")
            else:
                mic = select_default_mic(devices, default_in)
            if mic is None:
                raise RecorderError("no microphone device available")
        if mode in ("dual", "system_only"):
            if loopback_index is not None:
                loopback = next((d for d in devices if d.index == loopback_index and d.is_loopback), None)
                if loopback is None:
                    raise RecorderError(f"loopback device {loopback_index} not found")
            else:
                loopback = select_default_loopback(devices, default_out)
            if loopback is None:
                raise RecorderError("no WASAPI loopback device available")
        return mic, loopback

    def _make_callback(self, track: str):
        def _callback(raw: bytes, frame_count: int) -> None:
            self._queue.put(("frame", track, bytes(raw), int(frame_count)))
        return _callback

    def _open_track(self, track_key: str, device: AudioDevice) -> _TrackRuntime:
        channels = max(1, int(device.max_input_channels or 1))
        rate = int(device.default_sample_rate or 0)
        if rate <= 0:
            raise RecorderError(f"device {device.name!r} has no usable sample rate")
        errors: list[str] = []
        for fmt_name in ("paInt16", "paFloat32"):
            handle: Any = None
            try:
                handle = self._backend.open_stream(
                    device.index, channels, rate, fmt_name, self._make_callback(track_key))
                runtime = _TrackRuntime(
                    key=track_key, device=device, channels=channels,
                    rate=rate, format_name=fmt_name, handle=handle)
                handle.start()
                return runtime
            except Exception as exc:  # noqa: BLE001
                # A stream that opened but failed to start still holds a
                # hardware handle: close it before trying the next format.
                if handle is not None:
                    try:
                        handle.close()
                    except Exception:
                        pass
                errors.append(f"{fmt_name}: {type(exc).__name__}: {exc}")
        raise RecorderError(
            f"could not open {track_key} device {device.name!r}: {'; '.join(errors)}")

    def _discard_writers(self) -> None:
        for writer in list(self._writers.values()):
            try:
                writer.close()
            except Exception:
                pass
        self._writers = {}

    def _clear_pending(self) -> None:
        self._pending = {TRACK_MIC: [], TRACK_SYSTEM: []}
        self._pending_frames = {TRACK_MIC: 0, TRACK_SYSTEM: 0}

    def _close_all_streams(self) -> None:
        for runtime in list(self._tracks.values()):
            handle = runtime.handle
            runtime.handle = None
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    pass

    def _probe_disk_free(self) -> int | None:
        anchor = self._root
        try:
            anchor.mkdir(parents=True, exist_ok=True)
            return int(self._disk_usage_fn(anchor).free)
        except Exception:
            return None

    # -- segment writing -------------------------------------------------------

    def _open_segment(self) -> None:
        assert self._session_dir is not None
        self._writers = {}
        for key, runtime in self._tracks.items():
            filename = f"{_TRACK_PREFIXES[key]}_{self._seg_index:03d}.wav"
            path = self._session_dir / filename
            writer = wave.open(str(path), "wb")
            writer.setnchannels(runtime.channels)
            writer.setsampwidth(2)
            writer.setframerate(runtime.rate)
            self._writers[key] = writer
            runtime.seg_frames = 0
            runtime.seg_sum_sq = 0.0
            runtime.seg_peak_int = 0

    def _segment_stats(self, runtime: _TrackRuntime) -> dict[str, Any]:
        prefix = _TRACK_PREFIXES[runtime.key]
        filename = f"{prefix}_{self._seg_index:03d}.wav"
        frames = runtime.seg_frames
        total_samples = max(1, frames * runtime.channels)
        rms = math.sqrt(runtime.seg_sum_sq / total_samples) / 32768.0 if frames else 0.0
        peak = runtime.seg_peak_int / 32768.0
        return {
            "file": filename,
            "frames": frames,
            "duration_sec": round(frames / runtime.rate, 3) if runtime.rate else 0.0,
            "rms": round(rms, 6),
            "peak": round(peak, 6),
            "has_signal": runtime.seg_peak_int >= SILENCE_PEAK_INT16,
        }

    def _close_segment(self) -> None:
        if self._manifest is None or not self._writers:
            # Pausing already closed the open segment; finalizing a paused
            # session must not append a duplicate entry for the same files.
            return
        entry: dict[str, Any] = {"index": self._seg_index, TRACK_MIC: None, TRACK_SYSTEM: None}
        for key in (TRACK_MIC, TRACK_SYSTEM):
            runtime = self._tracks.get(key)
            writer = self._writers.pop(key, None)
            if writer is not None:
                try:
                    writer.close()
                except Exception:
                    pass
            if runtime is not None:
                # Only include tracks that belong to this session's mode.
                if self._mode == "dual" or (self._mode == "mic_only" and key == TRACK_MIC) \
                        or (self._mode == "system_only" and key == TRACK_SYSTEM):
                    entry[key] = self._segment_stats(runtime)
        self._manifest["segments"].append(entry)
        self._writers = {}

    def _write_pcm(self, runtime: _TrackRuntime, pcm: bytes, *, count_stats: bool = True) -> None:
        writer = self._writers.get(runtime.key)
        if writer is None:
            return
        writer.writeframes(pcm)
        frames = len(pcm) // (2 * runtime.channels) if runtime.channels else 0
        runtime.frames_written += frames
        runtime.seg_frames += frames
        if count_stats and pcm:
            samples = array.array("h")
            usable = len(pcm) - (len(pcm) % 2)
            samples.frombytes(pcm[:usable])
            stride = 1 if len(samples) <= 20000 else (len(samples) + 19999) // 20000
            for value in samples[::stride]:
                ivalue = int(value)
                runtime.seg_sum_sq += float(ivalue * ivalue)
                if abs(ivalue) > runtime.seg_peak_int:
                    runtime.seg_peak_int = abs(ivalue)

    def _pad_track(self, runtime: _TrackRuntime, missing_frames: int) -> None:
        remaining = int(missing_frames)
        if remaining <= 0:
            return
        while remaining > 0:
            take = min(remaining, _PAD_CHUNK_FRAMES)
            silence = b"\x00" * (take * runtime.channels * 2)
            self._write_pcm(runtime, silence, count_stats=False)
            remaining -= take

    def _flush_track(self, runtime: _TrackRuntime) -> None:
        pending = self._pending[runtime.key]
        if not pending:
            return
        raw_all = b"".join(pending)
        self._pending[runtime.key] = []
        self._pending_frames[runtime.key] = 0
        if runtime.format_name == "paFloat32":
            pcm = _float32_to_int16(raw_all)
        else:
            pcm = raw_all
        level = compute_level(pcm, runtime.channels)
        runtime.last_level = level
        if level["peak"] > self._window_peak[runtime.key]:
            self._window_peak[runtime.key] = level["peak"]
        self._level_dirty = True
        self._write_pcm(runtime, pcm)

    def _pad_and_flush(self) -> None:
        for runtime in list(self._tracks.values()):
            expected = int(self._active_elapsed * runtime.rate + 1e-9)
            pending_frames = self._pending_frames.get(runtime.key, 0)
            missing = (expected - pending_frames) - runtime.frames_written
            if missing > 0:
                self._pad_track(runtime, missing)
            self._flush_track(runtime)

    def _rotate_segment(self) -> None:
        self._close_segment()
        self._seg_index += 1
        self._seg_start_elapsed = self._active_elapsed
        self._open_segment()
        self._write_manifest()

    def _write_manifest(self) -> None:
        if self._manifest is None or self._session_dir is None:
            return
        self._manifest["active_duration_sec"] = round(self._active_elapsed, 3)
        _atomic_write_json(self._session_dir / "manifest.json", self._manifest)

    def _new_session_id(self) -> str:
        stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(self._time_fn()))
        return f"rec_{stamp}_{uuid.uuid4().hex[:6]}"

    def _finalize_session(self, *, status: str) -> dict[str, Any]:
        """Pad, flush, close the open segment, and persist the manifest."""
        if self._manifest is None:
            raise RecorderError("no active recording session")
        self._close_segment()
        self._discard_writers()
        self._close_all_streams()
        self._manifest["status"] = status
        self._manifest["ended_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._manifest["active_duration_sec"] = round(self._active_elapsed, 3)
        self._write_manifest()
        return json.loads(json.dumps(self._manifest))

    # -- commands (worker thread) --------------------------------------------

    def _cmd_list_devices(self) -> dict[str, Any]:
        self._refresh_backend_if_idle()
        if not self._backend_available:
            return {
                "available": False, "error": self._backend_error,
                "mics": [], "loopbacks": [],
                "default_mic_index": None, "default_loopback_index": None,
            }
        try:
            devices, default_in, default_out = self._backend.enumerate_devices()
        except Exception as exc:  # noqa: BLE001
            return {
                "available": False, "error": f"{type(exc).__name__}: {exc}",
                "mics": [], "loopbacks": [],
                "default_mic_index": None, "default_loopback_index": None,
            }
        mic = select_default_mic(devices, default_in)
        loopback = select_default_loopback(devices, default_out)
        mics = [d for d in devices if _is_wasapi(d) and not d.is_loopback and d.max_input_channels > 0]
        loopbacks = [d for d in devices if d.is_loopback]

        def entry(device: AudioDevice, selected: AudioDevice | None) -> dict[str, Any]:
            payload = device.to_dict()
            payload["is_default"] = bool(selected is not None and device.index == selected.index)
            return payload

        return {
            "available": True,
            "error": None,
            "mics": [entry(d, mic) for d in mics],
            "loopbacks": [entry(d, loopback) for d in loopbacks],
            "default_mic_index": mic.index if mic else None,
            "default_loopback_index": loopback.index if loopback else None,
        }

    def _cmd_start(self, mode, mic_index, loopback_index) -> dict[str, Any]:
        self._refresh_backend_if_idle()
        if self._state not in ("idle", "stopped", "error"):
            raise RecorderError(f"cannot start recording while {self._state}")
        mode = str(mode or "dual")
        if mode not in ("dual", "mic_only", "system_only"):
            raise RecorderError(f"unknown recording mode: {mode!r}")
        if not self._backend_available:
            self._state = "error"
            self._error = f"audio backend unavailable: {self._backend_error}"
            self._publish_snapshot()
            raise RecorderError(self._error)
        self._root.mkdir(parents=True, exist_ok=True)
        free = self._probe_disk_free()
        self._disk_free = free
        self._disk_warning = bool(free is not None and free < DISK_WARN_BYTES)
        if free is not None and free < DISK_STOP_BYTES:
            raise RecorderError("not enough disk space to start recording (< 250 MB free)")
        mic, loopback = self._resolve_devices(mic_index, loopback_index, mode)

        self._session_id = self._new_session_id()
        self._session_dir = self._root / self._session_id
        self._session_dir.mkdir(parents=True, exist_ok=False)
        self._mode = mode
        self._active_elapsed = 0.0
        self._seg_start_elapsed = 0.0
        self._seg_index = 0
        self._mic_silent_sec = 0.0
        self._mic_silent_warning = False
        self._error = None
        self._tracks = {}
        self._pending = {TRACK_MIC: [], TRACK_SYSTEM: []}
        self._pending_frames = {TRACK_MIC: 0, TRACK_SYSTEM: 0}
        self._manifest = {
            "version": 1,
            "session_id": self._session_id,
            "status": "recording",
            "mode": mode,
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "ended_at": None,
            "active_duration_sec": 0.0,
            "devices": {
                TRACK_MIC: mic.to_track_dict() if mic else None,
                TRACK_SYSTEM: loopback.to_track_dict() if loopback else None,
            },
            "segments": [],
            "warnings": (["disk_low"] if self._disk_warning else []),
        }
        try:
            # Persist the session before any hardware or segment file is
            # touched: a crash during stream open still leaves a recoverable
            # manifest behind.
            self._write_manifest()
            if mic is not None:
                self._tracks[TRACK_MIC] = self._open_track(TRACK_MIC, mic)
            if loopback is not None:
                self._tracks[TRACK_SYSTEM] = self._open_track(TRACK_SYSTEM, loopback)
            self._state = "recording"
            self._last_tick = self._monotonic()
            self._open_segment()
            self._write_manifest()
        except Exception as exc:  # noqa: BLE001
            self._discard_writers()
            self._close_all_streams()
            self._manifest["status"] = "error"
            try:
                self._write_manifest()
            except Exception:
                pass
            self._state = "error"
            self._error = str(exc)
            self._publish_snapshot()
            raise RecorderError(str(exc)) from exc
        self._publish_snapshot()
        return json.loads(json.dumps(self._manifest))

    def _cmd_pause(self) -> dict[str, Any]:
        if self._state != "recording":
            raise RecorderError(f"cannot pause while {self._state}")
        self._advance_time(self._monotonic())
        self._pad_and_flush()
        self._close_segment()
        self._close_all_streams()
        self._clear_pending()
        if self._manifest is not None:
            self._manifest["status"] = "paused"
            self._write_manifest()
        self._state = "paused"
        self._publish_snapshot()
        return self.get_status()

    def _cmd_resume(self) -> dict[str, Any]:
        if self._state != "paused":
            raise RecorderError(f"cannot resume while {self._state}")
        devices, default_in, default_out = self._enumerate()
        by_index = {d.index: d for d in devices}
        self._clear_pending()
        reopened: dict[str, _TrackRuntime] = {}
        try:
            for key, runtime in list(self._tracks.items()):
                device = by_index.get(runtime.device.index, runtime.device)
                fresh = self._open_track(key, device)
                fresh.frames_written = runtime.frames_written
                reopened[key] = fresh
        except Exception:
            # The other track may already be capturing (e.g. the loopback
            # endpoint disappeared while paused): close it so no hardware
            # handle leaks, then leave the session paused and stop-able.
            for fresh in reopened.values():
                handle = fresh.handle
                fresh.handle = None
                if handle is not None:
                    try:
                        handle.close()
                    except Exception:
                        pass
            raise
        self._tracks.update(reopened)
        self._seg_index = len(self._manifest["segments"]) if self._manifest else 0
        self._seg_start_elapsed = self._active_elapsed
        self._open_segment()
        if self._manifest is not None:
            self._manifest["status"] = "recording"
            self._write_manifest()
        self._state = "recording"
        self._last_tick = self._monotonic()
        self._publish_snapshot()
        return self.get_status()

    def _cmd_stop(self) -> dict[str, Any]:
        if self._state == "testing":
            raise RecorderError("use stop_audio_test() while testing audio")
        if self._state not in ("recording", "paused"):
            raise RecorderError(f"cannot stop while {self._state}")
        if self._state == "recording":
            self._advance_time(self._monotonic())
            self._pad_and_flush()
        manifest = self._finalize_session(status="completed")
        self._state = "stopped"
        self._publish_snapshot()
        return manifest

    def _cmd_test_start(self, duration_sec, mode, mic_index, loopback_index) -> dict[str, Any]:
        self._refresh_backend_if_idle()
        if self._state not in ("idle", "stopped", "error"):
            raise RecorderError(f"cannot start audio test while {self._state}")
        if not self._backend_available:
            raise RecorderError(f"audio backend unavailable: {self._backend_error}")
        mode = str(mode or "dual")
        if mode not in ("dual", "mic_only", "system_only"):
            raise RecorderError(f"unknown test mode: {mode!r}")
        mic, loopback = self._resolve_devices(mic_index, loopback_index, mode)
        self._tracks = {}
        self._pending = {TRACK_MIC: [], TRACK_SYSTEM: []}
        self._pending_frames = {TRACK_MIC: 0, TRACK_SYSTEM: 0}
        self._active_elapsed = 0.0
        self._mic_silent_sec = 0.0
        self._mic_silent_warning = False
        self._error = None
        try:
            if mic is not None:
                self._tracks[TRACK_MIC] = self._open_track(TRACK_MIC, mic)
            if loopback is not None:
                self._tracks[TRACK_SYSTEM] = self._open_track(TRACK_SYSTEM, loopback)
        except Exception as exc:  # noqa: BLE001
            self._close_all_streams()
            self._state = "error"
            self._error = str(exc)
            self._publish_snapshot()
            raise RecorderError(str(exc)) from exc
        self._mode = mode
        self._session_id = None
        # Audio tests run 1-30s (UI default 10s); never clamp 10s down.
        self._test_duration = max(1.0, min(30.0, float(duration_sec)))
        self._state = "testing"
        self._last_tick = self._monotonic()
        self._last_level_emit = 0.0
        self._publish_snapshot()
        return self.get_status()

    def _cmd_test_stop(self) -> dict[str, Any]:
        if self._state != "testing":
            raise RecorderError(f"cannot stop audio test while {self._state}")
        self._close_all_streams()
        self._state = "idle"
        self._active_elapsed = 0.0
        self._publish_snapshot()
        return self.get_status()

    def _cmd_shutdown(self) -> dict[str, Any]:
        if self._state == "recording":
            self._advance_time(self._monotonic())
            self._pad_and_flush()
            self._finalize_session(status="completed")
            self._state = "stopped"
        elif self._state == "paused":
            self._finalize_session(status="completed")
            self._state = "stopped"
        elif self._state == "testing":
            self._close_all_streams()
            self._state = "idle"
        self._publish_snapshot()
        return {"shutdown": True}

    # -- tick: padding, levels, detectors, rotation (worker only) ------------

    def _tick(self) -> None:
        now = self._monotonic()
        if self._state == "testing":
            delta = self._advance_time(now)
            self._drain_testing_audio()
            self._update_detectors(delta)
            self._maybe_emit_level(now)
            if self._active_elapsed >= self._test_duration:
                self._close_all_streams()
                self._state = "idle"
                self._active_elapsed = 0.0
            self._publish_snapshot()
            return
        if self._state != "recording":
            self._last_tick = now
            return
        delta = self._advance_time(now)
        self._pad_and_flush()
        is_rotated = False
        if self._active_elapsed - self._seg_start_elapsed >= self._segment_duration - 1e-9:
            self._rotate_segment()
            is_rotated = True
        self._update_detectors(delta)
        self._maybe_emit_level(now)
        self._check_disk_periodic(now)
        self._publish_snapshot()

    def _drain_testing_audio(self) -> None:
        for runtime in list(self._tracks.values()):
            pending = self._pending[runtime.key]
            if not pending:
                continue
            raw_all = b"".join(pending)
            self._pending[runtime.key] = []
            self._pending_frames[runtime.key] = 0
            pcm = _float32_to_int16(raw_all) if runtime.format_name == "paFloat32" else raw_all
            level = compute_level(pcm, runtime.channels)
            runtime.last_level = level
            if level["peak"] > self._window_peak[runtime.key]:
                self._window_peak[runtime.key] = level["peak"]
            self._level_dirty = True

    def _update_detectors(self, delta: float) -> None:
        if self._state in ("recording", "testing") and TRACK_MIC in self._tracks:
            if self._window_peak.get(TRACK_MIC, 0.0) < SILENCE_PEAK_THRESHOLD:
                self._mic_silent_sec += delta
            else:
                self._mic_silent_sec = 0.0
            self._mic_silent_warning = self._mic_silent_sec >= MIC_SILENCE_WARN_SEC - 1e-9
        self._window_peak = {TRACK_MIC: 0.0, TRACK_SYSTEM: 0.0}

    def _maybe_emit_level(self, now: float) -> None:
        if self._on_level is None or not self._level_dirty:
            return
        if now - self._last_level_emit < LEVEL_THROTTLE_SEC:
            return
        self._last_level_emit = now
        self._level_dirty = False
        # Build from live runtime state — the published snapshot lags one tick.
        payload = {
            "state": self._state,
            "session_id": self._session_id,
            "active_duration_sec": round(self._active_elapsed, 3),
            "mic": dict(self._tracks[TRACK_MIC].last_level) if TRACK_MIC in self._tracks and self._tracks[TRACK_MIC].last_level else None,
            "system": dict(self._tracks[TRACK_SYSTEM].last_level) if TRACK_SYSTEM in self._tracks and self._tracks[TRACK_SYSTEM].last_level else None,
            "mic_silent_warning": bool(self._mic_silent_warning),
            "monotonic": now,
        }
        try:
            self._on_level(payload)
        except Exception:
            pass

    def _check_disk_periodic(self, now: float) -> None:
        if now - self._last_disk_check < 1.0:
            return
        self._last_disk_check = now
        free = self._probe_disk_free()
        self._disk_free = free
        if free is None:
            return
        was_warning = self._disk_warning
        self._disk_warning = free < DISK_WARN_BYTES
        if free < DISK_STOP_BYTES and self._state == "recording":
            if self._manifest is not None:
                self._manifest.setdefault("warnings", []).append("disk_low_auto_stop")
            self._finalize_session(status="completed")
            self._state = "stopped"


__all__ = [
    "DEFAULT_RECORDINGS_ROOT", "DEFAULT_SEGMENT_DURATION_SEC",
    "DISK_STOP_BYTES", "DISK_WARN_BYTES", "AudioBackend", "AudioDevice",
    "PyAudioWPatchBackend", "RecorderController", "RecorderError",
    "StreamHandle", "compute_level", "delete_session", "list_sessions",
    "load_session_manifest", "recover_session", "repair_wav_header",
    "resolve_session_dir", "scan_recoverable_sessions",
    "select_default_loopback", "select_default_mic", "update_session_manifest",
]
