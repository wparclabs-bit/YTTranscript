"""Family 2 renderers: tree, concept map, fishbone and treemap.

Every renderer is pure Python + :mod:`editorial_svg`, emits MuPDF-safe SVG
(explicit polygon arrowheads, numeric baselines, no scripts/markers) and returns
``None`` for anything it cannot parse cleanly so callers fall back to Mermaid.

Accepted inputs
---------------
* ``tree``          - ``flowchart TD|LR`` + ``%% editorial: tree``
* ``concept_map``   - ``mindmap`` (native) or ``flowchart`` + directive
* ``fishbone``      - ``flowchart LR`` + ``subgraph`` categories + directive,
                      or native ``ishikawa``
* ``treemap``       - ``treemap-beta`` (flat or 2-level) + optional directive
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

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
from mermaid_to_flowchart import parse_mermaid_flowchart, strip_mermaid_decorations

MARGIN = eds.MARGIN
LEVEL_GAP_TD = 62.0
LEVEL_GAP_LR = 74.0
SIBLING_GAP = 22.0
BUS_OFFSET = 24.0

TITLE_SIZE = 21.0
TITLE_LINE = 26.0

LABEL_SIZE = 12.5
LABEL_LINE = 16.5
SUBLABEL_SIZE = 9.0
SUBLABEL_LINE = 12.0
SUBLABEL_GAP = 5.0

CARD_RADIUS = 8.0
ACCENT_RULE = 3.0


# ---------------------------------------------------------------------------
# Small drawing helpers shared by the family
# ---------------------------------------------------------------------------


def _text_lines(
    cx: float,
    top: float,
    lines: Sequence[str],
    *,
    size: float = LABEL_SIZE,
    line_height: float = LABEL_LINE,
    family: str = "sans",
    fill: str,
    weight: str | None = None,
    letter_spacing: float | None = None,
) -> str:
    stacked = "".join(
        f'<text x="{fmt(cx)}" y="{fmt(top + size * eds.BASELINE_RATIO + index * line_height)}" '
        f'text-anchor="middle" '
        f'font-family="{eds.SANS_STACK if family == "sans" else eds.MONO_STACK if family == "mono" else eds.SERIF_STACK}" '
        f'font-size="{fmt(size)}" fill="{fill}"'
        + (f' font-weight="{weight}"' if weight else "")
        + (f' letter-spacing="{fmt(letter_spacing)}"' if letter_spacing is not None else "")
        + f">{svg_escape(line)}</text>"
        for index, line in enumerate(lines)
    )
    return stacked


def _card(
    rect: Rect,
    lines: Sequence[str],
    sublines: Sequence[str],
    *,
    theme: eds.ThemeTokens,
    focal: bool = False,
    radius: float = CARD_RADIUS,
    dashed: bool = False,
    ordinal: int = 0,
    align: str = "center",
) -> str:
    """Crisp editorial node card with centred text."""
    fill = theme.focal_fill if focal else theme.surface
    stroke = theme.focal_stroke if focal else theme.hairline
    width = 2 if focal else 1
    dash = ' stroke-dasharray="6 5"' if dashed else ""
    parts = [
        f'<rect x="{fmt(rect.x)}" y="{fmt(rect.y)}" width="{fmt(rect.w)}" '
        f'height="{fmt(rect.h)}" rx="{fmt(radius)}" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="{width}"{dash}/>'
    ]
    block = len(lines) * LABEL_LINE
    if sublines:
        block += SUBLABEL_GAP + len(sublines) * SUBLABEL_LINE
    top = rect.y + (rect.h - block) / 2.0
    cx = rect.cx if align == "center" else rect.x + 14
    anchor = "middle" if align == "center" else "start"
    if ordinal:
        parts.append(
            f'<text x="{fmt(rect.x + 10)}" y="{fmt(rect.y + 13)}" '
            f'font-family="{eds.MONO_STACK}" font-size="8" letter-spacing="0.6" '
            f'fill="{theme.accent if focal else theme.muted}">{ordinal:02d}</text>'
        )
    for index, line in enumerate(lines):
        parts.append(
            f'<text x="{fmt(cx)}" y="{fmt(top + LABEL_SIZE * eds.BASELINE_RATIO + index * LABEL_LINE)}" '
            f'text-anchor="{anchor}" font-family="{eds.SANS_STACK}" '
            f'font-size="{fmt(LABEL_SIZE)}" fill="{theme.ink}"'
            + (' font-weight="bold"' if focal else "")
            + f">{svg_escape(line)}</text>"
        )
    if sublines:
        sub_top = top + len(lines) * LABEL_LINE + SUBLABEL_GAP
        for index, line in enumerate(sublines):
            parts.append(
                f'<text x="{fmt(cx)}" y="{fmt(sub_top + SUBLABEL_SIZE * 0.8 + index * SUBLABEL_LINE)}" '
                f'text-anchor="{anchor}" font-family="{eds.MONO_STACK}" '
                f'font-size="{fmt(SUBLABEL_SIZE)}" '
                f'fill="{theme.accent if focal else theme.muted}">{svg_escape(line)}</text>'
            )
    return "".join(parts)


def _eyebrow(x: float, y: float, text: str, theme: eds.ThemeTokens, *, size: float = 8.5) -> str:
    return (
        f'<text x="{fmt(x)}" y="{fmt(y)}" font-family="{eds.MONO_STACK}" '
        f'font-size="{fmt(size)}" letter-spacing="1" '
        f'fill="{theme.muted}">{svg_escape(text.upper())}</text>'
    )


# ---------------------------------------------------------------------------
# Tree
# ---------------------------------------------------------------------------


@dataclass
class _TreeNode:
    id: str
    label: str
    sublabel: str
    focal: bool
    children: list["_TreeNode"] = field(default_factory=list)
    width: float = 0.0
    height: float = 0.0
    lines: tuple[str, ...] = ()
    sublines: tuple[str, ...] = ()
    x: float = 0.0
    y: float = 0.0
    depth: int = 0


MAX_TREE_NODES = 16
MAX_TREE_DEPTH = 5


def _build_tree(diagram: Mapping[str, Any]) -> _TreeNode | None:
    specs = [
        node
        for node in (diagram.get("nodes") or [])
        if isinstance(node, dict) and node.get("id")
    ]
    if len(specs) < 2 or len(specs) > MAX_TREE_NODES:
        return None
    by_id = {str(spec["id"]): spec for spec in specs}
    children: dict[str, list[str]] = {node_id: [] for node_id in by_id}
    indegree = {node_id: 0 for node_id in by_id}
    for edge in diagram.get("edges") or []:
        if not isinstance(edge, Mapping):
            continue
        source, target = str(edge.get("from")), str(edge.get("to"))
        if source in by_id and target in by_id and source != target:
            children[source].append(target)
            indegree[target] += 1
    roots = [node_id for node_id in by_id if indegree[node_id] == 0]
    if not roots:
        return None  # fully cyclic: no hierarchy to draw

    def build(node_id: str, depth: int, seen: set[str]) -> _TreeNode | None:
        if node_id in seen or depth > MAX_TREE_DEPTH:
            return None
        seen.add(node_id)
        spec = by_id[node_id]
        node = _TreeNode(
            id=node_id,
            label=str(spec.get("label") or node_id),
            sublabel=str(spec.get("sublabel") or ""),
            focal=bool(spec.get("focal")),
            depth=depth,
        )
        for child_id in children[node_id]:
            child = build(child_id, depth + 1, seen)
            if child is not None:
                node.children.append(child)
        seen.discard(node_id)
        return node

    root = build(roots[0], 0, set())
    if root is None:
        return None
    # Attach unreachable roots as extra children so nothing is silently lost.
    reachable: set[str] = set()

    def collect(node: _TreeNode) -> None:
        reachable.add(node.id)
        for child in node.children:
            collect(child)

    collect(root)
    for extra in roots[1:]:
        node = build(extra, 1, set())
        if node is not None:
            root.children.append(node)
            collect(node)
    return root


def _measure_tree(node: _TreeNode, measurer: Any, depth_h: dict[int, float]) -> None:
    size = _size_node(
        {"id": node.id, "label": node.label, "kind": "step", "sublabel": node.sublabel},
        measurer,
    )
    node.width = size.w
    node.height = size.h
    node.lines = size.lines
    node.sublines = size.sublines
    for child in node.children:
        _measure_tree(child, measurer, depth_h)
    depth_h[node.depth] = max(depth_h.get(node.depth, 0.0), node.height)


def _subtree_width(node: _TreeNode) -> float:
    if not node.children:
        return node.width
    total = sum(_subtree_width(child) for child in node.children)
    total += SIBLING_GAP * (len(node.children) - 1)
    return max(node.width, total)


def _place_tree_td(node: _TreeNode, left: float, tops: Sequence[float]) -> None:
    total = _subtree_width(node)
    node.x = left + total / 2.0
    node.y = tops[node.depth]
    if not node.children:
        return
    widths = [_subtree_width(child) for child in node.children]
    cursor = left + (total - (sum(widths) + SIBLING_GAP * (len(widths) - 1))) / 2.0
    for child, width in zip(node.children, widths):
        _place_tree_td(child, cursor, tops)
        cursor += width + SIBLING_GAP


def _place_tree_lr(node: _TreeNode, top: float, lefts: Sequence[float]) -> None:
    total = _subtree_height(node)
    node.y = top + total / 2.0
    node.x = lefts[node.depth]
    if not node.children:
        return
    heights = [_subtree_height(child) for child in node.children]
    cursor = top + (total - (sum(heights) + SIBLING_GAP * (len(heights) - 1))) / 2.0
    for child, height in zip(node.children, heights):
        _place_tree_lr(child, cursor, lefts)
        cursor += height + SIBLING_GAP


def _subtree_height(node: _TreeNode) -> float:
    if not node.children:
        return node.height
    total = sum(_subtree_height(child) for child in node.children)
    total += SIBLING_GAP * (len(node.children) - 1)
    return max(node.height, total)


def _walk(node: _TreeNode) -> Iterable[_TreeNode]:
    yield node
    for child in node.children:
        yield from _walk(child)


def _render_tree(
    source: str, theme_name: str, title: str | None
) -> dict[str, Any] | None:
    diagram = parse_mermaid_flowchart(source, title=title, skill="tree", max_nodes=16)
    if diagram is None:
        return None
    root = _build_tree(diagram)
    if root is None:
        return None
    tokens = eds.theme_tokens(theme_name)
    measurer = eds.default_measurer()

    depth_h: dict[int, float] = {}
    _measure_tree(root, measurer, depth_h)
    max_depth = max(depth_h) if depth_h else 0
    if max_depth > MAX_TREE_DEPTH:
        return None

    direction = "LR" if str(diagram.get("direction", "TD")).upper() == "LR" else "TD"
    key = eds.stable_key("tree", diagram)
    header = eds.svg_header(
        str(diagram.get("title") or "Hierarchy"),
        "TREE",
        760.0,
        theme_name,
        measurer=measurer,
        key=key,
    )
    content_top = header.bottom + 34.0

    if direction == "TD":
        level_tops: list[float] = []
        cursor = content_top
        for depth in range(max_depth + 1):
            level_tops.append(cursor)
            cursor += depth_h[depth] + LEVEL_GAP_TD
        _place_tree_td(root, MARGIN, level_tops)
        nodes = list(_walk(root))
        min_x = min(node.x - node.width / 2.0 for node in nodes)
        max_x = max(node.x + node.width / 2.0 for node in nodes)
        dx = MARGIN - min_x
        for node in nodes:
            node.x += dx
        content_w = (max_x - min_x) + 2 * MARGIN
        content_bottom = level_tops[max_depth] + depth_h[max_depth]
    else:
        level_lefts: list[float] = []
        cursor = MARGIN + 10.0
        for depth in range(max_depth + 1):
            level_lefts.append(cursor)
            cursor += max(node.width for node in _walk(root) if node.depth == depth) + LEVEL_GAP_LR
        _place_tree_lr(root, content_top, level_lefts)
        nodes = list(_walk(root))
        min_y = min(node.y - node.height / 2.0 for node in nodes)
        dy = content_top - min_y
        for node in nodes:
            node.y += dy
        content_w = level_lefts[max_depth] + max(
            node.width for node in nodes if node.depth == max_depth
        ) + MARGIN
        content_bottom = max(node.y + node.height / 2.0 for node in nodes)

    body: list[str] = [f'<g id="{key}-tree">']
    # Bus-style connectors first (behind the cards).
    for node in _walk(root):
        if not node.children:
            continue
        if direction == "TD":
            bus_y = node.y + node.height / 2.0 + BUS_OFFSET
            child_xs = [child.x for child in node.children]
            body.append(
                f'<path d="M {fmt(node.x)} {fmt(node.y + node.height / 2.0)} '
                f'L {fmt(node.x)} {fmt(bus_y)} L {fmt(min(child_xs))} {fmt(bus_y)} '
                f'L {fmt(max(child_xs))} {fmt(bus_y)}" fill="none" '
                f'stroke="{tokens.muted}" stroke-width="1.1" stroke-linecap="round"/>'
            )
            for child in node.children:
                top = child.y - child.height / 2.0
                body.append(
                    f'<path d="M {fmt(child.x)} {fmt(bus_y)} L {fmt(child.x)} {fmt(top)}" '
                    f'fill="none" stroke="{tokens.muted}" stroke-width="1.1"/>'
                )
                body.append(
                    draw_arrowhead(
                        child.x, top, math.pi / 2.0, tokens.muted, size=7.0
                    )
                )
        else:
            bus_x = node.x + node.width / 2.0 + BUS_OFFSET
            child_ys = [child.y for child in node.children]
            body.append(
                f'<path d="M {fmt(node.x + node.width / 2.0)} {fmt(node.y)} '
                f'L {fmt(bus_x)} {fmt(node.y)} L {fmt(bus_x)} {fmt(min(child_ys))} '
                f'L {fmt(bus_x)} {fmt(max(child_ys))}" fill="none" '
                f'stroke="{tokens.muted}" stroke-width="1.1" stroke-linecap="round"/>'
            )
            for child in node.children:
                left = child.x - child.width / 2.0
                body.append(
                    f'<path d="M {fmt(bus_x)} {fmt(child.y)} L {fmt(left)} {fmt(child.y)}" '
                    f'fill="none" stroke="{tokens.muted}" stroke-width="1.1"/>'
                )
                body.append(
                    draw_arrowhead(left, child.y, math.pi, tokens.muted, size=7.0)
                )

    for node in _walk(root):
        rect = Rect(
            node.x - node.width / 2.0, node.y - node.height / 2.0, node.width, node.height
        )
        body.append(
            _card(
                rect,
                node.lines,
                node.sublines,
                theme=tokens,
                focal=node.focal or node is root,
            )
        )
        if node.depth == 0:
            body.append(
                _eyebrow(rect.x, rect.y - 7, "root", tokens)
            )
    body.append("</g>")

    canvas_w = snap_up(max(560.0, content_w))
    canvas_h = snap_up(content_bottom + MARGIN)
    svg = eds.svg_open(
        canvas_w,
        canvas_h,
        theme_name,
        key=key,
        title=str(diagram.get("title") or "Hierarchy"),
        desc=f"{direction} hierarchy tree",
    )
    svg += header.svg + "".join(body) + eds.svg_close()
    return {
        "skill": "tree",
        "title": str(diagram.get("title") or title or "Hierarchy"),
        "direction": direction,
        "svg": svg,
        "width": canvas_w,
        "height": canvas_h,
    }


# ---------------------------------------------------------------------------
# Concept map
# ---------------------------------------------------------------------------

_MINDMAP_SHAPES = (
    (r"^\(\((.+)\)\)$", 1),
    (r"^\((.+)\)$", 1),
    (r"^\[(.+)\]$", 1),
    (r"^\{\{(.+)\}\}$", 1),
    (r"^\)\)(.+)\(\($", 1),
    (r"^\)(.+)\($", 1),
    (r"^\{\[(.+)\]\}$", 1),
    (r"^\[\((.+)\)\]$", 1),
)
_MINDMAP_ICON_RE = re.compile(r"::icon\([^)]*\)")
_MINDMAP_CLASS_RE = re.compile(r":::\w+")
_MINDMAP_ROOT_RE = re.compile(r"^(?:root|mindmap)(?=\s*[\(\[\{])", re.IGNORECASE)


def _clean_mindmap_label(raw: str) -> str:
    text = str(raw or "").strip()
    text = _MINDMAP_ICON_RE.sub("", text)
    text = _MINDMAP_CLASS_RE.sub("", text)
    text = text.strip()
    text = _MINDMAP_ROOT_RE.sub("", text).strip()
    for pattern, group in _MINDMAP_SHAPES:
        match = re.match(pattern, text, re.DOTALL)
        if match:
            text = match.group(group).strip()
            break
    return " ".join(text.split())


def _parse_mindmap(source: str) -> tuple[str, list[tuple[str, list[str]]]] | None:
    body, _directive, comment_title = strip_mermaid_decorations(source)
    lines = [line for line in body.split("\n") if line.strip()]
    if not lines or not lines[0].strip().lower().startswith("mindmap"):
        return None
    lines = lines[1:]
    entries: list[tuple[int, str]] = []
    indents: set[int] = set()
    for line in lines:
        expanded = line.replace("\t", "    ")
        stripped = expanded.lstrip(" ")
        if not stripped or stripped.startswith("%%"):
            continue
        indent = len(expanded) - len(stripped)
        label = _clean_mindmap_label(stripped)
        if not label:
            continue
        entries.append((indent, label))
        indents.add(indent)
    if len(entries) < 2:
        return None
    ordered = sorted(indents)
    depth_of = {indent: index for index, indent in enumerate(ordered)}
    root_label = entries[0][1]
    branches: list[tuple[str, list[str]]] = []
    for indent, label in entries[1:]:
        depth = depth_of[indent]
        if depth <= 1:
            branches.append((label, []))
        elif branches:
            branches[-1][1].append(label)
    if not branches:
        return None
    return root_label, branches[:8]


def _flowchart_to_branches(diagram: Mapping[str, Any]) -> tuple[str, list[tuple[str, list[str]]]] | None:
    specs = {
        str(node["id"]): node
        for node in (diagram.get("nodes") or [])
        if isinstance(node, dict) and node.get("id")
    }
    children: dict[str, list[str]] = {node_id: [] for node_id in specs}
    indegree = {node_id: 0 for node_id in specs}
    for edge in diagram.get("edges") or []:
        source, target = str(edge.get("from")), str(edge.get("to"))
        if source in specs and target in specs and source != target:
            children[source].append(target)
            indegree[target] += 1
    roots = [node_id for node_id in specs if indegree[node_id] == 0]
    if not roots:
        return None
    root_id = roots[0]
    root_label = str(specs[root_id].get("label") or root_id)
    branches: list[tuple[str, list[str]]] = []
    for branch_id in children[root_id]:
        leaves = [
            str(specs[leaf].get("label") or leaf) for leaf in children.get(branch_id, [])
        ]
        branches.append((str(specs[branch_id].get("label") or branch_id), leaves))
    if not branches:
        return None
    return root_label, branches[:8]


def _render_concept_map(
    source: str, theme_name: str, title: str | None
) -> dict[str, Any] | None:
    parsed = _parse_mindmap(source)
    origin = "mindmap"
    if parsed is None:
        diagram = parse_mermaid_flowchart(source, title=title, skill="concept_map")
        if diagram is None:
            return None
        parsed = _flowchart_to_branches(diagram)
        origin = "flowchart"
        if parsed is None:
            return None
    root_label, branches = parsed
    tokens = eds.theme_tokens(theme_name)
    measurer = eds.default_measurer()
    key = eds.stable_key("concept", source, title or "")
    header = eds.svg_header(
        title or root_label or "Concept Map",
        "CONCEPT MAP",
        800.0,
        theme_name,
        measurer=measurer,
        key=key,
    )
    content_top = header.bottom + 36.0

    hub_w, hub_h = 168.0, 66.0
    branch_w = 146.0
    branch_h = 42.0
    leaf_w = 92.0
    leaf_h = 26.0
    wing_gap = 32.0
    leaf_gap = 14.0

    half = math.ceil(len(branches) / 2)
    wings = [branches[:half], branches[half:]]

    wing_height = 0.0
    for wing in wings:
        rows = 0
        for _branch, leaves in wing:
            rows += max(1, len(leaves))
        wing_height = max(wing_height, rows * leaf_h + max(0, len(wing) - 1) * 26.0)
    hub_cy = content_top + max(wing_height, hub_h) / 2.0

    canvas_w = 2 * MARGIN + hub_w + 2 * (wing_gap + branch_w + leaf_gap + leaf_w)
    hub_cx = canvas_w / 2.0

    body: list[str] = [f'<g id="{key}-concept">']
    hub_rect = Rect(hub_cx - hub_w / 2.0, hub_cy - hub_h / 2.0, hub_w, hub_h)

    def wing_x(side: int, offset: float) -> float:
        if side > 0:
            return hub_cx + offset
        return hub_cx - offset

    max_bottom = hub_rect.bottom
    for side, wing in ((-1, wings[1]), (1, wings[0])):
        count = max(1, len(wing))
        slot_h = max(wing_height / count, leaf_h * 2 + 18.0) if wing else 0.0
        start_y = hub_cy - (slot_h * (len(wing) - 1)) / 2.0 if wing else hub_cy
        for index, (branch_label, leaves) in enumerate(wing):
            branch_cy = start_y + index * slot_h
            branch_cx = wing_x(side, hub_w / 2.0 + wing_gap + branch_w / 2.0)
            branch_rect = Rect(
                branch_cx - branch_w / 2.0, branch_cy - branch_h / 2.0, branch_w, branch_h
            )
            # Hub -> branch curve.
            x0 = hub_cx + side * hub_w / 2.0
            x1 = branch_cx - side * branch_w / 2.0
            control = (x0 + x1) / 2.0
            body.append(
                f'<path d="M {fmt(x0)} {fmt(hub_cy)} C {fmt(control)} {fmt(hub_cy)} '
                f'{fmt(control)} {fmt(branch_cy)} {fmt(x1)} {fmt(branch_cy)}" '
                f'fill="none" stroke="{tokens.muted}" stroke-width="1.2"/>'
            )
            body.append(
                _card(
                    branch_rect,
                    wrap_text(branch_label, branch_w - 24, measurer, 11.5, "sans", 2)[0],
                    (),
                    theme=tokens,
                    radius=7,
                )
            )
            max_bottom = max(max_bottom, branch_rect.bottom)
            leaf_count = min(len(leaves), 4)
            leaf_step = leaf_h + 8.0
            leaf_start = branch_cy - (leaf_count - 1) * leaf_step / 2.0
            for leaf_index in range(leaf_count):
                leaf_label = leaves[leaf_index]
                leaf_cy = leaf_start + leaf_index * leaf_step
                leaf_cx = wing_x(side, hub_w / 2.0 + wing_gap + branch_w + leaf_gap + leaf_w / 2.0)
                leaf_rect = Rect(
                    leaf_cx - leaf_w / 2.0, leaf_cy - leaf_h / 2.0, leaf_w, leaf_h
                )
                lx0 = branch_rect.x + (branch_rect.w if side > 0 else 0.0)
                lx1 = leaf_rect.x + (0.0 if side > 0 else leaf_rect.w)
                lctrl = (lx0 + lx1) / 2.0
                body.append(
                    f'<path d="M {fmt(lx0)} {fmt(branch_cy)} C {fmt(lctrl)} {fmt(branch_cy)} '
                    f'{fmt(lctrl)} {fmt(leaf_cy)} {fmt(lx1)} {fmt(leaf_cy)}" '
                    f'fill="none" stroke="{tokens.hairline}" stroke-width="0.9"/>'
                )
                body.append(
                    f'<rect x="{fmt(leaf_rect.x)}" y="{fmt(leaf_rect.y)}" '
                    f'width="{fmt(leaf_rect.w)}" height="{fmt(leaf_rect.h)}" '
                    f'rx="{fmt(leaf_h / 2.0)}" fill="{tokens.tint}" '
                    f'stroke="none"/>'
                )
                body.append(
                    _text_lines(
                        leaf_rect.cx,
                        leaf_rect.y + 6,
                        wrap_text(leaf_label, leaf_w - 16, measurer, 9.0, "mono", 1)[0],
                        size=9.0,
                        family="mono",
                        fill=tokens.muted,
                    )
                )
                max_bottom = max(max_bottom, leaf_rect.bottom)

    body.append(
        f'<rect x="{fmt(hub_rect.x)}" y="{fmt(hub_rect.y)}" width="{fmt(hub_rect.w)}" '
        f'height="{fmt(hub_rect.h)}" rx="12" fill="{tokens.focal_fill}" '
        f'stroke="{tokens.focal_stroke}" stroke-width="2"/>'
    )
    body.append(
        _text_lines(
            hub_rect.cx,
            hub_rect.y + (hub_h - 2 * 15.0) / 2.0,
            wrap_text(root_label, hub_w - 26, measurer, 14.0, "sans", 2)[0],
            size=14.0,
            line_height=17.0,
            fill=tokens.ink,
            weight="bold",
        )
    )
    body.append("</g>")

    canvas_h = snap_up(max_bottom + MARGIN)
    svg = eds.svg_open(
        canvas_w, canvas_h, theme_name, key=key, title=title or root_label,
        desc=f"Concept map from {origin}",
    )
    svg += header.svg + "".join(body) + eds.svg_close()
    return {
        "skill": "concept_map",
        "title": title or root_label or "Concept Map",
        "direction": "LR",
        "svg": svg,
        "width": canvas_w,
        "height": canvas_h,
    }


# ---------------------------------------------------------------------------
# Fishbone
# ---------------------------------------------------------------------------


def _parse_ishikawa(source: str) -> tuple[str, list[tuple[str, list[str]]]] | None:
    body, _directive, _title = strip_mermaid_decorations(source)
    lines = [line for line in body.split("\n") if line.strip()]
    if not lines or not lines[0].strip().lower().startswith("ishikawa"):
        return None
    entries: list[tuple[int, str]] = []
    indents: set[int] = set()
    for line in lines[1:]:
        expanded = line.replace("\t", "    ")
        stripped = expanded.lstrip(" ")
        if not stripped or stripped.startswith("%%"):
            continue
        indent = len(expanded) - len(stripped)
        entries.append((indent, _clean_mindmap_label(stripped)))
        indents.add(indent)
    if len(entries) < 2:
        return None
    ordered = sorted(indents)
    depth_of = {value: index for index, value in enumerate(ordered)}
    effect = entries[0][1]
    categories: list[tuple[str, list[str]]] = []
    for indent, label in entries[1:]:
        if depth_of[indent] <= 1:
            categories.append((label, []))
        elif categories:
            categories[-1][1].append(label)
    return (effect, categories) if categories else None


def _fishbone_from_flowchart(
    diagram: Mapping[str, Any],
) -> tuple[str, list[tuple[str, list[str]]]] | None:
    specs = {
        str(node["id"]): node
        for node in (diagram.get("nodes") or [])
        if isinstance(node, dict) and node.get("id")
    }
    groups = [g for g in (diagram.get("groups") or []) if isinstance(g, Mapping)]
    if not groups:
        return None
    in_group: set[str] = set()
    categories: list[tuple[str, list[str]]] = []
    for group in groups:
        members = [str(node_id) for node_id in (group.get("nodes") or []) if str(node_id) in specs]
        if not members:
            continue
        in_group.update(members)
        causes = [str(specs[node_id].get("label") or node_id) for node_id in members]
        categories.append((str(group.get("title") or group.get("id") or ""), causes))
    outside = [node_id for node_id in specs if node_id not in in_group]
    effect = ""
    if outside:
        effect = str(specs[outside[0]].get("label") or outside[0])
    if not effect:
        # Fall back to the most-connected node (the sink).
        indegree: dict[str, int] = {node_id: 0 for node_id in specs}
        for edge in diagram.get("edges") or []:
            target = str(edge.get("to"))
            if target in indegree:
                indegree[target] += 1
        effect = str(specs[max(indegree, key=indegree.get)].get("label") or "")
    if not effect or not categories:
        return None
    return effect, categories[:8]


def _render_fishbone(
    source: str, theme_name: str, title: str | None
) -> dict[str, Any] | None:
    parsed = _parse_ishikawa(source)
    if parsed is None:
        diagram = parse_mermaid_flowchart(source, title=title, skill="fishbone")
        if diagram is None:
            return None
        parsed = _fishbone_from_flowchart(diagram)
        if parsed is None:
            return None
    effect, categories = parsed
    tokens = eds.theme_tokens(theme_name)
    measurer = eds.default_measurer()
    key = eds.stable_key("fishbone", source, title or "")
    header = eds.svg_header(
        title or "Cause & Effect",
        "FISHBONE",
        800.0,
        theme_name,
        measurer=measurer,
        key=key,
    )

    effect_w, effect_h = 168.0, 74.0
    spine_left = MARGIN + 26.0
    canvas_w = 800.0
    effect_x = canvas_w - MARGIN - effect_w
    spine_right = effect_x - 36.0
    spine_y = header.bottom + 164.0
    effect_rect = Rect(effect_x, spine_y - effect_h / 2.0, effect_w, effect_h)
    rib_h = 116.0
    rib_dx = 58.0

    canvas_h = snap_up(spine_y + rib_h + 90.0)
    body: list[str] = [f'<g id="{key}-fishbone">']

    # Spine.
    body.append(
        f'<path d="M {fmt(spine_left)} {fmt(spine_y)} L {fmt(spine_right)} {fmt(spine_y)}" '
        f'fill="none" stroke="{tokens.ink}" stroke-width="1.6" stroke-linecap="round"/>'
    )
    body.append(
        draw_arrowhead(spine_right + 2, spine_y, 0.0, tokens.ink, size=9.0)
    )

    # Effect head.
    body.append(
        f'<rect x="{fmt(effect_rect.x)}" y="{fmt(effect_rect.y)}" '
        f'width="{fmt(effect_rect.w)}" height="{fmt(effect_rect.h)}" rx="10" '
        f'fill="{tokens.focal_fill}" stroke="{tokens.focal_stroke}" stroke-width="2"/>'
    )
    body.append(_eyebrow(effect_rect.x, effect_rect.y - 8, "effect", tokens))
    body.append(
        _text_lines(
            effect_rect.cx,
            effect_rect.y + (effect_h - 2 * 15.0) / 2.0,
            wrap_text(effect, effect_w - 24, measurer, 13.0, "sans", 2)[0],
            size=13.0,
            line_height=16.0,
            fill=tokens.ink,
            weight="bold",
        )
    )

    # Categories alternate above/below the spine, evenly spread along it.
    count = len(categories)
    usable = max(140.0, spine_right - spine_left - 70.0)
    for index, (category, causes) in enumerate(categories):
        above = index % 2 == 0
        direction = -1 if above else 1
        if count > 1:
            anchor_x = spine_left + 40.0 + usable * (index / (count - 1))
        else:
            anchor_x = spine_left + 40.0 + usable / 2.0
        anchor_x = min(anchor_x, spine_right - 20.0)
        tip = Point(anchor_x - rib_dx, spine_y + direction * rib_h)
        body.append(
            f'<path d="M {fmt(anchor_x)} {fmt(spine_y)} L {fmt(tip.x)} {fmt(tip.y)}" '
            f'fill="none" stroke="{tokens.muted}" stroke-width="1.1" '
            f'stroke-linecap="round"/>'
        )
        pill_svg, pill_rect = draw_label_pill(
            tip.x,
            tip.y + direction * 12.0,
            category or f"CATEGORY {index + 1}",
            theme_name,
            font_size=9.0,
            measurer=measurer,
            color=tokens.ink,
            background=tokens.surface,
        )
        body.append(pill_svg)
        body.append(
            f'<rect x="{fmt(pill_rect.x)}" y="{fmt(pill_rect.y)}" '
            f'width="{fmt(pill_rect.w)}" height="{fmt(pill_rect.h)}" rx="{fmt(pill_rect.h / 2)}" '
            f'fill="none" stroke="{tokens.hairline}" stroke-width="1"/>'
        )
        for cause_index, cause in enumerate(causes[:3]):
            ratio = 0.30 + cause_index * 0.26
            rx = anchor_x + (tip.x - anchor_x) * ratio
            ry = spine_y + (tip.y - spine_y) * ratio
            room_right = (effect_rect.x - 16.0) - (rx + 22.0)
            room_left = (rx - 22.0) - (MARGIN + 6.0)
            if room_right >= room_left:
                tx, room, anchor = rx + 22.0, room_right, "start"
            else:
                tx, room, anchor = rx - 22.0, room_left, "end"
            if room < 34.0:
                continue
            body.append(
                f'<path d="M {fmt(rx)} {fmt(ry)} L {fmt(tx)} {fmt(ry)}" '
                f'fill="none" stroke="{tokens.hairline}" stroke-width="0.9"/>'
            )
            text_value = measurer.truncate(cause, room, 8.5, "mono")
            body.append(
                f'<text x="{fmt(tx + (4.0 if anchor == "start" else -4.0))}" '
                f'y="{fmt(ry + 3.2)}" text-anchor="{anchor}" '
                f'font-family="{eds.MONO_STACK}" font-size="8.5" '
                f'fill="{tokens.muted}">{svg_escape(text_value)}</text>'
            )
    body.append("</g>")

    svg = eds.svg_open(
        canvas_w, canvas_h, theme_name, key=key, title=title or "Cause & Effect",
        desc="Ishikawa cause and effect diagram",
    )
    svg += header.svg + "".join(body) + eds.svg_close()
    return {
        "skill": "fishbone",
        "title": title or "Cause & Effect",
        "direction": "LR",
        "svg": svg,
        "width": canvas_w,
        "height": canvas_h,
    }


# ---------------------------------------------------------------------------
# Treemap
# ---------------------------------------------------------------------------

_TREEMAP_HEADER_RE = re.compile(r'^\s*(?:"([^"]+)"|([A-Za-z0-9][\w \-&/().]*))\s*$')
_TREEMAP_LEAF_RE = re.compile(
    r'^\s*(?:"([^"]+)"|([A-Za-z0-9][\w \-&/().]*?))\s*:\s*(-?\d+(?:\.\d+)?)\s*$'
)
_TREEMAP_CLASS_RE = re.compile(r":::\s*(\w+)\s*$")


@dataclass
class _TreeMapItem:
    label: str
    value: float
    focal: bool = False


@dataclass
class _TreeMapGroup:
    label: str
    items: list[_TreeMapItem] = field(default_factory=list)


def _parse_treemap(source: str) -> tuple[list[_TreeMapGroup], list[_TreeMapItem]] | None:
    body, _directive, _title = strip_mermaid_decorations(source)
    lines = [line for line in body.split("\n") if line.strip()]
    if not lines:
        return None
    if not lines[0].strip().lower().startswith("treemap"):
        return None
    groups: list[_TreeMapGroup] = []
    flat: list[_TreeMapItem] = []
    current: _TreeMapGroup | None = None
    for raw in lines[1:]:
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        focal = False
        match = _TREEMAP_CLASS_RE.search(line)
        if match:
            focal = match.group(1).lower() in ("focal", "accent", "highlight")
            line = _TREEMAP_CLASS_RE.sub("", line).strip()
        leaf = _TREEMAP_LEAF_RE.match(line)
        if leaf:
            label = (leaf.group(1) or leaf.group(2) or "").strip()
            value = float(leaf.group(3))
            if value <= 0 or not label:
                continue
            item = _TreeMapItem(label=label, value=value, focal=focal)
            if current is not None:
                current.items.append(item)
            else:
                flat.append(item)
            continue
        header = _TREEMAP_HEADER_RE.match(line)
        if header and not _TREEMAP_LEAF_RE.match(line):
            label = (header.group(1) or header.group(2) or "").strip()
            if label:
                current = _TreeMapGroup(label=label)
                groups.append(current)
    if groups:
        groups = [group for group in groups if group.items]
        if not groups:
            return None
        return groups, []
    if len(flat) < 2:
        return None
    return [], flat


def _squarify(
    values: Sequence[float], rect: Rect, *, min_side: float = 0.0
) -> list[Rect]:
    """Bruls-Huizing-van Wijk squarified treemap layout."""
    total = sum(value for value in values if value > 0)
    if total <= 0 or rect.w <= 0 or rect.h <= 0:
        return [Rect(rect.x, rect.y, 0.0, 0.0) for _ in values]
    scaled = [value * rect.w * rect.h / total for value in values]
    order = sorted(range(len(values)), key=lambda index: -scaled[index])
    result: list[Rect] = [Rect(rect.x, rect.y, 0.0, 0.0) for _ in values]

    def worst(row: Sequence[float], side: float) -> float:
        if not row or side <= 0:
            return float("inf")
        total_row = sum(row)
        if total_row <= 0:
            return float("inf")
        side2 = side * side
        total2 = total_row * total_row
        return max(side2 * max(row) / total2, total2 / (side2 * min(row)))

    free = Rect(rect.x, rect.y, rect.w, rect.h)
    index = 0
    while index < len(order):
        side = min(free.w, free.h)
        if side <= 0:
            break
        row: list[int] = []
        best = float("inf")
        cursor = index
        while cursor < len(order):
            candidate = row + [order[cursor]]
            score = worst([scaled[i] for i in candidate], side)
            if row and score > best:
                break
            row = candidate
            best = score
            cursor += 1
        total_row = sum(scaled[i] for i in row)
        if free.w >= free.h:
            width = total_row / free.h if free.h else 0.0
            y = free.y
            for item in row:
                height = scaled[item] / width if width else 0.0
                result[item] = Rect(free.x, y, width, height)
                y += height
            free = Rect(free.x + width, free.y, max(0.0, free.w - width), free.h)
        else:
            height = total_row / free.w if free.w else 0.0
            x = free.x
            for item in row:
                width = scaled[item] / height if height else 0.0
                result[item] = Rect(x, free.y, width, height)
                x += width
            free = Rect(free.x, free.y + height, free.w, max(0.0, free.h - height))
        index = cursor
    return result


def _render_treemap(
    source: str, theme_name: str, title: str | None
) -> dict[str, Any] | None:
    parsed = _parse_treemap(source)
    if parsed is None:
        return None
    groups, flat = parsed
    tokens = eds.theme_tokens(theme_name)
    measurer = eds.default_measurer()
    key = eds.stable_key("treemap", source, title or "")
    header = eds.svg_header(
        title or "Composition",
        "TREEMAP",
        760.0,
        theme_name,
        measurer=measurer,
        key=key,
    )

    canvas_w = 760.0
    top = header.bottom + 26.0
    map_h = 420.0
    legend_items: list[str] = []
    body: list[str] = [f'<g id="{key}-treemap">']

    if groups:
        total = sum(item.value for group in groups for item in group.items)
        group_values = [sum(item.value for item in group.items) for group in groups]
        area = Rect(MARGIN, top, canvas_w - 2 * MARGIN, map_h)
        group_rects = _squarify(group_values, area)
        focal_label = next(
            (item.label for group in groups for item in group.items if item.focal), ""
        )
        if not focal_label:
            largest = max(
                (item for group in groups for item in group.items),
                key=lambda item: item.value,
            )
            largest.focal = True
            focal_label = largest.label
        palette = (tokens.surface, tokens.tint, tokens.band)
        for group_index, (group, group_rect) in enumerate(zip(groups, group_rects)):
            header_h = 18.0 if group_rect.h > 70 else 0.0
            body.append(
                f'<rect x="{fmt(group_rect.x)}" y="{fmt(group_rect.y)}" '
                f'width="{fmt(group_rect.w)}" height="{fmt(group_rect.h)}" '
                f'fill="{palette[group_index % len(palette)]}" stroke="{tokens.paper}" '
                f'stroke-width="1.5"/>'
            )
            if header_h:
                body.append(
                    _eyebrow(
                        group_rect.x + 8, group_rect.y + 12, group.label[:24], tokens
                    )
                )
            inner = Rect(
                group_rect.x + 4,
                group_rect.y + header_h + 4,
                max(0.0, group_rect.w - 8),
                max(0.0, group_rect.h - header_h - 8),
            )
            if inner.w <= 2 or inner.h <= 2:
                continue
            cells = _squarify([item.value for item in group.items], inner)
            for item, cell in zip(group.items, cells):
                _draw_treemap_cell(
                    body,
                    cell,
                    item,
                    tokens,
                    measurer,
                    legend_items,
                    focal=bool(item.focal),
                    total=total,
                )
            if group_rect.h <= 70:
                legend_items.append(f"{group.label} (group)")
    else:
        total = sum(item.value for item in flat)
        area = Rect(MARGIN, top, canvas_w - 2 * MARGIN, map_h)
        cells = _squarify([item.value for item in flat], area)
        focal_label = next((item.label for item in flat if item.focal), "")
        if not focal_label and flat:
            largest = max(flat, key=lambda item: item.value)
            largest.focal = True
        for item, cell in zip(flat, cells):
            _draw_treemap_cell(
                body, cell, item, tokens, measurer, legend_items,
                focal=item.focal, total=total,
            )
    body.append("</g>")

    legend_svg = ""
    canvas_h = snap_up(top + map_h + 40.0)
    if legend_items:
        lines = [item for item in legend_items][:8]
        legend_svg = [
            f'<g id="{key}-legend">',
            _eyebrow(MARGIN, top + map_h + 24.0, "small cells", tokens),
        ]
        x = MARGIN + 96.0
        for entry in lines:
            text = entry[:34]
            width = measurer.width(text, 8.5, "mono") + 16.0
            legend_svg.append(
                f'<text x="{fmt(x)}" y="{fmt(top + map_h + 24.0)}" '
                f'font-family="{eds.MONO_STACK}" font-size="8.5" '
                f'fill="{tokens.muted}">{svg_escape(text)}</text>'
            )
            x += width + 10.0
            if x > canvas_w - MARGIN - 60:
                break
        legend_svg.append("</g>")
        canvas_h = snap_up(top + map_h + 52.0)

    svg = eds.svg_open(
        canvas_w, canvas_h, theme_name, key=key, title=title or "Composition",
        desc="Squarified treemap",
    )
    svg += header.svg + "".join(body) + "".join(legend_svg) + eds.svg_close()
    return {
        "skill": "treemap",
        "title": title or "Composition",
        "direction": "TD",
        "svg": svg,
        "width": canvas_w,
        "height": canvas_h,
    }


def _draw_treemap_cell(
    body: list[str],
    cell: Rect,
    item: _TreeMapItem,
    tokens: eds.ThemeTokens,
    measurer: Any,
    legend: list[str],
    *,
    focal: bool = False,
    total: float = 0.0,
) -> None:
    if cell.w <= 1 or cell.h <= 1:
        return
    fill = tokens.accent if focal else tokens.surface
    body.append(
        f'<rect x="{fmt(cell.x)}" y="{fmt(cell.y)}" width="{fmt(cell.w)}" '
        f'height="{fmt(cell.h)}" fill="{fill}" stroke="{tokens.paper}" '
        f'stroke-width="1.5"/>'
    )
    ink = "#ffffff" if focal else tokens.ink
    muted = "#fdece6" if focal else tokens.muted
    label_w = measurer.width(item.label, 11.0, "sans")
    value_text = f"{item.value:g}"
    if total > 0:
        value_text += f"  ·  {item.value / total * 100:.0f}%"
    value_w = measurer.width(value_text, 8.5, "mono")
    if cell.w < label_w + 14 or cell.h < 40:
        legend.append(f"{item.label} {item.value:g}")
        return
    lines, _ = wrap_text(item.label, cell.w - 14, measurer, 11.0, "sans", 2)
    top = cell.y + 8
    if cell.h >= 88 and len(lines) > 1:
        top = cell.y + (cell.h - len(lines) * 14.0) / 2.0
    body.append(
        _text_lines(
            cell.cx,
            top,
            lines,
            size=11.0,
            family="sans",
            fill=ink,
            weight="bold",
        )
    )
    if cell.h >= 56 and cell.w >= value_w + 12:
        body.append(
            f'<text x="{fmt(cell.cx)}" y="{fmt(cell.bottom - 9)}" text-anchor="middle" '
            f'font-family="{eds.MONO_STACK}" font-size="8.5" '
            f'fill="{muted}">{svg_escape(value_text)}</text>'
        )


# ---------------------------------------------------------------------------
# Public dispatcher
# ---------------------------------------------------------------------------


def render(
    source: str,
    theme: str = "light",
    title: str | None = None,
    skill: str | None = None,
) -> dict[str, Any] | None:
    """Render a Family 2 fence, or ``None`` when it cannot be parsed."""
    theme_name = "dark" if str(theme or "").lower() == "dark" else "light"
    skill_id = str(skill or "").strip().lower()
    try:
        if skill_id == "tree":
            return _render_tree(source, theme_name, title)
        if skill_id == "concept_map":
            return _render_concept_map(source, theme_name, title)
        if skill_id == "fishbone":
            return _render_fishbone(source, theme_name, title)
        if skill_id == "treemap":
            return _render_treemap(source, theme_name, title)
    except Exception:  # defensive: a family bug must never break an export
        return None
    return None
