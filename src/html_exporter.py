"""Standalone editorial HTML export.

One summary ``.md`` becomes one self-contained ``.html``: inline CSS and a
minimal inline vanilla script, inline vector ``<svg>`` diagrams rendered through
the exact same seam as the Studio and the PDF
(:func:`diagram_dispatcher.render_mermaid_editorial_svg`), a collapsible table of
contents, copy buttons and a light/dark theme toggle.

The output never references the network: no CDN, no fonts, no images - the only
``http(s)`` string allowed is the video's own source URL, rendered as a link.
Pure Python only: no Node, no browser, no Deno. The source Markdown is never
modified and every write is atomic.
"""

from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import markdown

import diagram_dispatcher
import flowchart_render
import flowchart_spec
from config_manager import atomic_write_text, resolve_output_dir
from exporters import (
    _ensure_within_root,
    build_summary_path,
    strip_leading_frontmatter,
    summary_metadata,
)

#: Everything between a ``` fence opener and its closer.
FENCE_RE = re.compile(r"```(?P<lang>[A-Za-z0-9_-]+)[ \t]*\r?\n(?P<body>.*?)```", re.DOTALL)
FLOWCHART_PREVIEW_RE = re.compile(
    r"<!--\s*yt-flowchart-preview:start\s*-->.*?<!--\s*yt-flowchart-preview:end\s*-->",
    re.DOTALL | re.IGNORECASE,
)
DETAILS_LINE_RE = re.compile(r"(?m)^(?:<details>.*|</details>.*|<summary>.*)\s*$")
SLOT_RE = re.compile(r"<p>\s*@@YT-DIAGRAM-(\d+)@@\s*</p>|@@YT-DIAGRAM-(\d+)@@")
CODE_BLOCK_RE = re.compile(r"(<pre>.*?</pre>)", re.DOTALL)
#: Any `<` that starts a tag-like run is escaped outside code fences.
RAW_TAG_RE = re.compile(r"<(?=[A-Za-z/!?])")
IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
IMG_ALT_RE = re.compile(r'alt="([^"]*)"', re.IGNORECASE)
DANGEROUS_HREF_RE = re.compile(
    r'(href=")\s*(?:javascript|vbscript|data):[^"]*(")', re.IGNORECASE
)
HTTP_URL_RE = re.compile(r"^https?://", re.IGNORECASE)
PRESET_TAG_RE = re.compile(r"\[([^\[\]]+)\]\s*$")

MARKDOWN_EXTENSIONS = ["fenced_code", "tables", "sane_lists", "attr_list", "toc"]
MARKDOWN_EXTENSION_CONFIG = {"toc": {"toc_depth": "2-3", "anchorlink": False}}


@dataclass
class HtmlExportResult:
    """Outcome of one HTML export attempt (mirrors ``PdfExportResult``)."""

    ok: bool
    path: Path | None
    message: str


# ---------------------------------------------------------------------------
# Theme + small helpers
# ---------------------------------------------------------------------------


def _theme_name(theme: Any) -> str:
    return "dark" if str(theme or "").strip().lower() == "dark" else "light"


def _esc(value: Any) -> str:
    return html_lib.escape(str(value or ""), quote=True)


def _warn(
    message: str, log_cb: Callable[[str], None] | None
) -> HtmlExportResult:
    text = message if message.startswith("[WARN]") else "[WARN] " + message
    if log_cb:
        log_cb(text)
    return HtmlExportResult(False, None, text)


def _preset_tag(preset: Any) -> str:
    match = PRESET_TAG_RE.search(str(preset or "").strip())
    return match.group(1).strip() if match else "Summary"


# ---------------------------------------------------------------------------
# Diagram blocks (the shared render seam)
# ---------------------------------------------------------------------------


def _inline_svg(svg: str) -> str:
    """Drop the SVG namespace so the inline document stays URL-free."""
    return svg.replace(' xmlns="http://www.w3.org/2000/svg"', "", 1)


def _figure(skill: str, light_svg: str, dark_svg: str) -> str:
    return (
        f'<figure class="diagram" data-skill="{_esc(skill)}">'
        f'<div class="diagram-light">{light_svg}</div>'
        f'<div class="diagram-dark">{dark_svg}</div>'
        "</figure>"
    )


def _fallback_figure(source: str) -> str:
    return (
        '<figure class="diagram diagram-fallback">'
        "<figcaption>Diagram source</figcaption>"
        '<div class="code-block">'
        '<button type="button" class="copy-btn" data-copy '
        'aria-label="Copy diagram source">Copy</button>'
        f'<pre class="mermaid-source"><code>{_esc(source)}</code></pre>'
        "</div></figure>"
    )


def _diagram_figure(source: str) -> str:
    """Render one Mermaid fence for both themes, or fall back to source."""
    light = diagram_dispatcher.render_mermaid_editorial_svg(source, "light")
    dark = diagram_dispatcher.render_mermaid_editorial_svg(source, "dark")
    if not light and not dark:
        return _fallback_figure(source)
    payload = light or dark
    light_svg = (light or dark)["svg"]
    dark_svg = (dark or light)["svg"]
    return _figure(str(payload.get("skill") or "flowchart"), _inline_svg(light_svg), _inline_svg(dark_svg))


def _flowchart_json_figure(body: str) -> str:
    """Render a ``yt-flowchart-json`` fence as editorial vector diagrams."""
    try:
        diagrams, _warnings = flowchart_spec.parse_flowcharts(body)
    except flowchart_spec.FlowchartSpecError:
        diagrams = None
    if not diagrams:
        return _fallback_figure(body.strip())
    figures: list[str] = []
    for index, diagram in enumerate(diagrams):
        light = flowchart_render.render_svg(diagram, "light", index=index)
        dark = flowchart_render.render_svg(diagram, "dark", index=index)
        figures.append(_figure("flowchart", _inline_svg(light), _inline_svg(dark)))
    return "".join(figures)


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------


def _strip_summary_header(text: str) -> str:
    """Remove the leading summary header block (shown in the HTML header instead)."""
    lines = text.splitlines()
    index = 0
    saw_header = False
    removed_rule = False
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped:
            index += 1
            continue
        if (
            stripped.startswith("# Summary:")
            or stripped.startswith("- **")
            or stripped.startswith("![Thumbnail]")
        ):
            saw_header = True
            index += 1
            continue
        if stripped == "---" and saw_header and not removed_rule:
            removed_rule = True
            index += 1
            continue
        break
    return "\n".join(lines[index:])


def _escape_raw_html(text: str) -> str:
    """Escape every raw HTML tag outside code fences.

    Summaries are LLM output and the exported reader is opened in the user's
    browser, so model-authored markup must never become live DOM. Fenced code
    is left alone: Markdown escapes its contents anyway.
    """
    result: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            result.append(line)
            continue
        if not in_fence:
            line = RAW_TAG_RE.sub("&lt;", line)
        result.append(line)
    return "\n".join(result)


def _sanitise_rendered_body(body: str) -> str:
    """Drop remote images and dangerous link schemes from rendered Markdown.

    Images are the zero-click exfiltration channel of an LLM summary, and the
    reader is supposed to be self-contained, so every ``<img>`` becomes its alt
    text. ``javascript:``/``vbscript:``/``data:`` link targets are defused.
    """

    def drop_image(match: re.Match[str]) -> str:
        alt = IMG_ALT_RE.search(match.group(0))
        label = alt.group(1).strip() if alt else ""
        return f'<span class="image-note">[image: {label}]</span>' if label else ""

    body = IMG_TAG_RE.sub(drop_image, body)
    return DANGEROUS_HREF_RE.sub(r"\1#\2", body)


def _toc_items(tokens: list[dict[str, Any]]) -> list[tuple[int, str, str]]:
    items: list[tuple[int, str, str]] = []
    for token in tokens or []:
        if token.get("level") in (2, 3) and token.get("id"):
            items.append((int(token["level"]), str(token["id"]), str(token.get("name") or "")))
        items.extend(_toc_items(token.get("children") or []))
    return items


def _toc_html(items: list[tuple[int, str, str]]) -> str:
    if not items:
        return ""
    entries = "".join(
        f'<li class="toc-h{level}"><a href="#{_esc(anchor)}">{_esc(name)}</a></li>'
        for level, anchor, name in items
    )
    return (
        '<nav class="toc" aria-label="Table of contents">'
        '<button type="button" class="toc-toggle" aria-expanded="true" '
        'aria-controls="toc-list">Contents</button>'
        f'<ul id="toc-list">{entries}</ul>'
        "</nav>"
    )


def _decorate_code_blocks(body: str) -> str:
    return CODE_BLOCK_RE.sub(
        lambda match: (
            '<div class="code-block">'
            '<button type="button" class="copy-btn" data-copy '
            'aria-label="Copy code">Copy</button>'
            + match.group(1)
            + "</div>"
        ),
        body,
    )


def _render_body(text: str, theme: str) -> tuple[str, list[tuple[int, str, str]]]:
    blocks: list[str] = []

    def replace(match: re.Match[str]) -> str:
        language = match.group("lang").lower()
        body = match.group("body")
        if language == "mermaid":
            block = _diagram_figure(body.strip())
        elif language == flowchart_spec.FLOWCHART_FENCE_TAG:
            block = _flowchart_json_figure(body)
        else:
            return match.group(0)
        blocks.append(block)
        return f"\n\n@@YT-DIAGRAM-{len(blocks) - 1}@@\n\n"

    text = FENCE_RE.sub(replace, text)
    converter = markdown.Markdown(
        extensions=MARKDOWN_EXTENSIONS,
        extension_configs=MARKDOWN_EXTENSION_CONFIG,
        output_format="html5",
    )
    body = converter.convert(text)
    toc = _toc_items(getattr(converter, "toc_tokens", []))
    body = _sanitise_rendered_body(body)
    body = SLOT_RE.sub(
        lambda match: blocks[int(match.group(1) or match.group(2))], body
    )
    return _decorate_code_blocks(body), toc


# ---------------------------------------------------------------------------
# The HTML document
# ---------------------------------------------------------------------------


CSS = """
:root {
  color-scheme: light;
  --paper: #f5f5f5;
  --surface: #ffffff;
  --ink: #2d3142;
  --muted: #5b6070;
  --accent: #bf4520;
  --focal-fill: #fbf3f0;
  --tint: #efece6;
  --band: #e7e2d9;
  --rule: #ddd8d0;
  --code-bg: #f2efe9;
  --shadow: 0 1px 2px rgba(45, 49, 66, .06), 0 10px 30px rgba(45, 49, 66, .06);
  --serif: Georgia, 'Times New Roman', 'Songti SC', serif;
  --sans: 'Segoe UI', system-ui, -apple-system, 'Helvetica Neue', Arial, 'Microsoft YaHei', sans-serif;
  --mono: 'Cascadia Mono', Consolas, 'Courier New', monospace;
}
[data-theme="dark"] {
  color-scheme: dark;
  --paper: #1b1917;
  --surface: #22201e;
  --ink: #f3efea;
  --muted: #aba398;
  --accent: #d97757;
  --focal-fill: #2f2420;
  --tint: #282522;
  --band: #332e29;
  --rule: #3a3631;
  --code-bg: #26231f;
  --shadow: 0 1px 2px rgba(0, 0, 0, .4), 0 10px 30px rgba(0, 0, 0, .3);
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; background: var(--paper); }
body {
  margin: 0; background: var(--paper); color: var(--ink);
  font-family: var(--sans); font-size: 16px; line-height: 1.65;
  -webkit-font-smoothing: antialiased;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.doc-header {
  max-width: 1180px; margin: 0 auto; padding: 56px 32px 28px;
  border-bottom: 1px solid var(--rule);
}
.eyebrow {
  margin: 0 0 10px; font-family: var(--mono); font-size: 11px;
  letter-spacing: .18em; text-transform: uppercase; color: var(--muted);
}
.doc-header h1 {
  margin: 0 0 14px; font-family: var(--serif); font-weight: 600;
  font-size: clamp(28px, 4vw, 44px); line-height: 1.15; letter-spacing: -.01em;
}
.meta-line { margin: 0; display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  display: inline-block; padding: 3px 10px; border: 1px solid var(--rule);
  border-radius: 999px; font-family: var(--mono); font-size: 11px;
  letter-spacing: .04em; color: var(--muted); background: var(--surface);
}
.chip.accent { color: var(--accent); border-color: var(--accent); }
.source { margin: 12px 0 0; font-size: 13px; color: var(--muted); word-break: break-all; }
.theme-toggle {
  position: fixed; top: 18px; right: 18px; z-index: 10; cursor: pointer;
  padding: 8px 14px; border-radius: 999px; border: 1px solid var(--rule);
  background: var(--surface); color: var(--ink); font-family: var(--mono);
  font-size: 11px; letter-spacing: .06em; text-transform: uppercase;
  box-shadow: var(--shadow);
}
.theme-toggle:hover { border-color: var(--accent); color: var(--accent); }
.layout {
  max-width: 1180px; margin: 0 auto; padding: 32px;
  display: grid; grid-template-columns: 230px minmax(0, 1fr); gap: 48px;
  align-items: start;
}
.toc { position: sticky; top: 28px; max-height: calc(100vh - 56px); overflow: auto; }
.toc-toggle {
  width: 100%; text-align: left; cursor: pointer; background: none; border: 0;
  padding: 0 0 10px; border-bottom: 1px solid var(--rule);
  font-family: var(--mono); font-size: 11px; letter-spacing: .16em;
  text-transform: uppercase; color: var(--muted);
}
.toc ul { list-style: none; margin: 12px 0 0; padding: 0; }
.toc li { margin: 0 0 7px; font-size: 13.5px; line-height: 1.4; }
.toc li a { color: var(--muted); }
.toc li a:hover { color: var(--accent); }
.toc-h3 { padding-left: 14px; font-size: 12.5px; }
.content { min-width: 0; }
.content > :first-child { margin-top: 0; }
.content h2 {
  margin: 52px 0 14px; padding-bottom: 8px; border-bottom: 1px solid var(--rule);
  font-family: var(--serif); font-weight: 600; font-size: 27px; line-height: 1.25;
  scroll-margin-top: 24px;
}
.content h3 {
  margin: 34px 0 10px; font-family: var(--serif); font-weight: 600;
  font-size: 20px; scroll-margin-top: 24px;
}
.content h4 { margin: 26px 0 8px; font-size: 16px; }
.content p { margin: 0 0 14px; }
.content ul, .content ol { margin: 0 0 16px; padding-left: 24px; }
.content li { margin: 0 0 6px; }
.content blockquote {
  margin: 18px 0; padding: 12px 18px; border-left: 3px solid var(--accent);
  background: var(--focal-fill); color: var(--ink); border-radius: 0 8px 8px 0;
}
.content blockquote p:last-child { margin-bottom: 0; }
.content hr { border: 0; border-top: 1px solid var(--rule); margin: 36px 0; }
.content table {
  width: 100%; border-collapse: collapse; margin: 18px 0; font-size: 14.5px;
}
.content th, .content td {
  border: 1px solid var(--rule); padding: 8px 10px; text-align: left;
  vertical-align: top; overflow-wrap: anywhere;
}
.content th { background: var(--tint); font-family: var(--mono); font-size: 12px; letter-spacing: .04em; text-transform: uppercase; }
.content code {
  font-family: var(--mono); font-size: .88em; background: var(--tint);
  padding: 1px 5px; border-radius: 4px;
}
.content pre {
  margin: 0; padding: 16px 18px; overflow-x: auto; background: var(--code-bg);
  border: 1px solid var(--rule); border-radius: 8px;
  font-family: var(--mono); font-size: 13px; line-height: 1.55;
}
.content pre code { background: none; padding: 0; font-size: inherit; }
.code-block { position: relative; margin: 18px 0; }
.copy-btn {
  position: absolute; top: 8px; right: 8px; z-index: 2; cursor: pointer;
  padding: 3px 9px; border-radius: 6px; border: 1px solid var(--rule);
  background: var(--surface); color: var(--muted);
  font-family: var(--mono); font-size: 10.5px; letter-spacing: .05em;
  text-transform: uppercase; opacity: .75;
}
.copy-btn:hover { opacity: 1; color: var(--accent); border-color: var(--accent); }
.diagram {
  margin: 26px 0; padding: 18px; border: 1px solid var(--rule);
  border-radius: 10px; background: var(--surface); box-shadow: var(--shadow);
  break-inside: avoid;
}
.diagram svg { display: block; width: 100%; height: auto; max-width: 840px; margin: 0 auto; }
.diagram figcaption {
  margin: 0 0 8px; font-family: var(--mono); font-size: 10.5px;
  letter-spacing: .12em; text-transform: uppercase; color: var(--muted);
}
.diagram .code-block { margin: 0; }
.diagram-dark { display: none; }
[data-theme="dark"] .diagram-light { display: none; }
[data-theme="dark"] .diagram-dark { display: block; }
.mermaid-source { white-space: pre-wrap; }
.image-note { color: var(--muted); font-family: var(--mono); font-size: 12px; }
@media (max-width: 900px) {
  .layout { grid-template-columns: 1fr; gap: 24px; padding: 24px 18px 48px; }
  .toc { position: static; max-height: none; }
  .doc-header { padding: 44px 18px 20px; }
  .theme-toggle { top: 10px; right: 10px; }
}
@media print {
  :root, [data-theme="dark"] {
    color-scheme: light;
    --paper: #f5f5f5; --surface: #ffffff; --ink: #2d3142; --muted: #5b6070;
    --accent: #bf4520; --focal-fill: #fbf3f0; --tint: #efece6;
    --band: #e7e2d9; --rule: #ddd8d0; --code-bg: #f2efe9; --shadow: none;
  }
  body { font-size: 12px; }
  .theme-toggle, .toc, .copy-btn { display: none !important; }
  .layout { display: block; padding: 0; max-width: none; }
  .doc-header { padding: 0 0 18px; }
  .diagram-dark { display: none !important; }
  .diagram-light { display: block !important; }
  .diagram, .code-block, h2, h3, blockquote, table { break-inside: avoid; }
  a { color: inherit; text-decoration: none; }
}
""".strip()


SCRIPT = """
(function () {
  var root = document.documentElement;
  var key = "yt-summary-theme";
  var stored = null;
  try { stored = localStorage.getItem(key); } catch (error) { stored = null; }
  if (stored === "light" || stored === "dark") {
    root.setAttribute("data-theme", stored);
  } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    root.setAttribute("data-theme", "dark");
  }
  var toggle = document.getElementById("theme-toggle");
  function sync() {
    if (!toggle) return;
    var dark = root.getAttribute("data-theme") === "dark";
    toggle.textContent = dark ? "Light mode" : "Dark mode";
    toggle.setAttribute("aria-pressed", dark ? "true" : "false");
  }
  if (toggle) {
    toggle.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem(key, next); } catch (error) {}
      sync();
    });
  }
  var tocToggle = document.querySelector(".toc-toggle");
  if (tocToggle) {
    tocToggle.addEventListener("click", function () {
      var expanded = tocToggle.getAttribute("aria-expanded") === "true";
      tocToggle.setAttribute("aria-expanded", expanded ? "false" : "true");
      var list = document.getElementById("toc-list");
      if (list) { list.hidden = expanded; }
    });
  }
  Array.prototype.forEach.call(document.querySelectorAll("[data-copy]"), function (button) {
    button.addEventListener("click", function () {
      var block = button.parentElement;
      var code = block ? block.querySelector("pre") : null;
      if (!code) return;
      var text = code.innerText;
      function done() {
        button.textContent = "Copied";
        window.setTimeout(function () { button.textContent = "Copy"; }, 1400);
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () {});
      }
    });
  });
  sync();
})();
""".strip()


def _header_html(meta: dict[str, str]) -> str:
    title = meta.get("title") or "Summary"
    chips: list[str] = []
    if meta.get("channel"):
        chips.append(f'<span class="chip">{_esc(meta["channel"])}</span>')
    if meta.get("date"):
        chips.append(f'<span class="chip">{_esc(meta["date"])}</span>')
    if meta.get("preset"):
        chips.append(f'<span class="chip accent">{_esc(meta["preset"])}</span>')
    chips.append(
        f'<span class="chip">Exported {_esc(datetime.now().strftime("%Y-%m-%d %H:%M"))}</span>'
    )
    source = ""
    url = str(meta.get("url") or "").strip()
    if HTTP_URL_RE.match(url):
        safe_url = _esc(url)
        source = (
            f'<p class="source"><a href="{safe_url}" rel="noreferrer noopener">'
            f"{safe_url}</a></p>"
        )
    return (
        '<header class="doc-header">'
        '<button type="button" id="theme-toggle" class="theme-toggle" '
        'aria-pressed="false">Dark mode</button>'
        '<p class="eyebrow">YT Studio &middot; Summary</p>'
        f"<h1>{_esc(title)}</h1>"
        f'<p class="meta-line">{"".join(chips)}</p>'
        f"{source}</header>"
    )


def render_markdown_html(md_text: str, md_path: Path | str, theme: str = "light") -> str:
    """Render one summary Markdown document to a self-contained HTML string."""
    theme_name = _theme_name(theme)
    source = Path(md_path)
    # A leading YAML block is metadata (usage, sources), never rendered prose.
    md_text = strip_leading_frontmatter(md_text)
    meta = summary_metadata(md_text, source)
    body_text = _strip_summary_header(md_text)
    if flowchart_spec.is_flowchart_payload(md_text):
        body_text = FLOWCHART_PREVIEW_RE.sub("", body_text)
        body_text = DETAILS_LINE_RE.sub("", body_text)
    body_text = _escape_raw_html(body_text)
    body, toc = _render_body(body_text, theme_name)
    title = meta.get("title") or "Summary"
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="en" data-theme="{theme_name}">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{_esc(title)}</title>\n"
        f"<style>\n{CSS}\n</style>\n"
        "</head>\n<body>\n"
        f"{_header_html(meta)}\n"
        '<div class="layout">\n'
        f"{_toc_html(toc)}\n"
        f'<main class="content">\n{body}\n</main>\n'
        "</div>\n"
        f"<script>\n{SCRIPT}\n</script>\n"
        "</body>\n</html>\n"
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def export_markdown_to_html(
    md_path: Path | str,
    theme: str = "light",
    destination: Path | str | None = None,
    *,
    output_root: Path | str | None = None,
    log_cb: Callable[[str], None] | None = None,
) -> HtmlExportResult:
    """Write one self-contained ``.html`` beside a summary, never touching the ``.md``.

    ``destination`` wins when given (and must resolve inside ``output_root``);
    otherwise the canonical ``Output/<Channel>/Summary/<stem>.html`` path is
    rebuilt through ``exporters._fitted_path()``. Writes are atomic.
    """
    source = Path(md_path)
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return _warn(f"HTML export skipped, summary Markdown is intact: {exc}", log_cb)

    try:
        root = (
            Path(output_root).resolve()
            if output_root
            else resolve_output_dir({}).resolve()
        )
        meta = summary_metadata(text, source)
        target = (
            Path(destination)
            if destination is not None
            else build_summary_path(
                root,
                meta["channel"],
                meta["date"],
                meta["title"],
                _preset_tag(meta["preset"]),
                extension=".html",
            )
        )
        target = _ensure_within_root(target, root)
        html = render_markdown_html(text, source, theme)
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(target, html)
        return HtmlExportResult(True, target, "HTML exported successfully.")
    except Exception as exc:
        return _warn(f"HTML export failed: {exc}; kept the Markdown summary.", log_cb)
