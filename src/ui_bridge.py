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
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import diagram_dispatcher
import exporters
import flowchart_render
import flowchart_spec
import html_exporter
import library_index
import pdf_exporter
import prompt_manager
import summarizer
import updater
import ytdlp_engine as engine
from caption_parser import build_paragraphs, parse_caption_file
from config_manager import (
    ARCHIVE_PATH,
    atomic_write_text,
    ensure_layout,
    load_config,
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
from orchestration import (
    JobController,
    effective_custom_prompt,
    post_download_window,
    run_post_download_ai,
    scrub,
)
from secret_safety import sanitize

STAGE_LABELS = {
    "resolving": "Resolving queue",
    "downloading": "Downloading captions",
    "parsing": "Building transcript",
    "summarizing": "Summarizing",
    "exporting_pdf": "Exporting PDF",
    "exporting_html": "Exporting HTML",
    "exporting_bundle": "Exporting bundle",
    "cooldown": "Anti-429 cooldown",
    "done": "Done",
    "cancelled": "Cancelled",
    "error": "Error",
}

SVG_ROOT_SIZE_RE = re.compile(r'<svg\b[^>]*\bwidth="([0-9.]+)"[^>]*\bheight="([0-9.]+)"')


class UiBridge:
    """JS-facing API object passed to ``webview.create_window(js_api=...)``."""

    VERSION = "1.5.1"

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
    ) -> None:
        self.config: dict[str, Any] = dict(config) if config is not None else load_config()[0]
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
        self._threads: list[Any] = []
        self._allowed_read_roots: set[Path] = set()
        self.events: list[dict[str, Any]] = []

    # -- envelopes / events --------------------------------------------------
    def _scrub(self, value: Any) -> str:
        return sanitize(value, str(self.config.get("ai_api_key") or ""))

    @staticmethod
    def _ok(data: Any = None) -> dict[str, Any]:
        return {"ok": True, "data": data}

    def _err(self, error: Any) -> dict[str, Any]:
        return {"ok": False, "error": self._scrub(error)}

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
    def get_bootstrap(self) -> dict[str, Any]:
        try:
            version = updater.local_version()
        except Exception as exc:
            version = f"unavailable ({self._scrub(exc)})"
        return self._ok({
            "version": self.VERSION,
            "ytdlp_version": version,
            "config": dict(self.config),
            "presets": prompt_manager.load_presets(),
            "archive_count": len(read_archive()),
            "active_job": self.job_controller.active_job,
            "output_dir": str(resolve_output_dir(self.config)),
        })

    def save_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            return self._err("Settings patch must be an object")
        try:
            merged = dict(self.config)
            merged.update(patch)
            saved = save_config(merged)
            self.config = dict(saved)
            return self._ok({"config": saved})
        except Exception as exc:
            return self._err(exc)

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
            return self._err(f"Another job is active ({self.job_controller.active_job})")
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
                        record_error(reason, video_id=video_id)
                        counts["skipped"] += 1
                        self._log("WARN", "download", f"Skipped {video_id}: {reason}")
                        continue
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
                        run_post_download_ai(
                            saved_path, config,
                            preset_key=config.get("ai_selected_preset"),
                            progress_cb=lambda msg: self._log("AI", "summary", msg),
                            log_cb=lambda msg: self._log("WARN" if str(msg).startswith("[WARN]") else "AI", "summary", msg),
                            cancel_event=self._cancel_event,
                            on_summary=lambda path: produced.append(str(path)),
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
            self._stage("download", final, status=final, total=total,
                        progress=1.0 if final == "done" else 0.0, counts=counts, **extra)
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
            return self._err(f"Another job is active ({self.job_controller.active_job})")
        try:
            config = dict(self.config)
            config["ai_export_pdf"] = bool(export_pdf)
            config = save_config(config)
            self.config = dict(config)
            preset = prompt_manager.get_preset(preset_id)
            saved_prompt = preset["system_prompt"] if preset else ""
            unsaved = effective_custom_prompt(custom_prompt_text or "", saved_prompt)
            self._ai_cancel_event.clear()
            self._stage("summary", "summarizing", total=len(paths or []))
            self._spawn(lambda: self._run_summary(
                list(paths or []), config, preset_id, unsaved, bool(overwrite), bool(export_pdf)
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
            final = "cancelled" if self._ai_cancel_event.is_set() else "done"
            extra = self._result_location(produced) if final == "done" else {}
            self._stage("summary", final, status=final, total=len(results),
                        progress=1.0 if final == "done" else 0.0, counts=counts, **extra)
        except Exception as exc:
            self._log("ERROR", "summary", self._scrub(exc))
            self._stage("summary", "error", status="error", counts=counts)
        finally:
            self.job_controller.release("summary")
            self.emit("library_updated", {"reason": "summary"})

    def export_single_pdf(self, md_path: str) -> dict[str, Any]:
        """Start a one-file PDF re-export in the background under the job lock."""
        if not self.job_controller.try_acquire("summary"):
            return self._err(f"Another job is active ({self.job_controller.active_job})")
        path = Path(md_path)
        if not path.is_file():
            self.job_controller.release("summary")
            return self._err(f"Markdown not found: {path}")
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
            return self._err(f"Another job is active ({self.job_controller.active_job})")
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
            return self._err(f"Another job is active ({self.job_controller.active_job})")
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
            return self._err(exc)

    def reset_preset(self, preset_id: str) -> dict[str, Any]:
        try:
            presets = prompt_manager.reset_preset(preset_id)
            preset = next((item for item in presets if item["id"] == preset_id), None)
            return self._ok({"preset": preset, "presets": presets})
        except Exception as exc:
            return self._err(exc)

    def reset_all_presets(self) -> dict[str, Any]:
        try:
            presets = prompt_manager.reset_all_presets()
            return self._ok({"presets": presets})
        except Exception as exc:
            return self._err(exc)

    # -- library -------------------------------------------------------------
    def get_library(self, query: str = "", channel: str = "") -> dict[str, Any]:
        try:
            return self._ok(library_index.scan_library(self.config, query=query, channel=channel))
        except Exception as exc:
            return self._err(exc)

    def read_library_document(self, path: str) -> dict[str, Any]:
        try:
            text = library_index.read_document(
                path,
                config=self.config,
                allowed_roots=self._allowed_read_roots,
            )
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
            return self._err(exc)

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
    def test_ai_connection(self, base_url: str, api_key: str, model: str) -> dict[str, Any]:
        if self.job_controller.is_active():
            return self._err(f"Another job is active ({self.job_controller.active_job})")
        try:
            result = summarizer.test_connection(base_url, api_key, model)
            safe_config = dict(self.config, ai_api_key=api_key)
            return self._ok({
                "ok": bool(result.ok),
                "message": scrub(result.message, safe_config),
                "status_code": result.status_code,
            })
        except Exception as exc:
            return self._err(exc)

    def fetch_ai_models(self, base_url: str, api_key: str) -> dict[str, Any]:
        if self.job_controller.is_active():
            return self._err(f"Another job is active ({self.job_controller.active_job})")
        try:
            result = summarizer.fetch_models(base_url, api_key)
            safe_config = dict(self.config, ai_api_key=api_key)
            return self._ok({
                "ok": bool(result.ok),
                "models": list(result.models),
                "message": scrub(result.message, safe_config),
                "status_code": result.status_code,
            })
        except Exception as exc:
            return self._err(exc)

    def update_ytdlp(self) -> dict[str, Any]:
        if not self.job_controller.try_acquire("update"):
            return self._err(f"Another job is active ({self.job_controller.active_job})")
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
                return self._err(f"Folder not found: {target}")
            roots = self._allowed_shell_roots()
            if not any(target == root or root in target.parents for root in roots):
                return self._err(
                    f"Refusing to open a folder outside the allowed output roots: {target}"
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
        """Open only http(s) links in the default browser, never inside WebView2."""
        try:
            candidate = str(url or "").strip()
            parsed = urlparse(candidate)
            if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
                return self._err(f"Refusing non-http(s) URL: {candidate}")
            opened = webbrowser.open(candidate)
            return self._ok({"opened": bool(opened), "url": candidate})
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
    def _dialog_type(*, folder: bool = False) -> Any:
        """Resolve the pywebview 6 FileDialog enum with a safe legacy fallback."""
        try:
            import webview

            enum = getattr(webview, "FileDialog", None)
            if enum is not None:
                return enum.FOLDER if folder else enum.OPEN
            return getattr(webview, "FOLDER_DIALOG", 20) if folder else getattr(webview, "OPEN_DIALOG", 10)
        except Exception:
            return 20 if folder else 10

    @staticmethod
    def _file_types(kind: str, folder: bool) -> tuple[str, ...]:
        if folder:
            return ()
        if kind == "url_txt":
            return ("Text files (*.txt)",)
        if kind == "cookies":
            return ("Cookies (*.txt)", "All files (*.*)")
        if kind == "transcripts":
            return ("Markdown transcripts (*.md)", "All files (*.*)")
        return ("All files (*.*)",)

    def _dialog(self, kind: str, *, multiple: bool = False, folder: bool = False) -> Any:
        if self._dialog_handler is not None:
            return self._dialog_handler(kind)
        if self._window is None:
            return None
        try:
            result = self._window.create_file_dialog(
                self._dialog_type(folder=folder),
                allow_multiple=multiple,
                file_types=self._file_types(kind, folder),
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
