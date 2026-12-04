"""Shared editorial drawing primitives for every diagram family.

One visual system, one set of tokens, one MuPDF-safe SVG dialect:

* flat surfaces, hairline 1px borders, no shadows or gradients,
* exactly one accent per diagram (light ``#bf4520`` / dark ``#d97757``),
* explicit ``<polygon>`` arrowheads (never ``<marker>``),
* numeric baselines only (never ``dominant-baseline``),
* no ``<script>``, ``<foreignObject>`` or external references.

``flowchart_render`` re-exports these names, so existing callers keep working.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Sequence
from xml.sax.saxutils import escape

import pymupdf

# ---------------------------------------------------------------------------
# Design tokens
# ---------------------------------------------------------------------------

GRID = 4
MARGIN = 32

TEXT_SAFETY = 1.08
BASELINE_RATIO = 0.82

CORNER_RADIUS = 8.0
MIN_CORNER_RADIUS = 6.0

ARROW_LENGTH = 9.0
ARROW_HALF_WIDTH = 4.5

SERIF_STACK = "'Georgia', 'Times New Roman', serif"
SANS_STACK = "'Host Grotesk', 'Carlito', 'Segoe UI', sans-serif"
MONO_STACK = "'Cascadia Mono', 'Consolas', 'Courier New', monospace"


@dataclass(frozen=True)
class ThemeTokens:
    """The complete editorial palette for one theme."""

    name: str
    paper: str
    surface: str
    ink: str
    muted: str
    accent: str
    focal_fill: str
    hairline: str
    focal_stroke: str
    #: Very light tint used for container bands and muted fills.
    tint: str = "#f0eee8"
    #: Slightly stronger surface used for headers/strips.
    band: str = "#eae6de"


LIGHT = ThemeTokens(
    name="light",
    paper="#f5f5f5",
    surface="#ffffff",
    ink="#2d3142",
    muted="#5b6070",
    accent="#bf4520",
    focal_fill="#fbf3f0",
    hairline="#2d3142",
    focal_stroke="#bf4520",
    tint="#efece6",
    band="#e7e2d9",
)

DARK = ThemeTokens(
    name="dark",
    paper="#1b1917",
    surface="#22201e",
    ink="#f3efea",
    muted="#aba398",
    accent="#d97757",
    focal_fill="#2f2420",
    hairline="#f3efea",
    focal_stroke="#d97757",
    tint="#282522",
    band="#332e29",
)

THEMES = {"light": LIGHT, "dark": DARK}


def theme_tokens(theme: str = "light") -> ThemeTokens:
    """Resolve a theme name (unknown names fall back to light)."""
    if isinstance(theme, ThemeTokens):
        return theme
    return THEMES.get(str(theme or "").lower(), LIGHT)


# ---------------------------------------------------------------------------
# Geometry primitives
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Point:
    x: float
    y: float


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0

    def shrink(self, pad: float) -> "Rect":
        return Rect(self.x + pad, self.y + pad, self.w - 2 * pad, self.h - 2 * pad)

    def inflate(self, pad: float) -> "Rect":
        return Rect(self.x - pad, self.y - pad, self.w + 2 * pad, self.h + 2 * pad)

    def overlaps(self, other: "Rect", gap: float = 0.0) -> bool:
        """True when the two boxes overlap (``gap`` grows ``other`` first)."""
        return not (
            self.right + gap <= other.x
            or other.right + gap <= self.x
            or self.bottom + gap <= other.y
            or other.bottom + gap <= self.y
        )

    def contains_point(self, x: float, y: float, pad: float = 0.0) -> bool:
        return (
            self.x + pad <= x <= self.right - pad
            and self.y + pad <= y <= self.bottom - pad
        )


def segment_hits_rect(a: Point, b: Point, rect: Rect, pad: float = 0.0) -> bool:
    """True when an axis-aligned segment crosses the *interior* of ``rect``."""
    left, right = rect.x + pad, rect.right - pad
    top, bottom = rect.y + pad, rect.bottom - pad
    if left >= right or top >= bottom:
        return False
    if abs(a.y - b.y) < 1e-9:
        if not (top < a.y < bottom):
            return False
        low, high = sorted((a.x, b.x))
        return max(low, left) < min(high, right)
    if abs(a.x - b.x) < 1e-9:
        if not (left < a.x < right):
            return False
        low, high = sorted((a.y, b.y))
        return max(low, top) < min(high, bottom)
    return False


def snap(value: float, grid: int = GRID) -> float:
    return float(round(value / grid) * grid)


def snap_up(value: float, grid: int = GRID) -> float:
    return float(math.ceil(value / grid) * grid)


def fmt(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text if text not in {"", "-0"} else "0"


def svg_escape(value: Any) -> str:
    return escape(str(value), {'"': "&quot;", "'": "&apos;"})


# ---------------------------------------------------------------------------
# Text measurement
# ---------------------------------------------------------------------------


def _carlito_path() -> Path | None:
    """Resolve Carlito exactly like :mod:`pdf_exporter` does for PDF export."""
    try:
        from pdf_exporter import _asset_path  # shared bundled-asset resolution

        candidate = _asset_path("fonts/Carlito-Regular.ttf")
    except Exception:  # pragma: no cover - defensive for partial environments
        candidate = None
    if candidate is not None and Path(candidate).is_file():
        return Path(candidate)
    return None


class TextMeasurer:
    """Width measurement with a safety factor for WebView2/PDF font drift."""

    def __init__(self, safety: float = TEXT_SAFETY) -> None:
        self.safety = safety
        self._fonts: dict[str, Any] = {}
        self._cache: dict[tuple[str, float, str], float] = {}
        carlito = _carlito_path()
        self._fonts["sans"] = self._load(carlito, "helv")
        self._fonts["serif"] = self._load(None, "tiro")
        self._fonts["mono"] = self._load(None, "cour")

    @staticmethod
    def _load(path: Path | None, builtin: str) -> Any:
        if path is not None:
            try:
                return pymupdf.Font(fontfile=str(path))
            except Exception:  # pragma: no cover - defensive
                pass
        try:
            return pymupdf.Font(builtin)
        except Exception:  # pragma: no cover - defensive
            return None

    def width(self, text: str, size: float, family: str = "sans") -> float:
        if not text:
            return 0.0
        key = (family, round(size, 2), text)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        font = self._fonts.get(family) or self._fonts.get("sans")
        if font is None:  # pragma: no cover - defensive
            value = len(text) * size * 0.58 * self.safety
        else:
            value = float(font.text_length(text, fontsize=size)) * self.safety
        self._cache[key] = value
        return value

    def line_height(self, size: float) -> float:
        return size * 1.3

    def truncate(self, text: str, max_width: float, size: float, family: str = "sans") -> str:
        """Ellipsize ``text`` so it fits ``max_width`` in one line."""
        return ellipsize_width(text, max_width, self, size, family)


@lru_cache(maxsize=1)
def default_measurer() -> TextMeasurer:
    return TextMeasurer()


def hard_break(
    word: str, max_width: float, measurer: TextMeasurer, size: float, family: str
) -> list[str]:
    """Split an unbreakable token into the largest fitting prefixes."""
    chunks: list[str] = []
    rest = word
    while rest and measurer.width(rest, size, family) > max_width:
        low, high = 1, len(rest)
        while low < high:
            mid = (low + high + 1) // 2
            if measurer.width(rest[:mid], size, family) <= max_width:
                low = mid
            else:
                high = mid - 1
        chunks.append(rest[:low])
        rest = rest[low:]
    if rest:
        chunks.append(rest)
    return chunks


def ellipsize_width(
    text: str, max_width: float, measurer: TextMeasurer, size: float, family: str
) -> str:
    if measurer.width(text, size, family) <= max_width:
        return text
    ellipsis = "\u2026"
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        candidate = text[:mid].rstrip() + ellipsis
        if measurer.width(candidate, size, family) <= max_width:
            low = mid
        else:
            high = mid - 1
    return text[:low].rstrip() + ellipsis


def wrap_text(
    text: str,
    max_width: float,
    measurer: TextMeasurer,
    size: float,
    family: str,
    max_lines: int,
) -> tuple[list[str], bool]:
    """Greedy word wrap; returns ``(lines, truncated)``."""
    if not text or max_width <= 0:
        return [], bool(text)
    tokens: list[str] = []
    for word in text.split(" "):
        if not word:
            continue
        if measurer.width(word, size, family) > max_width:
            tokens.extend(hard_break(word, max_width, measurer, size, family))
        else:
            tokens.append(word)
    lines: list[str] = []
    current = ""
    for token in tokens:
        candidate = token if not current else f"{current} {token}"
        if not current or measurer.width(candidate, size, family) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = token
    if current:
        lines.append(current)
    truncated = len(lines) > max_lines
    if truncated:
        lines = lines[:max_lines]
        lines[-1] = ellipsize_width(lines[-1], max_width, measurer, size, family)
    return lines, truncated


def text_block_height(
    lines: Sequence[str], line_height: float, *, line_count: int | None = None
) -> float:
    return (line_count if line_count is not None else len(lines)) * line_height


# ---------------------------------------------------------------------------
# SVG scaffolding
# ---------------------------------------------------------------------------


def stable_key(*parts: Any, prefix: str = "ed") -> str:
    """Deterministic SVG id from arbitrary content."""
    payload = "|".join(str(part) for part in parts)
    return f"{prefix}-" + hashlib.sha1(payload.encode("utf-8")).hexdigest()[:8]


def svg_open(
    width: float,
    height: float,
    theme: str = "light",
    *,
    key: str = "ed",
    title: str = "",
    desc: str = "",
    aria: bool = True,
) -> str:
    """Open a standalone, MuPDF-safe SVG with an opaque paper background."""
    tokens = theme_tokens(theme)
    labelled = (
        f' aria-labelledby="{key}-title {key}-desc"' if aria and title else ""
    )
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(width)}" '
        f'height="{fmt(height)}" viewBox="0 0 {fmt(width)} {fmt(height)}" '
        f'role="img"{labelled}>',
    ]
    if title:
        parts.append(f'<title id="{key}-title">{svg_escape(title)}</title>')
    if desc:
        parts.append(f'<desc id="{key}-desc">{svg_escape(desc)}</desc>')
    parts.append(
        f'<rect x="0" y="0" width="{fmt(width)}" height="{fmt(height)}" '
        f'fill="{tokens.paper}"/>'
    )
    return "".join(parts)


def svg_close() -> str:
    return "</svg>"


@dataclass(frozen=True)
class HeaderBlock:
    svg: str
    height: float
    #: Y coordinate where diagram content may start.
    bottom: float
    title_lines: tuple[str, ...] = ()
    subtitle: str = ""


def svg_header(
    title: str,
    eyebrow: str = "",
    width: float = 760.0,
    theme: str = "light",
    *,
    subtitle: str = "",
    margin: float = MARGIN,
    title_size: float = 21.0,
    title_line_height: float = 26.0,
    max_title_width: float | None = None,
    measurer: TextMeasurer | None = None,
    key: str = "ed",
) -> HeaderBlock:
    """Consistent editorial header: eyebrow rule + serif title + mono subtitle.

    Baselines are numeric (``font_size * BASELINE_RATIO``); no CSS, no
    ``dominant-baseline``, no external fonts.
    """
    tokens = theme_tokens(theme)
    measurer = measurer or default_measurer()
    usable = max(120.0, (max_title_width or (width - 2 * margin)) - (28.0 if eyebrow else 0.0))
    lines, _truncated = wrap_text(
        title or "Diagram", usable, measurer, title_size, "serif", 2
    )
    if not lines:
        lines = ["Diagram"]
    title_h = len(lines) * title_line_height
    eyebrow_h = 20.0 if eyebrow else 0.0
    subtitle_h = 18.0 if subtitle else 0.0

    parts = [f'<g id="{key}-header">']
    top = margin
    if eyebrow:
        parts.append(
            f'<rect x="{fmt(margin)}" y="{fmt(top)}" width="26" height="3" '
            f'fill="{tokens.accent}"/>'
        )
        parts.append(
            f'<text x="{fmt(margin + 34)}" y="{fmt(top + 3.5)}" '
            f'font-family="{MONO_STACK}" font-size="8.5" letter-spacing="1.1" '
            f'fill="{tokens.muted}">{svg_escape(eyebrow.upper())}</text>'
        )
        top += eyebrow_h

    for index, line in enumerate(lines):
        baseline = top + title_size * BASELINE_RATIO + index * title_line_height
        parts.append(
            f'<text x="{fmt(margin)}" y="{fmt(baseline)}" '
            f'font-family="{SERIF_STACK}" font-size="{fmt(title_size)}" '
            f'font-weight="bold" fill="{tokens.ink}">{svg_escape(line)}</text>'
        )
    bottom = top + title_h
    if subtitle:
        baseline = bottom + subtitle_h - 4
        parts.append(
            f'<text x="{fmt(margin)}" y="{fmt(baseline)}" '
            f'font-family="{MONO_STACK}" font-size="10.5" letter-spacing="0.4" '
            f'fill="{tokens.muted}">{svg_escape(subtitle)}</text>'
        )
        bottom += subtitle_h
    parts.append("</g>")
    return HeaderBlock(
        svg="".join(parts),
        height=eyebrow_h + title_h + subtitle_h,
        bottom=bottom,
        title_lines=tuple(lines),
        subtitle=subtitle,
    )


# ---------------------------------------------------------------------------
# Drawing primitives
# ---------------------------------------------------------------------------


def draw_text_lines(
    x: float,
    y: float,
    lines: Sequence[str],
    *,
    size: float = 13.0,
    line_height: float = 17.0,
    family: str = "sans",
    fill: str = "#2d3142",
    anchor: str = "start",
    weight: str | None = None,
    letter_spacing: float | None = None,
    style: str | None = None,
) -> str:
    """Render consecutive text lines with explicit numeric baselines."""
    if not lines:
        return ""
    attributes = [
        f'x="{fmt(x)}"',
        f'font-family="{SANS_STACK if family == "sans" else SERIF_STACK if family == "serif" else MONO_STACK}"',
        f'font-size="{fmt(size)}"',
        f'fill="{fill}"',
    ]
    if anchor != "start":
        attributes.append(f'text-anchor="{anchor}"')
    if weight:
        attributes.append(f'font-weight="{weight}"')
    if style:
        attributes.append(f'font-style="{style}"')
    if letter_spacing is not None:
        attributes.append(f'letter-spacing="{fmt(letter_spacing)}"')
    prefix = " ".join(attributes)
    parts = []
    for index, line in enumerate(lines):
        baseline = y + size * BASELINE_RATIO + index * line_height
        parts.append(f"<text {prefix} y=\"{fmt(baseline)}\">{svg_escape(line)}</text>")
    return "".join(parts)


def draw_rect(
    rect: Rect,
    *,
    fill: str = "none",
    stroke: str | None = None,
    width: float = 1.0,
    radius: float = 0.0,
    dashed: bool = False,
    opacity: float | None = None,
) -> str:
    """One crisp rect, optionally rounded/dashed. Never a shadow or gradient."""
    attributes = [
        f'x="{fmt(rect.x)}"',
        f'y="{fmt(rect.y)}"',
        f'width="{fmt(rect.w)}"',
        f'height="{fmt(rect.h)}"',
        f'fill="{fill}"',
    ]
    if radius:
        attributes.append(f'rx="{fmt(radius)}"')
    if stroke is None:
        attributes.append('stroke="none"')
    else:
        attributes.append(f'stroke="{stroke}"')
        attributes.append(f'stroke-width="{fmt(width)}"')
        if dashed:
            attributes.append('stroke-dasharray="4 4"')
    if opacity is not None:
        attributes.append(f'opacity="{fmt(opacity)}"')
    return f"<rect {' '.join(attributes)}/>"


def draw_arrowhead(
    x: float,
    y: float,
    angle_rad: float,
    color: str,
    size: float = 7.0,
    half_width_ratio: float = 0.5,
) -> str:
    """Explicit filled triangle pointing along ``angle_rad`` at ``(x, y)``."""
    half = size * half_width_ratio
    base_x = x - math.cos(angle_rad) * size
    base_y = y - math.sin(angle_rad) * size
    nx, ny = -math.sin(angle_rad), math.cos(angle_rad)
    p1 = (base_x + nx * half, base_y + ny * half)
    p2 = (base_x - nx * half, base_y - ny * half)
    return (
        f'<polygon points="{fmt(x)},{fmt(y)} {fmt(p1[0])},{fmt(p1[1])} '
        f'{fmt(p2[0])},{fmt(p2[1])}" fill="{color}" stroke="none"/>'
    )


def draw_rounded_ortho_path(
    points: Sequence[Point | tuple[float, float]],
    *,
    radius: float = CORNER_RADIUS,
    stroke: str = "#2d3142",
    width: float = 1.25,
    dashed: bool = False,
    opacity: float | None = None,
) -> str:
    """Rounded right-angle elbow path through axis-aligned ``points``."""
    pts = [
        point if isinstance(point, Point) else Point(float(point[0]), float(point[1]))
        for point in points
    ]
    if not pts:
        return ""
    if len(pts) == 1:
        return (
            f'<path d="M {fmt(pts[0].x)} {fmt(pts[0].y)}" fill="none" '
            f'stroke="{stroke}" stroke-width="{fmt(width)}"/>'
        )
    parts = [f"M {fmt(pts[0].x)} {fmt(pts[0].y)}"]
    for index in range(1, len(pts) - 1):
        previous, corner, following = pts[index - 1], pts[index], pts[index + 1]
        length_in = math.hypot(corner.x - previous.x, corner.y - previous.y)
        length_out = math.hypot(following.x - corner.x, following.y - corner.y)
        if length_in < 1e-9 or length_out < 1e-9:
            continue
        local = min(radius, length_in / 2.0, length_out / 2.0)
        if local < 3.0:
            parts.append(f"L {fmt(corner.x)} {fmt(corner.y)}")
            continue
        local = max(local, MIN_CORNER_RADIUS) if local >= MIN_CORNER_RADIUS else local
        start = Point(
            corner.x + (previous.x - corner.x) * local / length_in,
            corner.y + (previous.y - corner.y) * local / length_in,
        )
        end = Point(
            corner.x + (following.x - corner.x) * local / length_out,
            corner.y + (following.y - corner.y) * local / length_out,
        )
        parts.append(f"L {fmt(start.x)} {fmt(start.y)}")
        parts.append(f"Q {fmt(corner.x)} {fmt(corner.y)} {fmt(end.x)} {fmt(end.y)}")
    last = pts[-1]
    parts.append(f"L {fmt(last.x)} {fmt(last.y)}")
    dash = ' stroke-dasharray="6 5"' if dashed else ""
    opacity_attr = f' opacity="{fmt(opacity)}"' if opacity is not None else ""
    return (
        f'<path d="{" ".join(parts)}" fill="none" stroke="{stroke}" '
        f'stroke-width="{fmt(width)}" stroke-linecap="round" '
        f'stroke-linejoin="round"{dash}{opacity_attr}/>'
    )


def draw_label_pill(
    cx: float,
    cy: float,
    text: str,
    theme: str = "light",
    *,
    font_size: float = 9.0,
    padding: float = 6.0,
    height: float = 15.0,
    measurer: TextMeasurer | None = None,
    color: str | None = None,
    background: str | None = None,
) -> tuple[str, Rect]:
    """Opaque ``paper``-backed pill so labels never collide with strokes."""
    tokens = theme_tokens(theme)
    measurer = measurer or default_measurer()
    label = " ".join(str(text or "").split())
    if not label:
        return "", Rect(cx, cy, 0.0, 0.0)
    text_w = measurer.width(label, font_size, "mono")
    width = text_w + 2 * padding
    rect = Rect(cx - width / 2.0, cy - height / 2.0, width, height)
    parts = [
        f'<rect x="{fmt(rect.x)}" y="{fmt(rect.y)}" width="{fmt(rect.w)}" '
        f'height="{fmt(rect.h)}" rx="{fmt(height / 2.0)}" '
        f'fill="{background or tokens.paper}" stroke="none"/>',
        f'<text x="{fmt(cx)}" y="{fmt(cy + font_size * 0.36)}" text-anchor="middle" '
        f'font-family="{MONO_STACK}" font-size="{fmt(font_size)}" '
        f'fill="{color or tokens.muted}">{svg_escape(label.upper())}</text>',
    ]
    return "".join(parts), rect


def polyline_midpoint(points: Sequence[Point]) -> tuple[Point, float]:
    """Return the point at half the path length plus the tangent angle there."""
    if len(points) < 2:
        point = points[0] if points else Point(0.0, 0.0)
        return point, 0.0
    segments = []
    total = 0.0
    for start, end in zip(points, points[1:]):
        length = math.hypot(end.x - start.x, end.y - start.y)
        segments.append((start, end, length))
        total += length
    if total <= 0:
        return points[0], 0.0
    target = total / 2.0
    cursor = 0.0
    for start, end, length in segments:
        if cursor + length >= target:
            ratio = (target - cursor) / length if length else 0.0
            point = Point(start.x + (end.x - start.x) * ratio, start.y + (end.y - start.y) * ratio)
            return point, math.atan2(end.y - start.y, end.x - start.x)
        cursor += length
    return points[-1], 0.0


def bounding_box(points: Iterable[Point]) -> Rect:
    pts = list(points)
    if not pts:
        return Rect(0.0, 0.0, 0.0, 0.0)
    xs = [point.x for point in pts]
    ys = [point.y for point in pts]
    return Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
