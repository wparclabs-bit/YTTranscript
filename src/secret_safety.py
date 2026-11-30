"""Central secret scrubbing for every user-facing string and log line.

Pattern scrubbing is always active; explicit API keys are additionally removed
in plain, URL-quoted and form-encoded forms. No other module needs to know how
a provider spells a credential.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote, quote_plus

REDACTED = "[REDACTED]"

# Common provider key shapes: sk-..., sk-proj-..., sk-ant-..., AIza..., gsk_..., xai-...
TOKEN_RE = re.compile(
    r"(?:sk-(?:proj-|ant-)?|AIza|gsk_|xai-)[A-Za-z0-9_\-]{6,}"
)
AUTH_PARAM_RE = re.compile(
    r"(?i)\b(authorization\s*:\s*bearer\s+|api[_-]?key\s*=\s*|x-api-key\s*:\s*)([^\s,;\"']+)"
)


def sanitize(text: Any, api_key: str = "") -> str:
    """Return ``text`` with every credential spelling replaced by ``[REDACTED]``."""
    safe = str(text if text is not None else "")
    key = str(api_key or "").strip()

    def mask(match: re.Match[str]) -> str:
        # Keep the label ("Authorization: Bearer " etc.), drop the value.
        return match.group(1) + REDACTED

    safe = AUTH_PARAM_RE.sub(mask, safe)
    safe = TOKEN_RE.sub(REDACTED, safe)

    if key:
        for spelling in (key, quote(key, safe=""), quote_plus(key)):
            if spelling:
                safe = safe.replace(spelling, REDACTED)
    return safe
