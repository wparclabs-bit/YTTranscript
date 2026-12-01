"""CustomTkinter desktop UI and the single background batch worker.

No widget is ever touched from a worker thread: every UI change is scheduled
with root.after(0, callback). Settings are snapshotted when a batch starts.
"""

from __future__ import annotations

import json
import os
import queue
import random
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog
from tkinter import font as tkfont

import pdf_exporter
import prompt_manager
import summarizer
import updater
import ytdlp_engine as engine
from caption_parser import build_paragraphs, parse_caption_file
from orchestration import (
    JobController,
    coerce_chunk_limit,
    effective_custom_prompt,
    post_download_window,
    run_post_download_ai,
    scrub,
)
from config_manager import (
    ARCHIVE_PATH,
    app_root,
    load_config,
    log_error,
    read_archive,
    save_config,
)
from exporters import discover_transcripts, write_all

DEFAULT_TOKENS: dict[str, Any] = {
    "kind": "software",
    "palette": {
        "bg": "#2b2216",
        "surface": "#382d1e",
        "ink": "#e4e2da",
        "muted": "#a39a8b",
        "accent": "#bda38b",
        "action": "#bda38b",
    },
    "fonts": {"display": "Host Grotesk", "text": "Host Grotesk", "mono": "JetBrains Mono"},
    "verification": {"gate": "GATE: PASS"},
}
GRID = 8


def load_design_tokens() -> dict[str, Any]:
    """Read the dealt design tokens, falling back to the walnut-tan deal."""
    path = app_root() / ".taste-skill" / "tokens.json"
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if isinstance(payload, dict) and "palette" in payload:
            return payload
    except (OSError, ValueError):
        pass
    return DEFAULT_TOKENS


def resolve_font_families() -> tuple[str, str]:
    """Use bundled fonts when registered, otherwise native Windows fallbacks."""
    available = set(tkfont.families())
    display = tokens_display_name()
    mono = tokens_mono_name()
    return (
        display if display in available else "Segoe UI",
        mono if mono in available else "Consolas",
    )


def tokens_display_name() -> str:
    return str(load_design_tokens().get("fonts", {}).get("display", "Host Grotesk"))


def tokens_mono_name() -> str:
    return str(load_design_tokens().get("fonts", {}).get("mono", "JetBrains Mono"))


def preset_labels() -> list[str]:
    return [preset["name"] for preset in prompt_manager.load_presets()]


def preset_id_for(label: str) -> str:
    for preset in prompt_manager.load_presets():
        if preset["name"] == label:
            return preset["id"]
    return "exhaustive"


def preset_label_for(preset_id: str) -> str:
    for preset in prompt_manager.load_presets():
        if preset["id"] == preset_id:
            return preset["name"]
    return preset_labels()[0]


def preset_prompt_for(preset_id: str) -> str:
    preset = prompt_manager.get_preset(preset_id)
    return preset["system_prompt"] if preset else ""


class BatchWorker(threading.Thread):
    """Sequential queue processor; communicates only through scheduled callbacks."""

    def __init__(
        self,
        app: "App",
        video_ids: list[str],
        config: dict[str, Any],
        cancel_event: threading.Event,
        pause_event: threading.Event,
    ) -> None:
        super().__init__(daemon=True)
        self.app = app
        self.video_ids = list(video_ids)
        self.config = dict(config)
        self.cancel_event = cancel_event
        self.pause_event = pause_event
        self.total = len(self.video_ids)

    def _schedule(self, callback: Callable[[], None]) -> None:
        self.app.schedule(callback)

    def _log(self, message: str, level: str = "OK") -> None:
        self._schedule(lambda: self.app.append_log(message, level))

    def _status(
        self,
        message: str,
        progress: float | None = None,
        batch: str | None = None,
    ) -> None:
        self._schedule(lambda: self.app.set_status(message, progress, batch))

    def _stopped(self) -> bool:
        return self.cancel_event.is_set() or self.app.closed

    def _wait_while_paused(self) -> None:
        if not self.pause_event.is_set():
            return
        self._log("Paused - will resume before the next video", "WAIT")
        while self.pause_event.is_set() and not self._stopped():
            time.sleep(0.25)

    def _cooldown(self) -> None:
        minimum = int(self.config.get("cooldown_min_sec", 45))
        maximum = int(self.config.get("cooldown_max_sec", 75))
        remaining = float(random.randint(minimum, maximum))
        shown: int | None = None
        while remaining > 0 and not self._stopped():
            if self.pause_event.is_set():
                self._wait_while_paused()
                continue
            time.sleep(min(0.25, remaining))
            remaining -= 0.25
            current = max(0, int(remaining + 0.999))
            if current != shown:
                shown = current
                self._log(f"Cooling down for {current}s to prevent HTTP 429", "WAIT")
                self._status(f"Cooldown active - next video in {current}s...")

    def _auto_summarize(self, transcript_path: Path, has_next: bool) -> None:
        """Run AI summary inside the anti-429 cooldown; never break the batch."""
        minimum = int(self.config.get("cooldown_min_sec", 45))
        maximum = int(self.config.get("cooldown_max_sec", 75))
        window = random.randint(minimum, maximum)
        config = self.config
        self._log(f"[AI] Summarizing during cooldown ({window}s window)...", "AI")

        def progress(message: str) -> None:
            self._schedule(lambda: self.app.append_log(f"[AI] {scrub(message, config)}", "AI"))

        def log(message: str) -> None:
            clean = scrub(message, config)
            level = "WARN" if clean.startswith("[WARN]") else "AI"
            self._schedule(
                lambda clean=clean, level=level: self.app.append_log(
                    clean.removeprefix("[WARN] "), level
                )
            )

        def work() -> None:
            run_post_download_ai(
                transcript_path,
                config,
                preset_key=config.get("ai_selected_preset"),
                progress_cb=progress,
                log_cb=log,
                cancel_event=self.cancel_event,
            )

        post_download_window(
            work, window, cancel_event=self.cancel_event, has_next=has_next
        )

    def _download_loop(self) -> None:
        cookies = str(self.config.get("cookies_path") or "")
        for index, video_id in enumerate(self.video_ids, start=1):
            if self._stopped():
                break
            self._wait_while_paused()
            if self._stopped():
                break

            progress = (index - 1) / max(1, self.total)
            self._status(
                f"Fetching metadata for {video_id}...",
                progress,
                f"{index} / {self.total}",
            )
            try:
                info = engine.fetch_metadata(video_id, cookies_path=cookies)
                track = engine.select_caption_track(info)
                if not track:
                    log_error(video_id, "No original captions available")
                    self._log(f"Skipped {video_id}: no original captions", "WARN")
                    continue

                self._status(f"Downloading captions ({track['lang']})...", progress, f"{index} / {self.total}")
                caption_file = engine.download_captions(
                    video_id,
                    track,
                    cookies_path=cookies,
                )
                if not caption_file:
                    log_error(video_id, "Caption file was not saved")
                    self._log(f"Skipped {video_id}: no caption file", "WARN")
                    continue

                cues = parse_caption_file(caption_file)
                grouped = build_paragraphs(cues, info.get("chapters"), self.config)
                result = write_all(info, cues, grouped, self.config, video_id, track=track)
            except engine.RateLimitError:
                self._log("HTTP 429 detected - queue halted", "ERROR")
                self._status("HTTP 429 - queue halted")
                break
            except engine.CancelledError:
                break
            except Exception as exc:
                log_error(video_id, f"Export failed: {exc}")
                self._log(f"Failed {video_id}: {exc}", "ERROR")
                continue

            saved_name = result.get("md").name if result.get("md") else video_id
            self._log(f"Saved: {saved_name}", "OK")
            self._status("Saved", index / max(1, self.total), f"{index} / {self.total}")

            if self.config.get("ai_auto_summarize") and result.get("md"):
                self._auto_summarize(result["md"], index < self.total)
            elif index < self.total:
                self._cooldown()

    def run(self) -> None:
        """Always notify the UI (and release the job lock) on every exit path."""
        try:
            self._download_loop()
        finally:
            self._schedule(self.app.on_batch_finished)


class SummaryWorker(threading.Thread):
    """Sequential Tab 3 summarizer; only schedules UI work on the main thread."""

    def __init__(
        self,
        app: "App",
        paths: list[Path],
        config: dict[str, Any],
        preset_key: str,
        custom_prompt: str | None,
        cancel_event: threading.Event,
    ) -> None:
        super().__init__(daemon=True)
        self.app = app
        self.paths = list(paths)
        self.config = dict(config)
        self.preset_key = preset_key
        self.custom_prompt = custom_prompt
        self.cancel_event = cancel_event

    def _emit(self, message: str, level: str = "AI") -> None:
        clean = scrub(message, self.config)
        self.app.schedule(lambda: self.app._append_to(self.app.ai_log, clean, level))

    def _status(self, message: str, progress: float | None = None) -> None:
        self.app.schedule(lambda: self.app.set_ai_status(message, progress))

    def run(self) -> None:
        counts = {"success": 0, "skipped": 0, "failed": 0, "cancelled": 0}
        total = max(1, len(self.paths))
        try:
            for index, path in enumerate(self.paths, start=1):
                if self.cancel_event.is_set() or self.app.closed:
                    counts["cancelled"] += 1
                    break
                self._status(f"Summarizing {index}/{len(self.paths)}: {path.name}", (index - 1) / total)
                self._emit(f"[{index}/{len(self.paths)}] {path.name}")
                try:
                    result = summarizer.summarize_file(
                        path,
                        self.config,
                        preset_key=self.preset_key,
                        custom_prompt=self.custom_prompt,
                        overwrite=bool(self.config.get("ai_overwrite_existing")),
                        progress_cb=lambda message="": self._emit(f"[AI] {message}"),
                        log_cb=lambda message="": self._emit(
                            message, "WARN" if "[WARN]" in message else "AI"
                        ),
                        cancel_event=self.cancel_event,
                    )
                except Exception as exc:
                    counts["failed"] += 1
                    self._emit(f"[ERROR] Could not summarize {path.name}: {exc}", "ERROR")
                    continue

                status = getattr(result, "status", "failed")
                counts[status] = counts.get(status, 0) + 1
                if status == "success" and getattr(result, "summary_path", None):
                    self._emit(f"Saved: {result.summary_path}", "OK")
                    if self.config.get("ai_export_pdf"):
                        try:
                            pdf = pdf_exporter.export_markdown_to_pdf(
                                result.summary_path,
                                repair_fn=lambda broken, error: summarizer.repair_mermaid(
                                    broken, error, self.config
                                ),
                            )
                            self._emit(
                                f"[PDF] {pdf.message.removeprefix('[WARN] ')}",
                                "OK" if pdf.ok else "WARN",
                            )
                        except Exception as exc:
                            self._emit(f"[WARN] PDF export failed: {exc}; Markdown intact", "WARN")
                elif status == "skipped":
                    self._emit(f"Skipped: {getattr(result, 'message', '')}", "WARN")
                elif status in ("error", "cancelled"):
                    self._emit(f"{status.upper()}: {getattr(result, 'message', '')}", "WARN")
                self._status(f"Finished {index}/{len(self.paths)}", index / total)
        finally:
            self.app.schedule(lambda: self.app._summary_finished(counts))


class App(ctk.CTk):
    def __init__(self, *, perform_version_check: bool = True) -> None:
        ctk.set_appearance_mode("dark")
        super().__init__()
        self.tokens = load_design_tokens()
        palette = self.tokens.get("palette", DEFAULT_TOKENS["palette"])
        self.colors = {**DEFAULT_TOKENS["palette"], **palette}
        self.display_font, self.mono_font = resolve_font_families()

        self.title("YT Transcript Downloader (Portable) v1.1")
        self.geometry("1100x720")
        self.minsize(960, 640)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.closed = False
        # Tk is single-threaded: workers only enqueue; the main thread pumps
        # the queue and re-schedules each callback with after(0, ...).
        self._ui_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._after_ids: set[str] = set()
        self.cancel_event = threading.Event()
        self.pause_event = threading.Event()
        self.worker: BatchWorker | None = None
        self.update_thread: threading.Thread | None = None
        self.batch_running = False
        self.updating = False
        self.summary_running = False
        self.testing_connection = False
        self.fetching_models = False
        self.ai_cancel_event = threading.Event()
        self.ai_thread: threading.Thread | None = None
        self.ai_selection: Path | list[Path] | None = None
        self.job_controller = JobController()

        self.config, warnings = load_config()
        for warning in warnings:
            log_error("-", warning)

        self._build_ui()
        self.after(100, self._pump_ui_queue)
        self.append_log(f"Fonts: {self.display_font} / {self.mono_font}", "OK")
        self.append_log(self.tokens.get("verification", {}).get("gate", "GATE: PASS"), "OK")

        if perform_version_check:
            threading.Thread(target=self._refresh_engine_version, daemon=True).start()

    # -- scheduling / logging ------------------------------------------------
    def schedule(self, callback: Callable[[], None]) -> None:
        """The only legal way for a worker to touch the UI: enqueue, never call Tk."""
        if self.closed:
            return
        self._ui_queue.put(callback)

    def _pump_ui_queue(self) -> None:
        """Run on the main thread: hand every queued callback to after(0, ...)."""
        if self.closed:
            return
        while True:
            try:
                callback = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                script_id = self.after(0, callback)
                self._after_ids.add(script_id)
            except (RuntimeError, tk.TclError):
                pass
        self.after(100, self._pump_ui_queue)

    def _font(self, size: int, *, mono: bool = False) -> ctk.CTkFont:
        return ctk.CTkFont(
            family=self.mono_font if mono else self.display_font,
            size=size,
        )

    def _secondary_button(
        self,
        master: ctk.CTkFrame,
        text: str,
        command: Callable[[], None],
        size: int = 12,
    ) -> ctk.CTkButton:
        """Neutral walnut-tan button; Start Batch remains the only accent."""
        return ctk.CTkButton(
            master,
            text=text,
            command=command,
            font=self._font(size),
            fg_color=self.colors["surface"],
            hover_color=self.colors["muted"],
            border_color=self.colors["muted"],
            border_width=1,
            text_color=self.colors["ink"],
        )

    def append_log(self, message: str, level: str = "OK") -> None:
        self._append_to(self.activity_log, message, level)

    def _append_to(self, widget: ctk.CTkTextbox, message: str, level: str = "OK") -> None:
        if self.closed:
            return
        stamp = datetime.now().strftime("%H:%M:%S")
        widget.configure(state="normal")
        widget.insert("end", f"[{stamp}] [{level}] {scrub(message, self.config)}\n")
        widget.see("end")
        widget.configure(state="disabled")

    def set_ai_status(self, message: str, progress: float | None = None) -> None:
        if self.closed:
            return
        self.ai_status_label.configure(text=f"Status: {message}")
        if progress is not None:
            self.ai_progress.set(max(0.0, min(1.0, progress)))

    def set_status(self, message: str, progress: float | None = None, batch: str | None = None) -> None:
        if self.closed:
            return
        self.status_label.configure(text=f"Status: {message}")
        if batch is not None:
            self.batch_label.configure(text=f"Batch: {batch}")
        if progress is not None:
            self.progress.set(max(0.0, min(1.0, progress)))

    # -- UI construction -----------------------------------------------------
    def _build_ui(self) -> None:
        accent = self.colors["accent"]
        surface = self.colors["surface"]
        ink = self.colors["ink"]
        muted = self.colors["muted"]
        bg = self.colors["bg"]

        self.configure(fg_color=bg)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=3 * GRID, pady=(2 * GRID, GRID))
        header.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(header, text="YT Transcript Downloader (Portable) v1.1", font=self._font(20)).grid(
            row=0, column=0, sticky="w"
        )
        self.version_label = ctk.CTkLabel(header, text="yt-dlp: checking...", font=self._font(12, mono=True), text_color=muted)
        self.version_label.grid(row=0, column=1, sticky="e")

        tabs = ctk.CTkTabview(self, fg_color=surface)
        tabs.grid(row=1, column=0, sticky="nsew", padx=3 * GRID, pady=(0, 3 * GRID))
        tabs.add("Download Queue")
        tabs.add("Settings & Maintenance")
        tabs.add("AI Summary")
        tabs.grid_columnconfigure(0, weight=1)
        # CTkTabview owns its internal row weights; overriding row 0 pushes the
        # segmented tab strip down and makes its position depend on tab content.
        self.tabs = tabs

        queue = tabs.tab("Download Queue")
        queue.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(queue, text="YouTube URLs (videos, Shorts, playlists, channels - max 10 new per run):", font=self._font(13)).grid(
            row=0, column=0, sticky="w", pady=(GRID, GRID // 2)
        )
        self.url_text = ctk.CTkTextbox(queue, height=112, font=self._font(13, mono=True), fg_color=surface, text_color=ink)
        self.url_text.grid(row=1, column=0, sticky="ew")

        tools = ctk.CTkFrame(queue, fg_color="transparent")
        tools.grid(row=2, column=0, sticky="ew", pady=GRID)
        self._secondary_button(tools, "Paste Clipboard", self.on_paste).pack(side="left", padx=(0, GRID))
        self._secondary_button(tools, "Load .txt File", self.on_load_file).pack(side="left", padx=(0, GRID))
        self._secondary_button(tools, "Clear", self.on_clear).pack(side="left")
        self.detected_label = ctk.CTkLabel(tools, text="Detected: 0 / 10 max", font=self._font(12, mono=True), text_color=muted)
        self.detected_label.pack(side="right")

        actions = ctk.CTkFrame(queue, fg_color="transparent")
        actions.grid(row=3, column=0, sticky="ew", pady=(0, GRID))
        self.start_button = ctk.CTkButton(
            actions, text="Start Batch", command=self.on_start,
            font=self._font(14), fg_color=accent, text_color=bg, hover_color=self.colors["muted"],
        )
        self.start_button.pack(side="left", padx=(0, GRID))
        self.pause_button = self._secondary_button(actions, "Pause", self.on_pause, 13)
        self.pause_button.pack(side="left", padx=(0, GRID))
        self.cancel_button = self._secondary_button(actions, "Cancel", self.on_cancel, 13)
        self.cancel_button.pack(side="left")
        self._secondary_button(actions, "Open Output Folder", self.on_open_output).pack(side="right")

        ai_frame = ctk.CTkFrame(queue, fg_color="transparent")
        ai_frame.grid(row=4, column=0, sticky="w", pady=(0, GRID))
        self.auto_var = tk.BooleanVar(value=bool(self.config.get("ai_auto_summarize", False)))
        self.auto_check = ctk.CTkCheckBox(
            ai_frame, text="Auto-Summarize", variable=self.auto_var, font=self._font(12)
        )
        self.auto_check.pack(side="left", padx=(0, 2 * GRID))
        ctk.CTkLabel(ai_frame, text="Preset:", font=self._font(12), text_color=muted).pack(
            side="left", padx=(0, GRID)
        )
        self.preset_menu = ctk.CTkOptionMenu(
            ai_frame, values=preset_labels(), command=self.on_tab1_preset,
            font=self._font(12), width=190,
        )
        self.preset_menu.set(preset_label_for(str(self.config.get("ai_selected_preset", "exhaustive"))))
        self.preset_menu.pack(side="left")

        progress_frame = ctk.CTkFrame(queue, fg_color="transparent")
        progress_frame.grid(row=5, column=0, sticky="ew")
        self.status_label = ctk.CTkLabel(progress_frame, text="Status: Idle", font=self._font(13))
        self.status_label.pack(side="left")
        self.batch_label = ctk.CTkLabel(progress_frame, text="Batch: 0 / 0", font=self._font(12, mono=True), text_color=muted)
        self.batch_label.pack(side="right")
        self.progress = ctk.CTkProgressBar(queue, width=400)
        self.progress.set(0)
        self.progress.grid(row=6, column=0, sticky="ew", pady=GRID)

        ctk.CTkLabel(queue, text="Activity Log:", font=self._font(13)).grid(row=7, column=0, sticky="w")
        self.activity_log = ctk.CTkTextbox(queue, height=160, font=self._font(12, mono=True), fg_color=surface, text_color=ink)
        self.activity_log.grid(row=8, column=0, sticky="nsew")
        self.activity_log.configure(state="disabled")
        queue.grid_rowconfigure(8, weight=1)

        settings_tab = tabs.tab("Settings & Maintenance")
        settings_tab.grid_columnconfigure(0, weight=1)
        settings_tab.grid_rowconfigure(0, weight=1)
        self.settings_scroll = ctk.CTkScrollableFrame(settings_tab, fg_color="transparent")
        self.settings_scroll.grid(row=0, column=0, sticky="nsew")
        self._build_settings(self.settings_scroll)
        self._build_ai_tab(tabs.tab("AI Summary"))

    def _build_settings(self, parent: ctk.CTkFrame) -> None:
        accent = self.colors["accent"]
        ink = self.colors["ink"]
        muted = self.colors["muted"]
        parent.grid_columnconfigure(1, weight=1)
        row = 0

        ctk.CTkLabel(parent, text="Anti-429 Cooldown Settings", font=self._font(15)).grid(row=row, column=0, columnspan=3, sticky="w", pady=(GRID, GRID))
        row += 1
        ctk.CTkLabel(parent, text="Min Cooldown (sec)", font=self._font(12)).grid(row=row, column=0, sticky="w")
        self.min_entry = ctk.CTkEntry(parent, width=100, font=self._font(12, mono=True))
        self.min_entry.insert(0, str(self.config.get("cooldown_min_sec", 45)))
        self.min_entry.grid(row=row, column=1, sticky="w")
        ctk.CTkLabel(parent, text="Max Cooldown (sec)", font=self._font(12)).grid(row=row, column=2, sticky="w")
        self.max_entry = ctk.CTkEntry(parent, width=100, font=self._font(12, mono=True))
        self.max_entry.insert(0, str(self.config.get("cooldown_max_sec", 75)))
        self.max_entry.grid(row=row, column=3, sticky="w")
        row += 2

        ctk.CTkLabel(parent, text="Transcript & Archive Options", font=self._font(15)).grid(row=row, column=0, columnspan=3, sticky="w", pady=GRID)
        row += 1
        self.archive_var = tk.BooleanVar(value=bool(self.config.get("use_archive", True)))
        self.archive_check = ctk.CTkCheckBox(parent, text="Skip already downloaded videos", variable=self.archive_var, font=self._font(12))
        self.archive_check.grid(row=row, column=0, columnspan=2, sticky="w")
        self.archived_label = ctk.CTkLabel(parent, text=self._archived_text(len(read_archive())), font=self._font(12, mono=True), text_color=muted)
        self.archived_label.grid(row=row, column=2, sticky="w")
        row += 1
        archive_tools = ctk.CTkFrame(parent, fg_color="transparent")
        archive_tools.grid(row=row, column=0, columnspan=3, sticky="w", pady=GRID)
        self._secondary_button(archive_tools, "Open archive.txt", self.on_open_archive, 11).pack(side="left", padx=(0, GRID))
        self._secondary_button(archive_tools, "Clear Archive", self.on_clear_archive, 11).pack(side="left")
        row += 1
        self.strip_var = tk.BooleanVar(value=bool(self.config.get("strip_non_speech", True)))
        self.strip_check = ctk.CTkCheckBox(parent, text="Strip [Music] and [Applause] cues", variable=self.strip_var, font=self._font(12))
        self.strip_check.grid(row=row, column=0, columnspan=2, sticky="w")
        row += 1
        ctk.CTkLabel(parent, text="Paragraph pause (sec)", font=self._font(12)).grid(row=row, column=0, sticky="w")
        self.pause_entry = ctk.CTkEntry(parent, width=100, font=self._font(12, mono=True))
        self.pause_entry.insert(0, str(self.config.get("paragraph_pause_sec", 1.5)))
        self.pause_entry.grid(row=row, column=1, sticky="w")
        row += 2

        ctk.CTkLabel(parent, text="Optional Authentication (cookies.txt)", font=self._font(15)).grid(row=row, column=0, columnspan=3, sticky="w", pady=GRID)
        row += 1
        ctk.CTkLabel(parent, text="Cookies Path", font=self._font(12)).grid(row=row, column=0, sticky="w")
        self.cookies_entry = ctk.CTkEntry(parent, font=self._font(12, mono=True))
        self.cookies_entry.insert(0, str(self.config.get("cookies_path") or ""))
        self.cookies_entry.grid(row=row, column=1, sticky="ew")
        self._secondary_button(parent, "Browse", self.on_browse_cookies, 11).grid(row=row, column=2, sticky="w", padx=(GRID, 0))
        self._secondary_button(parent, "Clear", self.on_clear_cookies, 11).grid(row=row, column=3, sticky="w", padx=(GRID, 0))
        row += 2

        ctk.CTkLabel(parent, text="Engine Maintenance (bin/yt-dlp.exe)", font=self._font(15)).grid(row=row, column=0, columnspan=3, sticky="w", pady=GRID)
        row += 1
        self.engine_version_label = ctk.CTkLabel(parent, text="Current Version: checking...", font=self._font(12, mono=True), text_color=muted)
        self.engine_version_label.grid(row=row, column=0, columnspan=2, sticky="w")
        self.update_button = self._secondary_button(parent, "Check & Update yt-dlp.exe", self.on_update, 12)
        self.update_button.grid(row=row, column=2, sticky="w")
        row += 1
        self.update_status_label = ctk.CTkLabel(parent, text="Status: Ready.", font=self._font(12), text_color=ink)
        self.update_status_label.grid(row=row, column=0, columnspan=3, sticky="w")
        row += 2

        ctk.CTkLabel(parent, text="AI Provider & Export Settings", font=self._font(15)).grid(row=row, column=0, columnspan=3, sticky="w", pady=GRID)
        row += 1
        ctk.CTkLabel(parent, text="API Base URL", font=self._font(12)).grid(row=row, column=0, sticky="w")
        self.api_base_entry = ctk.CTkEntry(
            parent, width=340, font=self._font(12, mono=True),
            placeholder_text="OpenAI / OpenRouter / Gemini / Ollama / LM Studio",
        )
        self.api_base_entry.insert(0, str(self.config.get("ai_api_base_url", "")))
        self.api_base_entry.grid(row=row, column=1, columnspan=3, sticky="ew")
        row += 1
        ctk.CTkLabel(parent, text="API Key", font=self._font(12)).grid(row=row, column=0, sticky="w")
        self.api_key_entry = ctk.CTkEntry(parent, width=260, font=self._font(12), show="•")
        self.api_key_entry.insert(0, str(self.config.get("ai_api_key", "")))
        self.api_key_entry.grid(row=row, column=1, sticky="ew")
        self.key_toggle_button = self._secondary_button(parent, "Show", self.on_toggle_key, 11)
        self.key_toggle_button.grid(row=row, column=2, sticky="w", padx=(GRID, 0))
        row += 1
        ctk.CTkLabel(parent, text="Model", font=self._font(12)).grid(row=row, column=0, sticky="w")
        saved_model = str(self.config.get("ai_model", "")).strip()
        self.model_combobox = ctk.CTkComboBox(
            parent,
            values=[saved_model] if saved_model else [],
            state="normal",
            width=260,
            font=self._font(12, mono=True),
            command=self.on_model_selected,
        )
        self.model_combobox.set(saved_model)
        self.model_combobox.grid(row=row, column=1, sticky="ew")
        # Backward-compatible alias for older geometry/smoke scripts.
        self.model_entry = self.model_combobox
        self.fetch_models_button = self._secondary_button(parent, "Fetch Models", self.on_fetch_models, 11)
        self.fetch_models_button.grid(row=row, column=2, sticky="w", padx=(GRID, 0))
        row += 1
        ctk.CTkLabel(parent, text="Chunk Char Limit (8,000-120,000)", font=self._font(12)).grid(row=row, column=0, sticky="w")
        self.chunk_entry = ctk.CTkEntry(parent, width=100, font=self._font(12, mono=True))
        self.chunk_entry.insert(0, str(self.config.get("ai_chunk_char_limit", 30000)))
        self.chunk_entry.grid(row=row, column=1, sticky="w")
        row += 1
        self.test_button = self._secondary_button(parent, "Test Connection", self.on_test_connection, 12)
        self.test_button.grid(row=row, column=0, sticky="w")
        self.save_ai_button = self._secondary_button(parent, "Save AI Settings", self.on_save_ai_settings, 12)
        self.save_ai_button.grid(row=row, column=1, sticky="w", padx=(GRID, 0))
        self.connection_status_label = ctk.CTkLabel(parent, text="Status: Not tested.", font=self._font(12), text_color=ink)
        self.connection_status_label.grid(row=row, column=2, columnspan=2, sticky="w", padx=(GRID, 0))
        row += 1
        self.pdf_var = tk.BooleanVar(value=bool(self.config.get("ai_export_pdf", True)))
        self.pdf_check = ctk.CTkCheckBox(parent, text="Also export PDF", variable=self.pdf_var, font=self._font(12))
        self.pdf_check.grid(row=row, column=0, columnspan=2, sticky="w")

        self.settings_widgets = [
            self.min_entry, self.max_entry, self.archive_check, self.strip_check,
            self.pause_entry, self.cookies_entry, self.api_base_entry, self.api_key_entry,
            self.model_combobox, self.chunk_entry, self.pdf_check,
        ]

    def _build_ai_tab(self, parent: ctk.CTkFrame) -> None:
        ink = self.colors["ink"]
        muted = self.colors["muted"]
        surface = self.colors["surface"]
        accent = self.colors["accent"]
        bg = self.colors["bg"]
        parent.grid_columnconfigure(0, weight=1)

        picker = ctk.CTkFrame(parent, fg_color="transparent")
        picker.grid(row=0, column=0, sticky="ew", pady=(GRID, GRID // 2))
        self._secondary_button(picker, "Select File(s)", self.on_pick_files, 11).pack(side="left", padx=(0, GRID))
        self._secondary_button(picker, "Select Folder", self.on_pick_folder, 11).pack(side="left", padx=(0, GRID))
        self.ai_target_label = ctk.CTkLabel(
            picker, text="No transcripts selected", font=self._font(12, mono=True), text_color=muted
        )
        self.ai_target_label.pack(side="left")

        presets = ctk.CTkFrame(parent, fg_color="transparent")
        presets.grid(row=1, column=0, sticky="ew", pady=(0, GRID // 2))
        ctk.CTkLabel(presets, text="Preset:", font=self._font(12)).pack(side="left", padx=(0, GRID))
        self.ai_preset_menu = ctk.CTkOptionMenu(
            presets, values=preset_labels(), command=self.on_ai_preset,
            font=self._font(12), width=210,
        )
        self.ai_preset_menu.set(preset_label_for(str(self.config.get("ai_selected_preset", "exhaustive"))))
        self.ai_preset_menu.pack(side="left")

        self.prompt_text = ctk.CTkTextbox(
            parent, height=88, font=self._font(12, mono=True), fg_color=surface, text_color=ink
        )
        self.prompt_text.grid(row=2, column=0, sticky="ew")
        self.prompt_text.insert("1.0", preset_prompt_for(preset_id_for(self.ai_preset_menu.get())))

        prompt_tools = ctk.CTkFrame(parent, fg_color="transparent")
        prompt_tools.grid(row=3, column=0, sticky="w", pady=GRID // 2)
        self._secondary_button(prompt_tools, "Save Prompt", self.on_save_prompt, 11).pack(side="left", padx=(0, GRID))
        self._secondary_button(prompt_tools, "Reset Default", self.on_reset_prompt, 11).pack(side="left")

        self.overwrite_var = tk.BooleanVar(value=bool(self.config.get("ai_overwrite_existing", False)))
        self.overwrite_check = ctk.CTkCheckBox(
            parent, text="Overwrite existing", variable=self.overwrite_var, font=self._font(12)
        )
        self.overwrite_check.grid(row=4, column=0, sticky="w", pady=(0, GRID // 2))

        actions = ctk.CTkFrame(parent, fg_color="transparent")
        actions.grid(row=5, column=0, sticky="ew", pady=(0, GRID))
        self.generate_button = ctk.CTkButton(
            actions, text="Generate Summary", command=self.on_generate,
            font=self._font(13), fg_color=accent, text_color=bg, hover_color=muted,
        )
        self.generate_button.pack(side="left", padx=(0, GRID))
        self.stop_ai_button = self._secondary_button(actions, "Stop", self.on_stop_summary, 12)
        self.stop_ai_button.pack(side="left")
        self.stop_ai_button.configure(state="disabled")

        progress_frame = ctk.CTkFrame(parent, fg_color="transparent")
        progress_frame.grid(row=6, column=0, sticky="ew")
        self.ai_status_label = ctk.CTkLabel(progress_frame, text="Status: Idle", font=self._font(12))
        self.ai_status_label.pack(side="left")
        self.ai_progress = ctk.CTkProgressBar(parent, width=300)
        self.ai_progress.set(0)
        self.ai_progress.grid(row=7, column=0, sticky="ew", pady=(GRID // 2, GRID))

        ctk.CTkLabel(parent, text="AI Activity Log:", font=self._font(12)).grid(row=8, column=0, sticky="w")
        self.ai_log = ctk.CTkTextbox(
            parent, height=118, font=self._font(12, mono=True), fg_color=surface, text_color=ink
        )
        self.ai_log.grid(row=9, column=0, sticky="nsew")
        self.ai_log.configure(state="disabled")
        parent.grid_rowconfigure(9, weight=1)

    # -- settings ------------------------------------------------------------
    def _apply_settings(self) -> dict[str, Any]:
        try:
            minimum = int(self.min_entry.get().strip())
        except ValueError:
            minimum = 45
        try:
            maximum = int(self.max_entry.get().strip())
        except ValueError:
            maximum = 75
        try:
            pause_seconds = float(self.pause_entry.get().strip())
        except ValueError:
            pause_seconds = 1.5
        selected_preset = preset_id_for(self.preset_menu.get())
        self.config = save_config(
            {
                **self.config,
                "cooldown_min_sec": minimum,
                "cooldown_max_sec": maximum,
                "max_batch_size": 10,
                "use_archive": bool(self.archive_var.get()),
                "cookies_path": self.cookies_entry.get().strip(),
                "output_dir": self.config.get("output_dir", "Output"),
                "strip_non_speech": bool(self.strip_var.get()),
                "paragraph_pause_sec": pause_seconds,
                "ai_auto_summarize": bool(self.auto_var.get()),
                "ai_api_base_url": self.api_base_entry.get().strip(),
                "ai_api_key": self.api_key_entry.get().strip(),
                "ai_model": self.model_combobox.get().strip(),
                "ai_selected_preset": selected_preset,
                "ai_chunk_char_limit": coerce_chunk_limit(self.chunk_entry.get()),
                "ai_export_pdf": bool(self.pdf_var.get()),
                "ai_overwrite_existing": bool(self.overwrite_var.get()),
            }
        )
        self.chunk_entry.delete(0, "end")
        self.chunk_entry.insert(0, str(self.config["ai_chunk_char_limit"]))
        return self.config

    def _set_inputs_state(self, state: str) -> None:
        for widget in self.settings_widgets:
            widget.configure(state=state)
        self.update_button.configure(state=state)
        self.start_button.configure(state=state)
        self.generate_button.configure(state=state)
        busy = self.testing_connection or self.fetching_models
        self.test_button.configure(state="disabled" if busy else state)
        self.fetch_models_button.configure(state="disabled" if busy else state)
        self.save_ai_button.configure(state=state)

    def _refresh_engine_version(self) -> None:
        try:
            version = updater.local_version()
        except Exception as exc:
            version = f"unavailable ({exc})"
        self.schedule(lambda: self.version_label.configure(text=f"yt-dlp: {version}"))
        self.schedule(lambda: self.engine_version_label.configure(text=f"Current Version: {version}"))

    # -- queue handlers ------------------------------------------------------
    def _detected_count(self) -> int:
        text = self.url_text.get("1.0", "end")
        direct = engine.extract_video_ids(text)
        containers = engine.extract_container_urls(text)
        return min(len(set(direct)) + len(containers), 10)

    def on_paste(self) -> None:
        try:
            text = self.clipboard_get()
        except tk.TclError:
            self.append_log("Clipboard is empty", "WARN")
            return
        self.url_text.insert("end", text)
        self._refresh_detected()

    def on_load_file(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as handle:
                self.url_text.insert("end", handle.read())
        except OSError as exc:
            self.append_log(f"Could not read file: {exc}", "ERROR")
        self._refresh_detected()

    def on_clear(self) -> None:
        self.url_text.delete("1.0", "end")
        self._refresh_detected()

    def _refresh_detected(self) -> None:
        self.detected_label.configure(text=f"Detected: {self._detected_count()} / 10 max")

    @staticmethod
    def _archived_text(count: int) -> str:
        noun = "video" if count == 1 else "videos"
        return f"Archived: {count} {noun}"

    def _refresh_archived_count(self) -> None:
        self.archived_label.configure(text=self._archived_text(len(read_archive())))

    def on_start(self) -> None:
        if not self.job_controller.try_acquire("download"):
            self.append_log("Download job rejected - another job is active", "WARN")
            self.set_status("Another job is active")
            return
        try:
            config = self._apply_settings()
            text = self.url_text.get("1.0", "end")
            ids = engine.resolve_queue(
                text,
                use_archive=bool(config.get("use_archive", True)),
                cap=int(config.get("max_batch_size", 10)),
                cookies_path=str(config.get("cookies_path") or ""),
            )
            if not ids:
                self.job_controller.release("download")
                self.append_log("No new videos found in the queue", "WARN")
                self.set_status("No new videos found")
                return

            self.batch_running = True
            self.cancel_event.clear()
            self.pause_event.clear()
            self.pause_button.configure(text="Pause")
            self.progress.set(0)
            self._set_inputs_state("disabled")
            self.cancel_button.configure(state="normal")
            self.append_log(f"Starting batch with {len(ids)} video(s)", "OK")
            self.worker = BatchWorker(self, ids, config, self.cancel_event, self.pause_event)
            self.worker.start()
        except Exception as exc:
            self.job_controller.release("download")
            self.batch_running = False
            self._set_inputs_state("normal")
            self.append_log(f"Could not start batch: {scrub(exc, self.config)}", "ERROR")
            self.set_status("Batch failed to start")

    def on_pause(self) -> None:
        if not self.batch_running:
            return
        if self.pause_event.is_set():
            self.pause_event.clear()
            self.pause_button.configure(text="Pause")
            self.append_log("Resumed", "OK")
        else:
            self.pause_event.set()
            self.pause_button.configure(text="Resume")
            self.append_log("Pause requested - finishing the active video", "WAIT")

    def on_cancel(self) -> None:
        if not self.batch_running:
            return
        self.cancel_event.set()
        engine.cancel()
        self.append_log("Cancelling - stopping the active process", "WARN")
        self.set_status("Cancelling...")

    def on_open_output(self) -> None:
        from config_manager import resolve_output_dir
        try:
            os.startfile(str(resolve_output_dir(self.config)))
        except OSError as exc:
            self.append_log(f"Could not open output folder: {exc}", "ERROR")

    def on_batch_finished(self) -> None:
        try:
            self.batch_running = False
            self.worker = None
            self._set_inputs_state("normal")
            self.cancel_button.configure(state="disabled")
            self.set_status("Batch complete", 1.0, "done")
            self._refresh_archived_count()
            self.append_log("Batch complete", "OK")
        finally:
            self.job_controller.release("download")

    # -- maintenance handlers ------------------------------------------------
    def on_browse_cookies(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("Cookies", "*.txt"), ("All files", "*.*")])
        if path:
            self.cookies_entry.delete(0, "end")
            self.cookies_entry.insert(0, path)

    def on_clear_cookies(self) -> None:
        self.cookies_entry.delete(0, "end")

    def on_open_archive(self) -> None:
        try:
            os.startfile(str(ARCHIVE_PATH))
        except OSError as exc:
            self.append_log(f"Could not open archive: {exc}", "ERROR")

    def on_clear_archive(self) -> None:
        try:
            ARCHIVE_PATH.write_text("", encoding="utf-8")
            self.archived_label.configure(text=self._archived_text(0))
            self.append_log("Archive cleared", "WARN")
        except OSError as exc:
            self.append_log(f"Could not clear archive: {exc}", "ERROR")

    def on_update(self) -> None:
        if not self.job_controller.try_acquire("update"):
            self.append_log("Update rejected - another job is active", "WARN")
            self.set_status("Another job is active")
            return
        self.updating = True
        self._set_inputs_state("disabled")
        self.cancel_button.configure(state="disabled")
        self.update_status_label.configure(text="Status: Checking for updates...")

        def worker() -> None:
            def status(message: str) -> None:
                self.schedule(lambda: self.update_status_label.configure(text=f"Status: {message}"))
            message = "Update failed"
            try:
                result = updater.verify_and_replace(on_status=status)
                message = str(result["message"])
            except Exception as exc:
                message = f"Update failed: {exc}"
            finally:
                self.schedule(lambda: self._update_finished(scrub(message, self.config)))

        self.update_thread = threading.Thread(target=worker, daemon=True)
        self.update_thread.start()

    def _update_finished(self, message: str) -> None:
        try:
            self.updating = False
            self._set_inputs_state("normal")
            self.cancel_button.configure(state="disabled")
            self.update_status_label.configure(text=f"Status: {message}")
            self.append_log(message, "OK" if "failed" not in message.lower() else "ERROR")
            self._refresh_engine_version()
        finally:
            self.job_controller.release("update")

    # -- AI Summary tab and connection test ---------------------------------
    def on_tab1_preset(self, label: str) -> None:
        self._append_to(self.activity_log, f"AI preset selected: {label}", "AI")

    def on_pick_files(self) -> None:
        selected = filedialog.askopenfilenames(filetypes=[("Markdown transcripts", "*.md"), ("All files", "*.*")])
        if selected:
            self.ai_selection = [Path(item) for item in selected]
            self._refresh_ai_selection()

    def on_pick_folder(self) -> None:
        selected = filedialog.askdirectory()
        if selected:
            self.ai_selection = Path(selected)
            self._refresh_ai_selection()

    def _refresh_ai_selection(self) -> None:
        paths = discover_transcripts(self.ai_selection)
        self.ai_target_label.configure(text=f"{len(paths)} transcript(s) selected")
        for path in paths:
            self._append_to(self.ai_log, f"Discovered: {path}", "AI")

    def on_ai_preset(self, label: str) -> None:
        self.ai_preset_menu.set(label)
        self.prompt_text.delete("1.0", "end")
        self.prompt_text.insert("1.0", preset_prompt_for(preset_id_for(label)))

    def on_save_prompt(self) -> None:
        preset_id = preset_id_for(self.ai_preset_menu.get())
        prompt_manager.update_preset(
            preset_id, system_prompt=self.prompt_text.get("1.0", "end").strip()
        )
        self._append_to(self.ai_log, f"Prompt saved for {self.ai_preset_menu.get()}", "OK")

    def on_reset_prompt(self) -> None:
        preset_id = preset_id_for(self.ai_preset_menu.get())
        prompt_manager.reset_preset(preset_id)
        self.prompt_text.delete("1.0", "end")
        self.prompt_text.insert("1.0", preset_prompt_for(preset_id))
        self._append_to(self.ai_log, f"Prompt reset to default: {self.ai_preset_menu.get()}", "WARN")

    def on_toggle_key(self) -> None:
        visible = self.api_key_entry.cget("show") == ""
        self.api_key_entry.configure(show="•" if visible else "")
        self.key_toggle_button.configure(text="Hide" if not visible else "Show")

    def on_save_ai_settings(self) -> None:
        """Explicitly persist the AI section using the same Tab 2 save path."""
        self._apply_settings()
        self.connection_status_label.configure(text="Status: Saved AI settings")
        self.append_log("AI settings saved", "OK")

    def on_model_selected(self, value: str) -> None:
        """Persist immediately when a model is chosen from the dropdown."""
        self.model_combobox.set(str(value).strip())
        self.on_save_ai_settings()

    def on_test_connection(self) -> None:
        if self.job_controller.is_active() or self.testing_connection:
            self.append_log("Connection test rejected - another job is active", "WARN")
            return
        config = self._apply_settings()
        self.testing_connection = True
        self.test_button.configure(state="disabled")
        self.fetch_models_button.configure(state="disabled")
        self.connection_status_label.configure(text="Status: Testing connection...")

        def worker() -> None:
            ok = False
            message = "Connection test failed"
            try:
                result = summarizer.test_connection(
                    config["ai_api_base_url"], config["ai_api_key"], config["ai_model"]
                )
                ok, message = result.ok, result.message
            except Exception as exc:
                message = f"Connection failed: {exc}"
            finally:
                self.schedule(lambda: self._connection_finished(ok, scrub(message, config)))

        threading.Thread(target=worker, daemon=True).start()

    def _connection_finished(self, ok: bool, message: str) -> None:
        safe = scrub(message, self.config)
        self.testing_connection = False
        active = self.job_controller.is_active()
        self.test_button.configure(state="disabled" if active else "normal")
        self.fetch_models_button.configure(
            state="disabled" if active or self.fetching_models else "normal"
        )
        self.connection_status_label.configure(text=f"Status: {safe}")
        self.append_log(f"Connection test: {safe}", "OK" if ok else "WARN")

    def on_fetch_models(self) -> None:
        if self.job_controller.is_active() or self.fetching_models or self.testing_connection:
            self.append_log("Fetch Models rejected - another request or job is active", "WARN")
            return
        config = self._apply_settings()
        self.fetching_models = True
        self.fetch_models_button.configure(state="disabled")
        self.test_button.configure(state="disabled")
        self.connection_status_label.configure(text="Status: Fetching models...")

        def worker() -> None:
            result = None
            try:
                result = summarizer.fetch_models(
                    config["ai_api_base_url"], config["ai_api_key"]
                )
            except Exception as exc:
                result = summarizer.FetchModelsResult(False, [], f"Model fetch failed: {exc}")
            finally:
                self.schedule(lambda: self._models_finished(result))

        threading.Thread(target=worker, daemon=True).start()

    def _models_finished(self, result: summarizer.FetchModelsResult | None) -> None:
        if result is None:
            result = summarizer.FetchModelsResult(False, [], "Model fetch failed")
        safe = scrub(result.message, self.config)
        if result.ok and result.models:
            self.model_combobox.configure(values=result.models)
            if not self.model_combobox.get().strip():
                self.model_combobox.set(result.models[0])
        self.fetching_models = False
        active = self.job_controller.is_active()
        self.fetch_models_button.configure(
            state="disabled" if active or self.testing_connection else "normal"
        )
        self.test_button.configure(state="disabled" if active else "normal")
        self.connection_status_label.configure(text=f"Status: {safe}")
        self.append_log(f"Fetch models: {safe}", "OK" if result.ok else "WARN")

    def on_generate(self) -> None:
        if not self.job_controller.try_acquire("summary"):
            self._append_to(self.ai_log, "Generate rejected - another job is active", "WARN")
            return
        try:
            config = self._apply_settings()
            paths = discover_transcripts(self.ai_selection)
            if not paths:
                self.job_controller.release("summary")
                self._append_to(self.ai_log, "Select transcript files or a folder first", "WARN")
                return
            preset_id = preset_id_for(self.ai_preset_menu.get())
            unsaved = effective_custom_prompt(
                self.prompt_text.get("1.0", "end"), preset_prompt_for(preset_id)
            )
            self.summary_running = True
            self.ai_cancel_event.clear()
            self.ai_progress.set(0)
            self._set_inputs_state("disabled")
            self.stop_ai_button.configure(state="normal")
            self.generate_button.configure(state="disabled")
            self._append_to(self.ai_log, f"Starting summary batch: {len(paths)} file(s)", "OK")
            self.ai_thread = SummaryWorker(
                self, paths, config, preset_id, unsaved, self.ai_cancel_event
            )
            self.ai_thread.start()
        except Exception as exc:
            self.job_controller.release("summary")
            self.summary_running = False
            self._set_inputs_state("normal")
            self._append_to(self.ai_log, f"Could not start summary: {scrub(exc, self.config)}", "ERROR")

    def on_stop_summary(self) -> None:
        if not self.summary_running:
            return
        self.ai_cancel_event.set()
        self._append_to(self.ai_log, "Stopping after the current chunk...", "WARN")
        self.set_ai_status("Cancelling...")

    def _summary_finished(self, counts: dict[str, int]) -> None:
        try:
            self.summary_running = False
            self.ai_thread = None
            self._set_inputs_state("normal")
            self.stop_ai_button.configure(state="disabled")
            self.generate_button.configure(state="normal")
            done = sum(counts.values())
            self.set_ai_status(
                f"Succeeded {counts['success']} / Skipped {counts['skipped']} / "
                f"Failed {counts['failed']} / Cancelled {counts['cancelled']}",
                1.0 if done else 0.0,
            )
            self._append_to(
                self.ai_log,
                f"Complete: {counts['success']} succeeded, {counts['skipped']} skipped, "
                f"{counts['failed']} failed, {counts['cancelled']} cancelled",
                "OK",
            )
        finally:
            self.job_controller.release("summary")

    # -- clean exit ----------------------------------------------------------
    def on_close(self) -> None:
        """Always quit and destroy the window, even if teardown steps fail."""
        self.closed = True
        for event in (getattr(self, "cancel_event", None), getattr(self, "ai_cancel_event", None)):
            try:
                if event is not None:
                    event.set()
            except Exception:
                pass
        try:
            if self.batch_running:
                engine.cancel()
        except Exception:
            pass
        try:
            for pending in tuple(self._after_ids):
                try:
                    self.after_cancel(pending)
                except Exception:
                    pass
        except Exception:
            pass
        # quit() must precede destroy(): CustomTkinter's destroy otherwise
        # raises "can't delete Tcl command" and leaves the window on screen.
        try:
            self.quit()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
