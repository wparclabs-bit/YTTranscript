"""Family 1 layout modes: zone packing, swimlanes and wrapped strips.

These replace the single constrained-Sugiyama pass for the three cases where it
produced collisions or unreadable print scale:

* ``architecture`` / grouped ``dp_integration`` - partition by ``subgraph``,
  lay each zone out internally, then pack zones with a guaranteed gutter so two
  container rectangles can never overlap.
* ``swimlane`` - one horizontal band per actor with a left header column and
  X locked to the global topological rank.
* ``process`` / linear ``dp_integration`` - a numbered strip that wraps into two
  balanced rows once a single row would exceed the print budget.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from editorial_svg import Point, Rect, polyline_midpoint, snap_up, wrap_text
from flowchart_render import (
    EDGE_LABEL_HEIGHT,
    EDGE_LABEL_PADDING,
    EDGE_LABEL_SIZE,
    GROUP_GUTTER,
    GROUP_HEADER,
    GROUP_PADDING,
    HEADER_GAP,
    LABEL_LINE_HEIGHT,
    LABEL_SIZE,
    LANE_HEADER,
    MARGIN,
    MAX_EDITORIAL_WIDTH,
    MAX_LABEL_LINES,
    MAX_SUBLABEL_LINES,
    MAX_TITLE_LINES,
    MIN_CANVAS_HEIGHT,
    MIN_CANVAS_WIDTH,
    NOTE_LINE_HEIGHT,
    NOTE_MAX_WIDTH,
    NOTE_PADDING,
    NOTE_SIZE,
    SUBLABEL_GAP,
    SUBLABEL_LINE_HEIGHT,
    SUBLABEL_SIZE,
    SUBTITLE_LINE_HEIGHT,
    SUBTITLE_SIZE,
    TITLE_LINE_HEIGHT,
    TITLE_MAX_WIDTH,
    TITLE_SIZE,
    DiagramLayout,
    EdgeLayout,
    GroupLayout,
    NodeLayout,
    _KIND_METRICS,
    _NodeSize,
    _ranks,
    _size_node,
)

INNER_GAP = 30.0
ROW_GUTTER = 52.0
STRIP_GAP = 56.0
LANE_PAD = 14.0
LANE_GAP = 14.0
LANE_DIVIDER_GAP = 16.0
LANE_COMPACT_GAP = 28.0
LANE_COMPACT_MIN = 96.0
MAX_STRIP_ROWS = 2
SERPENTINE_MIN_NODES = 5


def _compact_size(spec: Mapping[str, Any], measurer: Any, max_width: float) -> Any:
    """Re-measure a node at ``max_width`` so a wide swimlane stays printable."""
    natural = _size_node(spec, measurer)
    if natural.w <= max_width + 0.5:
        return natural
    metrics = _KIND_METRICS[natural.kind]
    width = snap_up(max(max_width, metrics.min_w * 0.70))
    inner = max(24.0, width - 2 * metrics.inset_x)
    label = str(spec.get("label") or spec.get("id") or "")
    sublabel = str(spec.get("sublabel") or "")
    lines, _ = wrap_text(label, inner, measurer, LABEL_SIZE, "sans", MAX_LABEL_LINES)
    sublines: tuple[str, ...] = ()
    if sublabel:
        wrapped, _ = wrap_text(
            sublabel, inner, measurer, SUBLABEL_SIZE, "mono", MAX_SUBLABEL_LINES
        )
        sublines = tuple(wrapped)
    block = len(lines) * LABEL_LINE_HEIGHT
    if sublines:
        block += SUBLABEL_GAP + len(sublines) * SUBLABEL_LINE_HEIGHT
    height = snap_up(max(metrics.min_h, 2 * metrics.inset_y + block + metrics.extra_h))
    return _NodeSize(width, height, tuple(lines), sublines, natural.kind)


# ---------------------------------------------------------------------------
# Header + assembly helpers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Header:
    title: str
    subtitle: str
    note: str
    title_lines: tuple[str, ...]
    note_lines: tuple[str, ...]
    note_rect: Rect | None
    subtitle_baseline: float
    width: float
    bottom: float


def _header_metrics(diagram: Mapping[str, Any], measurer: Any) -> _Header:
    title = str(diagram.get("title") or "Flowchart")
    subtitle = str(diagram.get("subtitle") or "")
    note = str(diagram.get("note") or "")

    title_lines, _ = wrap_text(
        title, TITLE_MAX_WIDTH, measurer, TITLE_SIZE, "serif", MAX_TITLE_LINES
    )
    if not title_lines:
        title_lines = ["Flowchart"]

    note_lines, _ = wrap_text(
        note, NOTE_MAX_WIDTH - 2 * NOTE_PADDING, measurer, NOTE_SIZE, "serif", 6
    )
    note_card_w = 0.0
    note_card_h = 0.0
    if note_lines:
        note_text_w = max(measurer.width(line, NOTE_SIZE, "serif") for line in note_lines)
        note_card_w = snap_up(min(max(note_text_w + 2 * NOTE_PADDING + 6, 240), 600))
        note_card_h = snap_up(len(note_lines) * NOTE_LINE_HEIGHT + 2 * NOTE_PADDING)

    title_w = max(
        (measurer.width(line, TITLE_SIZE, "serif") for line in title_lines), default=0.0
    )
    subtitle_w = measurer.width(subtitle, SUBTITLE_SIZE, "mono") if subtitle else 0.0
    width = max(title_w, subtitle_w, note_card_w)

    title_h = len(title_lines) * TITLE_LINE_HEIGHT
    subtitle_h = (10 + SUBTITLE_LINE_HEIGHT) if subtitle else 0.0
    note_h = (16 + note_card_h) if note_lines else 0.0
    header_h = max(title_h + subtitle_h + note_h, TITLE_LINE_HEIGHT)

    note_rect = None
    if note_lines:
        note_rect = Rect(
            MARGIN, MARGIN + title_h + subtitle_h + 16, note_card_w, note_card_h
        )
    return _Header(
        title=title,
        subtitle=subtitle,
        note=note,
        title_lines=tuple(title_lines),
        note_lines=tuple(note_lines),
        note_rect=note_rect,
        subtitle_baseline=MARGIN + title_h + 4 + SUBTITLE_SIZE * 0.82,
        width=width,
        bottom=MARGIN + header_h,
    )


def _assemble(
    *,
    key: str,
    theme: str,
    style: str,
    direction: str,
    header: _Header,
    nodes: Sequence[NodeLayout],
    edges: Sequence[EdgeLayout],
    groups: Sequence[GroupLayout],
    content_w: float,
    content_h: float,
) -> DiagramLayout:
    canvas_w = snap_up(
        max(MIN_CANVAS_WIDTH, header.width + 2 * MARGIN, content_w + 2 * MARGIN)
    )
    canvas_h = snap_up(
        max(MIN_CANVAS_HEIGHT, header.bottom + HEADER_GAP + content_h + MARGIN)
    )
    return DiagramLayout(
        key=key,
        width=canvas_w,
        height=canvas_h,
        direction=direction,
        theme=theme,
        title=header.title,
        subtitle=header.subtitle,
        note=header.note,
        title_lines=header.title_lines,
        subtitle_baseline=header.subtitle_baseline,
        note_lines=header.note_lines,
        note_rect=header.note_rect,
        nodes=tuple(nodes),
        edges=tuple(edges),
        header_bottom=header.bottom,
        style=style,
        groups=tuple(groups),
    )


def _make_node(
    spec: Mapping[str, Any], size: Any, rect: Rect, ordinal: int
) -> NodeLayout:
    metrics = _KIND_METRICS[size.kind]
    inner = Rect(
        rect.x + metrics.inset_x,
        rect.y + metrics.inset_y + metrics.extra_h,
        rect.w - 2 * metrics.inset_x,
        rect.h - 2 * metrics.inset_y - metrics.extra_h,
    )
    return NodeLayout(
        id=str(spec["id"]),
        kind=size.kind,
        focal=bool(spec.get("focal")),
        rect=rect,
        inner=inner,
        label_lines=size.lines,
        sublabel_lines=size.sublines,
        attachments={},
        ordinal=ordinal,
    )


def _route_between(a: Rect, b: Rect, lane: float = 0.0) -> list[Point]:
    """Orthogonal connector between two node boxes, picking the facing sides."""
    if b.x >= a.right - 1:
        mid = (a.right + b.x) / 2.0 + lane
        return [
            Point(a.right, a.cy),
            Point(mid, a.cy),
            Point(mid, b.cy),
            Point(b.x, b.cy),
        ]
    if a.x >= b.right - 1:
        mid = (a.x + b.right) / 2.0 + lane
        return [
            Point(a.x, a.cy),
            Point(mid, a.cy),
            Point(mid, b.cy),
            Point(b.right, b.cy),
        ]
    if b.y >= a.bottom - 1:
        mid = (a.bottom + b.y) / 2.0 + lane
        return [
            Point(a.cx, a.bottom),
            Point(a.cx, mid),
            Point(b.cx, mid),
            Point(b.cx, b.y),
        ]
    if a.y >= b.bottom - 1:
        mid = (a.y + b.bottom) / 2.0 + lane
        return [
            Point(a.cx, a.y),
            Point(a.cx, mid),
            Point(b.cx, mid),
            Point(b.cx, b.bottom),
        ]
    mid = max(a.right, b.right) + 24.0 + lane
    return [
        Point(a.right, a.cy),
        Point(mid, a.cy),
        Point(mid, b.cy),
        Point(b.right, b.cy),
    ]


def _make_edge(
    spec: Mapping[str, Any],
    points: Sequence[Point],
    measurer: Any,
    *,
    is_back: bool = False,
) -> EdgeLayout:
    label = str(spec.get("label") or "").strip()
    label_rect = None
    if label and points:
        midpoint, _angle = polyline_midpoint(points)
        width = measurer.width(label, EDGE_LABEL_SIZE, "mono") + 2 * EDGE_LABEL_PADDING
        label_rect = Rect(
            midpoint.x - width / 2.0,
            midpoint.y - EDGE_LABEL_HEIGHT / 2.0,
            width,
            EDGE_LABEL_HEIGHT,
        )
    return EdgeLayout(
        source=str(spec["from"]),
        target=str(spec["to"]),
        label=label,
        style="dashed" if str(spec.get("style") or "").lower() == "dashed" else "solid",
        is_back=is_back,
        points=tuple(points),
        segments=tuple(zip(points, points[1:])),
        label_rect=label_rect,
        emphasis=bool(spec.get("emphasis")),
    )


def _filtered_nodes(diagram: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        node
        for node in (diagram.get("nodes") or [])
        if isinstance(node, dict) and node.get("id")
    ]


def _filtered_edges(diagram: Mapping[str, Any], node_ids: set[str]) -> list[dict[str, Any]]:
    return [
        edge
        for edge in (diagram.get("edges") or [])
        if isinstance(edge, dict)
        and str(edge.get("from")) in node_ids
        and str(edge.get("to")) in node_ids
        and str(edge.get("from")) != str(edge.get("to"))
    ]


def _chain_order(node_ids: Sequence[str], edges: Sequence[Mapping[str, Any]]) -> list[str]:
    """Follow the first unused successor from a source; append leftovers."""
    successors: dict[str, list[str]] = {node_id: [] for node_id in node_ids}
    indegree = {node_id: 0 for node_id in node_ids}
    for edge in edges:
        source, target = str(edge["from"]), str(edge["to"])
        if source in successors and target in indegree:
            successors[source].append(target)
            indegree[target] += 1
    order: list[str] = []
    used: set[str] = set()
    start = next((node_id for node_id in node_ids if indegree[node_id] == 0), node_ids[0])
    current: str | None = start
    while current is not None and current not in used:
        order.append(current)
        used.add(current)
        current = next(
            (target for target in successors[current] if target not in used), None
        )
    order.extend(node_id for node_id in node_ids if node_id not in used)
    return order


# ---------------------------------------------------------------------------
# Strip (process / linear dp_integration)
# ---------------------------------------------------------------------------


def layout_strip(
    diagram: Mapping[str, Any],
    theme: str,
    direction: str,
    key: str,
    measurer: Any,
    style: str,
) -> DiagramLayout:
    """Numbered left-to-right strip, wrapped into two balanced rows when wide."""
    header = _header_metrics(diagram, measurer)
    specs = _filtered_nodes(diagram)
    node_ids = [str(spec["id"]) for spec in specs]
    specs_by_id = {str(spec["id"]): spec for spec in specs}
    edges = _filtered_edges(diagram, set(node_ids))
    order = _chain_order(node_ids, edges)

    sizes = {node_id: _size_node(specs_by_id[node_id], measurer) for node_id in order}
    gap = STRIP_GAP
    single_w = sum(sizes[node_id].w for node_id in order) + gap * max(0, len(order) - 1)
    rows = 1
    if single_w > MAX_EDITORIAL_WIDTH and len(order) >= SERPENTINE_MIN_NODES:
        rows = min(MAX_STRIP_ROWS, max(2, math.ceil(len(order) / 4)))

    per_row = math.ceil(len(order) / rows) if rows else len(order)
    row_groups = [order[index : index + per_row] for index in range(0, len(order), per_row)][:rows]

    row_heights = [
        max((sizes[node_id].h for node_id in row), default=0.0) for row in row_groups
    ]
    top = header.bottom + HEADER_GAP
    row_tops: list[float] = []
    cursor = top
    for height in row_heights:
        row_tops.append(cursor)
        cursor += height + (ROW_GUTTER if rows > 1 else 0.0)

    node_rects: dict[str, Rect] = {}
    nodes: list[NodeLayout] = []
    ordinal = 0
    for row_index, row in enumerate(row_groups):
        x = MARGIN
        row_h = row_heights[row_index]
        for node_id in row:
            size = sizes[node_id]
            rect = Rect(
                snap_up(x),
                snap_up(row_tops[row_index] + (row_h - size.h) / 2.0),
                size.w,
                size.h,
            )
            ordinal += 1
            nodes.append(_make_node(specs_by_id[node_id], size, rect, ordinal))
            node_rects[node_id] = rect
            x += size.w + gap

    edges_out: list[EdgeLayout] = []
    lane_index = 0
    for spec in edges:
        source, target = str(spec["from"]), str(spec["to"])
        if source not in node_rects or target not in node_rects:
            continue
        a, b = node_rects[source], node_rects[target]
        if b.x >= a.right - 1 and abs(a.cy - b.cy) < 10.0:
            mid_y = (a.cy + b.cy) / 2.0
            points = [Point(a.right, mid_y), Point(b.x, mid_y)]
        elif abs(a.cx - b.cx) < 1.0 and b.y >= a.bottom - 1:
            points = [Point(a.cx, a.bottom), Point(b.cx, b.y)]
        elif b.y >= a.bottom + 8:
            # Row wrap: leave downwards, travel across the gutter, enter downwards.
            bus_y = (row_tops[0] + row_heights[0] + row_tops[1]) / 2.0
            bus_y = min(max(bus_y, a.bottom + 14.0), b.y - 14.0)
            points = [
                Point(a.cx, a.bottom),
                Point(a.cx, bus_y),
                Point(b.cx, bus_y),
                Point(b.cx, b.y),
            ]
        else:
            points = _route_between(a, b, lane_index * 8.0)
        lane_index += 1
        edges_out.append(_make_edge(spec, points, measurer))

    width = max(
        (max((rect.right for rect in node_rects.values()), default=MARGIN)),
        MARGIN,
    )
    height = (row_tops[-1] + row_heights[-1]) if row_tops else top
    return _assemble(
        key=key,
        theme=theme,
        style=style,
        direction="LR",
        header=header,
        nodes=nodes,
        edges=edges_out,
        groups=(),
        content_w=width - MARGIN,
        content_h=height - header.bottom - HEADER_GAP,
    )


# ---------------------------------------------------------------------------
# Zone packing (architecture / dp_integration)
# ---------------------------------------------------------------------------


def layout_grouped(
    diagram: Mapping[str, Any],
    theme: str,
    direction: str,
    key: str,
    measurer: Any,
    style: str,
    groups: Sequence[Mapping[str, Any]],
) -> DiagramLayout:
    """Pack each ``subgraph`` zone as its own container; containers never overlap."""
    header = _header_metrics(diagram, measurer)
    specs = _filtered_nodes(diagram)
    specs_by_id = {str(spec["id"]): spec for spec in specs}
    node_ids = list(specs_by_id)
    edges = _filtered_edges(diagram, set(node_ids))

    # --- partition ---------------------------------------------------------
    zone_order: list[str] = []
    zone_titles: dict[str, str] = {}
    zone_members: dict[str, list[str]] = {}
    assigned: set[str] = set()
    for group in groups:
        if not isinstance(group, Mapping):
            continue
        zone_id = str(group.get("id") or "")
        members = [
            str(node_id)
            for node_id in (group.get("nodes") or [])
            if str(node_id) in specs_by_id
        ]
        if not members:
            continue
        zone_order.append(zone_id)
        zone_titles[zone_id] = str(group.get("title") or zone_id)
        zone_members[zone_id] = members
        assigned.update(members)
    leftovers = [node_id for node_id in node_ids if node_id not in assigned]
    if leftovers:
        zone_order.append("")
        zone_titles[""] = ""
        zone_members[""] = leftovers
    zone_of = {node_id: zone for zone in zone_order for node_id in zone_members[zone]}

    # --- internal ordering -------------------------------------------------
    sized = {node_id: _size_node(specs_by_id[node_id], measurer) for node_id in node_ids}
    pack_lr = style == "dp_integration" or direction == "LR"
    content_top = header.bottom + HEADER_GAP

    container_rects: dict[str, Rect] = {}
    node_rects: dict[str, Rect] = {}
    ordinals: dict[str, int] = {}
    cursor = 0.0
    uniform = 0.0
    if not pack_lr:
        uniform = max(
            (
                sum(sized[node_id].w for node_id in zone_members[zone])
                + INNER_GAP * max(0, len(zone_members[zone]) - 1)
                + 2 * GROUP_PADDING
                for zone in zone_order
            ),
            default=0.0,
        )

    ordinal = 0
    # Order each zone's members by internal rank before any packing.
    for zone in zone_order:
        members = zone_members[zone]
        internal = [edge for edge in edges if str(edge["from"]) in members and str(edge["to"]) in members]
        ranks = _ranks(members, internal)
        order_index = {node_id: index for index, node_id in enumerate(members)}
        zone_members[zone] = sorted(
            members, key=lambda node_id: (ranks[node_id], order_index[node_id])
        )

    if pack_lr:
        # Columns wrap into stacked rows once the strip would overrun the
        # printable width, so a wide grouped pipeline never leaves the page.
        columns: list[tuple[str, float, float]] = []
        for zone in zone_order:
            members = zone_members[zone]
            header_h = GROUP_HEADER if zone_titles[zone] else 0.0
            column_w = snap_up(max(sized[node_id].w for node_id in members) + 2 * GROUP_PADDING)
            column_h = snap_up(
                header_h
                + GROUP_PADDING
                + sum(sized[node_id].h for node_id in members)
                + INNER_GAP * (len(members) - 1)
                + GROUP_PADDING
            )
            columns.append((zone, column_w, column_h))
        rows: list[list[tuple[str, float, float]]] = []
        current: list[tuple[str, float, float]] = []
        current_w = 0.0
        for column in columns:
            needed = column[1] + (GROUP_GUTTER if current else 0.0)
            if current and current_w + needed > MAX_EDITORIAL_WIDTH:
                rows.append(current)
                current = []
                current_w = 0.0
                needed = column[1]
            current_w += needed
            current.append(column)
        if current:
            rows.append(current)

        y_cursor = content_top
        for row in rows:
            row_h = max(column[2] for column in row)
            x_cursor = MARGIN
            for zone, column_w, column_h in row:
                members = zone_members[zone]
                header_h = GROUP_HEADER if zone_titles[zone] else 0.0
                rect = Rect(snap_up(x_cursor), snap_up(y_cursor), column_w, column_h)
                inner_w = column_w - 2 * GROUP_PADDING
                y = rect.y + header_h + GROUP_PADDING
                for node_id in members:
                    size = sized[node_id]
                    ordinal += 1
                    ordinals[node_id] = ordinal
                    node_rects[node_id] = Rect(
                        snap_up(rect.x + GROUP_PADDING + (inner_w - size.w) / 2.0),
                        snap_up(y),
                        size.w,
                        size.h,
                    )
                    y += size.h + INNER_GAP
                container_rects[zone] = rect
                x_cursor = rect.right + GROUP_GUTTER
            y_cursor += row_h + GROUP_GUTTER
    else:
        for zone in zone_order:
            members = zone_members[zone]
            title = zone_titles[zone]
            header_h = GROUP_HEADER if title else 0.0
            row_w = sum(sized[node_id].w for node_id in members) + INNER_GAP * (
                len(members) - 1
            )
            row_h = max(sized[node_id].h for node_id in members)
            rect = Rect(
                MARGIN,
                snap_up(cursor or content_top),
                snap_up(max(uniform, row_w + 2 * GROUP_PADDING)),
                snap_up(header_h + GROUP_PADDING + row_h + GROUP_PADDING),
            )
            x = rect.x + GROUP_PADDING
            for node_id in members:
                size = sized[node_id]
                ordinal += 1
                ordinals[node_id] = ordinal
                node_rects[node_id] = Rect(
                    snap_up(x),
                    snap_up(rect.y + header_h + GROUP_PADDING + (row_h - size.h) / 2.0),
                    size.w,
                    size.h,
                )
                x += size.w + INNER_GAP
            container_rects[zone] = rect
            cursor = rect.bottom + GROUP_GUTTER

    nodes = [
        _make_node(
            specs_by_id[node_id], sized[node_id], node_rects[node_id], ordinals[node_id]
        )
        for node_id in node_ids
        if node_id in node_rects
    ]
    groups_out = [
        GroupLayout(id=zone, title=zone_titles[zone], rect=container_rects[zone])
        for zone in zone_order
        if zone in container_rects
    ]

    edges_out: list[EdgeLayout] = []
    lanes: dict[tuple[int, int], int] = {}
    for spec in edges:
        source, target = str(spec["from"]), str(spec["to"])
        if source not in node_rects or target not in node_rects:
            continue
        a, b = node_rects[source], node_rects[target]
        key_slot = (round(a.cy), round(b.cy))
        lane = lanes.get(key_slot, 0)
        lanes[key_slot] = lane + 1
        zone_a, zone_b = zone_of.get(source), zone_of.get(target)
        if (
            zone_a != zone_b
            and zone_a in container_rects
            and zone_b in container_rects
        ):
            ra, rb = container_rects[zone_a], container_rects[zone_b]
            offset = lane * 8.0
            if rb.y >= ra.bottom - 1:
                bus = (ra.bottom + rb.y) / 2.0 + offset
                points = [
                    Point(a.cx, a.bottom),
                    Point(a.cx, bus),
                    Point(b.cx, bus),
                    Point(b.cx, b.y),
                ]
            elif ra.y >= rb.bottom - 1:
                bus = (rb.bottom + ra.y) / 2.0 + offset
                points = [
                    Point(a.cx, a.y),
                    Point(a.cx, bus),
                    Point(b.cx, bus),
                    Point(b.cx, b.bottom),
                ]
            elif rb.x >= ra.right - 1:
                bus = (ra.right + rb.x) / 2.0 + offset
                points = [
                    Point(a.right, a.cy),
                    Point(bus, a.cy),
                    Point(bus, b.cy),
                    Point(b.x, b.cy),
                ]
            elif ra.x >= rb.right - 1:
                bus = (rb.right + ra.x) / 2.0 + offset
                points = [
                    Point(a.x, a.cy),
                    Point(bus, a.cy),
                    Point(bus, b.cy),
                    Point(b.right, b.cy),
                ]
            else:
                points = _route_between(a, b, lane * 10.0)
        else:
            points = _route_between(a, b, lane * 10.0)
        edges_out.append(_make_edge(spec, points, measurer))

    if container_rects:
        min_x = min(rect.x for rect in container_rects.values())
        max_x = max(rect.right for rect in container_rects.values())
        min_y = min(rect.y for rect in container_rects.values())
        max_y = max(rect.bottom for rect in container_rects.values())
    else:
        min_x, max_x, min_y, max_y = MARGIN, MARGIN, content_top, content_top

    # Recentre the packed zones inside the printable margin.
    dx = MARGIN - min_x
    if abs(dx) > 0.5:
        node_rects = {k: Rect(v.x + dx, v.y, v.w, v.h) for k, v in node_rects.items()}
        nodes = [
            _make_node(specs_by_id[node.id], sized[node.id], node_rects[node.id], node.ordinal)
            for node in nodes
        ]
        groups_out = [
            GroupLayout(id=g.id, title=g.title, rect=Rect(g.rect.x + dx, g.rect.y, g.rect.w, g.rect.h))
            for g in groups_out
        ]
        edges_out = [
            EdgeLayout(
                source=edge.source,
                target=edge.target,
                label=edge.label,
                style=edge.style,
                is_back=edge.is_back,
                points=tuple(Point(p.x + dx, p.y) for p in edge.points),
                segments=tuple((Point(s.x + dx, s.y), Point(e.x + dx, e.y)) for s, e in edge.segments),
                label_rect=(
                    Rect(edge.label_rect.x + dx, edge.label_rect.y, edge.label_rect.w, edge.label_rect.h)
                    if edge.label_rect
                    else None
                ),
                emphasis=edge.emphasis,
            )
            for edge in edges_out
        ]
        max_x += dx
        min_x += dx

    return _assemble(
        key=key,
        theme=theme,
        style=style,
        direction=direction,
        header=header,
        nodes=nodes,
        edges=edges_out,
        groups=groups_out,
        content_w=max_x - min_x,
        content_h=max_y - min_y,
    )


# ---------------------------------------------------------------------------
# Swimlanes
# ---------------------------------------------------------------------------


def layout_swimlane(
    diagram: Mapping[str, Any],
    theme: str,
    direction: str,
    key: str,
    measurer: Any,
    style: str,
    groups: Sequence[Mapping[str, Any]],
) -> DiagramLayout:
    """One horizontal band per actor, X locked to the global rank."""
    header = _header_metrics(diagram, measurer)
    specs = _filtered_nodes(diagram)
    specs_by_id = {str(spec["id"]): spec for spec in specs}
    node_ids = list(specs_by_id)
    edges = _filtered_edges(diagram, set(node_ids))
    ranks = _ranks(node_ids, edges)

    lane_order: list[str] = []
    lane_titles: dict[str, str] = {}
    lane_members: dict[str, list[str]] = {}
    assigned: set[str] = set()
    for group in groups:
        if not isinstance(group, Mapping):
            continue
        lane_id = str(group.get("id") or "")
        members = [
            str(node_id)
            for node_id in (group.get("nodes") or [])
            if str(node_id) in specs_by_id
        ]
        if not members:
            continue
        lane_order.append(lane_id)
        lane_titles[lane_id] = str(group.get("title") or lane_id)
        lane_members[lane_id] = members
        assigned.update(members)
    leftovers = [node_id for node_id in node_ids if node_id not in assigned]
    if leftovers:
        lane_order.append("")
        lane_titles[""] = ""
        lane_members[""] = leftovers

    rank_of = {node_id: ranks.get(node_id, 0) for node_id in node_ids}
    sized = {node_id: _size_node(specs_by_id[node_id], measurer) for node_id in node_ids}
    column_gap = 54.0

    def _rank_widths() -> dict[int, float]:
        widths: dict[int, float] = {}
        for node_id in node_ids:
            rank = rank_of[node_id]
            widths[rank] = max(widths.get(rank, 0.0), sized[node_id].w)
        return widths

    rank_width = _rank_widths()
    natural = (
        2 * MARGIN
        + LANE_HEADER
        + LANE_DIVIDER_GAP
        + sum(rank_width.values())
        + column_gap * max(0, len(rank_width) - 1)
    )
    if natural > MAX_EDITORIAL_WIDTH and rank_width:
        column_gap = LANE_COMPACT_GAP
        budget = (
            MAX_EDITORIAL_WIDTH
            - 2 * MARGIN
            - LANE_HEADER
            - LANE_DIVIDER_GAP
            - column_gap * max(0, len(rank_width) - 1)
        )
        per_column = max(LANE_COMPACT_MIN, budget / len(rank_width))
        sized = {
            node_id: _compact_size(specs_by_id[node_id], measurer, per_column)
            for node_id in node_ids
        }
        rank_width = _rank_widths()

    column_x: dict[int, float] = {}
    cursor = MARGIN + LANE_HEADER + LANE_DIVIDER_GAP
    for rank in sorted(rank_width):
        column_x[rank] = snap_up(cursor)
        cursor += rank_width[rank] + column_gap
    content_right = cursor - column_gap if rank_width else MARGIN + LANE_HEADER

    top = header.bottom + HEADER_GAP
    band_tops: dict[str, float] = {}
    band_heights: dict[str, float] = {}
    cursor_y = top
    for lane in lane_order:
        members = lane_members[lane]
        per_rank: dict[int, int] = {}
        for node_id in members:
            per_rank[rank_of[node_id]] = per_rank.get(rank_of[node_id], 0) + 1
        max_rows = max(per_rank.values(), default=1)
        row_h = max((sized[node_id].h for node_id in members), default=56.0)
        band_h = max(58.0, max_rows * row_h + (max_rows - 1) * 12.0 + 2 * LANE_PAD)
        band_tops[lane] = snap_up(cursor_y)
        band_heights[lane] = snap_up(band_h)
        cursor_y += band_h + LANE_GAP

    nodes: list[NodeLayout] = []
    node_rects: dict[str, Rect] = {}
    slot_index: dict[tuple[str, int], int] = {}
    lane_of = {node_id: lane for lane in lane_order for node_id in lane_members[lane]}
    ordinal = 0
    for lane in lane_order:
        members = sorted(lane_members[lane], key=lambda node_id: (rank_of[node_id], node_ids.index(node_id)))
        lane_row_h = max((sized[node_id].h for node_id in members), default=56.0)
        for node_id in members:
            rank = rank_of[node_id]
            slot = slot_index.get((lane, rank), 0)
            slot_index[(lane, rank)] = slot + 1
            size = sized[node_id]
            x = column_x.get(rank, MARGIN + LANE_HEADER + LANE_DIVIDER_GAP) + (rank_width.get(rank, size.w) - size.w) / 2.0
            y = band_tops[lane] + LANE_PAD + slot * (lane_row_h + 12.0)
            rect = Rect(snap_up(x), snap_up(y), size.w, size.h)
            ordinal += 1
            nodes.append(_make_node(specs_by_id[node_id], size, rect, ordinal))
            node_rects[node_id] = rect

    band_width = snap_up(max(content_right + 12.0, MARGIN + LANE_HEADER + 120.0) - MARGIN)
    groups_out = [
        GroupLayout(
            id=lane,
            title=lane_titles[lane],
            rect=Rect(MARGIN, band_tops[lane], band_width, band_heights[lane]),
        )
        for lane in lane_order
    ]

    edges_out: list[EdgeLayout] = []
    lanes_seen: dict[tuple[int, int], int] = {}
    for spec in edges:
        source, target = str(spec["from"]), str(spec["to"])
        if source not in node_rects or target not in node_rects:
            continue
        a, b = node_rects[source], node_rects[target]
        lane_a, lane_b = lane_of.get(source), lane_of.get(target)
        slot = (round(a.cy), round(b.cy))
        lane = lanes_seen.get(slot, 0)
        lanes_seen[slot] = lane + 1
        offset = lane * 10.0
        if lane_a != lane_b and lane_a in band_tops and lane_b in band_tops:
            if b.y >= a.bottom - 1 and band_tops[lane_b] > band_tops[lane_a]:
                bus = (
                    band_tops[lane_a] + band_heights[lane_a] + band_tops[lane_b]
                ) / 2.0 + offset
                points = [
                    Point(a.cx, a.bottom),
                    Point(a.cx, bus),
                    Point(b.cx, bus),
                    Point(b.cx, b.y),
                ]
            elif a.y >= b.bottom - 1 and band_tops[lane_a] > band_tops[lane_b]:
                bus = (
                    band_tops[lane_b] + band_heights[lane_b] + band_tops[lane_a]
                ) / 2.0 + offset
                points = [
                    Point(a.cx, a.y),
                    Point(a.cx, bus),
                    Point(b.cx, bus),
                    Point(b.cx, b.bottom),
                ]
            else:
                points = _route_between(a, b, offset)
        else:
            points = _route_between(a, b, offset)
        edges_out.append(_make_edge(spec, points, measurer))

    content_h = (max(band_tops[lane] + band_heights[lane] for lane in lane_order) - top) if lane_order else 0.0
    return _assemble(
        key=key,
        theme=theme,
        style=style,
        direction="LR",
        header=header,
        nodes=nodes,
        edges=edges_out,
        groups=groups_out,
        content_w=band_width,
        content_h=content_h,
    )
