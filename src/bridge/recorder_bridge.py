"""Live WASAPI recorder controls + session helpers (M2.1)."""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import ai_providers
import audio_engine
import audio_recorder
import config_manager
import diagram_dispatcher
import exporters
import flowchart_render
import flowchart_spec
import html_exporter
import library_index
import meeting_intake
import meta_summarizer
import notion_exporter
import obsidian_exporter
import pdf_exporter
import prompt_manager
import secret_vault
import stt_engine
import summarizer
import updater
import watchlist_manager
import whisper_local
import ytdlp_engine as engine
from caption_parser import build_paragraphs, parse_caption_file
from config_manager import (
    ARCHIVE_PATH,
    PROVIDER_KINDS,
    app_root,
    atomic_write_text,
    ensure_layout,
    load_config,
    normalize_config,
    read_archive,
    resolve_output_dir,
    save_config,
)
from error_log import record_error
from exporters import (
    SUMMARY_SUBDIR,
    _fitted_path,
    discover_transcripts,
    save_flowchart_svgs,
    summary_metadata,
    write_all,
)
from meeting_recorder_pipeline import run_recording_pipeline
from orchestration import (
    JobController,
    NoCaptionFallbackError,
    auto_export_after_summary,
    created_item_ids_for_paths,
    effective_custom_prompt,
    post_download_window,
    run_post_download_ai,
    run_media_pipeline,
    scrub,
    transcribe_video_fallback,
)
from secret_safety import sanitize

from bridge.core import STAGE_LABELS, MEDIA_STAGE_PREFIXES, _token_usage_payload

class RecorderBridge:
    """RecorderBridge mixin — composed onto UiBridge (src/ui_bridge.py)."""

    def _session_dir_for(self, session_id: Any) -> Path | None:
        try:
            return audio_recorder.resolve_session_dir(
                str(session_id or ""), self._recordings_root)
        except Exception:
            return None

    def _session_summary(
        self, manifest: dict[str, Any], session_dir: Path | None = None
    ) -> dict[str, Any]:
        try:
            duration = float(manifest.get("active_duration_sec") or 0.0)
        except (TypeError, ValueError):
            duration = 0.0
        signals = {"mic": False, "system": False}
        for segment in manifest.get("segments") or []:
            if not isinstance(segment, dict):
                continue
            for track in ("mic", "system"):
                entry = segment.get(track)
                if isinstance(entry, dict) and entry.get("has_signal"):
                    signals[track] = True
        size_bytes = 0
        folder = session_dir
        if folder is None:
            folder = self._session_dir_for(manifest.get("session_id"))
        if folder is not None:
            segments = manifest.get("segments") or []
            for track, prefix in (("mic", "mic"), ("system", "sys")):
                if signals[track]:
                    continue
                # A crashed pre-rotation session has files but no manifest
                # entry yet: presence of a non-empty segment is real audio.
                if any(
                    isinstance(segment, dict) and isinstance(segment.get(track), dict)
                    for segment in segments
                ):
                    continue
                try:
                    signals[track] = any(
                        child.is_file() and child.stat().st_size > 44
                        for child in folder.glob(f"{prefix}_*.wav")
                    )
                except OSError:
                    pass
        if folder is not None:
            try:
                if folder.is_dir():
                    for child in folder.rglob("*"):
                        if child.is_file():
                            try:
                                size_bytes += child.stat().st_size
                            except OSError:
                                continue
            except OSError:
                size_bytes = 0
        devices = manifest.get("devices")
        transcribed_at = manifest.get("transcribed_at")
        output_dir = manifest.get("output_dir")
        return {
            "session_id": str(manifest.get("session_id") or ""),
            "status": str(manifest.get("status") or "unknown"),
            "mode": manifest.get("mode"),
            "started_at": manifest.get("started_at"),
            "ended_at": manifest.get("ended_at"),
            "active_duration_sec": round(duration, 3),
            "segments": len(manifest.get("segments") or []),
            "size_bytes": int(size_bytes),
            "has_mic_signal": bool(signals["mic"]),
            "has_system_signal": bool(signals["system"]),
            "transcribed_at": str(transcribed_at) if transcribed_at else None,
            "output_dir": str(output_dir) if output_dir else None,
            "devices": devices if isinstance(devices, dict) else {},
        }

    def _recoverable_summaries(self) -> list[dict[str, Any]]:
        return [
            self._session_summary(
                item, self._session_dir_for(item.get("session_id")))
            for item in self.recorder.scan_recoverable_sessions()
        ]

    def _recorder_warnings(
        self, snapshot: dict[str, Any], manifest: dict[str, Any]
    ) -> list[str]:
        warnings: list[str] = []

        def add(message: str) -> None:
            text = str(message or "").strip()
            if text and text not in warnings:
                warnings.append(text)

        if snapshot.get("mic_silent_warning"):
            add("No microphone input detected — check the selected microphone.")
        if snapshot.get("disk_warning"):
            add("Low disk space; free space before the next recording.")
        for item in manifest.get("warnings") or []:
            add(str(item))
        recovery = manifest.get("recovery")
        if isinstance(recovery, dict):
            for name in recovery.get("broken_files") or []:
                add(f"Unreadable recording segment skipped: {name}")
        return warnings

    def _recorder_status_payload(
        self, snapshot: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Clean recorder status: no manifest dump, no secret, recovery banner."""
        data = json.loads(json.dumps(
            snapshot if snapshot is not None else self.recorder.get_status()))
        manifest = data.pop("manifest", None)
        if not isinstance(manifest, dict):
            manifest = {}
        manifest_devices = manifest.get("devices")
        if not isinstance(manifest_devices, dict):
            manifest_devices = {}
        # Prefer runtime devices (present during testing, where the manifest
        # is absent/stale); fall back to manifest devices per track.
        snapshot_devices = data.get("devices")
        if not isinstance(snapshot_devices, dict):
            snapshot_devices = {}
        data["devices"] = {
            "mic": snapshot_devices.get("mic") or manifest_devices.get("mic"),
            "system": snapshot_devices.get("system") or manifest_devices.get("system"),
        }
        data["warnings"] = self._recorder_warnings(data, manifest)
        data["manifest_status"] = manifest.get("status")
        data["segments"] = len(manifest.get("segments") or [])
        data["recoverable_sessions"] = self._recoverable_summaries()
        return data

    def _on_recorder_level(self, payload: dict[str, Any]) -> None:
        """Level meters: dedicated event, throttled by the controller (~7 Hz)."""
        data = dict(payload or {})
        data.pop("monotonic", None)
        self.emit("recorder_level", data)

    def _compact_recorder_state(
        self, snapshot: dict[str, Any], manifest: dict[str, Any]
    ) -> dict[str, Any]:
        manifest_devices = manifest.get("devices")
        if not isinstance(manifest_devices, dict):
            manifest_devices = {}
        # Prefer the controller's runtime devices (the actually resolved
        # devices, present during testing/recording/paused); fall back to
        # the manifest devices (e.g. after stop) per track.
        snapshot_devices = snapshot.get("devices")
        if not isinstance(snapshot_devices, dict):
            snapshot_devices = {}
        devices = {
            "mic": snapshot_devices.get("mic") or manifest_devices.get("mic"),
            "system": snapshot_devices.get("system") or manifest_devices.get("system"),
        }
        return {
            "state": snapshot.get("state"),
            "session_id": snapshot.get("session_id"),
            "mode": snapshot.get("mode"),
            "active_duration_sec": snapshot.get("active_duration_sec", 0.0),
            "levels": snapshot.get("levels") or {"mic": None, "system": None},
            "devices": devices,
            "tracks": snapshot.get("tracks") or {},
            "mic_silent_warning": bool(snapshot.get("mic_silent_warning")),
            "disk_warning": bool(snapshot.get("disk_warning")),
            "disk_free_bytes": snapshot.get("disk_free_bytes"),
            "error": snapshot.get("error"),
            "backend_available": bool(snapshot.get("backend_available", True)),
            "worker_alive": bool(snapshot.get("worker_alive")),
            "manifest_status": manifest.get("status"),
            "segments": len(manifest.get("segments") or []),
            "warnings": self._recorder_warnings(snapshot, manifest),
        }

    def _on_recorder_state(self, payload: dict[str, Any]) -> None:
        """State/warning transitions only (plus a 1 Hz clock heartbeat)."""
        snapshot = dict(payload or {})
        manifest = snapshot.pop("manifest", None)
        if not isinstance(manifest, dict):
            manifest = {}
        previous = self._recorder_state_fingerprint
        fingerprint = (
            snapshot.get("state"),
            snapshot.get("session_id"),
            snapshot.get("mode"),
            bool(snapshot.get("mic_silent_warning")),
            bool(snapshot.get("disk_warning")),
            snapshot.get("error"),
            manifest.get("status"),
            len(manifest.get("segments") or []),
        )
        now = time.monotonic()
        heartbeat = (
            snapshot.get("state") in ("recording", "paused", "testing")
            and now - self._last_recorder_state_emit >= 1.0
        )
        if fingerprint == previous and not heartbeat:
            return
        self._recorder_state_fingerprint = fingerprint
        self._last_recorder_state_emit = now
        if snapshot.get("mic_silent_warning") and (
                previous is None or not previous[3]):
            self._log("WARN", "recorder",
                      "No microphone input detected — check the selected microphone.")
        if snapshot.get("disk_warning") and (previous is None or not previous[4]):
            self._log("WARN", "recorder", "Low disk space while recording.")
        error = snapshot.get("error")
        if error and (previous is None or previous[5] != error):
            self._log("ERROR", "recorder", error)
        self.emit("recorder_state",
                  self._compact_recorder_state(snapshot, manifest))

    @staticmethod
    def _device_index(value: Any) -> int | None:
        if value is None or str(value).strip() == "":
            return None
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid audio device index: {value!r}") from exc

    @staticmethod
    def _flag(value: Any, default: bool = False) -> bool:
        if value is None:
            return default
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)

    def list_audio_devices(self) -> dict[str, Any]:
        """Enumerate WASAPI mics + loopback twins (worker thread, cached)."""
        try:
            return self._ok(self.recorder.list_audio_devices())
        except Exception as exc:
            return self._err(exc)

    def get_recorder_status(self) -> dict[str, Any]:
        try:
            return self._ok(self._recorder_status_payload())
        except Exception as exc:
            return self._err(exc)

    def start_recording(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload if isinstance(payload, dict) else {}
        if self.job_controller.active_job == "media":
            return self._err_code(
                "A media/transcription job is running; wait for it to finish "
                "before starting a recording.", "BUSY")
        try:
            self.recorder.start_recording(
                mode=str(data.get("mode") or "dual"),
                mic_device_index=self._device_index(data.get("mic_device_index")),
                loopback_device_index=self._device_index(
                    data.get("loopback_device_index")),
            )
            self._log("OK", "recorder", "Recording started")
            return self._ok(self._recorder_status_payload())
        except Exception as exc:
            self._log("ERROR", "recorder", self._scrub(exc))
            return self._err(exc)

    def pause_recording(self) -> dict[str, Any]:
        try:
            self.recorder.pause_recording()
            self._log("OK", "recorder", "Recording paused")
            return self._ok(self._recorder_status_payload())
        except Exception as exc:
            return self._err(exc)

    def resume_recording(self) -> dict[str, Any]:
        try:
            self.recorder.resume_recording()
            self._log("OK", "recorder", "Recording resumed")
            return self._ok(self._recorder_status_payload())
        except Exception as exc:
            self._log("ERROR", "recorder", self._scrub(exc))
            return self._err(exc)

    def stop_recording(self) -> dict[str, Any]:
        """Finalize the files only — transcription is always an explicit action."""
        try:
            manifest = self.recorder.stop_recording()
            duration = float(manifest.get("active_duration_sec") or 0.0)
            self._log(
                "OK", "recorder",
                f"Recording stopped ({duration:.1f}s); transcription was not "
                "started automatically.")
            return self._ok(self._recorder_status_payload())
        except Exception as exc:
            self._log("ERROR", "recorder", self._scrub(exc))
            return self._err(exc)

    def start_audio_test(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload if isinstance(payload, dict) else {}
        try:
            duration = float(data.get("duration_sec") or 10.0)
        except (TypeError, ValueError):
            duration = 10.0
        try:
            self.recorder.start_audio_test(
                max(1.0, min(30.0, duration)),
                mode=str(data.get("mode") or "dual"),
                mic_device_index=self._device_index(data.get("mic_device_index")),
                loopback_device_index=self._device_index(
                    data.get("loopback_device_index")),
            )
            return self._ok(self._recorder_status_payload())
        except Exception as exc:
            return self._err(exc)

    def stop_audio_test(self) -> dict[str, Any]:
        try:
            self.recorder.stop_audio_test()
            return self._ok(self._recorder_status_payload())
        except Exception as exc:
            return self._err(exc)

    def list_recording_sessions(self) -> dict[str, Any]:
        try:
            sessions = [
                self._session_summary(
                    item, self._session_dir_for(item.get("session_id")))
                for item in self.recorder.list_sessions()
            ]
            return self._ok({"sessions": sessions})
        except Exception as exc:
            return self._err(exc)

    def _recorder_active_session_id(self) -> str | None:
        status = self.recorder.get_status()
        if status.get("state") in ("recording", "paused"):
            return str(status.get("session_id") or "") or None
        return None

    def recover_recording_session(self, session_id: str) -> dict[str, Any]:
        session_id = str(session_id or "").strip()
        if session_id and session_id == self._recorder_active_session_id():
            return self._err_code("Stop the active recording before recovering it.", "BUSY")
        if session_id and session_id == self._recorder_transcribing_session:
            return self._err_code(
                "This recording is being transcribed; wait for the job to "
                "finish before recovering it.", "BUSY")
        try:
            manifest = self.recorder.recover_session(session_id)
            if manifest is None:
                return self._err_code(f"Recording session not found: {session_id}", "NOT_FOUND")
            self._log("OK", "recorder",
                      f"Recovered recording session {session_id}")
            return self._ok({
                "session": self._session_summary(
                    manifest, self._session_dir_for(session_id)),
                "recoverable_sessions": self._recoverable_summaries(),
            })
        except Exception as exc:
            self._log("ERROR", "recorder", self._scrub(exc))
            return self._err(exc)

    def delete_recording_session(self, session_id: str) -> dict[str, Any]:
        session_id = str(session_id or "").strip()
        if session_id and session_id == self._recorder_active_session_id():
            return self._err_code("Stop the active recording before deleting it.", "BUSY")
        if session_id and session_id == self._recorder_transcribing_session:
            return self._err_code(
                "This recording is being transcribed; wait for the job to "
                "finish before deleting it.", "BUSY")
        try:
            if not self.recorder.delete_session(session_id):
                return self._err_code(f"Recording session not found: {session_id}", "NOT_FOUND")
            self._log("OK", "recorder",
                      f"Deleted recording session {session_id}")
            return self._ok({"deleted": True, "session_id": session_id})
        except Exception as exc:
            self._log("ERROR", "recorder", self._scrub(exc))
            return self._err(exc)

    def transcribe_recording_session(
        self, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Explicitly transcribe one finished recording under the media job lock."""
        if not isinstance(payload, dict):
            return self._err_code("Recording transcription payload must be an object", "INVALID_INPUT")
        session_id = str(payload.get("session_id") or "").strip()
        if not session_id:
            return self._err_code("session_id is required", "INVALID_INPUT")
        status = self.recorder.get_status()
        if (
            status.get("session_id") == session_id
            and status.get("state") in ("recording", "paused", "testing")
        ):
            return self._err_code(
                "Stop the recording before transcribing it; the session is "
                f"still {status.get('state')}.", "BUSY")
        if not self.job_controller.try_acquire("media"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            title = str(payload.get("title") or "").strip()
            participants = payload.get("participants")
            preset_id = str(payload.get("preset_id") or "").strip() or "meeting_mom"
            auto_summarize = self._flag(payload.get("auto_summarize"), True)
            delete_after = self._flag(payload.get("delete_recording_after"), False)
            local_speaker = str(payload.get("local_speaker") or "You").strip() or "You"
            config = dict(self.config)
            self._cancel_event.clear()
            self._pause_event.clear()
            self._recorder_transcribing_session = session_id
            self._stage(
                "recorder", "transcribing", total=1, active_index=1,
                current_title=title or "Live recording", progress=0.0)
            self._spawn(lambda: self._run_recording_transcription(
                session_id=session_id,
                title=title,
                participants=participants,
                preset_id=preset_id,
                auto_summarize=auto_summarize,
                delete_after=delete_after,
                local_speaker=local_speaker,
                config=config,
            ))
            return self._ok({
                "started": True,
                "session_id": session_id,
                "title": title,
                "preset_id": preset_id,
                "auto_summarize": auto_summarize,
                "delete_recording_after": delete_after,
            })
        except Exception as exc:
            self._recorder_transcribing_session = None
            self.job_controller.release("media")
            return self._err(exc)

    def _run_recording_transcription(
        self,
        *,
        session_id: str,
        title: str,
        participants: Any,
        preset_id: str,
        auto_summarize: bool,
        delete_after: bool,
        local_speaker: str,
        config: dict[str, Any],
    ) -> None:
        counts = {"success": 0, "skipped": 0, "failed": 0, "cancelled": 0}
        label = title or "Live recording"

        def on_progress(message: str) -> None:
            text = str(message or "")
            stage = next(
                (name for prefix, name in MEDIA_STAGE_PREFIXES
                 if text.startswith(prefix)),
                "",
            )
            if stage:
                self._stage("recorder", stage, total=1, active_index=1,
                            current_title=label, progress=0.4, counts=counts)
            level = "STT" if stage == "transcribing" else (
                "AI" if stage in ("summarizing", "exporting_pdf") else "INFO")
            self._log(level, "recorder", text)

        try:
            outcome = run_recording_pipeline(
                session_id,
                config,
                recordings_root=self._recordings_root,
                title=title,
                participants=participants,
                local_speaker=local_speaker,
                preset_id=preset_id,
                auto_summarize=auto_summarize,
                delete_recording_after=delete_after,
                progress_cb=on_progress,
                log_cb=lambda msg: self._log(
                    "WARN" if str(msg).startswith("[WARN]") else "INFO",
                    "recorder", msg),
                cancel_event=self._cancel_event,
            )
            for warning in outcome.warnings:
                self._log("WARN", "recorder", warning)
            if outcome.ok and outcome.transcript_path:
                counts["success"] = 1
                self._log("OK", "recorder",
                          f"Saved: {Path(outcome.transcript_path).name}")
                if outcome.summary_path:
                    self._log("OK", "recorder",
                              f"Summary: {Path(outcome.summary_path).name}")
            elif outcome.cancelled or self._cancel_event.is_set():
                counts["cancelled"] = 1
            else:
                counts["failed"] = 1
                self._log("WARN", "recorder",
                          outcome.message or "Recording transcription failed")
            final = "cancelled" if (
                outcome.cancelled or self._cancel_event.is_set()) else (
                "done" if outcome.ok else "error")
            extra: dict[str, str] = {}
            if final == "done" and outcome.document_dir:
                extra["result_dir"] = str(Path(outcome.document_dir).resolve())
                if outcome.transcript_path:
                    extra["result_path"] = str(
                        Path(outcome.transcript_path).resolve())
            self._stage("recorder", final, status=final, total=1,
                        active_index=1, current_title=label,
                        progress=1.0 if final == "done" else 0.0,
                        counts=counts, **extra)
        except Exception as exc:
            counts["failed"] = 1
            self._log("ERROR", "recorder", self._scrub(exc))
            self._stage("recorder", "error", status="error", total=1,
                        active_index=1, current_title=label, counts=counts)
        finally:
            if self._recorder_transcribing_session == session_id:
                self._recorder_transcribing_session = None
            self.job_controller.release("media")
            self.emit("library_updated", {"reason": "recorder"})

    def shutdown_recorder(self) -> dict[str, Any]:
        """Graceful finalize + worker exit; wired to the window closing event."""
        self._closing = True
        try:
            stopped = self.recorder.shutdown(timeout_sec=5.0)
        except Exception as exc:
            return self._err(exc)
        try:
            status = self._recorder_status_payload()
        except Exception:
            status = {}
        return self._ok({"stopped": bool(stopped), "status": status})
