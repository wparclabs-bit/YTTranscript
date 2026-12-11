"""Obsidian vault exporter (v1.7.0 Stage 2, ADR 0010 §2).

Writes one Obsidian-ready Markdown file per summary into the user-picked
vault folder: clean YAML frontmatter, local image/thumbnail assets copied
into ``<subfolder>/assets/`` with relative links rewritten, and atomic
writes throughout. Local-only — no network, no new dependencies.
"""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config_manager import atomic_write_text
from exporters import sanitize_component, summary_metadata, yaml_quote

IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n.*?^---[ \t]*\r?\n?", re.DOTALL | re.MULTILINE)
VIDEO_ID_PATTERNS = (
    re.compile(r"[?&]v=([A-Za-z0-9_-]{11})"),
    re.compile(r"(?:youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})"),
)
FRONTMATTER_FIELD_RE = re.compile(r"(?m)^(title|video_id|channel|url|source_url):\s*(.*?)\s*$")
DEFAULT_SUBFOLDER = "YTTranscript"


@dataclass
class ObsidianExportResult:
    ok: bool
    path: str | None = None
    message: str = ""
    assets: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": bool(self.ok),
            "path": self.path,
            "message": self.message,
            "assets": list(self.assets),
        }


def _safe_subfolder(subfolder: Any) -> Path | None:
    """Resolve a vault-relative subfolder, rejecting traversal/absolute paths."""
    raw = str(subfolder if subfolder is not None else DEFAULT_SUBFOLDER).strip()
    if not raw:
        raw = DEFAULT_SUBFOLDER
    raw = raw.replace("\\", "/")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        return None
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return None
    return Path(*parts)


def _frontmatter_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    match = FRONTMATTER_RE.match(text)
    block = match.group(0) if match else ""
    for key, value in FRONTMATTER_FIELD_RE.findall(block):
        cleaned = value.strip().strip('"').strip("'")
        if cleaned:
            fields[key] = cleaned
    return fields


def _video_id_from(url: str, frontmatter: dict[str, str]) -> str:
    if frontmatter.get("video_id"):
        return frontmatter["video_id"]
    for pattern in VIDEO_ID_PATTERNS:
        found = pattern.search(url or "")
        if found:
            return found.group(1)
    return ""


def _strip_frontmatter(text: str) -> str:
    stripped = FRONTMATTER_RE.sub("", text, count=1)
    return stripped.lstrip("\r\n") if stripped != text else text


def _atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_name(destination.name + ".tmp")
    shutil.copyfile(source, tmp)
    os.replace(tmp, destination)


def build_obsidian_markdown(
    text: str,
    md_path: Path | str,
    *,
    metadata: dict[str, Any] | None = None,
    exported_at: str | None = None,
) -> tuple[str, dict[str, str]]:
    """Return ``(markdown_with_frontmatter, resolved_metadata)`` for a summary."""
    body = _strip_frontmatter(str(text or ""))
    parsed = summary_metadata(body, Path(md_path))
    front = _frontmatter_fields(str(text or ""))
    merged_meta = dict(metadata or {})
    # Summary header fields win over any stale frontmatter already in the
    # source file; frontmatter only fills gaps (e.g. transcript files).
    title = str(
        merged_meta.get("title") or parsed.get("title") or front.get("title") or Path(md_path).stem
    ).strip() or Path(md_path).stem
    channel = str(merged_meta.get("channel") or parsed.get("channel") or front.get("channel") or "").strip()
    source_url = str(
        merged_meta.get("source_url")
        or merged_meta.get("url")
        or parsed.get("url")
        or front.get("source_url")
        or front.get("url")
        or ""
    ).strip()
    preset = str(merged_meta.get("preset") or parsed.get("preset") or "").strip()
    resolved_front = dict(front)
    if source_url == (front.get("source_url") or front.get("url") or ""):
        resolved_front = front
    else:
        # A different (header) URL wins, so its video id must win too.
        resolved_front.pop("video_id", None)
    video_id = str(merged_meta.get("video_id") or "").strip() or _video_id_from(source_url, resolved_front)
    exported = exported_at or datetime.now(timezone.utc).isoformat()
    resolved = {
        "title": title,
        "channel": channel,
        "video_id": video_id,
        "source_url": source_url,
        "preset": preset,
        "exported_at": exported,
    }
    lines = [
        "---",
        f"title: {yaml_quote(title)}",
        f"channel: {yaml_quote(channel)}",
        f"video_id: {yaml_quote(video_id)}",
        f"source_url: {yaml_quote(source_url)}",
        f"preset: {yaml_quote(preset)}",
        f"exported_at: {yaml_quote(exported)}",
        "tags: [youtube, transcript-summary]",
        "---",
        "",
    ]
    return "\n".join(lines) + body.rstrip() + "\n", resolved


def export_summary_to_obsidian(
    summary_path: Path | str,
    vault_dir: Path | str | None = None,
    *,
    subfolder: str | None = None,
    config: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    exported_at: str | None = None,
) -> ObsidianExportResult:
    """Export one summary ``.md`` into the Obsidian vault; never raises."""
    try:
        source = Path(summary_path)
        cfg = dict(config or {})
        vault_raw = vault_dir if vault_dir is not None else cfg.get("obsidian_vault_dir", "")
        vault = Path(str(vault_raw or "").strip()).expanduser() if str(vault_raw or "").strip() else None
        if vault is None:
            return ObsidianExportResult(
                False, None, "Obsidian vault folder is not configured. Pick one in Settings → Exports."
            )
        if not vault.is_dir():
            return ObsidianExportResult(
                False, None, f"Obsidian vault folder does not exist: {vault}"
            )
        sub = _safe_subfolder(subfolder if subfolder is not None else cfg.get("obsidian_subfolder"))
        if sub is None:
            return ObsidianExportResult(
                False, None, "Obsidian subfolder must be a relative folder inside the vault."
            )
        if not source.is_file():
            return ObsidianExportResult(False, None, f"Markdown not found: {source}")

        text = source.read_text(encoding="utf-8")
        markdown, _resolved = build_obsidian_markdown(
            text, source, metadata=metadata, exported_at=exported_at
        )

        target_dir = vault / sub
        target_dir.mkdir(parents=True, exist_ok=True)
        assets_dir = target_dir / "assets"
        copied: list[str] = []

        def rewrite(match: re.Match[str]) -> str:
            alt, target = match.group(1), match.group(2).strip()
            # Leave remote / embedded targets untouched.
            if re.match(r"^(https?://|data:)", target, re.IGNORECASE):
                return match.group(0)
            # Strip an optional markdown title suffix: (path "title")
            path_part = target.split()[0] if " " in target else target
            candidate = (source.parent / path_part).resolve()
            # Assets live beside the summary or one level up in the Output
            # layout (e.g. ../assets/<id>.jpg). Anything further afield is
            # left as-is rather than copied into the vault.
            allowed_root = source.resolve().parent.parent
            try:
                candidate.relative_to(allowed_root)
            except ValueError:
                return match.group(0)
            if not candidate.is_file():
                return match.group(0)
            destination = assets_dir / candidate.name
            _atomic_copy(candidate, destination)
            copied.append(str(destination.resolve()))
            return f"![{alt}](assets/{candidate.name})"

        markdown = IMAGE_RE.sub(rewrite, markdown)
        filename = sanitize_component(source.stem, fallback="Untitled", max_len=120) + ".md"
        target = target_dir / filename
        atomic_write_text(target, markdown)
        return ObsidianExportResult(
            True,
            str(target.resolve()),
            "Obsidian export complete.",
            copied,
        )
    except Exception as exc:  # structured result, never raise to the bridge caller
        return ObsidianExportResult(False, None, f"Obsidian export failed: {exc}")


# Friendly alias.
export_to_obsidian = export_summary_to_obsidian

__all__ = [
    "ObsidianExportResult",
    "build_obsidian_markdown",
    "export_summary_to_obsidian",
    "export_to_obsidian",
]
