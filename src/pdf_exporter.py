"""Pure-Python PDF export for AI summaries: PyMuPDF + PNG Mermaid.

No browser, no browser-side diagram script, no CDN for fonts, and no subprocess. Markdown
is converted to styled HTML, Mermaid diagrams are fetched as PNG from
``mermaid.ink`` with a ``kroki.io`` fallback, and everything is rendered via
``pymupdf.Story`` / ``pymupdf.Archive`` / ``pymupdf.DocumentWriter`` using bundled fonts.
Failures never modify the source Markdown and produce exactly one warning.
"""

from __future__ import annotations

import base64
import html as html_lib
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import markdown
import pymupdf
import requests

from config_manager import app_root
from error_log import record_warn

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MERMAID_INK = "https://mermaid.ink/img/"
KROKI_MERMAID = "https://kroki.io/mermaid/png"
MERMAID_TIMEOUT = 12
MAX_INK_URL = 2000
MERMAID_HEADERS = {"User-Agent": "YTTranscript/1.1"}
FONT_FILES = (
    "Carlito-Regular.ttf",
    "Carlito-Bold.ttf",
    "Carlito-Italic.ttf",
    "Carlito-BoldItalic.ttf",
    "HostGrotesk-Variable.ttf",
    "JetBrainsMono-Variable.ttf",
)
MERMAID_RE = re.compile(r"```mermaid[ \t]*\r?\n(.*?)```", re.DOTALL)
IMAGE_SRC_RE = re.compile(r'(<img\b[^>]*\bsrc=")([^"]+)(")', re.IGNORECASE)
LIST_LINE_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)")
FRONTMATTER_TITLE_RE = re.compile(r"(?ms)^---\s*\n\s*title:\s*(.+?)\s*\n---\s*$")
HEADING_RE = re.compile(r"^#{2,4}\s+(.+?)\s*$")
BOLD_TITLE_RE = re.compile(r"^(?:\*\*(.+?)\*\*|__(.+?)__)$")
PLAIN_DIAGRAM_TITLE_RE = re.compile(r"^(?:diagram|alur)\b", re.IGNORECASE)
MERMAID_TITLE_RE = re.compile(r"(?m)^\s*%%\s*title:\s*(.+?)\s*$")
MEDIABOX = pymupdf.paper_rect("a4")  # 595 x 842 pt
MARGIN_X = 54  # ~19 mm left/right
MARGIN_Y = 52  # ~18.3 mm top/bottom
WHERE = pymupdf.Rect(
    MEDIABOX.x0 + MARGIN_X, MEDIABOX.y0 + MARGIN_Y,
    MEDIABOX.x1 - MARGIN_X, MEDIABOX.y1 - MARGIN_Y,
)
PAGE_RECT = MEDIABOX
MAX_FIGURE_HEIGHT_PT = 105 * 72 / 25.4  # 105 mm, Story-compatible cap for tall PNGs
MAX_FIGURE_WIDTH_PT = WHERE.width * 0.96  # 96% of the A4 content width
PT_PER_CSS_PX = 72 / 96

CSS = """
@font-face { font-family: 'Carlito'; src: url(Carlito-Regular.ttf); font-weight: normal; font-style: normal; }
@font-face { font-family: 'Carlito'; src: url(Carlito-Bold.ttf); font-weight: bold; font-style: normal; }
@font-face { font-family: 'Carlito'; src: url(Carlito-Italic.ttf); font-weight: normal; font-style: italic; }
@font-face { font-family: 'Carlito'; src: url(Carlito-BoldItalic.ttf); font-weight: bold; font-style: italic; }
@font-face { font-family: 'Host Grotesk'; src: url(HostGrotesk-Variable.ttf); }
@font-face { font-family: 'JetBrains Mono'; src: url(JetBrainsMono-Variable.ttf); }
* { box-sizing: border-box; }
body { font-family: 'Carlito', 'Segoe UI Symbol', 'DejaVu Sans', 'Segoe UI', 'Microsoft YaHei', sans-serif;
       font-size: 10.5pt; line-height: 1.48; color: #23201b; margin: 0;
       word-wrap: break-word; overflow-wrap: anywhere; }
.meta-box {
  border: 1px solid #e0d6c7; border-radius: 6px; background: #faf7f2;
  padding: 8pt 10pt; margin: 0 0 12pt 0;
}
.meta-box ul { margin: 0; padding-left: 14pt; }
.meta-box li { margin-bottom: 3pt; }
h1, h2, h3, h4, h5, h6 { font-family: 'Host Grotesk', 'Carlito', 'Segoe UI', sans-serif;
       color: #2b2216; line-height: 1.25; break-after: avoid; page-break-after: avoid; }
h1 { font-size: 20pt; border-bottom: 2px solid #bda38b; padding-bottom: 0.25em; }
h2 { font-size: 14pt; }
p { margin: 0 0 8pt 0; }
a { color: #6b4f2a; text-decoration: none; }
ul, ol { margin: 4pt 0 10pt 0; padding-left: 18pt; }
li { margin-bottom: 4pt; }
blockquote { border-left: 3px solid #bda38b; background: #faf7f2;
             padding: 0.5em 0.9em; margin: 0.8em 0; page-break-inside: avoid; }
table { border-collapse: collapse; width: 100%; margin: 0.9em 0;
        page-break-inside: avoid; }
th, td { border: 1px solid #d9cfc0; padding: 6px 8px; text-align: left;
         vertical-align: top; word-wrap: break-word; overflow-wrap: anywhere; }
th { background: #f3ede4; font-weight: bold; }
code, pre { font-family: 'JetBrains Mono', Consolas, monospace; font-size: 9pt; }
code { background: #f3ede4; padding: 1px 4px; }
pre { background: #f7f3ec; border: 1px solid #e0d6c7; padding: 8px 10px;
      white-space: pre-wrap; word-break: break-word; page-break-inside: avoid; }
pre code { background: transparent; padding: 0; }
img { max-width: 100%; height: auto; display: block; margin: 0.8em auto; }
img.hero { max-height: 65mm; object-fit: contain; }
.mermaid { text-align: center; page-break-inside: avoid; }
.mermaid-figure {
  border: 1px solid #E2E8F0; border-radius: 6pt; background: #fff;
  padding: 6pt 8pt; margin: 8pt 0 10pt 0; break-inside: avoid; page-break-inside: avoid;
}
.mermaid-title {
  font-family: 'Host Grotesk', 'Carlito', 'Segoe UI', sans-serif;
  font-weight: bold; font-size: 11pt; color: #0F172A;
  text-align: center; padding: 2px 4px 8pt; break-after: avoid; page-break-after: avoid;
}
.mermaid-figure img {
  max-width: 96%; max-height: 105mm; width: auto; height: auto;
  display: block; margin: 0 auto; break-inside: avoid; page-break-inside: avoid;
}
/* PyMuPDF Story honours height but ignores max-height; cap only portraits
   that would otherwise claim the whole page. Compact figures stay natural. */
.mermaid-figure.tall img { height: 105mm; width: auto; }
.mermaid-figure pre { font-size: 8.5pt; line-height: 1.3; padding: 8pt; margin: 0; }
hr { border: 0; border-top: 1px solid #d9cfc0; margin: 1.4em 0; }
"""


@dataclass
class PdfExportResult:
    """Outcome of one PDF export attempt."""

    ok: bool
    pdf_path: Optional[Path]
    message: str


def _default_get(url: str, **kwargs: Any) -> tuple[int, bytes]:
    response = requests.get(url, timeout=kwargs.get("timeout", MERMAID_TIMEOUT),
                            headers=kwargs.get("headers", MERMAID_HEADERS))
    return int(response.status_code), response.content


def _default_post(url: str, **kwargs: Any) -> tuple[int, bytes]:
    response = requests.post(url, data=kwargs.get("data", b""),
                             timeout=kwargs.get("timeout", MERMAID_TIMEOUT),
                             headers=kwargs.get("headers", {}))
    return int(response.status_code), response.content


MERMAID_THEME = """%%{init: {'theme': 'base', 'themeVariables': {
  'background': '#FFFFFF', 'primaryColor': '#EEF4FF',
  'primaryBorderColor': '#2563EB', 'primaryTextColor': '#0F172A',
  'lineColor': '#475569', 'edgeLabelBackground': '#FFFFFF',
  'fontFamily': 'Arial, Helvetica, sans-serif', 'fontSize': '13px'
}, 'flowchart': {'curve': 'basis', 'nodeSpacing': 28,
  'rankSpacing': 32, 'padding': 10}}}%%"""


def _with_theme(source: str) -> str:
    """Inject the executive theme once, never duplicating an existing directive."""
    cleaned = source.strip()
    if "%%{init:" in cleaned:
        return cleaned
    return MERMAID_THEME + "\n" + cleaned


def fetch_mermaid_png(
    source: str,
    *,
    http_get: Callable[..., tuple[int, bytes]] | None = None,
    http_post: Callable[..., tuple[int, bytes]] | None = None,
    repair_fn: Callable[[str, str], Optional[str]] | None = None,
) -> Optional[bytes]:
    """Fetch a themed PNG, optionally asking an LLM once to repair bad syntax."""
    getter = http_get or _default_get
    poster = http_post or _default_post

    def attempt(payload: str) -> tuple[Optional[bytes], str, bool]:
        encoded = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")
        ink_url = f"{MERMAID_INK}{encoded}?type=png&bgColor=FFFFFF&scale=2"
        syntax_error = ""
        syntax_failure = False
        if len(ink_url) <= MAX_INK_URL:
            try:
                status, body = getter(ink_url, timeout=MERMAID_TIMEOUT, headers=MERMAID_HEADERS)
                if status == 200 and body.startswith(PNG_MAGIC):
                    return bytes(body), "", False
                if status == 400:
                    syntax_error = str(body)[:500]
                    syntax_failure = True
            except Exception:
                pass
        try:
            status, body = poster(
                KROKI_MERMAID,
                data=payload,
                timeout=MERMAID_TIMEOUT,
                headers={"Content-Type": "text/plain; charset=utf-8", **MERMAID_HEADERS},
            )
            if status == 200 and body.startswith(PNG_MAGIC):
                return bytes(body), "", False
            if status == 400:
                syntax_error = str(body)[:500]
                syntax_failure = True
            elif syntax_error:
                syntax_failure = False  # a non-400 provider failure is not a syntax error
        except Exception:
            pass
        return None, syntax_error, syntax_failure

    prepared = _with_theme(sanitize_mermaid_source(source))
    png, error, syntax_failure = attempt(prepared)
    if png:
        return png
    if repair_fn and syntax_failure:
        repaired = repair_fn(prepared, error)
        if repaired:
            cleaned = repaired.strip()
            if cleaned.startswith("```mermaid"):
                cleaned = cleaned[len("```mermaid"):]
            cleaned = cleaned.replace("```", "").strip()
            png, _, _ = attempt(_with_theme(sanitize_mermaid_source(cleaned)))
            if png:
                return png

    record_warn("[WARN] Mermaid diagram could not be rendered as PNG; using a styled code block.")
    return None


def _bundle_root() -> Path:
    """PyInstaller one-folder bundles keep assets beside the executable."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass)
        if (candidate / "assets").is_dir():
            return candidate
        parent = candidate.parent
        if (parent / "assets").is_dir():
            return parent
    return app_root()


def _asset_path(relative: str) -> Path:
    """Resolve a bundled asset in both source runs and frozen bundles."""
    candidate = _bundle_root() / "assets" / relative
    if candidate.exists():
        return candidate
    return app_root() / "assets" / relative


def _warn(message: str, log_cb: Callable[[str], None] | None) -> PdfExportResult:
    text = message if message.startswith("[WARN]") else "[WARN] " + message
    if log_cb:
        log_cb(text)
    return PdfExportResult(False, None, text)


def _collapse_label_newlines(source: str) -> str:
    """Replace raw newlines inside node labels with Mermaid's ``<br/>``."""
    result: list[str] = []
    depth = 0
    for char in source:
        if char in "[{(":
            depth += 1
            result.append(char)
        elif char in "]})":
            depth = max(0, depth - 1)
            result.append(char)
        elif char == "\n" and depth:
            result.append("<br/>")
        else:
            result.append(char)
    return "".join(result)


BARE_EDGE_DASH_RE = re.compile(
    r"(?m)^(\s*)([A-Za-z0-9_]+)\s+--\s+([^\n]*?)\s+-->\s+([A-Za-z0-9_]+)\s*$"
)
BARE_EDGE_RE = re.compile(
    r"(?m)^(\s*)([A-Za-z0-9_]+)\s+(?!-->)([A-Za-z0-9_][^\n]*?)\s+-->\s+([A-Za-z0-9_]+)\s*$"
)
NODE_BRACKET_RE = re.compile(r"([A-Za-z0-9_]+)\s+([\[\{])")
LATEX_WRAPPER_RE = re.compile(r"\$([^\n$]+)\$")
TIGHT_ARROW_RE = re.compile(r"([A-Za-z0-9_\]\}\)])\s*-->(?!\|)\s*")
POST_ARROW_LABEL_RE = re.compile(
    r"(?m)^(\s*)([A-Za-z0-9_]+)\s+-->\s+(.+?)\s+([A-Za-z0-9_]+)(\[|\{)"
)
UNCLOSED_PIPE_RE = re.compile(
    r"(?m)^(\s*)([A-Za-z0-9_]+)\s+-->\|\s*([^|\n]+?)\s+([A-Za-z0-9_]+)(\[|\{)"
)
QUOTED_LABEL_RE = re.compile(r'\["(.*?)"\]')
SINGLE_QUOTED_LABEL_RE = re.compile(r"\['([^'\n]*)'\]")
MATH_GLYPH_MAP = {"\u2260": "!=", "\u00f7": "/", "\u2248": "~"}
ORPHAN_LABEL_RE = re.compile(r"^(\s*)-->(?=\|)")
ORPHAN_ARROW_RE = re.compile(r"^(\s*)-->\s+")
MERMAID_KEYWORDS = {"end", "subgraph", "flowchart", "graph", "classdef", "style", "click"}


def _repair_orphans(source: str) -> str:
    """Attach orphan continuation arrows to the previous edge's source/target."""
    result: list[str] = []
    last_source = ""
    last_target = ""
    for line in source.splitlines():
        stripped = line.strip()
        if ORPHAN_LABEL_RE.match(line) and last_source:
            line = line.replace("-->", f"{last_source} -->", 1)
        elif ORPHAN_ARROW_RE.match(line) and last_target:
            line = line.replace("-->", f"{last_target} -->", 1)
        elif stripped and re.match(r"^[A-Za-z0-9_]+$", stripped):
            # Drop stray single-token lines, but keep Mermaid keywords.
            if stripped.lower() in MERMAID_KEYWORDS:
                result.append(line)
            continue
        edge = re.match(r"^\s*([A-Za-z0-9_]+)\s+-->", line)
        if edge:
            last_source = edge.group(1)
            target = re.search(r"-->(?:\|[^|]*\|)?\s*([A-Za-z0-9_]+)", line)
            if target:
                last_target = target.group(1)
        result.append(line)
    return "\n".join(result)


def sanitize_mermaid_source(source: str) -> str:
    """Deterministically repair common LLM-authored Mermaid syntax mistakes."""
    cleaned = _collapse_label_newlines(source.replace("\r\n", "\n"))
    result: list[str] = []
    last_source = ""
    last_target = ""
    for raw_line in cleaned.splitlines():
        line = LATEX_WRAPPER_RE.sub(r"\1", raw_line)
        line = TIGHT_ARROW_RE.sub(r"\1 --> ", line)
        is_header = line.strip().lower().startswith(("graph ", "flowchart ", "subgraph "))
        if not is_header:
            line = UNCLOSED_PIPE_RE.sub(r"\1\2 -->|\3| \4\5", line)
            line = POST_ARROW_LABEL_RE.sub(r"\1\2 -->|\3| \4\5", line)
            line = BARE_EDGE_DASH_RE.sub(r"\1\2 -->|\3| \4", line)
            line = BARE_EDGE_RE.sub(r"\1\2 -->|\3| \4", line)
        line = NODE_BRACKET_RE.sub(r"\1\2", line)

        if ORPHAN_LABEL_RE.match(line) and last_source:
            line = line.replace("-->", f"{last_source} -->", 1)
        elif ORPHAN_ARROW_RE.match(line) and last_target:
            line = line.replace("-->", f"{last_target} -->", 1)

        edge = re.match(r"^\s*([A-Za-z0-9_]+)\s+-->", line)
        if edge:
            last_source = edge.group(1)
            target = re.search(r"-->(?:\|[^|]*\|)?\s*([A-Za-z0-9_]+)", line)
            if target:
                last_target = target.group(1)

        stripped = line.strip()
        if re.fullmatch(r"[A-Za-z0-9_]+", stripped):
            if stripped.lower() in MERMAID_KEYWORDS:
                result.append(line)
            continue  # drop stray single-token lines
        result.append(line)

    cleaned = "\n".join(result)
    # Keep Mermaid's valid double-quoted labels: single quotes around a whole
    # label are rendered as literal apostrophes by Mermaid. Only nested double
    # quotes are downgraded, and redundant outer single quotes are unwrapped.
    cleaned = SINGLE_QUOTED_LABEL_RE.sub(r'["\1"]', cleaned)
    return QUOTED_LABEL_RE.sub(
        lambda match: '["' + match.group(1).replace('"', "'") + '"]', cleaned
    )


def _normalize_lists(text: str) -> str:
    """Insert a blank line before a list that directly follows a paragraph."""
    lines = text.splitlines()
    result: list[str] = []
    in_fence = False
    for line in lines:
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            result.append(line)
            continue
        if not in_fence and LIST_LINE_RE.match(line) and result:
            previous = result[-1]
            if previous.strip() and not LIST_LINE_RE.match(previous):
                result.append("")
        result.append(line)
    return "\n".join(result)


META_UL_RE = re.compile(
    r"<ul>(?:(?!</ul>).)*?(?:</strong>)?(?:Title|Channel|Date|Source URL|Preset)(?:(?!</ul>).)*?</ul>",
    re.DOTALL,
)


def _wrap_metadata(body: str) -> str:
    """Give the leading summary metadata list a subtle card treatment."""
    match = META_UL_RE.search(body)
    if match and match.start() < 1200:
        return (
            body[:match.start()]
            + '<div class="meta-box">' + match.group(0) + "</div>"
            + body[match.end():]
        )
    return body


def _markdown(text: str) -> str:
    return markdown.markdown(
        text,
        extensions=["fenced_code", "tables", "sane_lists", "attr_list"],
        output_format="html5",
    )


def _resolve_images(body: str, md_path: Path, archive: pymupdf.Archive) -> str:
    """Copy readable local images into the archive; leave missing ones intact."""
    counter = [0]
    base = md_path.resolve().parent

    def replace(match: re.Match[str]) -> str:
        src = match.group(2)
        if src.startswith(("file:", "http:", "https:", "data:", "mermaid-", "asset-")):
            return match.group(0)
        candidate = (base / src).resolve()
        if not candidate.is_file():
            return match.group(0)
        counter[0] += 1
        name = f"asset-{counter[0]}{candidate.suffix.lower() or '.png'}"
        try:
            archive.add(candidate.read_bytes(), name)
        except OSError:
            return match.group(0)
        return match.group(1) + name + match.group(3)

    return IMAGE_SRC_RE.sub(replace, body)


def _diagram_title_before(prefix: str) -> tuple[str, int] | None:
    """Return the title line immediately before a Mermaid fence and its start.

    Blank lines are ignored. Accepted forms are ``##``/``###``/``####``
    headings, standalone ``**bold**``/``__bold__`` lines, and short colon-titled
    diagram labels such as ``Diagram 2: ...`` or ``Alur hitung:``. A preceding
    ``##`` heading with the same normalized text is consumed as well, so no
    duplicate title is stranded above the figure.
    """
    stripped = prefix.rstrip()
    if not stripped:
        return None
    line_start = stripped.rfind("\n") + 1
    line = stripped[line_start:].strip()
    title = ""
    heading = HEADING_RE.match(line)
    if heading:
        title = heading.group(1).strip()
    else:
        bold = BOLD_TITLE_RE.match(line)
        if bold:
            title = (bold.group(1) or bold.group(2)).strip()
        elif (
            PLAIN_DIAGRAM_TITLE_RE.match(line)
            and ":" in line
            and len(line) <= 100
            and not line.endswith(".")
        ):
            title = line
    if not title:
        return None

    before = stripped[:line_start].rstrip()
    previous = re.search(r"(?m)^##\s+(.+?)\s*$", before)
    if previous and previous.end() == len(before):
        def normalize(value: str) -> str:
            return re.sub(r"^\d+[.)]\s*", "", value.strip()).strip().lower()

        if normalize(previous.group(1)) == normalize(title):
            line_start = before.rfind(previous.group(0))
    return title, line_start


def _normalize_html_prose(html: str) -> str:
    """Unwrap inline ``$...$`` and replace glyphs Story cannot resolve.

    PyMuPDF ``Story`` only resolves fonts registered in its ``Archive``, so a
    CSS fallback such as ``'Segoe UI Symbol'`` cannot supply ``≠``, ``÷`` or
    ``≈``. Replacing them with plain ASCII keeps the meaning visible instead
    of letting the characters disappear into blank space.
    """
    body = LATEX_WRAPPER_RE.sub(r"\1", html)
    for glyph, ascii_form in MATH_GLYPH_MAP.items():
        body = body.replace(glyph, ascii_form)
    return body


def build_html(
    md_text: str,
    md_path: Path,
    archive: pymupdf.Archive,
    fetcher: Callable[[str], Optional[bytes]] | None = None,
) -> str:
    """Convert Markdown to HTML with each Mermaid block in a titled figure."""
    fetch = fetcher or fetch_mermaid_png
    text = _normalize_lists(md_text)
    matches = list(MERMAID_RE.finditer(text))
    total = len(matches)
    chunks: list[str] = []
    cursor = 0

    for index, match in enumerate(matches, start=1):
        prefix = text[:match.start()]
        stripped = prefix.rstrip()
        source = sanitize_mermaid_source(match.group(1).strip())
        title = ""
        consumed = False

        inner_frontmatter = re.search(
            r"(?ms)^\s*---\s*\n\s*title:\s*(.+?)\s*\n---\s*$", source
        )
        comment = MERMAID_TITLE_RE.search(source)
        if inner_frontmatter:
            title = inner_frontmatter.group(1).strip()
            source = source.replace(inner_frontmatter.group(0), "", 1).strip()
        elif comment:
            title = comment.group(1).strip()
            source = source.replace(comment.group(0), "", 1).strip()

        if not title:
            found = _diagram_title_before(prefix)
            if found:
                title, title_start = found
                chunks.append(_markdown(text[cursor:title_start]))
                cursor = match.end()
                consumed = True
        if not title:
            frontmatter = FRONTMATTER_TITLE_RE.search(stripped)
            if frontmatter and frontmatter.end() == len(stripped):
                title = frontmatter.group(1).strip()
                chunks.append(_markdown(text[cursor:stripped.rfind(frontmatter.group(0))]))
                cursor = match.end()
                consumed = True

        if not consumed:
            chunks.append(_markdown(text[cursor:match.start()]))
            cursor = match.end()
        if not title:
            title = "Diagram Alur" if total == 1 else f"Diagram {index}"

        png = fetch(source)
        if png:
            name = f"mermaid-{index}.png"
            archive.add(bytes(png), name)
            inner = f'<img src="{name}" alt="Diagram: {html_lib.escape(title)}">'
        else:
            inner = "<pre><code>" + html_lib.escape(source) + "</code></pre>"
        tall = ""
        if png:
            try:
                pixmap = pymupdf.Pixmap(bytes(png))
                width_pt = pixmap.width * PT_PER_CSS_PX
                height_pt = pixmap.height * PT_PER_CSS_PX
                if width_pt > MAX_FIGURE_WIDTH_PT:
                    height_pt *= MAX_FIGURE_WIDTH_PT / width_pt
                if height_pt > MAX_FIGURE_HEIGHT_PT:
                    tall = " tall"
            except Exception:
                pass
        chunks.append(
            f'<figure class="mermaid-figure{tall}">'
            f'<figcaption class="mermaid-title">{html_lib.escape(title)}</figcaption>'
            f'<div class="mermaid">{inner}</div></figure>'
        )

    chunks.append(_markdown(text[cursor:]))
    body = _resolve_images("".join(chunks), md_path, archive)
    body = _wrap_metadata(body)
    body = body.replace('<img alt="Thumbnail" src=', '<img class="hero" alt="Thumbnail" src=')
    return _normalize_html_prose(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
        + CSS + "</style></head><body>" + body + "</body></html>"
    )


def export_markdown_to_pdf(
    md_path: Path,
    pdf_path: Optional[Path] = None,
    timeout: int = 60,
    log_cb: Optional[Callable[[str], None]] = None,
    repair_fn: Optional[Callable[[str, str], Optional[str]]] = None,
) -> PdfExportResult:
    """Render a summary ``.md`` to PDF in-process; never harm the ``.md``."""
    source = Path(md_path)
    destination = Path(pdf_path) if pdf_path is not None else source.with_suffix(".pdf")
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return _warn(f"PDF export skipped, summary Markdown is intact: {exc}", log_cb)

    archive = pymupdf.Archive()
    for filename in FONT_FILES:
        font_path = _asset_path("fonts/" + filename)
        if font_path.is_file():
            archive.add(font_path.read_bytes(), filename)

    temporary_target: Path | None = None
    try:
        fetcher = None
        if repair_fn is not None:
            fetcher = lambda src: fetch_mermaid_png(src, repair_fn=repair_fn)
        html = build_html(text, source, archive, fetcher=fetcher)
        destination.parent.mkdir(parents=True, exist_ok=True)
        handle, temp_name = tempfile.mkstemp(
            dir=destination.parent, prefix=".yt-pdf-", suffix=".tmp"
        )
        os.close(handle)
        temporary_target = Path(temp_name)

        writer = pymupdf.DocumentWriter(str(temporary_target))
        story = pymupdf.Story(html=html, user_css=CSS, archive=archive, em=11)
        more = True
        while more:
            device = writer.begin_page(MEDIABOX)
            more, _filled = story.place(WHERE)
            story.draw(device)
            writer.end_page()
        writer.close()
        del writer  # release the Windows file handle before replace/unlink

        if temporary_target.stat().st_size == 0 or not temporary_target.read_bytes().startswith(b"%PDF-"):
            return _warn("PDF render produced an empty or invalid file; kept the Markdown.", log_cb)
        os.replace(temporary_target, destination)
        temporary_target = None
        return PdfExportResult(True, destination, "PDF exported successfully.")
    except Exception as exc:
        return _warn(f"PDF export failed: {exc}; kept the Markdown summary.", log_cb)
    finally:
        if temporary_target is not None:
            try:
                temporary_target.unlink(missing_ok=True)
            except OSError:
                pass
