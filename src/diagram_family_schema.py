"""Family 5 renderer: entity-relationship schema cards.

Pure-Python ``erDiagram`` parser plus an editorial SVG renderer with explicit
crow's-foot notation drawn from ``<line>``/``<circle>`` primitives (never
``<marker>``). Cards are placed on a deterministic grid with a guaranteed gutter
so relationship routing always has room.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import editorial_svg as eds
from editorial_svg import (
    Point,
    Rect,
    draw_label_pill,
    draw_rect,
    fmt,
    snap_up,
    svg_escape,
)
from mermaid_to_flowchart import strip_mermaid_decorations

MARGIN = eds.MARGIN
MAX_ENTITIES = 10
MAX_ATTRIBUTES = 8
VISIBLE_ATTRIBUTES = 7
CARD_GUTTER = 64.0
HEADER_H = 26.0
ROW_H = 18.0
CARD_PAD = 10.0
CARD_RADIUS = 6.0

NAME_SIZE = 9.0
TYPE_SIZE = 8.0
VERB_SIZE = 8.5


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

_CARD_TOKENS = ("||", "|o", "o|", "}|", "|{", "}o", "o{")
_CARD_ALT = "|".join(re.escape(token) for token in _CARD_TOKENS)
_ER_RELATION_RE = re.compile(
    rf"^\s*(?P<left>[A-Za-z_][A-Za-z0-9_]*)\s*(?P<lcard>{_CARD_ALT})\s*"
    rf"(?P<line>--|\.\.)\s*(?P<rcard>{_CARD_ALT})\s*"
    r"(?P<right>[A-Za-z_][A-Za-z0-9_]*)\s*(?::\s*(?P<label>.*))?$"
)
_ER_BLOCK_RE = re.compile(r"^\s*(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*\{\s*$")
_ER_ATTR_RE = re.compile(
    r"^\s*(?P<type>[A-Za-z_][A-Za-z0-9_()]*)\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r"\s*(?P<rest>.*)$"
)
_KEY_TOKEN_RE = re.compile(r"\b(PK|FK|UK)\b", re.IGNORECASE)


@dataclass
class _Attribute:
    type: str
    name: str
    keys: tuple[str, ...] = ()


@dataclass
class _Entity:
    name: str
    attributes: list[_Attribute] = field(default_factory=list)
    hidden: int = 0
    focal: bool = False
    degree: int = 0
    rect: Rect | None = None
    width: float = 0.0
    height: float = 0.0


@dataclass
class _Relation:
    left: str
    right: str
    left_card: str
    right_card: str
    dashed: bool
    label: str


def _normalise_card(token: str) -> str:
    token = token.strip()
    if token in ("||",):
        return "one"
    if token in ("|o", "o|"):
        return "zero_one"
    if token in ("}|", "|{"):
        return "one_many"
    if token in ("}o", "o{"):
        return "zero_many"
    return "one"


def _parse_er(source: str) -> dict[str, Any] | None:
    body, _directive, comment_title = strip_mermaid_decorations(source)
    lines = [line for line in body.split("\n")]
    if not lines or not lines[0].strip().lower().startswith("erdiagram"):
        return None
    entities: dict[str, _Entity] = {}
    order: list[str] = []
    relations: list[_Relation] = []
    current: _Entity | None = None
    focal_names: set[str] = set()
    for match in re.finditer(r"([A-Za-z_][A-Za-z0-9_]*)\s*:::\s*focal", source):
        focal_names.add(match.group(1))

    def ensure(name: str) -> _Entity:
        if name not in entities:
            entities[name] = _Entity(name=name)
            order.append(name)
        return entities[name]

    for raw in lines[1:]:
        text = raw.strip()
        if not text or text.startswith("%%") or text.startswith("#"):
            continue
        if text.startswith("}"):
            current = None
            continue
        if current is not None:
            attribute = _ER_ATTR_RE.match(text)
            if attribute:
                keys = tuple(
                    token.upper()
                    for token in _KEY_TOKEN_RE.findall(attribute.group("rest") or "")
                )
                current.attributes.append(
                    _Attribute(
                        type=attribute.group("type"),
                        name=attribute.group("name"),
                        keys=keys,
                    )
                )
            continue
        block = _ER_BLOCK_RE.match(text)
        if block:
            current = ensure(block.group("name"))
            continue
        relation = _ER_RELATION_RE.match(text)
        if relation:
            left = relation.group("left")
            right = relation.group("right")
            ensure(left)
            ensure(right)
            label = (relation.group("label") or "").strip().strip('"')
            relations.append(
                _Relation(
                    left=left,
                    right=right,
                    left_card=_normalise_card(relation.group("lcard")),
                    right_card=_normalise_card(relation.group("rcard")),
                    dashed=relation.group("line") == "..",
                    label=" ".join(label.split()),
                )
            )
            continue
    if not entities:
        return None
    for entity in entities.values():
        if len(entity.attributes) > MAX_ATTRIBUTES:
            entity.hidden = len(entity.attributes) - VISIBLE_ATTRIBUTES
            entity.attributes = entity.attributes[:VISIBLE_ATTRIBUTES]
        if entity.name in focal_names:
            entity.focal = True
        entity.degree = sum(
            1 for relation in relations if entity.name in (relation.left, relation.right)
        )
    if len(order) > MAX_ENTITIES:
        order = order[:MAX_ENTITIES]
    if not relations and len(order) < 2:
        return None
    hub = max((entities[name] for name in order), key=lambda entity: entity.degree)
    if not any(entities[name].focal for name in order):
        hub.focal = True
    return {
        "title": " ".join(comment_title.split()) or "Schema",
        "entities": entities,
        "order": order,
        "relations": relations,
    }


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


def _card_metrics(entity: _Entity, measurer: Any) -> None:
    name_width = measurer.width(entity.name.upper(), 9.0, "mono") + 24.0
    rows = [(attribute.name, attribute.type, attribute.keys) for attribute in entity.attributes]
    row_width = 0.0
    for name, type_name, keys in rows:
        tag = f" {'/'.join(keys)}" if keys else ""
        row_width = max(
            row_width,
            measurer.width(name, NAME_SIZE, "mono")
            + measurer.width(type_name, TYPE_SIZE, "mono")
            + measurer.width(tag, 7.0, "mono")
            + 40.0,
        )
    entity.width = snap_up(min(max(name_width, row_width, 150.0), 224.0))
    entity.height = snap_up(HEADER_H + 8.0 + max(1, len(rows) + (1 if entity.hidden else 0)) * ROW_H + 8.0)


def _grid(
    order: Sequence[str], entities: Mapping[str, _Entity], top: float
) -> tuple[dict[str, Rect], float, float]:
    count = len(order)
    columns = 1 if count == 1 else 2 if count <= 4 else 3
    rows = math.ceil(count / columns)
    cell_w = max(entities[name].width for name in order) + CARD_GUTTER
    cell_h = max(entities[name].height for name in order) + CARD_GUTTER
    rects: dict[str, Rect] = {}
    for index, name in enumerate(order):
        column = index % columns
        row = index // columns
        entity = entities[name]
        x = MARGIN + column * cell_w + (cell_w - CARD_GUTTER - entity.width) / 2.0
        y = top + row * cell_h
        entity.rect = Rect(snap_up(x), snap_up(y), entity.width, entity.height)
        rects[name] = entity.rect
    content_w = columns * cell_w - CARD_GUTTER
    content_h = rows * cell_h - CARD_GUTTER
    return rects, content_w, content_h


def _facing(a: Rect, b: Rect) -> tuple[Point, Point, Point, Point]:
    """Return (a_point, a_dir, b_point, b_dir) on the facing sides."""
    dx = b.cx - a.cx
    dy = b.cy - a.cy
    if abs(dx) >= abs(dy) * 0.9:
        if dx >= 0:
            a_point = Point(a.right, a.cy)
            b_point = Point(b.x, b.cy)
            outward = Point(1.0, 0.0)
        else:
            a_point = Point(a.x, a.cy)
            b_point = Point(b.right, b.cy)
            outward = Point(-1.0, 0.0)
    else:
        if dy >= 0:
            a_point = Point(a.cx, a.bottom)
            b_point = Point(b.cx, b.y)
            outward = Point(0.0, 1.0)
        else:
            a_point = Point(a.cx, a.y)
            b_point = Point(b.cx, b.bottom)
            outward = Point(0.0, -1.0)
    return a_point, outward, b_point, Point(-outward.x, -outward.y)


def _route(a_point: Point, b_point: Point, outward: Point, lane: float) -> list[Point]:
    if abs(outward.x) > 0.5:
        mid_x = (a_point.x + b_point.x) / 2.0 + lane
        return [a_point, Point(mid_x, a_point.y), Point(mid_x, b_point.y), b_point]
    mid_y = (a_point.y + b_point.y) / 2.0 + lane
    return [a_point, Point(a_point.x, mid_y), Point(b_point.x, mid_y), b_point]


def _crow_foot(
    edge: Point,
    outward: Point,
    kind: str,
    tokens: eds.ThemeTokens,
    length: float = 16.0,
) -> str:
    """Explicit bar / circle / three-prong fan at a relationship endpoint."""
    ux, uy = outward.x, outward.y
    px, py = -uy, ux
    stroke = tokens.ink
    parts: list[str] = []

    def at(distance: float, offset: float = 0.0) -> Point:
        return Point(edge.x + ux * distance + px * offset, edge.y + uy * distance + py * offset)

    if kind in ("one", "zero_one"):
        bar_a = at(length - 3.0, -8.0)
        bar_b = at(length - 3.0, 8.0)
        parts.append(
            f'<line x1="{fmt(bar_a.x)}" y1="{fmt(bar_a.y)}" x2="{fmt(bar_b.x)}" '
            f'y2="{fmt(bar_b.y)}" stroke="{stroke}" stroke-width="1.3"/>'
        )
    if kind in ("zero_one", "zero_many"):
        centre = at(length - 9.0)
        parts.append(
            f'<circle cx="{fmt(centre.x)}" cy="{fmt(centre.y)}" r="3.4" '
            f'fill="{tokens.paper}" stroke="{stroke}" stroke-width="1.2"/>'
        )
    if kind in ("one_many", "zero_many"):
        far = at(length)
        for offset in (-7.0, 0.0, 7.0):
            target = at(length - 13.0, offset)
            parts.append(
                f'<line x1="{fmt(far.x)}" y1="{fmt(far.y)}" x2="{fmt(target.x)}" '
                f'y2="{fmt(target.y)}" stroke="{stroke}" stroke-width="1.1"/>'
            )
    return "".join(parts)


# ---------------------------------------------------------------------------
# Renderer
# ---------------------------------------------------------------------------


def _render_er(source: str, theme: str, title: str | None) -> dict[str, Any] | None:
    parsed = _parse_er(source)
    if parsed is None:
        return None
    tokens = eds.theme_tokens(theme)
    measurer = eds.default_measurer()
    entities: dict[str, _Entity] = parsed["entities"]
    order: list[str] = parsed["order"]
    relations: list[_Relation] = parsed["relations"]
    key = eds.stable_key("er", source, title or "")
    header = eds.svg_header(
        title or parsed["title"], "ER SCHEMA", 800.0, theme, measurer=measurer, key=key
    )

    for name in order:
        _card_metrics(entities[name], measurer)
    top = header.bottom + 26.0
    rects, content_w, content_h = _grid(order, entities, top)
    canvas_w = snap_up(max(620.0, content_w + 2 * MARGIN))
    canvas_h = snap_up(max(360.0, top + content_h + MARGIN))

    body: list[str] = [f'<g id="{key}-er">']

    # Relationships first (behind the cards).
    lane_counter: dict[tuple[int, int], int] = {}
    for relation in relations:
        left_rect = rects.get(relation.left)
        right_rect = rects.get(relation.right)
        if left_rect is None or right_rect is None:
            continue
        a_point, outward, b_point, b_outward = _facing(left_rect, right_rect)
        slot_key = (round(a_point.y), round(b_point.y))
        lane = lane_counter.get(slot_key, 0)
        lane_counter[slot_key] = lane + 1
        points = _route(a_point, b_point, outward, lane * 12.0)
        dash = ' stroke-dasharray="5 4"' if relation.dashed else ""
        body.append(
            eds.draw_rounded_ortho_path(points, radius=7.0, stroke=tokens.ink, width=1.05)
        )
        body.append(_crow_foot(a_point, outward, relation.left_card, tokens))
        body.append(_crow_foot(b_point, b_outward, relation.right_card, tokens))
        if relation.label:
            mid, _angle = eds.polyline_midpoint(points)
            # Long verbs wrap (then ellipsize) inside the card gutter so a pill
            # can never grow over an entity card.
            max_w = CARD_GUTTER - 14.0
            if " " in relation.label:
                lines, _truncated = eds.wrap_text(
                    relation.label, max_w, measurer, VERB_SIZE, "mono", 2
                )
            else:
                # One long token: ellipsize instead of hard-breaking mid-word.
                lines = []
            if not lines:
                lines = [relation.label]
            lines = [
                eds.ellipsize_width(line, max_w, measurer, VERB_SIZE, "mono")
                for line in lines
            ]
            start_y = mid.y - (len(lines) - 1) * 7.0
            for offset, line in enumerate(lines):
                pill, _pill_rect = draw_label_pill(
                    mid.x,
                    start_y + offset * 14.0,
                    line,
                    theme,
                    font_size=VERB_SIZE,
                    measurer=measurer,
                    color=tokens.muted,
                )
                body.append(pill)

    # Entity cards.
    for name in order:
        entity = entities[name]
        rect = rects[name]
        body.append(
            draw_rect(
                rect,
                fill=tokens.surface,
                stroke=tokens.focal_stroke if entity.focal else tokens.hairline,
                width=1.6 if entity.focal else 1.0,
                radius=CARD_RADIUS,
            )
        )
        body.append(            f'<path d="M {fmt(rect.x + CARD_RADIUS)} {fmt(rect.y)} '
            f'L {fmt(rect.right - CARD_RADIUS)} {fmt(rect.y)} '
            f'Q {fmt(rect.right)} {fmt(rect.y)} {fmt(rect.right)} {fmt(rect.y + CARD_RADIUS)} '
            f'L {fmt(rect.right)} {fmt(rect.y + HEADER_H)} '
            f'L {fmt(rect.x)} {fmt(rect.y + HEADER_H)} '
            f'L {fmt(rect.x)} {fmt(rect.y + CARD_RADIUS)} '
            f'Q {fmt(rect.x)} {fmt(rect.y)} {fmt(rect.x + CARD_RADIUS)} {fmt(rect.y)} Z" '
            f'fill="{tokens.focal_stroke if entity.focal else tokens.tint}" stroke="none"/>'
        )
        body.append(
            f'<line x1="{fmt(rect.x)}" y1="{fmt(rect.y + HEADER_H)}" '
            f'x2="{fmt(rect.right)}" y2="{fmt(rect.y + HEADER_H)}" '
            f'stroke="{tokens.hairline}" stroke-width="0.8"/>'
        )
        body.append(
            f'<text x="{fmt(rect.x + 10)}" y="{fmt(rect.y + HEADER_H / 2.0 + 3.4)}" '
            f'font-family="{eds.MONO_STACK}" font-size="9" letter-spacing="0.8" '
            f'fill="{tokens.paper if entity.focal else tokens.ink}"'
            f' font-weight="bold">{svg_escape(entity.name.upper())}</text>'
        )
        row_y = rect.y + HEADER_H + 8.0
        for attribute in entity.attributes:
            body.append(
                f'<text x="{fmt(rect.x + 10)}" y="{fmt(row_y + 10.0)}" '
                f'font-family="{eds.MONO_STACK}" font-size="{fmt(NAME_SIZE)}" '
                f'fill="{tokens.ink}">{svg_escape(attribute.name)}</text>'
            )
            type_text = attribute.type
            if attribute.keys:
                tag = "/".join(attribute.keys)
                tag_w = measurer.width(tag, 7.0, "mono") + 8.0
                tag_x = rect.right - 10.0 - tag_w
                body.append(
                    draw_rect(
                        Rect(tag_x, row_y + 1.0, tag_w, 11.0),
                        fill=tokens.tint,
                        stroke=tokens.hairline,
                        width=0.7,
                        radius=2.5,
                    )
                )
                body.append(
                    f'<text x="{fmt(tag_x + tag_w / 2.0)}" y="{fmt(row_y + 9.4)}" '
                    f'text-anchor="middle" font-family="{eds.MONO_STACK}" font-size="7" '
                    f'fill="{tokens.muted}">{svg_escape(tag)}</text>'
                )
                type_right = tag_x - 8.0
            else:
                type_right = rect.right - 10.0
            type_w = measurer.width(type_text, TYPE_SIZE, "mono")
            body.append(
                f'<text x="{fmt(type_right - type_w)}" y="{fmt(row_y + 10.0)}" '
                f'font-family="{eds.MONO_STACK}" font-size="{fmt(TYPE_SIZE)}" '
                f'fill="{tokens.muted}">{svg_escape(type_text)}</text>'
            )
            row_y += ROW_H
        if entity.hidden:
            body.append(
                f'<text x="{fmt(rect.x + 10)}" y="{fmt(row_y + 10.0)}" '
                f'font-family="{eds.MONO_STACK}" font-size="8" fill="{tokens.muted}">'
                f"+{entity.hidden} more</text>"
            )
    body.append("</g>")

    svg = eds.svg_open(
        canvas_w,
        canvas_h,
        theme,
        key=key,
        title=title or parsed["title"],
        desc=f"ER schema with {len(order)} entities",
    )
    svg += header.svg + "".join(body) + eds.svg_close()
    return {
        "skill": "er_schema",
        "title": title or parsed["title"],
        "direction": "TD",
        "svg": svg,
        "width": canvas_w,
        "height": canvas_h,
    }


def render(
    source: str,
    theme: str = "light",
    title: str | None = None,
    skill: str | None = None,
) -> dict[str, Any] | None:
    """Render an ``erDiagram`` fence, or ``None`` when it cannot be parsed."""
    theme_name = "dark" if str(theme or "").lower() == "dark" else "light"
    if str(skill or "").strip().lower() != "er_schema":
        return None
    try:
        return _render_er(source, theme_name, title)
    except Exception:  # defensive: a family bug must never break an export
        return None
