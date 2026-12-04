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
    ("statediagram-v2", None),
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
        if token.startswith(prefix):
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


def render_mermaid_editorial_svg(
    source: str,
    theme: str = "light",
    title: str | None = None,
) -> dict[str, Any] | None:
    """Render one Mermaid fence as an editorial vector SVG.

    Returns ``{"skill", "title", "direction", "svg", "width", "height"}`` for a
    supported Family 1 diagram, or ``None`` so the caller can fall back.

    A pure parse/render failure is swallowed: a hostile or malformed fence must
    never break an export or a Studio preview.
    """
    try:
        skill_id = detect_editorial_skill(source)
        if skill_id is None or skill_id not in diagram_skills.FAMILY_1_SKILL_IDS:
            return None
        skill = diagram_skills.get_skill(skill_id)
        if skill is None or not skill.implemented:
            return None

        diagram = parse_mermaid_flowchart(source, title=title, skill=skill_id)
        if diagram is None:
            return None

        style = diagram_skills.render_style_for(skill_id)
        theme_name = "dark" if str(theme or "").strip().lower() == "dark" else "light"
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
