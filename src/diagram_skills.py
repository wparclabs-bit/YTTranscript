"""Canonical registry of the 18 editorial diagram skills.

Phase 1 implemented Family 1 (flow → structure), Phase 2 added Families 2–3,
and Phase 3 completes Families 4–6. All 18 skills now render as offline
editorial vector SVG; the `.md` keeps standard Mermaid.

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


def _multi(
    skill_id: str,
    name: str,
    family: int,
    triggers: str,
    mermaid_kind: str,
    rules: str,
) -> DiagramSkill:
    """A non-Family-1 skill with its own editorial renderer (Phase 2+)."""
    return DiagramSkill(
        id=skill_id,
        name=name,
        family=family,
        implemented=True,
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
    # Family 2 — implemented in Phase 2
    # ------------------------------------------------------------------
    _multi(
        "tree",
        "Hierarchy Tree",
        2,
        "taxonomy, org chart, outline or parent/child breakdown",
        "%% editorial: tree\nflowchart TD\n  A[\"Root\"] --> B[\"Branch One\"]\n"
        "  A --> C[\"Branch Two\"]\n  B --> D[\"Leaf\"]",
        "One root, at most 4 levels and 12 nodes. `-->` for parent-to-child only "
        "(no cross links), short noun labels, `<br/>` for a sublabel. If the "
        "content is a cycle rather than a hierarchy, use `flywheel` instead.",
    ),
    _multi(
        "concept_map",
        "Concept Map",
        2,
        "interrelated ideas and definitions rather than a sequence",
        "%% editorial: concept_map\nmindmap\n  root((Core Idea))\n    Branch One\n"
        "      Leaf A\n      Leaf B\n    Branch Two\n      Leaf C",
        "Use native `mindmap` indentation (2 spaces per level): a `root((...))` "
        "line, then 3-6 branches, then 1-3 leaves under each branch. No arrows "
        "and no edge labels; the hierarchy carries the meaning.",
    ),
    _multi(
        "fishbone",
        "Fishbone / Cause & Effect",
        2,
        "root causes grouped by category behind one problem",
        "%% editorial: fishbone\nflowchart LR\n  E[\"Effect\"]\n"
        "  subgraph people [People]\n    P1[\"Cause\"] --> E\n  end\n"
        "  subgraph process [Process]\n    P2[\"Cause\"] --> E\n  end",
        "One `E[\"Effect\"]` node outside the subgraphs; 3-6 `subgraph` cause "
        "categories, each with 1-3 short causes that point to E. Categories "
        "alternate above and below the spine automatically.",
    ),
    _multi(
        "treemap",
        "Proportional Treemap",
        2,
        "proportional composition of a total such as budget or time",
        "%% editorial: treemap\ntreemap-beta\n  \"Revenue\"\n    \"Product\": 55\n"
        "    \"Services\": 30\n    \"Other\": 15",
        "Quoted labels with positive numeric values, at most 12 leaves. Use one "
        "`\"Section\"` line per category for a 2-level map, or list leaves "
        "directly for a flat map. Mark at most one leaf `:::focal`.",
    ),
    # ------------------------------------------------------------------
    # Family 3 — implemented in Phase 2
    # ------------------------------------------------------------------
    _multi(
        "layer_stack",
        "Layered Stack",
        3,
        "layers or levels of a stack, model or maturity ladder",
        "%% editorial: layer_stack\nflowchart TB\n"
        "  subgraph presentation [Presentation]\n    U[\"Web UI\"]\n    M[\"Mobile\"]\n  end\n"
        "  subgraph services [Services]\n    S[\"API\"]\n  end",
        "3-6 `subgraph` tiers in top-to-bottom order, each holding 1-3 short "
        "module cards; or a plain 3-7 node vertical chain. `-->` between tiers "
        "only, with an optional `|LABEL|` on the handoff.",
    ),
    _multi(
        "flywheel",
        "Flywheel Loop",
        3,
        "self-reinforcing loop of growth or compounding drivers",
        "%% editorial: flywheel\nflowchart LR\n  A[\"Acquire\"] --> B[\"Activate\"]\n"
        "  B --> C[\"Retain\"]\n  C --> D[\"Refer\"]\n  D --> A",
        "A closed cycle of 3-7 stages that returns to the first node, short "
        "verb labels, no decisions. An optional extra node outside the cycle "
        "becomes the core label in the middle. Mark one stage focal if the "
        "transcript names the inflection point.",
    ),
    # ------------------------------------------------------------------
    # Family 4 — implemented in Phase 3
    # ------------------------------------------------------------------
    _multi(
        "sequence",
        "Sequence Diagram",
        4,
        "actors exchanging messages or requests over time",
        "%% editorial: sequence\nsequenceDiagram\n  actor U as User\n"
        "  participant A as API\n  U->>A: Request\n  A-->>U: Response",
        "3-6 participants (```participant ID as Label``` or ```actor``` for a "
        "person), 5-12 messages with ```->>``` for calls and ```-->>``` for "
        "replies, short labels after `:`. `Note over A: text` for context and at "
        "most one `loop`/`alt` block. No `participant` re-declarations.",
    ),
    _multi(
        "state_machine",
        "State Machine",
        4,
        "states and transitions of a single entity",
        "%% editorial: state_machine\nstateDiagram-v2\n  [*] --> Idle\n"
        "  Idle --> Running : start\n  Running --> Done\n  Done --> [*]",
        "4-9 states, exactly one `[*] --> First` entry and at least one "
        "`Last --> [*]` exit. Label transitions with a short trigger after `:`. "
        "`state \"Human Label\" as Id` for readable names; at most one self-loop "
        "and one bidirectional pair.",
    ),
    # ------------------------------------------------------------------
    # Family 5 — implemented in Phase 3
    # ------------------------------------------------------------------
    _multi(
        "er_schema",
        "Entity Relationship",
        5,
        "entities, attributes and relationships in a data model",
        "%% editorial: er_schema\nerDiagram\n  CUSTOMER ||--o{ ORDER : places\n"
        "  CUSTOMER {\n    uuid id PK\n    string name\n  }\n"
        "  ORDER {\n    uuid id PK\n    uuid customer_id FK\n  }",
        "3-6 entities, 2-5 attributes each. Attribute line = `type name PK|FK|UK`. "
        "Relationship line = `ENTITY_A <card>--<card> ENTITY_B : verb` using "
        "`||`, `|o`, `}|`, `}o`; `--` for identifying, `..` for optional. Keep "
        "names UPPER_SNAKE_CASE and verbs lowercase.",
    ),
    # ------------------------------------------------------------------
    # Family 6 — implemented in Phase 3
    # ------------------------------------------------------------------
    _multi(
        "xy_chart",
        "Bar Chart",
        6,
        "comparing a metric across categories, with an optional trend overlay",
        "%% editorial: xy_chart\nxychart-beta\n  title \"Revenue by quarter\"\n"
        "  x-axis [Q1, Q2, Q3, Q4]\n  y-axis \"USD\" 0 --> 100\n"
        "  bar [22, 41, 58, 74]\n  line [20, 38, 55, 70]\n"
        "  %% series: Actual, Plan",
        "`x-axis [...]` with 3-10 short categories, `y-axis \"Unit\" min --> max`, "
        "then one `bar [...]` and optionally one `line [...]` of the same length. "
        "Numbers only, taken from the transcript. The peak bar is accented "
        "automatically; never add a second accent.",
    ),
    _multi(
        "line_chart",
        "Trend Line",
        6,
        "a metric changing over time, or comparing 2-3 series",
        "%% editorial: line_chart\nxychart-beta\n  title \"Monthly active users\"\n"
        "  x-axis [Jan, Feb, Mar, Apr]\n  y-axis \"MAU\" 0 --> 5000\n"
        "  line [1200, 2100, 3400, 4200]\n  %% series: MAU",
        "`x-axis [...]` with 4-12 periods, `y-axis \"Unit\" min --> max`, then "
        "1-3 `line [...]` series of equal length. Add one `%% series: A, B` "
        "comment to name them (falls back to Series 1/2). Never invent points.",
    ),
    _multi(
        "quadrant",
        "Quadrant Matrix",
        6,
        "2x2 positioning, prioritisation or trade-off comparison",
        "%% editorial: quadrant\nquadrantChart\n  title \"Effort vs impact\"\n"
        "  x-axis Low Effort --> High Effort\n  y-axis Low Impact --> High Impact\n"
        "  quadrant-1 Do first\n  quadrant-2 Plan\n  quadrant-3 Drop\n"
        "  quadrant-4 Quick wins\n  \"Caching\": [0.25, 0.82]\n"
        "  \"Rewrite\": [0.85, 0.35]",
        "Axis low/high labels, all four `quadrant-1..4` names, then 4-10 items "
        "as `\"Name\": [x, y]` in 0..1 (0..100 is normalised). Mark at most one "
        "item `:::focal`; the top-right leader is accented automatically.",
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
        "erd": "er_schema",
        "entity_relationship": "er_schema",
        "scatter": "xy_chart",
        "bar": "xy_chart",
        "bar_chart": "xy_chart",
        "xychart": "xy_chart",
        "line": "line_chart",
        "trend": "line_chart",
        "trend_line": "line_chart",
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
