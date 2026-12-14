#!/usr/bin/env python3
"""Build the YTTranscript User Guide as standalone HTML and editorial PDF.

The Markdown files in ``docs/`` are the single source of truth. This script
converts each guide to:

* a fully self-contained HTML page - fonts, CSS and every screenshot embedded
  as base64, so the file opens straight from ``file://`` with no folder of
  images next to it; and
* an editorial A4 PDF rendered with PyMuPDF (cover page, table of contents,
  running header and ``Page X / Y`` footer).

All generated files land in ``dist/guide/`` (gitignored).

Usage::

    py -3.12 scripts/build_user_guide.py
    py -3.12 scripts/build_user_guide.py --lang id --format html
"""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import mimetypes
import re
from pathlib import Path

import markdown

try:  # PyMuPDF ships as ``pymupdf``; ``fitz`` is the legacy alias.
    import pymupdf as fitz
except ImportError:  # pragma: no cover - old installs
    import fitz  # type: ignore[no-redef]

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SCREENSHOTS = DOCS / "screenshots"
OUT_DIR = ROOT / "dist" / "guide"
WEB_FONTS = ROOT / "frontend" / "src" / "assets" / "fonts"
PDF_FONTS = ROOT / "assets" / "fonts"
UI_BRIDGE_SOURCE = ROOT / "src" / "ui_bridge.py"
FRONTEND_PACKAGE = ROOT / "frontend" / "package.json"

_BRIDGE_VERSION_RE = re.compile(r'^\s*VERSION\s*=\s*"([^"]+)"', re.M)


def resolve_app_version() -> str:
    """Return the app version from ``UiBridge.VERSION`` (single source of truth).

    Falls back to ``frontend/package.json`` when the bridge source is not
    readable, and raises a clear error when neither source yields a version.
    """
    try:
        match = _BRIDGE_VERSION_RE.search(UI_BRIDGE_SOURCE.read_text(encoding="utf-8"))
    except OSError:
        match = None
    if match:
        return match.group(1)
    try:
        return str(json.loads(FRONTEND_PACKAGE.read_text(encoding="utf-8"))["version"])
    except (OSError, ValueError, KeyError) as exc:
        raise RuntimeError(
            f"Cannot resolve the app version from {UI_BRIDGE_SOURCE} or {FRONTEND_PACKAGE}"
        ) from exc

LANGS = {
    "en": {
        "file": "USER_GUIDE.md",
        "stem": "YTTranscript-User-Guide-EN",
        "title": "YTTranscript User Guide",
        "badge": "English edition",
        "lede": (
            "Every workflow in one place - from your first YouTube link to an "
            "exported, cited document. Written for the shipped interface."
        ),
        "description": (
            "Task-oriented YTTranscript user guide: YouTube transcripts, AI "
            "summaries, meeting recording, offline Whisper, diagrams and exports."
        ),
    },
    "id": {
        "file": "USER_GUIDE.id.md",
        "stem": "YTTranscript-User-Guide-ID",
        "title": "Panduan Pengguna YTTranscript",
        "badge": "Edisi Bahasa Indonesia",
        "lede": (
            "Semua alur kerja di satu tempat - dari tautan YouTube pertama sampai "
            "dokumen yang diekspor dan disitasi. Ditulis untuk antarmuka yang dirilis."
        ),
        "description": (
            "Panduan pengguna YTTranscript berbahasa Indonesia: transkrip YouTube, "
            "ringkasan AI, perekaman rapat, Whisper offline, diagram dan ekspor."
        ),
    },
}

# ---------------------------------------------------------------------------
# Markdown -> HTML
# ---------------------------------------------------------------------------


def strip_navigation(md_text: str) -> str:
    """Drop the H1 title, the language switcher and the in-document TOC list.

    The HTML edition has its own cover, language link and sidebar; the PDF has a
    cover and a dedicated contents page. Everything else is kept.
    """
    lines = md_text.splitlines()
    cleaned: list[str] = []
    skipping_contents = False
    for index, line in enumerate(lines):
        if index == 0 and line.startswith("# "):
            continue
        if "(Current)" in line or "(Aktif)" in line:
            continue
        if line.strip() in ("**Contents**", "**Daftar Isi**"):
            skipping_contents = True
            continue
        if skipping_contents:
            if line.strip() == "---":
                skipping_contents = False
            continue
        cleaned.append(line)
    text = "\n".join(cleaned)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def markdown_to_html(md_text: str) -> str:
    """Convert Markdown to HTML with tables, fenced code and heading anchors."""
    converter = markdown.Markdown(
        extensions=["extra", "sane_lists", "toc"],
        extension_configs={"toc": {"permalink": False}},
    )
    return converter.convert(md_text)


_CALLOUT_LABEL_RE = re.compile(r"<p>\s*<strong>([^<]+?)</strong>", re.I)
_BLOCKQUOTE_RE = re.compile(r"<blockquote>(.*?)</blockquote>", re.S)


def classify_callouts(html_text: str) -> str:
    """Tag blockquotes that start with Tip / Note / Warning / Privacy."""
    def replace(match: re.Match[str]) -> str:
        body = match.group(1)
        kind = "note"
        label = _CALLOUT_LABEL_RE.search(body)
        if label:
            word = label.group(1).strip().lower()
            for candidate in ("tip", "warning", "privacy", "note"):
                if word.startswith(candidate):
                    kind = candidate
                    break
        return f'<blockquote class="callout callout-{kind}">{body}</blockquote>'

    return _BLOCKQUOTE_RE.sub(replace, html_text)


def wrap_tables(html_text: str) -> str:
    """Wrap tables in a scroll container for narrow screens."""
    return html_text.replace("<table>", '<div class="table-scroll"><table>').replace(
        "</table>", "</table></div>"
    )


_STANDALONE_IMG_RE = re.compile(r"<p>\s*(<img\b[^>]*?/?>)\s*</p>", re.I | re.S)
_ANY_IMG_RE = re.compile(r"<img\b[^>]*?/?>", re.I)
_IMG_SRC_RE = re.compile(r'\bsrc="([^"]+)"', re.I)
_IMG_ALT_RE = re.compile(r'\balt="([^"]*)"', re.I)


def _resolve_image(src: str, base_dir: Path) -> Path | None:
    if src.startswith(("data:", "http:", "https:")):
        return None
    path = (base_dir / src).resolve()
    return path if path.is_file() else None


def _alt_text(tag: str, fallback: str) -> str:
    match = _IMG_ALT_RE.search(tag)
    return html.escape(html.unescape(match.group(1))) if match else fallback


def embed_screenshots(html_text: str, base_dir: Path) -> str:
    """Inline local screenshots as base64 figures (fully self-contained HTML)."""
    def figure(match: re.Match[str]) -> str:
        tag = match.group(1)
        src_match = _IMG_SRC_RE.search(tag)
        if not src_match:
            return match.group(0)
        path = _resolve_image(src_match.group(1), base_dir)
        if path is None:
            return match.group(0)
        alt = _alt_text(tag, path.stem)
        mime = mimetypes.guess_type(path.name)[0] or "image/png"
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        return (
            f'<figure class="shot" id="shot-{html.escape(path.stem)}">'
            f'<img src="data:{mime};base64,{data}" alt="{alt}" loading="lazy"'
            f' tabindex="0" role="button" aria-label="{alt}">'
            f"<figcaption>{alt}</figcaption></figure>"
        )

    html_text = _STANDALONE_IMG_RE.sub(figure, html_text)

    def inline(match: re.Match[str]) -> str:
        tag = match.group(0)
        src_match = _IMG_SRC_RE.search(tag)
        if not src_match:
            return tag
        path = _resolve_image(src_match.group(1), base_dir)
        if path is None:
            return tag
        mime = mimetypes.guess_type(path.name)[0] or "image/png"
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        return tag.replace(src_match.group(0), f'src="data:{mime};base64,{data}"')

    return _ANY_IMG_RE.sub(inline, html_text)


def archive_screenshots(html_text: str, base_dir: Path, archive: "fitz.Archive") -> str:
    """Copy local screenshots into the Story archive and keep image+caption together."""
    counter = [0]

    def figure(match: re.Match[str]) -> str:
        tag = match.group(1)
        src_match = _IMG_SRC_RE.search(tag)
        if not src_match:
            return match.group(0)
        path = _resolve_image(src_match.group(1), base_dir)
        if path is None:
            return match.group(0)
        counter[0] += 1
        name = f"shot-{counter[0]:02d}{path.suffix.lower()}"
        archive.add(path.read_bytes(), name)
        alt = _alt_text(tag, "")
        caption = f'<p class="figcap">{alt}</p>' if alt else ""
        # A one-cell table is an unsplittable Story block: the image can never be
        # clipped at a page boundary and its caption stays with it.
        return (
            '<table class="figure-slot"><tr><td>'
            f'<img src="{name}" alt="{alt}">{caption}'
            "</td></tr></table>"
        )

    return _STANDALONE_IMG_RE.sub(figure, html_text)


_HEADING_RE = re.compile(r'<h([23])\s+id="([^"]+)"[^>]*>(.*?)</h\1>', re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")


def extract_toc(html_text: str) -> list[tuple[int, str, str]]:
    """Return ``(level, anchor, text)`` for every H2/H3 in document order."""
    items = []
    for level, anchor, inner in _HEADING_RE.findall(html_text):
        text = html.unescape(_TAG_RE.sub("", inner)).strip()
        items.append((int(level), anchor, text))
    return items


def toc_markup(items: list[tuple[int, str, str]]) -> str:
    return "\n".join(
        f'<a class="toc-link toc-h{level}" href="#{html.escape(anchor)}">'
        f"{html.escape(text)}</a>"
        for level, anchor, text in items
    )


# ---------------------------------------------------------------------------
# Standalone HTML
# ---------------------------------------------------------------------------

HTML_CSS = r"""
*, *::before, *::after { box-sizing: border-box; }
:root {
  color-scheme: dark;
  --canvas: #121113;
  --surface: #19181b;
  --card: #232225;
  --text: #eeeef0;
  --muted: #b5b2bc;
  --accent: #e54d2e;
  --accent-soft: #ff977d;
  --border: rgba(238, 238, 240, .10);
  --shadow: 0 18px 50px rgba(0, 0, 0, .35);
  --sidebar-w: 300px;
}
html[data-theme="light"] {
  color-scheme: light;
  --canvas: #fcfcfc;
  --surface: #ffffff;
  --card: #f4f3f5;
  --text: #1f1d24;
  --muted: #5c5866;
  --accent: #d43f21;
  --accent-soft: #b53517;
  --border: rgba(31, 29, 36, .12);
  --shadow: 0 18px 50px rgba(31, 29, 36, .10);
}
html { scroll-behavior: smooth; }
body {
  margin: 0; background: var(--canvas); color: var(--text);
  font-family: 'Fog Sans', 'Segoe UI', system-ui, sans-serif;
  font-size: 16px; line-height: 1.7; -webkit-font-smoothing: antialiased;
}
.skip-link {
  position: absolute; left: -999px; top: 8px; z-index: 200;
  background: var(--accent); color: #fff; padding: 8px 14px; border-radius: 8px;
}
.skip-link:focus { left: 8px; }
.layout { display: grid; grid-template-columns: var(--sidebar-w) minmax(0, 1fr); }
.sidebar {
  position: sticky; top: 0; height: 100vh; overflow-y: auto;
  display: flex; flex-direction: column; gap: 14px;
  padding: 22px 18px 18px; background: var(--surface);
  border-right: 1px solid var(--border);
}
.sidebar-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.brand { display: flex; align-items: center; gap: 10px; text-decoration: none; color: var(--text); }
.brand-mark {
  width: 34px; height: 34px; border-radius: 10px; background: var(--accent);
  color: #fff; display: grid; place-items: center; flex: none;
  font-family: 'Doppio One', sans-serif; font-size: 13px; letter-spacing: .02em;
}
.brand strong { display: block; font-family: 'Doppio One', sans-serif; font-weight: 400; font-size: 15px; line-height: 1.2; }
.brand small { display: block; color: var(--muted); font-size: 11px; letter-spacing: .02em; }
.icon-btn {
  border: 1px solid var(--border); background: var(--card); color: var(--muted);
  border-radius: 999px; padding: 6px 11px; font: inherit; font-size: 12px;
  cursor: pointer; white-space: nowrap;
}
.icon-btn:hover { color: var(--text); border-color: var(--accent); }
.search input {
  width: 100%; padding: 9px 12px; border-radius: 9px;
  border: 1px solid var(--border); background: var(--card); color: var(--text);
  font: inherit; font-size: 13.5px;
}
.search input:focus { outline: 2px solid var(--accent); outline-offset: 1px; }
.toc { display: flex; flex-direction: column; gap: 1px; overflow-y: auto; min-height: 0; }
.toc-link {
  display: block; padding: 5px 9px; border-radius: 7px;
  color: var(--muted); text-decoration: none; font-size: 13.5px; line-height: 1.35;
}
.toc-link:hover { color: var(--text); background: var(--card); }
.toc-link.active { color: var(--accent-soft); background: var(--card); font-weight: 600; }
.toc-h3 { padding-left: 20px; font-size: 12.5px; }
.toc-h3::before { content: "· "; color: var(--accent); }
.sidebar-foot {
  margin-top: auto; padding-top: 12px; border-top: 1px solid var(--border);
  display: flex; justify-content: space-between; gap: 8px;
  font-size: 11.5px; color: var(--muted);
}
.sidebar-foot a { color: var(--accent-soft); text-decoration: none; }
.sidebar-foot a:hover { text-decoration: underline; }
main { min-width: 0; padding: 0 48px 96px; }
.cover, .doc { max-width: 820px; margin: 0 auto; }
.cover { padding: 68px 0 26px; }
.eyebrow {
  margin: 0; font-family: 'JetBrains Mono', monospace; font-size: 11px;
  letter-spacing: .16em; text-transform: uppercase; color: var(--accent-soft);
}
h1 {
  font-family: 'Doppio One', sans-serif; font-weight: 400;
  font-size: clamp(34px, 5vw, 52px); line-height: 1.08;
  margin: 12px 0 16px; letter-spacing: -.01em;
}
.lede { font-size: 19px; line-height: 1.55; color: var(--muted); max-width: 60ch; margin: 0 0 20px; }
.meta-row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 22px; }
.badge {
  border: 1px solid var(--border); border-radius: 999px; padding: 4px 12px;
  font-size: 12px; color: var(--muted); background: var(--card);
}
.badge-accent { color: var(--accent-soft); border-color: var(--accent); background: transparent; }
.btn {
  border: 1px solid var(--border); background: var(--card); color: var(--text);
  border-radius: 9px; padding: 10px 18px; font: inherit; font-size: 14px; cursor: pointer;
}
.btn-primary { background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 600; }
.btn:hover { filter: brightness(1.08); }
.doc h2 {
  font-family: 'Doppio One', sans-serif; font-weight: 400; font-size: 29px;
  line-height: 1.2; margin: 62px 0 10px; padding-top: 22px;
  border-top: 1px solid var(--border); scroll-margin-top: 20px;
}
.doc h3 { font-size: 20px; line-height: 1.3; margin: 34px 0 8px; scroll-margin-top: 20px; }
.doc h2 + h3 { margin-top: 10px; }
.doc p { margin: 0 0 14px; }
.doc a { color: var(--accent-soft); text-decoration: underline; text-underline-offset: 3px; }
.doc ul, .doc ol { margin: 0 0 16px; padding-left: 24px; }
.doc li { margin-bottom: 6px; }
.doc li > ul, .doc li > ol { margin-top: 6px; }
.doc code {
  font-family: 'JetBrains Mono', monospace; font-size: .84em;
  background: var(--card); border: 1px solid var(--border);
  border-radius: 5px; padding: 1px 5px;
}
.doc pre {
  background: var(--card); border: 1px solid var(--border);
  border-radius: 12px; padding: 16px 18px; overflow-x: auto; line-height: 1.55;
}
.doc pre code { background: none; border: 0; padding: 0; font-size: .82em; }
.doc blockquote {
  margin: 20px 0; padding: 14px 18px; background: var(--card);
  border-left: 3px solid var(--accent); border-radius: 0 10px 10px 0;
}
.callout-tip { border-left-color: #4cc38a !important; }
.callout-note { border-left-color: #7c9cff !important; }
.callout-warning { border-left-color: #f2b84b !important; }
.callout-privacy { border-left-color: var(--accent) !important; }
.doc blockquote p:last-child { margin-bottom: 0; }
.table-scroll { overflow-x: auto; margin: 18px 0 22px; border: 1px solid var(--border); border-radius: 12px; }
.doc table { border-collapse: collapse; width: 100%; font-size: 14.5px; }
.doc th, .doc td { text-align: left; padding: 10px 14px; border-bottom: 1px solid var(--border); vertical-align: top; }
.doc th {
  background: var(--card); color: var(--muted); font-size: 12px;
  text-transform: uppercase; letter-spacing: .06em;
}
.doc tr:last-child td { border-bottom: 0; }
.doc hr { border: 0; border-top: 1px solid var(--border); margin: 34px 0; }
.shot {
  margin: 26px 0; background: var(--surface); border: 1px solid var(--border);
  border-radius: 14px; overflow: hidden; box-shadow: var(--shadow);
}
.shot img { display: block; width: 100%; height: auto; cursor: zoom-in; }
.shot img:focus-visible { outline: 3px solid var(--accent); outline-offset: -3px; }
.shot figcaption { padding: 10px 16px 12px; color: var(--muted); font-size: 13px; border-top: 1px solid var(--border); }
.lightbox {
  position: fixed; inset: 0; z-index: 100; display: grid; place-items: center;
  padding: 40px; background: rgba(8, 7, 9, .88); backdrop-filter: blur(6px);
}
.lightbox[hidden] { display: none; }
.lightbox figure { margin: 0; max-width: min(1200px, 92vw); }
.lightbox img { max-width: 100%; max-height: 82vh; border-radius: 10px; box-shadow: 0 30px 80px rgba(0, 0, 0, .55); }
.lightbox figcaption { color: #cfccd6; margin-top: 12px; font-size: 13px; text-align: center; }
.lightbox-close {
  position: absolute; top: 16px; right: 20px; width: 40px; height: 40px;
  border-radius: 999px; border: 1px solid rgba(255, 255, 255, .25);
  background: rgba(255, 255, 255, .08); color: #fff; font-size: 22px;
  line-height: 1; cursor: pointer;
}
body.locked { overflow: hidden; }
@media (max-width: 900px) {
  .layout { display: block; }
  .sidebar { position: static; height: auto; max-height: 60vh; border-right: 0; border-bottom: 1px solid var(--border); }
  main { padding: 0 20px 64px; }
  .cover { padding-top: 40px; }
}
@media print {
  html[data-theme] {
    color-scheme: light;
    --canvas: #fff; --surface: #fff; --card: #f6f5f7;
    --text: #1f1d24; --muted: #55515d; --border: #dcd9df; --shadow: none;
    --accent-soft: #b53517;
  }
  .sidebar, .lightbox, .cover-actions, .skip-link { display: none !important; }
  .layout { display: block; }
  main { padding: 0; }
  .cover, .doc { max-width: none; }
  .shot, table, blockquote, pre { break-inside: avoid; }
  h2, h3 { break-after: avoid; }
  .doc h2 { break-before: page; }
  a { color: inherit; text-decoration: none; }
}
"""

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="__LANG__" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<meta name="description" content="__DESCRIPTION__">
<style>
__FONTS__

__CSS__
</style>
</head>
<body>
<a class="skip-link" href="#content">Skip to content</a>
<div class="layout">
  <aside class="sidebar">
    <div class="sidebar-head">
      <a class="brand" href="#top">
        <span class="brand-mark" aria-hidden="true">YT</span>
        <span><strong>YTTranscript</strong><small>User Guide · v__VERSION__</small></span>
      </a>
      <button id="theme-toggle" class="icon-btn" type="button" aria-pressed="true">Light mode</button>
    </div>
    <div class="search">
      <input id="toc-search" type="search" placeholder="Filter chapters…" aria-label="Filter chapters">
    </div>
    <nav class="toc" aria-label="Table of contents">
__TOC__
    </nav>
    <div class="sidebar-foot">
      <a href="__OTHER_HREF__">__OTHER_LABEL__</a>
      <span>v__VERSION__ · Windows</span>
    </div>
  </aside>
  <main id="content">
    <header class="cover" id="top">
      <p class="eyebrow">YTTranscript · User Guide · v__VERSION__</p>
      <h1>__TITLE__</h1>
      <p class="lede">__LEDE__</p>
      <div class="meta-row">
        <span class="badge badge-accent">__BADGE__</span>
        <span class="badge">Windows 10/11</span>
        <span class="badge">Portable</span>
      </div>
      <div class="cover-actions">
        <button id="print-btn" class="btn btn-primary" type="button">Print / Save PDF</button>
      </div>
    </header>
    <article class="doc">
__BODY__
    </article>
  </main>
</div>
<div id="lightbox" class="lightbox" role="dialog" aria-modal="true" aria-label="Screenshot preview" hidden>
  <button class="lightbox-close" type="button" aria-label="Close preview">×</button>
  <figure><img alt=""><figcaption></figcaption></figure>
</div>
<script>
(function () {
  var root = document.documentElement;
  var toggle = document.getElementById('theme-toggle');
  var stored = null;
  try { stored = localStorage.getItem('yt-guide-theme'); } catch (e) {}
  if (stored === 'light' || stored === 'dark') { root.dataset.theme = stored; }
  function syncTheme() {
    var dark = root.dataset.theme !== 'light';
    toggle.textContent = dark ? 'Light mode' : 'Dark mode';
    toggle.setAttribute('aria-pressed', String(!dark));
  }
  syncTheme();
  toggle.addEventListener('click', function () {
    root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
    try { localStorage.setItem('yt-guide-theme', root.dataset.theme); } catch (e) {}
    syncTheme();
  });

  var search = document.getElementById('toc-search');
  var links = Array.prototype.slice.call(document.querySelectorAll('.toc-link'));
  search.addEventListener('input', function () {
    var query = search.value.trim().toLowerCase();
    links.forEach(function (link) {
      link.hidden = Boolean(query) && link.textContent.toLowerCase().indexOf(query) === -1;
    });
  });

  var headings = Array.prototype.slice.call(document.querySelectorAll('.doc h2[id], .doc h3[id]'));
  var byId = {};
  links.forEach(function (link) { byId[link.getAttribute('href').slice(1)] = link; });
  var active = null;
  if ('IntersectionObserver' in window) {
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) { return; }
        var link = byId[entry.target.id];
        if (!link || link === active) { return; }
        if (active) { active.classList.remove('active'); }
        active = link;
        active.classList.add('active');
        active.scrollIntoView({ block: 'nearest' });
      });
    }, { rootMargin: '0px 0px -70% 0px' });
    headings.forEach(function (heading) { observer.observe(heading); });
  }

  var lightbox = document.getElementById('lightbox');
  var lightboxImg = lightbox.querySelector('img');
  var lightboxCap = lightbox.querySelector('figcaption');
  var closeBtn = lightbox.querySelector('.lightbox-close');
  function openLightbox(img) {
    lightboxImg.src = img.src;
    lightboxImg.alt = img.alt;
    lightboxCap.textContent = img.alt;
    lightbox.hidden = false;
    document.body.classList.add('locked');
    closeBtn.focus();
  }
  function closeLightbox() {
    lightbox.hidden = true;
    lightboxImg.removeAttribute('src');
    document.body.classList.remove('locked');
  }
  Array.prototype.forEach.call(document.querySelectorAll('.shot img'), function (img) {
    img.addEventListener('click', function () { openLightbox(img); });
    img.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openLightbox(img); }
    });
  });
  lightbox.addEventListener('click', function (event) {
    if (event.target === lightbox || event.target === closeBtn) { closeLightbox(); }
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && !lightbox.hidden) { closeLightbox(); }
  });

  document.getElementById('print-btn').addEventListener('click', function () { window.print(); });
})();
</script>
</body>
</html>
"""


def _font_face(family: str, path: Path, fmt: str) -> str:
    if not path.is_file():
        return ""
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return (
        f"@font-face {{ font-family: '{family}'; font-display: swap; "
        f"src: url(data:font/{fmt};base64,{data}) format('{fmt}'); }}"
    )


def web_fonts_css() -> str:
    """Self-hosted fonts inlined as base64 (Doppio One, Fog Sans, JetBrains Mono)."""
    faces = [
        _font_face("Doppio One", WEB_FONTS / "DoppioOne-Regular.ttf", "truetype"),
        _font_face("Fog Sans", WEB_FONTS / "FogSans-Regular.otf", "opentype"),
        _font_face("JetBrains Mono", WEB_FONTS / "JetBrainsMono-Variable.ttf", "truetype"),
    ]
    return "\n".join(face for face in faces if face)


def render_html_document(body: str, toc: str, lang: str, version: str | None = None) -> str:
    spec = LANGS[lang]
    version = version or resolve_app_version()
    other_lang = "id" if lang == "en" else "en"
    other = LANGS[other_lang]
    replacements = {
        "__LANG__": lang,
        "__VERSION__": html.escape(version),
        "__TITLE__": html.escape(spec["title"]),
        "__DESCRIPTION__": html.escape(spec["description"]),
        "__LEDE__": html.escape(spec["lede"]),
        "__BADGE__": html.escape(spec["badge"]),
        "__FONTS__": web_fonts_css(),
        "__CSS__": HTML_CSS,
        "__TOC__": toc,
        "__BODY__": body,
        "__OTHER_HREF__": f"{other['stem']}.html",
        "__OTHER_LABEL__": "Bahasa Indonesia" if lang == "en" else "English",
    }
    document = HTML_TEMPLATE
    for token, value in replacements.items():
        document = document.replace(token, value)
    return document


def build_html(md_path: Path, out_path: Path, lang: str, version: str | None = None) -> Path:
    """Render one guide to a single-file, fully self-contained HTML page."""
    body = markdown_to_html(strip_navigation(md_path.read_text(encoding="utf-8")))
    body = classify_callouts(body)
    body = wrap_tables(body)
    body = embed_screenshots(body, md_path.parent)
    document = render_html_document(body, toc_markup(extract_toc(body)), lang, version)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(document, encoding="utf-8")
    return out_path


# ---------------------------------------------------------------------------
# Editorial PDF
# ---------------------------------------------------------------------------

PAGE_W, PAGE_H = 595.28, 841.89  # A4 portrait, points
MARGIN_X = 54.0
TOP_MARGIN = 58.0
BOTTOM_MARGIN = 56.0
MEDIABOX = fitz.Rect(0, 0, PAGE_W, PAGE_H)
CONTENT = fitz.Rect(MARGIN_X, TOP_MARGIN, PAGE_W - MARGIN_X, PAGE_H - BOTTOM_MARGIN)

INK = (0.122, 0.114, 0.141)       # #1f1d24
BODY_INK = (0.141, 0.129, 0.157)  # #242128
MUTED = (0.435, 0.416, 0.467)     # #6f6a77
TOMATO = (0.898, 0.302, 0.180)    # #e54d2e
HAIRLINE = (0.85, 0.83, 0.86)
PAPER = (0.988, 0.988, 0.988)     # #fcfcfc

PDF_FONT_FILES = {
    "body": PDF_FONTS / "Carlito-Regular.ttf",
    "bold": PDF_FONTS / "Carlito-Bold.ttf",
    "italic": PDF_FONTS / "Carlito-Italic.ttf",
    "display": PDF_FONTS / "HostGrotesk-Variable.ttf",
    "mono": PDF_FONTS / "JetBrainsMono-Variable.ttf",
}

PDF_CSS = r"""
@font-face { font-family: 'Carlito'; src: url(Carlito-Regular.ttf); font-weight: normal; font-style: normal; }
@font-face { font-family: 'Carlito'; src: url(Carlito-Bold.ttf); font-weight: bold; font-style: normal; }
@font-face { font-family: 'Carlito'; src: url(Carlito-Italic.ttf); font-weight: normal; font-style: italic; }
@font-face { font-family: 'Carlito'; src: url(Carlito-BoldItalic.ttf); font-weight: bold; font-style: italic; }
@font-face { font-family: 'Host Grotesk'; src: url(HostGrotesk-Variable.ttf); }
@font-face { font-family: 'JetBrains Mono'; src: url(JetBrainsMono-Variable.ttf); }
* { box-sizing: border-box; }
body {
  font-family: 'Carlito', 'Segoe UI', sans-serif; font-size: 10pt; line-height: 1.48;
  color: #242128; margin: 0;
}
h1 {
  font-family: 'Host Grotesk'; font-size: 21pt; color: #1f1d24;
  border-bottom: 1.5pt solid #e54d2e; padding-bottom: 5pt; margin: 0 0 12pt;
}
h2 {
  font-family: 'Host Grotesk'; font-size: 16pt; color: #1f1d24;
  margin: 0 0 8pt; page-break-before: always; break-before: page;
}
h3 {
  font-family: 'Host Grotesk'; font-size: 11.5pt; color: #2b2730;
  margin: 13pt 0 4pt; break-after: avoid; page-break-after: avoid;
}
p { margin: 0 0 7pt; }
ul, ol { margin: 3pt 0 9pt; padding-left: 16pt; }
li { margin-bottom: 3pt; }
a { color: #b53517; text-decoration: none; }
blockquote {
  margin: 9pt 0; padding: 6pt 10pt; background: #faf1ee;
  border-left: 3pt solid #e54d2e; break-inside: avoid; page-break-inside: avoid;
}
blockquote p { margin: 0 0 3pt; }
blockquote p:last-child { margin: 0; }
table { width: 100%; border-collapse: collapse; margin: 8pt 0 11pt; font-size: 9pt; }
th, td { border: 0.6pt solid #ddd8de; padding: 5pt 7pt; text-align: left; vertical-align: top; }
th { background: #f4f2f4; font-weight: bold; }
code, pre { font-family: 'JetBrains Mono', monospace; font-size: 8.4pt; }
code { background: #f4f2f4; padding: 0 3pt; }
pre {
  background: #f7f5f8; border: 0.6pt solid #e3dfe6; padding: 7pt 9pt;
  white-space: pre-wrap; word-break: break-word; break-inside: avoid;
}
pre code { background: none; padding: 0; }
hr { display: none; }
.figure-slot {
  border: none; border-collapse: collapse; width: 100%; margin: 8pt 0 10pt;
  break-inside: avoid; page-break-inside: avoid;
}
.figure-slot td { border: none; padding: 0; }
.figure-slot img { max-width: 100%; display: block; margin: 0 auto; }
.figcap {
  font-size: 8pt; color: #6f6a77; font-style: italic;
  text-align: center; margin: 3pt 0 0;
}
"""


def _pdf_archive() -> "fitz.Archive":
    """Bundle the offline fonts used by the PDF Story."""
    archive = fitz.Archive()
    for name in (
        "Carlito-Regular.ttf",
        "Carlito-Bold.ttf",
        "Carlito-Italic.ttf",
        "Carlito-BoldItalic.ttf",
        "HostGrotesk-Variable.ttf",
        "JetBrainsMono-Variable.ttf",
    ):
        path = PDF_FONTS / name
        if path.is_file():
            archive.add(path.read_bytes(), name)
    return archive


def _text(page: "fitz.Page", x: float, y: float, text: str, *,
          size: float = 10, font: str = "body", color: tuple[float, float, float] = BODY_INK) -> None:
    page.insert_text(
        (x, y), text, fontsize=size, fontname=font,
        fontfile=str(PDF_FONT_FILES[font]), color=color,
    )


def _text_width(text: str, size: float, font: str = "body") -> float:
    return fitz.Font(fontfile=str(PDF_FONT_FILES[font])).text_length(text, size)


def _text_box(page: "fitz.Page", rect: "fitz.Rect", text: str, *,
              size: float = 10, font: str = "body",
              color: tuple[float, float, float] = BODY_INK,
              lineheight: float = 1.3) -> None:
    page.insert_textbox(
        rect, text, fontsize=size, fontname=font,
        fontfile=str(PDF_FONT_FILES[font]), color=color, lineheight=lineheight,
    )


def _draw_cover(page: "fitz.Page", lang: str, version: str) -> None:
    page.draw_rect(fitz.Rect(0, 0, PAGE_W, 12), color=None, fill=TOMATO)
    _text(page, MARGIN_X, 68, f"YTTRANSCRIPT  ·  USER GUIDE  ·  V{version}",
          size=8.5, font="mono", color=TOMATO)

    title = "YTTranscript User Guide" if lang == "en" else "Panduan Pengguna YTTranscript"
    _text_box(page, fitz.Rect(MARGIN_X, 88, PAGE_W - MARGIN_X, 214), title,
              size=33, font="display", color=INK, lineheight=1.05)

    subtitle = (
        "Portable YouTube transcripts, AI summaries, meeting recording, "
        "offline transcription and editorial document export."
        if lang == "en"
        else "Transkrip YouTube portabel, ringkasan AI, perekaman rapat, "
        "transkripsi offline dan ekspor dokumen editorial."
    )
    _text_box(page, fitz.Rect(MARGIN_X, 226, PAGE_W - MARGIN_X, 276), subtitle,
              size=12.5, color=MUTED, lineheight=1.35)

    page.draw_line(fitz.Point(MARGIN_X, 296), fitz.Point(PAGE_W - MARGIN_X, 296),
                   color=HAIRLINE, width=0.7)

    hero = SCREENSHOTS / "01-new-batch-dark.png"
    if hero.is_file():
        image_rect = fitz.Rect(MARGIN_X, 314, PAGE_W - MARGIN_X, 314 + (PAGE_W - 2 * MARGIN_X) * 1230 / 1920)
        page.insert_image(image_rect, filename=str(hero))
        page.draw_rect(image_rect, color=HAIRLINE, width=0.7)

    lines = (
        [
            "14 chapters · setup, every workflow, exports, privacy and troubleshooting",
            f"17 screenshots of the shipped v{version} interface",
            "Full English and Bahasa Indonesia editions",
        ]
        if lang == "en"
        else [
            "14 bab · persiapan, setiap alur kerja, ekspor, privasi dan troubleshooting",
            f"17 tangkapan layar antarmuka v{version} yang dirilis",
            "Edisi lengkap Bahasa Inggris dan Bahasa Indonesia",
        ]
    )
    top = 660
    _text(page, MARGIN_X, top, "INSIDE THIS GUIDE" if lang == "en" else "ISI PANDUAN",
          size=8.5, font="mono", color=TOMATO)
    for offset, line in enumerate(lines, 1):
        y = top + 22 * offset
        page.draw_rect(fitz.Rect(MARGIN_X, y - 6, MARGIN_X + 3, y - 3), color=None, fill=TOMATO)
        _text(page, MARGIN_X + 12, y, line, size=10.5, color=BODY_INK)

    footer = "Portable · Windows 10/11 · English edition" if lang == "en" else "Portabel · Windows 10/11 · Edisi Bahasa Indonesia"
    _text(page, MARGIN_X, PAGE_H - 34, footer, size=8.5, color=MUTED)
    page.draw_line(fitz.Point(MARGIN_X, PAGE_H - 48), fitz.Point(PAGE_W - MARGIN_X, PAGE_H - 48),
                   color=HAIRLINE, width=0.7)


def _draw_toc(page: "fitz.Page", chapters: list[str], lang: str) -> None:
    _text(page, MARGIN_X, 84, "Contents" if lang == "en" else "Daftar Isi",
          size=26, font="display", color=INK)
    page.draw_line(fitz.Point(MARGIN_X, 100), fitz.Point(PAGE_W - MARGIN_X, 100),
                   color=TOMATO, width=1.2)
    y = 140
    for index, chapter in enumerate(chapters, 1):
        _text(page, MARGIN_X, y, f"{index:02d}", size=9.5, font="mono", color=TOMATO)
        _text_box(page, fitz.Rect(MARGIN_X + 30, y - 11, PAGE_W - MARGIN_X, y + 16),
                  chapter, size=11.5, color=BODY_INK)
        y += 30
    note = (
        "Every chapter embeds the shipped interface screenshots. "
        "The Markdown source of this guide lives in docs/."
        if lang == "en"
        else "Setiap bab memuat tangkapan layar antarmuka yang dirilis. "
        "Sumber Markdown panduan ini ada di docs/."
    )
    _text_box(page, fitz.Rect(MARGIN_X, PAGE_H - 120, PAGE_W - MARGIN_X, PAGE_H - 70),
              note, size=9.5, color=MUTED, lineheight=1.35)


def _draw_running_marks(page: "fitz.Page", lang: str, number: int, total: int,
                        version: str) -> None:
    header = (
        f"YTTranscript User Guide  ·  v{version}"
        if lang == "en"
        else f"Panduan Pengguna YTTranscript  ·  v{version}"
    )
    _text(page, MARGIN_X, 34, header, size=7.5, color=MUTED)
    edition = "English" if lang == "en" else "Bahasa Indonesia"
    _text(page, PAGE_W - MARGIN_X - _text_width(edition, 7.5), 34, edition, size=7.5, color=MUTED)
    page.draw_line(fitz.Point(MARGIN_X, 41), fitz.Point(PAGE_W - MARGIN_X, 41),
                   color=HAIRLINE, width=0.5)

    footer = f"Page {number} / {total}"
    _text(page, (PAGE_W - _text_width(footer, 8)) / 2, PAGE_H - 30, footer, size=8, color=MUTED)


_LIGATURE_CMAP_FIXES = {
    "<fb00>": "<00660066>",        # ff
    "<fb01>": "<00660069>",        # fi
    "<fb02>": "<0066006c>",        # fl
    "<fb03>": "<006600660069>",    # ffi
    "<fb04>": "<00660066006c>",    # ffl
}


def _repair_ligature_extraction(document: "fitz.Document") -> None:
    """Map shaped ligatures back to plain letters in every ToUnicode CMap.

    MuPDF's Story engine always applies standard ligatures (fi, fl, ffi...) and
    ignores ``font-variant-ligatures``. Visually that is fine, but copy/search
    would yield U+FB01 instead of "fi". Rewriting the ``bfchar`` destinations
    keeps the rendered glyphs untouched while text extraction returns the real
    letters.
    """
    for xref in range(1, document.xref_length()):
        try:
            kind, value = document.xref_get_key(xref, "ToUnicode")
        except Exception:  # pragma: no cover - defensive for odd xrefs
            continue
        if kind != "xref":
            continue
        cmap_xref = int(value.split()[0])
        cmap = document.xref_stream(cmap_xref).decode("latin-1")

        def fix_block(match: re.Match[str]) -> str:
            block = match.group(1)
            for ligature, plain in _LIGATURE_CMAP_FIXES.items():
                block = block.replace(ligature, plain)
            return "beginbfchar" + block + "endbfchar"

        fixed = re.sub(r"beginbfchar(.*?)endbfchar", fix_block, cmap, flags=re.S)
        if fixed != cmap:
            document.update_stream(cmap_xref, fixed.encode("latin-1"))


def _render_story(html_text: str, archive: "fitz.Archive") -> bytes:
    story = fitz.Story(html=html_text, user_css=PDF_CSS, archive=archive, em=10)
    buffer = io.BytesIO()
    writer = fitz.DocumentWriter(buffer)
    more = True
    while more:
        device = writer.begin_page(MEDIABOX)
        more, _filled = story.place(CONTENT)
        story.draw(device)
        writer.end_page()
    writer.close()
    del writer  # release the buffer before reading it back
    return buffer.getvalue()


def _compose_pdf(content_pdf: bytes, lang: str, chapters: list[str], version: str) -> bytes:
    document = fitz.open()
    _draw_cover(document.new_page(width=PAGE_W, height=PAGE_H), lang, version)
    _draw_toc(document.new_page(width=PAGE_W, height=PAGE_H), chapters, lang)

    content = fitz.open("pdf", content_pdf)
    document.insert_pdf(content)
    content.close()

    total = document.page_count - 1  # the cover is not numbered
    for index in range(1, document.page_count):
        _draw_running_marks(document[index], lang, index, total, version)

    _repair_ligature_extraction(document)

    spec = LANGS[lang]
    document.set_metadata({
        "title": f"{spec['title']} · v{version}",
        "author": "YTTranscript",
        "subject": spec["description"],
        "keywords": "YTTranscript, user guide, Windows, portable, YouTube, Whisper, AI summary",
        "creator": "scripts/build_user_guide.py",
    })
    buffer = io.BytesIO()
    document.save(buffer, garbage=3, deflate=True)
    document.close()
    return buffer.getvalue()


def build_pdf(md_path: Path, out_path: Path, lang: str, version: str | None = None) -> Path:
    """Render one guide to an editorial A4 PDF with cover, TOC and page numbers."""
    version = version or resolve_app_version()
    body = markdown_to_html(strip_navigation(md_path.read_text(encoding="utf-8")))
    body = classify_callouts(body)
    chapters = [
        re.sub(r"^\d+\.\s*", "", text)
        for level, _anchor, text in extract_toc(body)
        if level == 2
    ]
    archive = _pdf_archive()
    body = archive_screenshots(body, md_path.parent, archive)
    content_pdf = _render_story(f"<html><body>{body}</body></html>", archive)
    pdf_bytes = _compose_pdf(content_pdf, lang, chapters, version)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(pdf_bytes)
    return out_path


def build_all_guides(
    output_dir: Path = OUT_DIR,
    langs: list[str] | tuple[str, ...] | None = None,
    formats: list[str] | tuple[str, ...] | None = None,
    version: str | None = None,
) -> list[Path]:
    """Build the requested guide editions and return the written paths.

    Defaults to both languages and both formats: the four files
    ``YTTranscript-User-Guide-{EN,ID}.{html,pdf}`` in ``output_dir``.
    """
    version = version or resolve_app_version()
    outputs: list[Path] = []
    for lang in langs or ("en", "id"):
        spec = LANGS[lang]
        md_path = DOCS / spec["file"]
        if not formats or "html" in formats:
            outputs.append(build_html(md_path, output_dir / f"{spec['stem']}.html", lang, version))
        if not formats or "pdf" in formats:
            outputs.append(build_pdf(md_path, output_dir / f"{spec['stem']}.pdf", lang, version))
    return outputs


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build the YTTranscript User Guide as standalone HTML and editorial PDF."
    )
    parser.add_argument("--lang", choices=sorted(LANGS), action="append",
                        help="language edition to build (repeatable; default: both)")
    parser.add_argument("--format", choices=("html", "pdf"), action="append", dest="formats",
                        help="output format (repeatable; default: both)")
    parser.add_argument("--out", type=Path, default=OUT_DIR,
                        help=f"output folder (default: {OUT_DIR.relative_to(ROOT)})")
    parser.add_argument("--version", default=None,
                        help="override the detected app version (default: UiBridge.VERSION)")
    args = parser.parse_args(argv)

    outputs = build_all_guides(
        output_dir=args.out,
        langs=args.lang,
        formats=args.formats,
        version=args.version,
    )
    for path in outputs:
        print(f"built {path} ({path.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
