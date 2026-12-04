"""Render-time dispatcher: Mermaid source → editorial vector SVG.

The summary ``.md`` stays 100% portable standard Mermaid. This seam decides, at
render time only, whether a fence can be drawn by the offline editorial engine
(Family 1) or must fall back to the bundled Mermaid preview.

Both ``src/ui_bridge.py`` (Document Studio) and ``src/pdf_exporter.py`` (PDF)
call :func:`render_mermaid_editorial_svg`, so the Studio and the PDF can never
disagree about which fences are editorial.

No JavaScript, no network, no Node/Deno: parsing is pure Python and rendering is
``flowchart_render``.
"""

from __future__ import annotations

import re
from typing import Any

import diagram_skills
import flowchart_render
from mermaid_to_flowchart import parse_mermaid_flowchart, strip_mermaid_decorations

#: Mermaid header keyword → registry skill id (``None`` means "known but not a
#: diagram skill", so the caller falls back cleanly).
_HEADER_SKILLS: tuple[tuple[str, str | None], ...] = (
    ("sequencediagram", "sequence"),
    ("statediagram", "state_machine"),
    ("erdiagram", "er_schema"),
    ("quadrantchart", "quadrant"),
    ("xychart", "xy_chart"),
    ("mindmap", "concept_map"),
    ("treemap", "treemap"),
    ("ishikawa", "fishbone"),
    ("flowchart", "flowchart"),
    ("graph", "flowchart"),
    ("classdiagram", None),
    ("gantt", None),
    ("journey", None),
    ("pie", None),
    ("gitgraph", None),
    ("requirementdiagram", None),
    ("c4context", None),
    ("block-beta", None),
    ("packet-beta", None),
    ("architecture-beta", None),
)

_XYCHART_LINE_RE = re.compile(r"(?mi)^\s*line\s*\[")
_XYCHART_BAR_RE = re.compile(r"(?mi)^\s*bar\s*\[")


def _header_token(source: str) -> str:
    body, _directive, _title = strip_mermaid_decorations(source)
    for line in body.splitlines():
        text = line.strip().rstrip(";").strip()
        if not text:
            continue
        return text.split()[0].strip().lower()
    return ""


def detect_editorial_skill(source: str, *, infer: bool = True) -> str | None:
    """Return the editorial skill for a fence, or ``None`` when unsupported.

    The explicit ``%% editorial: <skill_id>`` directive always wins. When it is
    absent (legacy summaries), ``infer=True`` maps the Mermaid header keyword to
    a registry skill. ``infer=False`` keeps export paths strictly opt-in so
    historical Mermaid documents render exactly as before.
    """
    _body, directive, _title = strip_mermaid_decorations(source)
    if directive:
        skill_id = diagram_skills.normalise_skill_id(directive)
        if skill_id:
            return skill_id
    if not infer:
        return None
    token = _header_token(source)
    if not token:
        return None
    for prefix, skill_id in _HEADER_SKILLS:
        if not token.startswith(prefix):
            continue
        if prefix == "xychart":
            # Unlabelled xychart: line-only data is a trend, otherwise bars.
            body, _directive, _title = strip_mermaid_decorations(source)
            if _XYCHART_LINE_RE.search(body) and not _XYCHART_BAR_RE.search(body):
                return "line_chart"
            return "xy_chart"
        return skill_id
    return None


def parse_mermaid_for_skill(
    source: str,
    title: str | None = None,
    skill: str | None = None,
) -> dict[str, Any] | None:
    """Parse a Mermaid fence into a Flowchart-Spec dictionary, or ``None``."""
    resolved = diagram_skills.normalise_skill_id(skill) or detect_editorial_skill(source)
    if resolved not in diagram_skills.FAMILY_1_SKILL_IDS:
        return None
    return parse_mermaid_flowchart(source, title=title, skill=resolved)


def _render_family(
    family: int, skill_id: str, source: str, theme: str, title: str | None
) -> dict[str, Any] | None:
    """Dispatch a non-Family-1 skill to its renderer (lazy imports)."""
    try:
        if family == 2:
            import diagram_family_hierarchy as module
        elif family == 3:
            import diagram_family_structural as module
        elif family == 4:
            import diagram_family_interaction as module
        elif family == 5:
            import diagram_family_schema as module
        elif family == 6:
            import diagram_family_quant as module
        else:
            return None
        payload = module.render(source, theme=theme, title=title, skill=skill_id)
        if payload and not str(payload.get("svg", "")).startswith("<svg"):
            return None
        return payload
    except Exception:  # defensive: a family bug must never break an export
        return None


def can_render_editorial(source: str, *, infer: bool = True) -> bool:
    """True only when this fence can actually be drawn by an implemented skill."""
    skill_id = detect_editorial_skill(source, infer=infer)
    if not skill_id:
        return False
    if skill_id in diagram_skills.FAMILY_1_SKILL_IDS:
        return True
    return bool(diagram_skills.is_implemented(skill_id))


def render_mermaid_editorial_svg(
    source: str,
    theme: str = "light",
    title: str | None = None,
) -> dict[str, Any] | None:
    """Render one Mermaid fence as an editorial vector SVG.

    Returns ``{"skill", "title", "direction", "svg", "width", "height"}`` for a
    supported diagram (Families 1-3), or ``None`` so the caller can fall back.

    A pure parse/render failure is swallowed: a hostile or malformed fence must
    never break an export or a Studio preview.
    """
    try:
        skill_id = detect_editorial_skill(source)
        if skill_id is None:
            return None
        skill = diagram_skills.get_skill(skill_id)
        if skill is None or not skill.implemented:
            return None

        theme_name = "dark" if str(theme or "").strip().lower() == "dark" else "light"

        if skill.family != 1:
            return _render_family(skill.family, skill_id, source, theme_name, title)

        diagram = parse_mermaid_flowchart(source, title=title, skill=skill_id)
        if diagram is None:
            return None

        style = diagram_skills.render_style_for(skill_id)
        layout = flowchart_render.layout_diagram(diagram, theme_name, style=style)
        svg = flowchart_render.render_layout_svg(layout, theme_name)
        if not svg.startswith("<svg"):
            return None
        return {
            "skill": skill_id,
            "title": str(diagram.get("title") or title or ""),
            "direction": layout.direction,
            "svg": svg,
            "width": float(layout.width),
            "height": float(layout.height),
        }
    except Exception:  # defensive: rendering must never break the caller
        return None


def supported_skills() -> list[dict[str, Any]]:
    """Registry summary for diagnostics and future UI pickers."""
    return [
        {
            "id": skill.id,
            "name": skill.name,
            "family": skill.family,
            "implemented": skill.implemented,
        }
        for skill in diagram_skills.DIAGRAM_SKILLS
    ]
