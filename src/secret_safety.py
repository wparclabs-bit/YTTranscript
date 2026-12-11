"""Central secret scrubbing for every user-facing string and log line.

Pattern scrubbing is always active; explicit API keys (the configured key,
every vault entry and any transient key currently in flight) are additionally
removed in plain, URL-quoted and form-encoded forms. No other module needs to
know how a provider spells a credential.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote, quote_plus

REDACTED = "[REDACTED]"

# Common provider key shapes: sk-..., sk-proj-..., sk-or-... (OpenRouter),
# sk-ant-... (Anthropic), AIza... (Gemini), gsk_... (Groq), xai-... (xAI),
# nvapi-... (NVIDIA), ntn_... / secret_... (Notion integration tokens).
TOKEN_RE = re.compile(
    r"(?:sk-(?:proj-|ant-|or-)?|AIza|gsk_|xai-|nvapi-|ntn_|secret_)[A-Za-z0-9_\-]{6,}"
)
AUTH_PARAM_RE = re.compile(
    r"(?i)\b(authorization\s*:\s*bearer\s+|api[_-]?key\s*=\s*|x-api-key\s*:\s*|x-goog-api-key\s*:\s*)([^\s,;\"']+)"
)


def collect_secrets(api_key: Any = "", extra_secrets: Iterable[str] | None = None) -> list[str]:
    """Normalize an explicit key plus a collection of active/transient secrets."""
    secrets: list[str] = []

    def add(value: Any) -> None:
        if isinstance(value, (list, tuple, set, frozenset)):
            for item in value:
                add(item)
            return
        text = str(value or "").strip()
        if text and text not in secrets:
            secrets.append(text)

    add(api_key)
    if extra_secrets is not None:
        add(list(extra_secrets))
    # Longest first so a full key is removed before any shorter overlap.
    return sorted(secrets, key=len, reverse=True)


def sanitize(text: Any, api_key: Any = "", extra_secrets: Iterable[str] | None = None) -> str:
    """Return ``text`` with every credential spelling replaced by ``[REDACTED]``."""
    safe = str(text if text is not None else "")

    def mask(match: re.Match[str]) -> str:
        # Keep the label ("Authorization: Bearer " etc.), drop the value.
        return match.group(1) + REDACTED

    safe = AUTH_PARAM_RE.sub(mask, safe)
    safe = TOKEN_RE.sub(REDACTED, safe)

    for key in collect_secrets(api_key, extra_secrets):
        for spelling in (key, quote(key, safe=""), quote_plus(key)):
            if spelling:
                safe = safe.replace(spelling, REDACTED)
    return safe
