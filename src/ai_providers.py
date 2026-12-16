"""Multi-provider HTTP seam (ADR 0009): OpenAI-compatible (incl. NVIDIA NIM
templates from ``config_manager.PROVIDER_TEMPLATES``), Anthropic, Gemini.

All protocol calls use ``requests`` (already a runtime dependency; zero new
dependencies). Every call honors timeouts, the retryable/fatal status policy,
cancellation and secret scrubbing. Provider keys are resolved from the DPAPI
vault by profile id (or an explicit transient key) and are never placed in a
URL — Gemini always uses the ``x-goog-api-key`` header, never ``?key=``.
"""

from __future__ import annotations

import contextvars
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator, Optional

import requests

import secret_vault
from config_manager import PROVIDER_TEMPLATES, infer_provider_kind, normalize_config
from secret_safety import sanitize

TRANSIENT_STATUSES = {429, 500, 502, 503, 504}
FATAL_STATUSES = {400, 401, 403, 404}
SUMMARIZE_TIMEOUT = (15, 180)
PROBE_TIMEOUT = (10, 25)
MODELS_TIMEOUT = (10, 25)
PLANNER_TIMEOUT = (10, 60)
ANTHROPIC_VERSION = "2023-06-01"
ANTHROPIC_DEFAULT_MAX_TOKENS = 8192


class ProviderError(RuntimeError):
    """Clean, secret-free provider failure with an optional HTTP status code."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class ProviderCancelled(RuntimeError):
    """Internal control-flow signal for cancellation."""

    # Summarizer alias: summarizer._Cancelled is this class.
    pass


@dataclass
class ResolvedProviderConfig:
    """Snapshot of one provider selection, resolved once per job."""

    profile_id: str
    kind: str
    base_url: str
    model: str
    api_key: str = ""
    requires_key: bool = True
    label: str = ""


@dataclass
class ConnectionTestResult:
    ok: bool
    message: str
    status_code: Optional[int] = None


@dataclass
class FetchModelsResult:
    ok: bool
    models: list[str]
    message: str
    status_code: Optional[int] = None


# ---------------------------------------------------------------------------
# Actual token usage (v1.13.0): provider-reported counts only, never estimates
# ---------------------------------------------------------------------------

@dataclass
class TokenUsage:
    """Actual token counts reported by one or more provider calls."""

    provider: str = ""
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    calls: int = 1
    partial: bool = False

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe payload shape shared by frontmatter, Studio and job_state."""
        return {
            "provider": str(self.provider or ""),
            "model": str(self.model or ""),
            "input_tokens": int(self.input_tokens),
            "output_tokens": int(self.output_tokens),
            "total_tokens": int(self.total_tokens),
            "calls": int(self.calls),
            "partial": bool(self.partial),
        }


_MISSING = object()


def _non_negative_int(value: Any) -> Optional[int]:
    """Strict int check: bools, floats, numeric strings and negatives fail."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


def _usage_int(mapping: dict[str, Any], key: str) -> Any:
    """Return the int, ``None`` for an invalid value, or ``_MISSING``."""
    if key not in mapping:
        return _MISSING
    return _non_negative_int(mapping.get(key))


def _usage_totals(
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    total_tokens: Optional[int],
    *,
    provider: str,
    model: str,
) -> TokenUsage:
    total = total_tokens if total_tokens is not None else int(input_tokens or 0) + int(output_tokens or 0)
    return TokenUsage(
        provider=str(provider or ""),
        model=str(model or ""),
        input_tokens=int(input_tokens or 0),
        output_tokens=int(output_tokens or 0),
        total_tokens=int(total),
        calls=1,
        partial=False,
    )


def _openai_usage(usage: Any, provider: str, model: str) -> Optional[TokenUsage]:
    if not isinstance(usage, dict):
        return None
    prompt = _usage_int(usage, "prompt_tokens")
    if prompt is _MISSING:
        prompt = _usage_int(usage, "input_tokens")
    completion = _usage_int(usage, "completion_tokens")
    if completion is _MISSING:
        completion = _usage_int(usage, "output_tokens")
    total = _usage_int(usage, "total_tokens")
    if prompt is _MISSING or completion is _MISSING:
        return None
    if prompt is None or completion is None:  # present but malformed/negative
        return None
    return _usage_totals(
        prompt, completion, None if total in (_MISSING, None) else total,
        provider=provider, model=model,
    )


def _ollama_usage(payload: dict[str, Any], provider: str, model: str) -> Optional[TokenUsage]:
    prompt = _usage_int(payload, "prompt_eval_count")
    completion = _usage_int(payload, "eval_count")
    if prompt is _MISSING or completion is _MISSING or prompt is None or completion is None:
        return None
    return _usage_totals(prompt, completion, None, provider=provider, model=model)


def _anthropic_usage(usage: Any, provider: str, model: str) -> Optional[TokenUsage]:
    if not isinstance(usage, dict):
        return None
    prompt = _usage_int(usage, "input_tokens")
    completion = _usage_int(usage, "output_tokens")
    if prompt is _MISSING or completion is _MISSING or prompt is None or completion is None:
        return None
    # Cache writes and cache reads are billed as input tokens.
    cached = 0
    for key in ("cache_creation_input_tokens", "cache_read_input_tokens"):
        extra = _usage_int(usage, key)
        if extra is not _MISSING and extra is not None:
            cached += int(extra)
    return _usage_totals(prompt + cached, completion, None, provider=provider, model=model)


def _gemini_usage(metadata: Any, provider: str, model: str) -> Optional[TokenUsage]:
    if not isinstance(metadata, dict):
        return None
    prompt = _usage_int(metadata, "promptTokenCount")
    completion = _usage_int(metadata, "candidatesTokenCount")
    if prompt is _MISSING or completion is _MISSING or prompt is None or completion is None:
        return None
    # Reasoning/thinking tokens are billed as output tokens.
    thoughts = _usage_int(metadata, "thoughtsTokenCount")
    if thoughts is not _MISSING and thoughts is not None:
        completion += int(thoughts)
    total = _usage_int(metadata, "totalTokenCount")
    return _usage_totals(
        prompt, completion, None if total in (_MISSING, None) else total,
        provider=provider, model=model,
    )


def extract_token_usage(kind: Any, payload: Any, model: Any = "") -> Optional[TokenUsage]:
    """Extract real provider-reported usage; ``None`` when absent or malformed.

    Never raises and never invents zeros: a provider that reports no usage
    yields ``None`` so callers can keep the legacy document shape.
    """
    if not isinstance(payload, dict):
        return None
    provider = str(kind or "").strip()
    label = str(model or "").strip()
    try:
        if provider == "anthropic":
            return _anthropic_usage(payload.get("usage"), provider, label)
        if provider == "gemini":
            return _gemini_usage(payload.get("usageMetadata"), provider, label)
        if provider == "openai_compatible":
            return _openai_usage(payload.get("usage"), provider, label) or _ollama_usage(
                payload, provider, label
            )
        return None
    except Exception:  # defensive: usage extraction must never break a summary
        return None


class UsageAccumulator:
    """Thread-safe sum of the usage reported by every call in one AI action."""

    def __init__(self, provider: str = "", model: str = "") -> None:
        self._lock = threading.Lock()
        self.provider = str(provider or "")
        self.model = str(model or "")
        self.input_tokens = 0
        self.output_tokens = 0
        self.total_tokens = 0
        self.calls_total = 0
        self.calls_with_usage = 0
        self._partial = False

    def record(self, usage: Optional[TokenUsage], *, provider: str = "", model: str = "") -> None:
        """Count one attempted call; ``usage=None`` marks the run partial."""
        with self._lock:
            self.calls_total += 1
            if provider and not self.provider:
                self.provider = str(provider)
            if model:
                self.model = str(model)
            if usage is None:
                self._partial = True
                return
            self.calls_with_usage += 1
            self.input_tokens += int(usage.input_tokens)
            self.output_tokens += int(usage.output_tokens)
            self.total_tokens += int(usage.total_tokens)
            if usage.provider and not self.provider:
                self.provider = str(usage.provider)
            if usage.model:
                self.model = str(usage.model)

    def merge(self, usage: Optional[TokenUsage]) -> None:
        """Add an already-aggregated usage without counting an extra call."""
        if usage is None:
            return
        with self._lock:
            self.calls_total += max(0, int(usage.calls))
            self.calls_with_usage += max(0, int(usage.calls))
            self.input_tokens += int(usage.input_tokens)
            self.output_tokens += int(usage.output_tokens)
            self.total_tokens += int(usage.total_tokens)
            self._partial = self._partial or bool(usage.partial)
            if usage.provider and not self.provider:
                self.provider = str(usage.provider)
            if usage.model:
                self.model = str(usage.model)

    def snapshot(self) -> Optional[TokenUsage]:
        """Totals for the whole action, or ``None`` when no call reported usage."""
        with self._lock:
            if self.calls_with_usage == 0:
                return None
            return TokenUsage(
                provider=self.provider,
                model=self.model,
                input_tokens=self.input_tokens,
                output_tokens=self.output_tokens,
                total_tokens=self.total_tokens,
                calls=self.calls_total,
                partial=self._partial or 0 < self.calls_with_usage < self.calls_total,
            )


#: Context-local accumulator so parallel/threaded workers stay isolated.
_ACTIVE_USAGE: contextvars.ContextVar[Optional[UsageAccumulator]] = contextvars.ContextVar(
    "yt_active_token_usage", default=None
)


def begin_token_usage(accumulator: UsageAccumulator) -> contextvars.Token:
    """Bind ``accumulator`` to the current context (pair with end_token_usage)."""
    return _ACTIVE_USAGE.set(accumulator)


def end_token_usage(token: contextvars.Token) -> None:
    """Restore the previously bound accumulator (never raises)."""
    try:
        _ACTIVE_USAGE.reset(token)
    except Exception:
        pass


@contextmanager
def collect_token_usage(provider: str = "", model: str = "") -> Iterator[UsageAccumulator]:
    """Collect the usage of every provider call made inside the block."""
    accumulator = UsageAccumulator(provider=provider, model=model)
    token = begin_token_usage(accumulator)
    try:
        yield accumulator
    finally:
        end_token_usage(token)


def record_token_usage(
    usage: Optional[TokenUsage], *, provider: str = "", model: str = ""
) -> None:
    """Record one call on the active collector; a silent no-op outside one."""
    accumulator = _ACTIVE_USAGE.get()
    if accumulator is None:
        return
    accumulator.record(usage, provider=provider, model=model)



# ---------------------------------------------------------------------------
# Scrubbing / cancellation helpers
# ---------------------------------------------------------------------------

def scrub_secrets_for(api_key: Any = "") -> list[str]:
    """Explicit key plus tracked in-flight secrets (internal only).

    M1.2: the whole vault is never decrypted for scrubbing — only keys
    actually resolved for the in-flight operation (registered by
    ``resolve_provider_config``) plus the explicit key are scrubbed.
    """
    secrets: list[str] = []
    key = str(api_key or "").strip()
    if key:
        secrets.append(key)
    try:
        for secret in secret_vault.list_tracked_secrets():
            if secret and secret not in secrets:
                secrets.append(secret)
    except Exception:
        pass
    return secrets


def sanitize_error(text: Any, api_key: Any = "") -> str:
    return sanitize(text, "", extra_secrets=scrub_secrets_for(api_key))


def is_cancelled(cancel_event: Any) -> bool:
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


# ---------------------------------------------------------------------------
# URL builders
# ---------------------------------------------------------------------------

def build_endpoint(base_url: Any) -> str:
    """OpenAI-compatible ``/chat/completions`` URL (legacy normalization)."""
    url = str(base_url or "").strip().rstrip("/")
    if not url:
        url = "https://api.openai.com/v1"
    if url.endswith("/chat/completions"):
        return url
    return url + "/chat/completions"


def _build_models_url(base_url: str) -> str:
    url = str(base_url or "").strip().rstrip("/")
    if not url:
        raise ValueError("API Base URL is required.")
    suffix = "/chat/completions"
    if url.endswith(suffix):
        url = url[:-len(suffix)].rstrip("/")
    if url.endswith("/models"):
        return url
    return url + "/models"


build_models_url = _build_models_url


def _normalize_base(kind: str, base_url: Any) -> str:
    url = str(base_url or "").strip().rstrip("/")
    if url.endswith("/chat/completions"):
        url = url[: -len("/chat/completions")].rstrip("/")
    if url.endswith("/messages"):
        url = url[: -len("/messages")].rstrip("/")
    return url


def _gemini_model_id(model: Any) -> str:
    """Strip every leading ``models/`` so user-typed ids never double-prefix."""
    model_id = str(model or "").strip()
    while model_id.startswith("models/"):
        model_id = model_id[len("models/"):].lstrip("/")
    return model_id


def _chat_url(resolved: ResolvedProviderConfig) -> str:
    base = _normalize_base(resolved.kind, resolved.base_url)
    if resolved.kind == "anthropic":
        return (base or "https://api.anthropic.com/v1") + "/messages"
    if resolved.kind == "gemini":
        model = _gemini_model_id(resolved.model)
        return f"{base}/models/{model}:generateContent"
    return build_endpoint(base)


def _models_url(resolved: ResolvedProviderConfig) -> str:
    base = _normalize_base(resolved.kind, resolved.base_url)
    if resolved.kind == "anthropic":
        base = base or "https://api.anthropic.com/v1"
    elif resolved.kind == "gemini":
        base = base or "https://generativelanguage.googleapis.com/v1beta"
    return _build_models_url(base)


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------

def resolve_provider_config(
    config: dict[str, Any] | None = None,
    *,
    profile_id: Any = None,
    kind: Any = None,
    base_url: Any = None,
    model: Any = None,
    transient_api_key: Any = None,
    payload: dict[str, Any] | None = None,
) -> ResolvedProviderConfig:
    """Resolve a profile/config/payload into a one-shot provider snapshot.

    Key resolution (M1.2, ADR 0014 §4): explicit ``transient_api_key``
    (unsaved Test Connection / Fetch Models / pre-save verification only),
    else the SecretStore vault entry by profile id. Plaintext
    ``ai_api_key`` config values and arbitrary payload ``api_key`` fields
    are never read on live paths; the one-time ``load_config`` migration
    moves legacy keys into the vault before any resolution happens. The
    resolved key is registered for in-flight scrubbing — callers release
    it with ``secret_vault.untrack_secret(resolved.api_key)`` in a
    ``finally`` block. A vault entry locked to another PC (or a corrupt
    vault) raises an actionable :class:`ProviderError`.
    """
    payload = dict(payload or {})
    cfg_in: dict[str, Any] = dict(config or {})

    wanted_profile = str(
        profile_id or payload.get("profile_id") or payload.get("id") or ""
    ).strip()
    normalized, _ = normalize_config(cfg_in) if cfg_in else normalize_config({})
    profiles = normalized.get("ai_profiles") or []

    profile: dict[str, Any] | None = None
    if wanted_profile:
        profile = next((p for p in profiles if p.get("id") == wanted_profile), None)
    if profile is None and cfg_in:
        active = normalized.get("ai_active_profile_id")
        profile = next((p for p in profiles if p.get("id") == active), None) or (
            profiles[0] if profiles else None
        )

    explicit_base = str(
        base_url or payload.get("base_url") or payload.get("ai_api_base_url") or ""
    ).strip()
    resolved_kind = str(kind or payload.get("kind") or "").strip()
    if not resolved_kind:
        resolved_kind = str((profile or {}).get("kind") or "") or infer_provider_kind(
            explicit_base or (profile or {}).get("base_url") or ""
        )
    if resolved_kind not in ("openai_compatible", "anthropic", "gemini"):
        resolved_kind = "openai_compatible"

    # Live resolution reads the profile (or explicit payload) only; the
    # synced ai_api_base_url mirror in normalized config is never consulted.
    resolved_base = explicit_base or str((profile or {}).get("base_url") or "") or next(
        (str(t.get("base_url") or "") for t in PROVIDER_TEMPLATES if t.get("kind") == resolved_kind),
        "",
    )
    resolved_base = _normalize_base(resolved_kind, resolved_base)

    explicit_model = str(
        model or payload.get("model") or payload.get("ai_model") or payload.get("default_model") or ""
    ).strip()
    if explicit_model:
        resolved_model = explicit_model
    elif profile is not None and not wanted_profile and profile.get("id") == normalized.get("ai_active_profile_id"):
        resolved_model = str(normalized.get("ai_active_model") or profile.get("default_model") or "")
    else:
        resolved_model = str((profile or {}).get("default_model") or normalized.get("ai_active_model") or "")

    resolved_profile_id = wanted_profile or str((profile or {}).get("id") or "openai-default")
    label = str((profile or {}).get("label") or payload.get("label") or resolved_profile_id)
    requires_key = (profile or {}).get("requires_key")
    requires_key = True if requires_key is None else bool(requires_key)

    transient = transient_api_key if transient_api_key is not None else payload.get("transient_api_key")
    if isinstance(transient, str) and not transient.strip():
        transient = None  # empty means "no unsaved key typed" -> fall through to vault
    if transient is not None:
        key = str(transient or "")
    else:
        plaintext, status = secret_vault.get_secret(resolved_profile_id)
        if status == "locked_other_pc" and requires_key:
            raise ProviderError(
                f"API key for '{label}' is locked to another Windows PC. "
                "Open Settings to re-enter it."
            )
        if status == "corrupt":
            raise ProviderError(
                f"API key for '{label}' cannot be read because the secure "
                "vault (secrets.dat) is corrupt. Restore it from "
                "secrets.dat.bak or remove the quarantined "
                "secrets.dat.corrupt.* file, then re-enter keys in Settings."
            )
        key = plaintext or ""
    if key:
        secret_vault.track_secret(key)

    return ResolvedProviderConfig(
        profile_id=resolved_profile_id,
        kind=resolved_kind,
        base_url=resolved_base,
        # Blank is preserved: fetch-models works with "", while chat calls
        # fail fast in chat_completion instead of sending an empty model.
        model=resolved_model,
        api_key=key,
        requires_key=requires_key,
        label=label,
    )


# ---------------------------------------------------------------------------
# Low-level request with the legacy retry policy
# ---------------------------------------------------------------------------

def _status_of(response: Any) -> Optional[int]:
    try:
        return int(response.status_code)
    except (TypeError, ValueError, AttributeError):
        return None


def _request_with_retry(
    resolved: ResolvedProviderConfig,
    *,
    method: str,
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any] | None,
    timeout: Any,
    cancel_event: Any = None,
    max_retries: int = 3,
    backoff_sec: float = 0.5,
) -> tuple[Any, Optional[int]]:
    attempt = 0
    while True:
        if is_cancelled(cancel_event):
            raise ProviderCancelled()
        attempt += 1
        try:
            if method == "GET":
                response = requests.get(url, headers=headers, timeout=timeout)
            else:
                response = requests.post(url, json=payload, headers=headers, timeout=timeout)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            if attempt <= max_retries:
                if is_cancelled(cancel_event):
                    raise ProviderCancelled()
                time.sleep(backoff_sec * attempt)
                continue
            raise ProviderError(sanitize_error(f"Network error: {exc}", resolved.api_key))
        except requests.exceptions.RequestException as exc:
            raise ProviderError(sanitize_error(f"Request failed: {exc}", resolved.api_key))

        status_code = _status_of(response)
        if status_code in FATAL_STATUSES:
            detail = sanitize_error(getattr(response, "text", ""), resolved.api_key)
            message = f"Provider returned HTTP {status_code}"
            raise ProviderError(f"{message}: {detail}".rstrip(": ") if detail else message, status_code)
        if status_code in TRANSIENT_STATUSES:
            if attempt <= max_retries:
                if is_cancelled(cancel_event):
                    raise ProviderCancelled()
                time.sleep(backoff_sec * attempt)
                continue
            raise ProviderError(
                f"Provider returned HTTP {status_code} after {attempt} attempts.", status_code
            )
        if status_code is not None and status_code >= 400:
            raise ProviderError(f"Provider returned HTTP {status_code}.", status_code)
        return response, status_code


def _parse_json(response: Any, resolved: ResolvedProviderConfig, status_code: Optional[int]) -> Any:
    try:
        return response.json()
    except (ValueError, TypeError) as exc:
        raise ProviderError(
            sanitize_error(f"Malformed provider response: {exc}", resolved.api_key), status_code
        )


def headers_for(resolved: ResolvedProviderConfig) -> dict[str, str]:
    if resolved.kind == "anthropic":
        headers = {
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        if resolved.api_key:
            headers["x-api-key"] = resolved.api_key
        return headers
    if resolved.kind == "gemini":
        headers = {"Content-Type": "application/json"}
        if resolved.api_key:
            headers["x-goog-api-key"] = resolved.api_key
        return headers
    headers = {"Content-Type": "application/json"}
    if resolved.api_key:
        headers["Authorization"] = f"Bearer {resolved.api_key}"
    return headers


# ---------------------------------------------------------------------------
# Chat completions
# ---------------------------------------------------------------------------

def _extract_openai_text(data: Any, resolved: ResolvedProviderConfig, status_code: Optional[int]) -> str:
    try:
        content = data["choices"][0]["message"]["content"]
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        raise ProviderError(
            sanitize_error(f"Malformed provider response: {exc}", resolved.api_key), status_code
        )
    return _require_text(content, resolved, status_code)


def _extract_anthropic_text(data: Any, resolved: ResolvedProviderConfig, status_code: Optional[int]) -> str:
    if isinstance(data, dict) and isinstance(data.get("content"), str):
        return _require_text(data["content"], resolved, status_code)
    blocks = data.get("content") if isinstance(data, dict) else None
    if not isinstance(blocks, list):
        raise ProviderError(
            sanitize_error("Malformed provider response: expected Anthropic content blocks", resolved.api_key),
            status_code,
        )
    parts = [
        str(block.get("text") or "")
        for block in blocks
        if isinstance(block, dict) and block.get("type", "text") == "text"
    ]
    return _require_text("\n".join(p for p in parts if p), resolved, status_code)


def _extract_gemini_text(data: Any, resolved: ResolvedProviderConfig, status_code: Optional[int]) -> str:
    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        raise ProviderError(
            sanitize_error(f"Malformed provider response: {exc}", resolved.api_key), status_code
        )
    if not isinstance(parts, list):
        return _require_text("", resolved, status_code)
    texts = [str(part.get("text") or "") for part in parts if isinstance(part, dict)]
    return _require_text("\n".join(t for t in texts if t), resolved, status_code)


def _require_text(content: Any, resolved: ResolvedProviderConfig, status_code: Optional[int]) -> str:
    if not isinstance(content, str) or not content.strip():
        raise ProviderError("Provider returned an empty response.", status_code)
    return content.strip()


def chat_completion(
    resolved: ResolvedProviderConfig,
    system_prompt: str,
    user_text: str,
    *,
    timeout: Any = SUMMARIZE_TIMEOUT,
    max_tokens: Optional[int] = None,
    temperature: float | None = None,
    cancel_event: Any = None,
    max_retries: int = 3,
    backoff_sec: float = 0.5,
) -> str:
    """POST one chat completion via the resolved provider protocol."""
    if not str(resolved.model or "").strip():
        raise ProviderError(
            "No model selected. Fetch models or enter a model ID in Settings -> AI."
        )
    url = _chat_url(resolved)
    headers = headers_for(resolved)
    if resolved.kind == "anthropic":
        payload: dict[str, Any] = {
            "model": resolved.model,
            # 8192 by default: exhaustive/study summaries need room; an
            # explicit positive max_tokens (probe/planner/repair) is honored.
            "max_tokens": max_tokens or ANTHROPIC_DEFAULT_MAX_TOKENS,
            "messages": [{"role": "user", "content": user_text}],
        }
        if system_prompt and system_prompt.strip():
            payload["system"] = system_prompt
        if temperature is not None:
            payload["temperature"] = temperature
    elif resolved.kind == "gemini":
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        }
        generation: dict[str, Any] = {}
        if temperature is not None:
            generation["temperature"] = temperature
        if max_tokens is not None:
            generation["maxOutputTokens"] = max_tokens
        if generation:
            payload["generationConfig"] = generation
    else:
        payload = {
            "model": resolved.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

    response, status_code = _request_with_retry(
        resolved, method="POST", url=url, headers=headers, payload=payload,
        timeout=timeout, cancel_event=cancel_event,
        max_retries=max_retries, backoff_sec=backoff_sec,
    )
    data = _parse_json(response, resolved, status_code)
    # Actual usage is recorded only for a call that returned a JSON body; a
    # network/429 retry that never succeeded is not counted.
    record_token_usage(
        extract_token_usage(resolved.kind, data, model=resolved.model),
        provider=resolved.kind,
        model=resolved.model,
    )
    if resolved.kind == "anthropic":
        return _extract_anthropic_text(data, resolved, status_code)
    if resolved.kind == "gemini":
        return _extract_gemini_text(data, resolved, status_code)
    return _extract_openai_text(data, resolved, status_code)


# ---------------------------------------------------------------------------
# Model discovery
# ---------------------------------------------------------------------------

def _extract_model_ids(data: Any, kind: str) -> list[str] | None:
    raw: Any = None
    if isinstance(data, dict):
        raw = data.get("data") if data.get("data") is not None else data.get("models")
    elif isinstance(data, list):
        raw = data
    if not isinstance(raw, list):
        return None
    models: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if kind == "gemini" and isinstance(item, dict):
            methods = item.get("supportedGenerationMethods")
            if isinstance(methods, list) and "generateContent" not in methods:
                continue
            model_id = str(item.get("name") or item.get("id") or "")
        elif isinstance(item, dict):
            model_id = str(item.get("id") or item.get("name") or "")
        else:
            model_id = str(item or "")
        model_id = model_id.strip()
        if model_id.startswith("models/"):
            model_id = model_id[len("models/"):].strip()
        if not model_id or model_id in seen:
            continue
        seen.add(model_id)
        models.append(model_id)
    models.sort(key=str.lower)
    return models


def fetch_models_for(
    resolved: ResolvedProviderConfig,
    timeout: Any = MODELS_TIMEOUT,
) -> FetchModelsResult:
    """Discover model IDs for the resolved provider; never leaks the key."""
    try:
        url = _models_url(resolved)
    except ValueError as exc:
        return FetchModelsResult(False, [], sanitize_error(exc, resolved.api_key))
    headers = headers_for(resolved)
    if resolved.kind == "openai_compatible":
        headers = {"Accept": "application/json"}
        if resolved.api_key:
            headers["Authorization"] = f"Bearer {resolved.api_key}"
    try:
        response = requests.get(url, headers=headers, timeout=timeout)
    except requests.exceptions.RequestException as exc:
        return FetchModelsResult(False, [], sanitize_error(f"Network error: {exc}", resolved.api_key))
    except Exception as exc:
        return FetchModelsResult(False, [], sanitize_error(f"Model request failed: {exc}", resolved.api_key))

    status_code = _status_of(response)
    if status_code is not None and status_code >= 400:
        detail = sanitize_error(getattr(response, "text", ""), resolved.api_key)
        message = f"Provider returned HTTP {status_code}"
        return FetchModelsResult(
            False, [], f"{message}: {detail}".rstrip(": ") if detail else message, status_code
        )
    try:
        payload = response.json()
    except (ValueError, TypeError) as exc:
        return FetchModelsResult(
            False, [], sanitize_error(f"Malformed model list: {exc}", resolved.api_key), status_code
        )
    models = _extract_model_ids(payload, resolved.kind)
    if models is None:
        return FetchModelsResult(False, [], "Malformed model list: expected a list of models.", status_code)
    if not models:
        return FetchModelsResult(False, [], "No models were returned by the provider.", status_code)
    return FetchModelsResult(True, models, f"Found {len(models)} model(s).", status_code)


def fetch_models(
    resolved: ResolvedProviderConfig,
    timeout: Any = MODELS_TIMEOUT,
) -> FetchModelsResult:
    return fetch_models_for(resolved, timeout)


# ---------------------------------------------------------------------------
# Connection probe
# ---------------------------------------------------------------------------

def test_connection_for(
    resolved: ResolvedProviderConfig,
    timeout: Any = PROBE_TIMEOUT,
    *,
    cancel_event: Any = None,
) -> ConnectionTestResult:
    try:
        chat_completion(
            resolved,
            "Reply with exactly: OK. Do not add anything else.",
            "Reply with OK.",
            timeout=timeout,
            max_tokens=16,
            cancel_event=cancel_event,
            max_retries=1,
        )
    except ProviderCancelled:
        return ConnectionTestResult(False, "Connection test cancelled.")
    except ProviderError as exc:
        return ConnectionTestResult(False, sanitize_error(exc, resolved.api_key), exc.status_code)
    except Exception as exc:  # defensive: never leak an unexpected exception
        return ConnectionTestResult(False, sanitize_error(exc, resolved.api_key))
    return ConnectionTestResult(True, "Connection OK — the model responded.", 200)


def test_connection(
    resolved: ResolvedProviderConfig,
    timeout: Any = PROBE_TIMEOUT,
    *,
    cancel_event: Any = None,
) -> ConnectionTestResult:
    return test_connection_for(resolved, timeout, cancel_event=cancel_event)


__all__ = [
    "ProviderError", "ProviderCancelled", "ResolvedProviderConfig",
    "ConnectionTestResult", "FetchModelsResult",
    "TokenUsage", "UsageAccumulator", "extract_token_usage",
    "collect_token_usage", "record_token_usage",
    "begin_token_usage", "end_token_usage",
    "TRANSIENT_STATUSES", "FATAL_STATUSES",
    "SUMMARIZE_TIMEOUT", "PROBE_TIMEOUT", "MODELS_TIMEOUT", "PLANNER_TIMEOUT",
    "build_endpoint", "build_models_url", "resolve_provider_config",
    "headers_for", "chat_completion", "fetch_models", "fetch_models_for",
    "test_connection", "test_connection_for", "sanitize_error", "scrub_secrets_for",
]
