"""Notion exporter (v1.7.0 Stage 2, ADR 0010 §2).

Notion REST API (``https://api.notion.com/v1``, ``Notion-Version:
2022-06-28``) via the existing ``requests`` dependency — zero new Python
dependencies. The Integration Token is resolved from the DPAPI vault entry
``integration:notion`` (or an explicit transient token) and is scrubbed from
every message this module produces.

Markdown is converted to Notion blocks (headings, paragraphs with
bold/italic/code/link inline formatting, lists, quotes, dividers and fenced
code blocks). Notion's hard limits are honoured: rich-text segments are
split at 2000 characters and page children are batched at 100 blocks per
request.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

import secret_vault
from config_manager import normalize_notion_parent_id
from exporters import summary_metadata
from secret_safety import sanitize

NOTION_API_BASE = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"
NOTION_TIMEOUT = (5, 15)
NOTION_VAULT_KEY = "integration:notion"
MAX_RICH_TEXT_LEN = 2000
MAX_CHILDREN_PER_REQUEST = 100
TRANSIENT_STATUSES = {429, 500, 502, 503, 504}

_CODE_LANGUAGES = {
    "py": "python",
    "python": "python",
    "js": "javascript",
    "javascript": "javascript",
    "ts": "typescript",
    "typescript": "typescript",
    "sh": "bash",
    "shell": "bash",
    "bash": "bash",
    "yml": "yaml",
    "yaml": "yaml",
    "json": "json",
    "sql": "sql",
    "go": "go",
    "rust": "rust",
    "java": "java",
    "c": "c",
    "cpp": "cpp",
    "c++": "cpp",
    "csharp": "csharp",
    "cs": "csharp",
    "php": "php",
    "ruby": "ruby",
    "rb": "ruby",
    "html": "html",
    "xml": "xml",
    "css": "css",
    "markdown": "markdown",
    "md": "markdown",
}


class NotionError(RuntimeError):
    """Clean, token-free Notion failure with an optional HTTP status code."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class NotionConnectionResult:
    ok: bool
    message: str
    status_code: int | None = None
    parent_id: str = ""
    parent_type: str = "page"

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": bool(self.ok),
            "message": self.message,
            "status_code": self.status_code,
            "parent_id": self.parent_id,
            "parent_type": self.parent_type,
        }


@dataclass
class NotionExportResult:
    ok: bool
    page_id: str = ""
    page_url: str = ""
    message: str = ""
    status_code: int | None = None
    blocks_count: int = 0

    @property
    def url(self) -> str:
        return self.page_url

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": bool(self.ok),
            "page_id": self.page_id,
            "page_url": self.page_url,
            "url": self.page_url,
            "message": self.message,
            "status_code": self.status_code,
            "blocks_count": self.blocks_count,
        }


# ---------------------------------------------------------------------------
# IDs / token resolution
# ---------------------------------------------------------------------------

def normalize_notion_id(value: Any) -> str:
    """Canonical hyphenated Notion UUID for an id / pasted URL (see config)."""
    return normalize_notion_parent_id(value)


def normalize_parent_type(value: Any) -> str:
    kind = str(value or "").strip().lower()
    return kind if kind in ("page", "database") else "page"


def resolve_notion_token(token: Any = "", config: dict[str, Any] | None = None) -> str:
    """Explicit transient token, else the DPAPI vault entry (backend only)."""
    explicit = str(token or "").strip()
    if explicit:
        return explicit
    try:
        plaintext, _status = secret_vault.get_secret(NOTION_VAULT_KEY)
        return str(plaintext or "")
    except Exception:
        return ""


def _scrub(text: Any, token: str = "") -> str:
    secrets: list[str] = []
    if token:
        secrets.append(token)
    try:  # M1.2: tracked in-flight secrets only, never the whole vault
        secrets.extend(secret_vault.list_tracked_secrets())
    except Exception:
        pass
    return sanitize(text, "", extra_secrets=secrets)


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


# ---------------------------------------------------------------------------
# Markdown -> Notion blocks
# ---------------------------------------------------------------------------

_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n.*?^---[ \t]*\r?\n?", re.DOTALL | re.MULTILINE)
_FENCE_RE = re.compile(r"^```([^`]*)\s*$")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_BULLET_RE = re.compile(r"^\s*[-*+]\s+(.*?)\s*$")
_NUMBERED_RE = re.compile(r"^\s*\d+[.)]\s+(.*?)\s*$")
_QUOTE_RE = re.compile(r"^>\s?(.*?)\s*$")
_DIVIDER_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_IMAGE_ONLY_RE = re.compile(r"^!\[[^\]]*\]\([^)]+\)\s*$")
_HTML_TAG_RE = re.compile(r"</?[A-Za-z][^>]*>")
# Inline tokens, scanned left-to-right; code spans win over emphasis inside.
_INLINE_RE = re.compile(
    r"(?P<code>`[^`]+`)"
    r"|(?P<bold>\*\*.+?\*\*|__.+?__)"
    r"|(?P<italic>\*[^*\n]+?\*|_[^_\n]+?_)"
    r"|(?P<link>\[[^\]]+\]\([^)\s]+(?:\s+\"[^\"]*\")?\))"
)


def _chunk_text(text: str, limit: int = MAX_RICH_TEXT_LEN) -> list[str]:
    return [text[i:i + limit] for i in range(0, len(text), limit)] if text else [""]


def _rich_text(text: str, annotations: dict[str, bool] | None = None,
               link_url: str | None = None) -> list[dict[str, Any]]:
    """Build rich-text segments, each content <= 2000 chars."""
    base = {"bold": False, "italic": False, "strikethrough": False,
            "underline": False, "code": False}
    if annotations:
        base.update(annotations)
    segments: list[dict[str, Any]] = []
    for chunk in _chunk_text(text):
        if not chunk:
            continue
        text_obj: dict[str, Any] = {"content": chunk}
        if link_url:
            text_obj["link"] = {"url": link_url}
        segments.append({
            "type": "text",
            "text": text_obj,
            "annotations": dict(base),
        })
    return segments


def parse_inline_rich_text(text: str) -> list[dict[str, Any]]:
    """Parse **bold**, *italic*, `code` and [links](url) into rich text."""
    segments: list[dict[str, Any]] = []
    plain = str(text or "")
    pos = 0
    for match in _INLINE_RE.finditer(plain):
        if match.start() > pos:
            segments.extend(_rich_text(plain[pos:match.start()]))
        kind = match.lastgroup or ""
        token = match.group(0)
        if kind == "code":
            segments.extend(_rich_text(token[1:-1], {"code": True}))
        elif kind == "bold":
            segments.extend(_rich_text(token[2:-2], {"bold": True}))
        elif kind == "italic":
            segments.extend(_rich_text(token[1:-1], {"italic": True}))
        elif kind == "link":
            link_match = re.match(r"\[([^\]]+)\]\(([^)\s]+)", token)
            if link_match:
                segments.extend(_rich_text(link_match.group(1), link_url=link_match.group(2)))
            else:  # pragma: no cover - regex-guaranteed
                segments.extend(_rich_text(token))
        else:  # pragma: no cover - defensive
            segments.extend(_rich_text(token))
        pos = match.end()
    if pos < len(plain):
        segments.extend(_rich_text(plain[pos:]))
    # Graceful fallback: never return an empty rich-text array for real text.
    if not segments and plain.strip():
        segments.extend(_rich_text(plain))
    return segments


def _block(block_type: str, rich_text: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"rich_text": rich_text}
    body.update(extra)
    return {"object": "block", "type": block_type, block_type: body}


def _clean_line(line: str) -> str:
    # Drop raw HTML tags (details/summary chrome etc.) but keep their text.
    return _HTML_TAG_RE.sub("", line).strip()


def markdown_to_notion_blocks(markdown: str) -> list[dict[str, Any]]:
    """Convert Markdown to Notion blocks honouring the 2000-char limit."""
    text = _FRONTMATTER_RE.sub("", str(markdown or ""), count=1)
    lines = text.splitlines()
    blocks: list[dict[str, Any]] = []
    paragraph: list[str] = []
    quote_lines: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            joined = " ".join(part.strip() for part in paragraph).strip()
            if joined:
                blocks.append(_block("paragraph", parse_inline_rich_text(joined)))
            paragraph.clear()

    def flush_quote() -> None:
        if quote_lines:
            blocks.append(_block("quote", parse_inline_rich_text(" ".join(quote_lines))))
            quote_lines.clear()

    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        fence = _FENCE_RE.match(stripped)
        if fence:
            flush_paragraph()
            flush_quote()
            language_raw = fence.group(1).strip().split()[0].lower() if fence.group(1).strip() else ""
            language = _CODE_LANGUAGES.get(language_raw, "plain text")
            code_lines: list[str] = []
            index += 1
            while index < len(lines) and not _FENCE_RE.match(lines[index].strip()):
                code_lines.append(lines[index])
                index += 1
            index += 1  # skip closing fence (or run off EOF harmlessly)
            code_text = "\n".join(code_lines)
            for chunk in _chunk_text(code_text):
                blocks.append(_block(
                    "code", _rich_text(chunk) if chunk else _rich_text(""),
                    language=language,
                ))
            continue

        if not stripped:
            flush_paragraph()
            flush_quote()
            index += 1
            continue

        if _IMAGE_ONLY_RE.match(stripped):
            flush_paragraph()
            flush_quote()
            index += 1
            continue

        heading = _HEADING_RE.match(stripped)
        if heading:
            flush_paragraph()
            flush_quote()
            level = min(len(heading.group(1)), 3)
            blocks.append(_block(f"heading_{level}", parse_inline_rich_text(heading.group(2))))
            index += 1
            continue

        if _DIVIDER_RE.match(stripped):
            flush_paragraph()
            flush_quote()
            blocks.append({"object": "block", "type": "divider", "divider": {}})
            index += 1
            continue

        quote = _QUOTE_RE.match(stripped)
        if quote:
            flush_paragraph()
            quote_lines.append(_clean_line(quote.group(1)))
            index += 1
            continue
        flush_quote()

        bullet = _BULLET_RE.match(line)
        if bullet:
            flush_paragraph()
            blocks.append(_block(
                "bulleted_list_item", parse_inline_rich_text(_clean_line(bullet.group(1)))
            ))
            index += 1
            continue

        numbered = _NUMBERED_RE.match(line)
        if numbered:
            flush_paragraph()
            blocks.append(_block(
                "numbered_list_item", parse_inline_rich_text(_clean_line(numbered.group(1)))
            ))
            index += 1
            continue

        paragraph.append(_clean_line(line))
        index += 1

    flush_paragraph()
    flush_quote()
    return blocks


convert_markdown_to_notion_blocks = markdown_to_notion_blocks


# ---------------------------------------------------------------------------
# HTTP helpers (retry/timeout/scrub policy mirrors ai_providers.py)
# ---------------------------------------------------------------------------

def _status_of(response: Any) -> int | None:
    try:
        return int(response.status_code)
    except (TypeError, ValueError, AttributeError):
        return None


def _request(
    method: str,
    path: str,
    token: str,
    *,
    payload: dict[str, Any] | None = None,
    timeout: Any = NOTION_TIMEOUT,
    max_retries: int = 2,
    backoff_sec: float = 0.5,
) -> tuple[Any, int | None]:
    url = f"{NOTION_API_BASE}{path}"
    headers = _headers(token)
    attempt = 0
    while True:
        attempt += 1
        try:
            if method == "GET":
                response = requests.get(url, headers=headers, timeout=timeout)
            elif method == "PATCH":
                response = requests.patch(url, json=payload, headers=headers, timeout=timeout)
            else:
                response = requests.post(url, json=payload, headers=headers, timeout=timeout)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            if attempt <= max_retries:
                time.sleep(backoff_sec * attempt)
                continue
            raise NotionError(_scrub(f"Network error: {exc}", token))
        except requests.exceptions.RequestException as exc:
            raise NotionError(_scrub(f"Request failed: {exc}", token))

        status = _status_of(response)
        if status in TRANSIENT_STATUSES:
            if attempt <= max_retries:
                time.sleep(backoff_sec * attempt)
                continue
            raise NotionError(
                f"Notion returned HTTP {status} after {attempt} attempts.", status
            )
        if status is not None and status >= 400:
            detail = _scrub(getattr(response, "text", ""), token)
            # Prefer Notion's structured message when the body parses.
            try:
                parsed = response.json()
                if isinstance(parsed, dict) and parsed.get("message"):
                    detail = _scrub(str(parsed["message"]), token)
            except Exception:
                pass
            message = f"Notion returned HTTP {status}"
            raise NotionError(
                f"{message}: {detail}".rstrip(": ") if detail else message, status
            )
        return response, status


def _json_of(response: Any, token: str, status: int | None) -> Any:
    try:
        return response.json()
    except (ValueError, TypeError) as exc:
        raise NotionError(_scrub(f"Malformed Notion response: {exc}", token), status)


# ---------------------------------------------------------------------------
# Connection test
# ---------------------------------------------------------------------------

def test_notion_connection(
    parent_id: Any = "",
    parent_type: Any = "page",
    token: Any = "",
    *,
    config: dict[str, Any] | None = None,
    timeout: Any = NOTION_TIMEOUT,
) -> NotionConnectionResult:
    resolved = resolve_notion_token(token, dict(config or {}))
    secret_vault.track_secret(resolved)
    try:
        return _test_notion_connection_impl(
            parent_id, parent_type, resolved, config=config, timeout=timeout
        )
    finally:
        secret_vault.untrack_secret(resolved)


def _test_notion_connection_impl(
    parent_id: Any = "",
    parent_type: Any = "page",
    token: Any = "",
    *,
    config: dict[str, Any] | None = None,
    timeout: Any = NOTION_TIMEOUT,
) -> NotionConnectionResult:
    """Verify the token (``GET /users/me``) and parent accessibility. Never raises."""
    cfg = dict(config or {})
    resolved_parent = normalize_notion_id(parent_id or cfg.get("notion_parent_id", ""))
    resolved_type = normalize_parent_type(parent_type if parent_type else cfg.get("notion_parent_type", "page"))
    resolved_token = resolve_notion_token(token, cfg)
    base = {
        "parent_id": resolved_parent,
        "parent_type": resolved_type,
    }
    if not resolved_token:
        return NotionConnectionResult(
            False, "Notion token is missing. Add it in Settings → Exports.", None, **base
        )
    if not resolved_parent:
        return NotionConnectionResult(
            False, "Notion Parent ID is missing. Add it in Settings → Exports.", None, **base
        )
    try:
        _request("GET", "/users/me", resolved_token, timeout=timeout)
        parent_path = (
            f"/databases/{resolved_parent}" if resolved_type == "database"
            else f"/pages/{resolved_parent}"
        )
        _request("GET", parent_path, resolved_token, timeout=timeout)
    except NotionError as exc:
        return NotionConnectionResult(False, _scrub(exc, resolved_token), exc.status_code, **base)
    except Exception as exc:  # defensive: never leak an unexpected exception
        return NotionConnectionResult(False, _scrub(exc, resolved_token), None, **base)
    label = "Database" if resolved_type == "database" else "Page"
    return NotionConnectionResult(
        True, f"Connected — token valid and {label} parent is accessible.", 200, **base
    )


# ---------------------------------------------------------------------------
# Page creation / export
# ---------------------------------------------------------------------------

def _title_property(parent_type: str, parent_id: str, token: str, timeout: Any) -> str:
    """Database title property name (discovered); pages use ``title``."""
    if parent_type != "database":
        return "title"
    response, status = _request("GET", f"/databases/{parent_id}", token, timeout=timeout)
    data = _json_of(response, token, status)
    properties = data.get("properties") if isinstance(data, dict) else None
    if isinstance(properties, dict):
        for name, spec in properties.items():
            if isinstance(spec, dict) and spec.get("type") == "title":
                return str(name)
    return "Name"


def create_notion_page(
    title: str,
    blocks: list[dict[str, Any]],
    parent_id: Any = "",
    parent_type: Any = "page",
    token: Any = "",
    *,
    config: dict[str, Any] | None = None,
    timeout: Any = NOTION_TIMEOUT,
) -> NotionExportResult:
    resolved = resolve_notion_token(token, dict(config or {}))
    secret_vault.track_secret(resolved)
    try:
        return _create_notion_page_impl(
            title, blocks, parent_id, parent_type, resolved,
            config=config, timeout=timeout,
        )
    finally:
        secret_vault.untrack_secret(resolved)


def _create_notion_page_impl(
    title: str,
    blocks: list[dict[str, Any]],
    parent_id: Any = "",
    parent_type: Any = "page",
    token: Any = "",
    *,
    config: dict[str, Any] | None = None,
    timeout: Any = NOTION_TIMEOUT,
) -> NotionExportResult:
    """Create a page under the parent with batched children; never raises."""
    cfg = dict(config or {})
    resolved_parent = normalize_notion_id(parent_id or cfg.get("notion_parent_id", ""))
    resolved_type = normalize_parent_type(parent_type if parent_type else cfg.get("notion_parent_type", "page"))
    resolved_token = resolve_notion_token(token, cfg)
    title_text = (str(title or "").strip() or "Untitled")[:MAX_RICH_TEXT_LEN]
    blocks = list(blocks or [])
    if not resolved_token:
        return NotionExportResult(
            False, message="Notion token is missing. Add it in Settings → Exports.",
            blocks_count=len(blocks),
        )
    if not resolved_parent:
        return NotionExportResult(
            False, message="Notion Parent ID is missing. Add it in Settings → Exports.",
            blocks_count=len(blocks),
        )
    try:
        title_prop = _title_property(resolved_type, resolved_parent, resolved_token, timeout)
        if resolved_type == "database":
            parent_payload: dict[str, Any] = {"type": "database_id", "database_id": resolved_parent}
        else:
            parent_payload = {"type": "page_id", "page_id": resolved_parent}
        properties = {
            title_prop: [
                {"type": "text", "text": {"content": title_text}}
            ]
        }
        payload: dict[str, Any] = {"parent": parent_payload, "properties": properties}
        first_batch = blocks[:MAX_CHILDREN_PER_REQUEST]
        if first_batch:
            payload["children"] = first_batch
        response, status = _request(
            "POST", "/pages", resolved_token, payload=payload, timeout=timeout
        )
        data = _json_of(response, resolved_token, status)
        if not isinstance(data, dict) or not data.get("id"):
            raise NotionError("Malformed Notion response: expected a page id.", status)
        page_id = str(data["id"])
        page_url = str(data.get("url") or "")
        remaining = blocks[MAX_CHILDREN_PER_REQUEST:]
        for start in range(0, len(remaining), MAX_CHILDREN_PER_REQUEST):
            batch = remaining[start:start + MAX_CHILDREN_PER_REQUEST]
            _request(
                "PATCH",
                f"/blocks/{page_id}/children",
                resolved_token,
                payload={"children": batch},
                timeout=timeout,
            )
        return NotionExportResult(
            True, page_id, page_url,
            f"Notion page created with {len(blocks)} block(s).",
            status, len(blocks),
        )
    except NotionError as exc:
        return NotionExportResult(
            False, message=_scrub(exc, resolved_token),
            status_code=exc.status_code, blocks_count=len(blocks),
        )
    except Exception as exc:
        return NotionExportResult(
            False, message=_scrub(exc, resolved_token), blocks_count=len(blocks)
        )


def export_summary_to_notion(
    summary_path: Path | str,
    parent_id: Any = "",
    parent_type: Any = "page",
    token: Any = "",
    *,
    config: dict[str, Any] | None = None,
    timeout: Any = NOTION_TIMEOUT,
) -> NotionExportResult:
    """Export one summary ``.md`` file as a new Notion page; never raises."""
    source = Path(summary_path)
    if not source.is_file():
        return NotionExportResult(False, message=f"Markdown not found: {source}")
    try:
        text = source.read_text(encoding="utf-8")
    except Exception as exc:
        return NotionExportResult(False, message=_scrub(f"Could not read summary: {exc}", str(token or "")))
    metadata = summary_metadata(text, source)
    title = str(metadata.get("title") or source.stem).strip()
    blocks = markdown_to_notion_blocks(text)
    return create_notion_page(
        title, blocks, parent_id, parent_type, token,
        config=config, timeout=timeout,
    )


export_to_notion = export_summary_to_notion

__all__ = [
    "NOTION_API_BASE",
    "NOTION_TIMEOUT",
    "NOTION_VAULT_KEY",
    "NOTION_VERSION",
    "NotionConnectionResult",
    "NotionError",
    "NotionExportResult",
    "convert_markdown_to_notion_blocks",
    "create_notion_page",
    "export_summary_to_notion",
    "export_to_notion",
    "markdown_to_notion_blocks",
    "normalize_notion_id",
    "normalize_parent_type",
    "parse_inline_rich_text",
    "resolve_notion_token",
    "test_notion_connection",
]
