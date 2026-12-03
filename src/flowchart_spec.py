"""Flowchart JSON v1: tolerant extraction, deterministic repair, canonical output.

The schema is deliberately small so a language model can hit it reliably and so
the renderer can stay fully deterministic:

* at most two diagrams per document,
* at most nine nodes per diagram,
* at most two focal nodes per diagram.

Everything in this module is pure Python (no ``eval``, no network, no third
party imports).  Parsing never raises for *content* problems: malformed nodes,
dangling edges and duplicate ids are repaired and reported through a warning
list.  Only genuinely unparseable input raises :class:`FlowchartSpecError`.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Iterable, Mapping, Sequence

SCHEMA_VERSION = 1

MAX_DIAGRAMS = 2
MAX_NODES = 9
MAX_FOCAL = 2
MAX_EDGE_LABEL_CHARS = 14
MAX_NODE_LABEL_CHARS = 64
MAX_NODE_SUBLABEL_CHARS = 48
MAX_TITLE_CHARS = 72
MAX_SUBTITLE_CHARS = 96
MAX_NOTE_CHARS = 180

DEFAULT_TITLE = "Flowchart"

NODE_KINDS = ("start_end", "step", "decision", "store", "external")
EDGE_STYLES = ("solid", "dashed")

# Canonical fence used to carry validated Flowchart JSON v1 inside the
# string-based summary pipeline (markdown history, clipboard, PDF export and
# the M3 studio all detect flowchart output through this single tag).
FLOWCHART_FENCE_TAG = "yt-flowchart-json"

_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)
# The fence may sit at column 0 (legacy) or be indented inside a hybrid
# ``<details>`` block, so allow leading whitespace and a closing fence line.
_FLOWCHART_FENCE_RE = re.compile(
    r"^[ \t]*```[ \t]*" + re.escape(FLOWCHART_FENCE_TAG)
    + r"[ \t]*\r?\n?(.*?)^[ \t]*```",
    re.DOTALL | re.IGNORECASE | re.MULTILINE,
)
_FLOWCHART_OPEN_RE = re.compile(
    r"^[ \t]*```[ \t]*" + re.escape(FLOWCHART_FENCE_TAG) + r"\b",
    re.IGNORECASE | re.MULTILINE,
)
_WS_RE = re.compile(r"\s+")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ID_RE = re.compile(r"[^0-9A-Za-z_-]+")
_TRAILING_PUNCT = " ,;:-–—|/"


class FlowchartSpecError(ValueError):
    """Raised when no JSON value can be recovered from the model output."""


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------


def _ellipsize(text: str, limit: int) -> str:
    """Clamp ``text`` to ``limit`` code points, preferring a word boundary."""
    if limit < 2 or len(text) <= limit:
        return text
    cut = text[: limit - 1]
    # Prefer cutting at the last space in the second half of the budget so we
    # do not throw away most of the string just because of one early space.
    space = cut.rfind(" ")
    if space >= limit // 2:
        cut = cut[:space]
    cut = cut.rstrip(_TRAILING_PUNCT)
    if not cut:
        cut = text[: limit - 1]
    return cut + "\u2026"


def _clean_text(value: Any, limit: int) -> str:
    """Normalise whitespace/control characters and clamp to ``limit`` chars.

    ``str`` slicing is code-point based, so multi-byte UTF-8 sequences (English
    and Bahasa Indonesia both use plain Latin code points) are never split in
    the middle of a character.
    """
    if value is None or isinstance(value, bool):
        return ""
    if not isinstance(value, str):
        value = str(value)
    text = unicodedata.normalize("NFC", value)
    # Replace lone surrogates so the text can always be encoded as UTF-8/XML.
    text = text.encode("utf-8", "replace").decode("utf-8")
    text = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    text = _CONTROL_RE.sub("", text)
    text = _WS_RE.sub(" ", text).strip()
    return _ellipsize(text, limit)


def _clean_id(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if not isinstance(value, str):
        if not isinstance(value, (int, float)):
            return ""
        value = str(value)
    text = _ID_RE.sub("-", value.strip()).strip("-_")
    return text[:48]


def _unique_id(candidate: str, used: set[str]) -> str:
    if candidate not in used:
        used.add(candidate)
        return candidate
    suffix = 2
    while f"{candidate}-{suffix}" in used:
        suffix += 1
    result = f"{candidate}-{suffix}"
    used.add(result)
    return result


def _normalise_direction(value: Any) -> str:
    text = str(value or "").strip().upper()
    if text in {"LR", "RL", "LEFT", "RIGHT", "HORIZONTAL"}:
        return "LR"
    return "TD"


def _normalise_kind(value: Any) -> str:
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "start": "start_end",
        "end": "start_end",
        "startend": "start_end",
        "terminal": "start_end",
        "process": "step",
        "action": "step",
        "task": "step",
        "condition": "decision",
        "choice": "decision",
        "branch": "decision",
        "data": "store",
        "database": "store",
        "storage": "store",
        "external_system": "external",
        "system": "external",
        "integration": "external",
    }
    text = aliases.get(text, text)
    return text if text in NODE_KINDS else "step"


def _normalise_style(value: Any) -> str:
    text = str(value or "").strip().lower()
    return text if text in EDGE_STYLES else "solid"


# ---------------------------------------------------------------------------
# JSON extraction
# ---------------------------------------------------------------------------


def _match_json_value(text: str, start: int) -> str:
    """Return the first balanced ``{...}``/``[...]`` value starting at ``start``."""
    opener = text[start]
    closer = "}" if opener == "{" else "]"
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    raise FlowchartSpecError("unbalanced JSON value in model output")


def extract_json_value(raw: str) -> Any:
    """Recover the first JSON object/array from prose or a markdown fence."""
    if not isinstance(raw, str):
        return raw
    candidates: list[str] = [match.group(1) for match in _FENCE_RE.finditer(raw)]
    candidates.append(raw)
    last_error: Exception | None = None
    for candidate in candidates:
        starts = [i for i in (candidate.find("{"), candidate.find("[")) if i >= 0]
        if not starts:
            continue
        start = min(starts)
        try:
            payload = json.loads(_match_json_value(candidate, start))
        except (FlowchartSpecError, ValueError) as error:  # pragma: no cover - defensive
            last_error = error
            continue
        return payload
    raise FlowchartSpecError(
        "no JSON object or array found in model output"
        + (f": {last_error}" if last_error else "")
    )


# ---------------------------------------------------------------------------
# Graph helpers
# ---------------------------------------------------------------------------


def topological_order(node_ids: Sequence[str], edges: Iterable[tuple[str, str]]) -> list[str]:
    """Stable Kahn topological order; cyclic leftovers keep input order."""
    ordered = list(dict.fromkeys(node_ids))
    adjacency: dict[str, list[str]] = {node_id: [] for node_id in ordered}
    indegree: dict[str, int] = {node_id: 0 for node_id in ordered}
    for source, target in edges:
        if source in adjacency and target in indegree and source != target:
            adjacency[source].append(target)
            indegree[target] += 1
    queue = [node_id for node_id in ordered if indegree[node_id] == 0]
    result: list[str] = []
    while queue:
        node_id = queue.pop(0)
        result.append(node_id)
        for neighbour in adjacency[node_id]:
            indegree[neighbour] -= 1
            if indegree[neighbour] == 0:
                queue.append(neighbour)
    if len(result) < len(ordered):
        result.extend(node_id for node_id in ordered if node_id not in result)
    return result


# ---------------------------------------------------------------------------
# Diagram normalisation
# ---------------------------------------------------------------------------


def _normalise_nodes(raw_nodes: Any, warnings: list[str]) -> list[dict]:
    if not isinstance(raw_nodes, list):
        warnings.append("[WARN] flowchart: 'nodes' was not a list; using an empty diagram.")
        return []
    used: set[str] = set()
    nodes: list[dict] = []
    for index, raw in enumerate(raw_nodes):
        if not isinstance(raw, dict):
            warnings.append("[WARN] flowchart: dropped a non-object node entry.")
            continue
        candidate = _clean_id(raw.get("id")) or f"n{index + 1}"
        node_id = _unique_id(candidate, used)
        if node_id != candidate:
            warnings.append(
                f"[WARN] flowchart: duplicate node id '{candidate}' renamed to '{node_id}'."
            )
        label = _clean_text(raw.get("label"), MAX_NODE_LABEL_CHARS) or node_id
        sublabel = _clean_text(raw.get("sublabel"), MAX_NODE_SUBLABEL_CHARS)
        node = {
            "id": node_id,
            "label": label,
            "kind": _normalise_kind(raw.get("kind")),
            "focal": bool(raw.get("focal")),
        }
        if sublabel:
            node["sublabel"] = sublabel
        nodes.append(node)
    return nodes


def _normalise_edges(raw_edges: Any, node_ids: set[str], warnings: list[str]) -> list[dict]:
    if raw_edges is None:
        return []
    if not isinstance(raw_edges, list):
        warnings.append("[WARN] flowchart: 'edges' was not a list; dropping all edges.")
        return []
    edges: list[dict] = []
    seen: set[tuple[str, str, str, str]] = set()
    for raw in raw_edges:
        if not isinstance(raw, dict):
            warnings.append("[WARN] flowchart: dropped a non-object edge entry.")
            continue
        source = _clean_id(raw.get("from"))
        target = _clean_id(raw.get("to"))
        if not source or not target:
            warnings.append("[WARN] flowchart: dropped an edge without both endpoints.")
            continue
        if source not in node_ids or target not in node_ids:
            warnings.append(
                f"[WARN] flowchart: dropped dangling edge {source} -> {target}."
            )
            continue
        if source == target:
            warnings.append(f"[WARN] flowchart: dropped self-loop on '{source}'.")
            continue
        label = _clean_text(raw.get("label"), MAX_EDGE_LABEL_CHARS).upper()
        if len(label) > MAX_EDGE_LABEL_CHARS:
            # Uppercasing can expand a few code points (e.g. German sharp s).
            label = _ellipsize(label, MAX_EDGE_LABEL_CHARS)
        style = _normalise_style(raw.get("style"))
        key = (source, target, label, style)
        if key in seen:
            warnings.append(f"[WARN] flowchart: dropped duplicate edge {source} -> {target}.")
            continue
        seen.add(key)
        edge = {"from": source, "to": target}
        if label:
            edge["label"] = label
        edge["style"] = style
        edges.append(edge)
    return edges


def _clamp_focal(nodes: list[dict], warnings: list[str]) -> None:
    focal_seen = 0
    for node in nodes:
        if not node.get("focal"):
            continue
        focal_seen += 1
        if focal_seen > MAX_FOCAL:
            node["focal"] = False
            warnings.append(
                f"[WARN] flowchart: cleared extra focal node '{node['id']}' "
                f"(limit {MAX_FOCAL})."
            )


def _normalise_diagram(raw: dict, warnings: list[str]) -> dict:
    title = _clean_text(raw.get("title"), MAX_TITLE_CHARS) or DEFAULT_TITLE
    subtitle = _clean_text(raw.get("subtitle"), MAX_SUBTITLE_CHARS)
    note = _clean_text(raw.get("note"), MAX_NOTE_CHARS)
    nodes = _normalise_nodes(raw.get("nodes"), warnings)
    node_ids = {node["id"] for node in nodes}
    edges = _normalise_edges(raw.get("edges"), node_ids, warnings)
    diagram = {
        "schema": SCHEMA_VERSION,
        "title": title,
        "direction": _normalise_direction(raw.get("direction")),
        "nodes": nodes,
        "edges": edges,
    }
    if subtitle:
        diagram["subtitle"] = subtitle
    if note:
        diagram["note"] = note
    _clamp_focal(nodes, warnings)
    return diagram


def _split_diagram(diagram: dict, warnings: list[str]) -> list[dict]:
    """Split an oversized diagram into at most two deterministic rank chunks."""
    nodes = diagram["nodes"]
    if len(nodes) <= MAX_NODES:
        return [diagram]

    node_ids = [node["id"] for node in nodes]
    edges = [(edge["from"], edge["to"]) for edge in diagram["edges"]]
    order = topological_order(node_ids, edges)

    overflow = len(order) - MAX_NODES * MAX_DIAGRAMS
    if overflow > 0:
        warnings.append(
            f"[WARN] flowchart: '{diagram['title']}' has {len(order)} nodes; "
            f"dropping {overflow} beyond the {MAX_NODES * MAX_DIAGRAMS}-node budget."
        )
        order = order[: MAX_NODES * MAX_DIAGRAMS]

    chunks = [set(order[start : start + MAX_NODES]) for start in range(0, len(order), MAX_NODES)]
    chunk_of: dict[str, int] = {}
    for index, chunk in enumerate(chunks):
        for node_id in chunk:
            chunk_of[node_id] = index

    cross_chunk = [
        edge
        for edge in diagram["edges"]
        if chunk_of.get(edge["from"], -1) != chunk_of.get(edge["to"], -1)
    ]
    if cross_chunk:
        warnings.append(
            f"[WARN] flowchart: '{diagram['title']}' split into {len(chunks)} diagrams; "
            f"dropped {len(cross_chunk)} cross-chunk edge(s)."
        )

    result: list[dict] = []
    for index, chunk in enumerate(chunks):
        subset_nodes = [node for node in nodes if node["id"] in chunk]
        subset_edges = [
            edge
            for edge in diagram["edges"]
            if edge["from"] in chunk and edge["to"] in chunk
        ]
        copy = dict(diagram)
        copy["nodes"] = subset_nodes
        copy["edges"] = subset_edges
        if index > 0:
            copy["subtitle"] = _clean_text(
                f"{diagram.get('subtitle', '')} (continued)".strip(), MAX_SUBTITLE_CHARS
            )
        _clamp_focal(subset_nodes, warnings)
        result.append(copy)
    return result


def _normalise_container(payload: Any, warnings: list[str]) -> list[dict]:
    if isinstance(payload, dict):
        wrapped = payload.get("diagrams")
        if isinstance(wrapped, list):
            items = wrapped
        else:
            items = [payload]
    elif isinstance(payload, list):
        items = payload
    else:
        raise FlowchartSpecError("flowchart JSON must be an object or an array")
    diagrams = [item for item in items if isinstance(item, dict)]
    if len(diagrams) != len(items):
        warnings.append(
            f"[WARN] flowchart: ignored {len(items) - len(diagrams)} non-object diagram entry(s)."
        )
    if not diagrams:
        raise FlowchartSpecError("flowchart JSON contained no diagram objects")
    if len(diagrams) > MAX_DIAGRAMS:
        warnings.append(
            f"[WARN] flowchart: {len(diagrams)} diagrams supplied; keeping the first "
            f"{MAX_DIAGRAMS}."
        )
        diagrams = diagrams[:MAX_DIAGRAMS]
    return diagrams


def _dedupe_warnings(warnings: Iterable[str], limit: int = 40) -> list[str]:
    result: list[str] = []
    for warning in warnings:
        if warning not in result:
            result.append(warning)
        if len(result) >= limit:
            break
    return result


def parse_flowcharts(raw: Any) -> tuple[list[dict], list[str]]:
    """Parse any accepted shape into ``(diagrams, warnings)``.

    Accepted shapes are a canonical array, a single diagram object, or a
    ``{"diagrams": [...]}`` wrapper, each optionally wrapped in prose or a
    markdown fence when supplied as text.
    """
    payload = extract_json_value(raw) if isinstance(raw, str) else raw
    warnings: list[str] = []
    diagrams: list[dict] = []
    for item in _normalise_container(payload, warnings):
        diagrams.append(_normalise_diagram(item, warnings))
    split: list[dict] = []
    for diagram in diagrams:
        split.extend(_split_diagram(diagram, warnings))
    if len(split) > MAX_DIAGRAMS:
        warnings.append(
            f"[WARN] flowchart: {len(split)} diagrams after repair; keeping the first "
            f"{MAX_DIAGRAMS}."
        )
        split = split[:MAX_DIAGRAMS]
    for diagram in split:
        _clamp_focal(diagram["nodes"], warnings)
    return split, _dedupe_warnings(warnings)


def canonical_json(diagrams: Sequence[dict], *, indent: int = 2) -> str:
    """Canonical, byte-stable JSON for the repaired diagram list."""
    return json.dumps(list(diagrams), ensure_ascii=False, indent=indent, sort_keys=False)


def extract_visible_text(diagrams: Any) -> str:
    """Return only human-visible strings (used by the M2 CJK drift check).

    Structural JSON keys and enum values (``schema``, ``direction``, ``kind``,
    ``from``, ``to``, ``style``) are intentionally excluded so an English
    schema cannot dilute a Chinese-language percentage.
    """
    if isinstance(diagrams, dict):
        diagrams = [diagrams]
    if not isinstance(diagrams, (list, tuple)):
        return ""
    parts: list[str] = []
    for diagram in diagrams:
        if not isinstance(diagram, dict):
            continue
        for key in ("title", "subtitle", "note"):
            value = diagram.get(key)
            if isinstance(value, str) and value.strip():
                parts.append(value.strip())
        nodes = diagram.get("nodes")
        if isinstance(nodes, list):
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                for key in ("label", "sublabel"):
                    value = node.get(key)
                    if isinstance(value, str) and value.strip():
                        parts.append(value.strip())
        edges = diagram.get("edges")
        if isinstance(edges, list):
            for edge in edges:
                if isinstance(edge, dict):
                    value = edge.get("label")
                    if isinstance(value, str) and value.strip():
                        parts.append(value.strip())
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Pipeline payload codec (M2)
# ---------------------------------------------------------------------------


def encode_flowchart_payload(diagrams: Sequence[dict]) -> str:
    """Wrap validated diagrams in the canonical ``yt-flowchart-json`` fence.

    The summary pipeline is string-based, so a fence is the smallest contract
    that lets history, clipboard, the PDF exporter and the M3 studio recognise
    a flowchart output without changing any existing ``str`` caller.
    """
    body = canonical_json(diagrams)
    return f"```{FLOWCHART_FENCE_TAG}\n{body}\n```"


def _mermaid_text(value: Any) -> str:
    """Escape one label for a quoted Mermaid node/edge string."""
    text = " ".join(str(value or "").replace("\r", " ").replace("\n", " ").split())
    for bad, replacement in (('"', "'"), ("`", "'"), ("#", ""), ("<", ""), (">", "")):
        text = text.replace(bad, replacement)
    return text


# Mermaid flowchart keywords are parsed as statements, so they cannot be used as
# bare node ids. Keep this set lowercase and compare case-insensitively.
MERMAID_RESERVED_IDS = frozenset({
    "end", "subgraph", "graph", "flowchart", "class", "classdef", "style",
    "linkstyle", "click", "direction", "call", "href", "default",
    "interpolate", "acctitle", "accdescr",
})


def _mermaid_base_id(raw: Any) -> str:
    """Collapse any unsafe character to ``_`` (Mermaid ids are ``[A-Za-z0-9_]``)."""
    return re.sub(r"[^0-9A-Za-z_]", "_", str(raw or "").strip())


def _mermaid_id_needs_prefix(base: str) -> bool:
    return (
        not base
        or base[0].isdigit()
        or base.lower() in MERMAID_RESERVED_IDS
    )


def _mermaid_id_map(node_ids: Sequence[str]) -> list[str]:
    """Map raw node ids (in declaration order) to Mermaid-safe identifiers.

    Safe ids keep their readable name. Reserved/digit-leading/empty ids get an
    ``n_`` prefix, and collisions are disambiguated deterministically with
    ``_2``, ``_3``... A two-pass mapping means an already-safe ``n_end`` keeps
    its name even when a reserved ``end`` also needs one.
    """
    used: set[str] = set()
    mapped: list[str | None] = [None] * len(node_ids)
    pending: list[tuple[int, str]] = []

    for index, raw in enumerate(node_ids):
        base = _mermaid_base_id(raw)
        if _mermaid_id_needs_prefix(base) or base in used:
            pending.append((index, raw))
            continue
        used.add(base)
        mapped[index] = base

    for index, raw in pending:
        base = _mermaid_base_id(raw)
        candidate = ("n_" + base) if _mermaid_id_needs_prefix(base) else base
        unique = candidate
        suffix = 2
        while unique in used:
            unique = f"{candidate}_{suffix}"
            suffix += 1
        used.add(unique)
        mapped[index] = unique
    return [value or "n_" for value in mapped]


_MERMAID_SHAPES = {
    "start_end": ("([", "])"),
    "decision": ("{", "}"),
    "store": ("[(", ")]"),
    "external": ("[[", "]]"),
    "step": ("[", "]"),
}


def diagram_to_mermaid(
    diagram: Mapping[str, Any], effective_direction: str = "TD"
) -> str:
    """Compile one validated diagram to deterministic Obsidian-friendly Mermaid.

    ``effective_direction`` is the post-``auto_orient`` orientation, so a wide
    ``LR`` ribbon compiles as ``flowchart TD`` and stays readable in Obsidian.
    Shapes follow the editorial kinds; focal nodes get one high-contrast
    ``classDef`` that works in both Light and Dark themes. Node ids are mapped to
    safe, collision-free Mermaid identifiers without touching the source payload.
    """
    direction = "LR" if str(effective_direction).strip().upper() == "LR" else "TD"
    lines = [f"flowchart {direction}"]

    nodes = [
        node
        for node in (diagram.get("nodes") or [])
        if isinstance(node, Mapping) and node.get("id")
    ]
    node_ids = [str(node["id"]) for node in nodes]
    mapped_ids = _mermaid_id_map(node_ids)
    id_map: dict[str, str] = {}
    for raw_id, mermaid_id in zip(node_ids, mapped_ids):
        id_map.setdefault(raw_id, mermaid_id)

    for node, mermaid_id in zip(nodes, mapped_ids):
        raw_id = str(node["id"])
        label = _mermaid_text(node.get("label")) or raw_id
        sublabel = _mermaid_text(node.get("sublabel"))
        if sublabel:
            label = f"{label}<br/>{sublabel}"
        kind = str(node.get("kind") or "step").strip().lower()
        left, right = _MERMAID_SHAPES.get(kind, _MERMAID_SHAPES["step"])
        lines.append(f'    {mermaid_id}{left}"{label}"{right}')

    for edge in diagram.get("edges") or []:
        if not isinstance(edge, Mapping):
            continue
        source = id_map.get(str(edge.get("from")))
        target = id_map.get(str(edge.get("to")))
        if not source or not target or source == target:
            continue
        dashed = str(edge.get("style") or "").strip().lower() == "dashed"
        arrow = "-.->" if dashed else "-->"
        label = _mermaid_text(edge.get("label"))
        if label:
            lines.append(f'    {source} {arrow}|"{label}"| {target}')
        else:
            lines.append(f"    {source} {arrow} {target}")

    focal = [
        id_map[str(node["id"])]
        for node in nodes
        if node.get("focal") and str(node["id"]) in id_map
    ]
    if focal:
        lines.append(
            "    classDef focal fill:#bf4520,stroke:#bf4520,color:#ffffff;"
        )
        lines.append("    class " + ",".join(focal) + " focal;")
    return "\n".join(lines)


def flowchart_markdown(
    diagrams: Sequence[dict], directions: Sequence[str] | None = None
) -> str:
    """Hybrid Markdown body: a Mermaid preview above a collapsed JSON source.

    Obsidian renders the Mermaid preview without any plugin, while the canonical
    ``yt-flowchart-json`` fence inside ``<details>`` remains the single source of
    truth for YT-Transcript (Studio viewer, PDF, HTML and SVG export).
    """
    sections: list[str] = []
    for index, diagram in enumerate(diagrams):
        direction = (
            directions[index]
            if directions is not None and index < len(directions)
            else str(diagram.get("direction") or "TD")
        )
        title = _mermaid_text(diagram.get("title")) or f"Diagram {index + 1}"
        subtitle = _mermaid_text(diagram.get("subtitle"))
        note = _mermaid_text(diagram.get("note"))
        block = [f"## {title}"]
        if subtitle:
            block.extend(["", f"*{subtitle}*"])
        block.extend(
            ["", "```mermaid", diagram_to_mermaid(diagram, direction), "```"]
        )
        if note:
            block.extend(["", f"> {note}"])
        sections.append("\n".join(block))

    preview = (
        "<!-- yt-flowchart-preview:start -->\n\n"
        + "\n\n".join(sections)
        + "\n\n<!-- yt-flowchart-preview:end -->"
    )
    body = encode_flowchart_payload(diagrams)
    return (
        preview
        + "\n\n<details>\n<summary>Flowchart Source (YT-Transcript)</summary>\n\n"
        + body
        + "\n\n</details>"
    )


def is_flowchart_payload(text: Any) -> bool:
    """Return True when ``text`` contains an opening ``yt-flowchart-json`` fence."""
    return isinstance(text, str) and bool(_FLOWCHART_OPEN_RE.search(text))


def decode_flowchart_payload(text: Any) -> list[dict] | None:
    """Recover validated diagrams from an encoded payload, or ``None``.

    Parsing goes through :func:`parse_flowcharts`, so a tolerated payload is
    always canonical: repaired ids, clamped focal nodes and normalised labels.
    A tag without parseable JSON is treated as absent output, never as a
    half-valid diagram list.
    """
    if not isinstance(text, str):
        return None
    lower = text.lower()
    tag_index = lower.find(FLOWCHART_FENCE_TAG)
    if tag_index < 0:
        return None
    match = _FLOWCHART_FENCE_RE.search(text)
    if match is not None:
        candidate = match.group(1)
    else:
        candidate = text[tag_index + len(FLOWCHART_FENCE_TAG):]
    try:
        diagrams, _warnings = parse_flowcharts(candidate)
    except FlowchartSpecError:
        return None
    return diagrams or None
