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
import io
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

import markdown
import pymupdf
import requests

import flowchart_render
from config_manager import app_root
from error_log import record_warn
import exporters
from exporters import summary_metadata
from flowchart_spec import FLOWCHART_FENCE_TAG, decode_flowchart_payload, is_flowchart_payload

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
FLOWCHART_FENCE_RE = re.compile(
    r"```" + re.escape(FLOWCHART_FENCE_TAG) + r"[ \t]*\r?\n(.*?)```", re.DOTALL
)
IMAGE_SRC_RE = re.compile(r'(<img\b[^>]*\bsrc=")([^"]+)(")', re.IGNORECASE)
LIST_LINE_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)")
FRONTMATTER_TITLE_RE = re.compile(r"(?ms)^---\s*\n\s*title:\s*(.+?)\s*\n---\s*$")


def _strip_leading_frontmatter(text: str) -> str:
    """Drop a leading YAML frontmatter block before HTML/PDF rendering.

    Delegates to :func:`exporters.strip_leading_frontmatter` so the Studio,
    HTML export and PDF export all share one definition.
    """
    return exporters.strip_leading_frontmatter(text)
HEADING_RE = re.compile(r"^#{2,4}\s+(.+?)\s*$")
BOLD_TITLE_RE = re.compile(r"^(?:\*\*(.+?)\*\*|__(.+?)__)$")
PLAIN_DIAGRAM_TITLE_RE = re.compile(r"^(?:diagram|alur)\b", re.IGNORECASE)
MERMAID_TITLE_RE = re.compile(r"(?m)^\s*%%\s*title:\s*(.+?)\s*$")
MEDIABOX = pymupdf.paper_rect("a4")  # 595 x 842 pt
LANDSCAPE_MEDIABOX = pymupdf.Rect(0, 0, 842, 595)  # A4 landscape
LANDSCAPE_ASPECT = 1.35
SVG_ROOT_SIZE_RE = re.compile(r'<svg\b[^>]*\bwidth="([0-9.]+)"[^>]*\bheight="([0-9.]+)"')
MARGIN_X = 54  # ~19 mm left/right
MARGIN_Y = 52  # ~18.3 mm top/bottom
WHERE = pymupdf.Rect(
    MEDIABOX.x0 + MARGIN_X, MEDIABOX.y0 + MARGIN_Y,
    MEDIABOX.x1 - MARGIN_X, MEDIABOX.y1 - MARGIN_Y,
)
PAGE_RECT = MEDIABOX
MAX_FIGURE_HEIGHT_PT = 220 * 72 / 25.4   # fallback raw-PNG cap only
MAX_FIGURE_WIDTH_PT = WHERE.width * 0.96
PT_PER_CSS_PX = 72 / 96
CARD_WIDTH_PT = 480.0  # A4 (595) minus 108 pt horizontal margins, rounded down
CARD_PADDING_PT = 12.0
CARD_TITLE_FONT_SIZE = 11.5
CARD_TITLE_LINE_HEIGHT = 14
CARD_DIVIDER_GAP = 6
CARD_IMAGE_GAP = 8
MAX_DIAGRAM_H_PT = 550.0  # keeps a composited card under ~605 pt / one A4 page
MAX_DIAGRAM_SCALE = 1.35
TRIM_WHITE_THRESHOLD = 248
TRIM_SAFETY_PX = 4
MERMAID_PIXEL_SCALE = 2.0  # mermaid.ink is fetched at scale=2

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
  display: block; width: 100%; max-width: 100%; height: auto; max-height: 220mm;
  margin: 0 auto; break-inside: avoid; page-break-inside: avoid;
}
/* Only the rare non-composited fallback needs an explicit Story-compatible height. */
.mermaid-figure.tall img { height: 220mm; width: auto; }
/* Orphan diagram-section heading guard: force the heading to open a fresh page
   so "5. Diagram" never strands at the bottom above its first diagram. */
h2.diagram-section-heading { page-break-before: always; break-before: page; }
.mermaid-figure pre { font-size: 8.5pt; line-height: 1.3; padding: 8pt; margin: 0; }
/* Inline editorial vector diagram: Story reserves the height inside a
   single-cell table (an unsplittable block, so it never clips the prose that
   follows), then a PyMuPDF post-pass redacts the anchor and overlays the real
   vector SVG. */
table.editorial-diagram-slot {
  border: none; border-collapse: collapse; width: 100%; margin: 10pt 0 12pt 0;
  break-inside: avoid; page-break-inside: avoid;
}
td.editorial-diagram-slot { border: none; padding: 0; vertical-align: top; }
.editorial-anchor { font-size: 6pt; line-height: 1; color: #ffffff; }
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
LATEX_WRAPPER_RE = re.compile(r"\$([^$\n]+?)\$(?!\d)")
LATEX_COMMAND_RE = re.compile(r"\\(?:text|mathrm|mathbf)\{([^}]*)\}")
LATEX_SIMPLE_COMMANDS = (
    (re.compile(r"\\rightarrow|\\to\b"), " -> "),
    (re.compile(r"\\times"), " x "),
    (re.compile(r"\\div"), " / "),
    (re.compile(r"\\approx"), " ~ "),
    (re.compile(r"\\neq"), " != "),
    (re.compile(r"\\le(?:q)?"), " <= "),
    (re.compile(r"\\ge(?:q)?"), " >= "),
)
CODE_BLOCK_RE = re.compile(r"(<pre\b.*?</pre>|<code\b.*?</code>)", re.IGNORECASE | re.DOTALL)
TIGHT_ARROW_RE = re.compile(r"([A-Za-z0-9_\]\}\)])\s*-->(?!\|)\s*")
POST_ARROW_LABEL_RE = re.compile(
    r"(?m)^(\s*)([A-Za-z0-9_]+)\s+-->\s+(.+?)\s+([A-Za-z0-9_]+)(\[|\{)"
)
UNCLOSED_PIPE_RE = re.compile(
    r"(?m)^(\s*)([A-Za-z0-9_]+)\s+-->\|\s*([^|\n]+?)\s+([A-Za-z0-9_]+)(\[|\{)"
)
QUOTED_LABEL_RE = re.compile(r'\["(.*?)"\]')
SINGLE_QUOTED_LABEL_RE = re.compile(r"\['([^'\n]*)'\]")
MATH_GLYPH_MAP = {
    "\u00d7": "x",   # ×
    "\u00f7": "/",   # ÷
    "\u2260": "!=",  # ≠
    "\u2248": "~",   # ≈
    "\u2264": "<=",  # ≤
    "\u2265": ">=",  # ≥
    "\u2192": "->",  # →
    "\u2190": "<-",  # ←
}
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


def _immediately_precedes_diagram_heading(markdown_chunk: str) -> bool:
    """True when the chunk's last non-empty line is an H2 section heading."""
    lines = markdown_chunk.rstrip().splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return False
    last = lines[-1].strip()
    if not last.startswith("## ") or last.startswith("###"):
        return False
    # Do not force a blank page when the heading is the very first content.
    if markdown_chunk.strip() == last:
        return False
    return True


def _mark_diagram_section_heading(html: str) -> str:
    """Add the orphan-guard class to the last h2 in a rendered chunk."""
    idx = html.rfind("<h2>")
    if idx == -1:
        return html
    return html[:idx] + '<h2 class="diagram-section-heading">' + html[idx + len("<h2>"):]


def _translate_latex(latex: str) -> str:
    """Translate a LaTeX fragment to readable plain text."""
    text = LATEX_COMMAND_RE.sub(r"\1", latex)
    for pattern, replacement in LATEX_SIMPLE_COMMANDS:
        text = pattern.sub(replacement, text)
    text = text.replace("~", " ")
    text = re.sub(r"\s+", " ", text).strip()
    # Keep slash abbreviations (B/L, L/C, USD/kg) tight after unwrapping.
    text = re.sub(r"\s*/\s*", "/", text)
    return text


def _trim_white_padding(pixmap: pymupdf.Pixmap) -> pymupdf.Pixmap:
    """Crop excess white Mermaid.ink padding, keeping a small safety margin."""
    try:
        image = pixmap if pixmap.n in (3, 4) else pymupdf.Pixmap(pymupdf.csRGB, pixmap)
        samples = image.samples
        channels, stride = image.n, image.stride
        width, height = image.width, image.height
        left, top, right, bottom = width, height, -1, -1
        for y in range(height):
            row = y * stride
            for x in range(width):
                offset = row + x * channels
                alpha = samples[offset + 3] if channels == 4 else 255
                if (
                    alpha < TRIM_WHITE_THRESHOLD
                    or samples[offset] < TRIM_WHITE_THRESHOLD
                    or samples[offset + 1] < TRIM_WHITE_THRESHOLD
                    or samples[offset + 2] < TRIM_WHITE_THRESHOLD
                ):
                    left = min(left, x)
                    right = max(right, x)
                    top = min(top, y)
                    bottom = max(bottom, y)
        if right < left:
            return image
        clip = pymupdf.IRect(
            max(0, left - TRIM_SAFETY_PX),
            max(0, top - TRIM_SAFETY_PX),
            min(width - 1, right + TRIM_SAFETY_PX) + 1,
            min(height - 1, bottom + TRIM_SAFETY_PX) + 1,
        )
        return pymupdf.Pixmap(image, width, height, clip)
    except Exception:
        return pixmap


def compose_diagram_card_png(diagram_png_bytes: bytes, title: str) -> Optional[bytes]:
    """Rasterize title + diagram PNG into one atomic card PNG.

    Story ignores ``break-inside: avoid`` between a figcaption and its image,
    so the caption is composited directly onto the PNG: the whole card becomes
    a single replaced element that can never split across pages.
    """
    try:
        diagram = pymupdf.Pixmap(bytes(diagram_png_bytes))
    except Exception:
        return None

    try:
        trimmed = _trim_white_padding(diagram)
        trimmed_png = trimmed.tobytes("png")
        # mermaid.ink scale=2: two device pixels per CSS pixel.
        nat_w = trimmed.width / MERMAID_PIXEL_SCALE
        nat_h = trimmed.height / MERMAID_PIXEL_SCALE
        inner_w = CARD_WIDTH_PT - 2 * CARD_PADDING_PT
        scale = min(
            inner_w / nat_w,
            MAX_DIAGRAM_H_PT / nat_h,
            MAX_DIAGRAM_SCALE,
        )
        disp_w = max(40.0, nat_w * scale)
        disp_h = max(20.0, nat_h * scale)

        font_path = _asset_path("fonts/Carlito-Bold.ttf")
        if font_path.is_file():
            font = pymupdf.Font(fontfile=str(font_path))
            font_name = "cardbold"
            font_file = str(font_path)
        else:
            font = pymupdf.Font("hebo")
            font_name = "hebo"
            font_file = None

        # Wrap the title to the full A4 inner width (usually one line).
        lines: list[str] = []
        for word in title.split():
            candidate = (lines[-1] + " " + word).strip() if lines else word
            if lines and font.text_length(candidate, fontsize=CARD_TITLE_FONT_SIZE) > inner_w:
                lines.append(word)
            else:
                if lines:
                    lines[-1] = candidate
                else:
                    lines.append(word)
        if not lines:
            lines = [title]
        # Cap to three lines; very long titles fall back to a single wrapped
        # block handled by insert_textbox below.
        if len(lines) > 3:
            lines = lines[:3]

        title_h = len(lines) * CARD_TITLE_LINE_HEIGHT
        card_w = CARD_WIDTH_PT
        card_h = (
            CARD_PADDING_PT + title_h + CARD_DIVIDER_GAP + 1
            + CARD_IMAGE_GAP + disp_h + CARD_PADDING_PT
        )

        document = pymupdf.open()
        page = document.new_page(width=card_w, height=card_h)
        if font_file:
            page.insert_font(fontname=font_name, fontfile=font_file)

        shape = page.new_shape()
        shape.draw_rect(page.rect, radius=0.06)
        shape.finish(color=(0.804, 0.839, 0.878), fill=(1.0, 1.0, 1.0), width=0.8)
        shape.commit()

        # Title banner.
        title_y = CARD_PADDING_PT + 1.0
        for line in lines:
            text_w = font.text_length(line, fontsize=CARD_TITLE_FONT_SIZE)
            x = (card_w - text_w) / 2.0
            page.insert_text(
                (x, title_y + CARD_TITLE_FONT_SIZE),
                line, fontname=font_name, fontsize=CARD_TITLE_FONT_SIZE,
                color=(0.059, 0.086, 0.145),
            )
            title_y += CARD_TITLE_LINE_HEIGHT

        divider_y = CARD_PADDING_PT + title_h + CARD_DIVIDER_GAP
        page.draw_line(
            (CARD_PADDING_PT, divider_y), (card_w - CARD_PADDING_PT, divider_y),
            color=(0.886, 0.910, 0.941), width=0.7,
        )

        img_x = (card_w - disp_w) / 2.0
        img_y = divider_y + 1 + CARD_IMAGE_GAP
        page.insert_image(
            pymupdf.Rect(img_x, img_y, img_x + disp_w, img_y + disp_h),
            stream=trimmed_png,
        )

        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
        png_bytes = pixmap.tobytes("png")
        document.close()
        return png_bytes
    except Exception:
        return None


def _normalize_html_prose(html: str) -> str:
    """Unwrap inline ``$...$`` and replace glyphs Story cannot resolve.

    PyMuPDF ``Story`` only resolves fonts registered in its ``Archive``, so a
    CSS fallback such as ``'Segoe UI Symbol'`` cannot supply many math glyphs.
    Replacing them with plain ASCII keeps the meaning visible instead of letting
    the characters disappear into blank space. Code/pre blocks are left alone.
    """
    result: list[str] = []
    for part in CODE_BLOCK_RE.split(html):
        if CODE_BLOCK_RE.fullmatch(part):
            result.append(part)
            continue
        body = LATEX_WRAPPER_RE.sub(lambda match: _translate_latex(match.group(1)), part)
        for glyph, ascii_form in MATH_GLYPH_MAP.items():
            body = body.replace(glyph, ascii_form)
        result.append(body)
    return "".join(result)


@dataclass(frozen=True)
class EditorialSlot:
    """A reserved inline block that a PyMuPDF post-pass fills with vector SVG."""

    anchor: str
    height: float
    svg: str


#: Tallest fraction of the printable height an inline diagram may reserve.
MAX_EDITORIAL_SLOT_FRACTION = 0.55
MIN_EDITORIAL_SLOT_HEIGHT = 120.0


def _editorial_slot_height(width: Any, height: Any) -> float:
    """Reserved print height that keeps a diagram's aspect inside the margins."""
    try:
        width_value = float(width)
        height_value = float(height)
    except (TypeError, ValueError):
        return 0.0
    if width_value <= 0 or height_value <= 0:
        return 0.0
    target = WHERE.width * height_value / width_value
    ceiling = WHERE.height * MAX_EDITORIAL_SLOT_FRACTION
    return float(min(max(target, MIN_EDITORIAL_SLOT_HEIGHT), ceiling))


SECTION_HEADING_RE = re.compile(r"(?m)^#{2,4}\s+(.+?)\s*$")
ORDINAL_PREFIX_RE = re.compile(r"^\d+(?:\.\d+)*[.)]?\s*")


def _section_title_before(prefix: str) -> str:
    """Nearest ``##``/``###`` heading above a fence (the diagram's section)."""
    match = None
    for match in SECTION_HEADING_RE.finditer(prefix):
        pass
    if match is None:
        return ""
    title = ORDINAL_PREFIX_RE.sub("", match.group(1)).strip()
    return title[:80]


def _is_editorial_fence(source: str, *, infer: bool = True) -> bool:
    """True only when a *currently implemented* skill would draw this fence."""
    try:
        import diagram_dispatcher

        return diagram_dispatcher.can_render_editorial(source, infer=infer)
    except Exception:
        return False


def _render_editorial_diagram(
    source: str, title: str, *, infer: bool = True
) -> dict[str, Any] | None:
    """Render a fence that opts in explicitly or (export parity) by its header.

    ``build_html()`` keeps ``editorial_mermaid=False`` so the legacy entry point
    never converts; PDF export passes ``infer=True`` so older saved ``.md`` files
    upgrade to vector diagrams exactly like the Document Studio.
    """
    try:
        import diagram_dispatcher

        if not diagram_dispatcher.can_render_editorial(source, infer=infer):
            return None
        return diagram_dispatcher.render_mermaid_editorial_svg(
            source, "light", title or None
        )
    except Exception:
        return None


def build_html_document(
    md_text: str,
    md_path: Path,
    archive: pymupdf.Archive,
    fetcher: Callable[[str], Optional[bytes]] | None = None,
    *,
    editorial_mermaid: bool = False,
) -> tuple[str, list[EditorialSlot]]:
    """Convert Markdown to HTML plus the editorial slots reserved inside it."""
    fetch = fetcher or fetch_mermaid_png
    text = _normalize_lists(md_text)
    matches = list(MERMAID_RE.finditer(text))
    total = len(matches)
    chunks: list[str] = []
    slots: list[EditorialSlot] = []
    slot_index = 0
    cursor = 0

    for index, match in enumerate(matches, start=1):
        prefix = text[:match.start()]
        stripped = prefix.rstrip()
        raw_source = match.group(1).strip()
        editorial_candidate = editorial_mermaid and _is_editorial_fence(raw_source)
        source = sanitize_mermaid_source(raw_source)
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
                if editorial_candidate:
                    # Editorial cards keep the section heading in the prose so
                    # the document keeps its numbering; the card repeats it.
                    if not consumed:
                        chunks.append(_markdown(text[cursor:match.start()]))
                        cursor = match.end()
                        consumed = True
                else:
                    prefix_chunk = _markdown(text[cursor:title_start])
                    if _immediately_precedes_diagram_heading(text[cursor:title_start]):
                        prefix_chunk = _mark_diagram_section_heading(prefix_chunk)
                    chunks.append(prefix_chunk)
                    cursor = match.end()
                    consumed = True
        if not title:
            frontmatter = FRONTMATTER_TITLE_RE.search(stripped)
            if frontmatter and frontmatter.end() == len(stripped):
                title = frontmatter.group(1).strip()
                frontmatter_chunk = _markdown(text[cursor:stripped.rfind(frontmatter.group(0))])
                if _immediately_precedes_diagram_heading(text[cursor:stripped.rfind(frontmatter.group(0))]):
                    frontmatter_chunk = _mark_diagram_section_heading(frontmatter_chunk)
                chunks.append(frontmatter_chunk)
                cursor = match.end()
                consumed = True

        if not consumed:
            chunks.append(_markdown(text[cursor:match.start()]))
            cursor = match.end()
        if not title:
            title = "Diagram Alur" if total == 1 else f"Diagram {index}"

        if editorial_candidate:
            # The card title is the heading without its ordinal; fall back to
            # the nearest section heading when the fence had no title.
            editorial_title = ORDINAL_PREFIX_RE.sub("", title).strip() or title
            if editorial_title.startswith("Diagram "):
                editorial_title = _section_title_before(prefix) or editorial_title
            editorial = _render_editorial_diagram(raw_source, editorial_title)
            slot_height = (
                _editorial_slot_height(editorial["width"], editorial["height"])
                if editorial
                else 0.0
            )
            if editorial and slot_height:
                slot_index += 1
                anchor = f"FCANCHOR{slot_index:04d}"
                slots.append(
                    EditorialSlot(anchor=anchor, height=slot_height, svg=editorial["svg"])
                )
                # Move the section heading inside the same atomic table row so it
                # can never be stranded at the bottom of a page above a diagram
                # that moved to the next one.
                heading_html = ""
                if chunks:
                    last = chunks[-1]
                    if last.rstrip().endswith("</h2>"):
                        heading_start = last.rfind("<h2")
                        if heading_start >= 0:
                            heading_html = last[heading_start:]
                            chunks[-1] = last[:heading_start]
                reserve = slot_height + (30.0 if heading_html else 0.0)
                chunks.append(
                    f'<table class="editorial-diagram-slot"><tr>'
                    f'<td class="editorial-diagram-slot" style="height:{reserve:.1f}pt">'
                    f'{heading_html}<span class="editorial-anchor">{anchor}</span>'
                    f"</td></tr></table>"
                )
                continue

        png = fetch(source)
        if png:
            card_png = compose_diagram_card_png(png, title)
            if card_png is not None:
                name = f"mermaid-{index}.png"
                archive.add(bytes(card_png), name)
                inner = f'<img src="{name}" alt="{html_lib.escape(title)}">'
                chunks.append(
                    f'<figure class="mermaid-figure"><div class="mermaid">{inner}</div></figure>'
                )
            else:
                name = f"mermaid-{index}.png"
                archive.add(bytes(png), name)
                inner = f'<img src="{name}" alt="Diagram: {html_lib.escape(title)}">'
                tall = ""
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
        else:
            inner = "<pre><code>" + html_lib.escape(source) + "</code></pre>"
            chunks.append(
                f'<figure class="mermaid-figure">'
                f'<figcaption class="mermaid-title">{html_lib.escape(title)}</figcaption>'
                f'<div class="mermaid">{inner}</div></figure>'
            )

    chunks.append(_markdown(text[cursor:]))
    body = _resolve_images("".join(chunks), md_path, archive)
    body = _wrap_metadata(body)
    body = body.replace('<img alt="Thumbnail" src=', '<img class="hero" alt="Thumbnail" src=')
    html = _normalize_html_prose(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
        + CSS + "</style></head><body>" + body + "</body></html>"
    )
    return html, slots


def build_html(
    md_text: str,
    md_path: Path,
    archive: pymupdf.Archive,
    fetcher: Callable[[str], Optional[bytes]] | None = None,
) -> str:
    """Convert Markdown to HTML with each Mermaid block in a titled figure.

    Kept as the legacy entry point: it never converts to editorial SVG, so
    existing callers and tests keep the exact Mermaid-PNG behaviour.
    """
    html, _slots = build_html_document(md_text, md_path, archive, fetcher)
    return html


def _font_archive() -> pymupdf.Archive:
    """Bundle the offline fonts used by both the prose and diagram paths."""
    archive = pymupdf.Archive()
    for filename in FONT_FILES:
        font_path = _asset_path("fonts/" + filename)
        if font_path.is_file():
            archive.add(font_path.read_bytes(), filename)
    return archive


def _story_pdf_bytes(html: str, archive: pymupdf.Archive) -> bytes:
    """Render one Story document to PDF bytes (used for prose around diagrams)."""
    story = pymupdf.Story(html=html, user_css=CSS, archive=archive, em=11)
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    more = True
    while more:
        device = writer.begin_page(MEDIABOX)
        more, _filled = story.place(WHERE)
        story.draw(device)
        writer.end_page()
    writer.close()
    return buffer.getvalue()


def _diagram_pdf(svg: str) -> pymupdf.Document:
    """Convert a MuPDF-safe SVG to a vector PDF in memory (never rasterized)."""
    source = pymupdf.open("svg", svg.encode("utf-8"))
    try:
        return pymupdf.open("pdf", source.convert_to_pdf())
    finally:
        source.close()


def _printable_rect(page_rect: pymupdf.Rect) -> pymupdf.Rect:
    """A4 printable box with the same 54/52 pt margins on portrait or landscape."""
    return pymupdf.Rect(
        MARGIN_X,
        MARGIN_Y,
        page_rect.width - MARGIN_X,
        page_rect.height - MARGIN_Y,
    )


def _svg_aspect(svg: str) -> float:
    """Width / height from the SVG root; 0 when the header is unparseable."""
    match = SVG_ROOT_SIZE_RE.search(svg)
    if not match:
        return 0.0
    width, height = float(match.group(1)), float(match.group(2))
    return width / height if height > 0 else 0.0


def _draw_summary_header(
    page: pymupdf.Page, meta: dict[str, str], area: pymupdf.Rect
) -> float:
    """Draw a compact editorial title block; returns the diagram top edge."""
    accent = (0.749, 0.271, 0.125)
    ink = (0.176, 0.192, 0.259)
    muted = (0.357, 0.376, 0.439)

    top = area.y0
    page.draw_line((area.x0, top), (area.x0 + 44, top), color=accent, width=2.4)

    title = str(meta.get("title") or "Editorial Flowchart")
    if len(title) > 140:
        title = title[:137].rstrip(". ") + "..."
    title_rect = pymupdf.Rect(area.x0, top + 10, area.x1, top + 48)
    # ``insert_textbox`` returns the unused height; the negative case means the
    # title overflowed two lines, in which case the box still shows the first.
    remaining = page.insert_textbox(
        title_rect, title, fontname="hebo", fontsize=16, color=ink,
        lineheight=1.2, align=pymupdf.TEXT_ALIGN_LEFT,
    )
    used = title_rect.height - max(remaining, 0.0)

    meta_bits = [str(meta.get("channel") or "").strip(),
                 str(meta.get("date") or "").strip(),
                 str(meta.get("preset") or "").strip()]
    meta_line = "  ·  ".join(bit for bit in meta_bits if bit)
    meta_y = title_rect.y0 + used + 4
    if meta_line:
        page.insert_text((area.x0, meta_y), meta_line, fontname="helv",
                         fontsize=8.5, color=muted)

    rule_y = meta_y + 12
    page.draw_line((area.x0, rule_y), (area.x1, rule_y), color=(0.886, 0.910, 0.941), width=0.7)
    return rule_y + 16


def _append_diagram_page(
    document: pymupdf.Document,
    svg: str,
    header: dict[str, str] | None = None,
) -> None:
    """Place one diagram on its own A4 page, fitted proportionally inside margins.

    Compact horizontal layouts get an A4 **landscape** page so their labels stay
    readable; everything else stays portrait. ``show_pdf_page(...,
    keep_proportion=True)`` scales the full ``viewBox`` into both the width and
    height of the printable box, so a tall ``TD`` diagram can never spill onto a
    second page and a wide diagram can never clip horizontally. The SVG stays
    vector: text is selectable and crisp at any zoom level.
    """
    diagram_pdf = _diagram_pdf(svg)
    try:
        landscape = _svg_aspect(svg) > LANDSCAPE_ASPECT
        page_rect = LANDSCAPE_MEDIABOX if landscape else MEDIABOX
        area = _printable_rect(page_rect)
        page = document.new_page(width=page_rect.width, height=page_rect.height)
        top = _draw_summary_header(page, header, area) if header else area.y0
        target = pymupdf.Rect(area.x0, top, area.x1, area.y1)
        page.show_pdf_page(target, diagram_pdf, 0, keep_proportion=True)
    finally:
        diagram_pdf.close()


def _place_editorial_slots(
    document: pymupdf.Document, slots: Sequence[EditorialSlot]
) -> int:
    """Fill reserved inline slots with vector SVG (0 raster images).

    Story rasterizes an inline ``<svg>``/``<img>``, so the prose pass only
    reserves a measured block. This pass finds each block's anchor, removes the
    invisible marker text, and overlays the SVG-derived PDF with
    ``show_pdf_page(..., keep_proportion=True)`` so the diagram stays exactly
    where its section is, as selectable vector art.
    """
    pending = list(slots)
    placed = 0
    for page in document:
        if not pending:
            break
        for slot in list(pending):
            hits = page.search_for(slot.anchor)
            if not hits:
                continue
            anchor = hits[0]
            rect = pymupdf.Rect(WHERE.x0, anchor.y0, WHERE.x1, anchor.y0 + slot.height)
            rect = rect & WHERE
            if rect.height < MIN_EDITORIAL_SLOT_HEIGHT / 2:
                continue
            try:
                page.add_redact_annot(anchor)
                page.apply_redactions(
                    images=pymupdf.PDF_REDACT_IMAGE_NONE,
                    graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                    text=pymupdf.PDF_REDACT_TEXT_REMOVE,
                )
            except Exception:  # pragma: no cover - defensive for older builds
                pass
            diagram_pdf = _diagram_pdf(slot.svg)
            try:
                page.show_pdf_page(rect, diagram_pdf, 0, keep_proportion=True)
            finally:
                diagram_pdf.close()
            pending.remove(slot)
            placed += 1
    for slot in pending:
        # Anchor lost (unusual pagination): never drop a diagram silently.
        _append_diagram_page(document, slot.svg)
        placed += 1
    return placed


def _finalise_slots(pdf_path: Path, slots: Sequence[EditorialSlot]) -> None:
    """Overlay editorial slots and rewrite the PDF compactly, in place."""
    document = pymupdf.open(str(pdf_path))
    replacement = pdf_path.with_name(pdf_path.name + ".slots")
    try:
        _place_editorial_slots(document, slots)
        try:
            # Vector diagram pages embed a font subset each; this keeps a
            # multi-diagram summary lean (~30 KB per diagram instead of ~120 KB).
            document.subset_fonts()
        except Exception:  # pragma: no cover - defensive
            pass
        document.save(
            str(replacement),
            deflate=True,
            deflate_images=True,
            deflate_fonts=True,
            garbage=4,
            clean=True,
        )
    finally:
        document.close()
    os.replace(replacement, pdf_path)


def _flowchart_prose_chunks(text: str) -> list[str]:
    """Split a summary body into the prose that surrounds each diagram fence."""
    matches = list(FLOWCHART_FENCE_RE.finditer(text))
    if not matches:
        # A tagged but unclosed fence: keep the leading prose and drop the body.
        marker = text.find("```" + FLOWCHART_FENCE_TAG)
        return [text[:marker] if marker >= 0 else text]
    chunks: list[str] = []
    cursor = 0
    for match in matches:
        chunks.append(text[cursor:match.start()])
        cursor = match.end()
    chunks.append(text[cursor:])
    return chunks


SUMMARY_HEADER_LINE_RE = re.compile(
    r"(?m)^(?:#\s+Summary:.*|- \*\*(?:Title|Channel|Date|Source URL|Preset):\*\*.*"
    r"|!\[.*?\]\(.*?\)|---|<details>.*|</details>.*|<summary>.*)\s*$"
)
FLOWCHART_PREVIEW_RE = re.compile(
    r"<!--\s*yt-flowchart-preview:start\s*-->.*?<!--\s*yt-flowchart-preview:end\s*-->",
    re.DOTALL | re.IGNORECASE,
)


def _flowchart_prose_text(text: str) -> str:
    """Remove the summary header, the Mermaid preview and every diagram fence."""
    cleaned = FLOWCHART_PREVIEW_RE.sub("", text)
    remainder = SUMMARY_HEADER_LINE_RE.sub("", "\n".join(_flowchart_prose_chunks(cleaned)))
    return re.sub(r"\n{3,}", "\n\n", remainder).strip()


def _export_flowchart_pdf(
    source: Path,
    destination: Path,
    text: str,
    diagrams: list[dict],
    log_cb: Callable[[str], None] | None = None,
) -> PdfExportResult:
    """Render a flowchart summary: native header + one vector page per diagram."""
    text = exporters.strip_leading_frontmatter(text)
    meta = summary_metadata(text, source)
    prose = _flowchart_prose_text(text)
    archive = _font_archive()
    document = pymupdf.open()
    temporary_target: Path | None = None
    try:
        if prose:
            html = build_html(prose, source, archive, fetcher=lambda _source: None)
            prose_document = pymupdf.open("pdf", _story_pdf_bytes(html, archive))
            try:
                document.insert_pdf(prose_document)
            finally:
                prose_document.close()

        for index, diagram in enumerate(diagrams):
            svg = flowchart_render.render_svg(diagram, "light", index=index)
            _append_diagram_page(document, svg, header=meta if index == 0 else None)

        metadata = dict(document.metadata or {})
        metadata.update({
            "title": str(diagrams[0].get("title") or meta.get("title") or "Editorial Flowchart"),
            "author": str(meta.get("channel") or ""),
            "creator": "YTTranscript",
            "producer": "YTTranscript",
        })
        document.set_metadata(metadata)

        destination.parent.mkdir(parents=True, exist_ok=True)
        handle, temp_name = tempfile.mkstemp(
            dir=destination.parent, prefix=".yt-pdf-", suffix=".pdf"
        )
        os.close(handle)
        temporary_target = Path(temp_name)
        document.save(
            str(temporary_target), deflate=True, deflate_images=True,
            deflate_fonts=True, garbage=4, clean=True,
        )
        if temporary_target.stat().st_size == 0 or not temporary_target.read_bytes().startswith(b"%PDF-"):
            return _warn("PDF render produced an empty or invalid file; kept the Markdown.", log_cb)
        os.replace(temporary_target, destination)
        temporary_target = None
        return PdfExportResult(True, destination, "PDF exported successfully.")
    except Exception as exc:
        return _warn(f"PDF export failed: {exc}; kept the Markdown summary.", log_cb)
    finally:
        document.close()
        if temporary_target is not None:
            try:
                temporary_target.unlink(missing_ok=True)
            except OSError:
                pass


def export_markdown_to_pdf(
    md_path: Path,
    pdf_path: Optional[Path] = None,
    timeout: int = 60,
    log_cb: Optional[Callable[[str], None]] = None,
    repair_fn: Optional[Callable[[str, str], Optional[str]]] = None,
    editorial_mermaid: bool = True,
) -> PdfExportResult:
    """Render a summary ``.md`` to PDF in-process; never harm the ``.md``.

    ``editorial_mermaid=True`` (default) matches the Document Studio: any
    implemented editorial diagram, including a plain legacy ```` ```mermaid ````
    flowchart, is drawn as an offline vector SVG. Pass ``False`` to pin the
    legacy Mermaid-PNG pipeline.
    """
    source = Path(md_path)
    destination = Path(pdf_path) if pdf_path is not None else source.with_suffix(".pdf")
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return _warn(f"PDF export skipped, summary Markdown is intact: {exc}", log_cb)

    if is_flowchart_payload(text):
        diagrams = decode_flowchart_payload(text)
        if diagrams:
            return _export_flowchart_pdf(source, destination, text, diagrams, log_cb)

    archive = _font_archive()

    temporary_target: Path | None = None
    try:
        fetcher = None
        if repair_fn is not None:
            fetcher = lambda src: fetch_mermaid_png(src, repair_fn=repair_fn)
        html, slots = build_html_document(
            _strip_leading_frontmatter(text),
            source,
            archive,
            fetcher=fetcher,
            editorial_mermaid=editorial_mermaid,
        )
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

        if slots:
            _finalise_slots(temporary_target, slots)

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
