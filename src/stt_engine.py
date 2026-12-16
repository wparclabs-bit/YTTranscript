"""Cloud speech-to-text: four pure-REST adapters, checkpoints and DPAPI keys.

Phase A providers (ADR 0011 §2) are all plain HTTPS/JSON over the existing
``requests`` dependency: Gemini, Speechmatics, Deepgram and AssemblyAI. No
vendor SDK and no gRPC is imported.

The engine is intentionally UI-free. ``transcribe_chunks`` owns the resumable
per-chunk loop, polite inter-chunk throttling, 429/5xx backoff and the atomic
checkpoint store at ``data/stt_checkpoints/``. Provider adapters only turn one
audio chunk into ``TranscriptSegment`` rows with chunk-local timestamps.

Security: API keys are passed in as plaintext for one call, never written to a
checkpoint/config file, never included in an exception message, and every HTTP
error body is scrubbed with :func:`secret_safety.sanitize`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode, urlparse

import requests

import secret_vault
from config_manager import (
    DATA_DIR,
    STT_LANGUAGES,
    STT_PROVIDERS,
    STT_SPEECHMATICS_REGIONS,
    atomic_write_text,
)
from secret_safety import sanitize

CHECKPOINT_DIR = DATA_DIR / "stt_checkpoints"
CHECKPOINT_VERSION = 1
STT_VAULT_PREFIX = "stt:"

# Phase B Slice B1 (ADR 0012): keyless providers never touch the DPAPI vault.
STT_KEYLESS_PROVIDERS = frozenset({"whisper_local"})

GEMINI_DEFAULT_MODEL = "gemini-3.8-flash"
GEMINI_FALLBACK_MODEL = "gemini-2.5-flash"
GEMINI_INLINE_LIMIT = 10 * 1024 * 1024
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_UPLOAD_URL = "https://generativelanguage.googleapis.com/upload/v1beta/files"

SPEECHMATICS_BASE = "https://{region}.asr.api.speechmatics.com/v2"
DEEPGRAM_LISTEN_URL = "https://api.deepgram.com/v1/listen"
ASSEMBLYAI_BASE = "https://api.assemblyai.com/v2"

DEFAULT_MODELS = {
    "gemini": GEMINI_DEFAULT_MODEL,
    "speechmatics": "enhanced",
    "deepgram": "nova-3",
    "assemblyai": "universal-2",
    # Local GGML filename (ADR 0012 §3); resolved via whisper_local catalog.
    "whisper_local": "ggml-small.bin",
}

TIMEOUT = (10, 120)
PROBE_TIMEOUT = (5, 15)
POLL_TIMEOUT = 900.0
POLL_INTERVAL = 1.5
MIN_INTER_CHUNK_SEC = 3.0
MAX_RETRIES = 4
RETRY_BASE = 1.5
RETRY_MAX = 30.0
MERGE_GAP_SEC = 1.2
SPEAKER_TURN_GAP_SEC = 1.5

TRANSIENT_STATUSES = {408, 425, 429, 500, 502, 503, 504}
AUTH_STATUSES = {401, 403}

TIMESTAMP_RE = re.compile(
    r"^\s*\[?(\d{1,3}):(\d{2})(?::(\d{2}))?\]?\s*"
)
SPEAKER_RE = re.compile(
    r"^(?:\*\*)?\[?(Speaker\s*[A-Za-z0-9]+|S\d+)\]?(?:\*\*)?\s*[:\-–]\s*",
    re.IGNORECASE,
)
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
MODEL_RE = re.compile(r"[A-Za-z0-9._:-]{1,80}")

ProgressCallback = Callable[[str], None]


class SttError(RuntimeError):
    """Recoverable STT failure with a scrubbed, user-facing message."""


class SttAuthError(SttError):
    """401/403 or a missing key."""


class SttRateLimitError(SttError):
    """429 after the retry budget was exhausted."""


class SttRequestError(SttError):
    """A non-retryable provider response (status + scrubbed detail)."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class SttPartialError(SttError):
    """Strict-mode failure carrying the completed partial result."""

    def __init__(self, message: str, *, result: "SttResult") -> None:
        super().__init__(message)
        self.result = result


@dataclass(frozen=True)
class TranscriptSegment:
    start_sec: float
    end_sec: float
    speaker: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_sec": round(float(self.start_sec), 3),
            "end_sec": round(float(self.end_sec), 3),
            "speaker": self.speaker,
            "text": self.text,
        }


@dataclass
class ChunkTranscript:
    segments: list[TranscriptSegment]
    model: str
    warnings: list[str] = field(default_factory=list)


@dataclass
class SttResult:
    provider: str
    model: str
    segments: list[TranscriptSegment]
    markdown: str
    duration_sec: float
    chunks_completed: int
    chunks_total: int
    partial: bool = False
    checkpoint_path: str = ""
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "segments": [segment.to_dict() for segment in self.segments],
            "markdown": self.markdown,
            "duration_sec": round(float(self.duration_sec), 3),
            "chunks_completed": self.chunks_completed,
            "chunks_total": self.chunks_total,
            "partial": self.partial,
            "checkpoint_path": self.checkpoint_path,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class SttConnectionResult:
    ok: bool
    message: str
    status_code: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "message": self.message, "status_code": self.status_code}


# ---------------------------------------------------------------------------
# Keys / safe status
# ---------------------------------------------------------------------------

def vault_key(provider: str) -> str:
    return f"{STT_VAULT_PREFIX}{provider}"


def normalize_provider(provider: Any) -> str:
    value = str(provider or "").strip().lower()
    if value not in STT_PROVIDERS:
        raise SttError(f"Unknown STT provider: {value or '(empty)'}")
    return value


def _gemini_ai_keys(config: dict[str, Any] | None) -> list[tuple[str, str]]:
    """Return ``(plaintext, hidden_hint)`` for every configured Gemini AI profile."""
    config = dict(config or {})
    candidates: list[tuple[str, str]] = []
    for profile in config.get("ai_profiles") or []:
        if not isinstance(profile, dict):
            continue
        kind = str(profile.get("kind") or "").strip().lower()
        base = str(profile.get("base_url") or "").lower()
        if kind != "gemini" and "generativelanguage.googleapis.com" not in base:
            continue
        profile_id = str(profile.get("id") or "").strip()
        if not profile_id:
            continue
        plaintext, status = secret_vault.get_secret(profile_id)
        if status == secret_vault.STATUS_CONFIGURED and plaintext:
            _status, hint = secret_vault.get_status_and_hint(profile_id)
            candidates.append((plaintext.strip(), hint))
    return candidates


def resolve_stt_key(
    provider: str,
    config: dict[str, Any] | None = None,
) -> tuple[str, str, bool]:
    """Resolve a usable STT key without ever exposing it.

    Returns ``(plaintext_or_empty, status, reused_from_ai)``. Status is one of
    ``configured | missing | locked_other_pc | reusing_ai_profile``.
    """
    provider = normalize_provider(provider)
    if provider in STT_KEYLESS_PROVIDERS:
        # Keyless local provider: never read the vault (ADR 0012 §4).
        return "", "configured", False
    plaintext, status = secret_vault.get_secret(vault_key(provider))
    if status == "configured" and plaintext:
        secret_vault.track_secret(plaintext.strip())
        return plaintext.strip(), "configured", False
    if status == "locked_other_pc":
        return "", "locked_other_pc", False
    if status == "corrupt":
        return "", "corrupt", False

    cfg = dict(config or {})
    if provider == "gemini" and bool(cfg.get("stt_reuse_gemini_ai_key", True)):
        candidates = _gemini_ai_keys(cfg)
        if candidates:
            secret_vault.track_secret(candidates[0][0])
            return candidates[0][0], "reusing_ai_profile", True
    return "", "missing", False


def stt_key_statuses(config: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Write-only status map for all providers (no raw keys)."""
    cfg = dict(config or {})
    statuses: dict[str, dict[str, Any]] = {}
    for provider in STT_PROVIDERS:
        if provider in STT_KEYLESS_PROVIDERS:
            statuses[provider] = {
                "status": "configured",
                "hint": "local",
                "reused_from_ai": False,
            }
            continue
        status, hint = secret_vault.get_status_and_hint(vault_key(provider))
        reused = False
        if status == "locked_other_pc":
            hint = ""
        elif status != "configured" and provider == "gemini" and bool(
            cfg.get("stt_reuse_gemini_ai_key", True)
        ):
            candidates = _gemini_ai_keys(cfg)
            if candidates:
                status = "reusing_ai_profile"
                hint = candidates[0][1]
                reused = True
        if status not in ("configured", "reusing_ai_profile"):
            hint = ""
        statuses[provider] = {
            "status": status,
            "hint": hint,
            "reused_from_ai": reused,
        }
    return statuses


def stt_readiness(config: dict[str, Any] | None = None) -> dict[str, dict[str, bool]]:
    """Boolean-only readiness map for the pre-flight UI.

    Uses exactly the same resolver as ``transcribe_media_source`` /
    ``start_media_job`` so a readiness badge can never disagree with a job.
    It deliberately exposes no key, hint, prefix or length — only flags.
    """
    cfg = dict(config or {})
    readiness: dict[str, dict[str, bool]] = {}
    for provider in STT_PROVIDERS:
        if provider in STT_KEYLESS_PROVIDERS:
            try:
                import whisper_local

                readiness[provider] = whisper_local.local_readiness(cfg)
            except Exception:
                readiness[provider] = {
                    "ready": False, "configured": True,
                    "reused_from_ai": False, "locked": False,
                }
            continue
        try:
            key, status, reused = resolve_stt_key(provider, cfg)
        except Exception:
            key, status, reused = "", "missing", False
        finally:
            secret_vault.untrack_secret(key)
        readiness[provider] = {
            "ready": bool(str(key or "").strip()),
            "configured": status == "configured",
            "reused_from_ai": bool(reused),
            "locked": status == "locked_other_pc",
        }
    return readiness


# ---------------------------------------------------------------------------
# Segment normalization / markdown
# ---------------------------------------------------------------------------

def normalize_speaker_label(raw: Any) -> str:
    """Normalize ``S1``/``Speaker A``/``0``/``1`` into ``Speaker N``."""
    text = str(raw or "").strip().strip("[]*").strip()
    if not text:
        return ""
    lowered = text.lower()
    if lowered in {"none", "unknown", "null", "n/a"}:
        return ""
    match = re.fullmatch(r"s\s*(\d+)", lowered)
    if match:
        return f"Speaker {max(1, int(match.group(1)))}"
    match = re.fullmatch(r"speaker\s*([a-z0-9]+)", lowered)
    if match:
        value = match.group(1)
        if value.isdigit():
            number = int(value)
            return f"Speaker {number if number >= 1 else 1}"
        if len(value) == 1 and value.isalpha():
            return f"Speaker {ord(value) - ord('a') + 1}"
        return ""
    if text.isdigit():
        return f"Speaker {int(text) + 1}"
    if len(text) == 1 and text.isalpha():
        return f"Speaker {ord(lowered) - ord('a') + 1}"
    return ""


class SpeakerMapper:
    """Deterministic global mapping for unknown raw labels."""

    def __init__(self) -> None:
        self._assignments: dict[str, str] = {}
        self._next = 1

    def map(self, raw: Any) -> str:
        text = str(raw or "").strip()
        canonical = normalize_speaker_label(text)
        if canonical:
            return canonical
        if not text:
            return ""
        if text not in self._assignments:
            self._assignments[text] = f"Speaker {self._next}"
            self._next += 1
        return self._assignments[text]


def format_timestamp(seconds: Any) -> str:
    try:
        total = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        total = 0
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def render_transcript_markdown(segments: list[TranscriptSegment]) -> str:
    lines: list[str] = []
    for segment in segments:
        text = re.sub(r"\s+", " ", str(segment.text or "")).strip()
        if not text:
            continue
        stamp = f"[{format_timestamp(segment.start_sec)}]"
        speaker = normalize_speaker_label(segment.speaker)
        if speaker:
            lines.append(f"{stamp} **[{speaker}]**: {text}")
        else:
            lines.append(f"{stamp} {text}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# HTTP seam + retry policy
# ---------------------------------------------------------------------------

def _status_of(response: Any) -> int | None:
    try:
        return int(response.status_code)
    except (TypeError, ValueError, AttributeError):
        return None


def _retry_after_seconds(response: Any) -> float | None:
    headers = getattr(response, "headers", {}) or {}
    raw = headers.get("Retry-After") or headers.get("retry-after")
    if raw is None:
        return None
    text = str(raw).strip()
    try:
        value = float(text)
        return max(0.0, value)
    except (TypeError, ValueError):
        pass
    try:
        when = parsedate_to_datetime(text)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def _response_detail(response: Any, api_key: str = "") -> str:
    text = str(getattr(response, "text", "") or "").strip()
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text)
    return sanitize(text[:500], api_key)


def _http_error(status: int, response: Any, api_key: str) -> SttError:
    detail = _response_detail(response, api_key)
    message = f"Provider returned HTTP {status}" + (f": {detail}" if detail else "")
    if status in AUTH_STATUSES:
        return SttAuthError(message)
    if status == 429:
        return SttRateLimitError(message)
    return SttRequestError(message, status)


def _scrubbed_error(exc: SttError, api_key: str) -> SttError:
    """Re-wrap an adapter error with exact-value key scrubbing.

    Some provider keys (Deepgram / Speechmatics / AssemblyAI shapes) match no
    token pattern in ``secret_safety``, so a raised message that embeds the
    active key can only be redacted by exact value. This boundary applies to
    every adapter, including any future one, and never keeps the original
    exception as ``__cause__`` (a traceback would print the raw message).
    """
    if isinstance(exc, SttPartialError):
        return exc
    message = sanitize(exc, api_key, extra_secrets=[api_key])
    if isinstance(exc, SttRequestError):
        return SttRequestError(message, exc.status_code)
    if isinstance(exc, SttAuthError):
        return SttAuthError(message)
    if isinstance(exc, SttRateLimitError):
        return SttRateLimitError(message)
    return SttError(message)


def _request_with_retry(
    method: str,
    url: str,
    *,
    api_key: str = "",
    max_retries: int = MAX_RETRIES,
    retry_base: float = RETRY_BASE,
    retry_max: float = RETRY_MAX,
    timeout: Any = TIMEOUT,
    **kwargs: Any,
) -> Any:
    """Single HTTP seam with Retry-After + exponential backoff.

    Retries are bounded. 401/403 fail immediately; other 4xx fail immediately;
    429 and transient 5xx/network errors retry.
    """
    last_error: SttError | None = None
    for attempt in range(max(0, max_retries) + 1):
        try:
            response = requests.request(method, url, timeout=timeout, **kwargs)
        except requests.RequestException as exc:
            last_error = SttError(sanitize(f"Network error: {exc}", api_key))
            if attempt >= max_retries:
                raise last_error from exc
            time.sleep(min(retry_base * (2 ** attempt), retry_max))
            continue

        status = _status_of(response)
        if status is None or status < 400:
            return response

        error = _http_error(status, response, api_key)
        if status == 429:
            last_error = error
            if attempt >= max_retries:
                raise error
            delay = _retry_after_seconds(response)
            if delay is None:
                delay = retry_base * (2 ** attempt)
            time.sleep(min(delay, retry_max))
            continue
        if status in TRANSIENT_STATUSES and attempt < max_retries:
            last_error = error
            time.sleep(min(retry_base * (2 ** attempt), retry_max))
            continue
        raise error
    raise last_error or SttError("Provider request failed")


def _json_payload(response: Any, api_key: str) -> dict[str, Any]:
    try:
        payload = response.json()
    except (ValueError, TypeError) as exc:
        raise SttError(sanitize(f"Provider returned malformed JSON: {exc}", api_key)) from exc
    if not isinstance(payload, dict):
        raise SttError("Provider returned an unexpected JSON payload")
    return payload


def _sleep(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


# ---------------------------------------------------------------------------
# Gemini
# ---------------------------------------------------------------------------

LANGUAGE_PROMPTS = {
    "id_en": (
        "Transcribe the audio verbatim. The speakers may mix Indonesian and English; "
        "preserve both languages exactly as spoken and never translate."
    ),
    "id": "Transcribe the audio verbatim in Indonesian and never translate it.",
    "en": "Transcribe the audio verbatim in English and never translate it.",
    "auto": (
        "Detect the spoken language automatically and transcribe verbatim in the "
        "original language; never translate."
    ),
}


def build_gemini_prompt(language: str = "id_en", diarize: bool = True) -> str:
    language = language if language in LANGUAGE_PROMPTS else "id_en"
    lines = [
        "You are a precise meeting transcription engine.",
        LANGUAGE_PROMPTS[language],
        "Return only the transcript, with no preamble, notes or markdown fences.",
        "Prefix every paragraph with a [MM:SS] timestamp measured from the start of this audio.",
    ]
    if diarize:
        lines.append(
            "Label each speaker turn as [Speaker 1], [Speaker 2], ... and keep a "
            "consistent label for the same voice."
        )
    else:
        lines.append("Do not add speaker labels.")
    return "\n".join(lines)


def _parse_timestamp(match: re.Match[str]) -> float:
    first, second, third = match.group(1), match.group(2), match.group(3)
    if third is None:
        return int(first) * 60 + int(second)
    return int(first) * 3600 + int(second) * 60 + int(third)


def _clean_line_text(value: str) -> str:
    text = str(value or "").strip()
    text = re.sub(r"^\*+|\*+$", "", text).strip()
    return re.sub(r"\s+", " ", text)


def parse_labelled_transcript(
    text: str,
    *,
    duration_sec: float = 0.0,
    diarize: bool = True,
) -> list[TranscriptSegment]:
    """Parse Gemini's ``[MM:SS] [Speaker N]: text`` output into segments."""
    rows: list[tuple[float, str, str]] = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("```"):
            continue
        match = TIMESTAMP_RE.match(line)
        start = _parse_timestamp(match) if match else None
        rest = line[match.end():].strip() if match else line
        speaker = ""
        speaker_match = SPEAKER_RE.match(rest)
        if speaker_match:
            speaker = speaker_match.group(1)
            rest = rest[speaker_match.end():].strip()
        rest = _clean_line_text(rest)
        if start is None:
            if rows and rest:
                previous_start, previous_speaker, previous_text = rows[-1]
                rows[-1] = (
                    previous_start,
                    previous_speaker,
                    f"{previous_text} {rest}".strip(),
                )
            elif rest:
                rows.append((0.0, speaker, rest))
            continue
        if rest:
            rows.append((start, speaker, rest))

    segments: list[TranscriptSegment] = []
    for index, (start, speaker, body) in enumerate(rows):
        next_start = rows[index + 1][0] if index + 1 < len(rows) else None
        end = next_start if next_start is not None and next_start >= start else max(
            start, float(duration_sec or 0.0)
        )
        segments.append(TranscriptSegment(
            start_sec=float(start),
            end_sec=float(end),
            speaker=speaker if diarize else "",
            text=body,
        ))
    return segments


def _gemini_headers(api_key: str) -> dict[str, str]:
    return {"x-goog-api-key": api_key, "Content-Type": "application/json"}


def _gemini_generate(
    api_key: str,
    model: str,
    parts: list[dict[str, Any]],
    *,
    timeout: Any = TIMEOUT,
) -> tuple[str, str]:
    """Return ``(text, model_used)``, falling back once on a 404 model error."""
    requested = model or GEMINI_DEFAULT_MODEL

    def call(candidate: str) -> str:
        url = f"{GEMINI_API_BASE}/models/{candidate}:generateContent"
        body = {
            "contents": [{"parts": parts}],
            "generationConfig": {"temperature": 0.1},
        }
        response = _request_with_retry(
            "POST", url, api_key=api_key, headers=_gemini_headers(api_key),
            json=body, timeout=timeout,
        )
        payload = _json_payload(response, api_key)
        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise SttError("Gemini returned no transcript candidates")
        content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
        response_parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(response_parts, list):
            raise SttError("Gemini returned an unexpected transcript payload")
        text = "\n".join(
            str(part.get("text") or "")
            for part in response_parts
            if isinstance(part, dict) and part.get("text")
        ).strip()
        if not text:
            raise SttError("Gemini returned an empty transcript")
        return text

    try:
        return call(requested), requested
    except SttRequestError as exc:
        if exc.status_code == 404 and requested != GEMINI_FALLBACK_MODEL:
            return call(GEMINI_FALLBACK_MODEL), GEMINI_FALLBACK_MODEL
        raise


def _gemini_upload_file(
    api_key: str,
    audio_bytes: bytes,
    *,
    mime_type: str,
    display_name: str,
    timeout: Any = TIMEOUT,
) -> tuple[str, str]:
    """Multipart Files API upload + ACTIVE polling; returns ``(name, uri)``."""
    boundary = f"ytstt-{uuid.uuid4().hex}"
    metadata = json.dumps({
        "file": {"display_name": display_name, "mime_type": mime_type},
    }).encode("utf-8")
    body = (
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode("utf-8")
        + metadata
        + f"\r\n--{boundary}\r\nContent-Type: {mime_type}\r\n\r\n".encode("utf-8")
        + audio_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )
    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": f"multipart/related; boundary={boundary}",
    }
    response = _request_with_retry(
        "POST",
        GEMINI_UPLOAD_URL,
        api_key=api_key,
        headers=headers,
        data=body,
        timeout=timeout,
    )
    payload = _json_payload(response, api_key)
    file_info = payload.get("file") if isinstance(payload.get("file"), dict) else payload
    name = str(file_info.get("name") or "").strip()
    uri = str(file_info.get("uri") or "").strip()
    state = str(file_info.get("state") or "").upper()
    try:
        deadline = time.monotonic() + POLL_TIMEOUT
        while name and state in {"PROCESSING", "PENDING"} and time.monotonic() < deadline:
            _sleep(POLL_INTERVAL)
            poll = _request_with_retry(
                "GET", f"{GEMINI_API_BASE}/{name}",
                api_key=api_key, headers={"x-goog-api-key": api_key}, timeout=timeout,
            )
            file_info = _json_payload(poll, api_key)
            if isinstance(file_info.get("file"), dict):
                file_info = file_info["file"]
            name = str(file_info.get("name") or name)
            uri = str(file_info.get("uri") or uri)
            state = str(file_info.get("state") or "").upper()
        if state and state not in {"ACTIVE", "SUCCEEDED"}:
            raise SttError(f"Gemini file processing ended in state {state or 'unknown'}")
        if not name or not uri:
            raise SttError("Gemini Files API did not return a usable file")
        return name, uri
    except Exception:
        # The upload may have succeeded even when polling failed; never leak it.
        if name:
            _gemini_delete_file(api_key, name)
        raise


def _gemini_delete_file(api_key: str, name: str) -> None:
    if not name:
        return
    try:
        _request_with_retry(
            "DELETE", f"{GEMINI_API_BASE}/{name}",
            api_key=api_key, headers={"x-goog-api-key": api_key},
            max_retries=0, timeout=PROBE_TIMEOUT,
        )
    except Exception:
        pass  # cleanup must never mask the transcription result


def _transcribe_gemini(
    audio_path: Path,
    *,
    api_key: str,
    model: str,
    language: str,
    diarize: bool,
    duration_sec: float,
    timeout: Any = TIMEOUT,
) -> ChunkTranscript:
    audio_bytes = Path(audio_path).read_bytes()
    prompt = build_gemini_prompt(language, diarize)
    uploaded_name = ""
    try:
        if len(audio_bytes) <= GEMINI_INLINE_LIMIT:
            parts = [
                {"text": prompt},
                {"inlineData": {
                    "mimeType": "audio/mpeg",
                    "data": base64.b64encode(audio_bytes).decode("ascii"),
                }},
            ]
        else:
            uploaded_name, file_uri = _gemini_upload_file(
                api_key, audio_bytes,
                mime_type="audio/mpeg", display_name=Path(audio_path).name, timeout=timeout,
            )
            parts = [
                {"text": prompt},
                {"fileData": {"mimeType": "audio/mpeg", "fileUri": file_uri}},
            ]
        text, model_used = _gemini_generate(api_key, model, parts, timeout=timeout)
    finally:
        if uploaded_name:
            _gemini_delete_file(api_key, uploaded_name)
    return ChunkTranscript(
        segments=parse_labelled_transcript(
            text, duration_sec=duration_sec, diarize=diarize
        ),
        model=model_used,
    )


def _youtube_url_allowed(url: str) -> bool:
    try:
        parsed = urlparse(str(url or "").strip())
    except ValueError:
        return False
    return parsed.scheme == "https" and (parsed.hostname or "").lower() in YOUTUBE_HOSTS


def transcribe_youtube_url_gemini(
    url: str,
    api_key: str,
    *,
    model: str = "",
    language: str = "id_en",
    diarize: bool = True,
    duration_sec: float = 0.0,
    timeout: Any = TIMEOUT,
) -> SttResult:
    """Transcribe a public YouTube URL directly via ``fileData.fileUri``.

    Ready for Stage 3's no-caption fallback. Returns a complete one-chunk
    ``SttResult``; no audio is downloaded or uploaded by this app.
    """
    target = str(url or "").strip()
    if not _youtube_url_allowed(target):
        raise SttError("Gemini direct YouTube transcription requires an https YouTube URL")
    if not str(api_key or "").strip():
        raise SttAuthError("Missing Gemini API key")
    requested_model = str(model or "").strip()
    model = requested_model if MODEL_RE.fullmatch(requested_model) else GEMINI_DEFAULT_MODEL
    parts = [
        {"text": build_gemini_prompt(language, diarize)},
        {"fileData": {"mimeType": "video/*", "fileUri": target}},
    ]
    text, model_used = _gemini_generate(api_key, model, parts, timeout=timeout)
    segments = parse_labelled_transcript(
        text, duration_sec=duration_sec, diarize=diarize
    )
    mapper = SpeakerMapper()
    normalized = [
        TranscriptSegment(
            segment.start_sec, segment.end_sec, mapper.map(segment.speaker), segment.text
        )
        for segment in segments
    ]
    return SttResult(
        provider="gemini",
        model=model_used,
        segments=normalized,
        markdown=render_transcript_markdown(normalized),
        duration_sec=float(duration_sec or (normalized[-1].end_sec if normalized else 0.0)),
        chunks_completed=1,
        chunks_total=1,
    )


# ---------------------------------------------------------------------------
# Speechmatics
# ---------------------------------------------------------------------------

def _speechmatics_language(language: str) -> str:
    return {"id_en": "id", "id": "id", "en": "en", "auto": "auto"}.get(language, "id")


def _group_speechmatics_results(
    results: list[Any], *, duration_sec: float, diarize: bool
) -> list[TranscriptSegment]:
    segments: list[TranscriptSegment] = []
    speaker = ""
    start = 0.0
    end = 0.0
    text = ""

    def flush() -> None:
        nonlocal text, start, end, speaker
        body = text.strip()
        if body:
            segments.append(TranscriptSegment(
                start_sec=start,
                end_sec=max(end, start),
                speaker=speaker if diarize else "",
                text=body,
            ))
        text = ""

    for item in results:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type") or "word").lower()
        if kind == "speaker_change":
            flush()
            speaker = str(item.get("speaker") or speaker)
            continue
        alternatives = item.get("alternatives") or []
        content = ""
        if alternatives and isinstance(alternatives[0], dict):
            content = str(alternatives[0].get("content") or "")
        if not content:
            continue
        item_speaker = str(item.get("speaker") or "")
        if item_speaker and item_speaker != speaker:
            flush()
            speaker = item_speaker
        item_start = float(item.get("start_time") or 0.0)
        item_end = float(item.get("end_time") or item_start)
        if kind == "punctuation":
            text += content
            end = max(end, item_end)
            continue
        if text and item_start - end > SPEAKER_TURN_GAP_SEC:
            flush()
        if not text:
            start = item_start
        text = f"{text} {content}".strip()
        end = max(end, item_end)
    flush()
    if not segments:
        return []
    segments[-1] = TranscriptSegment(
        segments[-1].start_sec,
        max(segments[-1].end_sec, segments[-1].start_sec),
        segments[-1].speaker,
        segments[-1].text,
    )
    return segments


def _transcribe_speechmatics(
    audio_path: Path,
    *,
    api_key: str,
    model: str,
    language: str,
    diarize: bool,
    region: str,
    timeout: Any = TIMEOUT,
) -> ChunkTranscript:
    region = region if region in STT_SPEECHMATICS_REGIONS else "eu1"
    base = SPEECHMATICS_BASE.format(region=region)
    headers = {"Authorization": f"Bearer {api_key}"}
    transcription_config: dict[str, Any] = {
        "language": _speechmatics_language(language),
        "operating_point": model or "enhanced",
    }
    if diarize:
        transcription_config["diarization"] = "speaker"
    submit = _request_with_retry(
        "POST",
        f"{base}/jobs",
        api_key=api_key,
        headers=headers,
        data={"config": json.dumps({
            "type": "transcription",
            "transcription_config": transcription_config,
        })},
        files={"data_file": (Path(audio_path).name, Path(audio_path).read_bytes(), "audio/mpeg")},
        timeout=timeout,
    )
    payload = _json_payload(submit, api_key)
    job = payload.get("job") if isinstance(payload.get("job"), dict) else payload
    job_id = str(job.get("id") or "").strip()
    if not job_id:
        raise SttError("Speechmatics did not return a job id")

    deadline = time.monotonic() + POLL_TIMEOUT
    status = ""
    while time.monotonic() < deadline:
        poll = _request_with_retry(
            "GET", f"{base}/jobs/{job_id}", api_key=api_key,
            headers=headers, timeout=timeout,
        )
        state_payload = _json_payload(poll, api_key)
        job_state = state_payload.get("job") if isinstance(state_payload.get("job"), dict) else state_payload
        status = str(job_state.get("status") or "").lower()
        if status in {"done", "completed"}:
            break
        if status in {"rejected", "failed", "error"}:
            detail = state_payload.get("error") or job_state.get("error") or status
            raise SttError(f"Speechmatics job failed: {sanitize(detail, api_key)}")
        _sleep(POLL_INTERVAL)
    else:
        raise SttError("Speechmatics job timed out while polling")

    transcript = _request_with_retry(
        "GET",
        f"{base}/jobs/{job_id}/transcript?format=json-v2",
        api_key=api_key, headers=headers, timeout=timeout,
    )
    transcript_payload = _json_payload(transcript, api_key)
    results = transcript_payload.get("results")
    if not isinstance(results, list):
        raise SttError("Speechmatics returned an unexpected transcript payload")
    return ChunkTranscript(
        segments=_group_speechmatics_results(
            results, duration_sec=0.0, diarize=diarize
        ),
        model=model or "enhanced",
    )


# ---------------------------------------------------------------------------
# Deepgram
# ---------------------------------------------------------------------------

def _deepgram_language(language: str) -> str:
    return {"id_en": "multi", "auto": "multi", "id": "id", "en": "en"}.get(language, "multi")


def _merge_utterances(
    utterances: list[dict[str, Any]],
    *,
    diarize: bool,
    merge_gap: float = MERGE_GAP_SEC,
) -> list[TranscriptSegment]:
    merged: list[TranscriptSegment] = []
    for item in utterances:
        if not isinstance(item, dict):
            continue
        text = re.sub(r"\s+", " ", str(item.get("transcript") or "")).strip()
        if not text:
            continue
        speaker = str(item.get("speaker")) if diarize and item.get("speaker") is not None else ""
        start = float(item.get("start") or 0.0)
        end = float(item.get("end") or start)
        if merged and merged[-1].speaker == speaker and start - merged[-1].end_sec <= merge_gap:
            previous = merged[-1]
            merged[-1] = TranscriptSegment(
                previous.start_sec,
                max(previous.end_sec, end),
                previous.speaker,
                f"{previous.text} {text}".strip(),
            )
        else:
            merged.append(TranscriptSegment(start, end, speaker, text))
    return merged


def _deepgram_words_to_utterances(
    words: list[dict[str, Any]], *, diarize: bool
) -> list[dict[str, Any]]:
    utterances: list[dict[str, Any]] = []
    for word in words:
        if not isinstance(word, dict):
            continue
        content = str(word.get("punctuated_word") or word.get("word") or "").strip()
        if not content:
            continue
        speaker = word.get("speaker") if diarize else None
        start = float(word.get("start") or 0.0)
        end = float(word.get("end") or start)
        if (
            utterances
            and utterances[-1]["speaker"] == speaker
            and start - float(utterances[-1]["end"]) <= SPEAKER_TURN_GAP_SEC
        ):
            utterances[-1]["transcript"] = f"{utterances[-1]['transcript']} {content}"
            utterances[-1]["end"] = end
        else:
            utterances.append({
                "speaker": speaker, "start": start, "end": end, "transcript": content,
            })
    return utterances


def _transcribe_deepgram(
    audio_path: Path,
    *,
    api_key: str,
    model: str,
    language: str,
    diarize: bool,
    timeout: Any = TIMEOUT,
) -> ChunkTranscript:
    resolved_model = model or "nova-3"
    query: dict[str, Any] = {
        "model": resolved_model,
        "language": _deepgram_language(language),
        "diarize": "true" if diarize else "false",
        "smart_format": "true",
        "utterances": "true",
    }
    # nova-3 code-switching: ``language=multi`` alone does not bias the decoder,
    # so Indonesian–English meetings get explicit repeated hints.
    if resolved_model == "nova-3" and language == "id_en":
        query["language_hint"] = ["id", "en"]
    response = _request_with_retry(
        "POST",
        f"{DEEPGRAM_LISTEN_URL}?{urlencode(query, doseq=True)}",
        api_key=api_key,
        headers={
            "Authorization": f"Token {api_key}",
            "Content-Type": "audio/mpeg",
        },
        data=Path(audio_path).read_bytes(),
        timeout=timeout,
    )
    payload = _json_payload(response, api_key)
    results = payload.get("results") if isinstance(payload.get("results"), dict) else {}
    utterances = results.get("utterances")
    if isinstance(utterances, list) and utterances:
        segments = _merge_utterances(utterances, diarize=diarize)
    else:
        channels = results.get("channels") or []
        alternative = {}
        if channels and isinstance(channels[0], dict):
            alternatives = channels[0].get("alternatives") or []
            if alternatives and isinstance(alternatives[0], dict):
                alternative = alternatives[0]
        words = alternative.get("words") if isinstance(alternative.get("words"), list) else []
        if words:
            grouped = _deepgram_words_to_utterances(words, diarize=diarize)
            segments = _merge_utterances(grouped, diarize=diarize)
        else:
            transcript = str(alternative.get("transcript") or "").strip()
            segments = [TranscriptSegment(0.0, 0.0, "", transcript)] if transcript else []
    return ChunkTranscript(segments=segments, model=model or "nova-3")


# ---------------------------------------------------------------------------
# AssemblyAI
# ---------------------------------------------------------------------------

def _assembly_language_fields(language: str) -> dict[str, Any]:
    if language == "auto":
        return {"language_detection": True}
    return {"language_code": {"id_en": "id", "id": "id", "en": "en"}.get(language, "id")}


def _transcribe_assemblyai(
    audio_path: Path,
    *,
    api_key: str,
    model: str,
    language: str,
    diarize: bool,
    timeout: Any = TIMEOUT,
) -> ChunkTranscript:
    headers = {"authorization": api_key}
    upload = _request_with_retry(
        "POST",
        f"{ASSEMBLYAI_BASE}/upload",
        api_key=api_key,
        headers={**headers, "Content-Type": "application/octet-stream"},
        data=Path(audio_path).read_bytes(),
        timeout=timeout,
    )
    upload_payload = _json_payload(upload, api_key)
    upload_url = str(upload_payload.get("upload_url") or "").strip()
    if not upload_url:
        raise SttError("AssemblyAI upload did not return an upload_url")

    body: dict[str, Any] = {
        "audio_url": upload_url,
        "speech_models": [model or "universal-2"],
        "speaker_labels": bool(diarize),
        **_assembly_language_fields(language),
    }
    submit = _request_with_retry(
        "POST",
        f"{ASSEMBLYAI_BASE}/transcript",
        api_key=api_key,
        headers={**headers, "Content-Type": "application/json"},
        json=body,
        timeout=timeout,
    )
    submit_payload = _json_payload(submit, api_key)
    transcript_id = str(submit_payload.get("id") or "").strip()
    if not transcript_id:
        raise SttError("AssemblyAI did not return a transcript id")

    deadline = time.monotonic() + POLL_TIMEOUT
    payload: dict[str, Any] = {}
    while time.monotonic() < deadline:
        poll = _request_with_retry(
            "GET", f"{ASSEMBLYAI_BASE}/transcript/{transcript_id}",
            api_key=api_key, headers=headers, timeout=timeout,
        )
        payload = _json_payload(poll, api_key)
        status = str(payload.get("status") or "").lower()
        if status == "completed":
            break
        if status == "error":
            detail = payload.get("error") or "unknown error"
            raise SttError(f"AssemblyAI transcription failed: {sanitize(detail, api_key)}")
        _sleep(POLL_INTERVAL)
    else:
        raise SttError("AssemblyAI transcription timed out while polling")

    utterances = payload.get("utterances")
    segments: list[TranscriptSegment] = []
    if isinstance(utterances, list) and utterances:
        rows = []
        for item in utterances:
            if not isinstance(item, dict):
                continue
            rows.append({
                "speaker": item.get("speaker"),
                "start": float(item.get("start") or 0) / 1000.0,
                "end": float(item.get("end") or 0) / 1000.0,
                "transcript": item.get("text"),
            })
        segments = _merge_utterances(rows, diarize=diarize)
    elif payload.get("text"):
        segments = [TranscriptSegment(0.0, 0.0, "", str(payload["text"]).strip())]
    return ChunkTranscript(
        segments=segments,
        model=str(payload.get("speech_model") or model or "universal-2"),
    )


# ---------------------------------------------------------------------------
# One chunk
# ---------------------------------------------------------------------------

def _transcribe_chunk(
    provider: str,
    chunk: Any,
    *,
    api_key: str,
    model: str = "",
    language: str = "id_en",
    diarize: bool = True,
    region: str = "eu1",
    timeout: Any = TIMEOUT,
    cancel_event: Any = None,
    **_: Any,
) -> ChunkTranscript:
    provider = normalize_provider(provider)
    requested_model = str(model or "").strip()
    model = requested_model if MODEL_RE.fullmatch(requested_model) else DEFAULT_MODELS[provider]
    if provider in STT_KEYLESS_PROVIDERS:
        import whisper_local

        return whisper_local.transcribe_chunk_whisper_local(
            chunk, model=model, language=language, diarize=diarize,
            cancel_event=cancel_event)
    if not str(api_key or "").strip():
        raise SttAuthError(f"Missing {provider} API key")
    audio_path = Path(chunk.path)
    duration = float(getattr(chunk, "duration_sec", 0.0) or 0.0)
    try:
        if provider == "gemini":
            return _transcribe_gemini(
                audio_path, api_key=api_key, model=model, language=language,
                diarize=diarize, duration_sec=duration, timeout=timeout,
            )
        if provider == "speechmatics":
            return _transcribe_speechmatics(
                audio_path, api_key=api_key, model=model, language=language,
                diarize=diarize, region=region, timeout=timeout,
            )
        if provider == "deepgram":
            return _transcribe_deepgram(
                audio_path, api_key=api_key, model=model, language=language,
                diarize=diarize, timeout=timeout,
            )
        return _transcribe_assemblyai(
            audio_path, api_key=api_key, model=model, language=language,
            diarize=diarize, timeout=timeout,
        )
    except SttError as exc:
        raise _scrubbed_error(exc, api_key) from None


def transcribe_chunk(provider: str, audio_path: Path | str, **kwargs: Any) -> ChunkTranscript:
    """Public one-chunk adapter (used by tests and Stage 3 intake)."""
    provider = normalize_provider(provider)
    duration = float(kwargs.pop("duration_sec", 0.0) or 0.0)
    chunk = type("_Chunk", (), {
        "path": Path(audio_path),
        "duration_sec": duration,
        "index": 0,
        "start_sec": 0.0,
    })()
    return _transcribe_chunk(provider, chunk, **kwargs)


# ---------------------------------------------------------------------------
# Checkpoints
# ---------------------------------------------------------------------------

def checkpoint_fingerprint(
    chunks: list[Any],
    *,
    provider: str,
    model: str,
    language: str,
    diarize: bool,
) -> str:
    digest = hashlib.sha256()
    digest.update(
        f"{provider}|{model or ''}|{language}|{int(bool(diarize))}|{len(chunks)}".encode("utf-8")
    )
    for item in sorted(chunks, key=lambda value: int(getattr(value, "index", 0))):
        digest.update(
            f"|{getattr(item, 'index', '')}|{Path(getattr(item, 'path')).name}|"
            f"{int(getattr(item, 'size_bytes', 0) or 0)}|"
            f"{float(getattr(item, 'start_sec', 0.0) or 0.0):.3f}|"
            f"{float(getattr(item, 'duration_sec', 0.0) or 0.0):.3f}".encode("utf-8")
        )
    return digest.hexdigest()[:32]


def _checkpoint_path(directory: Path, fingerprint: str) -> Path:
    return Path(directory) / f"{fingerprint}.json"


def _load_checkpoint(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict) or payload.get("version") != CHECKPOINT_VERSION:
        return {}
    if not isinstance(payload.get("chunks"), dict):
        return {}
    return payload


def _save_checkpoint(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def _delete_checkpoint(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _segment_from_dict(value: Any) -> TranscriptSegment | None:
    if not isinstance(value, dict):
        return None
    try:
        return TranscriptSegment(
            start_sec=float(value.get("start_sec") or 0.0),
            end_sec=float(value.get("end_sec") or 0.0),
            speaker=str(value.get("speaker") or ""),
            text=str(value.get("text") or ""),
        )
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Multi-chunk orchestration
# ---------------------------------------------------------------------------

def _empty_result(
    provider: str, model: str, total: int, warnings: list[str]
) -> SttResult:
    return SttResult(
        provider=provider,
        model=model or DEFAULT_MODELS.get(provider, ""),
        segments=[],
        markdown="",
        duration_sec=0.0,
        chunks_completed=0,
        chunks_total=total,
        partial=True,
        warnings=warnings,
    )


def _cancel_requested(cancel_event: Any) -> bool:
    """True when the caller's cancellation signal is set (thread-safe event)."""
    if cancel_event is None:
        return False
    probe = getattr(cancel_event, "is_set", None)
    return bool(probe()) if callable(probe) else bool(cancel_event)


def transcribe_chunks(
    chunks: list[Any],
    *,
    provider: str,
    api_key: str,
    model: str = "",
    language: str = "id_en",
    diarize: bool = True,
    region: str = "eu1",
    checkpoint_dir: Path | str | None = None,
    checkpoint_key: str = "",
    min_interval_sec: float = MIN_INTER_CHUNK_SEC,
    allow_partial: bool = True,
    progress_cb: ProgressCallback | None = None,
    cancel_event: Any = None,
) -> SttResult:
    """Public wrapper: releases the in-flight tracked STT key on exit."""
    try:
        return _transcribe_chunks_impl(
            chunks,
            provider=provider,
            api_key=api_key,
            model=model,
            language=language,
            diarize=diarize,
            region=region,
            checkpoint_dir=checkpoint_dir,
            checkpoint_key=checkpoint_key,
            min_interval_sec=min_interval_sec,
            allow_partial=allow_partial,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )
    finally:
        secret_vault.untrack_secret(api_key)


def _transcribe_chunks_impl(
    chunks: list[Any],
    *,
    provider: str,
    api_key: str,
    model: str = "",
    language: str = "id_en",
    diarize: bool = True,
    region: str = "eu1",
    checkpoint_dir: Path | str | None = None,
    checkpoint_key: str = "",
    min_interval_sec: float = MIN_INTER_CHUNK_SEC,
    allow_partial: bool = True,
    progress_cb: ProgressCallback | None = None,
    cancel_event: Any = None,
) -> SttResult:
    """Transcribe ordered chunks with resume, throttling and atomic checkpoints.

    A failure after retries keeps the checkpoint and returns a ``partial``
    result (or raises ``SttPartialError`` when ``allow_partial=False``).
    Re-running the same chunks/provider resumes without re-sending completed
    chunks; the checkpoint is deleted once every chunk is complete.
    """
    provider = normalize_provider(provider)
    if provider not in STT_KEYLESS_PROVIDERS and not str(api_key or "").strip():
        raise SttAuthError(f"Missing {provider} API key")
    if language not in STT_LANGUAGES:
        language = "id_en"
    # Local whisper has no speaker diarization (ADR 0012 §4): toggling the
    # cloud setting must not invalidate local checkpoints.
    effective_diarize = False if provider in STT_KEYLESS_PROVIDERS else bool(diarize)
    ordered = sorted(
        [item for item in chunks if getattr(item, "path", None) is not None],
        key=lambda value: int(getattr(value, "index", 0)),
    )
    total = len(ordered)
    if total == 0:
        raise SttError("No audio chunks to transcribe")

    directory = Path(checkpoint_dir) if checkpoint_dir is not None else CHECKPOINT_DIR
    fingerprint = checkpoint_key or checkpoint_fingerprint(
        ordered, provider=provider, model=model, language=language,
        diarize=effective_diarize
    )
    checkpoint_path = _checkpoint_path(directory, fingerprint)
    checkpoint = _load_checkpoint(checkpoint_path)
    completed: dict[int, dict[str, Any]] = {}
    resolved_model = model or DEFAULT_MODELS[provider]
    if (
        checkpoint
        and checkpoint.get("fingerprint") == fingerprint
        and int(checkpoint.get("chunks_total") or 0) == total
    ):
        resolved_model = str(checkpoint.get("resolved_model") or resolved_model)
        for raw_index, entry in checkpoint.get("chunks", {}).items():
            try:
                index = int(raw_index)
            except (TypeError, ValueError):
                continue
            if 0 <= index < total and isinstance(entry, dict):
                completed[index] = entry
    else:
        checkpoint = {}
        if checkpoint_path.exists():
            _delete_checkpoint(checkpoint_path)

    warnings: list[str] = []
    pending = [item for item in ordered if int(getattr(item, "index", 0)) not in completed]

    for position, item in enumerate(pending):
        index = int(getattr(item, "index", 0))
        if _cancel_requested(cancel_event):
            warnings.append(
                f"Cancelled before chunk {index + 1}/{total}; "
                "checkpoint kept for resume."
            )
            result = _build_result(
                provider=provider,
                model=resolved_model,
                ordered=ordered,
                completed=completed,
                total=total,
                partial=True,
                checkpoint_path=checkpoint_path if checkpoint_path.exists() else "",
                warnings=warnings,
            )
            if allow_partial:
                return result
            raise SttPartialError(
                f"STT cancelled before chunk {index + 1}/{total}", result=result
            )
        if progress_cb:
            try:
                progress_cb(
                    f"Transcribing chunk {index + 1}/{total} with {provider}…"
                )
            except Exception:
                pass
        try:
            transcript = _transcribe_chunk(
                provider, item,
                api_key=api_key, model=model or resolved_model, language=language,
                diarize=effective_diarize, region=region,
                cancel_event=cancel_event,
            )
        except Exception as exc:
            message = sanitize(exc, api_key, extra_secrets=[api_key])
            warnings.append(f"Chunk {index + 1}/{total} failed: {message}")
            result = _build_result(
                provider=provider,
                model=resolved_model,
                ordered=ordered,
                completed=completed,
                total=total,
                partial=True,
                checkpoint_path=checkpoint_path if checkpoint_path.exists() else "",
                warnings=warnings,
            )
            if allow_partial:
                return result
            raise SttPartialError(
                f"STT stopped at chunk {index + 1}/{total}: {message}", result=result
            ) from exc

        resolved_model = transcript.model or resolved_model
        completed[index] = {
            "start_sec": float(getattr(item, "start_sec", 0.0) or 0.0),
            "duration_sec": float(getattr(item, "duration_sec", 0.0) or 0.0),
            "segments": [segment.to_dict() for segment in transcript.segments],
        }
        checkpoint = {
            "version": CHECKPOINT_VERSION,
            "fingerprint": fingerprint,
            "provider": provider,
            "language": language,
            "diarize": bool(effective_diarize),
            "chunks_total": total,
            "resolved_model": resolved_model,
            "chunks": {str(key): value for key, value in sorted(completed.items())},
        }
        try:
            _save_checkpoint(checkpoint_path, checkpoint)
        except OSError as exc:
            warnings.append(f"Could not write checkpoint: {exc}")

        # Inter-chunk throttling guards cloud rate limits; local runs have
        # no server to be polite to, so they never sleep between chunks.
        if (position < len(pending) - 1 and min_interval_sec > 0
                and provider not in STT_KEYLESS_PROVIDERS):
            _sleep(min_interval_sec)

    if len(completed) == total:
        _delete_checkpoint(checkpoint_path)
        return _build_result(
            provider=provider,
            model=resolved_model,
            ordered=ordered,
            completed=completed,
            total=total,
            partial=False,
            checkpoint_path="",
            warnings=warnings,
        )

    return _build_result(
        provider=provider,
        model=resolved_model,
        ordered=ordered,
        completed=completed,
        total=total,
        partial=True,
        checkpoint_path=checkpoint_path if checkpoint_path.exists() else "",
        warnings=warnings,
    )


def _build_result(
    *,
    provider: str,
    model: str,
    ordered: list[Any],
    completed: dict[int, dict[str, Any]],
    total: int,
    partial: bool,
    checkpoint_path: Path | str,
    warnings: list[str],
) -> SttResult:
    mapper = SpeakerMapper()
    segments: list[TranscriptSegment] = []
    duration = 0.0
    for item in ordered:
        index = int(getattr(item, "index", 0))
        entry = completed.get(index)
        if not entry:
            continue
        offset = float(getattr(item, "start_sec", 0.0) or 0.0)
        duration = max(
            duration, offset + float(getattr(item, "duration_sec", 0.0) or 0.0)
        )
        for raw in entry.get("segments") or []:
            segment = _segment_from_dict(raw)
            if segment is None:
                continue
            segments.append(TranscriptSegment(
                start_sec=round(segment.start_sec + offset, 3),
                end_sec=round(segment.end_sec + offset, 3),
                speaker=mapper.map(segment.speaker),
                text=segment.text,
            ))
    segments.sort(key=lambda value: (value.start_sec, value.end_sec))
    markdown = render_transcript_markdown(segments)
    return SttResult(
        provider=provider,
        model=model,
        segments=segments,
        markdown=markdown,
        duration_sec=round(duration, 3),
        chunks_completed=len(completed),
        chunks_total=total,
        partial=partial,
        checkpoint_path=str(checkpoint_path) if checkpoint_path else "",
        warnings=list(warnings),
    )


# ---------------------------------------------------------------------------
# File convenience (Stage 3 will call this from the intake pipeline)
# ---------------------------------------------------------------------------

def _source_checkpoint_key(
    audio_path: Path,
    *,
    provider: str,
    model: str,
    language: str,
    diarize: bool,
    chunk_minutes: int,
) -> str:
    digest = hashlib.sha256()
    try:
        size = Path(audio_path).stat().st_size
    except OSError:
        size = 0
    digest.update(
        f"{Path(audio_path).resolve()}|{size}|{provider}|{model}|{language}|"
        f"{int(bool(diarize))}|{int(chunk_minutes)}".encode("utf-8", errors="replace")
    )
    return digest.hexdigest()[:32]


def transcribe_audio(
    audio_path: Path | str,
    *,
    provider: str,
    api_key: str = "",
    config: dict[str, Any] | None = None,
    model: str = "",
    language: str = "id_en",
    diarize: bool = True,
    region: str = "eu1",
    chunk_minutes: int = 25,
    delete_temp_audio: bool = True,
    workdir: Path | str | None = None,
    checkpoint_dir: Path | str | None = None,
    min_interval_sec: float = MIN_INTER_CHUNK_SEC,
    allow_partial: bool = True,
    ffmpeg_path: Path | str | None = None,
    progress_cb: ProgressCallback | None = None,
    cancel_event: Any = None,
) -> SttResult:
    """Split a voice file and transcribe it with resumable checkpoints."""
    import audio_engine

    provider = normalize_provider(provider)
    if provider not in STT_KEYLESS_PROVIDERS:
        if not str(api_key or "").strip() and config:
            api_key, _status, _reused = resolve_stt_key(provider, config)
        if not str(api_key or "").strip():
            raise SttAuthError(f"Missing {provider} API key")
    source = Path(audio_path)
    minutes = max(5, min(45, int(chunk_minutes or 25)))
    folder = Path(workdir) if workdir is not None else audio_engine.create_audio_workdir(
        source.stem[:40] or "stt"
    )
    chunks = audio_engine.split_audio_chunks(
        source, folder, max_chunk_sec=minutes * 60, ffmpeg_path=ffmpeg_path
    )
    key = _source_checkpoint_key(
        source, provider=provider, model=model, language=language,
        diarize=diarize, chunk_minutes=minutes,
    )
    result = transcribe_chunks(
        chunks,
        provider=provider,
        api_key=api_key,
        model=model,
        language=language,
        diarize=diarize,
        region=region,
        checkpoint_dir=checkpoint_dir,
        checkpoint_key=key,
        min_interval_sec=min_interval_sec,
        allow_partial=allow_partial,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )
    if delete_temp_audio:
        if result.partial:
            result.warnings.append(
                f"Temporary audio kept for resume at {folder}"
            )
        else:
            try:
                audio_engine.cleanup_audio_workdir(folder)
            except Exception as exc:
                result.warnings.append(f"Could not remove temporary audio: {exc}")
    return result


# ---------------------------------------------------------------------------
# Connection tester (cheap, zero-audio-cost)
# ---------------------------------------------------------------------------

def _probe_url(provider: str, region: str) -> str:
    if provider == "gemini":
        return f"{GEMINI_API_BASE}/models?pageSize=1"
    if provider == "speechmatics":
        region = region if region in STT_SPEECHMATICS_REGIONS else "eu1"
        return f"{SPEECHMATICS_BASE.format(region=region)}/jobs?limit=1"
    if provider == "deepgram":
        return "https://api.deepgram.com/v1/projects"
    return f"{ASSEMBLYAI_BASE}/transcript?limit=1"


def _probe_headers(provider: str, api_key: str) -> dict[str, str]:
    if provider == "gemini":
        return {"x-goog-api-key": api_key}
    if provider == "speechmatics":
        return {"Authorization": f"Bearer {api_key}"}
    if provider == "deepgram":
        return {"Authorization": f"Token {api_key}"}
    return {"authorization": api_key}


def test_stt_connection(
    provider: str,
    api_key: str = "",
    *,
    region: str = "eu1",
    timeout: Any = PROBE_TIMEOUT,
    model: str = "",
) -> SttConnectionResult:
    """Verify credentials with a single metadata request (no audio billed).

    The keyless local provider verifies 100% offline instead: the
    ``whisper-cli.exe --version`` probe must succeed and the selected model
    file must be installed (ADR 0012 §4).
    """
    try:
        provider = normalize_provider(provider)
        if provider in STT_KEYLESS_PROVIDERS:
            import whisper_local

            ok, message = whisper_local.verify_local_installation(model=model)
            return SttConnectionResult(ok, message, 200 if ok else None)
        if not str(api_key or "").strip():
            return SttConnectionResult(False, f"Missing {provider} API key")
        response = _request_with_retry(
            "GET",
            _probe_url(provider, region),
            api_key=api_key,
            headers=_probe_headers(provider, api_key),
            max_retries=1,
            timeout=timeout,
        )
    except SttRequestError as exc:
        return SttConnectionResult(False, sanitize(exc, api_key), exc.status_code)
    except SttError as exc:
        return SttConnectionResult(False, sanitize(exc, api_key))
    except Exception as exc:
        return SttConnectionResult(False, sanitize(f"Connection failed: {exc}", api_key))
    return SttConnectionResult(
        True, f"{provider.title()} credentials are valid.", _status_of(response)
    )


__all__ = [
    "CHECKPOINT_DIR", "DEFAULT_MODELS", "GEMINI_DEFAULT_MODEL", "GEMINI_FALLBACK_MODEL",
    "GEMINI_INLINE_LIMIT", "MERGE_GAP_SEC", "STT_KEYLESS_PROVIDERS",
    "STT_PROVIDERS", "STT_LANGUAGES",
    "ChunkTranscript", "SttAuthError", "SttConnectionResult", "SttError",
    "SttPartialError", "SttRateLimitError", "SttRequestError", "SttResult",
    "SpeakerMapper", "TranscriptSegment", "build_gemini_prompt",
    "checkpoint_fingerprint", "format_timestamp", "normalize_provider",
    "normalize_speaker_label", "parse_labelled_transcript",
    "render_transcript_markdown", "resolve_stt_key", "stt_key_statuses",
    "stt_readiness",
    "test_stt_connection", "transcribe_audio", "transcribe_chunk",
    "transcribe_chunks", "transcribe_youtube_url_gemini", "vault_key",
]
