"""STT settings/keys, local Whisper, media intake (M2.1)."""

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

class MediaBridge:
    """MediaBridge mixin — composed onto UiBridge (src/ui_bridge.py)."""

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

    @staticmethod
    def _bridge_text_arg(args: Any, kwargs: Any, *keys: str, fallback: str = "") -> str:
        if args and str(args[0] or "").strip():
            return str(args[0]).strip()
        for key in keys:
            if str((kwargs or {}).get(key) or "").strip():
                return str(kwargs[key]).strip()
        return fallback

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
