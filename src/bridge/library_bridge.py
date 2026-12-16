"""Library access + PDF/HTML/Obsidian/Notion/diagram exports (M2.1)."""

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

SVG_ROOT_SIZE_RE = re.compile(r'<svg\b[^>]*\bwidth="([0-9.]+)"[^>]*\bheight="([0-9.]+)"')

from bridge.core import STAGE_LABELS, _token_usage_payload

class LibraryBridge:
    """LibraryBridge mixin — composed onto UiBridge (src/ui_bridge.py)."""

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
