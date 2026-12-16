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

# M2.1: domain mixins live in src/bridge/. UiBridge composes them so
# PyWebView reflection (public methods on the js_api object) is unchanged.
from bridge.ai_bridge import AiBridge
from bridge.core import CoreBridge, MEDIA_STAGE_PREFIXES, STAGE_LABELS, _token_usage_payload
from bridge.jobs_bridge import JobsBridge
from bridge.library_bridge import LibraryBridge, SVG_ROOT_SIZE_RE
from bridge.media_bridge import MediaBridge
from bridge.recorder_bridge import RecorderBridge
from bridge.settings_bridge import (
    USER_GUIDE_LANGUAGES,
    SettingsBridge,
    normalize_user_guide_lang,
    resolve_user_guide_path,
)
from bridge.watchlist_bridge import WatchlistBridge


class UiBridge(
    CoreBridge,
    SettingsBridge,
    AiBridge,
    JobsBridge,
    LibraryBridge,
    MediaBridge,
    WatchlistBridge,
    RecorderBridge,
):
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
