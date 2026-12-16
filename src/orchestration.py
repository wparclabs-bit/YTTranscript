"""Stage D orchestration: shared job lock and cooldown-window AI pipeline.

Small, UI-free helpers so the download, summary and update paths can be unit
tested without a Tk root. GUI widgets are never touched from this module.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

import audio_engine
import meeting_intake
import stt_engine
import ytdlp_engine
from config_manager import AI_CHUNK_MAX, AI_CHUNK_MIN, append_archive, resolve_output_dir
from exporters import build_transcript_path, format_date
from html_exporter import HtmlExportResult, export_markdown_to_html
import notion_exporter
import obsidian_exporter
from pdf_exporter import PdfExportResult, export_markdown_to_pdf
import secret_vault
from secret_safety import sanitize as _sanitize_secret
from summarizer import repair_mermaid, summarize_file


class JobBusyError(RuntimeError):
    """Raised when a second job tries to start while one is active."""


class NoCaptionFallbackError(RuntimeError):
    """The no-caption STT fallback cannot run (missing key, empty audio)."""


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
    """Remove in-flight API keys from a string before log/status output.

    M1.2: only keys tracked for the active operation are scrubbed (plus a
    legacy in-memory ``ai_api_key`` value when present, scrub-only — never
    used for resolution); the whole vault is no longer decrypted per call.
    """
    secrets: list[str] = []
    legacy = str((config or {}).get("ai_api_key") or "").strip()
    if legacy:
        secrets.append(legacy)
    try:
        secrets.extend(secret_vault.list_tracked_secrets())
    except Exception:
        pass
    return _sanitize_secret(message, "", extra_secrets=secrets)


def created_item_ids_for_paths(config: dict[str, Any], produced_paths: Any) -> list[str]:
    """Resolve produced file paths to library item ids (deduped, in order).

    A light ``scan_library`` lookup maps every transcript/summary/thumbnail
    path of each item to its id, so a batch can report which library items
    it created or updated without re-deriving ids from filenames.
    """
    paths = [path for path in (produced_paths or ()) if path]
    if not paths:
        return []
    try:
        import library_index

        items = library_index.scan_library(dict(config or {}))["items"]
    except Exception:
        return []

    def norm(value: Any) -> str:
        try:
            return str(Path(value).resolve()).casefold()
        except (OSError, ValueError):
            return str(value).casefold()

    by_path: dict[str, str] = {}
    for item in items:
        item_id = str(item.get("id") or "")
        if not item_id:
            continue
        candidates: list[Any] = [item.get("transcript_path"), item.get("thumbnail_path")]
        for summary in item.get("summaries", []) or []:
            candidates.append(summary.get("md_path"))
            candidates.append(summary.get("pdf_path"))
        for candidate in candidates:
            if candidate:
                by_path.setdefault(norm(candidate), item_id)

    created: list[str] = []
    seen: set[str] = set()
    for path in paths:
        item_id = by_path.get(norm(path))
        if item_id and item_id not in seen:
            seen.add(item_id)
            created.append(item_id)
    return created


def _export_outcome(result: Any, fallback: str) -> tuple[bool, str]:
    if isinstance(result, dict):
        return bool(result.get("ok")), str(result.get("message") or fallback)
    return bool(getattr(result, "ok", False)), str(getattr(result, "message", "") or fallback)


def auto_export_after_summary(
    summary_path: Any,
    config: dict[str, Any],
    *,
    log_cb: Callable[[str], None] | None = None,
    obsidian_fn: Callable[..., Any] | None = None,
    notion_fn: Callable[..., Any] | None = None,
) -> None:
    """Optional Obsidian/Notion auto-export after a successful summary.

    Failures become scrubbed ``[WARN]`` lines only — a successful AI summary
    is never marked failed because an export target is unavailable (offline,
    missing vault/token, rate limited). The Notion token is resolved inside
    ``notion_exporter`` from the DPAPI vault; it never enters ``config``.
    """
    config = dict(config or {})

    def say(message: str) -> None:
        if log_cb:
            log_cb(message)

    if config.get("obsidian_auto_export") and summary_path:
        try:
            fn = obsidian_fn or (
                lambda path: obsidian_exporter.export_summary_to_obsidian(path, config=config)
            )
            ok, message = _export_outcome(fn(summary_path), "Obsidian export failed")
            if not ok:
                say("[WARN] Obsidian export failed; Markdown summary is intact: "
                    + scrub(message, config).removeprefix("[WARN] ").removeprefix("[WARN]"))
        except Exception as exc:
            say("[WARN] Obsidian export failed; Markdown summary is intact: " + scrub(exc, config))
    if config.get("notion_auto_export") and summary_path:
        try:
            fn = notion_fn or (
                lambda path: notion_exporter.export_summary_to_notion(path, config=config)
            )
            ok, message = _export_outcome(fn(summary_path), "Notion export failed")
            if not ok:
                say("[WARN] Notion export failed; Markdown summary is intact: "
                    + scrub(message, config).removeprefix("[WARN] ").removeprefix("[WARN]"))
        except Exception as exc:
            say("[WARN] Notion export failed; Markdown summary is intact: " + scrub(exc, config))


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
    obsidian_fn: Callable[..., Any] | None = None,
    notion_fn: Callable[..., Any] | None = None,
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
    if summary_path:
        auto_export_after_summary(
            summary_path, config, log_cb=say,
            obsidian_fn=obsidian_fn, notion_fn=notion_fn,
        )
    return True


def effective_custom_prompt(text: str, saved_prompt: str) -> str | None:
    """Return unsaved textbox edits so Generate honours them immediately."""
    return text.strip() if text.strip() and text.strip() != saved_prompt.strip() else None


# ---------------------------------------------------------------------------
# Stage 3: audio transcription (YouTube fallback + meeting/local media intake)
# ---------------------------------------------------------------------------

def transcribe_media_source(
    source: Path | str,
    workdir: Path | str,
    *,
    config: dict[str, Any],
    provider: str,
    api_key: str,
    progress_cb: Callable[[str], None] | None = None,
    cancel_event: Any = None,
) -> stt_engine.SttResult:
    """Prepare one audio/video file and transcribe it with resumable chunks.

    With ffmpeg installed the file always goes through the voice-only extractor
    (ADR 0011 §4). Without ffmpeg a small native ``.mp3``/``.m4a``/``.wav`` is
    uploaded as-is; anything else raises an actionable MediaIntakeError.
    """
    provider = stt_engine.normalize_provider(provider)
    if provider not in stt_engine.STT_KEYLESS_PROVIDERS and not str(api_key or "").strip():
        raise stt_engine.SttAuthError(
            f"Missing {provider} API key. Add it in Settings → Transcription."
        )
    cfg = dict(config or {})
    try:
        minutes = int(cfg.get("stt_chunk_minutes") or 25)
    except (TypeError, ValueError):
        minutes = 25
    status = audio_engine.get_ffmpeg_status()
    prepared = meeting_intake.prepare_audio(
        source,
        workdir,
        ffmpeg_available=bool(status.available),
        chunk_minutes=minutes,
    )
    if progress_cb:
        try:
            progress_cb(f"Transcribing audio with {provider}…")
        except Exception:
            pass
    result = stt_engine.transcribe_chunks(
        prepared.chunks,
        provider=provider,
        api_key=api_key,
        model=str(cfg.get("stt_model") or ""),
        language=str(cfg.get("stt_language") or "id_en"),
        diarize=bool(cfg.get("stt_diarize", True)),
        region=str(cfg.get("stt_speechmatics_region") or "eu1"),
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )
    if prepared.duration_sec and not result.duration_sec:
        result.duration_sec = float(prepared.duration_sec)
    return result


def _transcript_body(result: stt_engine.SttResult) -> str:
    body = str(result.markdown or "").strip()
    if body:
        return body
    if result.segments:
        return stt_engine.render_transcript_markdown(result.segments)
    return "_No speech detected._"


def transcribe_video_fallback(
    video_id: str,
    info: dict[str, Any],
    config: dict[str, Any],
    *,
    cookies_path: str = "",
    temp_root: Path | str | None = None,
    progress_cb: Callable[[str], None] | None = None,
    log_cb: Callable[[str], None] | None = None,
    direct_fn: Callable[..., Any] | None = None,
    download_fn: Callable[..., Path] | None = None,
    transcribe_fn: Callable[..., stt_engine.SttResult] | None = None,
    cancel_event: Any = None,
) -> dict[str, Any]:
    """STT fallback for a YouTube video with no usable caption track.

    Path A (Gemini, no cookies): the public URL is sent as ``fileData.fileUri``
    with zero download. Any failure — unlisted, private, age-gated, provider
    error — transparently falls back to Path B: audio-only yt-dlp download,
    voice normalization, chunked STT, transcript save and archive append.
    """
    cfg = dict(config or {})
    info = dict(info or {})

    def say(message: str) -> None:
        if log_cb:
            log_cb(message)

    provider = stt_engine.normalize_provider(cfg.get("stt_provider") or "gemini")
    api_key, _status, _reused = stt_engine.resolve_stt_key(provider, cfg)
    if provider not in stt_engine.STT_KEYLESS_PROVIDERS and not str(api_key or "").strip():
        raise NoCaptionFallbackError(
            "No captions are available and the "
            f"{provider} STT key is missing. Add it in Settings → Transcription "
            "to transcribe this video automatically."
        )

    workdir = (
        Path(temp_root)
        if temp_root is not None
        else audio_engine.AUDIO_TMP_DIR / f"yt_{video_id}"
    )
    workdir.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = []
    result: stt_engine.SttResult | None = None
    transcript_path: Path | None = None
    archived = False
    cancelled_flag = False

    def payload() -> dict[str, Any]:
        return {
            "transcript_path": transcript_path,
            "provider": provider,
            "model": result.model if result is not None else "",
            "partial": True if cancelled_flag else (
                bool(result.partial) if result is not None else True
            ),
            "chunks_completed": result.chunks_completed if result is not None else 0,
            "chunks_total": result.chunks_total if result is not None else 0,
            "duration_sec": (
                float(result.duration_sec or duration or 0.0)
                if result is not None else float(duration or 0.0)
            ),
            "workdir": str(workdir),
            "warnings": warnings,
            "cancelled": cancelled_flag,
            "archived": archived,
        }

    def cancel_now() -> bool:
        nonlocal cancelled_flag
        if not _cancelled(cancel_event):
            return False
        cancelled_flag = True
        warnings.append(
            "Cancelled before the transcript was saved; the checkpoint/temp "
            "audio is kept for resume."
        )
        return True

    url = str(info.get("webpage_url") or ytdlp_engine.youtube_url(video_id)).strip()
    language = str(cfg.get("stt_language") or "id_en")
    diarize = bool(cfg.get("stt_diarize", True))
    model = str(cfg.get("stt_model") or "")
    try:
        duration = float(info.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0

    if cancel_now():
        return payload()

    if provider == "gemini" and not str(cookies_path or "").strip():
        try:
            if progress_cb:
                progress_cb("Transcribing the public YouTube URL directly with Gemini…")
            direct = direct_fn or stt_engine.transcribe_youtube_url_gemini
            result = direct(
                url,
                api_key,
                model=model,
                language=language,
                diarize=diarize,
                duration_sec=duration,
            )
        except stt_engine.SttError as exc:
            say(
                "[WARN] Gemini direct URL failed ("
                + scrub(exc, cfg)
                + "); falling back to audio download + STT."
            )
            result = None

    if result is None:
        if cancel_now():
            return payload()
        if progress_cb:
            progress_cb("Downloading the original audio track…")
        downloader = download_fn or (
            lambda vid, folder, cookies: ytdlp_engine.download_audio_only(
                vid, temp_dir=Path(folder), cookies_path=cookies
            )
        )
        source = downloader(video_id, workdir, cookies_path)
        if cancel_now():
            return payload()
        transcriber = transcribe_fn or (
            lambda src, folder, **kwargs: transcribe_media_source(
                src, folder, progress_cb=progress_cb, **kwargs
            )
        )
        result = transcriber(
            Path(source), workdir, config=cfg, provider=provider,
            api_key=api_key, cancel_event=cancel_event,
        )

    warnings.extend(str(item) for item in result.warnings)
    # A cancel during the last STT call must not persist a half-baked
    # transcript or poison the archive; the checkpoint stays resumable.
    if cancel_now():
        result.warnings = warnings
        return payload()

    title = str(info.get("title") or video_id).strip() or video_id
    channel = str(info.get("channel") or info.get("uploader") or "").strip()
    published = format_date(info.get("upload_date"))
    markdown = meeting_intake.render_stt_transcript_markdown(
        title=title,
        date=published,
        channel=channel,
        body=_transcript_body(result),
        provider=provider,
        model=result.model,
        duration_sec=float(result.duration_sec or duration or 0.0),
        video_id=video_id,
        url=url,
        language=language,
        source_type="youtube",
    )
    try:
        target = build_transcript_path(
            resolve_output_dir(cfg), channel, published, title
        )
        transcript_path = meeting_intake.write_transcript(target, markdown)
        if result.partial:
            # A partial transcript is still useful, but the video is NOT
            # complete: leave the archive alone so a re-run resumes.
            warnings.append(
                "Partial transcription: the archive was not updated; re-run "
                "the same video to resume from the checkpoint."
            )
        else:
            append_archive(video_id)
            archived = True
    finally:
        if cancelled_flag or result.partial:
            warnings.append(f"Temporary audio kept for resume at {workdir}")
        elif cfg.get("stt_delete_temp_audio", True):
            try:
                audio_engine.cleanup_audio_workdir(workdir)
            except Exception as exc:
                warnings.append(f"Could not remove temporary audio: {exc}")
        else:
            warnings.append(f"Temporary audio kept at {workdir}")
        result.warnings = warnings

    for warning in warnings:
        say("[WARN] " + str(warning))

    return payload()


# ---------------------------------------------------------------------------
# Stage 3: local meeting / local media intake pipeline
# ---------------------------------------------------------------------------

@dataclass
class MediaJobResult:
    """Structured outcome of one meeting/local-media transcription job."""

    ok: bool
    transcript_path: Path | None = None
    summary_path: Path | None = None
    document_dir: Path | None = None
    provider: str = ""
    model: str = ""
    partial: bool = False
    message: str = ""
    warnings: list[str] = field(default_factory=list)


def _cancelled(cancel_event: Any) -> bool:
    if cancel_event is None:
        return False
    probe = getattr(cancel_event, "is_set", None)
    return bool(probe()) if callable(probe) else bool(cancel_event)


def run_media_pipeline(
    file_path: Path | str,
    config: dict[str, Any],
    *,
    mode: str = "meeting",
    title: str = "",
    participants: Any = None,
    preset_id: str = "meeting_mom",
    auto_summarize: bool = True,
    workdir: Path | str | None = None,
    progress_cb: Callable[[str], None] | None = None,
    log_cb: Callable[[str], None] | None = None,
    cancel_event: Any = None,
    summarize_fn: Callable[..., Any] | None = None,
    export_fn: Callable[..., Any] | None = None,
) -> MediaJobResult:
    """Transcribe one local meeting/media file and optionally summarize it.

    Live progress is emitted through ``progress_cb`` in a fixed order
    (extract -> transcribe -> save -> summarize -> export) so the UI can drive
    the media stepper. A successful transcript is always kept, even when the
    optional summary or export fails (warn-only).
    """
    cfg = dict(config or {})

    def report(message: str) -> None:
        if progress_cb:
            try:
                progress_cb(message)
            except Exception:
                pass

    def warn(message: str) -> None:
        warnings.append(str(message))
        if log_cb:
            try:
                log_cb("[WARN] " + str(message))
            except Exception:
                pass

    info = meeting_intake.validate_media_file(file_path)
    resolved_mode = meeting_intake.resolve_mode(mode)
    resolved_title = meeting_intake.clean_title(title or info["title"])
    plan = meeting_intake.media_output_plan(
        resolve_output_dir(cfg), resolved_mode, resolved_title
    )
    # The plan may have trimmed the title to satisfy MAX_PATH; use the exact
    # title that the folder/file names use so a re-summary targets the same stem.
    resolved_title = plan["safe_title"]
    provider = stt_engine.normalize_provider(cfg.get("stt_provider") or "gemini")
    api_key, key_status, _reused = stt_engine.resolve_stt_key(provider, cfg)
    if provider not in stt_engine.STT_KEYLESS_PROVIDERS and not str(api_key or "").strip():
        raise meeting_intake.MediaIntakeError(
            f"Missing {provider} STT API key ({key_status}). "
            "Add it in Settings → Transcription, then start the job again."
        )
    if _cancelled(cancel_event):
        return MediaJobResult(False, message="Cancelled before transcription started.")

    folder = (
        Path(workdir)
        if workdir is not None
        else audio_engine.create_audio_workdir(
            f"{resolved_mode}-{plan['safe_title'][:40]}"
        )
    )
    warnings: list[str] = []
    result: stt_engine.SttResult | None = None
    transcript_path: Path | None = None
    summary_path: Path | None = None
    message = ""
    try:
        report("Extracting audio…")
        report("Transcribing audio…")
        result = transcribe_media_source(
            Path(info["path"]),
            folder,
            config=cfg,
            provider=provider,
            api_key=api_key,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )
        warnings.extend(str(item) for item in result.warnings)
        if _cancelled(cancel_event):
            return MediaJobResult(
                False, message="Cancelled after transcription; no transcript written.",
                partial=True, warnings=warnings,
            )
        report("Saving transcript…")
        markdown = meeting_intake.render_stt_transcript_markdown(
            title=resolved_title,
            date=plan["date"],
            channel=meeting_intake.mode_label(resolved_mode),
            body=_transcript_body(result),
            mode=resolved_mode,
            participants=participants,
            provider=provider,
            model=result.model,
            duration_sec=result.duration_sec,
            language=str(cfg.get("stt_language") or ""),
            source_type=resolved_mode,
            source_name=info["name"],
        )
        transcript_path = meeting_intake.write_transcript(
            plan["transcript_path"], markdown
        )
        message = "Transcript saved."

        if auto_summarize and not _cancelled(cancel_event):
            report("Summarizing…")
            outcome = (summarize_fn or summarize_file)(
                transcript_path,
                cfg,
                preset_key=preset_id,
                participants=participants,
                overwrite=True,
                progress_cb=progress_cb,
                log_cb=log_cb,
                cancel_event=cancel_event,
                visual_planner=True,
            )
            outcome_status = str(getattr(outcome, "status", "error"))
            candidate = getattr(outcome, "summary_path", None)
            if outcome_status == "success" and candidate:
                summary_path = Path(candidate)
                report("Exporting…")
                try:
                    (export_fn or auto_export_after_summary)(
                        summary_path, cfg, log_cb=log_cb
                    )
                except Exception as exc:
                    warn("Export failed; the summary is intact: " + scrub(exc, cfg))
                message = "Transcript and summary saved."
            elif outcome_status == "cancelled":
                message = "Transcript saved; summary cancelled."
            else:
                message = "Transcript saved; summary failed."
                warn(
                    f"Summary {outcome_status}: "
                    + scrub(getattr(outcome, "message", ""), cfg)
                )
        return MediaJobResult(
            ok=True,
            transcript_path=transcript_path,
            summary_path=summary_path,
            document_dir=Path(plan["document_dir"]),
            provider=provider,
            model=result.model,
            partial=bool(result.partial),
            message=message,
            warnings=warnings,
        )
    finally:
        if cfg.get("stt_delete_temp_audio", True):
            if result is not None and result.partial:
                warnings.append(f"Temporary audio kept for resume at {folder}")
            else:
                try:
                    audio_engine.cleanup_audio_workdir(folder)
                except Exception as exc:
                    warnings.append(f"Could not remove temporary audio: {exc}")
        else:
            warnings.append(f"Temporary audio kept at {folder}")


def coerce_chunk_limit(value: Any) -> int:
    """Clamp a user-entered chunk limit to the supported range."""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        number = 30000
    return max(AI_CHUNK_MIN, min(AI_CHUNK_MAX, number))
