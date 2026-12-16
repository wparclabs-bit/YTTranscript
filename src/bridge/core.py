"""Shared envelope/scrub/bootstrap core (M2.1 split of UiBridge)."""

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


class CoreBridge:
    """CoreBridge mixin — composed onto UiBridge (src/ui_bridge.py)."""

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
        saved = config_manager.save_config(dict(self.config))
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
