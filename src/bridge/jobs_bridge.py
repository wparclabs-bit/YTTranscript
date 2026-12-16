"""Download/summary/meta-summary job pipelines (M2.1)."""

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

class JobsBridge:
    """JobsBridge mixin — composed onto UiBridge (src/ui_bridge.py)."""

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
                        # M2.3: body size for the zero-round-trip pre-flight
                        # context estimate in Manual Summarize.
                        "char_count": len(parsed.body_text or ""),
                    })
                except Exception:
                    items.append({"path": str(path.resolve()), "title": path.stem,
                                  "channel": path.parent.name, "date": "", "char_count": 0})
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
            # M2.3: with no explicit prompt preset from the caller, honor the
            # active saved model's paired prompt preset when it still exists
            # (explicit selections — including manual changes after a
            # switcher auto-apply — always win; summarizer re-checks too).
            if not str(preset_id or "").strip():
                _saved = config_manager.active_saved_model(
                    config, ai_selection[0], ai_selection[1]
                )
                _paired = str((_saved or {}).get("prompt_preset_id") or "").strip()
                if _paired and prompt_manager.get_preset(_paired):
                    preset_id = _paired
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
            # M2.3 stage advisory: name the active saved-preset overrides
            # (non-secret tuning values) that summarizer will apply.
            _selection = ai_selection or self._current_selection(config)
            _saved = config_manager.active_saved_model(config, _selection[0], _selection[1])
            if _saved:
                _parts = [
                    f"{field}={_saved[field]}"
                    for field in config_manager.SAVED_MODEL_OVERRIDE_FIELDS
                    if _saved.get(field) is not None
                ]
                if _parts:
                    self._log(
                        "AI", "summary",
                        "Saved model preset overrides active: " + ", ".join(_parts) + ".",
                    )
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
