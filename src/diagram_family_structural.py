"""Family 3 renderers: layered stack and flywheel.

Both use :mod:`mermaid_to_flowchart` for parsing and :mod:`editorial_svg` for
drawing. Pure Python, MuPDF-safe, no network.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import editorial_svg as eds
from editorial_svg import (
    Point,
    Rect,
    draw_arrowhead,
    draw_label_pill,
    fmt,
    snap_up,
    svg_escape,
    wrap_text,
)
from flowchart_render import _size_node
from mermaid_to_flowchart import parse_mermaid_flowchart

MARGIN = eds.MARGIN
LABEL_SIZE = 12.5
LABEL_LINE = 16.0
SUBLABEL_SIZE = 9.0
SUBLABEL_LINE = 12.0
TIER_GAP = 30.0
TIER_INDEX_W = 44.0
CARD_RADIUS = 8.0

MAX_FLYWHEEL_STAGES = 8
MIN_FLYWHEEL_STAGES = 3
FLYWHEEL_CARD_W = 148.0
FLYWHEEL_CARD_H = 56.0
FLYWHEEL_MIN_CLEARANCE = 28.0


def _centered_lines(
    cx: float,
    top: float,
    lines: Sequence[str],
    *,
    size: float,
    line_height: float,
    family: str,
    fill: str,
    weight: str | None = None,
) -> str:
    stack = eds.SANS_STACK if family == "sans" else eds.MONO_STACK
    return "".join(
        f'<text x="{fmt(cx)}" y="{fmt(top + size * eds.BASELINE_RATIO + index * line_height)}" '
        f'text-anchor="middle" font-family="{stack}" font-size="{fmt(size)}" '
        f'fill="{fill}"' + (f' font-weight="{weight}"' if weight else "") + ">"
        f"{svg_escape(line)}</text>"
        for index, line in enumerate(lines)
    )


# ---------------------------------------------------------------------------
# Layer stack
# ---------------------------------------------------------------------------


def _render_layer_stack(
    source: str, theme_name: str, title: str | None
) -> dict[str, Any] | None:
    diagram = parse_mermaid_flowchart(source, title=title, skill="layer_stack")
    if diagram is None:
        return None
    tokens = eds.theme_tokens(theme_name)
    measurer = eds.default_measurer()
    key = eds.stable_key("layer_stack", diagram)
    header = eds.svg_header(
        str(diagram.get("title") or title or "Layer Stack"),
        "LAYER STACK",
        760.0,
        theme_name,
        measurer=measurer,
        key=key,
    )

    specs = {
        str(node["id"]): node
        for node in (diagram.get("nodes") or [])
        if isinstance(node, dict) and node.get("id")
    }
    groups = [g for g in (diagram.get("groups") or []) if isinstance(g, Mapping)]
    edges = [e for e in (diagram.get("edges") or []) if isinstance(e, Mapping)]

    tiers: list[dict[str, Any]] = []
    if groups:
        for group in groups:
            members = [
                str(node_id)
                for node_id in (group.get("nodes") or [])
                if str(node_id) in specs
            ]
            if members:
                tiers.append(
                    {
                        "title": str(group.get("title") or group.get("id") or ""),
                        "nodes": members,
                        "focal": any(bool(specs[node_id].get("focal")) for node_id in members),
                    }
                )
    else:
        for index, node_id in enumerate(specs, start=1):
            tiers.append(
                {
                    "title": f"L{index}",
                    "nodes": [node_id],
                    "focal": bool(specs[node_id].get("focal")),
                }
            )
    if not tiers:
        return None

    inner_w = 760.0 - 2 * MARGIN
    body: list[str] = [f'<g id="{key}-tiers">']
    cursor = header.bottom + 26.0
    tier_rects: list[Rect] = []
    for index, tier in enumerate(tiers, start=1):
        members = tier["nodes"]
        sized = [_size_node(specs[node_id], measurer) for node_id in members]
        module_h = max(size.h for size in sized)
        band_h = snap_up(max(module_h + 26.0, 62.0))
        rect = Rect(MARGIN, cursor, inner_w, band_h)
        tier_rects.append(rect)
        fill = tokens.focal_fill if tier["focal"] else tokens.tint
        body.append(
            f'<rect x="{fmt(rect.x)}" y="{fmt(rect.y)}" width="{fmt(rect.w)}" '
            f'height="{fmt(rect.h)}" rx="8" fill="{fill}" stroke="{tokens.hairline}" '
            f'stroke-width="1"/>'
        )
        stripe = tokens.accent if tier["focal"] else tokens.muted
        body.append(
            f'<rect x="{fmt(rect.x)}" y="{fmt(rect.y)}" width="3" '
            f'height="{fmt(rect.h)}" rx="1.5" fill="{stripe}"/>'
        )
        body.append(
            f'<text x="{fmt(rect.x + 16)}" y="{fmt(rect.cy + 3.5)}" '
            f'font-family="{eds.MONO_STACK}" font-size="9" letter-spacing="0.9" '
            f'fill="{tokens.muted}">{svg_escape(str(tier["title"])[:26].upper())}</text>'
        )
        body.append(
            f'<text x="{fmt(rect.x + 16)}" y="{fmt(rect.y + 13)}" '
            f'font-family="{eds.MONO_STACK}" font-size="7.5" letter-spacing="0.8" '
            f'fill="{tokens.muted}">{index:02d}</text>'
        )

        if len(members) == 1:
            node_id = members[0]
            size = sized[0]
            lines = size.lines
            sublines = size.sublines
            module_x = rect.x + 148.0
            body.append(
                f'<rect x="{fmt(module_x)}" y="{fmt(rect.y + 8)}" '
                f'width="{fmt(inner_w - 148.0 - 14.0)}" height="{fmt(band_h - 16)}" '
                f'rx="6" fill="{tokens.surface}" stroke="{tokens.hairline}" '
                f'stroke-width="1"/>'
            )
            text_top = rect.y + 8 + (band_h - 16 - len(lines) * LABEL_LINE) / 2.0
            body.append(
                _centered_lines(
                    module_x + (inner_w - 148.0 - 14.0) / 2.0,
                    text_top,
                    lines,
                    size=LABEL_SIZE,
                    line_height=LABEL_LINE,
                    family="sans",
                    fill=tokens.ink,
                    weight="bold" if tier["focal"] else None,
                )
            )
            if sublines:
                body.append(
                    f'<text x="{fmt(module_x + 14)}" y="{fmt(rect.bottom - 12)}" '
                    f'font-family="{eds.MONO_STACK}" font-size="{fmt(SUBLABEL_SIZE)}" '
                    f'fill="{tokens.muted}">{svg_escape(" ".join(sublines))}</text>'
                )
        else:
            available = inner_w - 148.0 - 14.0
            gap = 14.0
            widths = [min(max(size.w, 120.0), 210.0) for size in sized]
            total = sum(widths) + gap * (len(widths) - 1)
            scale = min(1.0, available / total) if total > available else 1.0
            widths = [width * scale for width in widths]
            total = sum(widths) + gap * (len(widths) - 1)
            x = rect.x + 148.0 + max(0.0, (available - total) / 2.0)
            for node_id, size, width in zip(members, sized, widths):
                module_rect = Rect(
                    x, rect.y + 8, width, band_h - 16
                )
                body.append(
                    f'<rect x="{fmt(module_rect.x)}" y="{fmt(module_rect.y)}" '
                    f'width="{fmt(module_rect.w)}" height="{fmt(module_rect.h)}" '
                    f'rx="6" fill="{tokens.surface}" stroke="{tokens.hairline}" '
                    f'stroke-width="1"/>'
                )
                lines, _ = wrap_text(
                    str(specs[node_id].get("label") or node_id),
                    module_rect.w - 16,
                    measurer,
                    11.5,
                    "sans",
                    2,
                )
                body.append(
                    _centered_lines(
                        module_rect.cx,
                        module_rect.y + (module_rect.h - len(lines) * 15.0) / 2.0,
                        lines,
                        size=11.5,
                        line_height=15.0,
                        family="sans",
                        fill=tokens.ink,
                    )
                )
                x += width + gap
        cursor = rect.bottom + TIER_GAP

    # Tier connectors with optional edge labels.
    for index in range(len(tier_rects) - 1):
        top = tier_rects[index]
        bottom = tier_rects[index + 1]
        mid_x = top.cx
        body.append(
            f'<path d="M {fmt(mid_x)} {fmt(top.bottom)} L {fmt(mid_x)} {fmt(bottom.y)}" '
            f'fill="none" stroke="{tokens.muted}" stroke-width="1.2"/>'
        )
        body.append(
            draw_arrowhead(mid_x, bottom.y, math.pi / 2.0, tokens.muted, size=7.5)
        )
        label = ""
        for edge in edges:
            if str(edge.get("from")) in tiers[index]["nodes"] and str(
                edge.get("to")
            ) in tiers[index + 1]["nodes"]:
                label = str(edge.get("label") or "")
                if label:
                    break
        if label:
            pill_svg, _rect = draw_label_pill(
                mid_x + 2,
                (top.bottom + bottom.y) / 2.0,
                label,
                theme_name,
                font_size=8.5,
                measurer=measurer,
                color=tokens.muted,
            )
            body.append(pill_svg)

    body.append("</g>")
    canvas_w = 760.0
    canvas_h = snap_up((tier_rects[-1].bottom if tier_rects else header.bottom) + MARGIN)
    svg = eds.svg_open(
        canvas_w,
        canvas_h,
        theme_name,
        key=key,
        title=str(diagram.get("title") or title or "Layer Stack"),
        desc="Layered architecture stack",
    )
    svg += header.svg + "".join(body) + eds.svg_close()
    return {
        "skill": "layer_stack",
        "title": str(diagram.get("title") or title or "Layer Stack"),
        "direction": "TD",
        "svg": svg,
        "width": canvas_w,
        "height": canvas_h,
    }


# ---------------------------------------------------------------------------
# Flywheel
# ---------------------------------------------------------------------------


def _cycle_order(
    node_ids: Sequence[str], edges: Sequence[Mapping[str, Any]]
) -> list[str] | None:
    successors: dict[str, list[str]] = {node_id: [] for node_id in node_ids}
    for edge in edges:
        source, target = str(edge.get("from")), str(edge.get("to"))
        if source in successors and target in successors and source != target:
            successors[source].append(target)
    for start in node_ids:
        path = [start]
        seen = {start}
        current = start
        guard = 0
        while guard < len(node_ids) + 2:
            guard += 1
            nxt = successors.get(current, [])
            if start in nxt and len(path) >= MIN_FLYWHEEL_STAGES:
                return path
            candidates = [target for target in nxt if target not in seen]
            if not candidates:
                break
            current = candidates[0]
            path.append(current)
            seen.add(current)
    return None


def _render_flywheel(
    source: str, theme_name: str, title: str | None
) -> dict[str, Any] | None:
    diagram = parse_mermaid_flowchart(source, title=title, skill="flywheel")
    if diagram is None:
        return None
    specs = {
        str(node["id"]): node
        for node in (diagram.get("nodes") or [])
        if isinstance(node, dict) and node.get("id")
    }
    edges = [edge for edge in (diagram.get("edges") or []) if isinstance(edge, Mapping)]
    order = _cycle_order(list(specs), edges)
    if not order or not (MIN_FLYWHEEL_STAGES <= len(order) <= MAX_FLYWHEEL_STAGES):
        return None

    tokens = eds.theme_tokens(theme_name)
    measurer = eds.default_measurer()
    key = eds.stable_key("flywheel", diagram)
    header = eds.svg_header(
        str(diagram.get("title") or title or "Flywheel"),
        "FLYWHEEL",
        780.0,
        theme_name,
        measurer=measurer,
        key=key,
    )

    count = len(order)
    center_candidates = [node_id for node_id in specs if node_id not in order]
    center_label = (
        str(specs[center_candidates[0]].get("label") or center_candidates[0])
        if center_candidates
        else ""
    )

    card_w, card_h = FLYWHEEL_CARD_W, FLYWHEEL_CARD_H
    canvas_w = 780.0
    canvas_h = snap_up(max(560.0, header.bottom + 300.0))
    content_top = header.bottom + 30.0
    content_h = canvas_h - content_top - MARGIN
    cx = canvas_w / 2.0
    cy = content_top + content_h / 2.0

    # Minimum radii so adjacent cards keep clearance on the ellipse.
    radii_needed = (card_w + FLYWHEEL_MIN_CLEARANCE) / 2.0
    rx = max(content_h * 0.95, radii_needed * 1.55)
    ry = max(content_h / 2.0 - card_h / 2.0, radii_needed * 1.15)
    rx = min(rx, (canvas_w - 2 * MARGIN - card_w) / 2.0)
    ry = min(ry, (content_h - card_h) / 2.0)

    def point_at(angle: float) -> Point:
        return Point(cx + rx * math.cos(angle), cy + ry * math.sin(angle))

    def tangent(angle: float) -> float:
        return math.atan2(ry * math.cos(angle), -rx * math.sin(angle))

    angles = [-math.pi / 2.0 + index * (2 * math.pi / count) for index in range(count)]
    body: list[str] = [f'<g id="{key}-flywheel">']

    # Guide ring.
    body.append(
        f'<ellipse cx="{fmt(cx)}" cy="{fmt(cy)}" rx="{fmt(rx)}" ry="{fmt(ry)}" '
        f'fill="none" stroke="{tokens.hairline}" stroke-width="0.8" '
        f'stroke-dasharray="3 6"/>'
    )

    # Arc connectors first (behind cards).
    step = 2 * math.pi / count
    trim = 0.16

    def bezier_arc(a0: float, a1: float) -> tuple[Point, Point, Point, Point]:
        p0 = point_at(a0)
        p3 = point_at(a1)
        delta = a1 - a0
        k = (4.0 / 3.0) * math.tan(delta / 4.0)
        d0 = Point(-rx * math.sin(a0), ry * math.cos(a0))
        d1 = Point(-rx * math.sin(a1), ry * math.cos(a1))
        c1 = Point(p0.x + k * d0.x, p0.y + k * d0.y)
        c2 = Point(p3.x - k * d1.x, p3.y - k * d1.y)
        return p0, c1, c2, p3

    for index in range(count):
        start_angle = angles[index] + trim
        end_angle = angles[index] + step - trim
        p0, c1, c2, p3 = bezier_arc(start_angle, end_angle)
        body.append(
            f'<path d="M {fmt(p0.x)} {fmt(p0.y)} C {fmt(c1.x)} {fmt(c1.y)} '
            f'{fmt(c2.x)} {fmt(c2.y)} {fmt(p3.x)} {fmt(p3.y)}" fill="none" '
            f'stroke="{tokens.muted}" stroke-width="1.3" stroke-linecap="round"/>'
        )
        body.append(draw_arrowhead(p3.x, p3.y, tangent(end_angle), tokens.muted, size=8.0))
        label = ""
        for edge in edges:
            if str(edge.get("from")) == order[index] and str(edge.get("to")) == order[
                (index + 1) % count
            ]:
                label = str(edge.get("label") or "")
                break
        if label:
            mid_angle = angles[index] + step / 2.0
            mid = point_at(mid_angle)
            outward = 1.12
            pill_x = cx + (mid.x - cx) * outward
            pill_y = cy + (mid.y - cy) * outward
            pill_svg, _rect = draw_label_pill(
                pill_x,
                pill_y,
                label,
                theme_name,
                font_size=8.5,
                measurer=measurer,
                color=tokens.muted,
            )
            body.append(pill_svg)

    # Stage cards.
    for index, node_id in enumerate(order):
        angle = angles[index]
        center = point_at(angle)
        rect = Rect(center.x - card_w / 2.0, center.y - card_h / 2.0, card_w, card_h)
        spec = specs[node_id]
        focal = bool(spec.get("focal"))
        body.append(
            f'<rect x="{fmt(rect.x)}" y="{fmt(rect.y)}" width="{fmt(rect.w)}" '
            f'height="{fmt(rect.h)}" rx="10" '
            f'fill="{tokens.focal_fill if focal else tokens.surface}" '
            f'stroke="{tokens.focal_stroke if focal else tokens.hairline}" '
            f'stroke-width="{2 if focal else 1}"/>'
        )
        body.append(
            f'<text x="{fmt(rect.x + 10)}" y="{fmt(rect.y + 13)}" '
            f'font-family="{eds.MONO_STACK}" font-size="8" letter-spacing="0.6" '
            f'fill="{tokens.accent if focal else tokens.muted}">{index + 1:02d}</text>'
        )
        lines, _ = wrap_text(
            str(spec.get("label") or node_id), card_w - 20, measurer, 11.5, "sans", 2
        )
        body.append(
            _centered_lines(
                rect.cx,
                rect.y + (card_h - len(lines) * 15.0) / 2.0 + 3.0,
                lines,
                size=11.5,
                line_height=15.0,
                family="sans",
                fill=tokens.ink,
                weight="bold" if focal else None,
            )
        )

    if center_label:
        pill_svg, pill_rect = draw_label_pill(
            cx,
            cy,
            center_label,
            theme_name,
            font_size=9.5,
            measurer=measurer,
            color=tokens.ink,
            background=tokens.surface,
            height=26.0,
            padding=12.0,
        )
        body.append(
            f'<rect x="{fmt(pill_rect.x)}" y="{fmt(pill_rect.y)}" '
            f'width="{fmt(pill_rect.w)}" height="{fmt(pill_rect.h)}" '
            f'rx="{fmt(pill_rect.h / 2)}" fill="{tokens.surface}" '
            f'stroke="{tokens.hairline}" stroke-width="1"/>'
        )
        body.append(pill_svg)
    else:
        # Minimal core emblem when the transcript names no central thesis.
        body.append(
            f'<circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="5" fill="{tokens.muted}"/>'
        )
        body.append(
            f'<circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="12" fill="none" '
            f'stroke="{tokens.hairline}" stroke-width="0.9"/>'
        )

    body.append("</g>")
    svg = eds.svg_open(
        canvas_w,
        canvas_h,
        theme_name,
        key=key,
        title=str(diagram.get("title") or title or "Flywheel"),
        desc=f"Flywheel with {count} stages",
    )
    svg += header.svg + "".join(body) + eds.svg_close()
    return {
        "skill": "flywheel",
        "title": str(diagram.get("title") or title or "Flywheel"),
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
    """Render a Family 3 fence, or ``None`` when it cannot be parsed."""
    theme_name = "dark" if str(theme or "").lower() == "dark" else "light"
    skill_id = str(skill or "").strip().lower()
    try:
        if skill_id == "layer_stack":
            return _render_layer_stack(source, theme_name, title)
        if skill_id == "flywheel":
            return _render_flywheel(source, theme_name, title)
    except Exception:  # defensive: a family bug must never break an export
        return None
    return None
