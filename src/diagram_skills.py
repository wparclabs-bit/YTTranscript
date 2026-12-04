"""Canonical registry of the 18 editorial diagram skills.

Phase 1 implements Family 1 (flow → structure) as offline editorial vector SVG.
Families 2–6 are registered as stubs: the planner may still select them, the
summary emits standard Mermaid, and the renderer falls back to the bundled
Mermaid preview until a later phase implements their editorial layout.

Each entry carries the compact trigger line used by the visual planner and the
focused Mermaid rules injected only when the planner selects that skill.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

FAMILY_NAMES: dict[int, str] = {
    1: "Flow, structure & architecture",
    2: "Hierarchy & relationships",
    3: "Cyclic & layered models",
    4: "Behavioural",
    5: "Data model",
    6: "Quantitative",
}

#: Families whose editorial SVG renderer exists today.
IMPLEMENTED_FAMILIES = (1,)

MAX_FAMILY_1_NODES = 12
MAX_EDITORIAL_EDGE_LABEL = 14


@dataclass(frozen=True)
class DiagramSkill:
    """One selectable diagram style."""

    id: str
    name: str
    family: int
    implemented: bool
    triggers: str
    mermaid_kind: str
    prompt_rules: str

    @property
    def family_name(self) -> str:
        return FAMILY_NAMES.get(self.family, "Other")


_COMMON_RULES = (
    "Density: 4-9 nodes preferred, hard maximum 12. Concise labels (2-6 words), "
    "no sentences. 1-2 pivotal nodes may be marked focal. No raw HTML except "
    "<br/> for a manual line break. Never number the nodes yourself; keep every "
    "id short and stable."
)

_FOCAL_RULE = (
    'Mark 1-2 pivotal nodes with `classDef focal fill:#bf4520,stroke:#bf4520,'
    'color:#ffffff;` then `class <id> focal;`.'
)


def _f1(skill_id: str, name: str, triggers: str, header: str, rules: str) -> DiagramSkill:
    return DiagramSkill(
        id=skill_id,
        name=name,
        family=1,
        implemented=True,
        triggers=triggers,
        mermaid_kind=f"%% editorial: {skill_id}\n{header}",
        prompt_rules=f"{_COMMON_RULES} {_FOCAL_RULE} {rules}",
    )


def _stub(
    skill_id: str,
    name: str,
    family: int,
    triggers: str,
    mermaid_kind: str,
    rules: str,
) -> DiagramSkill:
    return DiagramSkill(
        id=skill_id,
        name=name,
        family=family,
        implemented=False,
        triggers=triggers,
        mermaid_kind=mermaid_kind,
        prompt_rules=f"{_COMMON_RULES} {rules}",
    )


DIAGRAM_SKILLS: tuple[DiagramSkill, ...] = (
    # ------------------------------------------------------------------
    # Family 1 — implemented in Phase 1
    # ------------------------------------------------------------------
    _f1(
        "flowchart",
        "Editorial Flowchart",
        "decisions, branches, loops, prerequisites and outcomes of a procedure",
        "flowchart TD",
        'Shapes: `A["step"]`, `B{"decision"}`, `C(["start or end"])`, '
        '`D[("stored data")]`, `E[["external system"]]`. Edges: `-->` for the '
        "main path, `-.->` for a loop or rare branch, `-->|YES|` / `-->|NO|` "
        "for ALL-CAPS labels of 14 characters or fewer. Capture real decisions; "
        "never flatten a branching process into one straight line.",
    ),
    _f1(
        "architecture",
        "System Architecture",
        "systems, services, components, infrastructure and how the parts connect",
        "flowchart TD",
        "Group related components with `subgraph id [Group name]` … `end`; the "
        "group title becomes an architectural zone. Connect groups and components "
        'with `-->`; use `E[["External service"]]` for anything outside the '
        "system boundary and `D[(\"Datastore\")]` for storage. Keep 2-4 zones.",
    ),
    _f1(
        "swimlane",
        "Swimlane Handoff",
        "several actors, teams or systems handing work between stages",
        "flowchart LR",
        'Wrap each actor\'s steps in `subgraph actor [Actor name]` … `end`; the '
        "group becomes one lane. Keep each lane to 2-4 nodes and draw handoffs "
        "with `-->` (and `-.->` for an async or exceptional handoff). Name lanes "
        "after the actor, not the action.",
    ),
    _f1(
        "dp_integration",
        "Data Pipeline",
        "sources → processing or integration → sinks, ETL and data flow",
        "flowchart LR",
        "Read left to right as source → processing → sink. Put source systems "
        "in one `subgraph sources [Sources]`, processing steps in "
        "`subgraph processing [Processing]` and destinations in "
        '`subgraph sinks [Sinks]`. Use `D[("table or store")]` for persisted '
        "data and `E[[\"third-party API\"]]` for external endpoints.",
    ),
    _f1(
        "process",
        "Stage Strip",
        "an ordered linear lifecycle with few or no branches",
        "flowchart LR",
        "A single left-to-right strip of 4-7 numbered stages connected with "
        '`-->`. Use `C(["Start"])` and `C(["Done"])` only when the transcript '
        "names them. Avoid decisions: if a real branch exists, use `flowchart` "
        "instead.",
    ),
    _f1(
        "procedure_chart",
        "Procedure Chart",
        "a step-by-step SOP with checks, gates or verification points",
        "flowchart TD",
        'Top-down numbered steps with `B{"check"}` gates and `-->|PASS|` / '
        '`-->|FAIL|` branches. Mark the verification or go/no-go node as focal. '
        "Keep the happy path vertical; put retry loops on a `-.->` back edge.",
    ),
    # ------------------------------------------------------------------
    # Family 2 — Phase 2
    # ------------------------------------------------------------------
    _stub(
        "tree",
        "Hierarchy Tree",
        2,
        "taxonomy, org chart, outline or parent/child breakdown",
        "flowchart TD",
        "Single root, at most 3 levels, `-->` children only (no cross links).",
    ),
    _stub(
        "concept_map",
        "Concept Map",
        2,
        "interrelated ideas and definitions rather than a sequence",
        "flowchart TD",
        "Label every edge with the relationship (`-->|INFORMS|`) and avoid a "
        "single linear chain.",
    ),
    _stub(
        "fishbone",
        "Fishbone / Cause & Effect",
        2,
        "root causes grouped by category behind one problem",
        "flowchart LR",
        "One effect node on the right; 3-5 category nodes branching left, each "
        "with 1-3 causes.",
    ),
    _stub(
        "treemap",
        "Proportional Treemap",
        2,
        "proportional composition of a total such as budget or time",
        "treemap-beta",
        "Nested `\"Category\"` blocks with numeric values; keep to 2 levels.",
    ),
    # ------------------------------------------------------------------
    # Family 3 — Phase 2
    # ------------------------------------------------------------------
    _stub(
        "layer_stack",
        "Layered Stack",
        3,
        "layers or levels of a stack, model or maturity ladder",
        "flowchart TD",
        "One node per layer, bottom-up order, `-->` between adjacent layers "
        "only.",
    ),
    _stub(
        "flywheel",
        "Flywheel Loop",
        3,
        "self-reinforcing loop of growth or compounding drivers",
        "flowchart LR",
        "A closed cycle of 3-5 drivers; the last node loops back with `-.->`.",
    ),
    # ------------------------------------------------------------------
    # Family 4 — Phase 3
    # ------------------------------------------------------------------
    _stub(
        "sequence",
        "Sequence Diagram",
        4,
        "actors exchanging messages or requests over time",
        "sequenceDiagram",
        "`participant` per actor, ordered messages, `alt` blocks only when the "
        "transcript describes a real alternative.",
    ),
    _stub(
        "state_machine",
        "State Machine",
        4,
        "states and transitions of a single entity",
        "stateDiagram-v2",
        "`[*] --> State` for entry, labelled transitions, at most 6 states.",
    ),
    # ------------------------------------------------------------------
    # Family 5 — Phase 3
    # ------------------------------------------------------------------
    _stub(
        "er_schema",
        "Entity Relationship",
        5,
        "entities, attributes and relationships in a data model",
        "erDiagram",
        "`ENTITY { type attribute }` blocks plus `ENTITY ||--o{ ENTITY : "
        "relationship`; keep to 4 entities.",
    ),
    # ------------------------------------------------------------------
    # Family 6 — Phase 3
    # ------------------------------------------------------------------
    _stub(
        "xy_chart",
        "XY Scatter",
        6,
        "correlation between two numeric variables",
        "xychart-beta",
        "`xychart-beta` with explicit axis labels; plot only numbers stated in "
        "the transcript.",
    ),
    _stub(
        "line_chart",
        "Trend Line",
        6,
        "a metric changing over time",
        "xychart-beta",
        "`xychart-beta line` with an x axis of periods and a y axis of the "
        "metric; never invent data points.",
    ),
    _stub(
        "quadrant",
        "Quadrant Matrix",
        6,
        "2x2 positioning, prioritisation or trade-off comparison",
        "quadrantChart",
        "`quadrantChart` with axis labels and 4-8 plotted items; name the four "
        "quadrants.",
    ),
)

SKILLS_BY_ID: dict[str, DiagramSkill] = {skill.id: skill for skill in DIAGRAM_SKILLS}
SKILL_IDS: tuple[str, ...] = tuple(skill.id for skill in DIAGRAM_SKILLS)
FAMILY_1_SKILL_IDS: tuple[str, ...] = tuple(
    skill.id for skill in DIAGRAM_SKILLS if skill.family == 1
)
IMPLEMENTED_SKILL_IDS: tuple[str, ...] = tuple(
    skill.id for skill in DIAGRAM_SKILLS if skill.implemented
)

DEFAULT_SKILL_ID = "flowchart"


def get_skill(skill_id: object) -> DiagramSkill | None:
    """Return the registry entry for ``skill_id`` (case/space tolerant)."""
    if isinstance(skill_id, DiagramSkill):
        return skill_id
    return SKILLS_BY_ID.get(normalise_skill_id(skill_id))


def normalise_skill_id(value: object) -> str:
    """Normalise a planner/provider value to a registry id, or ``""``."""
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "flow": "flowchart",
        "flow_chart": "flowchart",
        "system_architecture": "architecture",
        "data_pipeline": "dp_integration",
        "pipeline": "dp_integration",
        "data_integration": "dp_integration",
        "stage_strip": "process",
        "linear_process": "process",
        "sop": "procedure_chart",
        "procedure": "procedure_chart",
        "mindmap": "concept_map",
        "hierarchy": "tree",
        "cause_effect": "fishbone",
        "fishbone_diagram": "fishbone",
        "layers": "layer_stack",
        "stack": "layer_stack",
        "loop": "flywheel",
        "sequence_diagram": "sequence",
        "state": "state_machine",
        "states": "state_machine",
        "er": "er_schema",
        "erm": "er_schema",
        "scatter": "xy_chart",
        "line": "line_chart",
        "trend": "line_chart",
        "matrix": "quadrant",
    }
    text = aliases.get(text, text)
    return text if text in SKILLS_BY_ID else ""


def is_implemented(skill_id: object) -> bool:
    """True only for skills with an editorial SVG renderer."""
    skill = get_skill(skill_id)
    return bool(skill and skill.implemented)


def render_style_for(skill_id: object) -> str:
    """Return the ``flowchart_render`` style variant for a skill id."""
    skill = get_skill(skill_id)
    if skill is None or not skill.implemented:
        return "flowchart"
    return skill.id


def planner_trigger_table() -> str:
    """Compact ``id | name | trigger`` table for the visual-planner prompt."""
    lines = []
    for skill in DIAGRAM_SKILLS:
        suffix = "" if skill.implemented else " (preview)"
        lines.append(f"- {skill.id} | {skill.name}{suffix} | {skill.triggers}")
    return "\n".join(lines)


def _unique_skills(skill_ids: Iterable[object]) -> list[DiagramSkill]:
    seen: list[DiagramSkill] = []
    for raw in skill_ids:
        skill = get_skill(raw)
        if skill is not None and skill not in seen:
            seen.append(skill)
    return seen


def prompt_rules_for(skill_ids: Sequence[object] | Iterable[object]) -> str:
    """Return the injected rules block for exactly the selected skills."""
    skills = _unique_skills(skill_ids)
    if not skills:
        return ""
    blocks = []
    for skill in skills:
        blocks.append(
            f"### SKILL: {skill.id} ({skill.name})\n"
            f"Start the fence with:\n```\n{skill.mermaid_kind}\n```\n"
            f"{skill.prompt_rules}"
        )
    return "\n\n".join(blocks)


def describe_plan(plan: Sequence[dict]) -> str:
    """Human-readable one-line-per-diagram plan used inside the prompt."""
    lines: list[str] = []
    for index, item in enumerate(plan, start=1):
        section = str(item.get("section") or "Overview").strip() or "Overview"
        skill = normalise_skill_id(item.get("skill")) or DEFAULT_SKILL_ID
        title = str(item.get("title") or "").strip()
        suffix = f' titled "{title}"' if title else ""
        lines.append(f"{index}. section: {section} | skill: {skill}{suffix}")
    return "\n".join(lines)
