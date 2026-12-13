"""Dual-track post-recording pipeline (Phase C Slice C2, ADR 0013 §6).

Turns one finished live-recording session into the standard Meeting document:

``Output/_Meetings/<YYYY-MM-DD_Title>/Transcript/<Title>.md``
``Output/_Meetings/<YYYY-MM-DD_Title>/Summary/<Title>_<preset>.md``

Each track is transcribed separately — the microphone maps to ``You`` and the
system loopback to ``Remote`` (``Remote 1``/``Remote 2`` when the cloud
provider diarizes). Segments are merged chronologically by
``(start_sec, end_sec, track_order)`` and rendered with the existing intake
contract, so the Library scanner, MoM preset, exporters and checkpoints keep
working unchanged.

Privacy invariant (ADR 0013 §5): nothing here runs automatically from
``RecorderController.stop_recording()``. Audio leaves the machine only when the
caller explicitly invokes :func:`run_recording_pipeline`.
"""

from __future__ import annotations

import array
import os
import re
import wave
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import audio_engine
import audio_recorder
import meeting_intake
import prompt_manager
import stt_engine
import summarizer
from audio_engine import AudioChunk
from config_manager import resolve_output_dir
from orchestration import auto_export_after_summary, scrub
from secret_safety import sanitize as _sanitize_secret

TRACK_MIC = audio_recorder.TRACK_MIC
TRACK_SYSTEM = audio_recorder.TRACK_SYSTEM
TRACK_ORDER = {TRACK_MIC: 0, TRACK_SYSTEM: 1}

# Every cloud adapter can emit speaker labels; whisper_local cannot (ADR 0012).
DIARIZING_PROVIDERS = frozenset(
    {"gemini", "speechmatics", "deepgram", "assemblyai"})
LOCAL_SPEAKER = "You"
REMOTE_SPEAKER = "Remote"
DEFAULT_PRESET_ID = "meeting_mom"
MAX_PASSTHROUGH_BYTES = meeting_intake.MAX_DIRECT_BYTES  # 18 MB without ffmpeg

_COPY_BLOCK_FRAMES = 32768
_WHITESPACE_RE = re.compile(r"\s+")


class RecordingPipelineError(RuntimeError):
    """Actionable post-recording failure (missing session, empty audio, no ffmpeg)."""


@dataclass
class StitchedTrack:
    """One track's concatenated, header-valid WAV on the session timeline."""

    track: str
    path: Path
    channels: int
    sample_rate: int
    frames: int
    duration_sec: float
    segments: int
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "track": self.track,
            "file": self.path.name,
            "channels": self.channels,
            "sample_rate": self.sample_rate,
            "frames": self.frames,
            "duration_sec": round(self.duration_sec, 3),
            "segments": self.segments,
        }


@dataclass
class RecordingPipelineResult:
    """Structured outcome of one live-recording transcription job."""

    ok: bool
    transcript_path: Path | None = None
    summary_path: Path | None = None
    document_dir: Path | None = None
    provider: str = ""
    model: str = ""
    partial: bool = False
    cancelled: bool = False
    message: str = ""
    warnings: list[str] = field(default_factory=list)
    tracks: dict[str, dict[str, Any]] = field(default_factory=dict)
    recording_deleted: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "transcript_path": str(self.transcript_path) if self.transcript_path else None,
            "summary_path": str(self.summary_path) if self.summary_path else None,
            "document_dir": str(self.document_dir) if self.document_dir else None,
            "provider": self.provider,
            "model": self.model,
            "partial": bool(self.partial),
            "cancelled": bool(self.cancelled),
            "message": self.message,
            "warnings": list(self.warnings),
            "tracks": {key: dict(value) for key, value in self.tracks.items()},
            "recording_deleted": bool(self.recording_deleted),
        }


# ---------------------------------------------------------------------------
# Session plan / timeline helpers
# ---------------------------------------------------------------------------

def _cancelled(cancel_event: Any) -> bool:
    if cancel_event is None:
        return False
    probe = getattr(cancel_event, "is_set", None)
    return bool(probe()) if callable(probe) else bool(cancel_event)


def _track_error(exc: BaseException, api_key: str) -> str:
    """Redact the exact active STT key without scanning the DPAPI vault."""
    key = str(api_key or "")
    return _sanitize_secret(str(exc), key, extra_secrets=[key] if key else [])


def session_started(manifest: dict[str, Any]) -> datetime:
    """Recording start in local time; falls back to now for legacy manifests."""
    raw = str((manifest or {}).get("started_at") or "").strip()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        parsed = datetime.now(timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone()


def default_title(manifest: dict[str, Any]) -> str:
    return f"Live Meeting {session_started(manifest).strftime('%H.%M')}"


def load_session(
    session_id: str, recordings_root: Path | str | None = None
) -> tuple[Path, dict[str, Any]]:
    """Load one session directory + manifest, rejecting traversal ids."""
    try:
        session_dir = audio_recorder.resolve_session_dir(session_id, recordings_root)
    except audio_recorder.RecorderError as exc:
        raise RecordingPipelineError(str(exc)) from exc
    if not session_dir.is_dir():
        raise RecordingPipelineError(f"Recording session not found: {session_id}")
    manifest = audio_recorder.load_session_manifest(session_id, recordings_root)
    if manifest is None:
        raise RecordingPipelineError(
            f"Recording session {session_id} has no readable manifest.json")
    return session_dir, manifest


def plan_tracks(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Per-track readiness: only tracks with `has_signal` and frames > 0 run STT."""
    mode = str(manifest.get("mode") or "dual")
    plan: dict[str, dict[str, Any]] = {}
    for track in (TRACK_MIC, TRACK_SYSTEM):
        if mode == "mic_only" and track == TRACK_SYSTEM:
            plan[track] = {"status": "disabled", "segments": 0, "frames": 0}
            continue
        if mode == "system_only" and track == TRACK_MIC:
            plan[track] = {"status": "disabled", "segments": 0, "frames": 0}
            continue
        entries: list[dict[str, Any]] = []
        for segment in manifest.get("segments") or []:
            if not isinstance(segment, dict):
                continue
            entry = segment.get(track)
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("file") or "")
            frames = int(entry.get("frames") or 0)
            if not name or frames <= 0:
                continue
            entries.append({
                "index": int(segment.get("index") or 0),
                "file": name,
                "frames": frames,
                "has_signal": bool(entry.get("has_signal")),
                "duration_sec": float(entry.get("duration_sec") or 0.0),
            })
        has_signal = any(entry["has_signal"] for entry in entries)
        plan[track] = {
            "status": "ready" if has_signal and entries else "silent",
            "segments": len(entries),
            "frames": sum(entry["frames"] for entry in entries),
            "entries": entries,
        }
    return plan


def track_checkpoint_key(
    session_id: str,
    track: str,
    chunks: list[Any],
    *,
    provider: str,
    model: str = "",
    language: str = "id_en",
    diarize: bool = False,
) -> str:
    """Deterministic checkpoint key isolated per session AND track.

    ``stt_engine.transcribe_chunks`` uses this value as the checkpoint file
    name. The stable session/track prefix guarantees the microphone and system
    tracks can never share (and overwrite) one checkpoint, even if their audio
    chunks happen to be byte-identical; the fingerprint keeps provider/model/
    language/diarization changes from resuming a stale checkpoint.
    """
    safe_session = "".join(
        char if (char.isascii() and (char.isalnum() or char in "-_")) else "_"
        for char in str(session_id or "")
    )[:60] or "session"
    fingerprint = stt_engine.checkpoint_fingerprint(
        chunks,
        provider=provider,
        model=model,
        language=language,
        diarize=diarize,
    )
    return f"rec-{safe_session}-{track}-{fingerprint}"


# ---------------------------------------------------------------------------
# Pure-Python WAV stitching / downmix (no ffmpeg fallback)
# ---------------------------------------------------------------------------

def _manifest_segment_frames(entry: dict[str, Any], rate: int) -> int:
    frames = int(entry.get("frames") or 0)
    if frames <= 0:
        duration = float(entry.get("duration_sec") or 0.0)
        frames = int(duration * rate) if rate else 0
    return max(0, frames)


def _detect_track_params(
    session: Path, entries: list[dict[str, Any]]
) -> tuple[int, int, int] | None:
    """First readable segment defines the track format for silence padding."""
    for entry in entries:
        name = str(entry.get("file") or "")
        try:
            with wave.open(str(session / name), "rb") as handle:
                params = handle.getparams()
        except (OSError, EOFError, wave.Error):
            continue
        if int(params.sampwidth) != 2:
            raise RecordingPipelineError(
                f"{name}: unsupported sample width {params.sampwidth}")
        return (
            int(params.nchannels),
            int(params.sampwidth),
            int(params.framerate),
        )
    return None


def stitch_track(
    session_dir: Path | str,
    manifest: dict[str, Any],
    track: str,
    workdir: Path | str,
) -> StitchedTrack:
    """Concatenate one track's valid segments into an atomically written WAV.

    Segments must share ``nchannels/sampwidth/framerate``; a missing or
    unreadable segment is replaced with silence of its declared frame count so
    later audio never shifts on the session timeline.
    """
    if track not in (TRACK_MIC, TRACK_SYSTEM):
        raise RecordingPipelineError(f"unknown recording track: {track!r}")
    session = Path(session_dir)
    folder = Path(workdir)
    folder.mkdir(parents=True, exist_ok=True)
    plan = plan_tracks(manifest).get(track) or {}
    entries = list(plan.get("entries") or [])
    if not entries:
        raise RecordingPipelineError(f"no {track} segments to stitch")

    params = _detect_track_params(session, entries)
    if params is None:
        raise RecordingPipelineError(f"no readable {track} audio segment")

    output = folder / f"{track}_stitched.wav"
    temporary = output.with_name(output.name + ".tmp")
    warnings: list[str] = []
    total_frames = 0
    used = 0

    try:
        with wave.open(str(temporary), "wb") as sink:
            sink.setnchannels(params[0])
            sink.setsampwidth(params[1])
            sink.setframerate(params[2])
            for entry in entries:
                name = str(entry.get("file") or "")
                path = session / name
                source = None
                try:
                    source = wave.open(str(path), "rb")
                    src_params = source.getparams()
                    current = (
                        int(src_params.nchannels),
                        int(src_params.sampwidth),
                        int(src_params.framerate),
                    )
                    if current != params:
                        raise RecordingPipelineError(
                            f"{name}: segment format {current} does not match "
                            f"the track format {params}")
                    while True:
                        block = source.readframes(_COPY_BLOCK_FRAMES)
                        if not block:
                            break
                        sink.writeframes(block)
                    total_frames += int(src_params.nframes)
                    used += 1
                except (OSError, EOFError, wave.Error):
                    missing = _manifest_segment_frames(entry, params[2])
                    if missing:
                        _write_silence(sink, params[0], missing)
                        total_frames += missing
                    warnings.append(f"Skipped unreadable {track} segment {name}")
                finally:
                    if source is not None:
                        try:
                            source.close()
                        except Exception:
                            pass
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    if used == 0:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise RecordingPipelineError(f"no readable {track} audio segment")
    os.replace(temporary, output)
    rate = params[2]
    return StitchedTrack(
        track=track,
        path=output,
        channels=params[0],
        sample_rate=rate,
        frames=total_frames,
        duration_sec=(total_frames / rate) if rate else 0.0,
        segments=used,
        warnings=warnings,
    )


def _write_silence(sink: wave.Wave_write, channels: int, frames: int) -> None:
    remaining = max(0, int(frames))
    while remaining > 0:
        take = min(remaining, _COPY_BLOCK_FRAMES)
        sink.writeframes(b"\x00" * (take * channels * 2))
        remaining -= take


def _downmix_wav_to_mono(source: Path | str, target: Path | str) -> Path:
    """Average all channels to mono int16 (stdlib only), atomically."""
    src_path = Path(source)
    out_path = Path(target)
    temporary = out_path.with_name(out_path.name + ".tmp")
    try:
        with wave.open(str(src_path), "rb") as src, \
                wave.open(str(temporary), "wb") as dst:
            channels = int(src.getnchannels())
            sampwidth = int(src.getsampwidth())
            rate = int(src.getframerate())
            if sampwidth != 2:
                raise RecordingPipelineError(
                    f"{src_path.name}: unsupported sample width {sampwidth}")
            dst.setnchannels(1)
            dst.setsampwidth(2)
            dst.setframerate(rate)
            while True:
                raw = src.readframes(_COPY_BLOCK_FRAMES)
                if not raw:
                    break
                samples = array.array("h")
                samples.frombytes(raw)
                if channels == 1:
                    mono = samples
                elif channels == 2:
                    left = samples[0::2]
                    right = samples[1::2]
                    mono = array.array(
                        "h", ((a + b) >> 1 for a, b in zip(left, right)))
                else:
                    columns = [samples[index::channels] for index in range(channels)]
                    mono = array.array(
                        "h",
                        (int(sum(values) / channels) for values in zip(*columns)),
                    )
                dst.writeframes(mono.tobytes())
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    os.replace(temporary, out_path)
    return out_path


def prepare_track_media(
    stitched: StitchedTrack,
    workdir: Path | str,
    *,
    ffmpeg_available: bool,
    chunk_minutes: int = 25,
) -> tuple[meeting_intake.PreparedAudio, list[str]]:
    """Turn a stitched WAV into upload chunks with the existing intake contract.

    With ffmpeg the file is normalized to mono 16 kHz/32 kbps MP3 and chunked
    (ADR 0011 §4). Without it, a native WAV is passed through up to 18 MB; a
    multi-channel WAV is downmixed in pure Python first when the result fits,
    otherwise the user is pointed at Settings → Engine.
    """
    folder = Path(workdir)
    warnings: list[str] = []
    if ffmpeg_available:
        prepared = meeting_intake.prepare_audio(
            stitched.path,
            folder,
            ffmpeg_available=True,
            chunk_minutes=chunk_minutes,
        )
        return prepared, warnings

    size = stitched.path.stat().st_size
    usable = stitched.path
    if stitched.channels > 1:
        projected = stitched.frames * 2  # mono int16 payload
        if projected > MAX_PASSTHROUGH_BYTES:
            raise _ffmpeg_required(stitched, projected)
        mono_path = folder / f"{stitched.track}_mono.wav"
        _downmix_wav_to_mono(stitched.path, mono_path)
        usable = mono_path
        warnings.append(
            f"Downmixed {stitched.channels}-channel {stitched.track} audio to "
            "mono without ffmpeg")
        size = usable.stat().st_size
    if size > MAX_PASSTHROUGH_BYTES:
        raise _ffmpeg_required(stitched, size)
    chunk = AudioChunk(
        index=0,
        path=usable.resolve(),
        start_sec=0.0,
        duration_sec=round(stitched.duration_sec, 3),
        size_bytes=size,
    )
    return meeting_intake.PreparedAudio(
        chunks=[chunk], workdir=folder, direct=True,
        duration_sec=stitched.duration_sec,
    ), warnings


def _ffmpeg_required(stitched: StitchedTrack, size: int) -> RecordingPipelineError:
    megabytes = size / (1024 * 1024)
    limit = MAX_PASSTHROUGH_BYTES / (1024 * 1024)
    return RecordingPipelineError(
        f"The {stitched.track} track is {megabytes:.1f} MB after processing, "
        f"above the {limit:.0f} MB passthrough limit. Open Settings → Engine and "
        "install the audio engine (ffmpeg) to transcribe long recordings.")


def _require_whisper_input(
    stitched: StitchedTrack, provider: str, ffmpeg_available: bool
) -> None:
    """whisper.cpp only reads 16 kHz mono WAV natively without ffmpeg.

    With ffmpeg the existing preprocessing converts any device-native format,
    so this guard only fires on the fresh-install path (no sidecar) and fails
    before any track is sent to the local engine.
    """
    if provider != "whisper_local" or ffmpeg_available:
        return
    if stitched.channels == 1 and stitched.sample_rate == 16000:
        return
    raise RecordingPipelineError(
        "Local Whisper without the audio engine needs a 16 kHz mono WAV; this "
        f"{stitched.track} track is {stitched.channels}-channel at "
        f"{stitched.sample_rate} Hz. Open Settings → Engine and install the "
        "audio engine (ffmpeg), or switch to a cloud STT provider in "
        "Settings → Transcription.")


# ---------------------------------------------------------------------------
# Speaker attribution / chronological merge
# ---------------------------------------------------------------------------

def render_dual_track_markdown(segments: list[stt_engine.TranscriptSegment]) -> str:
    """Render ``You``/``Remote`` labels (stt_engine's renderer only knows Speaker N)."""
    lines: list[str] = []
    for segment in segments:
        text = _WHITESPACE_RE.sub(" ", str(segment.text or "")).strip()
        if not text:
            continue
        stamp = f"[{stt_engine.format_timestamp(segment.start_sec)}]"
        speaker = str(segment.speaker or "").strip()
        if speaker:
            lines.append(f"{stamp} **[{speaker}]**: {text}")
        else:
            lines.append(f"{stamp} {text}")
    return "\n".join(lines)


def map_local_segments(
    result: stt_engine.SttResult, local_speaker: str = LOCAL_SPEAKER
) -> tuple[list[stt_engine.TranscriptSegment], list[str]]:
    """Every microphone segment belongs to the local user."""
    label = str(local_speaker or "").strip() or LOCAL_SPEAKER
    return [
        stt_engine.TranscriptSegment(
            segment.start_sec, segment.end_sec, label, segment.text)
        for segment in result.segments
    ], [label]


def map_remote_segments(
    result: stt_engine.SttResult, *, diarized: bool
) -> tuple[list[stt_engine.TranscriptSegment], list[str], list[str]]:
    """Map system-audio speakers to ``Remote`` / ``Remote N``.

    Returns ``(segments, speakers, warnings)``. Cloud providers label speakers
    as ``Speaker N``; the mapping is deterministic by first appearance. A
    provider without diarization collapses to one remote speaker.
    """
    warnings: list[str] = []
    if not diarized:
        mapped = [
            stt_engine.TranscriptSegment(
                segment.start_sec, segment.end_sec, REMOTE_SPEAKER, segment.text)
            for segment in result.segments
        ]
        providers = str(result.provider or "").strip() or "this provider"
        warnings.append(
            f"Speaker diarization is unavailable for {providers}; all remote "
            f"speech is labeled {REMOTE_SPEAKER}.")
        return mapped, ([REMOTE_SPEAKER] if mapped else []), warnings

    order: list[str] = []
    for segment in result.segments:
        label = str(segment.speaker or "").strip()
        if label and label not in order:
            order.append(label)
    if len(order) <= 1:
        labels = {label: REMOTE_SPEAKER for label in order}
    else:
        labels = {
            label: f"{REMOTE_SPEAKER} {index + 1}"
            for index, label in enumerate(order)
        }
        if any(not str(segment.speaker or "").strip() for segment in result.segments):
            labels[""] = REMOTE_SPEAKER
    mapped = [
        stt_engine.TranscriptSegment(
            segment.start_sec,
            segment.end_sec,
            labels.get(str(segment.speaker or "").strip(), REMOTE_SPEAKER),
            segment.text,
        )
        for segment in result.segments
    ]
    speakers: list[str] = []
    for segment in mapped:
        if segment.speaker not in speakers:
            speakers.append(segment.speaker)
    return mapped, speakers, warnings


def merge_track_segments(
    track_segments: dict[str, list[stt_engine.TranscriptSegment]]
) -> list[stt_engine.TranscriptSegment]:
    """Merge both tracks chronologically: (start, end, track_order)."""
    rows: list[tuple[float, float, int, stt_engine.TranscriptSegment]] = []
    for track, segments in track_segments.items():
        order = TRACK_ORDER.get(track, 99)
        for segment in segments:
            rows.append((
                round(float(segment.start_sec), 3),
                round(float(segment.end_sec), 3),
                order,
                segment,
            ))
    rows.sort(key=lambda row: (row[0], row[1], row[2]))
    return [row[3] for row in rows]


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def _clean_title(value: Any, manifest: dict[str, Any]) -> str:
    text = str(value or "").strip() or default_title(manifest)
    return meeting_intake.clean_title(text)


def _coerce_participants(value: Any) -> list[str]:
    return prompt_manager.normalize_participants(value)


def run_recording_pipeline(
    session_id: str,
    config: dict[str, Any],
    *,
    recordings_root: Path | str | None = None,
    title: str = "",
    participants: Any = None,
    local_speaker: str = LOCAL_SPEAKER,
    preset_id: str = DEFAULT_PRESET_ID,
    auto_summarize: bool = True,
    delete_recording_after: bool = False,
    workdir: Path | str | None = None,
    progress_cb: Callable[[str], None] | None = None,
    log_cb: Callable[[str], None] | None = None,
    cancel_event: Any = None,
    stt_fn: Callable[..., stt_engine.SttResult] | None = None,
    summarize_fn: Callable[..., Any] | None = None,
    export_fn: Callable[..., Any] | None = None,
    ffmpeg_available: bool | None = None,
) -> RecordingPipelineResult:
    """Transcribe one explicitly chosen recording session.

    Never called by ``stop_recording()``. The caller must ensure the session is
    not still recording/paused (the bridge enforces that against the live
    ``RecorderController``); the job lock is owned by the caller too.
    """
    cfg = dict(config or {})
    session_dir, manifest = load_session(session_id, recordings_root)
    status = str(manifest.get("status") or "")
    if status in ("recording", "paused"):
        raise RecordingPipelineError(
            f"Recording session {session_id} is still marked {status}; "
            "stop and recover it before transcribing.")

    provider = stt_engine.normalize_provider(cfg.get("stt_provider") or "gemini")
    api_key, key_status, _reused = stt_engine.resolve_stt_key(provider, cfg)
    if provider not in stt_engine.STT_KEYLESS_PROVIDERS and not str(api_key or "").strip():
        raise RecordingPipelineError(
            f"Missing {provider} STT API key ({key_status}). Add it in "
            "Settings → Transcription, then retry.")
    diarized = provider in DIARIZING_PROVIDERS

    def report(message: str) -> None:
        if progress_cb:
            try:
                progress_cb(message)
            except Exception:
                pass

    warnings: list[str] = []
    result_tracks: dict[str, dict[str, Any]] = {}

    def warn(message: str) -> None:
        warnings.append(str(message))
        if log_cb:
            try:
                log_cb("[WARN] " + str(message))
            except Exception:
                pass

    def cancelled(message: str = "") -> RecordingPipelineResult:
        return RecordingPipelineResult(
            False,
            cancelled=True,
            message=message or "Cancelled; the recording was kept and no transcript was written.",
            warnings=warnings,
            tracks=result_tracks,
        )

    plan = plan_tracks(manifest)
    ready = [track for track in (TRACK_MIC, TRACK_SYSTEM)
             if plan.get(track, {}).get("status") == "ready"]
    for track in (TRACK_MIC, TRACK_SYSTEM):
        track_status = plan.get(track, {}).get("status", "disabled")
        if track_status == "silent":
            result_tracks[track] = {
                "status": "silent",
                "segments": int(plan[track].get("segments") or 0),
            }
            warn(_silent_track_warning(track))
        elif track_status == "disabled":
            result_tracks[track] = {"status": "disabled", "segments": 0}
    if not ready:
        raise RecordingPipelineError(
            "No speech was captured on the microphone or system track. "
            "Nothing was sent to the STT provider.")
    if _cancelled(cancel_event):
        return cancelled()

    resolved_title = _clean_title(title, manifest)
    started = session_started(manifest)
    output_plan = meeting_intake.media_output_plan(
        resolve_output_dir(cfg), "meeting", resolved_title, day=started.date())
    resolved_title = output_plan["safe_title"]
    names = _coerce_participants(participants)

    try:
        minutes = int(cfg.get("stt_chunk_minutes") or 25)
    except (TypeError, ValueError):
        minutes = 25
    if ffmpeg_available is None:
        try:
            ffmpeg_available = bool(audio_engine.get_ffmpeg_status().available)
        except Exception:
            ffmpeg_available = False

    created_workdir = workdir is None
    folder = (
        Path(workdir) if workdir is not None
        else audio_engine.AUDIO_TMP_DIR / f"rec-{session_dir.name}"
    )
    folder.mkdir(parents=True, exist_ok=True)
    transcriber = stt_fn or stt_engine.transcribe_chunks
    track_segments: dict[str, list[stt_engine.TranscriptSegment]] = {}
    models: list[str] = []
    partial = False
    saved_result: RecordingPipelineResult | None = None
    language = str(cfg.get("stt_language") or "id_en")
    model_setting = str(cfg.get("stt_model") or "")

    try:
        # Phase 1 — stitch, validate and normalize every ready track BEFORE any
        # STT call, so a missing ffmpeg / bad format / whisper mismatch fails
        # fast instead of spending cloud quota on the other track first.
        prepared_tracks: dict[str, meeting_intake.PreparedAudio] = {}
        for track in ready:
            if _cancelled(cancel_event):
                return cancelled()
            label = "microphone" if track == TRACK_MIC else "system audio"
            report(f"Stitching {label}…")
            try:
                stitched = stitch_track(session_dir, manifest, track, folder)
                for warning in stitched.warnings:
                    warn(warning)
                _require_whisper_input(
                    stitched, provider, bool(ffmpeg_available))
                prepared, media_warnings = prepare_track_media(
                    stitched, folder,
                    ffmpeg_available=bool(ffmpeg_available),
                    chunk_minutes=minutes,
                )
                for warning in media_warnings:
                    warn(warning)
            except RecordingPipelineError:
                raise
            except Exception as exc:  # noqa: BLE001 - per-track, keep the other
                message = _track_error(exc, api_key)
                result_tracks[track] = {"status": "error", "message": message}
                warn(f"{label.capitalize()} audio preparation failed: {message}")
                continue
            prepared_tracks[track] = prepared

        # Phase 2 — transcribe each ready track with isolated diarization and
        # checkpoint keys (mic = You, system = Remote / Remote N).
        for track in ready:
            prepared = prepared_tracks.get(track)
            if prepared is None:
                continue
            if _cancelled(cancel_event):
                return cancelled()
            label = "microphone" if track == TRACK_MIC else "system audio"
            report(f"Transcribing {label}…")
            track_diarize = track == TRACK_SYSTEM and diarized
            checkpoint_key = track_checkpoint_key(
                session_dir.name,
                track,
                prepared.chunks,
                provider=provider,
                model=model_setting,
                language=language,
                diarize=track_diarize,
            )
            try:
                transcript = transcriber(
                    prepared.chunks,
                    provider=provider,
                    api_key=api_key,
                    model=model_setting,
                    language=language,
                    diarize=track_diarize,
                    region=str(cfg.get("stt_speechmatics_region") or "eu1"),
                    checkpoint_key=checkpoint_key,
                    progress_cb=progress_cb,
                    cancel_event=cancel_event,
                )
            except RecordingPipelineError:
                raise
            except Exception as exc:  # noqa: BLE001 - per-track, keep the other
                message = _track_error(exc, api_key)
                result_tracks[track] = {"status": "error", "message": message}
                warn(f"{label.capitalize()} transcription failed: {message}")
                continue
            if _cancelled(cancel_event):
                return cancelled()
            for warning in transcript.warnings:
                warn(warning)
            if transcript.model:
                models.append(str(transcript.model))
            if track == TRACK_MIC:
                mapped, speakers = map_local_segments(transcript, local_speaker)
            else:
                mapped, speakers, mapping_warnings = map_remote_segments(
                    transcript, diarized=diarized)
                for warning in mapping_warnings:
                    warn(warning)
            if mapped:
                track_segments[track] = mapped
            if transcript.partial:
                partial = True
            result_tracks[track] = {
                "status": "partial" if transcript.partial else "transcribed",
                "segments": len(mapped),
                "duration_sec": round(float(transcript.duration_sec or 0.0), 3),
                "speakers": speakers,
                "chunks_completed": transcript.chunks_completed,
                "chunks_total": transcript.chunks_total,
            }

        merged = merge_track_segments(track_segments)
        if not merged:
            return RecordingPipelineResult(
                False,
                provider=provider,
                model=models[0] if models else "",
                partial=partial,
                message="The transcription returned no speech; the recording was kept.",
                warnings=warnings,
                tracks=result_tracks,
            )

        report("Saving transcript…")
        body = render_dual_track_markdown(merged)
        markdown = meeting_intake.render_stt_transcript_markdown(
            title=resolved_title,
            date=output_plan["date"],
            channel=meeting_intake.mode_label("meeting"),
            body=body,
            mode="meeting",
            participants=names,
            provider=provider,
            model=models[0] if models else "",
            duration_sec=_session_duration(manifest, track_segments),
            language=str(cfg.get("stt_language") or ""),
            source_type="meeting",
            source_name=f"Live recording {session_id}",
        )
        transcript_path = meeting_intake.write_transcript(
            output_plan["transcript_path"], markdown)
        message = "Transcript saved."
        summary_path: Path | None = None

        if auto_summarize and not _cancelled(cancel_event):
            report("Summarizing…")
            try:
                outcome = (summarize_fn or summarizer.summarize_file)(
                    transcript_path,
                    cfg,
                    preset_key=preset_id or DEFAULT_PRESET_ID,
                    participants=", ".join(names),
                    overwrite=True,
                    progress_cb=progress_cb,
                    log_cb=log_cb,
                    cancel_event=cancel_event,
                    visual_planner=True,
                )
            except Exception as exc:  # noqa: BLE001 - transcript is already safe
                warn("Summary failed; the transcript is intact: " + scrub(exc, cfg))
                outcome = None
            if outcome is not None:
                outcome_status = str(getattr(outcome, "status", "error"))
                candidate = getattr(outcome, "summary_path", None)
                if outcome_status == "success" and candidate:
                    summary_path = Path(candidate)
                    report("Exporting…")
                    try:
                        (export_fn or auto_export_after_summary)(
                            summary_path, cfg, log_cb=log_cb)
                    except Exception as exc:  # noqa: BLE001
                        warn("Export failed; the summary is intact: " + scrub(exc, cfg))
                    message = "Transcript and summary saved."
                elif outcome_status == "cancelled":
                    message = "Transcript saved; summary cancelled."
                else:
                    warn(f"Summary {outcome_status}: "
                         + scrub(getattr(outcome, "message", ""), cfg))
                    message = "Transcript saved; summary failed."
        if partial:
            message = (message + " Partial transcription; the recording was kept "
                       "for a re-run.").strip()
        result = RecordingPipelineResult(
            True,
            transcript_path=transcript_path,
            summary_path=summary_path,
            document_dir=Path(output_plan["document_dir"]),
            provider=provider,
            model=models[0] if models else "",
            partial=partial,
            message=message,
            warnings=warnings,
            tracks=result_tracks,
        )
        if not partial and not _cancelled(cancel_event):
            # Persist the document location on the recording so the local
            # session list can show "Transcribed" without scanning Output/.
            try:
                audio_recorder.update_session_manifest(
                    session_id,
                    {
                        "transcribed_at": datetime.now(timezone.utc).isoformat(
                            timespec="seconds"),
                        "output_dir": str(Path(output_plan["document_dir"])),
                    },
                    recordings_root,
                )
            except Exception as exc:  # noqa: BLE001 - never fail a saved transcript
                warn("Transcript saved, but the recording metadata could not be "
                     "updated: " + scrub(exc, cfg))
        if delete_recording_after and not partial and not _cancelled(cancel_event):
            try:
                result.recording_deleted = audio_recorder.delete_session(
                    session_id, recordings_root)
            except Exception as exc:  # noqa: BLE001 - never fail a saved transcript
                warn("Transcript saved, but the recording could not be removed: "
                     + scrub(exc, cfg))
        saved_result = result
        return result
    finally:
        keep = saved_result is None or saved_result.partial or _cancelled(cancel_event)
        if keep:
            warnings.append(f"Temporary audio kept at {folder}")
        elif cfg.get("stt_delete_temp_audio", True):
            try:
                audio_engine.cleanup_audio_workdir(folder)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Could not remove temporary audio: {exc}")
        elif created_workdir:
            warnings.append(f"Temporary audio kept at {folder}")


def _silent_track_warning(track: str) -> str:
    if track == TRACK_MIC:
        return ("No microphone signal was captured; the microphone track was "
                "skipped to save STT quota.")
    return ("No system audio was captured; the loopback track was skipped to "
            "save STT quota.")


def _session_duration(
    manifest: dict[str, Any],
    track_segments: dict[str, list[stt_engine.TranscriptSegment]],
) -> float:
    try:
        duration = float(manifest.get("active_duration_sec") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration > 0:
        return duration
    return max(
        (float(segment.end_sec or 0.0)
         for segments in track_segments.values() for segment in segments),
        default=0.0,
    )


__all__ = [
    "DEFAULT_PRESET_ID",
    "DIARIZING_PROVIDERS",
    "LOCAL_SPEAKER",
    "MAX_PASSTHROUGH_BYTES",
    "REMOTE_SPEAKER",
    "RecordingPipelineError",
    "RecordingPipelineResult",
    "StitchedTrack",
    "default_title",
    "load_session",
    "map_local_segments",
    "map_remote_segments",
    "merge_track_segments",
    "plan_tracks",
    "prepare_track_media",
    "render_dual_track_markdown",
    "run_recording_pipeline",
    "session_started",
    "stitch_track",
    "track_checkpoint_key",
]
