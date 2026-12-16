"""Stage B — secret-safe OpenAI-compatible AI summary engine.

No new dependencies: only ``requests`` (already required by the exporter) is
used for HTTP. Every user-facing error string is scrubbed of ``ai_api_key``
before it reaches a return value, callback or log. No PDF or UI code lives here.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import requests

import ai_providers
import flowchart_render
import secret_vault
import shared_catalog
import diagram_skills
from ai_providers import (
    ConnectionTestResult,
    FetchModelsResult,
    ProviderCancelled,
    ProviderError,
    ResolvedProviderConfig,
    TokenUsage,
)
from config_manager import (
    DEFAULT_CONFIG,
    AI_CHUNK_MAX,
    AI_CHUNK_MIN,
    active_saved_model,
    atomic_write_text,
    normalize_config,
    resolve_output_dir,
)
from exporters import (
    build_summary_path,
    discover_transcripts,
    sanitize_component,
    yaml_quote,
)
from flowchart_spec import (
    FlowchartSpecError,
    decode_flowchart_payload,
    encode_flowchart_payload,
    extract_json_value,
    extract_visible_text,
    flowchart_markdown,
    parse_flowcharts,
)
from prompt_manager import (
    OUTPUT_LANGUAGE_RULE,
    is_flowchart_preset,
    load_presets,
    participant_context,
)
from secret_safety import sanitize as _scrub

# Used when the caller supplies an unnormalized config or a custom limit.
CHUNK_FLOOR = AI_CHUNK_MIN
CHUNK_CEIL = AI_CHUNK_MAX
# M2.3: the untouched configured default. At this value the model-aware
# resolver may adopt the catalog's recommended chunk size (rule 2 below).
DEFAULT_CHUNK_LIMIT = int(DEFAULT_CONFIG["ai_chunk_char_limit"])

TARGET_INDONESIAN = "Indonesian"
TARGET_ENGLISH = "English"
INDONESIAN_LANGUAGE_KEYS = {"id", "in", "indonesian"}
CJK_RE = re.compile(r"[\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN_RE = re.compile(r"[A-Za-z]")

# Stage 3 media documents live one folder deeper than a channel:
# Output/_Meetings/<event>/Transcript/<title>.md. Their summaries use the
# short <title>_<preset>.md name inside the same event folder.
MEDIA_SOURCE_TYPES = {"meeting", "local_media"}

MAP_INSTRUCTION = (
    "You are summarizing ONE SEGMENT of a longer transcript. Preserve concrete "
    "facts, exact numbers, frameworks, tools, verbatim quotes, original "
    "terminology and [MM:SS] timestamps. Do not translate and do not invent "
    "information that is not in this segment."
)
REDUCE_INSTRUCTION = (
    "You are synthesizing segment summaries into ONE final document. Follow the "
    "requested structure exactly, merge duplicate points, keep exact numbers and "
    "[MM:SS] timestamps, and do not invent information. This is the final output."
)
# Map/reduce stays plain text for the flowchart preset; only the final
# synthesis call is allowed to emit Flowchart JSON v1.
FLOWCHART_MAP_INSTRUCTION = (
    "You are extracting evidence from ONE SEGMENT of a longer transcript for a "
    "later editorial flowchart. Return concise plain-text bullets only: "
    "decisions, branches, loops, sequence steps, actors, exact numbers and "
    "[MM:SS] timestamps. Do not draw a diagram, do not output JSON, do not use "
    "Mermaid, and do not write the final summary."
)
FLOWCHART_REDUCE_INSTRUCTION = (
    "You are merging segment notes for a later editorial flowchart. Return "
    "concise plain-text bullets that preserve decisions, branches, loops, "
    "sequence, exact numbers and [MM:SS] timestamps. Do not output JSON or a "
    "diagram yet."
)

TRANSIENT_STATUSES = {429, 500, 502, 503, 504}
FATAL_STATUSES = {400, 401, 403, 404}
SUMMARIZE_TIMEOUT = (15, 180)
PROBE_TIMEOUT = (10, 25)
MODELS_TIMEOUT = (10, 25)
PLANNER_TIMEOUT = (10, 60)

#: Presets that may receive a transcript-aware visual plan (Phase 1).
DIAGRAM_ENABLED_PRESETS = ("exhaustive", "study")
#: Generous so reasoning models still finish the tiny JSON array.
PLANNER_MAX_TOKENS = 1600
MAX_PLANNED_DIAGRAMS = 4
#: Used verbatim when the planner call or its JSON cannot be trusted.
DEFAULT_DIAGRAM_PLAN: tuple[dict[str, str], ...] = (
    {"section": "Overview", "skill": "flowchart", "title": "", "reason": "planner fallback"},
)
VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
THUMBNAIL_RE = re.compile(r"(?:\.\./)?assets/([A-Za-z0-9_-]{11})\.jpg", re.IGNORECASE)
YAML_ESCAPE_RE = re.compile(r"\\(.)")
YAML_UNESCAPE = {"n": "\n", "r": "\r", "t": "\t"}


# ProviderError / cancellation are defined in ai_providers (the seam) and
# re-exported here so existing callers and tests keep working.
_Cancelled = ProviderCancelled


@dataclass
class ParsedTranscript:
    """Normalized transcript data shared by the summary writer and later stages."""

    source_path: Path
    channel_dir: Path
    title: str
    channel: str
    date_str: str
    video_url: str
    video_id: str
    thumbnail_rel_path: Optional[str]
    body_text: str
    language: str = ""
    source_type: str = ""
    participants: str = ""

    @property
    def is_media(self) -> bool:
        return self.source_type in MEDIA_SOURCE_TYPES


@dataclass
class SummaryResult:
    """Outcome of one transcript summary attempt."""

    status: str  # success | skipped | cancelled | error
    source_path: Path
    summary_path: Optional[Path]
    preset_key: str
    preset_tag: str
    chunks_used: int = 0
    message: str = ""
    usage: Optional[TokenUsage] = None


# ConnectionTestResult / FetchModelsResult are defined in ai_providers and
# imported above (same classes, kept importable from summarizer).


# ---------------------------------------------------------------------------
# Secret safety and request plumbing
# ---------------------------------------------------------------------------

def _sanitize_error(text: Any, api_key: Any) -> str:
    """Scrub with the explicit key plus every active vault secret."""
    return _scrub(text, str(api_key or ""), extra_secrets=ai_providers.scrub_secrets_for(api_key))


def _is_cancelled(cancel_event: Any) -> bool:
    """Accept a threading.Event, a callable, or a plain boolean."""
    if cancel_event is None:
        return False
    if isinstance(cancel_event, bool):
        return cancel_event
    probe = getattr(cancel_event, "is_set", None)
    if callable(probe):
        return bool(probe())
    if callable(cancel_event):
        return bool(cancel_event())
    return bool(getattr(cancel_event, "cancelled", False))


def build_endpoint(base_url: Any) -> str:
    """Return a clean ``/chat/completions`` URL for any compatible provider."""
    url = str(base_url or "").strip().rstrip("/")
    if not url:
        url = "https://api.openai.com/v1"
    if url.endswith("/chat/completions"):
        return url
    return url + "/chat/completions"


def _build_models_url(base_url: str) -> str:
    """Return a clean ``/models`` URL for any OpenAI-compatible provider."""
    url = str(base_url or "").strip().rstrip("/")
    if not url:
        raise ValueError("API Base URL is required.")
    suffix = "/chat/completions"
    if url.endswith(suffix):
        url = url[:-len(suffix)].rstrip("/")
    if url.endswith("/models"):
        return url
    return url + "/models"


def fetch_models(
    base_url: Any = "",
    api_key: Any = "",
    timeout: Any = MODELS_TIMEOUT,
    *,
    config: dict[str, Any] | None = None,
    profile_id: Any = None,
    kind: Any = None,
    model: Any = None,
    transient_api_key: Any = None,
) -> FetchModelsResult:
    """Discover model IDs via the provider seam; never leak the key.

    Accepts the legacy ``fetch_models(base_url, api_key)`` string form, a
    ``ResolvedProviderConfig``, a payload dict, or a profile selection
    resolved against ``config`` (saved key resolved in Python).
    """
    if isinstance(base_url, ResolvedProviderConfig):
        return ai_providers.fetch_models_for(base_url, timeout)
    if isinstance(base_url, dict):
        resolved = ai_providers.resolve_provider_config(
            config, profile_id=profile_id, kind=kind, model=model,
            transient_api_key=transient_api_key, payload=dict(base_url),
        )
        return ai_providers.fetch_models_for(resolved, timeout)
    if profile_id or config is not None or kind or transient_api_key is not None:
        # An explicit positional key is an unsaved-test key only (M1.2):
        # it travels as transient_api_key, never as a live config fallback.
        resolved = ai_providers.resolve_provider_config(
            config,
            profile_id=profile_id,
            kind=kind,
            base_url=str(base_url or "") or None,
            model=model,
            transient_api_key=transient_api_key if transient_api_key is not None else (str(api_key) if isinstance(api_key, str) and api_key else None),
        )
        try:
            return ai_providers.fetch_models_for(resolved, timeout)
        finally:
            secret_vault.untrack_secret(resolved.api_key)
    resolved = ResolvedProviderConfig(
        profile_id="legacy",
        kind="openai_compatible",
        base_url=str(base_url or ""),
        model=str(model or ""),
        api_key=str(api_key or ""),
        requires_key=False,
        label="Provider",
    )
    return ai_providers.fetch_models_for(resolved, timeout)

def _headers(api_key: Any) -> dict[str, str]:
    """Local providers (Ollama/LM Studio) need no Authorization header."""
    headers = {"Content-Type": "application/json"}
    key = str(api_key or "").strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _as_resolved(endpoint_or_resolved: Any, api_key: Any = "", model: Any = "") -> ResolvedProviderConfig:
    """Adapt the legacy (endpoint, api_key, model) triple or a Resolved snapshot."""
    if isinstance(endpoint_or_resolved, ResolvedProviderConfig):
        return endpoint_or_resolved
    if isinstance(endpoint_or_resolved, dict):
        return ai_providers.resolve_provider_config(
            payload=dict(endpoint_or_resolved),
            transient_api_key=str(api_key) if isinstance(api_key, str) and api_key else None,
        )
    endpoint = str(endpoint_or_resolved or "").strip()
    base_url = endpoint[: -len("/chat/completions")] if endpoint.endswith("/chat/completions") else endpoint
    return ResolvedProviderConfig(
        profile_id="legacy",
        kind="openai_compatible",
        base_url=base_url,
        model=str(model or "").strip(),
        api_key=str(api_key or ""),
        requires_key=False,
        label="Provider",
    )


def _chat_completion(
    endpoint: Any,
    api_key: str,
    model: str,
    system_prompt: str,
    user_text: str,
    *,
    timeout: Any = SUMMARIZE_TIMEOUT,
    max_tokens: Optional[int] = None,
    cancel_event: Any = None,
    max_retries: int = 3,
    backoff_sec: float = 0.5,
    temperature: float | None = None,
) -> str:
    """POST one chat completion through the provider seam (ADR 0009).

    ``endpoint`` may be a legacy URL string or a ``ResolvedProviderConfig``
    snapshot; legacy callers and test doubles patching this function keep the
    same positional contract.
    """
    resolved = _as_resolved(endpoint, api_key, model)
    return ai_providers.chat_completion(
        resolved,
        system_prompt,
        user_text,
        timeout=timeout,
        max_tokens=max_tokens,
        temperature=temperature,
        cancel_event=cancel_event,
        max_retries=max_retries,
        backoff_sec=backoff_sec,
    )

def repair_mermaid(source: str, error: str, config: dict[str, Any]) -> Optional[str]:
    """One-shot, best-effort LLM repair of invalid Mermaid syntax."""
    try:
        resolved = ai_providers.resolve_provider_config(config)
    except Exception:
        return None
    if not resolved.api_key:
        return None  # no key (or locked vault entry): never block export
    system = (
        "Fix the Mermaid syntax error below. Return ONLY valid flowchart TD code "
        "with max 10 nodes, no markdown fences, no commentary."
    )
    user = (
        f"Mermaid syntax error:\n{_sanitize_error(error, resolved.api_key)[:500]}\n\n"
        f"Broken source:\n{source[:2000]}"
    )
    try:
        return _chat_completion(
            resolved,
            resolved.api_key,
            resolved.model,
            system,
            user,
            timeout=(10, 15),
            max_tokens=600,
            max_retries=0,
            temperature=0,
        )
    except Exception:
        return None
    finally:
        secret_vault.untrack_secret(resolved.api_key)

def test_connection(
    base_url: Any = "",
    api_key: Any = "",
    model: Any = "",
    timeout: Any = PROBE_TIMEOUT,
    *,
    cancel_event: Any = None,
    config: dict[str, Any] | None = None,
    profile_id: Any = None,
    kind: Any = None,
    transient_api_key: Any = None,
) -> ConnectionTestResult:
    """Probe endpoint, auth and model together via the provider seam.

    Accepts the legacy ``test_connection(base_url, api_key, model)`` form, a
    payload dict, or a profile selection resolved against ``config`` (the
    saved key is resolved in Python and never returned).
    """
    if isinstance(base_url, ResolvedProviderConfig):
        return ai_providers.test_connection_for(base_url, timeout, cancel_event=cancel_event)
    if isinstance(base_url, dict):
        resolved = ai_providers.resolve_provider_config(
            config, profile_id=profile_id, kind=kind, model=model,
            transient_api_key=transient_api_key, payload=dict(base_url),
        )
        return ai_providers.test_connection_for(resolved, timeout, cancel_event=cancel_event)
    if profile_id or config is not None or kind or transient_api_key is not None:
        resolved = ai_providers.resolve_provider_config(
            config,
            profile_id=profile_id,
            kind=kind,
            base_url=str(base_url or "") or None,
            model=str(model or "") or None,
            transient_api_key=transient_api_key if transient_api_key is not None else (str(api_key) if isinstance(api_key, str) and api_key else None),
        )
        try:
            return ai_providers.test_connection_for(resolved, timeout, cancel_event=cancel_event)
        finally:
            secret_vault.untrack_secret(resolved.api_key)
    resolved = ResolvedProviderConfig(
        profile_id="legacy",
        kind="openai_compatible",
        base_url=str(base_url or ""),
        model=str(model or "").strip(),
        api_key=str(api_key or ""),
        requires_key=False,
        label="Provider",
    )
    return ai_providers.test_connection_for(resolved, timeout, cancel_event=cancel_event)

# ---------------------------------------------------------------------------
# Transcript markdown reader
# ---------------------------------------------------------------------------

def _unescape_yaml(value: str) -> str:
    return YAML_ESCAPE_RE.sub(
        lambda match: YAML_UNESCAPE.get(match.group(1), match.group(1)), value
    )


def _read_frontmatter(lines: list[str]) -> tuple[dict[str, str], list[str]]:
    if not lines or lines[0].strip() != "---":
        return {}, lines
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            metadata: dict[str, str] = {}
            for line in lines[1:index]:
                key, separator, value = line.partition(":")
                if separator:
                    scalar = value.strip()
                    if len(scalar) >= 2 and scalar[0] == scalar[-1] == '"':
                        scalar = scalar[1:-1]
                    metadata[key.strip()] = _unescape_yaml(scalar)
            return metadata, lines[index + 1:]
    return {}, lines


def _body_text(lines: list[str]) -> str:
    """Drop frontmatter-adjacent boilerplate, keep transcript and timestamp lines."""
    kept: list[str] = []
    skipping = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            skipping = stripped.lower() in ("## table of contents", "## description")
            if not skipping:
                kept.append(stripped)
            continue
        if skipping:
            if stripped == "---":
                skipping = False
            continue
        if stripped.startswith("# ") or stripped.startswith("!["):
            continue
        if stripped == "---":
            continue
        kept.append(line.rstrip())
    return "\n".join(kept).strip()


def parse_transcript_markdown(path: Path | str) -> ParsedTranscript:
    """Read a v1.1 or legacy v1.0 transcript (or a plain markdown file)."""
    source = Path(path)
    text = source.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    metadata, body_lines = _read_frontmatter(lines)

    stem = source.stem
    date_match = re.match(r"(\d{4}-\d{2}-\d{2})\s+-\s+", stem)
    date_str = metadata.get("published", "").strip() or (date_match.group(1) if date_match else "")
    title_match = next((line[2:].strip() for line in body_lines if line.startswith("# ")), "")
    title = metadata.get("title", "").strip() or title_match or (stem.split(" - ", 1)[-1] if date_match else stem)

    # New layout: <Output>/<Channel>/Transcript/<file>.md → channel is grandparent.
    channel_dir = source.parent.parent if source.parent.name.lower() == "transcript" else source.parent
    channel = metadata.get("channel", "").strip() or channel_dir.name
    language = metadata.get("language", "").strip().strip("\"'").strip()
    source_type = metadata.get("source_type", "").strip().strip("\"'").strip().lower()
    participants = metadata.get("participants", "").strip().strip("\"'").strip()

    video_url = metadata.get("url", "").strip()
    video_id = metadata.get("video_id", "").strip()
    if not video_id:
        thumbnail_match = THUMBNAIL_RE.search(text)
        if thumbnail_match:
            video_id = thumbnail_match.group(1)
    if not video_id:
        for pattern in (r"[?&]v=([A-Za-z0-9_-]{11})", r"youtu\.be/([A-Za-z0-9_-]{11})"):
            url_match = re.search(pattern, video_url)
            if url_match:
                video_id = url_match.group(1)
                break

    thumbnail_rel_path = None
    if video_id and (channel_dir / "assets" / f"{video_id}.jpg").is_file():
        thumbnail_rel_path = f"../assets/{video_id}.jpg"

    body_text = _body_text(body_lines)
    return ParsedTranscript(
        source_path=source,
        channel_dir=channel_dir,
        title=title,
        channel=channel,
        date_str=date_str,
        video_url=video_url,
        video_id=video_id,
        thumbnail_rel_path=thumbnail_rel_path,
        body_text=body_text,
        language=language,
        source_type=source_type,
        participants=participants,
    )


# ---------------------------------------------------------------------------
# Chunking and prompt construction
# ---------------------------------------------------------------------------

def chunk_text(text: str, limit: int) -> list[str]:
    """Split on paragraph/newline boundaries, hard-slicing oversized lines."""
    text = text.strip()
    if not text:
        return []
    limit = max(CHUNK_FLOOR, min(CHUNK_CEIL, int(limit)))
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    buffer: list[str] = []
    size = 0
    for line in text.splitlines():
        if not line.strip():
            if buffer and size >= limit * 0.6:
                chunks.append("\n".join(buffer).strip())
                buffer, size = [], 0
            continue
        if len(line) > limit:
            if buffer:
                chunks.append("\n".join(buffer).strip())
                buffer, size = [], 0
            for start in range(0, len(line), limit):
                piece = line[start:start + limit]
                if start + limit < len(line):
                    chunks.append(piece)
                else:
                    buffer, size = [piece], len(piece)
            continue
        extra = len(line) + (1 if buffer else 0)
        if buffer and size + extra > limit:
            chunks.append("\n".join(buffer).strip())
            buffer, size = [], 0
            extra = len(line)
        buffer.append(line)
        size += extra
    if buffer:
        chunks.append("\n".join(buffer).strip())
    return [chunk for chunk in chunks if chunk]


def summary_language(language: Any) -> str:
    """Two-rule policy: Indonesian originals -> Indonesian, everything else -> English."""
    normalized = str(language or "").strip().strip("\"'").replace("_", "-").lower()
    primary = normalized.split("-", 1)[0]
    if primary in INDONESIAN_LANGUAGE_KEYS:
        return TARGET_INDONESIAN
    return TARGET_ENGLISH


def _language_instruction(language: str) -> str:
    if summary_language(language) == TARGET_INDONESIAN:
        return (
            "STRICT LANGUAGE RULE: this transcript's original language is Indonesian. "
            "Write the entire output in Bahasa Indonesia. Never translate it into "
            "English or any other language."
        )
    return (
        "STRICT LANGUAGE RULE: this transcript's original language is not Indonesian. "
        "Write the entire output in English. Never translate it into Chinese or any "
        "other language."
    )


def _language_block(language: str) -> str:
    return f"\n\n{OUTPUT_LANGUAGE_RULE}\n\n{_language_instruction(language)}"


def _system_prompt(
    preset: dict[str, str],
    custom_prompt: str | None,
    language: str = "",
    diagram_plan: list[dict[str, str]] | None = None,
    participants: Any = None,
) -> str:
    base = custom_prompt.strip() if custom_prompt and custom_prompt.strip() else preset["system_prompt"]
    prompt = base + _language_block(language)
    if diagram_plan is not None:
        prompt += _diagram_plan_block(diagram_plan)
    people_block = participant_context(participants)
    if people_block:
        prompt += "\n\n" + people_block
    return prompt


def _diagram_plan_block(plan: list[dict[str, str]]) -> str:
    """Selective prompt injection for the planner's chosen diagram skills."""
    if not plan:
        return (
            "\n\nVISUAL PLAN: this content is narrative or opinion with no process, "
            "structure or data worth diagramming. Do NOT include any Mermaid diagram "
            "and do not add an empty diagram section."
        )
    skills = [str(item.get("skill") or "") for item in plan]
    return (
        "\n\nVISUAL PLAN (apply on top of the structure above; do not replace it):\n"
        f"{diagram_skills.describe_plan(plan)}\n\n"
        "PLACEMENT RULES:\n"
        "- Insert each diagram inline inside the exact section it explains, not bunched at the end.\n"
        "- Put the diagram title on its own `### <title>` line immediately above its fence, with a blank line between.\n"
        "- Every fence is a standard ```mermaid block whose FIRST line is "
        "`%% editorial: <skill_id>` exactly as shown in the skill rules below. "
        "Obsidian and GitHub ignore that comment; the app uses it to pick the editorial style.\n"
        "- Keep the Mermaid portable: quoted labels, `-->` arrows, `|LABEL|` edge labels, "
        "`<br/>` only for a deliberate line break, no raw HTML.\n"
        "- 4-9 nodes preferred, absolute maximum 12 per diagram. Never exceed the node count "
        "or repeat the same skill twice in a row.\n"
        "- Every visible string must follow the output-language policy above.\n\n"
        "DIAGRAM RULES FOR THE SELECTED SKILLS ONLY:\n"
        + diagram_skills.prompt_rules_for(skills)
    )



def _user_prompt(text: str, language: str) -> str:
    target = summary_language(language)
    return (
        f"{text}\n\n[OUTPUT LANGUAGE: {target}. "
        f"Write the entire response in {target} only.]"
    )


def _looks_cjk(text: str) -> bool:
    body = str(text or "")
    cjk = len(CJK_RE.findall(body))
    if cjk < 20:
        return False
    latin = len(LATIN_RE.findall(body))
    return cjk / max(cjk + latin, 1) > 0.2


def _chat_with_language_retry(
    endpoint: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_text: str,
    *,
    language: str,
    cancel_event: Any = None,
    log_cb: Callable[[str], None] | None = None,
    max_tokens: Optional[int] = None,
    temperature: float | None = None,
) -> str:
    """One bounded retry when a response is predominantly CJK; never loops."""
    content = _chat_completion(
        endpoint,
        api_key,
        model,
        system_prompt,
        _user_prompt(user_text, language),
        cancel_event=cancel_event,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    if not _looks_cjk(content):
        return content
    target = summary_language(language)
    corrected = (
        f"{user_text}\n\n[OUTPUT LANGUAGE: {target}. Your previous response was "
        f"in Chinese. Rewrite the entire response in {target} only. Do not use "
        "Chinese characters.]"
    )
    retried = _chat_completion(
        endpoint,
        api_key,
        model,
        system_prompt,
        corrected,
        cancel_event=cancel_event,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    if _looks_cjk(retried):
        _emit(
            log_cb,
            "[WARN] Summary language check failed after one retry; "
            "returning the model output unchanged.",
            api_key,
        )
    return retried


def _validated_flowcharts(raw: str) -> tuple[list[dict] | None, str]:
    """Parse and validate model output; return ``(diagrams, error)``.

    A usable response must yield at least one diagram with two or more nodes.
    Empty fragments are dropped so they can never reach the renderer.
    """
    try:
        diagrams, _warnings = parse_flowcharts(raw)
    except FlowchartSpecError:
        return None, "the response was not valid Flowchart JSON v1"
    usable = [diagram for diagram in diagrams if len(diagram.get("nodes") or []) >= 2]
    if not usable:
        return None, "no diagram had at least two nodes"
    return usable, ""


def _flowchart_language_drift(diagrams: list[dict]) -> bool:
    """Evaluate CJK drift on visible strings only, never on raw JSON keys."""
    return _looks_cjk(extract_visible_text(diagrams))


def _target_language_is_non_cjk(language: str) -> bool:
    return summary_language(language) in {TARGET_ENGLISH, TARGET_INDONESIAN}


def _flowchart_correction_prompt(user_text: str, language: str, reason: str) -> str:
    """Targeted one-shot retry prompt for schema/JSON or language drift."""
    target = summary_language(language)
    if reason == "language":
        language_note = (
            f"Your previous response used Chinese characters. Rewrite every visible "
            f"string in {target} only and do not use Chinese characters."
        )
    else:
        language_note = f"Write every visible string in {target} only."
    return (
        f"{user_text}\n\n"
        f"[OUTPUT LANGUAGE: {target}. {language_note}]\n\n"
        "[FORMAT CORRECTION: Return ONLY one raw Flowchart JSON v1 value. No "
        "markdown fences, no Mermaid, no ASCII art, no commentary. The top level "
        "is an array of 1-2 diagram objects; each has schema, title, direction, "
        "nodes (id, label, kind, optional sublabel/focal) and edges (from, to, "
        "optional label/style), with 4-9 nodes and at least two nodes.]"
    )


def _chat_flowchart_with_retry(
    endpoint: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_text: str,
    *,
    language: str,
    cancel_event: Any = None,
    log_cb: Callable[[str], None] | None = None,
    max_tokens: Optional[int] = None,
    temperature: float | None = None,
) -> str:
    """Ask for Flowchart JSON v1 with exactly one targeted retry.

    The retry covers both failure modes: unparseable/malformed output and CJK
    drift. Drift is measured on :func:`flowchart_spec.extract_visible_text`, so
    English JSON keys cannot dilute a Chinese diagram below the threshold. A
    second failure raises :class:`ProviderError`; the caller never writes a
    corrupt tagged payload.
    """
    content = _chat_completion(
        endpoint,
        api_key,
        model,
        system_prompt,
        _user_prompt(user_text, language),
        cancel_event=cancel_event,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    diagrams, error = _validated_flowcharts(content)
    correction = ""
    if diagrams is None:
        correction = "schema"
        _emit(
            log_cb,
            f"[WARN] Flowchart output was invalid ({error}); retrying once.",
            api_key,
        )
    elif _target_language_is_non_cjk(language) and _flowchart_language_drift(diagrams):
        correction = "language"
        _emit(
            log_cb,
            "[WARN] Flowchart language check failed; retrying once in the target language.",
            api_key,
        )
    else:
        return encode_flowchart_payload(diagrams)

    retried = _chat_completion(
        endpoint,
        api_key,
        model,
        system_prompt,
        _flowchart_correction_prompt(user_text, language, correction),
        cancel_event=cancel_event,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    diagrams, error = _validated_flowcharts(retried)
    if diagrams is None:
        raise ProviderError(
            f"Provider did not return valid Flowchart JSON v1 after one retry ({error})."
        )
    if _target_language_is_non_cjk(language) and _flowchart_language_drift(diagrams):
        _emit(
            log_cb,
            "[WARN] Flowchart language check failed after one retry; "
            "returning the validated diagram.",
            api_key,
        )
    return encode_flowchart_payload(diagrams)


def _planner_budget(word_count: int) -> tuple[int, int]:
    """Diagram count range for the content length (0–1 / 1–3 / 2–4)."""
    if word_count < 1200:
        return 0, 1
    if word_count <= 4500:
        return 1, 3
    return 2, 4


def _visual_planner_prompt(language: str, low: int, high: int) -> str:
    return (
        "You are the visual planner for a video-summary document. Read the "
        "transcript notes and decide which diagrams, if any, make the summary "
        "easier to understand.\n\n"
        "AVAILABLE DIAGRAM SKILLS (id | name | when to use it):\n"
        f"{diagram_skills.planner_trigger_table()}\n\n"
        "RULES:\n"
        "- Choose 0 diagrams for pure opinion, storytelling or narrative with no "
        "process, structure or data.\n"
        f"- For this content length choose between {low} and {high} diagrams.\n"
        "- Prefer one strong diagram over several weak ones. Never use the same "
        "skill twice in a row.\n"
        "- Each diagram must explain a different part of the content.\n"
        '- "section" is the summary section it belongs to (2-5 words).\n'
        '- "skill" must be exactly one id from the list above.\n'
        '- "title" is a concise diagram title in the OUTPUT LANGUAGE.\n'
        '- "reason" is at most 12 words.\n\n'
        'Return ONLY a JSON array of objects with keys "section", "skill", '
        '"title" and "reason". Return [] when no diagram is warranted.\n\n'
        f"{OUTPUT_LANGUAGE_RULE}\n{_language_instruction(language)}"
    )


def _coerce_plan_items(payload: Any) -> list[dict[str, str]] | None:
    """Validate the planner's JSON; ``None`` means "unusable output"."""
    if isinstance(payload, dict):
        nested = payload.get("diagrams") or payload.get("plan")
        payload = nested if isinstance(nested, list) else [payload]
    if not isinstance(payload, list):
        return None
    plan: list[dict[str, str]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        skill = diagram_skills.normalise_skill_id(item.get("skill"))
        if not skill:
            continue
        plan.append(
            {
                "section": " ".join(str(item.get("section") or "Overview").split())[:80]
                or "Overview",
                "skill": skill,
                "title": " ".join(str(item.get("title") or "").split())[:90],
                "reason": " ".join(str(item.get("reason") or "").split())[:120],
            }
        )
    if payload and not plan:
        # Non-empty output with no usable skill is a planner failure, not "[]".
        return None
    return plan


def plan_diagrams(
    content: str,
    language: str,
    endpoint: str,
    api_key: str,
    model: str,
    *,
    cancel_event: Any = None,
    log_cb: Callable[[str], None] | None = None,
) -> list[dict[str, str]]:
    """Run the Stage-1 visual planner; never fails a summary.

    Returns an empty list when no diagram is warranted, the planner's validated
    plan otherwise, or :data:`DEFAULT_DIAGRAM_PLAN` when the call fails or its
    JSON cannot be parsed. Cancellation always propagates.
    """
    text = str(content or "")
    low, high = _planner_budget(len(text.split()))
    if high <= 0:
        return []
    try:
        raw = _chat_completion(
            endpoint,
            api_key,
            model,
            _visual_planner_prompt(language, low, high),
            f"TRANSCRIPT NOTES:\n\n{text}",
            timeout=PLANNER_TIMEOUT,
            max_tokens=PLANNER_MAX_TOKENS,
            cancel_event=cancel_event,
            max_retries=1,
        )
    except _Cancelled:
        raise
    except Exception as exc:
        _emit(
            log_cb,
            "[WARN] Visual planner unavailable ("
            + _sanitize_error(exc, api_key)
            + "); using the default single diagram.",
            api_key,
        )
        return [dict(item) for item in DEFAULT_DIAGRAM_PLAN]

    try:
        payload = extract_json_value(raw)
    except FlowchartSpecError:
        payload = None
    plan = _coerce_plan_items(payload)
    if plan is None:
        _emit(
            log_cb,
            "[WARN] Visual planner returned invalid JSON; using the default single diagram.",
            api_key,
        )
        return [dict(item) for item in DEFAULT_DIAGRAM_PLAN]
    if len(plan) > min(high, MAX_PLANNED_DIAGRAMS):
        plan = plan[: min(high, MAX_PLANNED_DIAGRAMS)]
    return plan


def _resolve_preset(config: dict[str, Any], preset_key: str | None) -> dict[str, str]:
    presets = load_presets()
    wanted = str(preset_key or config.get("ai_selected_preset") or "exhaustive").strip().lower()
    return next((item for item in presets if item["id"] == wanted), presets[0])


def _resolve_preset_for_job(
    config: dict[str, Any],
    preset_key: str | None,
    saved_model: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Prompt-preset resolution with the M2.3 saved-model pairing fallback.

    An explicit ``preset_key`` always wins (the user may change the prompt
    manually after the switcher auto-applies a pairing). With no explicit
    key, a valid ``prompt_preset_id`` on the active saved model is honored;
    a deleted/unknown paired id falls back to the selected preset.
    """
    if preset_key:
        return _resolve_preset(config, preset_key)
    paired = str((saved_model or {}).get("prompt_preset_id") or "").strip().lower()
    if paired:
        hit = next((item for item in load_presets() if item["id"] == paired), None)
        if hit is not None:
            return hit
    return _resolve_preset(config, None)


def _clamp_chunk_limit(value: Any, fallback: int = DEFAULT_CHUNK_LIMIT) -> int:
    if isinstance(value, bool):
        return fallback
    try:
        parsed = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return fallback
    return max(CHUNK_FLOOR, min(CHUNK_CEIL, parsed))


def _coerce_preset_chunk_override(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None


def resolve_effective_chunk_limit(
    model_id: Any,
    provider_kind: Any,
    configured_limit: Any,
    preset_chunk_override: Any = None,
) -> int:
    """Deterministic model-aware chunk limit (M2.3, ADR 0014 §6).

    Precedence: (1) explicit saved-preset ``chunk_char_limit`` — clamped to
    ``[AI_CHUNK_MIN, AI_CHUNK_MAX]`` and capped at the model's safe ceiling;
    (2) at the untouched configured default (30000), the catalog's
    ``recommended_chunk_chars`` — clamped and ceiling-capped; (3) any custom
    configured limit — clamped and ceiling-capped. The safe ceiling is
    ``(context_window_tokens - max_output_tokens - 2000) * 3`` chars, itself
    clamped into the hard band so tiny/unknown models floor at the minimum.
    """
    try:
        caps = shared_catalog.resolve_model_capabilities(
            str(model_id or ""), str(provider_kind or "") or None
        )
    except Exception:
        caps = None
    ceiling = (
        _clamp_chunk_limit(shared_catalog.safe_chunk_ceiling_chars(caps))
        if caps is not None
        else CHUNK_CEIL
    )
    override = _coerce_preset_chunk_override(preset_chunk_override)
    if override is not None:
        return min(_clamp_chunk_limit(override), ceiling)
    configured = _clamp_chunk_limit(configured_limit)
    if configured == DEFAULT_CHUNK_LIMIT and caps is not None and caps.recommended_chunk_chars:
        return min(_clamp_chunk_limit(caps.recommended_chunk_chars), ceiling)
    return min(configured, ceiling)


_SAVED_OVERRIDE_UNSET = object()


def _effective_limit(
    config: dict[str, Any],
    model_id: Any = None,
    provider_kind: Any = None,
    preset_chunk_override: Any = _SAVED_OVERRIDE_UNSET,
) -> int:
    normalized, _ = normalize_config(config)
    model = (
        str(model_id)
        if model_id is not None
        else str(normalized.get("ai_active_model") or "")
    )
    active_profile = next(
        (
            profile
            for profile in normalized.get("ai_profiles") or []
            if profile.get("id") == normalized.get("ai_active_profile_id")
        ),
        None,
    )
    kind = provider_kind
    if kind is None and active_profile is not None:
        kind = active_profile.get("kind")
    if preset_chunk_override is _SAVED_OVERRIDE_UNSET:
        saved = active_saved_model(
            normalized,
            str(normalized.get("ai_active_profile_id") or ""),
            model,
        )
        override = saved.get("chunk_char_limit") if saved else None
    else:
        override = preset_chunk_override
    return resolve_effective_chunk_limit(
        model, kind, normalized["ai_chunk_char_limit"], preset_chunk_override=override
    )


def _emit(callback: Callable[[str], None] | None, message: str, api_key: Any = "") -> None:
    if callback:
        callback(_sanitize_error(message, api_key))


# ---------------------------------------------------------------------------
# Summarization entry points
# ---------------------------------------------------------------------------

def _usage_frontmatter(usage: Optional[TokenUsage]) -> str:
    """Leading YAML block for actual provider usage (empty when unreported).

    Every string goes through :func:`exporters.yaml_quote`, so a model id or
    provider label containing quotes/newlines can never break the document.
    """
    if usage is None:
        return ""
    lines = [
        "---",
        f"ai_provider: {yaml_quote(usage.provider)}",
        f"ai_model: {yaml_quote(usage.model)}",
        f"input_tokens: {int(usage.input_tokens)}",
        f"output_tokens: {int(usage.output_tokens)}",
        f"total_tokens: {int(usage.total_tokens)}",
        f"ai_calls: {int(usage.calls)}",
    ]
    if usage.partial:
        lines.append("usage_partial: true")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


def _summary_markdown(
    parsed: ParsedTranscript,
    preset: dict[str, str],
    body: str,
    usage: Optional[TokenUsage] = None,
) -> str:
    header = [
        f"# Summary: {parsed.title}",
        "",
        f"- **Title:** {parsed.title}",
        f"- **Channel:** {parsed.channel}",
        f"- **Date:** {parsed.date_str}" if parsed.date_str else "- **Date:**",
    ]
    if parsed.video_url:
        header.append(f"- **Source URL:** {parsed.video_url}")
    if parsed.is_media:
        header.append(f"- **Mode:** {'Meeting' if parsed.source_type == 'meeting' else 'Local Media'}")
        if parsed.participants:
            header.append(f"- **Participants:** {parsed.participants}")
    header.append(f"- **Preset:** {preset['name']} [{preset['file_tag']}]")
    header.append("")
    if parsed.thumbnail_rel_path:
        header.extend([f"![Thumbnail]({parsed.thumbnail_rel_path})", ""])
    header.extend(["---", "", body.strip(), ""])
    return _usage_frontmatter(usage) + "\n".join(header)


def _summary_target(
    parsed: ParsedTranscript,
    config: dict[str, Any],
    preset: dict[str, str],
) -> Path:
    """Resolve the summary path for a YouTube transcript or a media event.

    Media documents reuse the event folder (``_Meetings/<event>/Summary``) and
    a short ``<title>_<preset>.md`` name, per the Stage 3 output convention.
    """
    if not parsed.is_media:
        return build_summary_path(
            resolve_output_dir(config),
            parsed.channel,
            parsed.date_str,
            parsed.title,
            preset["file_tag"],
        )
    safe_title = sanitize_component(parsed.title, fallback="Untitled")
    safe_preset = sanitize_component(
        preset.get("id") or preset.get("file_tag") or "preset",
        fallback="preset",
        max_len=40,
    )
    return parsed.channel_dir / "Summary" / f"{safe_title}_{safe_preset}.md"


def _flowchart_mermaid_body(body: str) -> str:
    """Replace the bare fence with the single-file Mermaid + collapsed JSON body.

    No sidecar files are written: the Mermaid preview renders in Obsidian and the
    ``yt-flowchart-json`` fence inside ``<details>`` stays the source of truth for
    the Studio, PDF, HTML and SVG exports.
    """
    diagrams = decode_flowchart_payload(body)
    if not diagrams:
        return body
    try:
        return flowchart_markdown(
            diagrams, flowchart_render.effective_directions(diagrams)
        )
    except Exception:
        return body


def summarize_file(
    transcript_path: Path | str,
    config: dict[str, Any],
    preset_key: str | None = None,
    custom_prompt: str | None = None,
    overwrite: bool | None = None,
    progress_cb: Callable[[str], None] | None = None,
    log_cb: Callable[[str], None] | None = None,
    cancel_event: Any = None,
    visual_planner: bool | None = None,
    participants: Any = None,
) -> SummaryResult:
    """Summarize one transcript. Never leaves a partial file on error/cancel.

    ``visual_planner`` is an explicit opt-in for the Phase-1 multi-diagram
    planner. It stays off by default so direct library callers keep the exact
    previous LLM call pattern; the app's bridge and download pipeline opt in.
    """
    source = Path(transcript_path)
    normalized, _ = normalize_config(config)
    # M1.2: live resolution never reads plaintext ``ai_api_key`` from the
    # config dict — the key comes from the SecretStore vault entry for the
    # active profile (legacy files are migrated once by load_config).
    api_key = ""
    # Canonical v2 selection; the resolved snapshot below replaces both
    # model and endpoint for every LLM call (mirrors are never read here).
    model = normalized["ai_active_model"]
    limit = _effective_limit(normalized)
    should_overwrite = normalized["ai_overwrite_existing"] if overwrite is None else bool(overwrite)
    # M2.3: rich overrides of the saved model matching the active selection
    # (snapshotted with ``normalized`` for this job; refreshed against the
    # resolved provider below). ``None`` means provider defaults throughout.
    saved_model = active_saved_model(normalized)
    saved_temperature: float | None = None
    saved_max_tokens: int | None = None

    preset = _resolve_preset_for_job(normalized, preset_key, saved_model)
    preset_key_used = preset["id"]
    preset_tag = preset["file_tag"]
    flowchart_mode = is_flowchart_preset(preset)
    diagram_enabled = bool(
        visual_planner
        and not flowchart_mode
        and preset_key_used in DIAGRAM_ENABLED_PRESETS
    )

    # Holds the aggregated usage so every ``result(...)`` can carry it.
    usage_box: list[Optional[TokenUsage]] = [None]

    def result(status: str, summary_path: Optional[Path], chunks: int, message: str) -> SummaryResult:
        return SummaryResult(
            status=status,
            source_path=source,
            summary_path=summary_path,
            preset_key=preset_key_used,
            preset_tag=preset_tag,
            chunks_used=chunks,
            message=_sanitize_error(message, api_key),
            usage=usage_box[0],
        )

    try:
        parsed = parse_transcript_markdown(source)
    except Exception as exc:
        message = _sanitize_error(f"Could not read transcript: {exc}", api_key)
        _emit(log_cb, message, api_key)
        return result("error", None, 0, message)

    # Media transcripts carry their participant list in the frontmatter, so a
    # later Document Studio re-summary keeps the same context automatically.
    if participants is None and parsed.participants:
        participants = parsed.participants

    target = _summary_target(parsed, normalized, preset)

    # Skip BEFORE any HTTP request — different tags never collide.
    if target.exists() and not should_overwrite:
        message = f"Summary already exists (use overwrite to regenerate): {target.name}"
        _emit(progress_cb, message, api_key)
        return result("skipped", target, 0, message)

    if _is_cancelled(cancel_event):
        return result("cancelled", None, 0, "Cancelled before summarization started.")

    # Resolve + snapshot the active Provider Profile exactly once for this
    # job: switching profiles in Settings mid-job cannot affect this run.
    # A locked_other_pc vault entry surfaces as an actionable ProviderError.
    try:
        resolved = ai_providers.resolve_provider_config(normalized)
    except ProviderError as exc:
        message = _sanitize_error(exc, api_key)
        _emit(log_cb, message, api_key)
        return result("error", None, 0, message)
    api_key = resolved.api_key
    model = resolved.model
    endpoint: Any = resolved
    # M2.3: refresh saved overrides against the resolved snapshot, then size
    # chunks for this concrete model (preset override > catalog recommended
    # at the untouched default > custom configured limit; always capped).
    resolved_saved = active_saved_model(normalized, resolved.profile_id, resolved.model)
    if resolved_saved is not None:
        saved_model = resolved_saved
    if saved_model is not None:
        raw_temperature = saved_model.get("temperature")
        if isinstance(raw_temperature, (int, float)) and not isinstance(raw_temperature, bool):
            saved_temperature = float(raw_temperature)
        raw_max_tokens = saved_model.get("max_tokens")
        if isinstance(raw_max_tokens, int) and not isinstance(raw_max_tokens, bool):
            saved_max_tokens = raw_max_tokens
    configured_limit = _clamp_chunk_limit(normalized["ai_chunk_char_limit"])
    limit = resolve_effective_chunk_limit(
        resolved.model,
        resolved.kind,
        configured_limit,
        preset_chunk_override=(saved_model or {}).get("chunk_char_limit"),
    )
    if limit != configured_limit:
        _emit(
            log_cb,
            f"[AI] Model-aware chunking for {resolved.model}: "
            f"chunk limit {configured_limit} -> {limit} chars.",
            api_key,
        )
    # Actual usage of every provider call in this job (map, reduce, retries and
    # the visual planner all go through ai_providers.chat_completion).
    usage_acc = ai_providers.UsageAccumulator(provider=resolved.kind, model=model)
    usage_token = ai_providers.begin_token_usage(usage_acc)
    try:
        if len(parsed.body_text) <= limit:
            if flowchart_mode:
                _emit(progress_cb, "Generating editorial flowchart...", api_key)
                body = _chat_flowchart_with_retry(
                    endpoint, api_key, model,
                    _system_prompt(preset, custom_prompt, parsed.language, participants=participants),
                    parsed.body_text,
                    language=parsed.language,
                    cancel_event=cancel_event,
                    log_cb=log_cb,
                    max_tokens=saved_max_tokens,
                    temperature=saved_temperature,
                )
            else:
                _emit(progress_cb, "Summarizing (single pass)...", api_key)
                diagram_plan = None
                if diagram_enabled:
                    _emit(progress_cb, "Planning diagrams...", api_key)
                    diagram_plan = plan_diagrams(
                        parsed.body_text,
                        parsed.language,
                        endpoint,
                        api_key,
                        model,
                        cancel_event=cancel_event,
                        log_cb=log_cb,
                    )
                body = _chat_with_language_retry(
                    endpoint, api_key, model,
                    _system_prompt(preset, custom_prompt, parsed.language, diagram_plan, participants=participants),
                    parsed.body_text,
                    language=parsed.language,
                    cancel_event=cancel_event,
                    log_cb=log_cb,
                    max_tokens=saved_max_tokens,
                    temperature=saved_temperature,
                )
            chunks_used = 1
        else:
            chunks = chunk_text(parsed.body_text, limit)
            _emit(
                log_cb,
                f"[AI] Map-reduce summarization: splitting transcript into "
                f"{len(chunks)} chunk(s) of up to {limit} chars.",
                api_key,
            )
            map_summaries: list[str] = []
            for index, piece in enumerate(chunks, start=1):
                if _is_cancelled(cancel_event):
                    raise _Cancelled()
                _emit(progress_cb, f"Chunk {index}/{len(chunks)}...", api_key)
                if flowchart_mode:
                    # Evidence extraction stays plain text: JSON is never
                    # concatenated across map calls.
                    map_prompt = (
                        FLOWCHART_MAP_INSTRUCTION
                        + _language_block(parsed.language)
                        + "\n\n" + MAP_INSTRUCTION
                    )
                else:
                    map_prompt = (
                        _system_prompt(preset, custom_prompt, parsed.language, participants=participants)
                        + "\n\n" + MAP_INSTRUCTION
                    )
                map_summaries.append(
                    _chat_with_language_retry(
                        endpoint, api_key, model, map_prompt,
                        f"Segment {index} of {len(chunks)}:\n\n{piece}",
                        language=parsed.language,
                        cancel_event=cancel_event,
                        log_cb=log_cb,
                        max_tokens=saved_max_tokens,
                        temperature=saved_temperature,
                    )
                )
            chunks_used = len(chunks)

            combined = "\n\n".join(map_summaries)
            if flowchart_mode:
                reduce_notes_system = (
                    FLOWCHART_REDUCE_INSTRUCTION + _language_block(parsed.language)
                    + "\n\n" + REDUCE_INSTRUCTION
                )
            else:
                reduce_notes_system = (
                    _system_prompt(preset, custom_prompt, parsed.language, participants=participants)
                    + "\n\n" + REDUCE_INSTRUCTION
                )
            # Bounded hierarchical reduce (max 2 extra levels) for extreme length.
            for _ in range(2):
                if len(combined) <= limit:
                    break
                combined = "\n\n".join(
                    _chat_with_language_retry(
                        endpoint, api_key, model,
                        reduce_notes_system,
                        f"Combine these partial summaries:\n\n{piece}",
                        language=parsed.language,
                        cancel_event=cancel_event,
                        log_cb=log_cb,
                        max_tokens=saved_max_tokens,
                        temperature=saved_temperature,
                    )
                    for piece in chunk_text(combined, limit)
                )

            if flowchart_mode:
                _emit(progress_cb, "Synthesizing final flowchart...", api_key)
                body = _chat_flowchart_with_retry(
                    endpoint, api_key, model,
                    _system_prompt(preset, custom_prompt, parsed.language, participants=participants)
                    + "\n\n" + REDUCE_INSTRUCTION,
                    "Design the final editorial flowchart from these segment "
                    f"notes:\n\n{combined}",
                    language=parsed.language,
                    cancel_event=cancel_event,
                    log_cb=log_cb,
                    max_tokens=saved_max_tokens,
                    temperature=saved_temperature,
                )
            else:
                _emit(progress_cb, "Synthesizing final summary...", api_key)
                diagram_plan = None
                if diagram_enabled:
                    _emit(progress_cb, "Planning diagrams...", api_key)
                    diagram_plan = plan_diagrams(
                        combined,
                        parsed.language,
                        endpoint,
                        api_key,
                        model,
                        cancel_event=cancel_event,
                        log_cb=log_cb,
                    )
                body = _chat_with_language_retry(
                    endpoint, api_key, model,
                    _system_prompt(preset, custom_prompt, parsed.language, diagram_plan, participants=participants)
                    + "\n\n" + REDUCE_INSTRUCTION,
                    f"Synthesize these segment summaries into the final document:\n\n{combined}",
                    language=parsed.language,
                    cancel_event=cancel_event,
                    log_cb=log_cb,
                    max_tokens=saved_max_tokens,
                    temperature=saved_temperature,
                )
    except _Cancelled:
        return result("cancelled", None, 0, "Cancelled — no summary file written.")
    except ProviderError as exc:
        message = _sanitize_error(exc, api_key)
        _emit(log_cb, message, api_key)
        return result("error", None, 0, message)
    except Exception as exc:
        message = _sanitize_error(f"Summarization failed: {exc}", api_key)
        _emit(log_cb, message, api_key)
        return result("error", None, 0, message)
    finally:
        ai_providers.end_token_usage(usage_token)
        secret_vault.untrack_secret(api_key)

    usage_box[0] = usage_acc.snapshot()

    if _is_cancelled(cancel_event):
        return result("cancelled", None, chunks_used, "Cancelled before writing the summary.")

    if flowchart_mode:
        body = _flowchart_mermaid_body(body)

    markdown = _summary_markdown(parsed, preset, body, usage=usage_box[0])
    if not body.strip() or not markdown.strip():
        return result("error", None, chunks_used, "Provider returned no usable summary text.")
    try:
        atomic_write_text(target, markdown)
    except OSError as exc:
        message = _sanitize_error(f"Could not write summary: {exc}", api_key)
        _emit(log_cb, message, api_key)
        return result("error", None, chunks_used, message)

    return result("success", target, chunks_used, "Summary saved.")


def summarize_paths(
    inputs: Any,
    config: dict[str, Any],
    preset_key: str | None = None,
    custom_prompt: str | None = None,
    overwrite: bool | None = None,
    progress_cb: Callable[[str], None] | None = None,
    log_cb: Callable[[str], None] | None = None,
    cancel_event: Any = None,
    visual_planner: bool | None = None,
    participants: Any = None,
) -> list[SummaryResult]:
    """Batch entry point for Tab 3: discover files, then summarize sequentially."""
    paths = discover_transcripts(inputs)
    results: list[SummaryResult] = []
    for index, path in enumerate(paths):
        if index > 0 and _is_cancelled(cancel_event):
            preset = _resolve_preset(normalize_config(config)[0], preset_key)
            remaining = [
                SummaryResult("cancelled", item, None, preset["id"], preset["file_tag"], 0,
                              "Cancelled — batch stopped.")
                for item in paths[index:]
            ]
            results.extend(remaining)
            break
        _emit(progress_cb, f"Summary {index + 1}/{len(paths)}: {path.name}")
        results.append(
            summarize_file(
                path, config, preset_key=preset_key, custom_prompt=custom_prompt,
                overwrite=overwrite, progress_cb=progress_cb, log_cb=log_cb,
                cancel_event=cancel_event, visual_planner=visual_planner,
                participants=participants,
            )
        )
    return results
