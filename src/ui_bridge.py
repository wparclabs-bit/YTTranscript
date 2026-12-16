"""Headless PyWebView bridge for the v1.3 React shell.

Every public method returns a JSON-serializable envelope:
``{"ok": True, "data": ...}`` or ``{"ok": False, "error": "..."}``.
The bridge delegates to the existing v1.1 backend modules, preserves the single
job lock, and scrubs credentials before any event reaches JavaScript.
"""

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

STAGE_LABELS = {
    "resolving": "Resolving queue",
    "downloading": "Downloading captions",
    "extracting_audio": "Extracting audio",
    "transcribing": "Transcribing audio",
    "saving_transcript": "Saving transcript",
    "parsing": "Building transcript",
    "summarizing": "Summarizing",
    "exporting_pdf": "Exporting PDF",
    "exporting_html": "Exporting HTML",
    "exporting_bundle": "Exporting bundle",
    "exporting_obsidian": "Exporting to Obsidian",
    "exporting_notion": "Exporting to Notion",
    "syncing_watchlist": "Checking watched sources",
    "installing_ffmpeg": "Installing audio engine",
    "installing_whisper": "Installing local whisper engine",
    "downloading_whisper_model": "Downloading whisper model",
    "cooldown": "Anti-429 cooldown",
    "preparing": "Preparing meta-summary",
    "analyzing_source": "Analyzing source",
    "synthesizing": "Synthesizing meta-summary",
    "finalizing": "Finalizing meta-summary",
    "done": "Done",
    "cancelled": "Cancelled",
    "error": "Error",
}

SVG_ROOT_SIZE_RE = re.compile(r'<svg\b[^>]*\bwidth="([0-9.]+)"[^>]*\bheight="([0-9.]+)"')

# Media pipeline progress text -> Live Pipeline stepper stage.
MEDIA_STAGE_PREFIXES = (
    ("Extracting", "extracting_audio"),
    ("Transcribing", "transcribing"),
    ("Saving", "saving_transcript"),
    ("Summarizing", "summarizing"),
    ("Exporting", "exporting_pdf"),
)


def _token_usage_payload(usages: Any) -> dict[str, Any] | None:
    """Aggregate ``TokenUsage`` objects or frontmatter dicts into one payload.

    ``None`` when nothing reported real usage, so the bridge never ships a
    fabricated zero row to the UI.
    """
    accumulator = ai_providers.UsageAccumulator()
    for usage in usages or ():
        if isinstance(usage, dict):
            accumulator.merge(ai_providers.TokenUsage(
                provider=str(usage.get("provider") or ""),
                model=str(usage.get("model") or ""),
                input_tokens=int(usage.get("input_tokens") or 0),
                output_tokens=int(usage.get("output_tokens") or 0),
                total_tokens=int(usage.get("total_tokens") or 0),
                calls=int(usage.get("calls") or 0),
                partial=bool(usage.get("partial")),
            ))
        elif usage is not None:
            accumulator.merge(usage)
    snapshot = accumulator.snapshot()
    return snapshot.to_dict() if snapshot is not None else None


# User Guide editions shipped in UserGuide/ (next to the exe) or dist/guide/.
USER_GUIDE_LANGUAGES = {
    "en": "YTTranscript-User-Guide-EN.html",
    "id": "YTTranscript-User-Guide-ID.html",
}


def normalize_user_guide_lang(lang: Any) -> str:
    """Map any language value to a shipped guide edition (``en`` | ``id``)."""
    return "id" if str(lang or "").strip().lower() == "id" else "en"


def resolve_user_guide_path(lang: Any = None) -> Path | None:
    """Resolve a shipped User Guide HTML inside app_root(), symlink-safe.

    Both roots are contained: the resolved candidate must stay under the
    resolved root, be a non-empty ``.html`` regular file.
    """
    filename = USER_GUIDE_LANGUAGES[normalize_user_guide_lang(lang)]
    for root in (app_root() / "UserGuide", app_root() / "dist" / "guide"):
        try:
            root_resolved = root.resolve()
            candidate = (root_resolved / filename).resolve(strict=False)
        except OSError:
            continue
        if not candidate.is_relative_to(root_resolved):
            continue
        if candidate.suffix.lower() != ".html":
            continue
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        except OSError:
            continue
    return None


class UiBridge:
    """JS-facing API object passed to ``webview.create_window(js_api=...)``."""

    VERSION = "1.14.0"

    def __init__(
        self,
        *,
        config: dict[str, Any] | None = None,
        emit: Callable[[str, dict[str, Any]], None] | None = None,
        window: Any = None,
        dialog_handler: Callable[[str], Any] | None = None,
        job_controller: JobController | None = None,
        thread_factory: Callable[..., Any] | None = None,
        probe_sink: Callable[[dict[str, Any]], None] | None = None,
        recorder_factory: Callable[..., Any] | None = None,
        recordings_root: Path | str | None = None,
    ) -> None:
        # Normalize (schema v2): a legacy raw ai_api_key in a passed config is
        # captured as an in-memory transient secret for scrubbing/provider
        # resolution only — it is stripped from self.config and never
        # returned to the frontend.
        self._transient_secrets: set[str] = set()
        if config is not None:
            legacy_key = str(dict(config).get("ai_api_key") or "").strip()
            if legacy_key:
                self._transient_secrets.add(legacy_key)
            notion_key = str(
                dict(config).get("notion_token") or dict(config).get("notion_api_key") or ""
            ).strip()
            if notion_key:
                self._transient_secrets.add(notion_key)
            for key, value in dict(config).items():
                if key == "stt_api_key" or (
                    str(key).startswith("stt_") and str(key).endswith("_api_key")
                ):
                    text = str(value or "").strip()
                    if text:
                        self._transient_secrets.add(text)
            self.config: dict[str, Any] = normalize_config(dict(config))[0]
        else:
            self.config = load_config()[0]
        self._secret_cache: list[str] = []
        self._refresh_secret_cache()
        self._window = window
        self.job_controller = job_controller or JobController()
        self._emit_sink = emit
        self._dialog_handler = dialog_handler
        self._thread_factory = thread_factory or threading.Thread
        self._probe_sink = probe_sink
        self._probe_payload: dict[str, Any] = {}
        self._cancel_event = threading.Event()
        self._ai_cancel_event = threading.Event()
        self._pause_event = threading.Event()
        self._closed = False
        self._closing = False
        self._threads: list[Any] = []
        self._allowed_read_roots: set[Path] = set()
        self.events: list[dict[str, Any]] = []

        # Live recorder (Phase C, ADR 0013 §7): a RecorderController that is
        # completely independent of JobController — cancel_active_job() must
        # never stop a meeting in progress. No worker thread or audio stream is
        # opened until the user presses Record / Test.
        self._recordings_root = (
            Path(recordings_root) if recordings_root is not None
            else audio_recorder.DEFAULT_RECORDINGS_ROOT
        )
        self._recorder_state_fingerprint: tuple[Any, ...] | None = None
        self._last_recorder_state_emit = 0.0
        self._recorder_transcribing_session: str | None = None
        if recorder_factory is None:
            def default_recorder_factory(**kwargs: Any) -> Any:
                return audio_recorder.RecorderController(
                    recordings_root=self._recordings_root, **kwargs)
            recorder_factory = default_recorder_factory
        self.recorder = recorder_factory(
            on_level=self._on_recorder_level,
            on_state=self._on_recorder_state,
        )

    # -- envelopes / events --------------------------------------------------
    def _refresh_secret_cache(self) -> None:
        # M1.2: never decrypt the whole vault for scrubbing. The cache now
        # mirrors only the tracked in-flight registry (keys resolved for
        # the active operation); see secret_vault.track_secret.
        try:
            self._secret_cache = list(secret_vault.list_tracked_secrets())
        except Exception:
            self._secret_cache = []

    def _scrub_secrets(self, extra: Any = None) -> list[str]:
        secrets: list[str] = []
        candidates: list[Any] = [
            *sorted(getattr(self, "_transient_secrets", set())),
            *secret_vault.list_tracked_secrets(),
        ]
        if extra:
            candidates.append(extra)
        for candidate in candidates:
            text = str(candidate or "").strip()
            if text and text not in secrets:
                secrets.append(text)
        return secrets

    def _scrub(self, value: Any, extra_secret: Any = None) -> str:
        return sanitize(value, "", extra_secrets=self._scrub_secrets(extra_secret))

    # -- write-only AI profile helpers (ADR 0009) ----------------------------
    def _safe_profile(self, profile: dict[str, Any]) -> dict[str, Any]:
        safe = {k: v for k, v in dict(profile or {}).items()
                if k not in ("ai_api_key", "api_key", "transient_api_key")}
        profile_id = str(safe.get("id") or "")
        try:
            status, hint = secret_vault.get_status_and_hint(profile_id)
        except Exception:
            status, hint = "missing", ""
        if status == "locked_other_pc":
            hint = ""  # write-only contract: no hint for locked entries
        safe["api_key_status"] = status
        safe["api_key_hint"] = hint if status == "configured" else ""
        return safe

    def _notion_token_fields(self) -> tuple[str, str]:
        """Write-only Notion token status/hint (never the token itself)."""
        try:
            status, hint = secret_vault.get_status_and_hint(notion_exporter.NOTION_VAULT_KEY)
        except Exception:
            return "missing", ""
        if status == "locked_other_pc":
            return status, ""  # write-only contract: no hint for locked entries
        return status, hint if status == "configured" else ""

    def _safe_config(self, config: dict[str, Any] | None = None) -> dict[str, Any]:
        safe = normalize_config(dict(config or self.config))[0]
        safe.pop("ai_api_key", None)
        safe.pop("notion_token", None)
        safe.pop("notion_api_key", None)
        for key in list(safe):
            if key == "stt_api_key" or (
                str(key).startswith("stt_") and str(key).endswith("_api_key")
            ):
                safe.pop(key, None)
        safe["ai_profiles"] = [self._safe_profile(p) for p in safe.get("ai_profiles") or []]
        try:
            safe["vault_status"] = secret_vault.vault_health()
            safe["vault_warning"] = secret_vault.last_load_warning()
        except Exception:
            safe["vault_status"] = "ok"
            safe["vault_warning"] = ""
        status, hint = self._notion_token_fields()
        safe["notion_token_status"] = status
        safe["notion_token_hint"] = hint
        return safe

    def _persist_config(self) -> dict[str, Any]:
        saved = save_config(dict(self.config))
        self.config = dict(saved)
        self._refresh_secret_cache()
        return saved

    def _current_selection(self, config: dict[str, Any] | None = None) -> tuple[str, str]:
        cfg = config or self.config
        return (
            str(cfg.get("ai_active_profile_id") or ""),
            str(cfg.get("ai_active_model") or ""),
        )

    def _record_recent_model(self, profile_id: Any, model: Any) -> None:
        pid = str(profile_id or "").strip()
        mdl = str(model or "").strip()
        if not pid or not mdl:
            return
        config_manager.record_recent_model(self.config, pid, mdl)
        try:
            self._persist_config()
        except Exception:
            pass

    @staticmethod
    def _ok(data: Any = None) -> dict[str, Any]:
        return {"ok": True, "data": data}

    def _err(self, error: Any) -> dict[str, Any]:
        return {"ok": False, "error": self._scrub(error)}

    def _err_code(self, message: Any, code: str) -> dict[str, Any]:
        """Error envelope with a stable machine code; message stays English."""
        return {"ok": False, "error": self._scrub(message), "error_code": str(code)}

    def _library_err(self, exc: Any) -> dict[str, Any]:
        """Classify library file failures (Wave 2A DocumentStudio paths)."""
        if isinstance(exc, FileNotFoundError):
            return self._err_code(exc, "NOT_FOUND")
        if isinstance(exc, PermissionError):
            return self._err_code(exc, "PATH_DENIED")
        if isinstance(exc, ValueError):
            return self._err_code(exc, "INVALID_INPUT")
        return self._err(exc)

    def _classified_err(self, exc: Any) -> dict[str, Any]:
        """Classify network-facing provider failures into stable error codes."""
        text = str(exc or "").lower()
        if isinstance(exc, secret_vault.VaultCorruptError) or "vault (secrets.dat) is corrupt" in text:
            return self._err_code(exc, "VAULT_CORRUPT")
        if "locked" in text:
            return self._err_code(exc, "VAULT_LOCKED")
        if any(
            marker in text
            for marker in ("connect", "timeout", "timed out", "network", "dns", "429", "http")
        ):
            return self._err_code(exc, "NETWORK_ERROR")
        if any(marker in text for marker in ("api key", "apikey", "not configured", "missing")):
            return self._err_code(exc, "PROVIDER_NOT_CONFIGURED")
        return self._err(exc)

    def _settings_err(self, exc: Any) -> dict[str, Any]:
        """Classify Settings write/vault failures (v1.12.0 Wave 2B).

        Config persistence failures are ``WRITE_FAILED`` (same rule as
        ``set_ui_language``); ``Unknown ...`` lookups are ``NOT_FOUND`` and
        value/type validation failures are ``INVALID_INPUT``. Everything
        else falls through the provider classifier (``VAULT_LOCKED`` /
        ``NETWORK_ERROR`` / ``PROVIDER_NOT_CONFIGURED``). English messages
        are preserved verbatim by ``_err_code``.
        """
        if isinstance(exc, secret_vault.VaultCorruptError):
            return self._err_code(exc, "VAULT_CORRUPT")
        if isinstance(exc, secret_vault.VaultError):
            return self._err_code(exc, "VAULT_WRITE_FAILED")
        if isinstance(exc, (PermissionError, OSError)):
            return self._err_code(exc, "WRITE_FAILED")
        if str(exc or "").lower().startswith("unknown "):
            return self._err_code(exc, "NOT_FOUND")
        if isinstance(exc, (ValueError, TypeError)):
            return self._err_code(exc, "INVALID_INPUT")
        return self._classified_err(exc)

    def _sanitize_payload(self, value: Any) -> Any:
        if isinstance(value, str):
            return self._scrub(value)
        if isinstance(value, dict):
            return {key: self._sanitize_payload(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._sanitize_payload(item) for item in value]
        return value

    def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        """Push one sanitized event to the frontend or the injected sink."""
        safe = self._sanitize_payload(dict(payload or {}))
        event = {"type": event_type, "payload": safe}
        self.events.append(event)
        # While the window is closing the UI thread may be blocked waiting for
        # the recorder finalize; never call back into JS from this thread then.
        if self._closed or self._closing:
            return
        if self._emit_sink is not None:
            try:
                self._emit_sink(event_type, safe)
            except Exception:
                pass
            return
        if self._window is not None:
            try:
                self._window.evaluate_js(
                    "window.__ytEvent && window.__ytEvent(" + json.dumps(event) + ")"
                )
            except Exception:
                pass

    def _log(self, level: str, scope: str, message: Any) -> None:
        self.emit("log", {
            "level": str(level).upper(),
            "scope": scope,
            "message": str(message),
            "ts": time.time(),
        })

    def _stage(
        self,
        job: str,
        stage: str,
        *,
        status: str = "running",
        total: int = 0,
        active_index: int = 0,
        current_title: str = "",
        progress: float = 0.0,
        counts: dict[str, int] | None = None,
        result_dir: str | None = None,
        result_path: str | None = None,
        result_item_id: str | None = None,
        created_item_ids: list[str] | None = None,
        error_code: str | None = None,
        error: str | None = None,
        token_usage: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "job": job,
            "status": status,
            "active_index": active_index,
            "total": total,
            "current_title": current_title,
            "stage": stage,
            "stage_label": STAGE_LABELS.get(stage, stage),
            "progress": max(0.0, min(1.0, progress)),
            "paused": self._pause_event.is_set(),
            "counts": counts or {},
        }
        if result_dir:
            payload["result_dir"] = result_dir
        if result_path:
            payload["result_path"] = result_path
        if result_item_id:
            payload["result_item_id"] = result_item_id
        if created_item_ids is not None:
            payload["created_item_ids"] = [str(item) for item in created_item_ids]
        if error_code:
            payload["error_code"] = error_code
        if error:
            payload["error"] = self._scrub(error)
        if token_usage:
            payload["token_usage"] = dict(token_usage)
        self.emit("job_state", payload)

    def _result_location(self, produced: Any) -> dict[str, str]:
        """Resolve ``result_dir``/``result_path`` from the files a job wrote."""
        files: list[Path] = []
        for item in produced or ():
            if not item:
                continue
            try:
                files.append(Path(item).resolve())
            except (OSError, ValueError):
                continue
        directories: list[Path] = []
        for path in files:
            directory = path if path.is_dir() else path.parent
            if directory not in directories:
                directories.append(directory)
        if not directories:
            return {}
        if len(directories) == 1:
            result_dir = directories[0]
        else:
            try:
                result_dir = Path(os.path.commonpath([str(item) for item in directories]))
            except (OSError, ValueError):
                result_dir = resolve_output_dir(self.config).resolve()
        payload = {"result_dir": str(result_dir)}
        files_only = [path for path in files if path.is_file()]
        if len(files_only) == 1 and files_only[0].parent == result_dir:
            payload["result_path"] = str(files_only[0])
        return payload

    def _spawn(self, target: Callable[[], None]) -> None:
        thread = self._thread_factory(target=target, daemon=True)
        thread.start()
        self._threads.append(thread)

    # -- live recorder events / payloads (Phase C, ADR 0013) -----------------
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

    def report_probe(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Receive the React smoke probe and hand it to the launcher (if any)."""
        data = dict(payload or {})
        self._probe_payload = data
        if self._probe_sink is not None:
            try:
                self._probe_sink(data)
            except Exception:
                pass
        return self._ok({"received": True})

    # -- bootstrap & config --------------------------------------------------
    @staticmethod
    def _platform_capabilities() -> dict[str, Any]:
        """M1.4 Python mirror of PlatformCapabilities (ADR 0014 §2).

        Desktop Python host: windows/macos report every desktop flag;
        share-intent stays False until a mobile runtime exists (M3/M4).
        """
        if sys.platform == "win32":
            platform = "windows"
        elif sys.platform == "darwin":
            platform = "macos"
        else:
            platform = "web"
        return {
            "platform": platform,
            "can_download_media": True,
            "can_transcribe_local_whisper": True,
            # WASAPI loopback exists on Windows only (ADR 0013; M4 macOS
            # has no system-audio capture in this contract).
            "can_record_system_audio": platform == "windows",
            "can_export_pdf": True,
            "can_export_html": True,
            "can_open_output_folder": True,
            "supports_watchlist": True,
            "supports_share_intent": False,
        }

    def get_platform_capabilities(self) -> dict[str, Any]:
        """M1.4: lightweight capabilities probe (standard envelope)."""
        return self._ok(self._platform_capabilities())

    def get_bootstrap(self) -> dict[str, Any]:
        try:
            version = updater.local_version()
        except Exception as exc:
            version = f"unavailable ({self._scrub(exc)})"
        try:
            watchlist_items = watchlist_manager.load_watchlist()["items"]
        except Exception:
            watchlist_items = []
        try:
            ffmpeg_status = audio_engine.get_ffmpeg_status().to_dict()
        except Exception:
            ffmpeg_status = {
                "available": False, "source": "missing", "path": "",
                "version": "", "can_install": True,
            }
        try:
            stt_key_statuses = stt_engine.stt_key_statuses(self.config)
        except Exception:
            stt_key_statuses = {
                provider: {"status": "missing", "hint": "", "reused_from_ai": False}
                for provider in config_manager.STT_PROVIDERS
            }
        try:
            stt_readiness = stt_engine.stt_readiness(self.config)
        except Exception:
            stt_readiness = {
                provider: {
                    "ready": False, "configured": False,
                    "reused_from_ai": False, "locked": False,
                }
                for provider in config_manager.STT_PROVIDERS
            }
        try:
            recorder_status = self._recorder_status_payload()
        except Exception as exc:
            recorder_status = {
                "state": "unknown",
                "session_id": None,
                "mode": None,
                "active_duration_sec": 0.0,
                "levels": {"mic": None, "system": None},
                "devices": {"mic": None, "system": None},
                "tracks": {},
                "mic_silent_warning": False,
                "disk_warning": False,
                "disk_free_bytes": None,
                "error": self._scrub(exc),
                "backend_available": False,
                "worker_alive": False,
                "warnings": [],
                "manifest_status": None,
                "segments": 0,
                "recoverable_sessions": [],
            }
        try:
            vault_status = secret_vault.vault_health()
        except Exception:
            vault_status = "ok"
        return self._ok({
            "version": self.VERSION,
            "platform_capabilities": self._platform_capabilities(),
            "vault_status": vault_status,
            "vault_warning": secret_vault.last_load_warning(),
            "ytdlp_version": version,
            "ffmpeg_status": ffmpeg_status,
            "stt_key_statuses": stt_key_statuses,
            "stt_readiness": stt_readiness,
            "config": self._safe_config(),
            "presets": prompt_manager.load_presets(),
            "archive_count": len(read_archive()),
            "active_job": self.job_controller.active_job,
            "output_dir": str(resolve_output_dir(self.config)),
            "watchlist": watchlist_items,
            "watchlist_new_count": watchlist_manager.unseen_new_count(watchlist_items),
            "recorder_status": recorder_status,
            "recoverable_sessions": recorder_status.get("recoverable_sessions", []),
        })

    def get_bootstrap_status(self) -> dict[str, Any]:
        """C3 entry point: the exact same envelope as :meth:`get_bootstrap`."""
        return self.get_bootstrap()

    def save_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            return self._err_code("Settings patch must be an object", "INVALID_INPUT")
        try:
            patch = dict(patch)
            # Write-only contract: a stray legacy key in a patch is migrated
            # to the vault for the active profile and never echoed back.
            legacy_key = str(patch.pop("ai_api_key", "") or "")
            # Notion tokens are never part of settings: a stray field is
            # dropped (scrubbed as transient) and never persisted or echoed.
            stray_notion = str(
                patch.pop("notion_token", "") or patch.pop("notion_api_key", "") or ""
            )
            if stray_notion.strip():
                self._transient_secrets.add(stray_notion)
            for key in list(patch):
                if key == "stt_api_key" or (
                    str(key).startswith("stt_") and str(key).endswith("_api_key")
                ):
                    stray_stt = str(patch.pop(key) or "")
                    if stray_stt.strip():
                        self._transient_secrets.add(stray_stt)
            merged = dict(self.config)
            merged.update(patch)
            merged.pop("ai_api_key", None)
            merged.pop("notion_token", None)
            merged.pop("notion_api_key", None)
            # M1.2: migrate the legacy key into the vault BEFORE persisting
            # config, and let failures propagate as an explicit error —
            # never swallow a vault failure behind ``ok: true``.
            if legacy_key.strip():
                self._transient_secrets.add(legacy_key)
                active_id = str(
                    normalize_config(merged)[0].get("ai_active_profile_id") or ""
                )
                secret_vault.set_secret(active_id, legacy_key)
            saved = save_config(merged)
            self.config = dict(saved)
            if legacy_key.strip():
                self._refresh_secret_cache()
            return self._ok({"config": self._safe_config(saved)})
        except Exception as exc:
            return self._settings_err(exc)

    def set_ui_language(self, lang: Any = None, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Persist only ``ui_language`` (``"en"`` | ``"id"``) for the UI shell.

        Strict validation: anything else is rejected with ``INVALID_INPUT``
        and nothing is written. On success the normalized config is saved
        atomically through ``save_config`` (the vault is never touched: this
        key is non-secret interface state, not content/output language).
        """
        candidate: Any = lang
        if candidate is None and args:
            candidate = args[0]
        if candidate is None:
            candidate = kwargs.get("lang") or kwargs.get("language") or kwargs.get("ui_language")
        if isinstance(candidate, dict):
            candidate = candidate.get("ui_language") or candidate.get("lang") or candidate.get("language")
        if not isinstance(candidate, str) or candidate.strip().lower() not in config_manager.UI_LANGUAGES:
            return self._err_code("UI language must be 'en' or 'id'", "INVALID_INPUT")
        normalized = candidate.strip().lower()
        previous = config_manager.normalize_ui_language(self.config.get("ui_language"))
        self.config["ui_language"] = normalized
        try:
            self._persist_config()
        except (PermissionError, OSError) as exc:
            self.config["ui_language"] = previous
            return self._err_code(exc, "WRITE_FAILED")
        except Exception as exc:
            self.config["ui_language"] = previous
            return self._err(exc)
        return {"ok": True, "ui_language": normalized}

    # -- Provider Profiles / Saved & Recent Models (ADR 0009) -----------------
    @staticmethod
    def _payload_from(args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if args and isinstance(args[0], dict):
            payload.update(args[0])
        elif len(args) >= 2 and isinstance(args[1], dict):
            payload.update(args[1])
            payload.setdefault("id", args[0])
        elif args and isinstance(args[0], str):
            payload["id"] = args[0]
        if kwargs:
            payload.update(kwargs)
        return payload

    def _find_profile(self, profile_id: Any) -> dict[str, Any] | None:
        wanted = str(profile_id or "").strip()
        for profile in self.config.get("ai_profiles") or []:
            if isinstance(profile, dict) and profile.get("id") == wanted:
                return profile
        return None

    def upsert_ai_profile(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            payload = self._payload_from(args, kwargs)
            transient = str(
                payload.pop("transient_api_key", "") or payload.pop("api_key", "") or ""
            )
            kind = str(payload.get("kind") or "openai_compatible").strip()
            if kind not in PROVIDER_KINDS:
                kind = "openai_compatible"
            template = next(
                (t for t in config_manager.PROVIDER_TEMPLATES if t["kind"] == kind),
                config_manager.PROVIDER_TEMPLATES[0],
            )
            profiles = [dict(p) for p in (self.config.get("ai_profiles") or []) if isinstance(p, dict)]
            profile_id = str(payload.get("id") or payload.get("profile_id") or "").strip()
            existing = next((p for p in profiles if p.get("id") == profile_id), None) if profile_id else None
            if existing is not None:
                for key in ("label", "kind", "base_url", "default_model", "requires_key"):
                    if key in payload:
                        existing[key] = payload[key]
                existing["kind"] = kind if "kind" in payload else existing.get("kind", kind)
                profile = existing
            else:
                if not profile_id:
                    profile_id = config_manager.unique_profile_id(
                        payload.get("label") or template["label"], profiles
                    )
                profile = {
                    "id": profile_id,
                    "label": str(payload.get("label") or template["label"]).strip() or template["label"],
                    "kind": kind,
                    "base_url": str(payload.get("base_url") or template["base_url"]).strip() or template["base_url"],
                    "default_model": str(payload.get("default_model") or template["default_model"]).strip()
                                     or template["default_model"],
                    "requires_key": payload.get("requires_key", template["requires_key"]),
                }
                profiles.append(profile)
            previous_profiles = [
                dict(p) for p in (self.config.get("ai_profiles") or []) if isinstance(p, dict)
            ]
            previous_active = self.config.get("ai_active_profile_id")
            self.config["ai_profiles"] = profiles
            if self._find_profile(self.config.get("ai_active_profile_id")) is None:
                self.config["ai_active_profile_id"] = profile_id
            try:
                # M1.2: vault key first, config second; any failure rolls
                # the in-memory profile state back so no half-saved
                # profile is ever visible or persisted.
                if transient.strip():
                    self._transient_secrets.add(transient)
                    secret_vault.set_secret(profile_id, transient)
                saved = self._persist_config()
            except Exception:
                self.config["ai_profiles"] = previous_profiles
                self.config["ai_active_profile_id"] = previous_active
                raise
            if transient.strip():
                self._refresh_secret_cache()
            safe_profiles = [self._safe_profile(p) for p in saved.get("ai_profiles") or []]
            safe_profile = next((p for p in safe_profiles if p.get("id") == profile_id), {})
            return self._ok({
                "profile": safe_profile,
                "profiles": safe_profiles,
                "config": self._safe_config(saved),
            })
        except Exception as exc:
            return self._settings_err(exc)

    def delete_ai_profile(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            payload = self._payload_from(args, kwargs)
            profile_id = str(payload.get("profile_id") or payload.get("id") or "").strip()
            profiles = [dict(p) for p in (self.config.get("ai_profiles") or []) if isinstance(p, dict)]
            if len(profiles) <= 1:
                return self._err_code("Cannot delete the last Provider Profile", "INVALID_INPUT")
            if self._find_profile(profile_id) is None:
                return self._err_code(f"Unknown Provider Profile: {profile_id}", "NOT_FOUND")
            profiles = [p for p in profiles if p.get("id") != profile_id]
            self.config["ai_profiles"] = profiles
            self.config["ai_saved_models"] = [
                item for item in (self.config.get("ai_saved_models") or [])
                if not (isinstance(item, dict) and item.get("profile_id") == profile_id)
            ]
            self.config["ai_recent_models"] = [
                item for item in (self.config.get("ai_recent_models") or [])
                if not (isinstance(item, dict) and item.get("profile_id") == profile_id)
            ]
            if str(self.config.get("ai_active_profile_id") or "") == profile_id:
                self.config["ai_active_profile_id"] = profiles[0]["id"]
                self.config["ai_active_model"] = str(profiles[0].get("default_model") or "")
            try:
                secret_vault.clear_secret(profile_id)
            except Exception:
                pass
            self._refresh_secret_cache()
            saved = self._persist_config()
            return self._ok({
                "profile_id": profile_id,
                "profiles": [self._safe_profile(p) for p in saved.get("ai_profiles") or []],
                "config": self._safe_config(saved),
            })
        except Exception as exc:
            return self._settings_err(exc)

    def set_profile_api_key(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            profile_id = ""
            api_key = ""
            if args and isinstance(args[0], dict):
                payload = dict(args[0])
                profile_id = str(payload.get("profile_id") or payload.get("id") or "")
                api_key = str(payload.get("api_key") or payload.get("transient_api_key") or "")
            elif len(args) >= 2:
                profile_id, api_key = str(args[0] or ""), str(args[1] or "")
            elif args:
                profile_id = str(args[0] or "")
            profile_id = str(kwargs.get("profile_id") or profile_id).strip()
            api_key = str(kwargs.get("api_key") or kwargs.get("transient_api_key") or api_key)
            if self._find_profile(profile_id) is None:
                return self._err_code(f"Unknown Provider Profile: {profile_id}", "NOT_FOUND")
            if api_key.strip():
                self._transient_secrets.add(api_key)
                hint = secret_vault.set_secret(profile_id, api_key)
                self._refresh_secret_cache()
                status = "configured"
            else:
                secret_vault.clear_secret(profile_id)
                self._refresh_secret_cache()
                hint, status = "", "missing"
            safe = self._safe_config()
            safe_profile = next(
                (p for p in safe.get("ai_profiles") or [] if p.get("id") == profile_id), {}
            )
            return self._ok({
                "ok": True,
                "profile_id": profile_id,
                "api_key_status": safe_profile.get("api_key_status", status),
                "api_key_hint": safe_profile.get("api_key_hint", hint),
                "profile": safe_profile,
                "profiles": safe.get("ai_profiles") or [],
                "config": safe,
            })
        except Exception as exc:
            return self._settings_err(exc)

    def clear_profile_api_key(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        payload = self._payload_from(args, kwargs)
        profile_id = str(payload.get("profile_id") or payload.get("id") or "")
        return self.set_profile_api_key(profile_id, "")

    def reset_corrupt_vault(self) -> dict[str, Any]:
        """Explicit recovery from an unrecoverable corrupt vault (M1.2).

        The corrupt file stays quarantined as ``secrets.dat.corrupt.*``
        (never overwritten/deleted); the live vault reinitializes empty
        so the user can re-enter keys in Settings — no Explorer needed.
        """
        try:
            changed = secret_vault.reset_corrupt_vault()
            self._refresh_secret_cache()
            return self._ok({
                "reset": changed,
                "vault_status": secret_vault.vault_health(),
                "vault_warning": secret_vault.last_load_warning(),
                "config": self._safe_config(),
            })
        except Exception as exc:
            return self._settings_err(exc)

    def set_active_ai_selection(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            profile_id = ""
            model = ""
            if args and isinstance(args[0], dict):
                payload = dict(args[0])
                profile_id = str(payload.get("profile_id") or payload.get("id") or "")
                model = str(payload.get("model") or "")
            elif args:
                profile_id = str(args[0] or "")
                model = str(args[1] or "") if len(args) > 1 else ""
            profile_id = str(kwargs.get("profile_id") or profile_id).strip()
            model = str(kwargs.get("model") or model).strip()
            profile = self._find_profile(profile_id)
            if profile is None:
                return self._err_code(f"Unknown Provider Profile: {profile_id}", "NOT_FOUND")
            self.config["ai_active_profile_id"] = profile_id
            self.config["ai_active_model"] = model or str(profile.get("default_model") or "")
            saved = self._persist_config()
            safe = self._safe_config(saved)
            return self._ok({
                "config": safe,
                "profile": next(
                    (p for p in safe.get("ai_profiles") or [] if p.get("id") == profile_id), {}
                ),
                "profiles": safe.get("ai_profiles") or [],
            })
        except Exception as exc:
            return self._settings_err(exc)

    def toggle_saved_model(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            payload = self._payload_from(args, kwargs)
            profile_id = str(payload.get("profile_id") or "")
            model = str(payload.get("model") or "")
            if len(args) >= 2 and isinstance(args[0], str):
                profile_id, model = str(args[0]), str(args[1])
            label = payload.get("label")
            if len(args) >= 3 and isinstance(args[2], str):
                label = args[2]
            saved_now = config_manager.toggle_saved_model(self.config, profile_id, model, label)
            saved = self._persist_config()
            safe = self._safe_config(saved)
            return self._ok({
                "saved": bool(saved_now),
                "saved_models": safe.get("ai_saved_models") or [],
                "config": safe,
            })
        except Exception as exc:
            return self._settings_err(exc)

    def remove_recent_model(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            payload = self._payload_from(args, kwargs)
            profile_id = str(payload.get("profile_id") or "")
            model = str(payload.get("model") or "")
            if len(args) >= 2 and isinstance(args[0], str):
                profile_id, model = str(args[0]), str(args[1])
            config_manager.remove_recent_model(self.config, profile_id, model)
            saved = self._persist_config()
            safe = self._safe_config(saved)
            return self._ok({
                "recent_models": safe.get("ai_recent_models") or [],
                "config": safe,
            })
        except Exception as exc:
            return self._settings_err(exc)

    # -- URL inspection & downloads -----------------------------------------
    def inspect_urls(self, text: str) -> dict[str, Any]:
        try:
            video_ids = engine.extract_video_ids(text or "")
            containers = engine.extract_container_urls(text or "")
            detected = min(len(set(video_ids)) + len(containers), 10)
            return self._ok({
                "video_ids": sorted(set(video_ids)),
                "container_urls": containers,
                "detected_count": detected,
                "cap": 10,
            })
        except Exception as exc:
            return self._err(exc)

    def start_download_batch(
        self, text: str, overrides: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if not self.job_controller.try_acquire("download"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            config = dict(self.config)
            if overrides:
                if not isinstance(overrides, dict):
                    raise TypeError("overrides must be an object")
                config.update(overrides)
            config = save_config(config)
            self.config = dict(config)
            video_ids = engine.resolve_queue(
                text or "",
                use_archive=bool(config.get("use_archive", True)),
                cap=int(config.get("max_batch_size", 10)),
                cookies_path=str(config.get("cookies_path") or ""),
            )
            if not video_ids:
                self.job_controller.release("download")
                return self._err("No new videos found in the queue")
            self._cancel_event.clear()
            self._pause_event.clear()
            self._stage("download", "resolving", total=len(video_ids))
            self._spawn(lambda: self._run_download(video_ids, config))
            return self._ok({"started": True, "total": len(video_ids)})
        except Exception as exc:
            self.job_controller.release("download")
            return self._err(exc)

    def _wait_while_paused(self) -> None:
        if not self._pause_event.is_set():
            return
        self._log("WAIT", "download", "Paused - will resume before the next video")
        while self._pause_event.is_set() and not self._cancel_event.is_set():
            time.sleep(0.2)

    def _cooldown(self, config: dict[str, Any]) -> None:
        minimum = int(config.get("cooldown_min_sec", 45))
        maximum = int(config.get("cooldown_max_sec", 75))
        remaining = float(random.randint(minimum, maximum))
        while remaining > 0 and not self._cancel_event.is_set():
            if self._pause_event.is_set():
                self._wait_while_paused()
                continue
            self._stage("download", "cooldown", progress=0.0)
            time.sleep(min(0.5, remaining))
            remaining -= 0.5

    def _run_download(self, video_ids: list[str], config: dict[str, Any]) -> None:
        counts = {"success": 0, "skipped": 0, "failed": 0, "cancelled": 0}
        produced: list[str] = []
        auto_usage: list[dict[str, Any]] = []
        cookies = str(config.get("cookies_path") or "")
        total = len(video_ids)
        try:
            for index, video_id in enumerate(video_ids, start=1):
                if self._cancel_event.is_set():
                    counts["cancelled"] += total - index + 1
                    break
                self._wait_while_paused()
                if self._cancel_event.is_set():
                    counts["cancelled"] += total - index + 1
                    break
                progress = (index - 1) / max(1, total)
                self._stage("download", "downloading", total=total, active_index=index,
                            current_title=video_id, progress=progress, counts=counts)
                try:
                    info = engine.fetch_metadata(video_id, cookies_path=cookies)
                    track = engine.select_caption_track(info)
                    if not track:
                        reason = engine.describe_missing_track(info)
                        if not config.get("auto_transcribe_no_caption"):
                            record_error(reason, video_id=video_id)
                            counts["skipped"] += 1
                            self._log("WARN", "download", f"Skipped {video_id}: {reason}")
                            continue
                        title = str(info.get("title") or video_id)
                        self._stage("download", "transcribing", total=total,
                                    active_index=index, current_title=title,
                                    progress=progress, counts=counts)
                        try:
                            fallback = transcribe_video_fallback(
                                video_id, info, config,
                                cookies_path=cookies,
                                progress_cb=lambda msg: self._log("STT", "transcribe", msg),
                                log_cb=lambda msg: self._log(
                                    "WARN" if str(msg).startswith("[WARN]") else "STT",
                                    "transcribe", msg,
                                ),
                                cancel_event=self._cancel_event,
                            )
                        except NoCaptionFallbackError as exc:
                            counts["skipped"] += 1
                            self._log(
                                "WARN", "download",
                                f"Skipped {video_id}: {reason} - {exc}",
                            )
                            continue
                        except engine.RateLimitError:
                            counts["failed"] += 1
                            record_error("HTTP 429 rate-limited by YouTube", video_id=video_id)
                            self._log(
                                "ERROR", "download",
                                f"Failed {video_id}: HTTP 429 rate-limited by YouTube",
                            )
                            self._stage("download", "error", status="error", total=total,
                                        active_index=index, counts=counts)
                            break
                        if fallback.get("cancelled") or self._cancel_event.is_set():
                            counts["cancelled"] += total - index + 1
                            self._log(
                                "WARN", "download",
                                f"Cancelled {video_id}; resume state was kept",
                            )
                            break
                        saved_path = fallback.get("transcript_path")
                        if not saved_path:
                            counts["failed"] += 1
                            self._log(
                                "ERROR", "download",
                                f"Failed {video_id}: STT produced no transcript",
                            )
                            continue
                        result = {"md": saved_path}
                        self._stage("download", "saving_transcript", total=total,
                                    active_index=index, current_title=title,
                                    progress=progress, counts=counts)
                    else:
                        source = track.get("source_kind") or track.get("source") or ""
                        self._log(
                            "INFO",
                            "download",
                            f"{video_id} captions: source={source} "
                            f"track='{track.get('sub_langs', '')}' "
                            f"original_language='{track.get('lang', '')}'",
                        )
                        self._stage("download", "downloading", total=total, active_index=index,
                                    current_title=str(info.get("title") or video_id),
                                    progress=progress, counts=counts)
                        try:
                            caption_file = engine.download_captions(
                                video_id, track, cookies_path=cookies
                            )
                        except engine.CaptionsUnavailable as exc:
                            record_error(f"Caption track unavailable: {exc}", video_id=video_id)
                            counts["skipped"] += 1
                            self._log("WARN", "download", f"Skipped {video_id}: {exc}")
                            continue
                        except engine.CaptionDownloadError as exc:
                            record_error(f"Caption download failed: {exc}", video_id=video_id)
                            counts["failed"] += 1
                            self._log(
                                "ERROR", "download",
                                f"Failed {video_id}: caption download failed: {exc}",
                            )
                            continue
                        self._stage("download", "parsing", total=total, active_index=index,
                                    current_title=str(info.get("title") or video_id),
                                    progress=progress, counts=counts)
                        cues = parse_caption_file(caption_file)
                        grouped = build_paragraphs(cues, info.get("chapters"), config)
                        result = write_all(info, cues, grouped, config, video_id, track=track)
                except engine.RateLimitError:
                    counts["failed"] += 1
                    record_error("HTTP 429 rate-limited by YouTube", video_id=video_id)
                    self._log(
                        "ERROR", "download",
                        f"Failed {video_id}: HTTP 429 rate-limited by YouTube",
                    )
                    self._stage("download", "error", status="error", total=total,
                                active_index=index, counts=counts)
                    break
                except engine.CancelledError:
                    counts["cancelled"] += total - index + 1
                    break
                except Exception as exc:
                    counts["failed"] += 1
                    record_error(f"Export failed: {exc}", video_id=video_id)
                    self._log("ERROR", "download", f"Failed {video_id}: {exc}")
                    continue

                counts["success"] += 1
                saved = result.get("md")
                if saved:
                    produced.append(str(saved))
                    self._log("OK", "download", f"Saved: {Path(saved).name}")
                self.emit("library_updated", {"reason": "download"})
                self._stage("download", "done", total=total, active_index=index,
                            current_title=str(info.get("title") or video_id),
                            progress=index / max(1, total), counts=counts)

                if config.get("ai_auto_summarize") and saved:
                    self._stage("download", "summarizing", total=total, active_index=index,
                                current_title=str(info.get("title") or video_id),
                                progress=index / max(1, total), counts=counts)
                    window = random.randint(
                        int(config.get("cooldown_min_sec", 45)),
                        int(config.get("cooldown_max_sec", 75)),
                    )

                    def work(saved_path: Path = saved) -> None:
                        def _on_summary(path: Path) -> None:
                            produced.append(str(path))
                            # Actual usage is persisted in the new frontmatter.
                            usage = library_index.read_usage_metadata(path)
                            if usage:
                                auto_usage.append(usage)
                            # Record the snapshot selection used by this batch.
                            self._record_recent_model(
                                config.get("ai_active_profile_id"),
                                config.get("ai_active_model"),
                            )

                        run_post_download_ai(
                            saved_path, config,
                            preset_key=config.get("ai_selected_preset"),
                            progress_cb=lambda msg: self._log("AI", "summary", msg),
                            log_cb=lambda msg: self._log("WARN" if str(msg).startswith("[WARN]") else "AI", "summary", msg),
                            cancel_event=self._cancel_event,
                            on_summary=_on_summary,
                        )
                        self.emit("library_updated", {"reason": "auto-summary"})

                    post_download_window(
                        work, window, cancel_event=self._cancel_event,
                        has_next=index < total,
                    )
                elif index < total:
                    self._cooldown(config)

            final = "cancelled" if self._cancel_event.is_set() else "done"
            extra = self._result_location(produced) if final == "done" else {}
            created_ids = created_item_ids_for_paths(config, produced) if final == "done" else []
            self._stage("download", final, status=final, total=total,
                        progress=1.0 if final == "done" else 0.0, counts=counts,
                        created_item_ids=created_ids,
                        token_usage=_token_usage_payload(auto_usage) if final == "done" else None,
                        **extra)
        except Exception as exc:
            self._log("ERROR", "download", self._scrub(exc))
            self._stage("download", "error", status="error", counts=counts)
        finally:
            self.job_controller.release("download")
            self.emit("library_updated", {"reason": "download-finished"})

    def toggle_pause_download(self) -> dict[str, Any]:
        if self._pause_event.is_set():
            self._pause_event.clear()
        else:
            self._pause_event.set()
        self._stage("download", "downloading", status="paused" if self._pause_event.is_set() else "running")
        return self._ok({"paused": self._pause_event.is_set()})

    def cancel_active_job(self) -> dict[str, Any]:
        self._cancel_event.set()
        self._ai_cancel_event.set()
        if self.job_controller.active_job == "download":
            try:
                engine.cancel()
            except Exception:
                pass
        self._log("WARN", "job", "Cancellation requested")
        return self._ok({"cancelled": True, "active_job": self.job_controller.active_job})

    # -- summaries & PDF -----------------------------------------------------
    def discover_transcripts_from_paths(self, paths: list[str]) -> dict[str, Any]:
        try:
            found = discover_transcripts([Path(path) for path in (paths or [])])
            items = []
            for path in found:
                try:
                    parsed = summarizer.parse_transcript_markdown(path)
                    items.append({
                        "path": str(path.resolve()),
                        "title": parsed.title,
                        "channel": parsed.channel,
                        "date": parsed.date_str,
                    })
                except Exception:
                    items.append({"path": str(path.resolve()), "title": path.stem,
                                  "channel": path.parent.name, "date": ""})
            return self._ok({"count": len(items), "transcripts": items})
        except Exception as exc:
            return self._err(exc)

    def start_summary_batch(
        self,
        paths: list[str],
        preset_id: str,
        custom_prompt_text: str | None = None,
        overwrite: bool = False,
        export_pdf: bool = True,
    ) -> dict[str, Any]:
        if not self.job_controller.try_acquire("summary"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            config = dict(self.config)
            config["ai_export_pdf"] = bool(export_pdf)
            config = save_config(config)
            self.config = dict(config)
            # Snapshot the AI selection for this job; later Settings changes
            # must not affect the already-running summary.
            ai_selection = self._current_selection(config)
            preset = prompt_manager.get_preset(preset_id)
            saved_prompt = preset["system_prompt"] if preset else ""
            unsaved = effective_custom_prompt(custom_prompt_text or "", saved_prompt)
            self._ai_cancel_event.clear()
            self._stage("summary", "summarizing", total=len(paths or []))
            self._spawn(lambda: self._run_summary(
                list(paths or []), config, preset_id, unsaved, bool(overwrite), bool(export_pdf),
                ai_selection=ai_selection,
            ))
            return self._ok({"started": True, "total": len(paths or [])})
        except Exception as exc:
            self.job_controller.release("summary")
            return self._err(exc)

    def _summary_counts(self, results: list[Any]) -> dict[str, int]:
        counts = {"success": 0, "skipped": 0, "failed": 0, "cancelled": 0}
        for result in results:
            status = str(getattr(result, "status", "error"))
            key = "failed" if status == "error" else status
            if key in counts:
                counts[key] += 1
        return counts

    def _run_summary(
        self,
        paths: list[str],
        config: dict[str, Any],
        preset_id: str,
        custom_prompt: str | None,
        overwrite: bool,
        export_pdf: bool,
        ai_selection: tuple[str, str] | None = None,
    ) -> None:
        counts = {"success": 0, "skipped": 0, "failed": 0, "cancelled": 0}
        produced: list[str] = []
        try:
            results = summarizer.summarize_paths(
                paths,
                config,
                preset_key=preset_id,
                custom_prompt=custom_prompt,
                overwrite=overwrite,
                progress_cb=lambda msg: self._log("AI", "summary", msg),
                log_cb=lambda msg: self._log(
                    "WARN" if str(msg).startswith("[WARN]") else "AI", "summary", msg
                ),
                cancel_event=self._ai_cancel_event,
                visual_planner=True,
            )
            results = list(results or [])
            counts = self._summary_counts(results)
            token_usage = _token_usage_payload(
                getattr(result, "usage", None) for result in results
            )
            for index, result in enumerate(results, start=1):
                summary_path = getattr(result, "summary_path", None)
                if getattr(result, "status", "") == "success" and summary_path:
                    produced.append(str(summary_path))
                if (
                    export_pdf
                    and getattr(result, "status", "") == "success"
                    and summary_path
                ):
                    self._stage("summary", "exporting_pdf", total=len(results),
                                active_index=index, current_title=Path(summary_path).name,
                                progress=index / max(1, len(results)), counts=counts)
                    pdf = pdf_exporter.export_markdown_to_pdf(
                        Path(summary_path),
                        repair_fn=lambda source, error: summarizer.repair_mermaid(
                            source, error, config
                        ),
                    )
                    if not getattr(pdf, "ok", False):
                        self._log("WARN", "pdf", getattr(pdf, "message", "PDF export failed"))
                if (
                    config.get("ai_export_html")
                    and getattr(result, "status", "") == "success"
                    and summary_path
                ):
                    self._stage("summary", "exporting_html", total=len(results),
                                active_index=index, current_title=Path(summary_path).name,
                                progress=index / max(1, len(results)), counts=counts)
                    exported = html_exporter.export_markdown_to_html(
                        Path(summary_path),
                        output_root=resolve_output_dir(config),
                    )
                    if not getattr(exported, "ok", False):
                        self._log(
                            "WARN", "html",
                            getattr(exported, "message", "HTML export failed"),
                        )
                if getattr(result, "status", "") == "success" and summary_path:
                    # Optional Obsidian/Notion auto-export (Stage 2): failures
                    # warn only and never fail a successful summary.
                    auto_export_after_summary(
                        Path(summary_path), config,
                        log_cb=lambda msg: self._log(
                            "WARN" if str(msg).startswith("[WARN]") else "export",
                            "export", msg,
                        ),
                    )
            if counts.get("success", 0) > 0:
                selection = ai_selection or self._current_selection(config)
                self._record_recent_model(selection[0], selection[1])
            final = "cancelled" if self._ai_cancel_event.is_set() else "done"
            extra = self._result_location(produced) if final == "done" else {}
            created_ids = created_item_ids_for_paths(config, produced) if final == "done" else []
            self._stage("summary", final, status=final, total=len(results),
                        progress=1.0 if final == "done" else 0.0, counts=counts,
                        created_item_ids=created_ids, token_usage=token_usage if final == "done" else None,
                        **extra)
        except Exception as exc:
            self._log("ERROR", "summary", self._scrub(exc))
            self._stage("summary", "error", status="error", counts=counts)
        finally:
            self.job_controller.release("summary")
            self.emit("library_updated", {"reason": "summary"})

    # -- meta-summary (v1.11 Wave 2) ----------------------------------------

    def _meta_error(self, code: str, message: Any) -> dict[str, Any]:
        return self._err_code(message, code)

    def inspect_meta_sources(self, item_ids: list[str]) -> dict[str, Any]:
        try:
            result = meta_summarizer.inspect_meta_sources(self.config, list(item_ids or []))
        except meta_summarizer.MetaSummaryError as exc:
            return self._meta_error(exc.code, exc.message)
        except Exception as exc:
            return self._err(exc)
        # Bodies stay on disk: the inspector UI only needs counts/flags, and
        # shipping full transcripts over the bridge would bloat every payload.
        public = dict(result)
        public["sources"] = [
            {key: value for key, value in dict(source).items() if key not in ("body", "body_text")}
            for source in result.get("sources", [])
        ]
        return self._ok(public)

    def _meta_provider_or_error(self) -> tuple[Any, dict[str, Any] | None]:
        try:
            resolved = ai_providers.resolve_provider_config(self.config)
        except Exception as exc:
            if exc.__class__.__name__ == "ProviderCancelled":
                return None, self._meta_error("META_CANCELLED", "Meta-summary generation was cancelled.")
            return None, self._meta_error("META_PROVIDER_ERROR", str(exc) or "AI provider is not configured.")
        if not str(getattr(resolved, "model", "") or "").strip():
            secret_vault.untrack_secret(str(getattr(resolved, "api_key", "") or ""))
            return None, self._meta_error(
                "META_PROVIDER_ERROR", "No AI model selected. Fetch models or pick one in Settings."
            )
        if getattr(resolved, "requires_key", True) and not str(getattr(resolved, "api_key", "") or "").strip():
            secret_vault.untrack_secret(str(getattr(resolved, "api_key", "") or ""))
            return None, self._meta_error(
                "META_PROVIDER_ERROR", "AI provider is not configured. Add an API key in Settings."
            )
        return resolved, None

    def start_meta_summary(self, payload: dict) -> dict[str, Any]:
        data = dict(payload or {}) if isinstance(payload, dict) else {}
        raw_ids = data.get("item_ids") or []
        item_ids = [str(item).strip() for item in raw_ids if str(item).strip()] if isinstance(raw_ids, (list, tuple)) else []
        mode = str(data.get("mode") or "master_guide").strip()
        if len(item_ids) < meta_summarizer.META_MIN_SOURCES:
            return self._meta_error(
                "META_TOO_FEW_SOURCES",
                f"Select at least {meta_summarizer.META_MIN_SOURCES} sources.",
            )
        if len(item_ids) > meta_summarizer.META_MAX_SOURCES:
            return self._meta_error(
                "META_TOO_MANY_SOURCES",
                f"Select at most {meta_summarizer.META_MAX_SOURCES} sources.",
            )
        if len(set(item_ids)) != len(item_ids):
            return self._meta_error("META_TOO_MANY_DUPLICATES", "Each source may only be selected once.")
        if mode not in meta_summarizer.META_MODES:
            return self._meta_error("META_INVALID_MODE", f"Unknown meta-summary mode: {mode}")
        resolved, provider_error = self._meta_provider_or_error()
        if provider_error is not None:
            return provider_error
        if not self.job_controller.try_acquire("meta_summary"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            config = dict(self.config)
            request = {
                "item_ids": item_ids,
                "mode": mode,
                "focus_topic": str(data.get("focus_topic") or ""),
                "output_language": str(data.get("output_language") or "auto"),
                "custom_instructions": str(data.get("custom_instructions") or ""),
                "title": str(data.get("title") or ""),
            }
            self._ai_cancel_event.clear()
            self._stage("meta_summary", "preparing", total=len(item_ids))
            self._spawn(lambda: self._run_meta_summary(config, request, resolved))
            return self._ok({"started": True, "total": len(item_ids)})
        except Exception as exc:
            self.job_controller.release("meta_summary")
            return self._err(exc)

    def _run_meta_summary(
        self, config: dict[str, Any], request: dict[str, Any], resolved_provider: Any
    ) -> None:
        item_ids: list[str] = list(request.get("item_ids") or [])
        total = len(item_ids)
        counts = {"success": 0, "skipped": 0, "failed": 0, "cancelled": 0}

        def progress_cb(**event: Any) -> None:
            stage = str(event.get("stage") or "synthesizing")
            try:
                progress_value = float(event.get("progress") or 0.0)
            except (TypeError, ValueError):
                progress_value = 0.0
            self._stage(
                "meta_summary",
                stage,
                status="running",
                total=int(event.get("total") or total),
                active_index=int(event.get("active_index") or 0),
                current_title=str(event.get("current_title") or ""),
                progress=progress_value,
                counts=counts,
            )

        try:
            result = meta_summarizer.generate_meta_summary(
                config,
                item_ids,
                mode=str(request.get("mode") or "master_guide"),
                focus_topic=str(request.get("focus_topic") or ""),
                output_language=str(request.get("output_language") or "auto"),
                custom_instructions=str(request.get("custom_instructions") or ""),
                title=str(request.get("title") or ""),
                provider_config=resolved_provider,
                cancel_event=self._ai_cancel_event,
                progress_cb=progress_cb,
                log_cb=lambda msg: self._log("AI", "meta_summary", msg),
            )
            counts["success"] = 1
            self._stage(
                "meta_summary", "done", status="done",
                total=total, active_index=total, current_title=str(result.get("title") or ""),
                progress=1.0, counts=counts,
                result_path=str(result.get("md_path") or result.get("path") or "") or None,
                result_item_id=str(result.get("item_id") or result.get("id") or "") or None,
                token_usage=_token_usage_payload([result.get("usage")]),
            )
            self.emit("library_updated", {"reason": "meta_summary"})
        except meta_summarizer.MetaSummaryError as exc:
            if exc.code == "META_CANCELLED" or self._ai_cancel_event.is_set():
                counts["cancelled"] = 1
                self._stage("meta_summary", "cancelled", status="cancelled",
                            total=total, counts=counts, error_code="META_CANCELLED")
            else:
                counts["failed"] = 1
                self._log("ERROR", "meta_summary", exc.message)
                self._stage("meta_summary", "error", status="error",
                            total=total, counts=counts, error_code=exc.code, error=exc.message)
        except Exception as exc:
            counts["failed"] = 1
            self._log("ERROR", "meta_summary", self._scrub(exc))
            self._stage("meta_summary", "error", status="error",
                        total=total, counts=counts, error_code="META_PROVIDER_ERROR",
                        error=self._scrub(exc))
        finally:
            secret_vault.untrack_secret(str(getattr(resolved_provider, "api_key", "") or ""))
            self.job_controller.release("meta_summary")

    def export_single_pdf(self, md_path: str) -> dict[str, Any]:
        """Start a one-file PDF re-export in the background under the job lock."""
        if not self.job_controller.try_acquire("summary"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            # Same containment guard as read_library_document: only Markdown
            # inside the output root (or a picked read root) may be exported.
            path = self._validate_summary_source(md_path)
        except Exception as exc:
            self.job_controller.release("summary")
            return self._err(exc)
        self._stage("summary", "exporting_pdf", total=1, active_index=1,
                    current_title=path.stem, progress=0.0)
        try:
            self._spawn(lambda: self._run_export_pdf(path))
        except Exception as exc:
            self.job_controller.release("summary")
            return self._err(exc)
        return self._ok({"started": True})

    def _run_export_pdf(self, path: Path) -> None:
        try:
            pdf = pdf_exporter.export_markdown_to_pdf(
                path,
                repair_fn=lambda source, error: summarizer.repair_mermaid(
                    source, error, self.config
                ),
            )
            if getattr(pdf, "ok", False):
                self._log("OK", "pdf", f"PDF exported: {getattr(pdf, 'pdf_path', '')}")
                extra = self._result_location([getattr(pdf, "pdf_path", None)])
                self._stage("summary", "done", status="done", total=1,
                            active_index=1, current_title=path.stem, progress=1.0, **extra)
                self.emit("library_updated", {"reason": "pdf"})
            else:
                message = getattr(pdf, "message", "PDF export failed")
                self._log("WARN", "pdf", message)
                self._stage("summary", "error", status="error", total=1,
                            active_index=1, current_title=path.stem, progress=0.0)
        except Exception as exc:
            self._log("ERROR", "pdf", self._scrub(exc))
            self._stage("summary", "error", status="error", total=1,
                        active_index=1, current_title=path.stem, progress=0.0)
        finally:
            self.job_controller.release("summary")

    def export_markdown_to_html(self, md_path: str, theme: str = "light") -> dict[str, Any]:
        """Start a one-file HTML re-export in the background under the job lock."""
        if not self.job_controller.try_acquire("summary"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        path = Path(md_path)
        try:
            library_index.read_document(
                path, config=self.config, allowed_roots=self._allowed_read_roots
            )
        except Exception as exc:
            self.job_controller.release("summary")
            return self._err(exc)
        self._stage("summary", "exporting_html", total=1, active_index=1,
                    current_title=path.stem, progress=0.0)
        try:
            self._spawn(lambda: self._run_export_html(path, self._theme_name(theme)))
        except Exception as exc:
            self.job_controller.release("summary")
            return self._err(exc)
        return self._ok({"started": True})

    def export_document_bundle(self, md_path: str, folder: str = "") -> dict[str, Any]:
        """Start a background ``.md`` + ``.html`` + ``.pdf`` bundle export.

        ``folder`` defaults to ``<summary folder>/<stem> Bundle`` and is always
        validated against the configured output root before a single write.
        """
        if not self.job_controller.try_acquire("summary"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        path = Path(md_path)
        try:
            library_index.read_document(
                path, config=self.config, allowed_roots=self._allowed_read_roots
            )
            root = resolve_output_dir(self.config).resolve()
            target = Path(folder) if folder else path.resolve().parent / f"{path.stem} Bundle"
            target = self._ensure_within(target, root)
        except Exception as exc:
            self.job_controller.release("summary")
            return self._err(exc)
        self._stage("summary", "exporting_bundle", total=1, active_index=1,
                    current_title=path.stem, progress=0.0)
        try:
            self._spawn(lambda: self._run_export_bundle(path, target))
        except Exception as exc:
            self.job_controller.release("summary")
            return self._err(exc)
        return self._ok({"started": True, "folder": str(target)})

    def _run_export_bundle(self, path: Path, folder: Path) -> None:
        try:
            root = resolve_output_dir(self.config).resolve()
            bundle = exporters.write_summary_bundle(
                path,
                folder,
                root=root,
                log_cb=lambda message: self._log(
                    "WARN" if str(message).startswith("[WARN]") else "BUNDLE",
                    "bundle",
                    message,
                ),
            )
            if bundle.get("ok"):
                self._log("OK", "bundle", f"Bundle exported: {bundle.get('folder')}")
                extra = self._result_location([bundle.get("folder")])
                self._stage("summary", "done", status="done", total=1,
                            active_index=1, current_title=path.stem, progress=1.0, **extra)
                self.emit("library_updated", {"reason": "bundle"})
            else:
                message = str(bundle.get("message") or "Bundle export failed")
                self._log("WARN", "bundle", message)
                self._stage("summary", "error", status="error", total=1,
                            active_index=1, current_title=path.stem, progress=0.0)
        except Exception as exc:
            self._log("ERROR", "bundle", self._scrub(exc))
            self._stage("summary", "error", status="error", total=1,
                        active_index=1, current_title=path.stem, progress=0.0)
        finally:
            self.job_controller.release("summary")

    def _run_export_html(self, path: Path, theme: str) -> None:
        try:
            root = resolve_output_dir(self.config).resolve()
            exported = html_exporter.export_markdown_to_html(
                path,
                theme=theme,
                output_root=root,
                log_cb=lambda message: self._log(
                    "WARN" if str(message).startswith("[WARN]") else "HTML",
                    "html",
                    message,
                ),
            )
            if getattr(exported, "ok", False):
                target = getattr(exported, "path", None)
                self._log("OK", "html", f"HTML exported: {target or ''}")
                extra = self._result_location([target])
                self._stage("summary", "done", status="done", total=1,
                            active_index=1, current_title=path.stem, progress=1.0, **extra)
                self.emit("library_updated", {"reason": "html"})
            else:
                message = getattr(exported, "message", "HTML export failed")
                self._log("WARN", "html", message)
                self._stage("summary", "error", status="error", total=1,
                            active_index=1, current_title=path.stem, progress=0.0)
        except Exception as exc:
            self._log("ERROR", "html", self._scrub(exc))
            self._stage("summary", "error", status="error", total=1,
                        active_index=1, current_title=path.stem, progress=0.0)
        finally:
            self.job_controller.release("summary")

    # -- editorial flowcharts -------------------------------------------------
    @staticmethod
    def _theme_name(theme: Any) -> str:
        return "dark" if str(theme or "").strip().lower() == "dark" else "light"

    @staticmethod
    def _svg_size(svg: str) -> tuple[float, float]:
        match = SVG_ROOT_SIZE_RE.search(svg)
        if not match:
            return 0.0, 0.0
        return float(match.group(1)), float(match.group(2))

    def render_flowchart(self, text: str, theme: str = "light") -> dict[str, Any]:
        """Render a ``yt-flowchart-json`` payload to theme-specific SVG strings."""
        try:
            theme_name = self._theme_name(theme)
            diagrams = flowchart_spec.decode_flowchart_payload(text)
            if not diagrams:
                return self._ok({
                    "theme": theme_name,
                    "diagrams": [],
                    "malformed": flowchart_spec.is_flowchart_payload(text),
                })
            rendered: list[dict[str, Any]] = []
            for index, diagram in enumerate(diagrams):
                svg = flowchart_render.render_svg(diagram, theme_name, index=index)
                width, height = self._svg_size(svg)
                rendered.append({
                    "title": str(diagram.get("title") or f"Diagram {index + 1}"),
                    "direction": str(diagram.get("direction") or "TD"),
                    "svg": svg,
                    "width": width,
                    "height": height,
                })
            return self._ok({"theme": theme_name, "diagrams": rendered, "malformed": False})
        except Exception as exc:
            return self._err(exc)

    def render_mermaid_editorial(
        self, source: str, theme: str = "light", title: str = ""
    ) -> dict[str, Any]:
        """Render a standard Mermaid fence as an editorial SVG when supported.

        Returns ``supported: false`` (never an error) for Families 2–6, unknown
        syntax or non-flowchart diagram types so the Studio can fall back to the
        bundled Mermaid preview seamlessly.
        """
        try:
            theme_name = self._theme_name(theme)
            payload = diagram_dispatcher.render_mermaid_editorial_svg(
                source, theme_name, title or None
            )
            if not payload:
                return self._ok(
                    {
                        "supported": False,
                        "skill": None,
                        "title": title or "",
                        "direction": None,
                        "svg": "",
                        "width": 0.0,
                        "height": 0.0,
                    }
                )
            return self._ok({"supported": True, **payload})
        except Exception as exc:
            return self._err(exc)

    def render_mermaid_editorial_batch(
        self, items: Any, theme: str = "light"
    ) -> dict[str, Any]:
        """Render many Mermaid fences in one call, preserving input order.

        Each entry is ``{id, source}``. A malformed or unsupported fence yields
        ``supported: false`` with an empty SVG - one bad fence never fails the
        whole batch (and the method itself only errors on an unexpected bug).
        """
        try:
            theme_name = self._theme_name(theme)
            results: list[dict[str, Any]] = []
            for item in items or []:
                if isinstance(item, dict):
                    item_id = item.get("id")
                    source = item.get("source", "")
                else:
                    item_id, source = None, item
                entry: dict[str, Any] = {
                    "id": item_id,
                    "supported": False,
                    "skill": None,
                    "title": "",
                    "direction": None,
                    "svg": "",
                    "width": 0.0,
                    "height": 0.0,
                }
                try:
                    payload = diagram_dispatcher.render_mermaid_editorial_svg(
                        str(source or ""), theme_name
                    )
                except Exception:
                    payload = None
                if payload and str(payload.get("svg", "")).startswith("<svg"):
                    entry.update(payload)
                    entry["id"] = item_id
                    entry["supported"] = True
                results.append(entry)
            return self._ok({"theme": theme_name, "results": results})
        except Exception as exc:
            return self._err(exc)

    def _flowchart_export_context(
        self, md_path: str
    ) -> tuple[list[dict], dict[str, str], Path]:
        """Validate the summary path and decode its diagrams before any write."""
        text = library_index.read_document(
            md_path, config=self.config, allowed_roots=self._allowed_read_roots
        )
        diagrams = flowchart_spec.decode_flowchart_payload(text)
        if not diagrams:
            raise ValueError("This document has no valid editorial flowchart payload")
        root = resolve_output_dir(self.config).resolve()
        return diagrams, summary_metadata(text, md_path), root

    @staticmethod
    def _ensure_within(path: Path, root: Path) -> Path:
        resolved = path.resolve()
        if resolved != root and root not in resolved.parents:
            raise PermissionError(f"Refusing to write outside the output folder: {resolved}")
        return resolved

    def _write_export(self, target: Path, content: str, root: Path) -> Path:
        safe = self._ensure_within(target, root)
        safe.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(safe, content)
        return safe

    def export_flowchart_svg(self, md_path: str, theme: str = "light") -> dict[str, Any]:
        """Write ``<stem> [Diagram N].svg`` beside the summary, one per diagram."""
        try:
            diagrams, meta, root = self._flowchart_export_context(md_path)
            theme_name = self._theme_name(theme)
            paths = save_flowchart_svgs(
                diagrams,
                root,
                meta["channel"],
                meta["date"],
                meta["title"],
                theme=theme_name,
                directory=Path(md_path).resolve().parent,
            )
            return self._ok({"paths": [str(path) for path in paths], "theme": theme_name})
        except Exception as exc:
            return self._err(exc)

    def export_flowchart_html(self, md_path: str, theme: str = "light") -> dict[str, Any]:
        """Write one self-contained offline ``<stem> [Diagram].html`` wrapper."""
        try:
            diagrams, meta, root = self._flowchart_export_context(md_path)
            theme_name = self._theme_name(theme)
            html = flowchart_render.render_standalone_html(
                diagrams, theme_name, title=meta["title"] or None
            )
            target = _fitted_path(
                root, meta["channel"], SUMMARY_SUBDIR, meta["date"], meta["title"],
                tag="Diagram", extension=".html",
            )
            path = self._write_export(target, html, root)
            return self._ok({"path": str(path), "theme": theme_name})
        except Exception as exc:
            return self._err(exc)

    # -- presets -------------------------------------------------------------
    def list_presets(self) -> dict[str, Any]:
        try:
            return self._ok({"presets": prompt_manager.load_presets()})
        except Exception as exc:
            return self._err(exc)

    def save_preset(
        self,
        preset_id: str,
        system_prompt: str,
        name: str | None = None,
        file_tag: str | None = None,
    ) -> dict[str, Any]:
        try:
            presets = prompt_manager.update_preset(
                preset_id, name=name, file_tag=file_tag, system_prompt=system_prompt
            )
            preset = next((item for item in presets if item["id"] == preset_id), None)
            return self._ok({"preset": preset, "presets": presets})
        except Exception as exc:
            return self._settings_err(exc)

    def reset_preset(self, preset_id: str) -> dict[str, Any]:
        try:
            presets = prompt_manager.reset_preset(preset_id)
            preset = next((item for item in presets if item["id"] == preset_id), None)
            return self._ok({"preset": preset, "presets": presets})
        except Exception as exc:
            return self._settings_err(exc)

    def reset_all_presets(self) -> dict[str, Any]:
        try:
            presets = prompt_manager.reset_all_presets()
            return self._ok({"presets": presets})
        except Exception as exc:
            return self._settings_err(exc)

    def delete_preset(self, preset_id: str) -> dict[str, Any]:
        """Delete one custom preset (built-ins are read-only)."""
        try:
            presets = prompt_manager.delete_custom_preset(preset_id)
            target_id = str(preset_id or "").strip()
            active = str(self.config.get("ai_selected_preset") or "").strip().lower()
            if active == target_id.lower():
                self.config["ai_selected_preset"] = "exhaustive"
                self._persist_config()
            return self._ok(
                {
                    "presets": presets,
                    "ai_selected_preset": self.config.get("ai_selected_preset"),
                }
            )
        except prompt_manager.PresetError as exc:
            return self._err_code(str(exc), exc.code)
        except Exception as exc:
            return self._settings_err(exc)

    def export_presets_pack(self) -> dict[str, Any]:
        """Save all presets as a JSON Preset Pack through a native Save dialog."""
        try:
            selected = self._dialog(
                "json", save=True, save_filename="yttranscript-presets.json"
            )
            path = self._first(selected)
            if not path:
                return self._ok({"cancelled": True})
            dest = Path(str(path))
            if dest.suffix.lower() != ".json":
                dest = dest.with_suffix(".json")
            resolved = dest.resolve()
            data_root = config_manager.DATA_DIR.resolve()
            if resolved == data_root or data_root in resolved.parents:
                return self._err_code(
                    f"Refusing to overwrite app data with a preset pack: {resolved}",
                    "PRESET_PACK_PATH_BLOCKED",
                )
            result = prompt_manager.export_preset_pack(resolved)
            return self._ok(
                {
                    "cancelled": False,
                    "path": result["path"],
                    "count": result["count"],
                    "schema_version": result["schema_version"],
                }
            )
        except prompt_manager.PresetError as exc:
            return self._err_code(str(exc), exc.code)
        except Exception as exc:
            return self._settings_err(exc)

    def import_presets_pack(self) -> dict[str, Any]:
        """Merge a JSON Preset Pack picked through a native Open dialog."""
        try:
            selected = self._dialog("json")
            path = self._first(selected)
            if not path:
                return self._ok({"cancelled": True})
            result = prompt_manager.import_preset_pack(path)
            return self._ok(
                {
                    "cancelled": False,
                    "imported": result["imported"],
                    "updated": result["updated"],
                    "skipped": result["skipped"],
                    "total": result["total"],
                    "presets": result["presets"],
                }
            )
        except prompt_manager.PresetError as exc:
            return self._err_code(str(exc), exc.code)
        except Exception as exc:
            return self._settings_err(exc)

    # -- library -------------------------------------------------------------
    def get_library(self, query: str = "", channel: str = "") -> dict[str, Any]:
        try:
            return self._ok(library_index.scan_library(self.config, query=query, channel=channel))
        except Exception as exc:
            return self._err(exc)

    def read_library_document(self, path: str) -> dict[str, Any]:
        try:
            raw_text = library_index.read_document(
                path,
                config=self.config,
                allowed_roots=self._allowed_read_roots,
            )
            # Frontmatter is metadata (usage, sources), never Studio prose.
            frontmatter, text = exporters.split_frontmatter(raw_text)
            metadata: dict[str, Any] = {}
            try:
                parsed = summarizer.parse_transcript_markdown(path)
                metadata = {
                    "title": parsed.title,
                    "channel": parsed.channel,
                    "date": parsed.date_str,
                    "url": parsed.video_url,
                    "video_id": parsed.video_id,
                }
            except Exception:
                pass
            metadata["usage"] = library_index.usage_metadata(frontmatter)
            flowchart_payload = flowchart_spec.is_flowchart_payload(text)
            diagram_count = (
                len(flowchart_spec.decode_flowchart_payload(text) or []) if flowchart_payload else 0
            )
            return self._ok({
                "path": str(Path(path).resolve()),
                "text": text,
                "metadata": metadata,
                "flowchart": flowchart_payload,
                "diagram_count": diagram_count,
            })
        except Exception as exc:
            return self._library_err(exc)

    def rename_library_item(self, item_id: str, new_title: str) -> dict[str, Any]:
        try:
            item = library_index.rename_library_item(self.config, item_id, new_title)
            self.emit("library_updated", {"reason": "rename"})
            return self._ok({"item": item})
        except Exception as exc:
            return self._library_err(exc)

    def delete_library_item(self, item_id: str) -> dict[str, Any]:
        try:
            result = library_index.delete_library_item(self.config, item_id)
            self.emit("library_updated", {"reason": "delete"})
            return self._ok(result)
        except Exception as exc:
            return self._library_err(exc)

    def get_thumbnail_data_url(self, path: str) -> dict[str, Any]:
        try:
            data_url = library_index.thumbnail_data_url(
                path,
                config=self.config,
                allowed_roots=self._allowed_read_roots,
            )
            return self._ok({"data_url": data_url})
        except Exception as exc:
            return self._err(exc)

    # -- maintenance & AI testing -------------------------------------------
    def _resolve_bridge_provider(self, args: tuple[Any, ...], kwargs: dict[str, Any]):
        """Resolve test/fetch arguments into a ResolvedProviderConfig.

        Accepts a payload dict ``{profile_id, kind?, base_url?, model?,
        transient_api_key?}`` (saved key resolved in Python), keyword
        arguments, or the legacy positional ``(base_url, api_key, model)``
        form. Returns ``(resolved, transient_key_or_none)``.
        """
        payload: dict[str, Any] = {}
        transient: Any = kwargs.get("transient_api_key")
        if args and isinstance(args[0], dict):
            payload = dict(args[0])
            transient = payload.get("transient_api_key", transient)
        elif kwargs.get("payload") and isinstance(kwargs["payload"], dict):
            payload = dict(kwargs["payload"])
            transient = payload.get("transient_api_key", transient)
        profile_id = kwargs.get("profile_id") or payload.get("profile_id") or payload.get("id")
        if payload or profile_id or transient is not None or kwargs.get("kind") \
                or kwargs.get("base_url") or kwargs.get("model"):
            merged = dict(payload)
            for key in ("kind", "base_url", "model", "profile_id"):
                if kwargs.get(key):
                    merged[key] = kwargs[key]
            resolved = ai_providers.resolve_provider_config(
                self.config,
                profile_id=profile_id,
                kind=merged.get("kind") or kwargs.get("kind"),
                base_url=merged.get("base_url") or kwargs.get("base_url"),
                model=merged.get("model") or kwargs.get("model"),
                transient_api_key=transient,
                payload=merged,
            )
            return resolved, (str(transient) if transient is not None else None)
        # Legacy positional form: (base_url, api_key, model?)
        base_url = str(args[0] or "") if args else ""
        api_key = str(args[1] or "") if len(args) > 1 else ""
        model = str(args[2] or "") if len(args) > 2 else ""
        resolved = ai_providers.ResolvedProviderConfig(
            profile_id="legacy",
            kind="openai_compatible",
            base_url=base_url,
            model=model,
            api_key=api_key,
            requires_key=False,
            label="Provider",
        )
        return resolved, (api_key or None)

    def test_ai_connection(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        if self.job_controller.is_active():
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        resolved_key = ""
        try:
            resolved, transient = self._resolve_bridge_provider(args, kwargs)
            resolved_key = str(getattr(resolved, "api_key", "") or "")
            if transient:
                self._transient_secrets.add(transient)
            result = summarizer.test_connection(resolved)
            if result.ok and self._find_profile(resolved.profile_id) is not None:
                self._record_recent_model(resolved.profile_id, resolved.model)
            return self._ok({
                "ok": bool(result.ok),
                "message": self._scrub(result.message, transient),
                "status_code": result.status_code,
                "profile_id": resolved.profile_id,
                "model": resolved.model,
            })
        except Exception as exc:
            return self._classified_err(exc)
        finally:
            secret_vault.untrack_secret(resolved_key)

    def fetch_ai_models(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        if self.job_controller.is_active():
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        resolved_key = ""
        try:
            resolved, transient = self._resolve_bridge_provider(args, kwargs)
            resolved_key = str(getattr(resolved, "api_key", "") or "")
            if transient:
                self._transient_secrets.add(transient)
            result = summarizer.fetch_models(resolved)
            return self._ok({
                "ok": bool(result.ok),
                "models": list(result.models),
                "message": self._scrub(result.message, transient),
                "status_code": result.status_code,
                "profile_id": resolved.profile_id,
            })
        except Exception as exc:
            return self._classified_err(exc)
        finally:
            secret_vault.untrack_secret(resolved_key)

    # -- App update checker (v1.7.0 Stage 1, ADR 0010) -----------------------
    # Read-only GitHub Releases check: no job lock (writes nothing, conflicts
    # with no job), bounded (5, 10) timeout in updater, never raises, never
    # logs. ``force`` is accepted for the manual Settings button; Stage 1
    # keeps no cache, so every call is a fresh check.
    def check_app_update(self, force: bool = False) -> dict[str, Any]:  # noqa: ARG002
        try:
            if isinstance(force, dict):
                force = force.get("force", False)
            result = updater.check_for_app_update(self.VERSION)
            data = result.to_dict() if hasattr(result, "to_dict") else dict(result)
            return self._ok(self._sanitize_payload(data))
        except Exception as exc:
            return self._err(exc)

    def dismiss_app_update(self, version: str) -> dict[str, Any]:
        try:
            dismissed = str(version or "").strip()
            if not dismissed:
                return self._err_code("Version is required to dismiss an update", "INVALID_INPUT")
            self.config["app_update_dismissed_version"] = dismissed
            saved = self._persist_config()
            return self._ok({
                "dismissed_version": str(saved.get("app_update_dismissed_version") or dismissed),
                "config": self._safe_config(saved),
            })
        except Exception as exc:
            return self._err(exc)

    # -- Obsidian & Notion exports (v1.7.0 Stage 2, ADR 0010) ----------------
    # The Notion Integration Token lives ONLY in the DPAPI vault under
    # ``integration:notion``. It is write-only: set/clear accept a transient
    # value from the UI, and every payload back carries only
    # ``notion_token_status`` / ``notion_token_hint`` (4-char prefix + bullets).
    # Exports run synchronously under the single-job lock so the caller gets
    # the structured result (Obsidian path / Notion page URL) immediately.
    def set_notion_token(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            token = ""
            if args and isinstance(args[0], dict):
                payload = dict(args[0])
                token = str(
                    payload.get("token") or payload.get("notion_token")
                    or payload.get("transient_notion_token") or payload.get("api_key") or ""
                )
            elif args:
                token = str(args[0] or "")
            token = str(
                kwargs.get("token") or kwargs.get("notion_token")
                or kwargs.get("transient_notion_token") or token or ""
            )
            if token.strip():
                self._transient_secrets.add(token)
                secret_vault.set_secret(notion_exporter.NOTION_VAULT_KEY, token)
            else:
                secret_vault.clear_secret(notion_exporter.NOTION_VAULT_KEY)
            self._refresh_secret_cache()
            status, hint = self._notion_token_fields()
            return self._ok({
                "ok": True,
                "notion_token_status": status,
                "notion_token_hint": hint,
                "config": self._safe_config(),
            })
        except Exception as exc:
            return self._settings_err(exc)

    def clear_notion_token(self) -> dict[str, Any]:
        try:
            secret_vault.clear_secret(notion_exporter.NOTION_VAULT_KEY)
            self._refresh_secret_cache()
            status, hint = self._notion_token_fields()
            return self._ok({
                "ok": True,
                "notion_token_status": status,
                "notion_token_hint": hint,
                "config": self._safe_config(),
            })
        except Exception as exc:
            return self._settings_err(exc)

    # -- Cloud STT settings (v1.8.0 Stage 2, ADR 0011) -----------------------
    # Keys are write-only DPAPI entries under ``stt:<provider>``. The bridge
    # never returns a plaintext key; only status + 4-char hint ride payloads.
    def _stt_status_payload(self, provider: str = "") -> dict[str, Any]:
        payload: dict[str, Any] = {
            "stt_key_statuses": stt_engine.stt_key_statuses(self.config),
            "stt_readiness": stt_engine.stt_readiness(self.config),
            "whisper_status": whisper_local.whisper_status_payload(self.config),
            "config": self._safe_config(),
        }
        if provider:
            payload["provider"] = provider
        return payload

    def set_stt_api_key(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            provider = ""
            api_key = ""
            if args and isinstance(args[0], dict):
                payload = dict(args[0])
                provider = str(payload.get("provider") or "")
                api_key = str(
                    payload.get("api_key") or payload.get("transient_api_key") or ""
                )
            elif len(args) >= 2:
                provider, api_key = str(args[0] or ""), str(args[1] or "")
            elif args:
                provider = str(args[0] or "")
            provider = str(kwargs.get("provider") or provider).strip()
            api_key = str(kwargs.get("api_key") or kwargs.get("transient_api_key") or api_key)
            provider = stt_engine.normalize_provider(provider)
            api_key = api_key.strip()
            if api_key:
                self._transient_secrets.add(api_key)
                secret_vault.set_secret(stt_engine.vault_key(provider), api_key)
            else:
                secret_vault.clear_secret(stt_engine.vault_key(provider))
            self._refresh_secret_cache()
            return self._ok(self._stt_status_payload(provider))
        except Exception as exc:
            return self._settings_err(exc)

    def clear_stt_api_key(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        provider = str(
            (args[0] if args else "") or kwargs.get("provider") or ""
        ).strip()
        return self.set_stt_api_key(provider, "")

    def test_stt_connection(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        key = ""
        try:
            provider = str(
                (args[0] if args else "") or kwargs.get("provider") or ""
            ).strip()
            provider = stt_engine.normalize_provider(provider)
            key, status, reused = stt_engine.resolve_stt_key(provider, self.config)
            if provider in stt_engine.STT_KEYLESS_PROVIDERS:
                # Optional second arg: the draft-selected model (pre-Save).
                draft_model = ""
                if len(args) > 1 and str(args[1] or "").strip():
                    draft_model = str(args[1]).strip()
                elif str(kwargs.get("model") or kwargs.get("model_id") or "").strip():
                    draft_model = str(kwargs.get("model") or kwargs.get("model_id")).strip()
                result = stt_engine.test_stt_connection(
                    provider, api_key="",
                    model=draft_model or str(self.config.get("stt_model") or ""),
                )
                return self._ok({
                    "ok": bool(result.ok),
                    "message": self._scrub(result.message),
                    "status_code": result.status_code,
                    "provider": provider,
                    "api_key_status": status,
                    "reused_from_ai": reused,
                })
            if not key:
                if status == "corrupt":
                    message = (
                        "The secure vault (secrets.dat) is corrupt and the "
                        f"{provider} key cannot be read. Restore secrets.dat.bak "
                        "or remove the quarantined secrets.dat.corrupt.* file, "
                        "then re-enter keys in Settings."
                    )
                    return self._err_code(message, "VAULT_CORRUPT")
                if status == "locked_other_pc":
                    message = (
                        f"The {provider} key is locked to another Windows PC/user. "
                        "Re-enter it in Settings -> Transcription."
                    )
                    return self._err_code(message, "VAULT_LOCKED")
                message = (
                    f"Missing {provider} API key. Add it in Settings -> Transcription."
                )
                return self._err_code(message, "PROVIDER_NOT_CONFIGURED")
            self._transient_secrets.add(key)
            result = stt_engine.test_stt_connection(
                provider,
                api_key=key,
                region=str(self.config.get("stt_speechmatics_region") or "eu1"),
            )
            self._refresh_secret_cache()
            return self._ok({
                "ok": bool(result.ok),
                "message": self._scrub(result.message),
                "status_code": result.status_code,
                "provider": provider,
                "api_key_status": status,
                "reused_from_ai": reused,
            })
        except Exception as exc:
            return self._settings_err(exc)
        finally:
            secret_vault.untrack_secret(key)

    def test_notion_connection(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        if self.job_controller.is_active():
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            payload = self._payload_from(args, kwargs)
            parent_id = str(
                payload.get("notion_parent_id") or payload.get("parent_id")
                or kwargs.get("notion_parent_id") or kwargs.get("parent_id")
                or self.config.get("notion_parent_id") or ""
            )
            parent_type = str(
                payload.get("notion_parent_type") or payload.get("parent_type")
                or kwargs.get("notion_parent_type") or kwargs.get("parent_type")
                or self.config.get("notion_parent_type") or "page"
            )
            transient = str(
                payload.get("transient_notion_token") or payload.get("notion_token")
                or payload.get("token") or kwargs.get("transient_notion_token")
                or kwargs.get("notion_token") or kwargs.get("token") or ""
            )
            if transient.strip():
                self._transient_secrets.add(transient)
            result = notion_exporter.test_notion_connection(
                parent_id, parent_type, transient, config=self.config
            )
            return self._ok({
                "ok": bool(result.ok),
                "message": self._scrub(result.message, transient or None),
                "status_code": result.status_code,
                "parent_id": result.parent_id,
                "parent_type": result.parent_type,
            })
        except Exception as exc:
            return self._settings_err(exc)

    def pick_obsidian_vault_dir(self) -> dict[str, Any]:
        try:
            selected = self._dialog("obsidian_vault", folder=True)
            path = self._first(selected)
            if path:
                resolved = Path(path).resolve()
                self._allowed_read_roots.add(resolved)
                return self._ok({"path": str(resolved)})
            return self._ok({"path": None})
        except PermissionError as exc:
            return self._err_code(exc, "PATH_DENIED")
        except Exception as exc:
            return self._err(exc)

    def _validate_summary_source(self, summary_path: str) -> Path:
        """Read-validate a summary against the library roots (traversal guard)."""
        library_index.read_document(
            summary_path, config=self.config, allowed_roots=self._allowed_read_roots
        )
        return Path(summary_path).resolve()

    def export_summary_to_obsidian(self, summary_path: str) -> dict[str, Any]:
        """Export one summary to the configured Obsidian vault (job-locked)."""
        if not self.job_controller.try_acquire("summary"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            path = self._validate_summary_source(summary_path)
            vault = str(self.config.get("obsidian_vault_dir") or "").strip()
            if vault:
                try:
                    self._allowed_read_roots.add(Path(vault).resolve())
                except Exception:
                    pass
            self._stage("summary", "exporting_obsidian", total=1, active_index=1,
                        current_title=path.stem, progress=0.0)
            result = obsidian_exporter.export_summary_to_obsidian(path, config=self.config)
            if not result.ok:
                self._log("WARN", "obsidian", result.message)
                self._stage("summary", "error", status="error", total=1,
                            active_index=1, current_title=path.stem, progress=0.0)
                return self._err(result.message)
            self._log("OK", "obsidian", f"Obsidian exported: {result.path}")
            extra = self._result_location([result.path])
            self._stage("summary", "done", status="done", total=1,
                        active_index=1, current_title=path.stem, progress=1.0, **extra)
            self.emit("library_updated", {"reason": "obsidian"})
            return self._ok(result.to_dict())
        except Exception as exc:
            return self._err(exc)
        finally:
            self.job_controller.release("summary")

    def export_summary_to_notion(self, summary_path: str) -> dict[str, Any]:
        """Export one summary as a Notion page (job-locked, token from vault)."""
        if not self.job_controller.try_acquire("summary"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            path = self._validate_summary_source(summary_path)
            self._refresh_secret_cache()
            self._stage("summary", "exporting_notion", total=1, active_index=1,
                        current_title=path.stem, progress=0.0)
            result = notion_exporter.export_summary_to_notion(path, config=self.config)
            if not result.ok:
                message = self._scrub(result.message)
                self._log("WARN", "notion", message)
                self._stage("summary", "error", status="error", total=1,
                            active_index=1, current_title=path.stem, progress=0.0)
                return self._err(message)
            self._log("OK", "notion", f"Notion page created: {result.page_url}")
            self._stage("summary", "done", status="done", total=1,
                        active_index=1, current_title=path.stem, progress=1.0)
            self.emit("library_updated", {"reason": "notion"})
            return self._ok(result.to_dict())
        except Exception as exc:
            return self._err(exc)
        finally:
            self.job_controller.release("summary")

    # -- Watched channels & playlists sync (v1.7.0 Stage 3, ADR 0010 §3) -----
    # State lives in data/watchlist.json via watchlist_manager. Sync is
    # metadata-only (--flat-playlist) under the single-job lock and honors
    # the configured cookies file; downloads reuse start_download_batch.

    def _watchlist_payload(self) -> dict[str, Any]:
        items = watchlist_manager.load_watchlist()["items"]
        return {
            "items": items,
            "new_count": watchlist_manager.unseen_new_count(items),
        }

    def list_watchlist(self) -> dict[str, Any]:
        try:
            return self._ok(self._watchlist_payload())
        except Exception as exc:
            return self._err(exc)

    def add_watch_item(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            item = watchlist_manager.add_watch_item(payload if isinstance(payload, dict) else {})
            self.emit("watchlist_updated", {"reason": "add"})
            return self._ok({"item": item, **self._watchlist_payload()})
        except Exception as exc:
            return self._err(exc)

    def update_watch_item(self, item_id: str, patch: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            item = watchlist_manager.update_watch_item(
                str(item_id or ""), patch if isinstance(patch, dict) else {}
            )
            if item is None:
                return self._err_code(f"Unknown watch item: {item_id}", "NOT_FOUND")
            self.emit("watchlist_updated", {"reason": "update"})
            return self._ok({"item": item, **self._watchlist_payload()})
        except Exception as exc:
            return self._err(exc)

    def delete_watch_item(self, item_id: str) -> dict[str, Any]:
        try:
            if not watchlist_manager.delete_watch_item(str(item_id or "")):
                return self._err_code(f"Unknown watch item: {item_id}", "NOT_FOUND")
            self.emit("watchlist_updated", {"reason": "delete"})
            return self._ok(self._watchlist_payload())
        except Exception as exc:
            return self._err(exc)

    def dismiss_watch_videos(self, item_id: str, video_ids: list[str] | None = None) -> dict[str, Any]:
        try:
            item = watchlist_manager.dismiss_watch_videos(
                str(item_id or ""), video_ids if isinstance(video_ids, list) else []
            )
            if item is None:
                return self._err_code(f"Unknown watch item: {item_id}", "NOT_FOUND")
            self.emit("watchlist_updated", {"reason": "dismiss"})
            return self._ok({"item": item, **self._watchlist_payload()})
        except Exception as exc:
            return self._err(exc)

    def sync_watchlist(self, item_id: str | None = None) -> dict[str, Any]:
        """Check one watched source (or every enabled source) for new videos."""
        if not self.job_controller.try_acquire("sync"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            cookies_path = str(self.config.get("cookies_path") or "")
            wanted = str(item_id or "").strip()
            self._stage("sync", "syncing_watchlist", total=1, active_index=1, progress=0.0)
            if wanted:
                results = [
                    watchlist_manager.check_watch_item(wanted, cookies_path=cookies_path)
                ]
            else:
                results = watchlist_manager.check_all_watch_items(cookies_path=cookies_path)
            halted = any(result.get("halted") for result in results)
            for result in results:
                if not result.get("ok"):
                    self._log("WARN", "watchlist", f"{result['item_id']}: {result['error']}")
            if halted:
                self._stage("sync", "error", status="error", total=1, active_index=1, progress=0.0)
            else:
                self._stage("sync", "done", status="done", total=1, active_index=1, progress=1.0)
            self.emit("watchlist_updated", {"reason": "sync"})
            return self._ok({
                "results": results,
                "halted": halted,
                **self._watchlist_payload(),
            })
        except Exception as exc:
            return self._err(exc)
        finally:
            self.job_controller.release("sync")

    def update_ytdlp(self) -> dict[str, Any]:
        if not self.job_controller.try_acquire("update"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        self._stage("update", "downloading", status="running")
        self._spawn(self._run_update)
        return self._ok({"started": True})

    def _run_update(self) -> None:
        try:
            def status(message: str) -> None:
                self._log("INFO", "update", message)

            result = updater.verify_and_replace(on_status=status)
            message = str(result.get("message", "yt-dlp updated"))
            self._log("OK", "update", message)
            try:
                version = updater.local_version()
            except Exception:
                version = ""
            self._stage("update", "done", status="done", progress=1.0)
            self.emit("job_state", {
                "job": "update", "status": "done", "active_index": 0, "total": 1,
                "current_title": "", "stage": "done", "stage_label": STAGE_LABELS["done"],
                "progress": 1.0, "paused": False, "counts": {},
                "message": message, "ytdlp_version": version,
            })
        except Exception as exc:
            self._log("ERROR", "update", self._scrub(exc))
            self._stage("update", "error", status="error")
        finally:
            self.job_controller.release("update")

    def get_ffmpeg_status(self) -> dict[str, Any]:
        try:
            return self._ok(audio_engine.get_ffmpeg_status().to_dict())
        except Exception as exc:
            return self._err(exc)

    def install_ffmpeg(self) -> dict[str, Any]:
        if not self.job_controller.try_acquire("update"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        self._stage("audio-engine", "installing_ffmpeg", status="running")
        self._spawn(self._run_ffmpeg_install)
        return self._ok({"started": True})

    def _run_ffmpeg_install(self) -> None:
        try:
            def status(message: str) -> None:
                self._log("INFO", "audio-engine", message)

            result = audio_engine.install_ffmpeg_sidecar(progress_cb=status)
            message = f"Audio engine installed (ffmpeg {result.version or 'unknown'})."
            self._log("OK", "audio-engine", message)
            self._stage("audio-engine", "done", status="done", progress=1.0)
            self.emit("job_state", {
                "job": "audio-engine", "status": "done", "active_index": 0, "total": 1,
                "current_title": "", "stage": "done", "stage_label": STAGE_LABELS["done"],
                "progress": 1.0, "paused": False, "counts": {},
                "message": message, "ffmpeg_status": result.to_dict(),
            })
        except Exception as exc:
            self._log("ERROR", "audio-engine", self._scrub(exc))
            self._stage("audio-engine", "error", status="error")
        finally:
            self.job_controller.release("update")

    # -- Local whisper.cpp (Phase B Slice B1, ADR 0012) -----------------------
    # Same single-job pattern as install_ffmpeg: try_acquire("update") up
    # front, progress through log/job_state events, release in finally.
    @staticmethod
    def _bridge_text_arg(args: Any, kwargs: Any, *keys: str, fallback: str = "") -> str:
        if args and str(args[0] or "").strip():
            return str(args[0]).strip()
        for key in keys:
            if str((kwargs or {}).get(key) or "").strip():
                return str(kwargs[key]).strip()
        return fallback

    def get_whisper_status(self) -> dict[str, Any]:
        try:
            return self._ok(whisper_local.get_whisper_status(self.config))
        except Exception as exc:
            return self._err(exc)

    def install_whisper_binary(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        variant = self._bridge_text_arg(
            args, kwargs, "variant", "model_id",
            fallback=str(self.config.get("stt_whisper_variant") or "cpu"),
        ).lower()
        if not self.job_controller.try_acquire("update"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        self._cancel_event.clear()
        self._stage("whisper-local", "installing_whisper", status="running")
        self._spawn(lambda: self._run_whisper_binary_install(variant))
        return self._ok({"started": True})

    def _run_whisper_binary_install(self, variant: str) -> None:
        try:
            def status(message: str) -> None:
                self._log("INFO", "whisper-local", message)

            result = whisper_local.install_whisper_binary(
                variant, progress_cb=status, cancel_event=self._cancel_event)
            message = f"Local whisper engine installed ({result.variant})."
            self._log("OK", "whisper-local", message)
            self._stage("whisper-local", "done", status="done", progress=1.0)
            self.emit("job_state", {
                "job": "whisper-local", "status": "done", "active_index": 0, "total": 1,
                "current_title": "", "stage": "done", "stage_label": STAGE_LABELS["done"],
                "progress": 1.0, "paused": False, "counts": {},
                "message": message,
                "whisper_status": whisper_local.whisper_status_payload(self.config),
            })
        except whisper_local.WhisperCancelledError as exc:
            self._log("WARN", "whisper-local", self._scrub(exc))
            self._stage("whisper-local", "cancelled", status="cancelled")
        except Exception as exc:
            self._log("ERROR", "whisper-local", self._scrub(exc))
            self._stage("whisper-local", "error", status="error")
        finally:
            self.job_controller.release("update")

    def install_whisper_model(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        model_id = self._bridge_text_arg(args, kwargs, "model_id", "model", "id")
        if not model_id:
            return self._err_code("Whisper model is required", "INVALID_INPUT")
        if not self.job_controller.try_acquire("update"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        self._cancel_event.clear()
        self._stage("whisper-local", "downloading_whisper_model", status="running")
        self._spawn(lambda: self._run_whisper_model_install(model_id))
        return self._ok({"started": True})

    def _run_whisper_model_install(self, model_id: str) -> None:
        try:
            def status(message: str) -> None:
                self._log("INFO", "whisper-local", message)

            result = whisper_local.install_whisper_model(
                model_id, progress_cb=status, cancel_event=self._cancel_event)
            message = f"Whisper model installed ({result['file']})."
            self._log("OK", "whisper-local", message)
            self._stage("whisper-local", "done", status="done", progress=1.0)
            self.emit("job_state", {
                "job": "whisper-local", "status": "done", "active_index": 0, "total": 1,
                "current_title": "", "stage": "done", "stage_label": STAGE_LABELS["done"],
                "progress": 1.0, "paused": False, "counts": {},
                "message": message,
                "whisper_status": whisper_local.whisper_status_payload(self.config),
            })
        except whisper_local.WhisperCancelledError as exc:
            self._log("WARN", "whisper-local", self._scrub(exc))
            self._stage("whisper-local", "cancelled", status="cancelled")
        except Exception as exc:
            self._log("ERROR", "whisper-local", self._scrub(exc))
            self._stage("whisper-local", "error", status="error")
        finally:
            self.job_controller.release("update")

    def cancel_whisper_download(self) -> dict[str, Any]:
        """Cancel an in-flight whisper binary/model download (ADR 0012)."""
        self._cancel_event.set()
        self._log("WARN", "whisper-local", "Cancellation requested")
        return self._ok({
            "cancelled": True,
            "active_job": self.job_controller.active_job,
        })

    def delete_whisper_model(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        model_id = self._bridge_text_arg(args, kwargs, "model_id", "model", "id")
        if not self.job_controller.try_acquire("update"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            deleted = whisper_local.delete_whisper_model(model_id)
            return self._ok({
                "deleted": bool(deleted),
                "model": whisper_local.canonical_model_file(model_id),
                "whisper_status": whisper_local.whisper_status_payload(self.config),
            })
        except Exception as exc:
            return self._settings_err(exc)
        finally:
            self.job_controller.release("update")

    def clear_archive(self) -> dict[str, Any]:
        try:
            ensure_layout()
            ARCHIVE_PATH.write_text("", encoding="utf-8")
            self._log("WARN", "archive", "Archive cleared")
            return self._ok({"archive_count": 0})
        except Exception as exc:
            return self._err(exc)

    # -- native shell / dialogs ---------------------------------------------
    def open_output_folder(self) -> dict[str, Any]:
        try:
            os.startfile(str(resolve_output_dir(self.config)))
            return self._ok({"path": str(resolve_output_dir(self.config))})
        except Exception as exc:
            return self._err(exc)

    def _allowed_shell_roots(self) -> list[Path]:
        """Configured Output/ plus any folder the user picked in this session."""
        roots: list[Path] = []
        try:
            roots.append(resolve_output_dir(self.config).resolve())
        except OSError:
            pass
        for root in self._allowed_read_roots:
            try:
                resolved = Path(root).resolve()
            except OSError:
                continue
            # A picked file authorises browsing its containing folder.
            roots.append(resolved.parent if resolved.is_file() else resolved)
        return roots

    def open_result_folder(self, path: str = "") -> dict[str, Any]:
        """Open the folder holding a finished job's result in Explorer."""
        try:
            raw = str(path or "").strip()
            candidate = Path(raw).resolve() if raw else resolve_output_dir(self.config).resolve()
            target = candidate.parent if candidate.is_file() else candidate
            if not target.is_dir():
                return self._err_code(f"Folder not found: {target}", "NOT_FOUND")
            roots = self._allowed_shell_roots()
            if not any(target == root or root in target.parents for root in roots):
                return self._err_code(
                    f"Refusing to open a folder outside the allowed output roots: {target}",
                    "PATH_DENIED",
                )
            os.startfile(str(target))
            return self._ok({"path": str(target)})
        except Exception as exc:
            return self._err(exc)

    def open_archive_file(self) -> dict[str, Any]:
        try:
            ensure_layout()
            os.startfile(str(ARCHIVE_PATH))
            return self._ok({"path": str(ARCHIVE_PATH)})
        except Exception as exc:
            return self._err(exc)

    def _validated_shell_path(self, path: str) -> Path:
        """Resolve a JS-supplied path and require it under an allowed root."""
        candidate = Path(str(path or "")).resolve()
        roots = self._allowed_shell_roots()
        if not any(candidate == root or root in candidate.parents for root in roots):
            raise PermissionError(
                f"Refusing to open a path outside the allowed output roots: {candidate}"
            )
        return candidate

    def open_path(self, path: str) -> dict[str, Any]:
        try:
            target = self._validated_shell_path(path)
            os.startfile(str(target))
            return self._ok({"path": str(target)})
        except Exception as exc:
            return self._err(exc)

    def reveal_in_explorer(self, path: str) -> dict[str, Any]:
        try:
            target = str(self._validated_shell_path(path))
            if os.name == "nt":
                subprocess.Popen(
                    ["explorer", f"/select,{target}"],
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                subprocess.Popen(["xdg-open", str(Path(target).parent)])
            return self._ok({"path": target})
        except Exception as exc:
            return self._err(exc)

    def open_external_url(self, url: str) -> dict[str, Any]:
        """Open only safe http(s) links in the default browser, never in WebView2.

        Generic by contract (library source links and Markdown links). The
        app-update flow only ever passes a ``release_url`` already validated
        against the GitHub repo allowlist in ``updater`` (ADR 0010 §1).
        """
        try:
            raw = str(url or "")
            candidate = raw.strip()
            if (
                not candidate
                or raw != candidate
                or any(ch.isspace() or ord(ch) < 0x20 for ch in candidate)
            ):
                return self._err(f"Refusing unsafe URL: {candidate}")
            parsed = urlparse(candidate)
            if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
                return self._err(f"Refusing non-http(s) URL: {candidate}")
            if parsed.username or parsed.password:
                return self._err(f"Refusing URL with embedded credentials: {candidate}")
            try:
                parsed.port
            except ValueError:
                return self._err(f"Refusing URL with an invalid port: {candidate}")
            opened = webbrowser.open(candidate)
            return self._ok({"opened": bool(opened), "url": candidate})
        except Exception as exc:
            return self._err(exc)

    def open_user_guide(self, lang: str | None = None) -> dict[str, Any]:
        """Open the offline User Guide HTML for the active UI language."""
        try:
            requested = str(lang or "").strip().lower()
            if requested in USER_GUIDE_LANGUAGES:
                normalized = requested
            else:
                normalized = normalize_user_guide_lang(
                    load_config()[0].get("ui_language")
                )
            resolved = resolve_user_guide_path(normalized)
            if resolved is None:
                return self._err_code(
                    "User Guide file not found.", "USER_GUIDE_NOT_FOUND"
                )
            try:
                opened = webbrowser.open(resolved.as_uri())
            except Exception as exc:
                return self._err_code(
                    f"Could not open the User Guide: {exc}",
                    "USER_GUIDE_OPEN_FAILED",
                )
            if not opened:
                return self._err_code(
                    "Could not open the User Guide in the default browser.",
                    "USER_GUIDE_OPEN_FAILED",
                )
            return self._ok({"path": str(resolved), "lang": normalized})
        except Exception as exc:
            return self._err(exc)

    def read_clipboard(self) -> dict[str, Any]:
        """Read the Windows clipboard without tkinter (Win32 ctypes fallback)."""
        if os.name != "nt":
            return self._err("Clipboard reading is only available on Windows")
        try:
            import ctypes
            from ctypes import wintypes

            CF_UNICODETEXT = 13
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            user32.OpenClipboard.argtypes = [wintypes.HWND]
            user32.OpenClipboard.restype = wintypes.BOOL
            user32.GetClipboardData.argtypes = [wintypes.UINT]
            user32.GetClipboardData.restype = wintypes.HANDLE
            kernel32.GlobalLock.argtypes = [wintypes.HANDLE]
            kernel32.GlobalLock.restype = ctypes.c_void_p
            kernel32.GlobalUnlock.argtypes = [wintypes.HANDLE]

            if not user32.OpenClipboard(None):
                raise OSError("Could not open the Windows clipboard")
            try:
                handle = user32.GetClipboardData(CF_UNICODETEXT)
                if not handle:
                    return self._ok({"text": ""})
                pointer = kernel32.GlobalLock(handle)
                if not pointer:
                    raise OSError("Could not lock the clipboard data")
                try:
                    text = ctypes.wstring_at(pointer)
                finally:
                    kernel32.GlobalUnlock(handle)
                return self._ok({"text": text})
            finally:
                user32.CloseClipboard()
        except Exception as exc:
            return self._err(exc)

    @staticmethod
    def _first(value: Any) -> Any:
        if isinstance(value, (list, tuple)):
            return value[0] if value else None
        return value

    @staticmethod
    def _dialog_type(*, folder: bool = False, save: bool = False) -> Any:
        """Resolve the pywebview 6 FileDialog enum with a safe legacy fallback."""
        try:
            import webview

            enum = getattr(webview, "FileDialog", None)
            if enum is not None:
                if folder:
                    return enum.FOLDER
                return enum.SAVE if save else enum.OPEN
            if folder:
                return getattr(webview, "FOLDER_DIALOG", 20)
            return getattr(webview, "SAVE_DIALOG", 30) if save else getattr(webview, "OPEN_DIALOG", 10)
        except Exception:
            return 20 if folder else 30 if save else 10

    @staticmethod
    def _file_types(kind: str, folder: bool) -> tuple[str, ...]:
        if folder:
            return ()
        if kind == "json":
            return ("JSON Preset Packs (*.json)",)
        if kind == "url_txt":
            return ("Text files (*.txt)",)
        if kind == "cookies":
            return ("Cookies (*.txt)", "All files (*.*)")
        if kind == "transcripts":
            return ("Markdown transcripts (*.md)", "All files (*.*)")
        if kind == "media":
            return (
                "Audio and Video (*.mp4;*.mkv;*.webm;*.mov;*.m4a;*.mp3;*.wav;*.ogg;*.opus;*.flac)",
                "All files (*.*)",
            )
        return ("All files (*.*)",)

    def _dialog(
        self,
        kind: str,
        *,
        multiple: bool = False,
        folder: bool = False,
        save: bool = False,
        save_filename: str = "",
    ) -> Any:
        if self._dialog_handler is not None:
            return self._dialog_handler(kind)
        if self._window is None:
            return None
        try:
            options: dict[str, Any] = {"file_types": self._file_types(kind, folder)}
            if save:
                options["save_filename"] = save_filename
            else:
                options["allow_multiple"] = multiple
            result = self._window.create_file_dialog(
                self._dialog_type(folder=folder, save=save),
                **options,
            )
            return result
        except Exception:
            return None

    def pick_url_txt_file(self) -> dict[str, Any]:
        try:
            selected = self._dialog("url_txt")
            path = self._first(selected)
            return self._ok({"path": str(path) if path else None})
        except Exception as exc:
            return self._err(exc)

    def pick_cookies_file(self) -> dict[str, Any]:
        try:
            selected = self._dialog("cookies")
            path = self._first(selected)
            return self._ok({"path": str(path) if path else None})
        except Exception as exc:
            return self._err(exc)

    # -- meeting & local media intake (v1.8.0 Stage 3, ADR 0011) -------------
    def pick_media_file(self) -> dict[str, Any]:
        """Native OS picker for one meeting/media file (PyWebView dialog)."""
        try:
            selected = self._dialog("media")
            path = self._first(selected)
            if not path:
                return self._ok(None)
            return self._ok(meeting_intake.validate_media_file(path))
        except Exception as exc:
            return self._err(exc)

    def start_media_job(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Start a meeting/local-media transcription under the single-job lock."""
        if not isinstance(payload, dict):
            return self._err("Media job payload must be an object")
        if not self.job_controller.try_acquire("media"):
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            info = meeting_intake.validate_media_file(payload.get("file_path") or "")
            mode = meeting_intake.resolve_mode(payload.get("mode") or "meeting")
            title = meeting_intake.clean_title(payload.get("title") or info["title"])
            participants = ", ".join(
                prompt_manager.normalize_participants(payload.get("participants"))
            )
            preset_id = str(payload.get("preset_id") or "").strip()
            if not preset_id:
                preset_id = (
                    "meeting_mom"
                    if mode == "meeting"
                    else str(self.config.get("ai_selected_preset") or "exhaustive")
                )
            auto_summarize = payload.get("auto_summarize", True)
            if isinstance(auto_summarize, str):
                auto_summarize = auto_summarize.strip().lower() in {
                    "1", "true", "yes", "on",
                }
            else:
                auto_summarize = bool(auto_summarize)
            plan = meeting_intake.media_output_plan(
                resolve_output_dir(self.config), mode, title
            )
            title = plan["safe_title"]
            config = dict(self.config)
            self._cancel_event.clear()
            self._pause_event.clear()
            self._stage("media", "extracting_audio", total=1, active_index=1,
                        current_title=title, progress=0.0)
            self._spawn(lambda: self._run_media(
                info=info, mode=mode, title=title, participants=participants,
                preset_id=preset_id, auto_summarize=auto_summarize, config=config,
            ))
            return self._ok({
                "started": True,
                "title": title,
                "mode": mode,
                "document_dir": str(plan["document_dir"]),
            })
        except Exception as exc:
            self.job_controller.release("media")
            return self._err(exc)

    def _run_media(
        self,
        *,
        info: dict[str, Any],
        mode: str,
        title: str,
        participants: str,
        preset_id: str,
        auto_summarize: bool,
        config: dict[str, Any],
    ) -> None:
        counts = {"success": 0, "skipped": 0, "failed": 0, "cancelled": 0}

        def on_progress(message: str) -> None:
            text = str(message or "")
            stage = next(
                (name for prefix, name in MEDIA_STAGE_PREFIXES
                 if text.startswith(prefix)),
                "",
            )
            if stage:
                self._stage("media", stage, total=1, active_index=1,
                            current_title=title, progress=0.4, counts=counts)
            level = "AI" if stage in ("summarizing", "exporting_pdf") else "STT"
            self._log(level, "media", text)

        try:
            outcome = run_media_pipeline(
                info["path"],
                config,
                mode=mode,
                title=title,
                participants=participants,
                preset_id=preset_id,
                auto_summarize=auto_summarize,
                progress_cb=on_progress,
                log_cb=lambda msg: self._log(
                    "WARN" if str(msg).startswith("[WARN]") else "media", "media", msg
                ),
                cancel_event=self._cancel_event,
            )
            for warning in outcome.warnings:
                self._log("WARN", "media", warning)
            if outcome.ok and outcome.transcript_path:
                counts["success"] = 1
                self._log("OK", "media", f"Saved: {Path(outcome.transcript_path).name}")
                if outcome.summary_path:
                    self._log(
                        "OK", "media", f"Summary: {Path(outcome.summary_path).name}"
                    )
            elif self._cancel_event.is_set():
                counts["cancelled"] = 1
            else:
                counts["failed"] = 1
                self._log("WARN", "media", outcome.message or "Media job failed")
            final = "cancelled" if self._cancel_event.is_set() else (
                "done" if outcome.ok else "error"
            )
            extra: dict[str, str] = {}
            if final == "done" and outcome.document_dir:
                extra["result_dir"] = str(Path(outcome.document_dir).resolve())
                if outcome.transcript_path and outcome.document_dir:
                    extra["result_path"] = str(Path(outcome.transcript_path).resolve())
            self._stage("media", final, status=final, total=1, active_index=1,
                        current_title=title, progress=1.0 if final == "done" else 0.0,
                        counts=counts,
                        token_usage=_token_usage_payload([
                            library_index.read_usage_metadata(outcome.summary_path)
                            if outcome.summary_path else None
                        ]) if final == "done" else None,
                        **extra)
        except Exception as exc:
            counts["failed"] = 1
            self._log("ERROR", "media", self._scrub(exc))
            self._stage("media", "error", status="error", total=1, active_index=1,
                        current_title=title, counts=counts)
        finally:
            self.job_controller.release("media")
            self.emit("library_updated", {"reason": "media"})

    def pick_transcript_files(self) -> dict[str, Any]:
        try:
            selected = self._dialog("transcripts", multiple=True)
            paths = [str(Path(item).resolve()) for item in (selected or [])]
            # Exact selected files only: a picked file is readable, its unpicked
            # siblings are not unless the user also picks their folder.
            self._allowed_read_roots.update(Path(item) for item in paths)
            return self._ok({"paths": paths})
        except Exception as exc:
            return self._err(exc)

    def pick_transcript_folder(self) -> dict[str, Any]:
        try:
            selected = self._dialog("transcript_folder", folder=True)
            path = self._first(selected)
            if path:
                resolved = Path(path).resolve()
                self._allowed_read_roots.add(resolved)
                return self._ok({"path": str(resolved)})
            return self._ok({"path": None})
        except Exception as exc:
            return self._err(exc)

    # -- live recorder (Phase C, ADR 0013 §7–§8) ----------------------------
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

    # -- lifecycle -----------------------------------------------------------
    def set_window(self, window: Any) -> None:
        self._window = window

    def shutdown(self) -> None:
        """Cancel every worker cleanly; never call back into JS while closing."""
        self._closed = True
        self._cancel_event.set()
        self._ai_cancel_event.set()
        try:
            engine.cancel()
        except Exception:
            pass
        try:
            # Finalize an active recording so closing the window mid-meeting
            # leaves a recoverable session (ADR 0013 §7).
            self.recorder.shutdown(timeout_sec=5.0)
        except Exception:
            pass
