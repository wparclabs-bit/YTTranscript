"""Family 6 renderers: bar chart, trend lines and the quadrant matrix.

One ``xychart-beta`` parser serves ``xy_chart`` and ``line_chart``; ``quadrant``
has its own small parser. Everything is flat editorial vector: hairline grids,
monospace ticks, one accent per chart, explicit numeric baselines.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Sequence

import editorial_svg as eds
from editorial_svg import (
    Point,
    Rect,
    draw_rect,
    fmt,
    snap_up,
    svg_escape,
    wrap_text,
)
from mermaid_to_flowchart import strip_mermaid_decorations

MARGIN = eds.MARGIN
CHART_W = 760.0
BAR_H = 400.0
LINE_H = 390.0
QUADRANT_W = 720.0
QUADRANT_H = 520.0

TICK_SIZE = 8.5
LABEL_SIZE = 8.5
TITLE_PAD = 10.0


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _theme_name(theme: str) -> str:
    return "dark" if str(theme or "").lower() == "dark" else "light"


def _num(value: str) -> float | None:
    try:
        return float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None


def _fmt_value(value: float) -> str:
    if value is None:
        return ""
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.1f}M".replace(".0M", "M")
    if abs(value) >= 1000:
        return f"{value / 1000:.1f}K".replace(".0K", "K")
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value))}"
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _nice_step(span: float, target: int = 5) -> float:
    if span <= 0 or not math.isfinite(span):
        return 1.0
    raw = span / max(1, target)
    exponent = math.floor(math.log10(raw))
    base = 10 ** exponent
    for multiplier in (1.0, 2.0, 2.5, 5.0, 10.0):
        if raw <= multiplier * base:
            return multiplier * base
    return 10.0 * base


def _ticks(low: float, high: float, target: int = 5) -> tuple[float, float, float]:
    """Return (nice_low, nice_high, step) with 1-2-5 rounding."""
    if high <= low:
        high = low + 1.0
    span = high - low
    step = _nice_step(span, target)
    nice_low = math.floor(low / step) * step
    nice_high = math.ceil(high / step) * step
    if nice_high <= nice_low:
        nice_high = nice_low + step
    return nice_low, nice_high, step


def _split_list(raw: str) -> list[str]:
    text = raw.strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    items: list[str] = []
    buffer: list[str] = []
    quote = ""
    for char in text:
        if quote:
            buffer.append(char)
            if char == quote:
                quote = ""
            continue
        if char in "\"'":
            quote = char
            continue
        if char == ",":
            items.append("".join(buffer).strip())
            buffer = []
            continue
        buffer.append(char)
    if buffer:
        items.append("".join(buffer).strip())
    return [item for item in items if item != ""]


def _unquote(value: str) -> str:
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1].strip()
    return text


# ---------------------------------------------------------------------------
# xychart-beta parser
# ---------------------------------------------------------------------------

_XY_TITLE_RE = re.compile(r"(?i)^\s*title\s+(?P<value>.+?)\s*$")
_XY_XAXIS_RE = re.compile(r"(?i)^\s*x-axis\s*(?P<rest>.*)$")
_XY_YAXIS_RE = re.compile(r"(?i)^\s*y-axis\s*(?P<rest>.*)$")
_XY_SERIES_RE = re.compile(r"(?i)^\s*(?P<kind>bar|line)\s*(?P<rest>\[.*\])\s*$")
_XY_RANGE_RE = re.compile(
    r"(?i)^(?P<low>-?\d+(?:\.\d+)?)\s*-->\s*(?P<high>-?\d+(?:\.\d+)?)$"
)
_XY_SERIES_DIRECTIVE_RE = re.compile(r"(?mi)^\s*%%\s*series:\s*(?P<value>.+?)\s*$")
_QUOTED_RE = re.compile(r'"(?P<value>[^"]*)"')


@dataclass
class _Series:
    kind: str
    values: list[float]
    label: str = ""


@dataclass
class _XYData:
    title: str
    categories: list[str] = field(default_factory=list)
    x_title: str = ""
    x_low: float | None = None
    x_high: float | None = None
    y_title: str = ""
    y_low: float | None = None
    y_high: float | None = None
    series: list[_Series] = field(default_factory=list)
    horizontal: bool = False

    @property
    def point_count(self) -> int:
        return max((len(series.values) for series in self.series), default=0)


def _parse_axis_rest(rest: str) -> tuple[str, list[str], float | None, float | None]:
    text = rest.strip()
    title = ""
    quoted = _QUOTED_RE.search(text)
    if quoted:
        title = quoted.group("value").strip()
        text = (text[: quoted.start()] + text[quoted.end():]).strip()
    categories: list[str] = []
    low: float | None = None
    high: float | None = None
    if text.startswith("["):
        categories = [_unquote(item) for item in _split_list(text)]
    else:
        range_match = _XY_RANGE_RE.match(text)
        if range_match:
            low = float(range_match.group("low"))
            high = float(range_match.group("high"))
        elif text:
            single = _num(text)
            if single is not None:
                low = single
    return title, categories, low, high


def _parse_xychart(source: str) -> _XYData | None:
    raw = str(source or "")
    directive_labels: list[str] = []
    directive = _XY_SERIES_DIRECTIVE_RE.search(raw)
    if directive:
        directive_labels = [_unquote(item) for item in _split_list(directive.group("value"))]
    body, _editorial, comment_title = strip_mermaid_decorations(raw)
    lines = [line for line in body.split("\n") if line.strip()]
    if not lines:
        return None
    header = lines[0].strip().lower()
    if not header.startswith("xychart"):
        return None
    data = _XYData(title=" ".join(comment_title.split()) or "Chart")
    data.horizontal = "horizontal" in header
    for line in lines[1:]:
        text = line.strip()
        if not text or text.startswith("%%"):
            continue
        title_match = _XY_TITLE_RE.match(text)
        if title_match:
            data.title = _unquote(title_match.group("value")) or data.title
            continue
        xaxis = _XY_XAXIS_RE.match(text)
        if xaxis:
            data.x_title, data.categories, data.x_low, data.x_high = _parse_axis_rest(
                xaxis.group("rest")
            )
            continue
        yaxis = _XY_YAXIS_RE.match(text)
        if yaxis:
            data.y_title, _cats, data.y_low, data.y_high = _parse_axis_rest(
                yaxis.group("rest")
            )
            continue
        series = _XY_SERIES_RE.match(text)
        if series:
            values = [
                _num(item) for item in _split_list(series.group("rest"))
            ]
            if not values or any(value is None for value in values):
                return None
            data.series.append(
                _Series(kind=series.group("kind").lower(), values=[float(v) for v in values])
            )
            continue
    if not data.series:
        return None
    lengths = {len(series.values) for series in data.series}
    if len(lengths) != 1:
        return None
    count = lengths.pop()
    if count < 2:
        return None
    if data.categories and len(data.categories) != count:
        return None
    for index, series in enumerate(data.series):
        if index < len(directive_labels) and directive_labels[index]:
            series.label = directive_labels[index]
        elif not series.label:
            series.label = ("Bars" if series.kind == "bar" else "Trend") if len(
                data.series
            ) == 1 else ("Bar" if series.kind == "bar" else "Line") + f" {index + 1}"
    return data


# ---------------------------------------------------------------------------
# Shared chart scaffolding
# ---------------------------------------------------------------------------


def _value_range(data: _XYData) -> tuple[float, float]:
    values = [value for series in data.series for value in series.values]
    low = min(values) if values else 0.0
    high = max(values) if values else 1.0
    if data.y_low is not None:
        low = data.y_low
    if data.y_high is not None:
        high = data.y_high
    if all(value >= 0 for value in values):
        low = min(0.0, low)
    if high <= low:
        high = low + 1.0
    return low, high


def _grid_and_axes(
    body: list[str],
    plot: Rect,
    low: float,
    high: float,
    step: float,
    tokens: eds.ThemeTokens,
    measurer: Any,
    axis_title: str,
    *,
    horizontal: bool = False,
) -> None:
    # The dark theme's hairline is near-white; 35% vanishes on the dark paper.
    grid_opacity = "0.52" if tokens.name == "dark" else "0.35"
    value = math.ceil(low / step) * step
    while value <= high + 1e-9:
        ratio = (value - low) / (high - low)
        if horizontal:
            x = plot.x + ratio * plot.w
            body.append(
                f'<line x1="{fmt(x)}" y1="{fmt(plot.y)}" x2="{fmt(x)}" y2="{fmt(plot.bottom)}" '
                f'stroke="{tokens.hairline}" stroke-width="0.5" opacity="{grid_opacity}"/>'
            )
            if value != 0:
                body.append(
                    f'<text x="{fmt(x)}" y="{fmt(plot.bottom + 12)}" text-anchor="middle" '
                    f'font-family="{eds.MONO_STACK}" font-size="{fmt(TICK_SIZE)}" '
                    f'fill="{tokens.muted}">{_fmt_value(value)}</text>'
                )
        else:
            y = plot.bottom - ratio * plot.h
            body.append(
                f'<line x1="{fmt(plot.x)}" y1="{fmt(y)}" x2="{fmt(plot.right)}" y2="{fmt(y)}" '
                f'stroke="{tokens.hairline}" stroke-width="0.5" opacity="{grid_opacity}"/>'
            )
            if abs(value) > 1e-9:
                body.append(
                    f'<text x="{fmt(plot.x - 8)}" y="{fmt(y + 3)}" text-anchor="end" '
                    f'font-family="{eds.MONO_STACK}" font-size="{fmt(TICK_SIZE)}" '
                    f'fill="{tokens.muted}">{_fmt_value(value)}</text>'
                )
        value += step
    # Axis frame.
    body.append(
        f'<line x1="{fmt(plot.x)}" y1="{fmt(plot.bottom)}" x2="{fmt(plot.right)}" '
        f'y2="{fmt(plot.bottom)}" stroke="{tokens.ink}" stroke-width="1"/>'
    )
    body.append(
        f'<line x1="{fmt(plot.x)}" y1="{fmt(plot.y)}" x2="{fmt(plot.x)}" '
        f'y2="{fmt(plot.bottom)}" stroke="{tokens.ink}" stroke-width="1"/>'
    )
    if axis_title:
        body.append(
            f'<text x="{fmt(plot.x)}" y="{fmt(plot.y - 9)}" '
            f'font-family="{eds.MONO_STACK}" font-size="8" letter-spacing="0.7" '
            f'fill="{tokens.muted}">{svg_escape(axis_title.upper())}</text>'
        )


def _x_labels(
    body: list[str],
    plot: Rect,
    labels: Sequence[str],
    tokens: eds.ThemeTokens,
    measurer: Any,
) -> None:
    count = max(1, len(labels))
    slot = plot.w / count
    for index, label in enumerate(labels):
        cx = plot.x + slot * (index + 0.5)
        lines = wrap_text(label, max(28.0, slot - 6.0), measurer, 8.5, "mono", 2)[0] or [label]
        for row, text in enumerate(lines):
            body.append(
                f'<text x="{fmt(cx)}" y="{fmt(plot.bottom + 14 + row * 11)}" '
                f'text-anchor="middle" font-family="{eds.MONO_STACK}" font-size="8.5" '
                f'fill="{tokens.muted}">{svg_escape(text)}</text>'
            )


def _legend(
    body: list[str],
    entries: Sequence[tuple[str, str, bool]],
    right: float,
    y: float,
    tokens: eds.ThemeTokens,
    measurer: Any,
) -> None:
    """Inline key: (label, colour, dashed)."""
    cursor = right
    for label, colour, dashed in reversed(entries):
        width = measurer.width(label, 8, "mono")
        cursor -= width
        body.append(
            f'<text x="{fmt(cursor)}" y="{fmt(y)}" font-family="{eds.MONO_STACK}" '
            f'font-size="8" fill="{tokens.muted}">{svg_escape(label)}</text>'
        )
        cursor -= 14
        dash = ' stroke-dasharray="4 3"' if dashed else ""
        body.append(
            f'<line x1="{fmt(cursor)}" y1="{fmt(y - 3)}" x2="{fmt(cursor + 10)}" '
            f'y2="{fmt(y - 3)}" stroke="{colour}" stroke-width="2"{dash}/>'
        )
        cursor -= 16


# ---------------------------------------------------------------------------
# Bar chart (xy_chart)
# ---------------------------------------------------------------------------


def _render_bar_chart(
    source: str, theme: str, title: str | None
) -> dict[str, Any] | None:
    data = _parse_xychart(source)
    if data is None:
        return None
    if not any(series.kind == "bar" for series in data.series):
        return None
    tokens = eds.theme_tokens(theme)
    measurer = eds.default_measurer()
    key = eds.stable_key("bar", source, title or "")
    header = eds.svg_header(
        title or data.title, "BAR CHART", CHART_W, theme, measurer=measurer, key=key
    )

    height = BAR_H
    plot = Rect(
        MARGIN + 34.0,
        header.bottom + 30.0,
        CHART_W - 2 * MARGIN - 54.0,
        height - (header.bottom + 30.0) - 62.0,
    )
    low, high = _value_range(data)
    nice_low, nice_high, step = _ticks(low, high)
    body: list[str] = [f'<g id="{key}-bars">']
    _grid_and_axes(
        body, plot, nice_low, nice_high, step, tokens, measurer, data.y_title
    )

    bars = next(series for series in data.series if series.kind == "bar")
    count = len(bars.values)
    slot = plot.w / count
    bar_w = min(56.0, slot * 0.58)
    peak = max(range(count), key=lambda index: bars.values[index])
    labels = data.categories or [str(index + 1) for index in range(count)]
    zero_y = plot.bottom - ((0.0 - nice_low) / (nice_high - nice_low)) * plot.h

    for index, value in enumerate(bars.values):
        cx = plot.x + slot * (index + 0.5)
        ratio = (value - nice_low) / (nice_high - nice_low)
        y = plot.bottom - ratio * plot.h
        rect = Rect(cx - bar_w / 2.0, min(y, zero_y), bar_w, abs(zero_y - y))
        focal = index == peak and value > 0
        body.append(
            draw_rect(
                rect,
                fill=tokens.accent if focal else tokens.band,
                stroke=tokens.accent if focal else tokens.hairline,
                width=1.0,
                radius=2.0,
            )
        )
        label_y = rect.y - 7.0 if value >= 0 else rect.bottom + 12.0
        body.append(
            f'<text x="{fmt(cx)}" y="{fmt(label_y)}" text-anchor="middle" '
            f'font-family="{eds.MONO_STACK}" font-size="{fmt(LABEL_SIZE)}" '
            f'fill="{tokens.ink if focal else tokens.muted}">{_fmt_value(value)}</text>'
        )

    # Optional line overlay.
    line_series = [series for series in data.series if series.kind == "line"]
    for series_index, series in enumerate(line_series):
        points = [
            Point(
                plot.x + slot * (index + 0.5),
                plot.bottom
                - ((value - nice_low) / (nice_high - nice_low)) * plot.h,
            )
            for index, value in enumerate(series.values)
        ]
        body.append(
            f'<path d="' + " ".join(
                f'{"M" if index == 0 else "L"} {fmt(point.x)} {fmt(point.y)}'
                for index, point in enumerate(points)
            ) + f'" fill="none" stroke="{tokens.ink}" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
        )
        for point in points:
            body.append(
                f'<circle cx="{fmt(point.x)}" cy="{fmt(point.y)}" r="3.6" '
                f'fill="{tokens.ink}" stroke="{tokens.paper}" stroke-width="1.6"/>'
            )
    _x_labels(body, plot, labels, tokens, measurer)
    if line_series:
        entries = [(bars.label or "Bars", tokens.band, False)]
        entries += [(series.label or "Line", tokens.ink, False) for series in line_series]
        _legend(body, entries, plot.right, header.bottom + 18.0, tokens, measurer)
    body.append("</g>")

    canvas_w = CHART_W
    canvas_h = snap_up(height)
    svg = eds.svg_open(
        canvas_w, canvas_h, theme, key=key, title=title or data.title,
        desc=f"Bar chart with {count} categories",
    )
    svg += header.svg + "".join(body) + eds.svg_close()
    return {
        "skill": "xy_chart",
        "title": title or data.title,
        "direction": "TD",
        "svg": svg,
        "width": canvas_w,
        "height": canvas_h,
    }


# ---------------------------------------------------------------------------
# Line chart
# ---------------------------------------------------------------------------

_SERIES_STYLES = (
    ("accent", 2.4, False),
    ("ink", 1.8, False),
    ("muted", 1.5, True),
    ("muted", 1.3, True),
)


def _render_line_chart(
    source: str, theme: str, title: str | None
) -> dict[str, Any] | None:
    data = _parse_xychart(source)
    if data is None:
        return None
    lines = [series for series in data.series if series.kind == "line"]
    if not lines:
        return None
    if not any(series.kind == "line" for series in data.series):
        return None
    tokens = eds.theme_tokens(theme)
    measurer = eds.default_measurer()
    key = eds.stable_key("line", source, title or "")
    header = eds.svg_header(
        title or data.title, "TREND", CHART_W, theme, measurer=measurer, key=key
    )

    height = LINE_H
    plot = Rect(
        MARGIN + 34.0,
        header.bottom + 26.0,
        CHART_W - 2 * MARGIN - 110.0,
        height - (header.bottom + 26.0) - 58.0,
    )
    low, high = _value_range(data)
    nice_low, nice_high, step = _ticks(low, high)
    body: list[str] = [f'<g id="{key}-lines">']
    _grid_and_axes(
        body, plot, nice_low, nice_high, step, tokens, measurer, data.y_title
    )
    count = max(len(series.values) for series in lines)
    slot = plot.w / max(1, count - 1)
    labels = data.categories or [str(index + 1) for index in range(count)]

    endpoint_labels: list[tuple[float, str, str]] = []
    for index, series in enumerate(lines[:4]):
        style = _SERIES_STYLES[index]
        colour = getattr(tokens, style[0])
        width = style[1]
        dashed = style[2]
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        points = [
            Point(
                plot.x + slot * position,
                plot.bottom - ((value - nice_low) / (nice_high - nice_low)) * plot.h,
            )
            for position, value in enumerate(series.values)
        ]
        path = " ".join(
            f'{"M" if position == 0 else "L"} {fmt(point.x)} {fmt(point.y)}'
            for position, point in enumerate(points)
        )
        body.append(
            f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="{fmt(width)}" '
            f'stroke-linecap="round" stroke-linejoin="round"{dash}/>'
        )
        for point in points:
            body.append(
                f'<circle cx="{fmt(point.x)}" cy="{fmt(point.y)}" r="3.5" '
                f'fill="{colour}" stroke="{tokens.paper}" stroke-width="1.5"/>'
            )
        endpoint_labels.append((points[-1].y, series.label, colour))
        if index == 0:
            peak_index = max(range(len(series.values)), key=lambda i: series.values[i])
            for position in {peak_index, len(series.values) - 1}:
                point = points[position]
                body.append(
                    f'<text x="{fmt(point.x)}" y="{fmt(point.y - 9)}" text-anchor="middle" '
                    f'font-family="{eds.MONO_STACK}" font-size="{fmt(LABEL_SIZE)}" '
                    f'fill="{tokens.ink}">{_fmt_value(series.values[position])}</text>'
                )
    _x_labels(body, plot, labels, tokens, measurer)

    # Right-margin direct labels, nudged apart by >= 14px.
    ordered = sorted(endpoint_labels, key=lambda item: item[0])
    adjusted: list[tuple[float, str, str]] = []
    for y, label, colour in ordered:
        if adjusted and y - adjusted[-1][0] < 14.0:
            y = adjusted[-1][0] + 14.0
        adjusted.append((min(y, plot.bottom), label, colour))
    for y, label, colour in adjusted:
        body.append(
            f'<text x="{fmt(plot.right + 10)}" y="{fmt(y + 3)}" '
            f'font-family="{eds.MONO_STACK}" font-size="8.5" '
            f'fill="{colour if colour != tokens.accent else tokens.accent}">'
            f"{svg_escape(label)}</text>"
        )
    body.append("</g>")

    canvas_w = CHART_W
    canvas_h = snap_up(height)
    svg = eds.svg_open(
        canvas_w, canvas_h, theme, key=key, title=title or data.title,
        desc=f"Trend chart with {len(lines)} series",
    )
    svg += header.svg + "".join(body) + eds.svg_close()
    return {
        "skill": "line_chart",
        "title": title or data.title,
        "direction": "TD",
        "svg": svg,
        "width": canvas_w,
        "height": canvas_h,
    }


# ---------------------------------------------------------------------------
# Quadrant
# ---------------------------------------------------------------------------

_Q_TITLE_RE = re.compile(r"(?i)^\s*title\s+(?P<value>.+?)\s*$")
_Q_AXIS_RE = re.compile(r"(?i)^\s*(?P<axis>x-axis|y-axis)\s+(?P<rest>.+?)\s*$")
_Q_QUADRANT_RE = re.compile(r"(?i)^\s*quadrant-(?P<index>[1-4])\s+(?P<label>.+?)\s*$")
_Q_POINT_RE = re.compile(
    r'^\s*(?P<name>.+?)\s*:\s*\[\s*(?P<x>-?\d+(?:\.\d+)?)\s*,\s*(?P<y>-?\d+(?:\.\d+)?)\s*\]'
    r"\s*(?P<class>:::[\w-]+)?\s*$"
)


@dataclass
class _QuadrantPoint:
    name: str
    x: float
    y: float
    focal: bool = False


@dataclass
class _QuadrantData:
    title: str
    x_low: str = ""
    x_high: str = ""
    y_low: str = ""
    y_high: str = ""
    quadrants: dict[int, str] = field(default_factory=dict)
    points: list[_QuadrantPoint] = field(default_factory=list)


def _parse_quadrant(source: str) -> _QuadrantData | None:
    body, _directive, comment_title = strip_mermaid_decorations(source)
    lines = [line for line in body.split("\n") if line.strip()]
    if not lines or not lines[0].strip().lower().startswith("quadrantchart"):
        return None
    data = _QuadrantData(title=" ".join(comment_title.split()) or "Quadrant")
    for line in lines[1:]:
        text = line.strip()
        if not text or text.startswith("%%"):
            continue
        title_match = _Q_TITLE_RE.match(text)
        if title_match:
            data.title = _unquote(title_match.group("value")) or data.title
            continue
        quadrant = _Q_QUADRANT_RE.match(text)
        if quadrant:
            data.quadrants[int(quadrant.group("index"))] = _unquote(quadrant.group("label"))
            continue
        axis = _Q_AXIS_RE.match(text)
        if axis:
            rest = _unquote(axis.group("rest"))
            if "-->" in rest:
                low, high = [part.strip() for part in rest.split("-->", 1)]
            else:
                low, high = "", rest
            if axis.group("axis").lower() == "x-axis":
                data.x_low, data.x_high = low, high
            else:
                data.y_low, data.y_high = low, high
            continue
        point = _Q_POINT_RE.match(text)
        if point:
            class_marker = (point.group("class") or "").lower()
            focal = class_marker in (":::focal", ":::accent", ":::highlight")
            name = _unquote(re.split(r":::", point.group("name"))[0])
            data.points.append(
                _QuadrantPoint(
                    name=name,
                    x=float(point.group("x")),
                    y=float(point.group("y")),
                    focal=focal,
                )
            )
    if not data.points:
        return None
    # Normalise 0..100 coordinates to 0..1.
    if any(point.x > 1.0 or point.y > 1.0 for point in data.points):
        if all(0.0 <= point.x <= 100.0 and 0.0 <= point.y <= 100.0 for point in data.points):
            for point in data.points:
                point.x /= 100.0
                point.y /= 100.0
        else:
            return None
    for point in data.points:
        if not (0.0 <= point.x <= 1.0 and 0.0 <= point.y <= 1.0):
            return None
    return data


def _place_point_label(
    cx: float,
    cy: float,
    text: str,
    placed: list[Rect],
    bounds: Rect,
    measurer: Any,
) -> tuple[float, float, str] | None:
    width = measurer.width(text, 8.5, "mono")
    candidates = (
        (cx + 9.0, cy + 3.0, "start"),
        (cx + 9.0, cy - 7.0, "start"),
        (cx - 9.0, cy + 3.0, "end"),
        (cx - 9.0, cy - 7.0, "end"),
        (cx, cy - 11.0, "middle"),
        (cx, cy + 14.0, "middle"),
    )
    for x, y, anchor in candidates:
        if anchor == "start":
            x0 = x
        elif anchor == "end":
            x0 = x - width
        else:
            x0 = x - width / 2.0
        rect = Rect(x0, y - 9.0, width + 2.0, 12.0)
        if (
            rect.x < bounds.x
            or rect.right > bounds.right
            or rect.y < bounds.y
            or rect.bottom > bounds.bottom
        ):
            continue
        if any(rect.overlaps(other, gap=1.0) for other in placed):
            continue
        placed.append(rect)
        return x, y, anchor
    return None


def _place_margin_label(
    cx: float,
    cy: float,
    text: str,
    placed: list[Rect],
    plot: Rect,
    canvas_w: float,
    canvas_h: float,
    measurer: Any,
) -> tuple[float, float, str, str] | None:
    """Fallback label slot in the open margin, with room for a leader line.

    Returns ``(x, baseline_y, anchor, label)``. The label is ellipsized to the
    margin width so it can never leave the canvas, and slots are tried nearest
    to the point first so the leader stays short.
    """
    sides = ("right", "left") if cx >= plot.cx else ("left", "right")
    for side in sides:
        if side == "right":
            anchor_x = plot.right + 12.0
            anchor = "start"
            available = canvas_w - anchor_x - 6.0
        else:
            anchor_x = plot.x - 12.0
            anchor = "end"
            available = anchor_x - 6.0
        if available < 28.0:
            continue
        label = eds.ellipsize_width(text, available, measurer, 8.5, "mono")
        width = measurer.width(label, 8.5, "mono")
        slots = [
            plot.y + 12.0 + step * 12.0
            for step in range(int((plot.h - 12.0) // 12.0))
        ]
        slots.sort(key=lambda y: abs(y - cy))
        for y in slots:
            x0 = anchor_x if anchor == "start" else anchor_x - width
            rect = Rect(x0, y - 9.0, width + 2.0, 12.0)
            if rect.y < 2.0 or rect.bottom > canvas_h - 2.0:
                continue
            if any(rect.overlaps(other, gap=1.0) for other in placed):
                continue
            placed.append(rect)
            return anchor_x, y, anchor, label
    return None


def _render_quadrant(
    source: str, theme: str, title: str | None
) -> dict[str, Any] | None:
    data = _parse_quadrant(source)
    if data is None:
        return None
    tokens = eds.theme_tokens(theme)
    measurer = eds.default_measurer()
    key = eds.stable_key("quadrant", source, title or "")
    header = eds.svg_header(
        title or data.title, "QUADRANT", QUADRANT_W, theme, measurer=measurer, key=key
    )

    plot_size = 400.0
    plot = Rect(
        (QUADRANT_W - plot_size) / 2.0,
        header.bottom + 56.0,
        plot_size,
        plot_size,
    )
    canvas_w = QUADRANT_W
    canvas_h = snap_up(plot.bottom + 62.0)
    wash = "#f6e7e1" if theme != "dark" else "#33231d"
    body: list[str] = [f'<g id="{key}-quadrant">']

    body.append(draw_rect(plot, fill=tokens.paper, stroke=tokens.ink, width=1.0))
    body.append(
        draw_rect(
            Rect(plot.cx, plot.y, plot.w / 2.0, plot.h / 2.0), fill=wash, stroke=None
        )
    )
    body.append(
        f'<line x1="{fmt(plot.x)}" y1="{fmt(plot.cy)}" x2="{fmt(plot.right)}" '
        f'y2="{fmt(plot.cy)}" stroke="{tokens.ink}" stroke-width="0.8"/>'
    )
    body.append(
        f'<line x1="{fmt(plot.cx)}" y1="{fmt(plot.y)}" x2="{fmt(plot.cx)}" '
        f'y2="{fmt(plot.bottom)}" stroke="{tokens.ink}" stroke-width="0.8"/>'
    )

    corners = {
        1: (plot.right - 10.0, plot.y + 16.0, "end"),
        2: (plot.x + 10.0, plot.y + 16.0, "start"),
        3: (plot.x + 10.0, plot.bottom - 12.0, "start"),
        4: (plot.right - 10.0, plot.bottom - 12.0, "end"),
    }
    for index, (x, y, anchor) in corners.items():
        label = data.quadrants.get(index, f"Q{index}")
        body.append(
            f'<text x="{fmt(x)}" y="{fmt(y)}" text-anchor="{anchor}" '
            f'font-family="{eds.MONO_STACK}" font-size="8" letter-spacing="0.8" '
            f'fill="{tokens.muted}">Q{index} {svg_escape(label.upper())}</text>'
        )

    if data.y_high:
        body.append(
            f'<text x="{fmt(plot.x - 12)}" y="{fmt(plot.y + 10)}" text-anchor="end" '
            f'font-family="{eds.MONO_STACK}" font-size="8" '
            f'fill="{tokens.muted}">{svg_escape(data.y_high)}</text>'
        )
    if data.y_low:
        body.append(
            f'<text x="{fmt(plot.x - 12)}" y="{fmt(plot.bottom)}" text-anchor="end" '
            f'font-family="{eds.MONO_STACK}" font-size="8" '
            f'fill="{tokens.muted}">{svg_escape(data.y_low)}</text>'
        )
    if data.x_low:
        body.append(
            f'<text x="{fmt(plot.x)}" y="{fmt(plot.bottom + 16)}" '
            f'font-family="{eds.MONO_STACK}" font-size="8" '
            f'fill="{tokens.muted}">{svg_escape(data.x_low)}</text>'
        )
    if data.x_high:
        body.append(
            f'<text x="{fmt(plot.right)}" y="{fmt(plot.bottom + 16)}" text-anchor="end" '
            f'font-family="{eds.MONO_STACK}" font-size="8" '
            f'fill="{tokens.muted}">{svg_escape(data.x_high)}</text>'
        )

    placed: list[Rect] = []
    focal_points = [point for point in data.points if point.focal]
    accent_point = focal_points[0] if focal_points else max(
        (point for point in data.points if point.x >= 0.5 and point.y >= 0.5),
        key=lambda point: point.x * point.y,
        default=None,
    )
    label_bounds = Rect(plot.x + 2.0, plot.y + 2.0, plot.w - 4.0, plot.h - 4.0)
    for point in data.points:
        cx = plot.x + point.x * plot.w
        cy = plot.bottom - point.y * plot.h
        focal = point is accent_point
        body.append(
            f'<circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="5.5" '
            f'fill="{tokens.accent if focal else tokens.ink}" '
            f'stroke="{tokens.paper}" stroke-width="1.6"/>'
        )
        position = _place_point_label(
            cx, cy, point.name, placed, label_bounds, measurer
        )
        leader = ""
        if position is not None:
            x, y, anchor = position
            label = point.name
        else:
            # Every point keeps a visible label: the margin slot gets a leader.
            margin = _place_margin_label(
                cx, cy, point.name, placed, plot, canvas_w, canvas_h, measurer
            )
            if margin is None:
                continue
            x, y, anchor, label = margin
            leader = (
                f'<line x1="{fmt(cx)}" y1="{fmt(cy)}" x2="{fmt(x)}" y2="{fmt(y - 3.0)}" '
                f'stroke="{tokens.muted}" stroke-width="0.6" opacity="0.7"/>'
            )
        body.append(leader)
        label_w = measurer.width(label, 8.5, "mono")
        if anchor == "start":
            box_x = x - 2.0
        elif anchor == "end":
            box_x = x - label_w - 2.0
        else:
            box_x = x - label_w / 2.0 - 2.0
        body.append(
            draw_rect(
                Rect(box_x, y - 8.5, label_w + 4.0, 11.5),
                fill=tokens.paper,
                stroke=None,
            )
        )
        body.append(
            f'<text x="{fmt(x)}" y="{fmt(y)}" text-anchor="{anchor}" '
            f'font-family="{eds.MONO_STACK}" font-size="8.5" '
            f'fill="{tokens.ink if focal else tokens.muted}">{svg_escape(label)}</text>'
        )
    body.append("</g>")

    svg = eds.svg_open(
        canvas_w, canvas_h, theme, key=key, title=title or data.title,
        desc=f"Quadrant matrix with {len(data.points)} points",
    )
    svg += header.svg + "".join(body) + eds.svg_close()
    return {
        "skill": "quadrant",
        "title": title or data.title,
        "direction": "TD",
        "svg": svg,
        "width": canvas_w,
        "height": canvas_h,
    }


# ---------------------------------------------------------------------------
# Public dispatcher
# ---------------------------------------------------------------------------


def render(
    source: str,
    theme: str = "light",
    title: str | None = None,
    skill: str | None = None,
) -> dict[str, Any] | None:
    """Render a Family 6 fence, or ``None`` when it cannot be parsed."""
    theme_name = _theme_name(theme)
    skill_id = str(skill or "").strip().lower()
    try:
        if skill_id == "xy_chart":
            return _render_bar_chart(source, theme_name, title)
        if skill_id == "line_chart":
            return _render_line_chart(source, theme_name, title)
        if skill_id == "quadrant":
            return _render_quadrant(source, theme_name, title)
    except Exception:  # defensive: a family bug must never break an export
        return None
    return None
