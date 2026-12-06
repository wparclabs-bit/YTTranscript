"""Family 4 renderers: sequence diagrams and state machines.

Pure Python parsers + editorial SVG. MuPDF-safe: explicit polygon arrowheads,
numeric baselines, no scripts/markers/foreignObject, no network.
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
    draw_arrowhead,
    draw_rect,
    draw_text_lines,
    fmt,
    snap_up,
    svg_escape,
    wrap_text,
)
from mermaid_to_flowchart import strip_mermaid_decorations

MARGIN = eds.MARGIN
MAX_PARTICIPANTS = 10
MAX_MESSAGES = 20

HEADER_H = 40.0
HEADER_GAP = 26.0
ROW_H = 46.0
LIFELINE_DASH = "3 5"

LABEL_SIZE = 9.5
STATE_LABEL_SIZE = 12.5


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _tokens(theme: str) -> eds.ThemeTokens:
    return eds.theme_tokens(theme)


def _theme_name(theme: str) -> str:
    return "dark" if str(theme or "").lower() == "dark" else "light"


def _normalise_title(value: Any, fallback: str) -> str:
    text = " ".join(str(value or "").split())
    return text or fallback


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _focal_classes(source: str) -> set[str]:
    """Collect ids marked focal via ``classDef``/``class``/``:::focal``."""
    ids: set[str] = set()
    focal_names: set[str] = set()
    for line in source.splitlines():
        text = line.strip()
        match = re.match(r"(?i)^classDef\s+([A-Za-z0-9_,\-]+)\s+(.*)$", text)
        if match:
            name = match.group(1).strip().lower()
            attrs = match.group(2).lower()
            if "focal" in name or "bf4520" in attrs or "d97757" in attrs:
                focal_names.add(name)
            continue
        match = re.match(r"(?i)^class\s+([A-Za-z0-9_,\-\s]+?)\s+([A-Za-z0-9_\-]+)\s*$", text)
        if match:
            target = match.group(2).strip().lower()
            if target in focal_names or "focal" in target:
                for item in match.group(1).split(","):
                    if item.strip():
                        ids.add(item.strip())
    for match in re.finditer(r"([A-Za-z0-9_]+)\s*:::\s*focal", source):
        ids.add(match.group(1))
    return ids


# ---------------------------------------------------------------------------
# Sequence diagram
# ---------------------------------------------------------------------------

_SEQ_ARROW = r"(?P<arrow>-->>|->>|-->|->|--x|-x|--\)|-\))"
_SEQ_MSG_RE = re.compile(
    rf"^\s*(?P<from>[A-Za-z0-9_.]+)\s*{_SEQ_ARROW}\s*[+-]?\s*(?P<to>[A-Za-z0-9_.]+)"
    r"\s*(?::\s*(?P<text>.*))?$"
)
_SEQ_PARTICIPANT_RE = re.compile(
    r"(?i)^\s*(participant|actor)\s+(?P<id>[A-Za-z0-9_.]+)"
    r"(?:\s+as\s+(?P<label>.+))?\s*$"
)
_SEQ_NOTE_RE = re.compile(
    r"(?i)^\s*note\s+(?P<kind>over|right of|left of)\s+(?P<who>[^:]+?)\s*:\s*(?P<text>.*)$"
)
_SEQ_BLOCK_RE = re.compile(r"(?i)^\s*(?P<kw>loop|alt|opt|par|critical|break)\b\s*(?P<label>.*)$")
_SEQ_ELSE_RE = re.compile(r"(?i)^\s*else\b\s*(?P<label>.*)$")


@dataclass
class _Participant:
    id: str
    label: str
    kind: str = "participant"


@dataclass
class _Frame:
    kind: str
    label: str
    start: int
    end: int = -1
    branches: list[tuple[str, int]] = field(default_factory=list)


@dataclass
class _SeqEvent:
    kind: str  # message | note
    index: int
    from_id: str = ""
    to_id: str = ""
    text: str = ""
    dashed: bool = False
    arrow: str = ""
    note_kind: str = ""
    who: tuple[str, ...] = ()


def _parse_sequence(source: str) -> dict[str, Any] | None:
    body, _directive, comment_title = strip_mermaid_decorations(source)
    lines = [line for line in body.split("\n") if line.strip()]
    if not lines or not lines[0].strip().lower().startswith("sequencediagram"):
        return None

    participants: list[_Participant] = []
    by_id: dict[str, _Participant] = {}
    events: list[_SeqEvent] = []
    frames: list[_Frame] = []
    stack: list[_Frame] = []
    autonumber = False
    counter = 0

    def ensure(pid: str) -> _Participant:
        if pid not in by_id:
            participant = _Participant(id=pid, label=pid)
            by_id[pid] = participant
            participants.append(participant)
        return by_id[pid]

    for raw in lines[1:]:
        text = raw.strip()
        if not text or text.startswith("%%") or text.startswith("#"):
            continue
        lowered = text.lower()

        if lowered.startswith("autonumber"):
            autonumber = True
            continue
        if lowered in ("activate", "deactivate") or lowered.startswith(
            ("activate ", "deactivate ")
        ):
            continue
        participant_match = _SEQ_PARTICIPANT_RE.match(text)
        if participant_match:
            pid = participant_match.group("id")
            participant = ensure(pid)
            label = _clean(participant_match.group("label"))
            if label:
                participant.label = label
            participant.kind = participant_match.group(1).lower()
            continue
        note_match = _SEQ_NOTE_RE.match(text)
        if note_match:
            who = tuple(
                item.strip() for item in note_match.group("who").split(",") if item.strip()
            )
            for pid in who:
                ensure(pid)
            events.append(
                _SeqEvent(
                    kind="note",
                    index=len(events),
                    text=_clean(note_match.group("text")),
                    note_kind=note_match.group("kind").lower(),
                    who=who,
                )
            )
            continue
        block_match = _SEQ_BLOCK_RE.match(text)
        if block_match:
            frame = _Frame(
                kind=block_match.group("kw").lower(),
                label=_clean(block_match.group("label")),
                start=len(events),
                branches=[("", len(events))],
            )
            frames.append(frame)
            stack.append(frame)
            continue
        else_match = _SEQ_ELSE_RE.match(text)
        if else_match and stack:
            stack[-1].branches.append((_clean(else_match.group("label")), len(events)))
            continue
        if lowered == "end":
            if stack:
                stack.pop().end = len(events)
            continue
        message_match = _SEQ_MSG_RE.match(text)
        if message_match:
            source_id = message_match.group("from")
            target_id = message_match.group("to")
            ensure(source_id)
            ensure(target_id)
            arrow = message_match.group("arrow")
            counter += 1
            payload = _clean(message_match.group("text"))
            if autonumber:
                payload = f"{counter:02d} {payload}".strip()
            events.append(
                _SeqEvent(
                    kind="message",
                    index=len(events),
                    from_id=source_id,
                    to_id=target_id,
                    text=payload,
                    dashed=arrow.startswith("--"),
                    arrow=arrow,
                )
            )
            continue
    for frame in frames:
        if frame.end < 0:
            frame.end = len(events)

    messages = [event for event in events if event.kind == "message"]
    if not messages or len(participants) < 2:
        return None
    if len(participants) > MAX_PARTICIPANTS:
        return None
    if len(messages) > MAX_MESSAGES:
        messages = messages[:MAX_MESSAGES]
        events = events[: MAX_MESSAGES]
        for frame in frames:
            frame.end = min(frame.end, MAX_MESSAGES)
            frame.branches = [(label, min(index, MAX_MESSAGES)) for label, index in frame.branches]

    focal = _focal_classes(source)
    actors = [participant.id for participant in participants if participant.kind == "actor"]
    primary = actors[0] if actors else participants[0].id
    if focal:
        primary = next((pid for pid in focal if pid in by_id), primary)

    return {
        "title": _normalise_title(comment_title, "Sequence"),
        "participants": participants,
        "events": events,
        "frames": frames,
        "primary": primary,
    }


def _render_sequence(
    source: str, theme: str, title: str | None
) -> dict[str, Any] | None:
    parsed = _parse_sequence(source)
    if parsed is None:
        return None
    tokens = _tokens(theme)
    measurer = eds.default_measurer()
    participants: list[_Participant] = parsed["participants"]
    events: list[_SeqEvent] = parsed["events"]
    frames: list[_Frame] = parsed["frames"]
    primary: str = parsed["primary"]
    key = eds.stable_key("sequence", source, title or "")
    header = eds.svg_header(
        title or parsed["title"], "SEQUENCE", 800.0, theme, measurer=measurer, key=key
    )

    canvas_w = 800.0
    count = len(participants)
    # 6+ participants switch to a compact column: narrower cards, tighter
    # labels and a smaller message face so the whole cast stays legible.
    compact = count >= 6
    usable = canvas_w - 2 * MARGIN - 20.0
    if compact:
        card_w = max(
            64.0, min(104.0, (usable - 8.0 * (count - 1)) / max(1, count))
        )
        label_size = 9.5
        label_line = 12.0
    else:
        card_w = max(
            84.0, min(150.0, (usable - 16.0 * (count - 1)) / max(1, count))
        )
        label_size = 10.5
        label_line = 13.0
    left = MARGIN + card_w / 2.0 + 4.0
    right = canvas_w - MARGIN - card_w / 2.0 - 4.0
    spacing = (right - left) / max(1, count - 1) if count > 1 else 0.0
    positions = {participant.id: left + index * spacing for index, participant in enumerate(participants)}

    top = header.bottom + 18.0
    header_rects: dict[str, Rect] = {}
    body: list[str] = [f'<g id="{key}-sequence">']
    for participant in participants:
        cx = positions[participant.id]
        rect = Rect(cx - card_w / 2.0, top, card_w, HEADER_H)
        header_rects[participant.id] = rect
        focal = participant.id == primary
        body.append(
            draw_rect(
                rect,
                fill=tokens.focal_fill if focal else tokens.surface,
                stroke=tokens.focal_stroke if focal else tokens.hairline,
                width=2.0 if focal else 1.0,
                radius=7.0,
            )
        )
        lines = wrap_text(
            participant.label, card_w - (12.0 if compact else 16.0), measurer, label_size, "sans", 2
        )[0]
        body.append(
            draw_text_lines(
                cx,
                rect.y + (HEADER_H - len(lines) * label_line) / 2.0,
                lines,
                size=label_size,
                line_height=label_line,
                family="sans",
                fill=tokens.ink,
                anchor="middle",
                weight="bold" if focal else None,
            )
        )
        if participant.kind == "actor":
            body.append(
                f'<circle cx="{fmt(cx)}" cy="{fmt(rect.y + 7)}" r="2" fill="{tokens.accent if focal else tokens.muted}"/>'
            )

    message_rows = [event for event in events if event.kind == "message"]
    bottoms = len(message_rows) >= 7
    body_top = top + HEADER_H + HEADER_GAP
    row_of: dict[int, float] = {}
    cursor = body_top
    for event in events:
        if event.kind == "note":
            row_of[event.index] = cursor
            cursor += 34.0
        else:
            row_of[event.index] = cursor
            cursor += ROW_H
    last_y = cursor - ROW_H + 18.0
    footer_y = last_y + 34.0
    canvas_h = snap_up(footer_y + (HEADER_H + MARGIN if bottoms else MARGIN))

    # Lifelines (drawn first so everything else sits on top).
    for participant in participants:
        cx = positions[participant.id]
        start_y = top + HEADER_H
        end_y = footer_y if bottoms else last_y + 6.0
        if participant.id == primary:
            body.append(
                f'<line x1="{fmt(cx)}" y1="{fmt(start_y)}" x2="{fmt(cx)}" y2="{fmt(end_y)}" '
                f'stroke="{tokens.accent}" stroke-width="1.6"/>'
            )
        else:
            body.append(
                f'<line x1="{fmt(cx)}" y1="{fmt(start_y)}" x2="{fmt(cx)}" y2="{fmt(end_y)}" '
                f'stroke="{tokens.muted}" stroke-width="0.9" stroke-dasharray="{LIFELINE_DASH}"/>'
            )

    # Frame containers behind the messages.
    for frame in frames:
        if frame.end <= frame.start:
            continue
        first_y = row_of.get(frame.start, body_top)
        last_event = frame.end - 1
        end_y = row_of.get(last_event, first_y) + 26.0
        rect = Rect(
            MARGIN + 4.0,
            first_y - 24.0,
            canvas_w - 2 * MARGIN - 8.0,
            max(40.0, end_y - first_y + 30.0),
        )
        body.append(
            draw_rect(rect, fill="none", stroke=tokens.muted, width=0.9, radius=6.0, dashed=True)
        )
        tag = f"{frame.kind.upper()} {frame.label}".strip()
        tag_w = measurer.width(tag, 8.0, "mono") + 14.0
        body.append(
            draw_rect(
                Rect(rect.x + 10.0, rect.y - 8.0, tag_w, 16.0),
                fill=tokens.paper,
                stroke=tokens.muted,
                width=0.8,
                radius=8.0,
            )
        )
        body.append(
            f'<text x="{fmt(rect.x + 17.0)}" y="{fmt(rect.y + 3.0)}" '
            f'font-family="{eds.MONO_STACK}" font-size="8" letter-spacing="0.7" '
            f'fill="{tokens.muted}">{svg_escape(tag)}</text>'
        )
        for label, branch_index in frame.branches[1:]:
            branch_y = row_of.get(branch_index, rect.y) - 22.0
            if rect.y < branch_y < rect.bottom:
                body.append(
                    f'<line x1="{fmt(rect.x)}" y1="{fmt(branch_y)}" '
                    f'x2="{fmt(rect.right)}" y2="{fmt(branch_y)}" '
                    f'stroke="{tokens.muted}" stroke-width="0.8" stroke-dasharray="3 4"/>'
                )
                if label:
                    body.append(
                        f'<text x="{fmt(rect.x + 18.0)}" y="{fmt(branch_y - 4.0)}" '
                        f'font-family="{eds.MONO_STACK}" font-size="7.5" '
                        f'fill="{tokens.muted}">{svg_escape(label.upper())}</text>'
                    )

    # Messages and notes.
    for event in events:
        y = row_of.get(event.index, body_top)
        if event.kind == "note":
            who = [positions[pid] for pid in event.who if pid in positions] or [
                positions.get(primary, left)
            ]
            if event.note_kind == "right of":
                x0 = min(max(who) + card_w / 2.0 + 8.0, canvas_w - MARGIN - 124.0)
                rect = Rect(x0, y - 4.0, 124.0, 26.0)
            elif event.note_kind == "left of":
                right_edge = max(min(who) - card_w / 2.0 - 8.0, MARGIN + 124.0)
                rect = Rect(right_edge - 124.0, y - 4.0, 124.0, 26.0)
            else:
                x0 = min(who) - 30.0
                x1 = max(who) + 30.0
                rect = Rect(x0, y - 4.0, max(90.0, x1 - x0), 26.0)
            body.append(
                draw_rect(rect, fill=tokens.tint, stroke=tokens.muted, width=0.8, radius=4.0)
            )
            body.append(
                draw_text_lines(
                    rect.cx,
                    rect.y + 4.0,
                    wrap_text(event.text, rect.w - 16.0, measurer, 9.0, "mono", 2)[0],
                    size=9.0,
                    line_height=11.0,
                    family="mono",
                    fill=tokens.ink,
                    anchor="middle",
                )
            )
            continue

        x_from = positions.get(event.from_id, left)
        x_to = positions.get(event.to_id, right)
        dashed = event.dashed
        stroke = tokens.muted if dashed else tokens.ink
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        label = event.text
        label_size = 8.5 if compact else 9.5
        if compact:
            span = abs(x_to - x_from) if x_to != x_from else 96.0
            budget = max(28.0, span - 16.0)
        else:
            budget = abs(x_to - x_from) - 18.0 if x_to != x_from else 120.0
        label_lines = wrap_text(label, budget, measurer, label_size, "mono", 1)[0]
        if event.from_id == event.to_id:
            # Self message: compact orthogonal return loop on the right.
            loop_w = 34.0
            top_y = y - 10.0
            bottom_y = y + 12.0
            body.append(
                f'<path d="M {fmt(x_from + 4)} {fmt(top_y)} L {fmt(x_from + loop_w)} {fmt(top_y)} '
                f'L {fmt(x_from + loop_w)} {fmt(bottom_y)} L {fmt(x_from + 8)} {fmt(bottom_y)}" '
                f'fill="none" stroke="{stroke}" stroke-width="1.2"{dash}/>'
            )
            body.append(draw_arrowhead(x_from + 6.0, bottom_y, math.pi, stroke, size=7.0))
            if label_lines:
                body.append(
                    f'<text x="{fmt(x_from + loop_w + 10.0)}" y="{fmt(y + 3.5)}" '
                    f'font-family="{eds.MONO_STACK}" font-size="{fmt(label_size)}" '
                    f'fill="{tokens.muted}">{svg_escape(label_lines[0])}</text>'
                )
            continue

        direction = 1.0 if x_to > x_from else -1.0
        start_x = x_from + direction * 4.0
        end_x = x_to - direction * 8.0
        body.append(
            f'<line x1="{fmt(start_x)}" y1="{fmt(y)}" x2="{fmt(end_x)}" y2="{fmt(y)}" '
            f'stroke="{stroke}" stroke-width="1.2"{dash}/>'
        )
        body.append(
            draw_arrowhead(end_x, y, 0.0 if direction > 0 else math.pi, stroke, size=8.0)
        )
        if label_lines:
            pill_text = label_lines[0]
            text_w = measurer.width(pill_text, label_size, "mono")
            pill_w = text_w + 14.0
            pill_x = (start_x + end_x) / 2.0 - pill_w / 2.0
            body.append(
                draw_rect(
                    Rect(pill_x, y - 17.0, pill_w, 14.0),
                    fill=tokens.paper,
                    stroke=None,
                )
            )
            body.append(
                f'<text x="{fmt((start_x + end_x) / 2.0)}" y="{fmt(y - 6.0)}" '
                f'text-anchor="middle" font-family="{eds.MONO_STACK}" '
                f'font-size="{fmt(label_size)}" '
                f'fill="{tokens.ink}">{svg_escape(pill_text)}</text>'
            )

    if bottoms:
        for participant in participants:
            cx = positions[participant.id]
            rect = Rect(cx - card_w / 2.0, footer_y, card_w, HEADER_H)
            body.append(
                draw_rect(
                    rect,
                    fill=tokens.surface,
                    stroke=tokens.hairline,
                    width=1.0,
                    radius=7.0,
                )
            )
            lines = wrap_text(
                participant.label, card_w - 12.0, measurer, label_size - 0.5, "sans", 1
            )[0]
            body.append(
                draw_text_lines(
                    cx,
                    rect.y + (HEADER_H - len(lines) * label_line) / 2.0,
                    lines,
                    size=label_size - 0.5,
                    line_height=label_line,
                    family="sans",
                    fill=tokens.muted,
                    anchor="middle",
                )
            )
    body.append("</g>")

    svg = eds.svg_open(
        canvas_w,
        canvas_h,
        theme,
        key=key,
        title=title or parsed["title"],
        desc=f"Sequence diagram with {count} participants",
    )
    svg += header.svg + "".join(body) + eds.svg_close()
    return {
        "skill": "sequence",
        "title": title or parsed["title"],
        "direction": "TB",
        "svg": svg,
        "width": canvas_w,
        "height": canvas_h,
    }


# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------

_STATE_ALIAS_RE = re.compile(
    r'(?i)^\s*state\s+"(?P<label>[^"]+)"\s+as\s+(?P<id>[A-Za-z0-9_]+)\s*$'
)
_STATE_TRANSITION_RE = re.compile(
    r"^\s*(?P<source>\[\*\]|[A-Za-z0-9_]+)\s*-->\s*(?P<target>\[\*\]|[A-Za-z0-9_]+)"
    r"\s*(?::\s*(?P<label>.*))?$"
)
_STATE_DESC_RE = re.compile(r"^\s*(?P<id>[A-Za-z0-9_]+)\s*:\s*(?P<text>.+)$")
_STATE_DIRECTION_RE = re.compile(r"(?i)^\s*direction\s+(?P<dir>LR|TB|TD|RL)\s*$")
_STATE_OPEN_RE = re.compile(r"^\s*state\s+(?P<id>[A-Za-z0-9_]+)\s*\{\s*$")


@dataclass
class _State:
    id: str
    label: str
    description: str = ""
    focal: bool = False
    rank: int = 0
    rect: Rect | None = None

    @property
    def is_start(self) -> bool:
        return self.id == "[*]"


def _parse_state_machine(source: str) -> dict[str, Any] | None:
    body, _directive, comment_title = strip_mermaid_decorations(source)
    lines = [line for line in body.split("\n") if line.strip()]
    if not lines or not lines[0].strip().lower().startswith("statediagram"):
        return None
    focal = _focal_classes(source)
    states: dict[str, _State] = {}
    transitions: list[tuple[str, str, str]] = []
    direction = "LR"
    depth = 0

    def ensure(state_id: str, label: str | None = None) -> None:
        if state_id == "[*]":
            return
        if state_id not in states:
            states[state_id] = _State(id=state_id, label=label or state_id)
        elif label:
            states[state_id].label = label

    for raw in lines[1:]:
        text = raw.strip()
        if not text or text.startswith("%%") or text.startswith("#"):
            continue
        if text.startswith("}"):
            depth = max(0, depth - 1)
            continue
        alias = _STATE_ALIAS_RE.match(text)
        if alias:
            ensure(alias.group("id"), alias.group("label"))
            continue
        opened = _STATE_OPEN_RE.match(text)
        if opened:
            ensure(opened.group("id"))
            depth += 1
            continue
        direction_match = _STATE_DIRECTION_RE.match(text)
        if direction_match:
            direction = direction_match.group("dir").upper()
            if direction == "TD":
                direction = "TB"
            if direction == "RL":
                direction = "LR"
            continue
        if text.lower().startswith(("classdef", "class ", "style ", "note ")):
            continue
        transition = _STATE_TRANSITION_RE.match(text)
        if transition:
            source_id = transition.group("source")
            target_id = transition.group("target")
            label = _clean(transition.group("label"))
            if source_id == target_id:
                ensure(source_id)
            else:
                ensure(source_id)
                ensure(target_id)
            transitions.append((source_id, target_id, label))
            continue
        description = _STATE_DESC_RE.match(text)
        if description and "-->" not in text:
            ensure(description.group("id"))
            states[description.group("id")].description = _clean(description.group("text"))
            continue
    if not transitions or not states:
        return None
    for state_id in focal:
        if state_id in states:
            states[state_id].focal = True
    return {
        "title": _normalise_title(comment_title, "State Machine"),
        "states": states,
        "transitions": transitions,
        "direction": "TB" if direction == "TB" else "LR",
    }


def _state_sizes(state: _State, measurer: Any) -> tuple[float, float, list[str], list[str]]:
    lines = wrap_text(state.label, 150.0, measurer, STATE_LABEL_SIZE, "sans", 2)[0] or [state.id]
    desc_lines = (
        wrap_text(state.description, 158.0, measurer, 9.0, "mono", 2)[0]
        if state.description
        else []
    )
    width = max(126.0, max(measurer.width(line, STATE_LABEL_SIZE, "sans") for line in lines) + 42.0)
    width = min(width, 208.0)
    height = 44.0 + (18.0 if desc_lines else 0.0)
    if len(lines) > 1:
        height += 12.0
    return width, height, lines, desc_lines


def _rank_states(
    states: Mapping[str, _State], transitions: Sequence[tuple[str, str, str]]
) -> int:
    forward = [(source, target) for source, target, _label in transitions if source != target]
    incoming: dict[str, list[str]] = {state_id: [] for state_id in states}
    for source, target in forward:
        if source in states and target in states:
            incoming[target].append(source)
    starts = [source for source, _target, _label in transitions if source == "[*]" and _target != "[*]"]
    roots = [state_id for state_id in states if not incoming.get(state_id)]
    seeds = [target for target in starts if target in states] or roots or list(states)[:1]
    ranks: dict[str, int] = {}
    queue: list[str] = []
    for seed in seeds:
        if seed not in ranks:
            ranks[seed] = 0
            queue.append(seed)
    while queue:
        current = queue.pop(0)
        for source, target in forward:
            if source == current and target in states and target not in ranks:
                ranks[target] = ranks[current] + 1
                queue.append(target)
    # Back edge targets already ranked keep their first (shortest) rank.
    for state_id in states:
        ranks.setdefault(state_id, 0)
    return max(ranks.values()) if ranks else 0


def _render_state_machine(
    source: str, theme: str, title: str | None
) -> dict[str, Any] | None:
    parsed = _parse_state_machine(source)
    if parsed is None:
        return None
    tokens = _tokens(theme)
    measurer = eds.default_measurer()
    states: dict[str, _State] = parsed["states"]
    transitions: list[tuple[str, str, str]] = parsed["transitions"]
    direction: str = parsed["direction"]
    key = eds.stable_key("state", source, title or "")
    header = eds.svg_header(
        title or parsed["title"], "STATE MACHINE", 800.0, theme, measurer=measurer, key=key
    )

    # ------------------------------------------------------------------
    # Ranking: start pseudo-state first, end pseudo-state last.
    # ------------------------------------------------------------------
    forward = [(s, t) for s, t, _l in transitions if s != t and s != "[*]" and t != "[*]"]
    incoming: dict[str, list[str]] = {sid: [] for sid in states}
    for source_id, target_id in forward:
        if target_id in incoming and source_id in states:
            incoming[target_id].append(source_id)
    has_start = any(src == "[*]" and dst != "[*]" for src, dst, _l in transitions)
    has_end = any(dst == "[*]" and src != "[*]" for src, dst, _l in transitions)
    roots = [sid for sid in states if not incoming.get(sid)]
    seeds = [
        target for source, target, _label in transitions
        if source == "[*]" and target in states
    ] or roots or list(states)[:1]
    base = 1 if has_start else 0
    ranks: dict[str, int] = {}
    queue: list[str] = []
    for seed in seeds:
        if seed not in ranks:
            ranks[seed] = base
            queue.append(seed)
    while queue:
        current = queue.pop(0)
        for source_id, target_id in forward:
            if source_id == current and target_id not in ranks:
                ranks[target_id] = ranks[current] + 1
                queue.append(target_id)
    for state_id in states:
        ranks.setdefault(state_id, base)
    max_rank = max(ranks.values()) if ranks else base
    end_rank = max_rank + 1

    layers: dict[int, list[str]] = {}
    for state_id, rank in ranks.items():
        layers.setdefault(rank, []).append(state_id)
    for rank in layers:
        layers[rank].sort(key=lambda sid: list(states).index(sid))
    if has_start:
        layers.setdefault(0, [])
    if has_end:
        layers.setdefault(end_rank, [])

    sizes: dict[str, tuple[float, float, list[str], list[str]]] = {
        sid: _state_sizes(state, measurer) for sid, state in states.items()
    }
    gap_main = 72.0
    gap_cross = 20.0
    top = header.bottom + 34.0

    def extent(rank: int) -> tuple[float, float]:
        """(main-axis extent, cross-axis extent) for one rank."""
        members = layers.get(rank, [])
        if not members:
            return (16.0, 16.0) if rank == 0 and has_start else (20.0, 20.0)
        if direction == "LR":
            main = max(sizes[sid][0] for sid in members)
            cross = sum(sizes[sid][1] for sid in members) + gap_cross * (len(members) - 1)
        else:
            main = max(sizes[sid][1] for sid in members)
            cross = sum(sizes[sid][0] for sid in members) + gap_cross * (len(members) - 1)
        return main, cross

    rank_order = sorted(layers)
    main_origin = MARGIN + 24.0 if direction == "LR" else top
    cross_origin = top if direction == "LR" else MARGIN + 24.0

    # Auto-switch to top-to-bottom when a left-to-right layout would exceed the
    # print budget (equivalent to "wrapping cleanly" for a long chain).
    if direction == "LR":
        lr_main = 0.0
        for rank in rank_order:
            members = layers[rank]
            if not members:
                lr_main += 16.0 if (rank == 0 and has_start) else 20.0
            else:
                lr_main += max(sizes[sid][0] for sid in members)
        lr_main += gap_main * (len(rank_order) - 1)
        if MARGIN + 24.0 + lr_main + MARGIN > 820.0:
            direction = "TB"
            main_origin = top
            cross_origin = MARGIN + 24.0

    max_cross = max((extent(rank)[1] for rank in rank_order), default=0.0)
    rank_main: dict[int, float] = {}
    cursor = main_origin
    for rank in rank_order:
        rank_main[rank] = cursor
        cursor += extent(rank)[0] + gap_main
    total_main = cursor - gap_main - main_origin

    def slot(rank: int, index: int, width: float, height: float) -> Rect:
        main = rank_main[rank]
        _main_extent, cross_total = extent(rank)
        cross_start = cross_origin + (max_cross - cross_total) / 2.0
        if direction == "LR":
            for previous in range(index):
                cross_start += sizes[layers[rank][previous]][1] + gap_cross
            return Rect(snap_up(main), snap_up(cross_start), width, height)
        for previous in range(index):
            cross_start += sizes[layers[rank][previous]][0] + gap_cross
        return Rect(snap_up(cross_start), snap_up(main), width, height)

    node_rects: dict[str, Rect] = {}
    for rank in rank_order:
        for index, state_id in enumerate(layers[rank]):
            width, height, _lines, _desc = sizes[state_id]
            node_rects[state_id] = slot(rank, index, width, height)

    start_rect: Rect | None = None
    end_rect: Rect | None = None
    if has_start:
        main = rank_main.get(0, main_origin)
        if direction == "LR":
            start_rect = Rect(snap_up(main), snap_up(cross_origin + max_cross / 2.0 - 8.0), 16.0, 16.0)
        else:
            start_rect = Rect(snap_up(cross_origin + max_cross / 2.0 - 8.0), snap_up(main), 16.0, 16.0)
    if has_end:
        main = rank_main.get(end_rank, main_origin)
        if direction == "LR":
            end_rect = Rect(snap_up(main), snap_up(cross_origin + max_cross / 2.0 - 10.0), 20.0, 20.0)
        else:
            end_rect = Rect(snap_up(cross_origin + max_cross / 2.0 - 10.0), snap_up(main), 20.0, 20.0)

    canvas_w = snap_up(
        max(600.0, (total_main if direction == "LR" else max_cross) + MARGIN * 2 + 40.0)
    )
    canvas_h = snap_up(
        max(320.0, (max_cross if direction == "LR" else total_main) + cross_origin + MARGIN)
    )

    # Recompute the canvas from the actual bounds (nodes may be wider than extents).
    all_rects = list(node_rects.values()) + [r for r in (start_rect, end_rect) if r]
    if all_rects:
        max_x = max(rect.right for rect in all_rects)
        max_y = max(rect.bottom for rect in all_rects)
        canvas_w = snap_up(max(canvas_w, max_x + MARGIN))
        canvas_h = snap_up(max(canvas_h, max_y + MARGIN))

    # ------------------------------------------------------------------
    # Edges
    # ------------------------------------------------------------------
    def edge_point(rect: Rect, toward: Point) -> tuple[Point, float]:
        """Point on ``rect`` facing ``toward`` plus its outward normal angle."""
        dx = toward.x - rect.cx
        dy = toward.y - rect.cy
        if abs(dx) * rect.h >= abs(dy) * rect.w:
            if dx >= 0:
                return Point(rect.right, rect.cy), 0.0
            return Point(rect.x, rect.cy), math.pi
        if dy >= 0:
            return Point(rect.cx, rect.bottom), math.pi / 2.0
        return Point(rect.cx, rect.y), -math.pi / 2.0

    body: list[str] = [f'<g id="{key}-states">']
    pair_counts: dict[tuple[str, str], int] = {}
    for source_id, target_id, _label in transitions:
        pair_counts[(source_id, target_id)] = pair_counts.get((source_id, target_id), 0) + 1

    def rect_for(node_id: str, as_source: bool) -> Rect | None:
        if node_id == "[*]":
            return start_rect if as_source else end_rect
        return node_rects.get(node_id)

    for source_id, target_id, label in transitions:
        source_rect = rect_for(source_id, True)
        target_rect = rect_for(target_id, False)
        if source_rect is None or target_rect is None:
            continue
        if source_id == target_id:
            rect = source_rect
            if direction == "LR":
                y0, y1 = rect.y + rect.h * 0.30, rect.y + rect.h * 0.70
                loop = 30.0
                points = [
                    Point(rect.right, y0),
                    Point(rect.right + loop, y0),
                    Point(rect.right + loop, y1),
                    Point(rect.right + 2.0, y1),
                ]
                body.append(
                    eds.draw_rounded_ortho_path(points, radius=5.0, stroke=tokens.muted, width=1.1)
                )
                body.append(draw_arrowhead(points[3].x, points[3].y, math.pi, tokens.muted, size=7.0))
                if label:
                    body.append(
                        f'<text x="{fmt(rect.right + loop + 7)}" y="{fmt((y0 + y1) / 2.0 + 3)}" '
                        f'font-family="{eds.MONO_STACK}" font-size="8.5" '
                        f'fill="{tokens.muted}">{svg_escape(label)}</text>'
                    )
            else:
                x0, x1 = rect.x + rect.w * 0.30, rect.x + rect.w * 0.70
                loop = 28.0
                points = [
                    Point(x0, rect.y),
                    Point(x0, rect.y - loop),
                    Point(x1, rect.y - loop),
                    Point(x1, rect.y - 2.0),
                ]
                body.append(
                    eds.draw_rounded_ortho_path(points, radius=5.0, stroke=tokens.muted, width=1.1)
                )
                body.append(
                    draw_arrowhead(points[3].x, points[3].y, math.pi / 2.0, tokens.muted, size=7.0)
                )
                if label:
                    body.append(
                        f'<text x="{fmt((x0 + x1) / 2.0)}" y="{fmt(rect.y - loop - 5)}" '
                        f'text-anchor="middle" font-family="{eds.MONO_STACK}" font-size="8.5" '
                        f'fill="{tokens.muted}">{svg_escape(label)}</text>'
                    )
            continue

        # Multi-rank return transitions travel around the outside: a straight
        # mid-gap route would cut through every intermediate state card.
        source_rank = end_rank if source_id == "[*]" else ranks.get(source_id, 0)
        target_rank = 0 if target_id == "[*]" else ranks.get(target_id, 0)
        is_return = (
            target_rect.cx < source_rect.cx
            if direction == "LR"
            else target_rect.cy < source_rect.cy
        )
        if is_return and abs(source_rank - target_rank) >= 2:
            if direction == "LR":
                gutter = canvas_h - 14.0
                points = [
                    Point(source_rect.cx, source_rect.bottom),
                    Point(source_rect.cx, gutter),
                    Point(target_rect.cx, gutter),
                    Point(target_rect.cx, target_rect.bottom),
                ]
                entry_normal = -math.pi / 2.0
            else:
                right_side = (source_rect.cx + target_rect.cx) / 2.0 >= canvas_w / 2.0
                gutter = canvas_w - 14.0 if right_side else 14.0
                points = [
                    Point(source_rect.right if right_side else source_rect.x, source_rect.cy),
                    Point(gutter, source_rect.cy),
                    Point(gutter, target_rect.cy),
                    Point(target_rect.right if right_side else target_rect.x, target_rect.cy),
                ]
                entry_normal = math.pi if right_side else 0.0
            body.append(
                eds.draw_rounded_ortho_path(points, radius=10.0, stroke=tokens.ink, width=1.15)
            )
            body.append(
                draw_arrowhead(points[3].x, points[3].y, entry_normal + math.pi, tokens.ink, size=7.5)
            )
            if label:
                if direction == "LR":
                    pill_x = (points[1].x + points[2].x) / 2.0
                    pill_y = gutter - 9.0
                else:
                    _probe, probe_rect = eds.draw_label_pill(
                        0.0, 0.0, label, theme, font_size=8.5,
                        measurer=measurer, color=tokens.muted,
                    )
                    pill_x = gutter + (-(probe_rect.w / 2.0 + 6.0) if right_side else probe_rect.w / 2.0 + 6.0)
                    pill_y = (points[1].y + points[2].y) / 2.0
                pill_svg, _pill_rect = eds.draw_label_pill(
                    pill_x, pill_y, label, theme, font_size=8.5,
                    measurer=measurer, color=tokens.muted,
                )
                body.append(pill_svg)
            continue

        start, start_angle = edge_point(source_rect, Point(target_rect.cx, target_rect.cy))
        end, end_normal = edge_point(target_rect, Point(source_rect.cx, source_rect.cy))
        bidirectional = (target_id, source_id) in pair_counts
        forward_edge = (
            target_rect.cx >= source_rect.cx
            if direction == "LR"
            else target_rect.cy >= source_rect.cy
        )
        bend = 0.0
        if bidirectional:
            # Offset the two parallel connectors along the perpendicular axis so
            # neither the lines nor their trigger pills can collide.
            bend = 16.0 if forward_edge else -16.0
        if direction == "LR":
            mid_x = (start.x + end.x) / 2.0 + bend
            points = [start, Point(mid_x, start.y), Point(mid_x, end.y), end]
        else:
            mid_y = (start.y + end.y) / 2.0 + bend
            points = [start, Point(start.x, mid_y), Point(end.x, mid_y), end]
        body.append(
            eds.draw_rounded_ortho_path(points, radius=8.0, stroke=tokens.ink, width=1.15)
        )
        body.append(
            draw_arrowhead(end.x, end.y, end_normal + math.pi, tokens.ink, size=7.5)
        )
        if label:
            pill_svg, _pill_rect = eds.draw_label_pill(
                (points[1].x + points[2].x) / 2.0,
                (points[1].y + points[2].y) / 2.0,
                label,
                theme,
                font_size=8.5,
                measurer=measurer,
                color=tokens.muted,
            )
            body.append(pill_svg)

    # ------------------------------------------------------------------
    # Pseudo states + state cards (drawn above the edges)
    # ------------------------------------------------------------------
    if start_rect is not None:
        body.append(
            f'<circle cx="{fmt(start_rect.cx)}" cy="{fmt(start_rect.cy)}" r="8" '
            f'fill="{tokens.ink}"/>'
        )
    if end_rect is not None:
        body.append(
            f'<circle cx="{fmt(end_rect.cx)}" cy="{fmt(end_rect.cy)}" r="10" '
            f'fill="none" stroke="{tokens.ink}" stroke-width="1.6"/>'
        )
        body.append(
            f'<circle cx="{fmt(end_rect.cx)}" cy="{fmt(end_rect.cy)}" r="5" '
            f'fill="{tokens.ink}"/>'
        )
    for state_id, state in states.items():
        rect = node_rects.get(state_id)
        if rect is None:
            continue
        body.append(
            draw_rect(
                rect,
                fill=tokens.focal_fill if state.focal else tokens.surface,
                stroke=tokens.focal_stroke if state.focal else tokens.hairline,
                width=2.0 if state.focal else 1.0,
                radius=12.0,
            )
        )
        lines, desc_lines = sizes[state_id][2], sizes[state_id][3]
        block = len(lines) * 16.0 + (15.0 if desc_lines else 0.0)
        text_top = rect.y + (rect.h - block) / 2.0
        body.append(
            draw_text_lines(
                rect.cx,
                text_top,
                lines,
                size=STATE_LABEL_SIZE,
                line_height=16.0,
                family="sans",
                fill=tokens.ink,
                anchor="middle",
                weight="bold" if state.focal else None,
            )
        )
        if desc_lines:
            divider_y = text_top + len(lines) * 16.0 + 0.5
            body.append(
                f'<line x1="{fmt(rect.x + 14)}" y1="{fmt(divider_y)}" '
                f'x2="{fmt(rect.right - 14)}" y2="{fmt(divider_y)}" '
                f'stroke="{tokens.hairline}" stroke-width="0.6"/>'
            )
            body.append(
                draw_text_lines(
                    rect.cx,
                    divider_y + 2.0,
                    desc_lines,
                    size=9.0,
                    line_height=11.0,
                    family="mono",
                    fill=tokens.muted,
                    anchor="middle",
                )
            )
    body.append("</g>")

    svg = eds.svg_open(
        canvas_w,
        canvas_h,
        theme,
        key=key,
        title=title or parsed["title"],
        desc=f"State machine with {len(states)} states",
    )
    svg += header.svg + "".join(body) + eds.svg_close()
    return {
        "skill": "state_machine",
        "title": title or parsed["title"],
        "direction": direction,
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
    """Render a Family 4 fence, or ``None`` when it cannot be parsed."""
    theme_name = _theme_name(theme)
    skill_id = str(skill or "").strip().lower()
    try:
        if skill_id == "sequence":
            return _render_sequence(source, theme_name, title)
        if skill_id == "state_machine":
            return _render_state_machine(source, theme_name, title)
    except Exception:  # defensive: a family bug must never break an export
        return None
    return None
