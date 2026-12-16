"""Watched channels/playlists handlers (M2.1)."""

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

class WatchlistBridge:
    """WatchlistBridge mixin — composed onto UiBridge (src/ui_bridge.py)."""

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
