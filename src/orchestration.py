"""Stage D orchestration: shared job lock and cooldown-window AI pipeline.

Small, UI-free helpers so the download, summary and update paths can be unit
tested without a Tk root. GUI widgets are never touched from this module.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

from config_manager import AI_CHUNK_MAX, AI_CHUNK_MIN, resolve_output_dir
from html_exporter import HtmlExportResult, export_markdown_to_html
from pdf_exporter import PdfExportResult, export_markdown_to_pdf
import secret_vault
from secret_safety import sanitize as _sanitize_secret
from summarizer import repair_mermaid, summarize_file


class JobBusyError(RuntimeError):
    """Raised when a second job tries to start while one is active."""


class JobController:
    """Thread-safe single-active-job lock shared by downloads, AI and updates."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: Optional[str] = None

    @property
    def active_job(self) -> Optional[str]:
        with self._lock:
            return self._active

    def is_active(self) -> bool:
        return self.active_job is not None

    def try_acquire(self, name: str) -> bool:
        with self._lock:
            if self._active is not None:
                return False
            self._active = name
            return True

    def release(self, name: Optional[str] = None) -> None:
        with self._lock:
            if name is None or self._active == name:
                self._active = None

    @contextmanager
    def scope(self, name: str) -> Iterator[None]:
        if not self.try_acquire(name):
            raise JobBusyError(f"Another job is already running: {self.active_job}")
        try:
            yield
        finally:
            self.release(name)


def scrub(message: Any, config: dict[str, Any]) -> str:
    """Remove every known API key from a string before log/status output."""
    secrets: list[str] = []
    legacy = str((config or {}).get("ai_api_key") or "").strip()
    if legacy:
        secrets.append(legacy)
    try:
        secrets.extend(secret_vault.list_active_secrets())
    except Exception:
        pass
    return _sanitize_secret(message, "", extra_secrets=secrets)


def post_download_window(
    work: Callable[[], None],
    cooldown_seconds: float,
    *,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
    cancel_event: Any = None,
    has_next: bool = True,
    tick: float = 0.25,
) -> float:
    """Run ``work`` (AI summary) and consume only the rest of the cooldown.

    Returns the elapsed wall time. The last video in a batch gets no trailing
    cooldown at all. Cancellation is checked before work and during each tick.
    """

    def cancelled() -> bool:
        if cancel_event is None:
            return False
        probe = getattr(cancel_event, "is_set", None)
        return bool(probe()) if callable(probe) else bool(cancel_event)

    now = clock or time.monotonic
    nap = sleep or time.sleep
    if cancelled():
        return 0.0
    start = now()
    work()
    elapsed = max(0.0, float(now()) - float(start))
    if not has_next or cancelled():
        return elapsed
    remaining = max(0.0, float(cooldown_seconds) - elapsed)
    while remaining > 0 and not cancelled():
        step = min(tick, remaining)
        nap(step)
        remaining -= step
    return elapsed


def run_post_download_ai(
    transcript_path: Path,
    config: dict[str, Any],
    *,
    preset_key: str | None = None,
    custom_prompt: str | None = None,
    overwrite: bool | None = None,
    progress_cb: Callable[[str], None] | None = None,
    log_cb: Callable[[str], None] | None = None,
    cancel_event: Any = None,
    summarize_fn: Callable[..., Any] | None = None,
    pdf_fn: Callable[..., Any] | None = None,
    html_fn: Callable[..., Any] | None = None,
    on_summary: Callable[[Path], None] | None = None,
) -> bool:
    """Summarize (and optionally print) one transcript without ever raising.

    Returns True only when a summary was produced. Any AI/PDF/HTML failure
    becomes a secret-safe ``[WARN]`` so the download batch can continue.
    """

    def say(message: str) -> None:
        if log_cb:
            log_cb(message)

    try:
        result = (summarize_fn or summarize_file)(
            transcript_path,
            config,
            preset_key=preset_key,
            custom_prompt=custom_prompt,
            overwrite=overwrite,
            progress_cb=progress_cb,
            log_cb=log_cb,
            cancel_event=cancel_event,
            visual_planner=True,
        )
    except Exception as exc:
        say("[WARN] AI summary failed; continuing downloads: " + scrub(exc, config))
        return False

    status = getattr(result, "status", "error")
    if status != "success":
        detail = scrub(getattr(result, "message", ""), config)
        say(f"[WARN] AI summary {status}: {detail}".rstrip(": "))
        return False

    summary_path = getattr(result, "summary_path", None)
    if summary_path and on_summary is not None:
        try:
            on_summary(Path(summary_path))
        except Exception:
            pass
    if config.get("ai_export_pdf") and summary_path:
        try:
            # pdf_exporter already puts [WARN] in its message; log it once here.
            pdf = (pdf_fn or export_markdown_to_pdf)(
                summary_path,
                repair_fn=lambda broken, error: repair_mermaid(broken, error, config),
            )
            if not getattr(pdf, "ok", False):
                detail = scrub(getattr(pdf, "message", "PDF export failed"), config)
                say("[WARN] " + detail.removeprefix("[WARN] "))
        except Exception as exc:
            say("[WARN] PDF export failed; Markdown summary is intact: " + scrub(exc, config))
    if config.get("ai_export_html") and summary_path:
        try:
            exported = (html_fn or export_markdown_to_html)(
                summary_path,
                output_root=resolve_output_dir(config),
            )
            if not getattr(exported, "ok", False):
                detail = scrub(getattr(exported, "message", "HTML export failed"), config)
                say("[WARN] " + detail.removeprefix("[WARN] "))
        except Exception as exc:
            say("[WARN] HTML export failed; Markdown summary is intact: " + scrub(exc, config))
    return True


def effective_custom_prompt(text: str, saved_prompt: str) -> str | None:
    """Return unsaved textbox edits so Generate honours them immediately."""
    return text.strip() if text.strip() and text.strip() != saved_prompt.strip() else None


def coerce_chunk_limit(value: Any) -> int:
    """Clamp a user-entered chunk limit to the supported range."""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        number = 30000
    return max(AI_CHUNK_MIN, min(AI_CHUNK_MAX, number))
