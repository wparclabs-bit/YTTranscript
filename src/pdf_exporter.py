"""Stage C — offline, print-ready PDF export for AI summaries.

Markdown is converted to styled HTML with bundled fonts and an offline Mermaid
script, then printed by Windows 11's built-in Edge in headless mode. Every
failure is a graceful ``[WARN]``: the summary Markdown is never modified.
No CDN, no Node, no new browser dependencies.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import markdown

from config_manager import app_root, log_error

MERMAID_RELATIVE = "js/mermaid.min.js"
EDGE_HEADLESS_MODES = ("--headless=new", "--headless")
PDF_WRITE_WAIT_SEC = 3.0
PDF_WRITE_POLL_SEC = 0.1
FONT_FILES = {
    "host": "HostGrotesk-Variable.ttf",
    "carlito": "Carlito-Regular.ttf",
    "carlito_bold": "Carlito-Bold.ttf",
    "carlito_italic": "Carlito-Italic.ttf",
    "carlito_bold_italic": "Carlito-BoldItalic.ttf",
    "mono": "JetBrainsMono-Variable.ttf",
}
IMAGE_SRC_RE = re.compile(r'(<img\b[^>]*\bsrc=")([^"]+)(")', re.IGNORECASE)


@dataclass
class PdfExportResult:
    """Outcome of one PDF export attempt."""

    ok: bool
    pdf_path: Optional[Path]
    message: str


def _bundle_root() -> Path:
    """PyInstaller one-folder bundles keep assets beside the executable."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass)
        if (candidate / "assets").is_dir():
            return candidate
        # onedir builds put assets next to the exe, one level above _MEIPASS.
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


def _font_face(family: str, relative: str, *, weight: str = "normal", style: str = "normal") -> str:
    return (
        f"@font-face {{ font-family: '{family}'; "
        f"src: url('{_asset_path('fonts/' + relative).as_uri()}') format('truetype'); "
        f"font-weight: {weight}; font-style: {style}; }}"
    )


def _css() -> str:
    faces = [
        _font_face("Host Grotesk", FONT_FILES["host"]),
        _font_face("Carlito", FONT_FILES["carlito"]),
        _font_face("Carlito", FONT_FILES["carlito_bold"], weight="bold"),
        _font_face("Carlito", FONT_FILES["carlito_italic"], style="italic"),
        _font_face("Carlito", FONT_FILES["carlito_bold_italic"], weight="bold", style="italic"),
        _font_face("JetBrains Mono", FONT_FILES["mono"]),
    ]
    return "\n".join(faces) + """
@page { size: A4; margin: 16mm 15mm; }
* { box-sizing: border-box; }
html { font-size: 11pt; }
body {
  font-family: 'Carlito', "Segoe UI", "Microsoft YaHei", sans-serif;
  line-height: 1.55; color: #23201b; background: #ffffff;
  margin: 0; word-wrap: break-word; overflow-wrap: anywhere;
}
h1, h2, h3, h4, h5, h6 {
  font-family: 'Host Grotesk', 'Carlito', "Segoe UI", "Microsoft YaHei", sans-serif;
  color: #2b2216; line-height: 1.25; break-after: avoid; page-break-after: avoid;
  margin: 1.4em 0 0.5em;
}
h1 { font-size: 22pt; border-bottom: 2px solid #bda38b; padding-bottom: 0.3em; }
h2 { font-size: 15pt; }
h3 { font-size: 12.5pt; }
p { margin: 0.55em 0; }
a { color: #6b4f2a; text-decoration: none; }
strong { color: #2b2216; }
ul, ol { padding-left: 1.5em; margin: 0.5em 0; }
blockquote {
  border-left: 3px solid #bda38b; background: #faf7f2; margin: 0.8em 0;
  padding: 0.5em 0.9em; break-inside: avoid; page-break-inside: avoid;
}
table {
  border-collapse: collapse; width: 100%; table-layout: fixed;
  margin: 0.9em 0; break-inside: avoid; page-break-inside: avoid;
}
th, td {
  border: 1px solid #d9cfc0; padding: 6px 8px; text-align: left;
  vertical-align: top; word-wrap: break-word; overflow-wrap: anywhere;
}
th { background: #f3ede4; font-weight: 700; }
code, pre, .timestamp {
  font-family: 'JetBrains Mono', Consolas, monospace; font-size: 9.5pt;
}
code { background: #f3ede4; padding: 1px 4px; border-radius: 3px; }
pre {
  background: #f7f3ec; border: 1px solid #e0d6c7; border-radius: 6px;
  padding: 10px 12px; white-space: pre-wrap; word-wrap: break-word;
  break-inside: avoid; page-break-inside: avoid;
}
pre code { background: transparent; padding: 0; }
img.thumbnail, p img { max-width: 100%; height: auto; border-radius: 8px; display: block; margin: 0.8em 0; }
.mermaid {
  margin: 1em 0; text-align: center; break-inside: avoid; page-break-inside: avoid;
  border: 1px solid #e0d6c7; border-radius: 6px; padding: 8px; background: #fff;
}
hr { border: 0; border-top: 1px solid #d9cfc0; margin: 1.4em 0; }
"""


def _rewrite_images(html: str, md_path: Path) -> str:
    """Point existing relative images at absolute file URIs for headless Edge."""
    base = md_path.resolve().parent

    def replace(match: re.Match[str]) -> str:
        src = match.group(2)
        if src.startswith(("file:", "http:", "https:", "data:")):
            return match.group(0)
        candidate = (base / src).resolve()
        if not candidate.is_file():
            return match.group(0)  # missing image stays a harmless broken img
        return match.group(1) + candidate.as_uri() + match.group(3)

    return IMAGE_SRC_RE.sub(replace, html)


MERMAID_BOOT = """
<script>
document.addEventListener('DOMContentLoaded', function () {
  var nodes = document.querySelectorAll('pre > code.language-mermaid');
  if (!nodes.length || !window.mermaid) { return; }
  mermaid.initialize({ startOnLoad: false, theme: 'default',
    securityLevel: 'loose', fontFamily: 'Carlito, "Segoe UI", sans-serif' });
  Array.prototype.forEach.call(nodes, function (node) {
    var pre = node.parentNode;
    var holder = document.createElement('div');
    holder.className = 'mermaid';
    holder.textContent = node.textContent;
    try {
      mermaid.mermaidAPI.render('mermaid-' + Math.random().toString(36).slice(2),
        holder.textContent, function (svg) {
          holder.innerHTML = svg;
          if (pre.parentNode) { pre.parentNode.replaceChild(holder, pre); }
        });
    } catch (error) {
      /* Leave the original styled code block intact for a malformed diagram. */
    }
  });
});
</script>
"""


def render_summary_html(md_path: Path) -> str:
    """Convert a summary ``.md`` into self-contained, print-ready HTML."""
    source = Path(md_path)
    text = source.read_text(encoding="utf-8")
    body = markdown.markdown(
        text,
        extensions=["fenced_code", "tables", "sane_lists", "attr_list"],
        output_format="html5",
    )
    body = _rewrite_images(body, source)

    scripts = ""
    if "language-mermaid" in body:
        script_uri = _asset_path(MERMAID_RELATIVE).as_uri()
        scripts = f'<script src="{script_uri}"></script>\n{MERMAID_BOOT}'

    return (
        "<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<style>\n" + _css() + "\n</style>\n"
        + scripts + "\n</head>\n<body>\n" + body + "\n</body>\n</html>\n"
    )


def find_msedge(override: Path | str | None = None) -> Optional[Path]:
    """Locate Edge: explicit override, PATH, then standard Windows 11 folders."""
    if override is not None:
        candidate = Path(override)
        return candidate if candidate.is_file() else None
    for name in ("msedge", "msedge.exe"):
        located = shutil.which(name)
        if located:
            return Path(located)
    for variable in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        root = os.environ.get(variable)
        if not root:
            continue
        candidate = Path(root) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if candidate.is_file():
            return candidate
    return None


def _warn(message: str, log_cb: Callable[[str], None] | None) -> PdfExportResult:
    """Emit one user-safe warning and a failed result; never raise to the caller."""
    text = message if message.startswith("[WARN]") else "[WARN] " + message
    if log_cb:
        log_cb(text)
    return PdfExportResult(False, None, text)


def export_markdown_to_pdf(
    md_path: Path,
    pdf_path: Optional[Path] = None,
    edge_path: Optional[Path] = None,
    timeout: int = 60,
    log_cb: Optional[Callable[[str], None]] = None,
) -> PdfExportResult:
    """Print a summary ``.md`` to PDF with headless Edge; never harm the ``.md``."""
    source = Path(md_path)
    destination = Path(pdf_path) if pdf_path is not None else source.with_suffix(".pdf")

    try:
        html = render_summary_html(source)
    except (OSError, UnicodeError, ValueError) as exc:
        return _warn(f"PDF export skipped, summary Markdown is intact: {exc}", log_cb)

    edge = find_msedge(edge_path)
    if edge is None:
        return _warn("Microsoft Edge was not found; kept the Markdown summary.", log_cb)

    work_dir = tempfile.mkdtemp(prefix="yttranscript-pdf-")
    # Keep the source stem (spaces and [Tag] brackets included) in the temp
    # HTML name so Path.as_uri() encoding is exercised on real filenames.
    temp_html = Path(work_dir) / f"{source.stem[:80]}.html"
    temp_pdf = Path(work_dir) / "summary.pdf"
    temporary_target = destination.with_name(destination.name + ".tmp")
    options: dict[str, object] = {
        "timeout": timeout,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW

    def diagnostic(text: Any) -> str:
        return " ".join(str(text or "").split())[-400:]

    try:
        temp_html.write_text(html, encoding="utf-8")
        diagnostics: list[str] = []

        for mode in EDGE_HEADLESS_MODES:
            # A brand-new profile per attempt prevents an already-running Edge
            # or Startup Boost from hijacking the headless print into its own
            # window, and leaves no lock behind for the fallback mode. The whole
            # work_dir (profiles included) is removed in the finally block.
            profile = Path(tempfile.mkdtemp(dir=work_dir, prefix="profile-"))
            command = [
                str(edge),
                mode,
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-extensions",
                "--allow-file-access-from-files",
                f"--user-data-dir={profile}",
                "--print-to-pdf-no-header",
            ]
            if "language-mermaid" in html:
                command.append("--virtual-time-budget=6000")
            command.extend([f"--print-to-pdf={temp_pdf}", temp_html.resolve().as_uri()])

            try:
                completed = subprocess.run(command, **options)  # type: ignore[arg-type]
            except subprocess.TimeoutExpired as exc:
                try:
                    log_error("-", f"[WARN] PDF export timed out after {timeout}s: {diagnostic(exc.stderr)}")
                except Exception:
                    pass
                raise

            # Edge can exit before its print child finishes writing the file.
            deadline = time.monotonic() + PDF_WRITE_WAIT_SEC
            while not temp_pdf.is_file() and time.monotonic() < deadline:
                time.sleep(PDF_WRITE_POLL_SEC)
            if temp_pdf.is_file():
                break
            diagnostics.append(
                f"{mode} exit={completed.returncode} stderr={diagnostic(completed.stderr)}"
            )
            temp_pdf.unlink(missing_ok=True)
        else:
            report = " | ".join(diagnostics)
            try:
                log_error("-", f"[WARN] PDF export produced no PDF: {report}")
            except Exception:
                pass
            return _warn(
                f"Microsoft Edge produced no PDF; kept the Markdown summary. Diagnostics: {report}",
                log_cb,
            )

        if temp_pdf.stat().st_size == 0:
            try:
                log_error("-", "[WARN] PDF export produced an empty PDF; kept the Markdown summary.")
            except Exception:
                pass
            return _warn("Microsoft Edge produced an empty PDF; kept the Markdown summary.", log_cb)
        with open(temp_pdf, "rb") as handle:
            if handle.read(5) != b"%PDF-":
                try:
                    log_error("-", "[WARN] PDF export produced an invalid PDF; kept the Markdown summary.")
                except Exception:
                    pass
                return _warn("Microsoft Edge produced an invalid PDF; kept the Markdown summary.", log_cb)

        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(temp_pdf, temporary_target)
        os.replace(temporary_target, destination)
        return PdfExportResult(True, destination, "PDF exported successfully.")
    except subprocess.TimeoutExpired:
        return _warn(f"Microsoft Edge timed out after {timeout}s; kept the Markdown summary.", log_cb)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return _warn(f"PDF export failed: {exc}; kept the Markdown summary.", log_cb)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
        if temporary_target.exists():
            temporary_target.unlink(missing_ok=True)
