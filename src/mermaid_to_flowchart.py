"""Pure-Python Mermaid flowchart parser for the editorial renderer.

This module is the bridge between the portable ``.md`` contract (standard
Mermaid that Obsidian and GitHub render without plugins) and the deterministic
editorial layout engine. It never executes JavaScript, never calls the network
and never mutates its input.

Only the Family 1 subset is supported: ``flowchart`` / ``graph`` with
``TD|TB|LR|RL``. Everything else (sequence, gantt, class, ER, …) returns
``None`` so callers fall back to the legacy Mermaid preview.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from flowchart_spec import MAX_EDGE_LABEL_CHARS

MAX_PARSED_NODES = 12

_INIT_RE = re.compile(r"%%\{.*?\}%%", re.DOTALL)
_DIRECTIVE_RE = re.compile(r"(?mi)^[ \t]*%%[ \t]*editorial:[ \t]*([a-z0-9_\-]+)[ \t]*$")
_TITLE_COMMENT_RE = re.compile(r"(?mi)^[ \t]*%%[ \t]*title:[ \t]*(.+?)[ \t]*$")
_FENCE_RE = re.compile(r"^[ \t]*```(?:mermaid)?[ \t]*\n(.*?)\n?[ \t]*```[ \t]*$", re.DOTALL)
_HEADER_RE = re.compile(
    r"^[ \t]*(?:flowchart|graph)[ \t]+(TD|TB|BT|LR|RL|TD;|LR;)?[ \t]*;?[ \t]*$", re.IGNORECASE
)
_SUBGRAPH_RE = re.compile(r"(?i)^subgraph\b[ \t]*(.*)$")
_CLASSDEF_RE = re.compile(r"(?i)^classDef[ \t]+([A-Za-z0-9_,\-]+)[ \t]+(.*)$")
_CLASS_RE = re.compile(r"(?i)^class[ \t]+([A-Za-z0-9_,\- \t]+?)[ \t]+([A-Za-z0-9_\-]+)[ \t]*;?$")
_STYLE_RE = re.compile(r"(?i)^style[ \t]+([A-Za-z0-9_,\- \t]+?)[ \t]+(.*)$")
_IGNORED_PREFIXES = ("click ", "linkstyle ", "direction ", "accTitle", "accDescr")

_DIRECTION_ALIASES = {"TD": "TD", "TB": "TD", "BT": "TD", "LR": "LR", "RL": "LR"}

_BR_RE = re.compile(r"(?i)<br\s*/?>")
_ENTITY_MAP = {
    "#quot;": '"',
    "#amp;": "&",
    "#lt;": "<",
    "#gt;": ">",
    "#39;": "'",
    "&quot;": '"',
    "&amp;": "&",
    "&lt;": "<",
    "&gt;": ">",
    "&nbsp;": " ",
}

# Opener/closer pairs, longest opener first so ``(["`` wins over ``(``.
_SHAPES: tuple[tuple[str, str, str], ...] = (
    ("([", "])", "start_end"),
    ("((", "))", "start_end"),
    ("[(", ")]", "store"),
    ("[[", "]]", "external"),
    ("{{", "}}", "decision"),
    ("[/", "/]", "step"),
    ("[\\", "\\]", "step"),
    ("[", "]", "step"),
    ("(", ")", "step"),
    ("{", "}", "decision"),
    (">", "]", "step"),
)

# Edge operators, most specific first. ``style`` is solid/dashed; ``emphasis``
# marks a thick ``==>`` primary path.
_EDGES: tuple[tuple[re.Pattern[str], str, bool], ...] = (
    (re.compile(r"<-->"), "solid", False),
    (re.compile(r"-\.->"), "dashed", False),
    (re.compile(r"-\.\s*(?P<label>[^|\n]+?)\s*\.->"), "dashed", False),
    (re.compile(r"-\.-"), "dashed", False),
    (re.compile(r"==>"), "solid", True),
    (re.compile(r"==\s*(?P<label>[^=\n]+?)\s*==>"), "solid", True),
    (re.compile(r"==="), "solid", True),
    (re.compile(r"--\s*(?P<label>[^\->\n][^>\n]*?)\s*-->"), "solid", False),
    (re.compile(r"--o"), "solid", False),
    (re.compile(r"--x"), "solid", False),
    (re.compile(r"-->"), "solid", False),
    (re.compile(r"---"), "solid", False),
    (re.compile(r"<--"), "solid", False),
    (re.compile(r"--"), "solid", False),
)

_FOCAL_COLOURS = ("bf4520", "d97757")
_FOCAL_NAMES = ("focal", "accent", "primary", "highlight")


@dataclass
class _Node:
    id: str
    label: str = ""
    sublabel: str = ""
    kind: str = "step"
    group: str | None = None

    def to_spec(self) -> dict[str, Any]:
        node: dict[str, Any] = {"id": self.id, "kind": self.kind}
        node["label"] = self.label or self.id
        if self.sublabel:
            node["sublabel"] = self.sublabel
        return node


@dataclass
class _Group:
    id: str
    title: str
    nodes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------


def _collapse(text: str) -> str:
    return " ".join(str(text or "").split())


def _decode_entities(text: str) -> str:
    for entity, replacement in _ENTITY_MAP.items():
        text = text.replace(entity, replacement)
    return text


def _clean_label(raw: str) -> tuple[str, str]:
    """Return ``(label, sublabel)`` from one Mermaid label literal."""
    text = str(raw or "").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    text = text.replace('\\"', '"').replace("\\'", "'")
    text = _decode_entities(text)
    parts = _BR_RE.split(text)
    label = _collapse(parts[0]) if parts else ""
    sublabel = _collapse(" ".join(part for part in parts[1:] if part.strip()))
    return label, sublabel


def _clean_edge_label(raw: str) -> str:
    label = _collapse(_decode_entities(str(raw or ""))).upper()
    if not label:
        return ""
    if len(label) > MAX_EDGE_LABEL_CHARS:
        label = label[: MAX_EDGE_LABEL_CHARS - 1].rstrip() + "\u2026"
    return label


def _slug(value: str) -> str:
    slug = re.sub(r"[^0-9A-Za-z_]+", "_", str(value or "").strip()).strip("_").lower()
    return slug or "group"


def _find_closer(text: str, start: int, closer: str) -> int:
    """Index of ``closer`` at/after ``start``, ignoring quoted spans."""
    quote = ""
    index = start
    length = len(text)
    while index < length:
        char = text[index]
        if quote:
            if char == "\\":
                index += 2
                continue
            if char == quote:
                quote = ""
            index += 1
            continue
        if char in "\"'":
            quote = char
            index += 1
            continue
        if text.startswith(closer, index):
            return index
        index += 1
    return -1


# ---------------------------------------------------------------------------
# Decoration stripping
# ---------------------------------------------------------------------------


def strip_mermaid_decorations(source: str) -> tuple[str, str, str]:
    """Return ``(body, editorial_skill_directive, %% title comment)``."""
    text = str(source or "").replace("\r\n", "\n").replace("\r", "\n")
    fenced = _FENCE_RE.match(text)
    if fenced:
        text = fenced.group(1)

    directive = ""
    match = _DIRECTIVE_RE.search(text)
    if match:
        directive = match.group(1).strip().lower()

    comment_title = ""
    match = _TITLE_COMMENT_RE.search(text)
    if match:
        comment_title = match.group(1).strip()

    text = _INIT_RE.sub("", text)
    lines = [
        line for line in text.split("\n") if not line.strip().startswith("%%")
    ]
    return "\n".join(lines), directive, comment_title


def _split_statements(text: str) -> list[str]:
    """Split on newlines and unquoted ``;`` while keeping shape labels intact."""
    statements: list[str] = []
    for line in text.split("\n"):
        buffer: list[str] = []
        quote = ""
        depth = 0
        for char in line:
            if quote:
                buffer.append(char)
                if char == quote:
                    quote = ""
                continue
            if char in "\"'":
                quote = char
                buffer.append(char)
                continue
            if char in "[{(":
                depth += 1
            elif char in "]})":
                depth = max(0, depth - 1)
            if char == ";" and depth == 0:
                statements.append("".join(buffer))
                buffer = []
                continue
            buffer.append(char)
        statements.append("".join(buffer))
    return [item.strip() for item in statements if item.strip()]


# ---------------------------------------------------------------------------
# Token readers
# ---------------------------------------------------------------------------


def _skip_space(text: str, index: int) -> int:
    while index < len(text) and text[index] in " \t":
        index += 1
    return index


def _read_node(text: str, index: int) -> tuple[dict[str, Any], int] | None:
    """Read ``id`` plus an optional shape group starting at ``index``."""
    index = _skip_space(text, index)
    length = len(text)
    if index >= length:
        return None
    if text[index] in "[{(>":
        return None

    start = index
    while index < length and (text[index].isalnum() or text[index] in "_."):
        index += 1
    raw_id = text[start:index]
    if not raw_id:
        return None

    node = {"id": raw_id, "label": "", "sublabel": "", "kind": "step"}
    after_id = _skip_space(text, index)
    if after_id < length:
        for opener, closer, kind in _SHAPES:
            if not text.startswith(opener, after_id):
                continue
            close_at = _find_closer(text, after_id + len(opener), closer)
            if close_at < 0:
                continue
            label, sublabel = _clean_label(text[after_id + len(opener):close_at])
            node.update(
                {"label": label, "sublabel": sublabel, "kind": kind}
            )
            index = close_at + len(closer)
            break
    return node, index


def _read_edge(text: str, index: int) -> tuple[str, bool, str, int] | None:
    """Read an edge operator plus an optional pipe label."""
    index = _skip_space(text, index)
    length = len(text)
    for pattern, style, emphasis in _EDGES:
        match = pattern.match(text, index)
        if not match:
            continue
        label = match.groupdict().get("label") or ""
        cursor = match.end()
        cursor = _skip_space(text, cursor)
        if cursor < length and text[cursor] == "|":
            close_at = text.find("|", cursor + 1)
            if close_at > cursor:
                label = text[cursor + 1: close_at]
                cursor = close_at + 1
        return style, emphasis, label, cursor
    return None


# ---------------------------------------------------------------------------
# Public parser
# ---------------------------------------------------------------------------


def parse_mermaid_flowchart(
    source: str,
    title: str | None = None,
    skill: str = "flowchart",
    *,
    direction: str | None = None,
    max_nodes: int = MAX_PARSED_NODES,
) -> dict[str, Any] | None:
    """Parse a Mermaid flowchart into a Flowchart-Spec-compatible dict.

    Returns ``None`` for unsupported diagram types, unparseable input, fewer
    than two nodes, or more than ``max_nodes`` nodes (never silently truncates).
    """
    try:
        return _parse(source, title, skill, direction, max_nodes)
    except Exception:  # defensive: a parser bug must never break an export
        return None


def _parse(
    source: str,
    title: str | None,
    skill: str,
    forced_direction: str | None,
    max_nodes: int,
) -> dict[str, Any] | None:
    body, _directive, comment_title = strip_mermaid_decorations(source)
    statements = _split_statements(body)
    if not statements:
        return None

    header_index = 0
    header_direction = "TD"
    match = None
    for position, statement in enumerate(statements):
        match = _HEADER_RE.match(statement)
        if match:
            header_index = position
            break
    if match is None:
        return None
    header_direction = _DIRECTION_ALIASES.get(
        (match.group(1) or "TD").strip().rstrip(";").upper(), "TD"
    )

    nodes: dict[str, _Node] = {}
    node_order: list[str] = []
    edges: list[dict[str, Any]] = []
    groups: dict[str, _Group] = {}
    group_stack: list[str] = []
    focal_classes: set[str] = set()
    focal_rank: dict[str, int] = {}

    def ensure_node(payload: dict[str, Any]) -> str:
        node_id = str(payload["id"])
        existing = nodes.get(node_id)
        if existing is None:
            nodes[node_id] = _Node(
                id=node_id,
                label=str(payload.get("label") or ""),
                sublabel=str(payload.get("sublabel") or ""),
                kind=str(payload.get("kind") or "step"),
                group=group_stack[-1] if group_stack else None,
            )
            node_order.append(node_id)
        else:
            if payload.get("label"):
                existing.label = str(payload["label"])
            if payload.get("sublabel"):
                existing.sublabel = str(payload["sublabel"])
            if payload.get("kind") and payload["kind"] != "step":
                existing.kind = str(payload["kind"])
        if group_stack and nodes[node_id].group is None:
            nodes[node_id].group = group_stack[-1]
        return node_id

    for statement in statements[header_index + 1:]:
        lowered = statement.lower()

        if lowered.startswith("subgraph"):
            rest = _SUBGRAPH_RE.match(statement).group(1).strip()  # type: ignore[union-attr]
            if "[" in rest and rest.endswith("]"):
                raw_id, raw_title = rest.split("[", 1)
                group_title = raw_title[:-1].strip()
                group_id = raw_id.strip() or _slug(group_title)
            elif rest:
                group_id = _slug(rest)
                group_title = rest
            else:
                group_id = f"group{len(groups) + 1}"
                group_title = ""
            group_id = group_id or f"group{len(groups) + 1}"
            groups.setdefault(group_id, _Group(id=group_id, title=group_title or group_id))
            group_stack.append(group_id)
            continue
        if lowered == "end" or lowered.startswith("end "):
            if group_stack:
                group_stack.pop()
            continue
        if any(lowered.startswith(prefix.lower()) for prefix in _IGNORED_PREFIXES):
            continue

        match = _CLASSDEF_RE.match(statement)
        if match:
            name = match.group(1).strip().lower()
            attrs = match.group(2).lower()
            if any(token in name for token in _FOCAL_NAMES) or any(
                colour in attrs for colour in _FOCAL_COLOURS
            ):
                focal_classes.add(f"__class__:{name}")
            continue
        match = _CLASS_RE.match(statement)
        if match:
            target = match.group(2).strip().lower()
            ids = [item.strip() for item in match.group(1).split(",") if item.strip()]
            if target in _FOCAL_NAMES or f"__class__:{target}" in focal_classes:
                for node_id in ids:
                    focal_rank.setdefault(node_id, len(focal_rank))
            continue
        match = _STYLE_RE.match(statement)
        if match:
            ids = [item.strip() for item in match.group(1).split(",") if item.strip()]
            attrs = match.group(2).lower()
            if any(colour in attrs for colour in _FOCAL_COLOURS):
                for node_id in ids:
                    focal_rank.setdefault(node_id, len(focal_rank))
            continue

        _parse_statement(statement, nodes, ensure_node, edges)

    if len(node_order) < 2 or len(node_order) > max_nodes:
        return None

    # Focal nodes: at most two, in declaration order.
    chosen = [node_id for node_id in node_order if node_id in focal_rank][:2]

    spec_nodes: list[dict[str, Any]] = []
    for node_id in node_order:
        node = nodes[node_id]
        payload = node.to_spec()
        if node_id in chosen:
            payload["focal"] = True
        spec_nodes.append(payload)

    spec_groups: list[dict[str, Any]] = []
    for group in groups.values():
        members = [node_id for node_id in node_order if nodes[node_id].group == group.id]
        if members:
            spec_groups.append(
                {"id": group.id, "title": group.title or group.id, "nodes": members}
            )

    diagram: dict[str, Any] = {
        "schema": 1,
        "title": _collapse(title or comment_title or "Diagram") or "Diagram",
        "direction": _DIRECTION_ALIASES.get(
            (forced_direction or header_direction).upper(), header_direction
        ),
        "nodes": spec_nodes,
        "edges": edges,
    }
    if spec_groups:
        diagram["groups"] = spec_groups
    return diagram


def _parse_statement(
    statement: str,
    nodes: dict[str, _Node],
    ensure_node: Callable[[dict[str, Any]], str],
    edges: list[dict[str, Any]],
) -> None:
    """Parse one ``A --> B --> C`` style statement into nodes and edges."""
    index = 0
    length = len(statement)
    first = _read_node(statement, index)
    if first is None:
        return
    payload, index = first
    current_ids = [ensure_node(payload)]

    while True:
        index = _skip_space(statement, index)
        if index >= length:
            break
        edge = _read_edge(statement, index)
        if edge is None:
            break
        style, emphasis, label, index = edge

        targets: list[str] = []
        while True:
            index = _skip_space(statement, index)
            if index < length and statement[index] == "&":
                index += 1
                continue
            read = _read_node(statement, index)
            if read is None:
                break
            target_payload, index = read
            targets.append(ensure_node(target_payload))
            index = _skip_space(statement, index)
            if index < length and statement[index] == "&":
                index += 1
                continue
            break

        if not targets:
            break
        clean_label = _clean_edge_label(label)
        for source in current_ids:
            for target in targets:
                if source == target:
                    continue
                edge_spec: dict[str, Any] = {
                    "from": source,
                    "to": target,
                    "style": style,
                }
                if clean_label:
                    edge_spec["label"] = clean_label
                if emphasis:
                    edge_spec["emphasis"] = True
                if edge_spec not in edges:
                    edges.append(edge_spec)
        current_ids = targets
