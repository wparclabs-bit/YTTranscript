"""Settings, language, app/engine updates, shell dialogs (M2.1)."""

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


from bridge.core import STAGE_LABELS, _token_usage_payload

class SettingsBridge:
    """SettingsBridge mixin — composed onto UiBridge (src/ui_bridge.py)."""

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
            saved = config_manager.save_config(merged)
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

    def clear_archive(self) -> dict[str, Any]:
        try:
            ensure_layout()
            ARCHIVE_PATH.write_text("", encoding="utf-8")
            self._log("WARN", "archive", "Archive cleared")
            return self._ok({"archive_count": 0})
        except Exception as exc:
            return self._err(exc)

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
                    config_manager.load_config()[0].get("ui_language")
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
