"""Deterministic editorial flowchart layout and offline SVG/HTML rendering.

Design language is an independent implementation inspired by the editorial
diagram work of ``cathrynlavery/diagram-design`` (MIT): paper-toned surfaces,
one accent, hairline strokes, no shadows, no gradients, a 4px grid, and
orthogonal routing with rounded elbows.

Everything is computed in pure Python with PyMuPDF used *only* for text
measurement (bundled Carlito when present, built-in fonts otherwise) and, in
tests, for a live ``Story`` PDF probe.  No network, no scripts, no CDN.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from xml.sax.saxutils import escape

import pymupdf

from flowchart_spec import (
    diagram_to_mermaid as _diagram_to_mermaid_spec,
    topological_order,
)

# ---------------------------------------------------------------------------
# Design tokens
# ---------------------------------------------------------------------------

GRID = 4
MARGIN = 32
MIN_CANVAS_WIDTH = 520
MIN_CANVAS_HEIGHT = 240

RANK_GAP = 112
CROSS_GAP = 40
HEADER_GAP = 40

CORNER_RADIUS = 8.0
MIN_CORNER_RADIUS = 6.0

ARROW_LENGTH = 9.0
ARROW_HALF_WIDTH = 4.5

MIN_ATTACH_GAP = 12.0
PARALLEL_OFFSET = 16.0
CHANNEL_OFFSET = 24.0

GROUP_PADDING = 14.0
GROUP_HEADER = 20.0
MAX_GROUP_TITLE_CHARS = 34

#: Tighter rank spacing for wide editorial strips (keeps inline print readable).
RANK_GAPS = {
    "process": 56.0,
    "dp_integration": 72.0,
    "swimlane": 88.0,
}

#: Style variants served by the Phase-1 editorial dispatcher.
RENDER_STYLES = (
    "flowchart",
    "architecture",
    "swimlane",
    "dp_integration",
    "process",
    "procedure_chart",
)

LABEL_SIZE = 13.0
LABEL_LINE_HEIGHT = 17.0
MAX_LABEL_LINES = 3

SUBLABEL_SIZE = 9.5
SUBLABEL_LINE_HEIGHT = 12.5
MAX_SUBLABEL_LINES = 2
SUBLABEL_GAP = 6.0

EDGE_LABEL_SIZE = 9.0
EDGE_LABEL_HEIGHT = 14.0
EDGE_LABEL_PADDING = 8.0

TITLE_SIZE = 22.0
TITLE_LINE_HEIGHT = 27.0
TITLE_MAX_WIDTH = 680.0
MAX_TITLE_LINES = 2

SUBTITLE_SIZE = 11.0
SUBTITLE_LINE_HEIGHT = 15.0

NOTE_SIZE = 11.0
NOTE_LINE_HEIGHT = 16.0
NOTE_MAX_WIDTH = 560.0
NOTE_PADDING = 14.0

SERIF_STACK = "'Georgia', 'Times New Roman', serif"
SANS_STACK = "'Host Grotesk', 'Carlito', 'Segoe UI', sans-serif"
MONO_STACK = "'Cascadia Mono', 'Consolas', 'Courier New', monospace"

TEXT_SAFETY = 1.08


@dataclass(frozen=True)
class Theme:
    name: str
    paper: str
    surface: str
    ink: str
    muted: str
    accent: str
    focal_fill: str
    hairline: str
    focal_stroke: str


LIGHT = Theme(
    name="light",
    paper="#f5f5f5",
    surface="#ffffff",
    ink="#2d3142",
    muted="#5b6070",
    accent="#bf4520",
    focal_fill="#fbf3f0",
    hairline="#2d3142",
    focal_stroke="#bf4520",
)

DARK = Theme(
    name="dark",
    paper="#1b1917",
    surface="#22201e",
    ink="#f3efea",
    muted="#aba398",
    accent="#d97757",
    focal_fill="#2f2420",
    hairline="#f3efea",
    focal_stroke="#d97757",
)

THEMES = {"light": LIGHT, "dark": DARK}


def _theme(name: str) -> Theme:
    return THEMES.get(str(name).lower(), LIGHT)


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


def _snap(value: float, grid: int = GRID) -> float:
    return float(round(value / grid) * grid)


def _snap_up(value: float, grid: int = GRID) -> float:
    return float(math.ceil(value / grid) * grid)


def _fmt(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text if text not in {"", "-0"} else "0"


def _esc(value: Any) -> str:
    return escape(str(value), {'"': "&quot;", "'": "&apos;"})


# ---------------------------------------------------------------------------
# Text measurement (bundled Carlito, built-in fallback)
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


@lru_cache(maxsize=1)
def default_measurer() -> TextMeasurer:
    return TextMeasurer()


def _hard_break(word: str, max_width: float, measurer: TextMeasurer, size: float, family: str) -> list[str]:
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


def _ellipsize_width(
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


def _wrap_text(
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
            tokens.extend(_hard_break(word, max_width, measurer, size, family))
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
        lines[-1] = _ellipsize_width(lines[-1], max_width, measurer, size, family)
    return lines, truncated


# ---------------------------------------------------------------------------
# Node metrics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _KindMetrics:
    min_w: float
    max_w: float
    inset_x: float
    inset_y: float
    min_h: float
    extra_h: float = 0.0
    radius: float = 8.0
    chamfer: float = 0.0


_KIND_METRICS: dict[str, _KindMetrics] = {
    "start_end": _KindMetrics(116, 240, 26, 12, 52, radius=0),
    "step": _KindMetrics(136, 264, 20, 14, 56, radius=8),
    "decision": _KindMetrics(176, 300, 24, 22, 80, radius=0, chamfer=14),
    "store": _KindMetrics(152, 264, 20, 16, 68, extra_h=12, radius=10),
    "external": _KindMetrics(136, 264, 20, 14, 56, radius=8),
}

_KIND_ALIASES = {
    "start": "start_end",
    "end": "start_end",
    "startend": "start_end",
    "terminal": "start_end",
    "process": "step",
    "action": "step",
    "condition": "decision",
    "choice": "decision",
    "data": "store",
    "database": "store",
    "system": "external",
}


def _kind(node: Mapping[str, Any]) -> str:
    raw = str(node.get("kind") or "").strip().lower().replace("-", "_").replace(" ", "_")
    raw = _KIND_ALIASES.get(raw, raw)
    return raw if raw in _KIND_METRICS else "step"


@dataclass(frozen=True)
class _NodeSize:
    w: float
    h: float
    lines: tuple[str, ...]
    sublines: tuple[str, ...]
    kind: str


def _size_node(node: Mapping[str, Any], measurer: TextMeasurer) -> _NodeSize:
    kind = _kind(node)
    metrics = _KIND_METRICS[kind]
    label = str(node.get("label") or node.get("id") or "")
    sublabel = str(node.get("sublabel") or "")

    label_width = measurer.width(label, LABEL_SIZE, "sans")
    sublabel_width = measurer.width(sublabel, SUBLABEL_SIZE, "mono") if sublabel else 0.0
    natural = max(label_width, sublabel_width) + 2 * metrics.inset_x
    width = _snap_up(min(max(natural, metrics.min_w), metrics.max_w))

    def wrap_at(candidate_width: float) -> tuple[list[str], list[str], bool]:
        inner_width = candidate_width - 2 * metrics.inset_x
        label_lines, truncated = _wrap_text(
            label, inner_width, measurer, LABEL_SIZE, "sans", MAX_LABEL_LINES
        )
        sub_lines, _ = _wrap_text(
            sublabel, inner_width, measurer, SUBLABEL_SIZE, "mono", MAX_SUBLABEL_LINES
        )
        return label_lines, sub_lines, truncated

    lines, sublines, truncated = wrap_at(width)
    if truncated and width < metrics.max_w:
        width = _snap_up(metrics.max_w)
        lines, sublines, truncated = wrap_at(width)

    block = len(lines) * LABEL_LINE_HEIGHT
    if sublines:
        block += SUBLABEL_GAP + len(sublines) * SUBLABEL_LINE_HEIGHT
    height = _snap_up(max(metrics.min_h, 2 * metrics.inset_y + block + metrics.extra_h))
    # Guarantee the measured text block fits the usable inner height.
    while height - 2 * metrics.inset_y - metrics.extra_h < block:
        height += GRID
    return _NodeSize(width, height, tuple(lines), tuple(sublines), kind)


# ---------------------------------------------------------------------------
# Layout data model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NodeLayout:
    id: str
    kind: str
    focal: bool
    rect: Rect
    inner: Rect
    label_lines: tuple[str, ...]
    sublabel_lines: tuple[str, ...]
    attachments: Mapping[str, tuple[Point, ...]] = field(default_factory=dict)
    ordinal: int = 0

    @property
    def text_height(self) -> float:
        block = len(self.label_lines) * LABEL_LINE_HEIGHT
        if self.sublabel_lines:
            block += SUBLABEL_GAP + len(self.sublabel_lines) * SUBLABEL_LINE_HEIGHT
        return block


@dataclass(frozen=True)
class EdgeLayout:
    source: str
    target: str
    label: str
    style: str
    is_back: bool
    points: tuple[Point, ...]
    segments: tuple[tuple[Point, Point], ...]
    label_rect: Rect | None = None
    emphasis: bool = False

    @property
    def dashed(self) -> bool:
        return self.style == "dashed"


@dataclass(frozen=True)
class GroupLayout:
    """An architectural zone or swimlane band drawn behind its member nodes."""

    id: str
    title: str
    rect: Rect


@dataclass(frozen=True)
class DiagramLayout:
    key: str
    width: float
    height: float
    direction: str
    theme: str
    title: str
    subtitle: str
    note: str
    title_lines: tuple[str, ...]
    subtitle_baseline: float
    note_lines: tuple[str, ...]
    note_rect: Rect | None
    nodes: tuple[NodeLayout, ...]
    edges: tuple[EdgeLayout, ...]
    header_bottom: float
    style: str = "flowchart"
    groups: tuple[GroupLayout, ...] = ()


# ---------------------------------------------------------------------------
# Graph analysis
# ---------------------------------------------------------------------------


def _find_back_edges(node_ids: Sequence[str], edges: Sequence[Mapping[str, Any]]) -> set[tuple[str, str]]:
    adjacency: dict[str, list[str]] = {node_id: [] for node_id in node_ids}
    for edge in edges:
        source, target = edge.get("from"), edge.get("to")
        if source in adjacency and target in adjacency:
            adjacency[source].append(target)
    state: dict[str, int] = {}
    back: set[tuple[str, str]] = set()

    def visit(node_id: str) -> None:
        state[node_id] = 1
        for neighbour in adjacency[node_id]:
            marker = state.get(neighbour, 0)
            if marker == 0:
                visit(neighbour)
            elif marker == 1:
                back.add((node_id, neighbour))
        state[node_id] = 2

    for node_id in node_ids:
        if state.get(node_id, 0) == 0:
            visit(node_id)
    return back


def _ranks(
    node_ids: Sequence[str], edges: Sequence[Mapping[str, Any]]
) -> dict[str, int]:
    adjacency: dict[str, list[str]] = {node_id: [] for node_id in node_ids}
    for edge in edges:
        source, target = edge.get("from"), edge.get("to")
        if source in adjacency and target in adjacency and source != target:
            adjacency[source].append(target)
    order = topological_order(node_ids, [(e.get("from", ""), e.get("to", "")) for e in edges])
    rank = {node_id: 0 for node_id in node_ids}
    for node_id in order:
        for neighbour in adjacency[node_id]:
            rank[neighbour] = max(rank[neighbour], rank[node_id] + 1)
    return rank


def _order_layers(
    node_ids: Sequence[str],
    layers: list[list[str]],
    edges: Sequence[Mapping[str, Any]],
    passes: int = 4,
) -> list[list[str]]:
    neighbours: dict[str, list[str]] = {node_id: [] for node_id in node_ids}
    for edge in edges:
        source, target = edge.get("from"), edge.get("to")
        if source in neighbours and target in neighbours and source != target:
            neighbours[source].append(target)
            neighbours[target].append(source)
    count = len(layers)
    for pass_index in range(passes):
        positions: dict[str, int] = {}
        for layer in layers:
            for index, node_id in enumerate(layer):
                positions[node_id] = index
        rank_order = range(count) if pass_index % 2 == 0 else range(count - 1, -1, -1)
        for rank in rank_order:
            adjacent_rank = rank - 1 if pass_index % 2 == 0 else rank + 1
            if not 0 <= adjacent_rank < count:
                continue
            adjacent = set(layers[adjacent_rank])
            current = list(layers[rank])
            index_of = {node_id: index for index, node_id in enumerate(current)}

            def sort_key(node_id: str) -> tuple[float, int]:
                values = [positions[n] for n in neighbours[node_id] if n in adjacent]
                barycenter = sum(values) / len(values) if values else float(index_of[node_id])
                return (barycenter, index_of[node_id])

            layers[rank] = sorted(current, key=sort_key)
    return layers


# ---------------------------------------------------------------------------
# Routing helpers
# ---------------------------------------------------------------------------


def _fan(length: float, count: int) -> list[float]:
    """Fanned offsets along a side using ``L * k / (N + 1)``."""
    if count <= 1:
        return [length / 2.0]
    even = [length * (index + 1) / (count + 1) for index in range(count)]
    if length / (count + 1) >= MIN_ATTACH_GAP:
        return even
    span = MIN_ATTACH_GAP * (count - 1)
    if span <= length - 8:
        start = (length - span) / 2.0
        return [start + MIN_ATTACH_GAP * index for index in range(count)]
    return even


def _lane_positions(low: float, high: float, count: int) -> list[float]:
    low, high = low + 14.0, high - 14.0
    if high <= low:
        centre = (low + high) / 2.0
        return [_snap(centre) for _ in range(count)]
    if count == 1:
        return [_snap((low + high) / 2.0)]
    needed = PARALLEL_OFFSET * (count - 1)
    if needed <= high - low:
        start = _snap((low + high) / 2.0 - needed / 2.0)
        start = min(max(start, low), high - needed)
        return [start + PARALLEL_OFFSET * index for index in range(count)]
    step = (high - low) / (count - 1)
    return [low + step * index for index in range(count)]


def _simplify(points: Iterable[Any]) -> list[Any]:
    """Drop repeated points and collinear middles, preserving the input type."""

    def coords(point: Any) -> tuple[float, float]:
        if isinstance(point, Point):
            return (point.x, point.y)
        return (float(point[0]), float(point[1]))

    items = list(points)
    result: list[Any] = []
    for point in items:
        if result:
            previous = coords(result[-1])
            current = coords(point)
            if abs(previous[0] - current[0]) < 1e-9 and abs(previous[1] - current[1]) < 1e-9:
                continue
        result.append(point)
    index = 1
    while index < len(result) - 1:
        ax, ay = coords(result[index - 1])
        bx, by = coords(result[index])
        cx, cy = coords(result[index + 1])
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if abs(cross) < 1e-9:
            result.pop(index)
        else:
            index += 1
    return result


def _rounded_path(points: Sequence[Point], radius: float = CORNER_RADIUS) -> str:
    if not points:
        return ""
    if len(points) == 1:
        return f"M {_fmt(points[0].x)} {_fmt(points[0].y)}"
    parts = [f"M {_fmt(points[0].x)} {_fmt(points[0].y)}"]
    for index in range(1, len(points) - 1):
        previous, corner, following = points[index - 1], points[index], points[index + 1]
        length_in = math.hypot(corner.x - previous.x, corner.y - previous.y)
        length_out = math.hypot(following.x - corner.x, following.y - corner.y)
        local = min(radius, length_in / 2.0, length_out / 2.0)
        if local < 3.0:
            parts.append(f"L {_fmt(corner.x)} {_fmt(corner.y)}")
            continue
        if local < MIN_CORNER_RADIUS:
            local = max(3.0, local)
        start = Point(
            corner.x + (previous.x - corner.x) * local / length_in,
            corner.y + (previous.y - corner.y) * local / length_in,
        )
        end = Point(
            corner.x + (following.x - corner.x) * local / length_out,
            corner.y + (following.y - corner.y) * local / length_out,
        )
        parts.append(f"L {_fmt(start.x)} {_fmt(start.y)}")
        parts.append(
            f"Q {_fmt(corner.x)} {_fmt(corner.y)} {_fmt(end.x)} {_fmt(end.y)}"
        )
    last = points[-1]
    parts.append(f"L {_fmt(last.x)} {_fmt(last.y)}")
    return " ".join(parts)


def _arrow_points(points: Sequence[Point]) -> str:
    tip = points[-1]
    previous = points[-2] if len(points) > 1 else Point(tip.x, tip.y - 1)
    dx, dy = tip.x - previous.x, tip.y - previous.y
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    base_x, base_y = tip.x - ux * ARROW_LENGTH, tip.y - uy * ARROW_LENGTH
    nx, ny = -uy, ux
    p1 = (base_x + nx * ARROW_HALF_WIDTH, base_y + ny * ARROW_HALF_WIDTH)
    p2 = (base_x - nx * ARROW_HALF_WIDTH, base_y - ny * ARROW_HALF_WIDTH)
    return (
        f"{_fmt(tip.x)},{_fmt(tip.y)} "
        f"{_fmt(p1[0])},{_fmt(p1[1])} "
        f"{_fmt(p2[0])},{_fmt(p2[1])}"
    )


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


def _diagram_key(diagram: Mapping[str, Any], index: int) -> str:
    payload = json.dumps(
        {"index": index, "diagram": diagram},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return "fc-" + hashlib.sha1(payload.encode("utf-8")).hexdigest()[:8]


MAX_LR_RANKS = 5
MAX_LR_WIDTH = 1250.0
MAX_LR_SOFT_WIDTH = 1050.0
MAX_LR_ASPECT = 2.4


def _graph_for_orientation(diagram: Mapping[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
    """Filtered node ids and edges, matching the layout pipeline exactly."""
    node_ids = [
        str(node["id"])
        for node in (diagram.get("nodes") or [])
        if isinstance(node, dict) and node.get("id")
    ]
    node_id_set = set(node_ids)
    edges = [
        edge
        for edge in (diagram.get("edges") or [])
        if isinstance(edge, dict)
        and edge.get("from")
        and edge.get("to")
        and str(edge["from"]) in node_id_set
        and str(edge["to"]) in node_id_set
        and str(edge["from"]) != str(edge["to"])
    ]
    return node_ids, edges


def _lr_rank_count(diagram: Mapping[str, Any]) -> int:
    """Number of layers an ``LR`` layout would use (back-edges excluded)."""
    node_ids, edges = _graph_for_orientation(diagram)
    if not node_ids:
        return 0
    back_pairs = _find_back_edges(node_ids, edges)
    forward_edges = [
        edge for edge in edges if (str(edge["from"]), str(edge["to"])) not in back_pairs
    ]
    return max(_ranks(node_ids, forward_edges).values()) + 1


def _normalise_render_style(style: Any) -> str:
    text = str(style or "").strip().lower().replace("-", "_")
    return text if text in RENDER_STYLES else "flowchart"


def layout_diagram(
    diagram: Mapping[str, Any],
    theme: str = "light",
    *,
    measurer: TextMeasurer | None = None,
    index: int = 0,
    auto_orient: bool = True,
    style: str = "flowchart",
) -> DiagramLayout:
    """Compute deterministic layout metadata for one diagram.

    ``LR`` diagrams are auto-oriented to ``TD`` when the horizontal layout is a
    wide ribbon: more than five ranks, wider than 1250 px, or wider than 1050 px
    with an aspect ratio above 2.4. A compact 3-5 stage single-row flow therefore
    stays horizontal. Pass ``auto_orient=False`` in low-level tests that assert
    the explicit left-to-right routing invariants.

    ``style`` selects a Phase-1 editorial variant: ``architecture`` and
    ``swimlane`` draw parsed ``subgraph`` groups as zones/bands,
    ``dp_integration`` and ``process`` force a left-to-right strip, and
    ``procedure_chart`` forces a numbered top-down procedure.
    """
    measurer = measurer or default_measurer()
    style_name = _normalise_render_style(style)
    diagram_key = _diagram_key(diagram, index)
    direction = "LR" if str(diagram.get("direction", "TD")).strip().upper() == "LR" else "TD"
    if style_name in ("dp_integration", "process"):
        direction = "LR"
        auto_orient = False
    elif style_name == "procedure_chart":
        direction = "TD"
        auto_orient = False
    if direction == "LR" and auto_orient:
        if _lr_rank_count(diagram) > MAX_LR_RANKS:
            direction = "TD"
        else:
            probe = _layout_diagram(diagram, theme, "LR", diagram_key, measurer, style_name)
            aspect = probe.width / max(probe.height, 1.0)
            if not (
                probe.width > MAX_LR_WIDTH
                or (probe.width > MAX_LR_SOFT_WIDTH and aspect > MAX_LR_ASPECT)
            ):
                return probe
            direction = "TD"
    return _layout_diagram(diagram, theme, direction, diagram_key, measurer, style_name)


def effective_directions(
    diagrams: Sequence[Mapping[str, Any]],
    theme: str = "light",
    *,
    measurer: TextMeasurer | None = None,
    auto_orient: bool = True,
) -> list[str]:
    """Resolve each diagram's post-``auto_orient`` direction (``TD``/``LR``)."""
    measurer = measurer or default_measurer()
    return [
        layout_diagram(
            diagram, theme, measurer=measurer, index=index, auto_orient=auto_orient
        ).direction
        for index, diagram in enumerate(diagrams)
    ]


def diagram_to_mermaid(
    diagram: Mapping[str, Any],
    theme: str = "light",
    *,
    measurer: TextMeasurer | None = None,
    auto_orient: bool = True,
) -> str:
    """Compile a diagram to Mermaid using its effective (auto-oriented) direction."""
    layout = layout_diagram(
        diagram, theme, measurer=measurer, auto_orient=auto_orient
    )
    return _diagram_to_mermaid_spec(diagram, layout.direction)


def _layout_diagram(
    diagram: Mapping[str, Any],
    theme: str,
    direction: str,
    diagram_key: str,
    measurer: TextMeasurer,
    style: str = "flowchart",
) -> DiagramLayout:
    """Layout one diagram in the direction chosen by :func:`layout_diagram`."""
    theme_obj = _theme(theme)
    style_name = _normalise_render_style(style)

    node_specs = [
        node
        for node in (diagram.get("nodes") or [])
        if isinstance(node, dict) and node.get("id")
    ]
    edge_specs = [
        edge
        for edge in (diagram.get("edges") or [])
        if isinstance(edge, dict) and edge.get("from") and edge.get("to")
    ]
    node_ids = [str(node["id"]) for node in node_specs]
    node_id_set = set(node_ids)
    edge_specs = [
        edge
        for edge in edge_specs
        if str(edge["from"]) in node_id_set
        and str(edge["to"]) in node_id_set
        and str(edge["from"]) != str(edge["to"])
    ]

    title = str(diagram.get("title") or "Flowchart")
    subtitle = str(diagram.get("subtitle") or "")
    note = str(diagram.get("note") or "")

    title_lines, _ = _wrap_text(
        title, TITLE_MAX_WIDTH, measurer, TITLE_SIZE, "serif", MAX_TITLE_LINES
    )
    if not title_lines:
        title_lines = ["Flowchart"]

    note_width_cap = NOTE_MAX_WIDTH
    note_lines, _ = _wrap_text(
        note, note_width_cap - 2 * NOTE_PADDING, measurer, NOTE_SIZE, "serif", 6
    )
    note_card_w = 0.0
    note_card_h = 0.0
    if note_lines:
        note_text_w = max(measurer.width(line, NOTE_SIZE, "serif") for line in note_lines)
        note_card_w = _snap_up(min(max(note_text_w + 2 * NOTE_PADDING + 6, 240), 600))
        note_card_h = _snap_up(len(note_lines) * NOTE_LINE_HEIGHT + 2 * NOTE_PADDING)

    title_w = max(
        (measurer.width(line, TITLE_SIZE, "serif") for line in title_lines), default=0.0
    )
    subtitle_w = measurer.width(subtitle, SUBTITLE_SIZE, "mono") if subtitle else 0.0
    header_w = max(title_w, subtitle_w, note_card_w)
    title_h = len(title_lines) * TITLE_LINE_HEIGHT
    subtitle_h = (10 + SUBTITLE_LINE_HEIGHT) if subtitle else 0.0
    note_h = (16 + note_card_h) if note_lines else 0.0
    header_h = max(title_h + subtitle_h + note_h, TITLE_LINE_HEIGHT)

    if not node_specs:
        width = _snap_up(max(MIN_CANVAS_WIDTH, header_w + 2 * MARGIN))
        height = _snap_up(max(MIN_CANVAS_HEIGHT, MARGIN + header_h + MARGIN))
        note_rect = None
        if note_lines:
            note_rect = Rect(
                MARGIN,
                MARGIN + title_h + subtitle_h + 16,
                note_card_w,
                note_card_h,
            )
        return DiagramLayout(
            key=diagram_key,
            width=width,
            height=height,
            direction=direction,
            theme=theme_obj.name,
            title=title,
            subtitle=subtitle,
            note=note,
            title_lines=tuple(title_lines),
            subtitle_baseline=MARGIN + title_h + 4 + SUBTITLE_SIZE * 0.82,
            note_lines=tuple(note_lines),
            note_rect=note_rect,
            nodes=(),
            edges=(),
            header_bottom=MARGIN + header_h,
            style=style_name,
        )

    sizes = {str(node["id"]): _size_node(node, measurer) for node in node_specs}
    specs_by_id = {str(node["id"]): node for node in node_specs}

    back_pairs = _find_back_edges(node_ids, edge_specs)
    forward_edges = [
        edge for edge in edge_specs if (str(edge["from"]), str(edge["to"])) not in back_pairs
    ]
    rank = _ranks(node_ids, forward_edges)
    rank_count = max(rank.values()) + 1

    layers: list[list[str]] = [[] for _ in range(rank_count)]
    for node_id in node_ids:
        layers[rank[node_id]].append(node_id)
    layers = _order_layers(node_ids, layers, edge_specs)

    ordinal_of: dict[str, int] = {}
    for layer in layers:
        for node_id in layer:
            ordinal_of[node_id] = len(ordinal_of) + 1

    # --- geometry in layout space: u = main axis, v = cross axis -------------
    def main_extent(node_id: str) -> float:
        size = sizes[node_id]
        return size.h if direction == "TD" else size.w

    def cross_extent(node_id: str) -> float:
        size = sizes[node_id]
        return size.w if direction == "TD" else size.h

    layer_main = [max(main_extent(n) for n in layer) for layer in layers]
    layer_cross_total = [
        sum(cross_extent(n) for n in layer) + CROSS_GAP * (len(layer) - 1) for layer in layers
    ]
    content_cross = max(layer_cross_total) if layer_cross_total else 0.0

    main_start: list[float] = []
    cursor = 0.0
    rank_gap = RANK_GAPS.get(style_name, RANK_GAP)
    for extent in layer_main:
        main_start.append(cursor)
        cursor += extent + rank_gap

    uv: dict[str, tuple[float, float, float, float]] = {}
    for rank_index, layer in enumerate(layers):
        total = layer_cross_total[rank_index]
        cross_cursor = (content_cross - total) / 2.0
        for node_id in layer:
            cross = cross_extent(node_id)
            main = main_extent(node_id)
            u0 = main_start[rank_index] + (layer_main[rank_index] - main) / 2.0
            u1 = u0 + main
            v0 = cross_cursor
            v1 = v0 + cross
            cross_cursor += cross + CROSS_GAP
            uv[node_id] = (u0, u1, v0, v1)

    content_u_min = min(v[0] for v in uv.values())
    content_v_min = min(v[2] for v in uv.values())
    content_v_max = max(v[3] for v in uv.values())

    # --- attachment sides and fanned points ---------------------------------
    edge_roles: list[tuple[str, str]] = []
    groups: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for edge_index, edge in enumerate(edge_specs):
        source, target = str(edge["from"]), str(edge["to"])
        is_back = (source, target) in back_pairs
        source_side = "main_start" if is_back else "main_end"
        target_side = "main_start"
        edge_roles.append((source_side, target_side))
        groups.setdefault((source, source_side), []).append((edge_index, "source"))
        groups.setdefault((target, target_side), []).append((edge_index, "target"))

    attach: dict[tuple[int, str], tuple[float, float]] = {}
    for (node_id, side), members in groups.items():
        u0, u1, v0, v1 = uv[node_id]
        offsets = _fan(v1 - v0, len(members))
        for (edge_index, role), offset in zip(members, offsets):
            v = v0 + offset
            u = u0 if side == "main_start" else u1
            attach[(edge_index, role)] = (v, u)

    # Straighten tiny jogs: when source and target attachment coordinates are
    # within 12px, share the source coordinate (clamped to the target's side and
    # to the sibling spacing budget) so short elbows never become stubs.
    for edge_index, edge in enumerate(edge_specs):
        source_v = attach[(edge_index, "source")][0]
        target_v, target_u = attach[(edge_index, "target")]
        if abs(source_v - target_v) >= MIN_ATTACH_GAP:
            continue
        target = str(edge["to"])
        target_side = edge_roles[edge_index][1]
        low, high = uv[target][2] + 4.0, uv[target][3] - 4.0
        if low > high:
            continue
        common = min(max(source_v, low), high)
        if abs(common - target_v) >= MIN_ATTACH_GAP:
            continue
        siblings = [
            attach[(other_index, other_role)][0]
            for other_index, other_role in groups[(target, target_side)]
            if (other_index, other_role) != (edge_index, "target")
        ]
        if any(abs(common - sibling) < MIN_ATTACH_GAP for sibling in siblings):
            continue
        attach[(edge_index, "target")] = (common, target_u)

    attachments: dict[str, dict[str, list[Point]]] = {node_id: {} for node_id in node_ids}
    for edge_index, edge in enumerate(edge_specs):
        for role in ("source", "target"):
            node_id = str(edge["from"] if role == "source" else edge["to"])
            side = edge_roles[edge_index][0 if role == "source" else 1]
            v, u = attach[(edge_index, role)]
            point = Point(v, u) if direction == "TD" else Point(u, v)
            attachments[node_id].setdefault(side, []).append(point)

    # --- lanes, channels, outer gutters ------------------------------------
    gap_users: dict[int, list[tuple[int, str]]] = {}
    channel_edges: list[int] = []
    outer_keys: list[tuple[int, str]] = []

    for edge_index, edge in enumerate(edge_specs):
        source, target = str(edge["from"]), str(edge["to"])
        source_rank, target_rank = rank[source], rank[target]
        is_back = (source, target) in back_pairs
        if is_back:
            key_exit = (edge_index, "exit")
            gap_users.setdefault(source_rank - 1, []).append(key_exit)
            key_entry = (edge_index, "entry")
            if target_rank == 0:
                outer_keys.append(key_entry)
            else:
                gap_users.setdefault(target_rank - 1, []).append(key_entry)
            channel_edges.append(edge_index)
            continue
        distance = target_rank - source_rank
        key_exit = (edge_index, "exit")
        gap_users.setdefault(source_rank, []).append(key_exit)
        if distance > 1:
            key_entry = (edge_index, "entry")
            gap_users.setdefault(target_rank - 1, []).append(key_entry)
            channel_edges.append(edge_index)

    lane_of: dict[tuple[int, str], float] = {}
    for gap, keys in gap_users.items():
        low = max(uv[n][1] for n in layers[gap])
        high = min(uv[n][0] for n in layers[gap + 1])
        for lane_key, position in zip(keys, _lane_positions(low, high, len(keys))):
            lane_of[lane_key] = position

    outer_of: dict[tuple[int, str], float] = {}
    for slot, outer_key in enumerate(outer_keys):
        outer_of[outer_key] = _snap(content_u_min - CHANNEL_OFFSET - PARALLEL_OFFSET * slot)

    channel_of: dict[int, float] = {}
    left_slot = right_slot = 0
    centre_v = (content_v_min + content_v_max) / 2.0
    for edge_index in channel_edges:
        source = str(edge_specs[edge_index]["from"])
        u0, u1, v0, v1 = uv[source]
        if (v0 + v1) / 2.0 <= centre_v:
            channel_of[edge_index] = _snap(content_v_min - CHANNEL_OFFSET - PARALLEL_OFFSET * left_slot)
            left_slot += 1
        else:
            channel_of[edge_index] = _snap(content_v_max + CHANNEL_OFFSET + PARALLEL_OFFSET * right_slot)
            right_slot += 1

    # --- route --------------------------------------------------------------
    routes_uv: list[list[tuple[float, float]]] = []
    for edge_index, edge in enumerate(edge_specs):
        source, target = str(edge["from"]), str(edge["to"])
        source_rank, target_rank = rank[source], rank[target]
        is_back = (source, target) in back_pairs
        source_side, target_side = edge_roles[edge_index]
        source_v, source_u = attach[(edge_index, "source")]
        target_v, target_u = attach[(edge_index, "target")]
        if is_back:
            lane_exit = lane_of[(edge_index, "exit")]
            lane_entry = (
                outer_of[(edge_index, "entry")]
                if target_rank == 0
                else lane_of[(edge_index, "entry")]
            )
            channel = channel_of[edge_index]
            points = [
                (source_v, source_u),
                (source_v, lane_exit),
                (channel, lane_exit),
                (channel, lane_entry),
                (target_v, lane_entry),
                (target_v, target_u),
            ]
        elif target_rank - source_rank == 1:
            lane = lane_of[(edge_index, "exit")]
            points = [
                (source_v, source_u),
                (source_v, lane),
                (target_v, lane),
                (target_v, target_u),
            ]
        else:
            lane_exit = lane_of[(edge_index, "exit")]
            lane_entry = lane_of[(edge_index, "entry")]
            channel = channel_of[edge_index]
            points = [
                (source_v, source_u),
                (source_v, lane_exit),
                (channel, lane_exit),
                (channel, lane_entry),
                (target_v, lane_entry),
                (target_v, target_u),
            ]
        routes_uv.append(_simplify(points))

    # --- to absolute coordinates -------------------------------------------
    def to_xy(point: tuple[float, float]) -> Point:
        v, u = point
        return Point(v, u) if direction == "TD" else Point(u, v)

    node_rects: dict[str, Rect] = {}
    for node_id in node_ids:
        u0, u1, v0, v1 = uv[node_id]
        if direction == "TD":
            node_rects[node_id] = Rect(v0, u0, v1 - v0, u1 - u0)
        else:
            node_rects[node_id] = Rect(u0, v0, u1 - u0, v1 - v0)

    # --- edge labels on unobstructed segments -------------------------------
    def rect_overlaps_node(rect: Rect, pad: float = 2.0) -> bool:
        for node_rect in node_rects.values():
            if (
                rect.x < node_rect.right - pad
                and rect.right > node_rect.x + pad
                and rect.y < node_rect.bottom - pad
                and rect.bottom > node_rect.y + pad
            ):
                return True
        return False

    def fit_mask(rect: Rect) -> Rect | None:
        """Nudge a label mask sideways into the nearest node-free corridor."""
        if not rect_overlaps_node(rect):
            return rect
        blocked = sorted(
            (node_rect.x, node_rect.right)
            for node_rect in node_rects.values()
            if node_rect.y < rect.bottom and node_rect.bottom > rect.y
        )
        low = min((node_rect.x for node_rect in node_rects.values()), default=0.0) - 400.0
        high = max((node_rect.right for node_rect in node_rects.values()), default=0.0) + 400.0
        intervals: list[tuple[float, float]] = []
        cursor = low
        for left, right in blocked:
            if left > cursor:
                intervals.append((cursor, left))
            cursor = max(cursor, right)
        intervals.append((cursor, high))
        best_rect: Rect | None = None
        best_shift: float | None = None
        for left, right in intervals:
            if right - left < rect.w + 4:
                continue
            centre = min(
                max(rect.cx, left + rect.w / 2.0 + 2.0),
                right - rect.w / 2.0 - 2.0,
            )
            candidate = Rect(centre - rect.w / 2.0, rect.y, rect.w, rect.h)
            if rect_overlaps_node(candidate):
                continue
            shift = abs(centre - rect.cx)
            if best_shift is None or shift < best_shift:
                best_shift, best_rect = shift, candidate
        return best_rect

    def place_label(edge: Mapping[str, Any], points: Sequence[Point]) -> Rect | None:
        label = str(edge.get("label") or "").strip()
        if not label:
            return None
        text_w = measurer.width(label, EDGE_LABEL_SIZE, "mono")
        mask_w = _snap_up(text_w + 2 * EDGE_LABEL_PADDING)
        segments = list(zip(points, points[1:]))
        best: tuple[float, float, Point, Rect] | None = None
        fallback: tuple[float, Point, Rect] | None = None
        for start, end in segments:
            length = abs(end.x - start.x) + abs(end.y - start.y)
            middle = Point((start.x + end.x) / 2.0, (start.y + end.y) / 2.0)
            candidate = Rect(
                _snap(middle.x - mask_w / 2.0),
                _snap(middle.y - EDGE_LABEL_HEIGHT / 2.0),
                mask_w,
                EDGE_LABEL_HEIGHT,
            )
            if fallback is None or length > fallback[0]:
                fallback = (length, middle, candidate)
            if length < mask_w + 24:
                continue
            fitted = fit_mask(candidate)
            if fitted is None:
                continue
            horizontal = abs(end.y - start.y) < 1e-6
            score = length * (2.0 if horizontal else 1.0)
            if best is None or score > best[0]:
                best = (score, length, middle, fitted)
        if best is not None:
            return best[3]
        if fallback is None:
            return None
        # Nothing fully clear was available: keep the label on the longest run
        # rather than dropping the editorial annotation.
        return fit_mask(fallback[2]) or fallback[2]

    edge_layouts: list[EdgeLayout] = []
    label_rects: list[Rect] = []
    for edge_index, edge in enumerate(edge_specs):
        source, target = str(edge["from"]), str(edge["to"])
        points = tuple(to_xy(point) for point in routes_uv[edge_index])
        points = tuple(_simplify(points))
        label_rect = place_label(edge, points)
        if label_rect is not None:
            label_rects.append(label_rect)
        segments = tuple(zip(points, points[1:]))
        edge_layouts.append(
            EdgeLayout(
                source=source,
                target=target,
                label=str(edge.get("label") or "").strip(),
                style="dashed" if str(edge.get("style") or "").lower() == "dashed" else "solid",
                is_back=(source, target) in back_pairs,
                points=points,
                segments=segments,
                label_rect=label_rect,
                emphasis=bool(edge.get("emphasis")),
            )
        )

    # --- architectural zones / swimlane bands -------------------------------
    raw_groups = diagram.get("groups") or []
    group_rects: list[GroupLayout] = []
    if raw_groups and style_name in ("architecture", "swimlane", "dp_integration"):
        node_min_x = min(rect.x for rect in node_rects.values())
        node_max_x = max(rect.right for rect in node_rects.values())
        node_min_y = min(rect.y for rect in node_rects.values())
        node_max_y = max(rect.bottom for rect in node_rects.values())
        for raw_group in raw_groups:
            if not isinstance(raw_group, Mapping):
                continue
            members = [
                node_rects[str(node_id)]
                for node_id in (raw_group.get("nodes") or [])
                if str(node_id) in node_rects
            ]
            if not members:
                continue
            gx0 = min(rect.x for rect in members)
            gx1 = max(rect.right for rect in members)
            gy0 = min(rect.y for rect in members)
            gy1 = max(rect.bottom for rect in members)
            if style_name == "swimlane":
                if direction == "TD":
                    gx0, gx1 = node_min_x, node_max_x
                else:
                    gy0, gy1 = node_min_y, node_max_y
            gx0 -= GROUP_PADDING + (GROUP_HEADER if style_name == "swimlane" else 0.0)
            gx1 += GROUP_PADDING
            gy0 -= GROUP_PADDING + GROUP_HEADER
            gy1 += GROUP_PADDING
            group_rects.append(
                GroupLayout(
                    id=str(raw_group.get("id") or ""),
                    title=str(raw_group.get("title") or raw_group.get("id") or ""),
                    rect=Rect(gx0, gy0, gx1 - gx0, gy1 - gy0),
                )
            )

    # --- content bounds -----------------------------------------------------
    xs: list[float] = []
    ys: list[float] = []
    for rect in node_rects.values():
        xs.extend((rect.x, rect.right))
        ys.extend((rect.y, rect.bottom))
    for group in group_rects:
        xs.extend((group.rect.x, group.rect.right))
        ys.extend((group.rect.y, group.rect.bottom))
    for edge in edge_layouts:
        for point in edge.points:
            xs.extend((point.x - ARROW_LENGTH - 2, point.x + ARROW_LENGTH + 2))
            ys.extend((point.y - ARROW_LENGTH - 2, point.y + ARROW_LENGTH + 2))
        if edge.label_rect is not None:
            xs.extend((edge.label_rect.x, edge.label_rect.right))
            ys.extend((edge.label_rect.y, edge.label_rect.bottom))
    content_min_x, content_max_x = min(xs), max(xs)
    content_min_y, content_max_y = min(ys), max(ys)
    content_w = content_max_x - content_min_x
    content_h = content_max_y - content_min_y

    header_gap = HEADER_GAP + PARALLEL_OFFSET * len(outer_keys)
    canvas_w = _snap_up(
        max(MIN_CANVAS_WIDTH, header_w + 2 * MARGIN, content_w + 2 * MARGIN)
    )
    canvas_h = _snap_up(
        max(
            MIN_CANVAS_HEIGHT,
            MARGIN + header_h + header_gap + content_h + MARGIN,
        )
    )
    dx = (canvas_w - content_w) / 2.0 - content_min_x
    dy = MARGIN + header_h + header_gap - content_min_y

    def shift_point(point: Point) -> Point:
        return Point(point.x + dx, point.y + dy)

    def shift_rect(rect: Rect) -> Rect:
        return Rect(rect.x + dx, rect.y + dy, rect.w, rect.h)

    shifted_nodes: list[NodeLayout] = []
    for node_id in node_ids:
        size = sizes[node_id]
        rect = shift_rect(node_rects[node_id])
        metrics = _KIND_METRICS[size.kind]
        inner = Rect(
            rect.x + metrics.inset_x,
            rect.y + metrics.inset_y + metrics.extra_h,
            rect.w - 2 * metrics.inset_x,
            rect.h - 2 * metrics.inset_y - metrics.extra_h,
        )
        shifted_attachments = {
            side: tuple(shift_point(point) for point in points)
            for side, points in attachments.get(node_id, {}).items()
        }
        shifted_nodes.append(
            NodeLayout(
                id=node_id,
                kind=size.kind,
                focal=bool(specs_by_id[node_id].get("focal")),
                rect=rect,
                inner=inner,
                label_lines=size.lines,
                sublabel_lines=size.sublines,
                attachments=shifted_attachments,
                ordinal=ordinal_of.get(node_id, 0),
            )
        )

    shifted_groups = tuple(
        GroupLayout(
            id=group.id,
            title=group.title,
            rect=shift_rect(group.rect),
        )
        for group in group_rects
    )

    shifted_edges: list[EdgeLayout] = []
    for edge in edge_layouts:
        shifted_edges.append(
            EdgeLayout(
                source=edge.source,
                target=edge.target,
                label=edge.label,
                style=edge.style,
                is_back=edge.is_back,
                points=tuple(shift_point(point) for point in edge.points),
                segments=tuple(
                    (shift_point(start), shift_point(end)) for start, end in edge.segments
                ),
                label_rect=shift_rect(edge.label_rect) if edge.label_rect else None,
                emphasis=edge.emphasis,
            )
        )

    note_rect = None
    if note_lines:
        note_rect = Rect(
            MARGIN,
            MARGIN + title_h + subtitle_h + 16,
            note_card_w,
            note_card_h,
        )

    return DiagramLayout(
        key=diagram_key,
        width=canvas_w,
        height=canvas_h,
        direction=direction,
        theme=theme_obj.name,
        title=title,
        subtitle=subtitle,
        note=note,
        title_lines=tuple(title_lines),
        subtitle_baseline=MARGIN + title_h + 4 + SUBTITLE_SIZE * 0.82,
        note_lines=tuple(note_lines),
        note_rect=note_rect,
        nodes=tuple(shifted_nodes),
        edges=tuple(shifted_edges),
        header_bottom=MARGIN + header_h,
        style=style_name,
        groups=shifted_groups,
    )


# ---------------------------------------------------------------------------
# SVG rendering
# ---------------------------------------------------------------------------


def _node_shape(node: NodeLayout, theme: Theme) -> str:
    rect = node.rect
    fill = theme.focal_fill if node.focal else theme.surface
    stroke = theme.focal_stroke if node.focal else theme.hairline
    width = 2 if node.focal else 1
    dash = ' stroke-dasharray="6 5"' if node.kind == "external" else ""

    if node.kind == "start_end":
        radius = rect.h / 2.0
        return (
            f'<rect x="{_fmt(rect.x)}" y="{_fmt(rect.y)}" width="{_fmt(rect.w)}" '
            f'height="{_fmt(rect.h)}" rx="{_fmt(radius)}" ry="{_fmt(radius)}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{width}"{dash}/>'
        )
    if node.kind == "decision":
        chamfer = _KIND_METRICS["decision"].chamfer
        points = [
            (rect.x + chamfer, rect.y),
            (rect.right - chamfer, rect.y),
            (rect.right, rect.y + chamfer),
            (rect.right, rect.bottom - chamfer),
            (rect.right - chamfer, rect.bottom),
            (rect.x + chamfer, rect.bottom),
            (rect.x, rect.bottom - chamfer),
            (rect.x, rect.y + chamfer),
        ]
        polygon = " ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in points)
        return (
            f'<polygon points="{polygon}" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{width}"{dash}/>'
        )
    if node.kind == "store":
        radius_x = rect.w / 2.0
        radius_y = 7.0
        top = rect.y + radius_y
        bottom = rect.bottom - radius_y
        path = (
            f"M {_fmt(rect.x)} {_fmt(top)} "
            f"A {_fmt(radius_x)} {_fmt(radius_y)} 0 0 1 {_fmt(rect.right)} {_fmt(top)} "
            f"L {_fmt(rect.right)} {_fmt(bottom)} "
            f"A {_fmt(radius_x)} {_fmt(radius_y)} 0 0 1 {_fmt(rect.x)} {_fmt(bottom)} Z"
        )
        rim = (
            f"M {_fmt(rect.x)} {_fmt(top)} "
            f"A {_fmt(radius_x)} {_fmt(radius_y)} 0 0 1 {_fmt(rect.right)} {_fmt(top)}"
        )
        return (
            f'<path d="{path}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"{dash}/>'
            f'<path d="{rim}" fill="none" stroke="{stroke}" stroke-width="{width}"{dash}/>'
        )
    radius = 8
    return (
        f'<rect x="{_fmt(rect.x)}" y="{_fmt(rect.y)}" width="{_fmt(rect.w)}" '
        f'height="{_fmt(rect.h)}" rx="{radius}" ry="{radius}" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="{width}"{dash}/>'
    )


def _node_text(node: NodeLayout, theme: Theme, show_ordinal: bool = False) -> str:
    parts: list[str] = []
    if show_ordinal and node.ordinal:
        parts.append(
            f'<text x="{_fmt(node.inner.x)}" y="{_fmt(node.rect.y + 13)}" '
            f'font-family="{MONO_STACK}" font-size="8" letter-spacing="0.6" '
            f'fill="{theme.accent if node.focal else theme.muted}">'
            f"{node.ordinal:02d}</text>"
        )
    block = node.text_height
    top = node.inner.y + (node.inner.h - block) / 2.0
    label_color = theme.ink
    for index, line in enumerate(node.label_lines):
        baseline = top + LABEL_SIZE * 0.82 + index * LABEL_LINE_HEIGHT
        weight = ' font-weight="bold"' if node.focal else ""
        parts.append(
            f'<text x="{_fmt(node.inner.cx)}" y="{_fmt(baseline)}" '
            f'text-anchor="middle" font-family="{SANS_STACK}" '
            f'font-size="{_fmt(LABEL_SIZE)}" fill="{label_color}"{weight}>{_esc(line)}</text>'
        )
    if node.sublabel_lines:
        sub_top = top + len(node.label_lines) * LABEL_LINE_HEIGHT + SUBLABEL_GAP
        sub_color = theme.accent if node.focal else theme.muted
        for index, line in enumerate(node.sublabel_lines):
            baseline = sub_top + SUBLABEL_SIZE * 0.8 + index * SUBLABEL_LINE_HEIGHT
            parts.append(
                f'<text x="{_fmt(node.inner.cx)}" y="{_fmt(baseline)}" '
                f'text-anchor="middle" font-family="{MONO_STACK}" '
                f'font-size="{_fmt(SUBLABEL_SIZE)}" fill="{sub_color}">{_esc(line)}</text>'
            )
    return "".join(parts)


def _header_svg(layout: DiagramLayout, theme: Theme) -> str:
    parts = [f'<g id="{layout.key}-header">']
    title_y = MARGIN + TITLE_SIZE * 0.9
    for index, line in enumerate(layout.title_lines):
        parts.append(
            f'<text x="{MARGIN}" y="{_fmt(title_y + index * TITLE_LINE_HEIGHT)}" '
            f'font-family="{SERIF_STACK}" font-size="{_fmt(TITLE_SIZE)}" '
            f'font-weight="bold" fill="{theme.ink}">{_esc(line)}</text>'
        )
    if layout.subtitle:
        parts.append(
            f'<text x="{MARGIN}" y="{_fmt(layout.subtitle_baseline)}" '
            f'font-family="{MONO_STACK}" font-size="{_fmt(SUBTITLE_SIZE)}" '
            f'fill="{theme.muted}" letter-spacing="0.4">{_esc(layout.subtitle)}</text>'
        )
    if layout.note_rect is not None:
        rect = layout.note_rect
        parts.append(
            f'<rect x="{_fmt(rect.x)}" y="{_fmt(rect.y)}" width="{_fmt(rect.w)}" '
            f'height="{_fmt(rect.h)}" fill="{theme.surface}" stroke="none"/>'
        )
        parts.append(
            f'<rect x="{_fmt(rect.x)}" y="{_fmt(rect.y)}" width="3" '
            f'height="{_fmt(rect.h)}" fill="{theme.accent}" stroke="none"/>'
        )
        for index, line in enumerate(layout.note_lines):
            baseline = rect.y + NOTE_PADDING + NOTE_SIZE * 0.82 + index * NOTE_LINE_HEIGHT
            parts.append(
                f'<text x="{_fmt(rect.x + NOTE_PADDING + 6)}" y="{_fmt(baseline)}" '
                f'font-family="{SERIF_STACK}" font-size="{_fmt(NOTE_SIZE)}" '
                f'font-style="italic" fill="{theme.ink}">{_esc(line)}</text>'
            )
    parts.append("</g>")
    return "".join(parts)


def _groups_svg(layout: DiagramLayout, theme: Theme) -> str:
    """Draw architectural zones / swimlane bands behind nodes and edges."""
    if not layout.groups:
        return ""
    parts = [f'<g id="{layout.key}-groups">']
    for group in layout.groups:
        rect = group.rect
        if layout.style == "swimlane":
            band = (
                f'<rect x="{_fmt(rect.x)}" y="{_fmt(rect.y)}" '
                f'width="{_fmt(rect.w)}" height="{_fmt(rect.h)}" rx="6" '
                f'fill="{theme.surface}" stroke="{theme.hairline}" stroke-width="1"/>'
            )
        else:
            band = (
                f'<rect x="{_fmt(rect.x)}" y="{_fmt(rect.y)}" '
                f'width="{_fmt(rect.w)}" height="{_fmt(rect.h)}" rx="10" '
                f'fill="none" stroke="{theme.hairline}" stroke-width="1" '
                f'stroke-dasharray="4 4"/>'
            )
        parts.append(band)
        title = " ".join(str(group.title or "").split())
        if len(title) > MAX_GROUP_TITLE_CHARS:
            title = title[: MAX_GROUP_TITLE_CHARS - 1].rstrip() + "\u2026"
        if title:
            parts.append(
                f'<text x="{_fmt(rect.x + 12)}" y="{_fmt(rect.y + 14)}" '
                f'font-family="{MONO_STACK}" font-size="8.5" letter-spacing="0.9" '
                f'fill="{theme.muted}">{_esc(title.upper())}</text>'
            )
    parts.append("</g>")
    return "".join(parts)


def _svg_from_layout(layout: DiagramLayout, theme_name: str = "light") -> str:
    theme = _theme(theme_name)
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_fmt(layout.width)}" '
        f'height="{_fmt(layout.height)}" viewBox="0 0 {_fmt(layout.width)} '
        f'{_fmt(layout.height)}" role="img" '
        f'aria-labelledby="{layout.key}-title {layout.key}-desc">',
        f'<title id="{layout.key}-title">{_esc(layout.title)}</title>',
        f'<desc id="{layout.key}-desc">{_esc(_describe(layout))}</desc>',
        f'<rect x="0" y="0" width="{_fmt(layout.width)}" height="{_fmt(layout.height)}" '
        f'fill="{theme.paper}"/>',
        _groups_svg(layout, theme),
        _header_svg(layout, theme),
    ]

    parts.append(f'<g id="{layout.key}-edges" fill="none">')
    for edge in layout.edges:
        if edge.emphasis:
            stroke = theme.accent
        elif edge.dashed:
            stroke = theme.muted
        else:
            stroke = theme.ink
        width = "1.6" if edge.emphasis else "1.25"
        dash = ' stroke-dasharray="6 5"' if edge.dashed else ""
        parts.append(
            f'<path d="{_rounded_path(edge.points)}" fill="none" stroke="{stroke}" '
            f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"{dash}/>'
        )
        parts.append(
            f'<polygon points="{_arrow_points(edge.points)}" fill="{stroke}" stroke="none"/>'
        )
    parts.append("</g>")

    label_parts: list[str] = []
    for edge in layout.edges:
        if not edge.label or edge.label_rect is None:
            continue
        rect = edge.label_rect
        label_parts.append(
            f'<rect x="{_fmt(rect.x)}" y="{_fmt(rect.y)}" width="{_fmt(rect.w)}" '
            f'height="{_fmt(rect.h)}" fill="{theme.paper}" stroke="none"/>'
        )
        label_parts.append(
            f'<text x="{_fmt(rect.cx)}" y="{_fmt(rect.cy + EDGE_LABEL_SIZE * 0.36)}" '
            f'text-anchor="middle" font-family="{MONO_STACK}" '
            f'font-size="{_fmt(EDGE_LABEL_SIZE)}" fill="{theme.muted}">{_esc(edge.label)}</text>'
        )
    if label_parts:
        parts.append(f'<g id="{layout.key}-labels">' + "".join(label_parts) + "</g>")

    parts.append(f'<g id="{layout.key}-nodes">')
    for node in layout.nodes:
        parts.append(_node_shape(node, theme))
    parts.append("</g>")

    parts.append(f'<g id="{layout.key}-text">')
    show_ordinal = layout.style in ("process", "procedure_chart")
    for node in layout.nodes:
        parts.append(_node_text(node, theme, show_ordinal))
    parts.append("</g>")

    parts.append("</svg>")
    return "".join(parts)


def _describe(layout: DiagramLayout) -> str:
    node_count = len(layout.nodes)
    edge_count = len(layout.edges)
    direction = "top-down" if layout.direction == "TD" else "left-to-right"
    description = (
        f"{layout.title}: {direction} flowchart with {node_count} "
        f"node{'s' if node_count != 1 else ''} and {edge_count} "
        f"edge{'s' if edge_count != 1 else ''}."
    )
    if layout.note:
        description += f" Note: {layout.note}"
    return description


# ---------------------------------------------------------------------------
# Public rendering helpers
# ---------------------------------------------------------------------------


def render_svg(
    diagram: Mapping[str, Any],
    theme: str = "light",
    *,
    measurer: TextMeasurer | None = None,
    index: int = 0,
    auto_orient: bool = True,
    style: str = "flowchart",
) -> str:
    """Render one diagram to a standalone, MuPDF-safe SVG string."""
    layout = layout_diagram(
        diagram,
        theme,
        measurer=measurer,
        index=index,
        auto_orient=auto_orient,
        style=style,
    )
    return _svg_from_layout(layout, theme)


def render_layout_svg(layout: DiagramLayout, theme: str = "light") -> str:
    """Render an already computed layout (avoids laying out twice)."""
    return _svg_from_layout(layout, theme)


def render_svgs(
    diagrams: Sequence[Mapping[str, Any]],
    theme: str = "light",
    *,
    measurer: TextMeasurer | None = None,
    auto_orient: bool = True,
    style: str = "flowchart",
) -> list[str]:
    """Render a diagram list; ids are unique across the whole document."""
    return [
        render_svg(
            diagram,
            theme,
            measurer=measurer,
            index=index,
            auto_orient=auto_orient,
            style=style,
        )
        for index, diagram in enumerate(diagrams)
    ]


def render_standalone_html(
    diagrams: Sequence[Mapping[str, Any]],
    theme: str = "light",
    *,
    title: str | None = None,
    measurer: TextMeasurer | None = None,
    auto_orient: bool = True,
) -> str:
    """Self-contained offline HTML wrapper (no scripts, no external URLs)."""
    theme_obj = _theme(theme)
    svgs = render_svgs(diagrams, theme, measurer=measurer, auto_orient=auto_orient)
    figures: list[str] = []
    for index, svg in enumerate(svgs):
        diagram = diagrams[index]
        caption = str(diagram.get("title") or f"Diagram {index + 1}")
        figures.append(
            f'<figure class="fc-figure">{svg}<figcaption>{_esc(caption)}</figcaption></figure>'
        )
    document_title = title or (
        str(diagrams[0].get("title")) if diagrams and diagrams[0].get("title") else "Flowcharts"
    )
    css = (
        f"html{{background:{theme_obj.paper};}}"
        f"body{{margin:0;padding:40px 32px;background:{theme_obj.paper};"
        f"color:{theme_obj.ink};font-family:{SANS_STACK};"
        f"-webkit-font-smoothing:antialiased;}}"
        f".fc-figure{{margin:0 auto 40px;max-width:1080px;}}"
        f".fc-figure:last-child{{margin-bottom:0;}}"
        f".fc-figure svg{{display:block;width:100%;height:auto;}}"
        f"figcaption{{margin-top:12px;font-family:{MONO_STACK};font-size:10px;"
        f"letter-spacing:0.08em;text-transform:uppercase;color:{theme_obj.muted};}}"
    )
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f"<title>{_esc(document_title)}</title>\n"
        f"<style>{css}</style>\n</head>\n<body>\n"
        + "\n".join(figures)
        + "\n</body>\n</html>\n"
    )
