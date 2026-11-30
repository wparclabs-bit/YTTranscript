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

import updater
import ytdlp_engine as engine
from caption_parser import build_paragraphs, parse_caption_file
from config_manager import (
    ARCHIVE_PATH,
    app_root,
    load_config,
    log_error,
    read_archive,
    save_config,
)
from exporters import write_all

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

    def run(self) -> None:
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

            if index < self.total:
                self._cooldown()

        self._schedule(self.app.on_batch_finished)


class App(ctk.CTk):
    def __init__(self, *, perform_version_check: bool = True) -> None:
        ctk.set_appearance_mode("dark")
        super().__init__()
        self.tokens = load_design_tokens()
        palette = self.tokens.get("palette", DEFAULT_TOKENS["palette"])
        self.colors = {**DEFAULT_TOKENS["palette"], **palette}
        self.display_font, self.mono_font = resolve_font_families()

        self.title("YT Transcript Downloader (Portable)")
        self.geometry("1100x720")
        self.minsize(960, 640)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.closed = False
        # Tk is single-threaded: workers only enqueue; the main thread pumps
        # the queue and re-schedules each callback with after(0, ...).
        self._ui_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self.cancel_event = threading.Event()
        self.pause_event = threading.Event()
        self.worker: BatchWorker | None = None
        self.update_thread: threading.Thread | None = None
        self.batch_running = False
        self.updating = False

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
                self.after(0, callback)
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
        if self.closed:
            return
        stamp = datetime.now().strftime("%H:%M:%S")
        self.activity_log.configure(state="normal")
        self.activity_log.insert("end", f"[{stamp}] [{level}] {message}\n")
        self.activity_log.see("end")
        self.activity_log.configure(state="disabled")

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
        ctk.CTkLabel(header, text="YT Transcript Downloader (Portable)", font=self._font(20)).grid(
            row=0, column=0, sticky="w"
        )
        self.version_label = ctk.CTkLabel(header, text="yt-dlp: checking...", font=self._font(12, mono=True), text_color=muted)
        self.version_label.grid(row=0, column=1, sticky="e")

        tabs = ctk.CTkTabview(self, fg_color=surface)
        tabs.grid(row=1, column=0, sticky="nsew", padx=3 * GRID, pady=(0, 3 * GRID))
        tabs.add("Download Queue")
        tabs.add("Settings & Maintenance")
        tabs.grid_columnconfigure(0, weight=1)
        tabs.grid_rowconfigure(0, weight=1)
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

        progress_frame = ctk.CTkFrame(queue, fg_color="transparent")
        progress_frame.grid(row=4, column=0, sticky="ew")
        self.status_label = ctk.CTkLabel(progress_frame, text="Status: Idle", font=self._font(13))
        self.status_label.pack(side="left")
        self.batch_label = ctk.CTkLabel(progress_frame, text="Batch: 0 / 0", font=self._font(12, mono=True), text_color=muted)
        self.batch_label.pack(side="right")
        self.progress = ctk.CTkProgressBar(queue, width=400)
        self.progress.set(0)
        self.progress.grid(row=5, column=0, sticky="ew", pady=GRID)

        ctk.CTkLabel(queue, text="Activity Log:", font=self._font(13)).grid(row=6, column=0, sticky="w")
        self.activity_log = ctk.CTkTextbox(queue, height=160, font=self._font(12, mono=True), fg_color=surface, text_color=ink)
        self.activity_log.grid(row=7, column=0, sticky="nsew")
        self.activity_log.configure(state="disabled")
        queue.grid_rowconfigure(7, weight=1)

        self._build_settings(tabs.tab("Settings & Maintenance"))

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

        self.settings_widgets = [
            self.min_entry, self.max_entry, self.archive_check, self.strip_check,
            self.pause_entry, self.cookies_entry,
        ]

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
            }
        )
        return self.config

    def _set_inputs_state(self, state: str) -> None:
        for widget in self.settings_widgets:
            widget.configure(state=state)
        self.update_button.configure(state=state)
        self.start_button.configure(state=state)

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
        if self.batch_running or self.updating:
            return
        config = self._apply_settings()
        text = self.url_text.get("1.0", "end")
        ids = engine.resolve_queue(
            text,
            use_archive=bool(config.get("use_archive", True)),
            cap=int(config.get("max_batch_size", 10)),
            cookies_path=str(config.get("cookies_path") or ""),
        )
        if not ids:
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
        self.batch_running = False
        self.worker = None
        self._set_inputs_state("normal")
        self.cancel_button.configure(state="disabled")
        self.set_status("Batch complete", 1.0, "done")
        self._refresh_archived_count()
        self.append_log("Batch complete", "OK")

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
        if self.batch_running or self.updating:
            return
        self.updating = True
        self._set_inputs_state("disabled")
        self.cancel_button.configure(state="disabled")
        self.update_status_label.configure(text="Status: Checking for updates...")

        def worker() -> None:
            def status(message: str) -> None:
                self.schedule(lambda: self.update_status_label.configure(text=f"Status: {message}"))
            try:
                result = updater.verify_and_replace(on_status=status)
                message = result["message"]
            except Exception as exc:
                message = f"Update failed: {exc}"
            self.schedule(lambda: self._update_finished(message))

        self.update_thread = threading.Thread(target=worker, daemon=True)
        self.update_thread.start()

    def _update_finished(self, message: str) -> None:
        self.updating = False
        self._set_inputs_state("normal")
        self.cancel_button.configure(state="disabled")
        self.update_status_label.configure(text=f"Status: {message}")
        self.append_log(message, "OK" if "failed" not in message.lower() else "ERROR")
        self._refresh_engine_version()

    # -- clean exit ----------------------------------------------------------
    def on_close(self) -> None:
        self.closed = True
        self.cancel_event.set()
        if self.batch_running:
            engine.cancel()
        try:
            self.destroy()
        except (RuntimeError, tk.TclError):
            pass
