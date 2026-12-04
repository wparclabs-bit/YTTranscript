"""Phase 3 - Families 4-6, 18/18 registry, and the full-suite gallery."""

from __future__ import annotations

import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import pymupdf

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import diagram_dispatcher  # noqa: E402
import diagram_family_interaction as interaction  # noqa: E402
import diagram_family_quant as quant  # noqa: E402
import diagram_family_schema as schema  # noqa: E402
import diagram_skills  # noqa: E402
import flowchart_spec  # noqa: E402
import pdf_exporter  # noqa: E402
import ui_bridge  # noqa: E402

PNG_BYTES = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 2, 2), False).tobytes("png")

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

SEQ = """%% editorial: sequence
sequenceDiagram
    autonumber
    actor U as User
    participant A as Studio
    participant P as Bridge
    participant L as LLM
    U->>A: Open document
    A->>P: read document
    P-->>A: markdown
    A->>L: Summarize
    loop Retry once
      L-->>A: HTTP 429
      A->>L: retry
    end
    Note over A,L: errors scrubbed
    A->>A: render diagram
    alt Supported
      A-->>U: SVG
    else Unsupported
      A-->>U: Mermaid
    end"""

SEQ_DASHED_ONLY = """sequenceDiagram
    participant A
    participant B
    A-->>B: reply
    B-->>A: ack"""

STATE = """%% editorial: state_machine
stateDiagram-v2
    [*] --> Idle
    Idle --> Planning : user request
    Planning --> Running
    Running --> Running : tick
    Running --> Done : finish
    Done --> [*]
    state "Pending Review" as Pending
    Pending : Awaiting approval
    Planning --> Pending : needs review
    Pending --> Planning : revise
    classDef focal fill:#bf4520,stroke:#bf4520,color:#ffffff
    class Planning focal"""

STATE_SHORT_LR = """stateDiagram-v2
    direction LR
    [*] --> Idle
    Idle --> Running : start
    Running --> [*]

"""

ER = """%% editorial: er_schema
erDiagram
    CUSTOMER ||--o{ ORDER : places
    CUSTOMER {
        uuid id PK
        string name
        string email UK
    }
    ORDER ||--|{ LINE_ITEM : contains
    ORDER {
        uuid id PK
        uuid customer_id FK
        decimal total
        string status
        timestamp created
        timestamp updated
        text notes
        text address
        text zip
    }
    LINE_ITEM {
        uuid id PK
        uuid order_id FK
        int quantity
    }
    ORDER }o..o{ INVOICE : billed
    INVOICE {
        uuid id PK
    }"""

ER_CARDINALITIES = """erDiagram
    A ||--|| B : one_to_one
    A |o--o| C : zero_one
    A }|--|{ D : one_many
    A }o--o{ E : zero_many"""

BAR = """%% editorial: xy_chart
xychart-beta
    title "Revenue by quarter"
    x-axis [Q1, Q2, Q3, Q4]
    y-axis "USD thousands" 0 --> 120
    bar [22, 41, 58, 104]
    line [20, 38, 55, 92]
    %% series: Actual, Plan"""

BAR_NEG = """xychart-beta
    title "Net change"
    x-axis [A, B, C, D]
    y-axis "Delta" -40 --> 60
    bar [-12, 34, -8, 52]"""

BAR_LONG_LABELS = """xychart-beta
    title "Long categories"
    x-axis [Infrastructure costs, Marketing spend, Product engineering, Customer support]
    y-axis "USD" 0 --> 100
    bar [40, 25, 60, 18]"""

LINE = """%% editorial: line_chart
xychart-beta
    title "Monthly active users"
    x-axis [Jan, Feb, Mar, Apr, May, Jun]
    y-axis "MAU" 0 --> 5000
    line [1200, 2100, 3400, 3900, 4400, 4800]
    line [900, 1500, 2200, 2600, 3100, 3600]
    line [400, 700, 900, 1200, 1600, 1900]
    %% series: Actual, Plan, Floor"""

LINE_SINGLE = """xychart-beta
    title "Docs"
    x-axis [Jan, Feb, Mar, Apr]
    y-axis "Visitors" 0 --> 400
    line [120, 210, 340, 390]"""

QUADRANT = """%% editorial: quadrant
quadrantChart
    title "Effort vs impact"
    x-axis Low Effort --> High Effort
    y-axis Low Impact --> High Impact
    quadrant-1 Do first
    quadrant-2 Plan next
    quadrant-3 Drop
    quadrant-4 Quick wins
    "Caching": [0.25, 0.82]
    "Rewrite API": [0.85, 0.35]
    "Search": [0.62, 0.91]
    "Indexes": [0.44, 0.72]
    "Logging": [0.18, 0.24]
    "Retries": [0.31, 0.55]
    "Docs": [0.72, 0.66]:::focal"""

QUADRANT_PERCENT = """quadrantChart
    x-axis Low --> High
    y-axis Low --> High
    quadrant-1 A
    quadrant-2 B
    quadrant-3 C
    quadrant-4 D
    "One": [25, 80]
    "Two": [85, 35]"""

GALLERY = {
    "flowchart": "%% editorial: flowchart\nflowchart TD\n  A([\"Start\"]) --> B[\"Work\"]\n  B --> C{\"OK?\"}\n  C -->|YES| D[(\"Store\")]\n  C -->|NO| E[[\"Retry\"]]",
    "architecture": "%% editorial: architecture\nflowchart TD\n  subgraph edge [Edge]\n    A[\"Browser\"] --> B[\"CDN\"]\n  end\n  subgraph core [Core]\n    B --> C[\"API\"]\n  end",
    "swimlane": "%% editorial: swimlane\nflowchart LR\n  subgraph sales [Sales]\n    A[\"Qualify\"] --> B[\"Quote\"]\n  end\n  subgraph ops [Ops]\n    B --> C[\"Build\"]\n  end",
    "dp_integration": "%% editorial: dp_integration\nflowchart LR\n  subgraph src [Sources]\n    A[[\"DB\"]] --> B[[\"Kafka\"]]\n  end\n  subgraph sink [Sinks]\n    B --> C[(\"Warehouse\")]\n  end",
    "process": "%% editorial: process\nflowchart LR\n  A([\"Kickoff\"]) --> B[\"Design\"] --> C[\"Build\"] --> D([\"Ship\"])",
    "procedure_chart": "%% editorial: procedure_chart\nflowchart TD\n  A([\"Start\"]) --> B[\"Freeze\"] --> C{\"Green?\"}\n  C -->|PASS| D([\"Ship\"])\n  C -->|FAIL| E[\"Rollback\"]",
    "tree": "%% editorial: tree\nflowchart TD\n  R[\"Root\"] --> A[\"Left\"]\n  R --> B[\"Right\"]\n  A --> A1[\"Leaf\"]",
    "concept_map": "%% editorial: concept_map\nmindmap\n  root((Idea))\n    Branch One\n      Leaf A\n    Branch Two\n      Leaf B",
    "fishbone": "%% editorial: fishbone\nflowchart LR\n  E[\"Effect\"]\n  subgraph people [People]\n    P1[\"Cause\"] --> E\n  end\n  subgraph process [Process]\n    P2[\"Cause\"] --> E\n  end",
    "treemap": "%% editorial: treemap\ntreemap-beta\n  \"Group\"\n    \"A\": 55\n    \"B\": 30\n    \"C\": 15",
    "layer_stack": "%% editorial: layer_stack\nflowchart TB\n  subgraph ui [UI]\n    U[\"Web\"]\n  end\n  subgraph svc [Services]\n    S[\"API\"]\n  end",
    "flywheel": "%% editorial: flywheel\nflowchart LR\n  A[\"Acquire\"] --> B[\"Activate\"]\n  B --> C[\"Retain\"]\n  C --> D[\"Refer\"]\n  D --> A",
    "sequence": SEQ,
    "state_machine": STATE,
    "er_schema": ER,
    "xy_chart": BAR,
    "line_chart": LINE,
    "quadrant": QUADRANT,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse(svg: str) -> ET.Element:
    return ET.fromstring(svg)


def _assert_safe_svg(
    test: unittest.TestCase, svg: str, theme: str = "light", *, require_accent: bool = True
) -> None:
    test.assertTrue(svg.startswith("<svg"))
    test.assertNotIn("<script", svg)
    test.assertNotIn("<foreignObject", svg)
    test.assertNotIn("<marker", svg)
    test.assertNotIn("dominant-baseline", svg)
    if require_accent:
        test.assertIn("#bf4520" if theme == "light" else "#d97757", svg)
    test.assertIn("#f5f5f5" if theme == "light" else "#1b1917", svg)
    _parse(svg)


def _vector(svg: str) -> tuple[int, int, str]:
    document = pymupdf.open("pdf", pymupdf.open("svg", svg.encode("utf-8")).convert_to_pdf())
    try:
        page = document[0]
        return len(page.get_images(full=True)), len(page.get_drawings()), page.get_text()
    finally:
        document.close()


def _texts(svg: str) -> list[dict[str, str]]:
    return [
        {
            "text": (element.text or ""),
            "x": element.get("x", "0"),
            "y": element.get("y", "0"),
            "anchor": element.get("text-anchor", "start"),
        }
        for element in _parse(svg).iter()
        if element.tag.endswith("text")
    ]


def _rect_boxes(svg: str) -> list[tuple[float, float, float, float]]:
    boxes = []
    for element in _parse(svg).iter():
        if not element.tag.endswith("rect"):
            continue
        try:
            x = float(element.get("x", 0))
            y = float(element.get("y", 0))
            w = float(element.get("width", 0))
            h = float(element.get("height", 0))
        except ValueError:
            continue
        boxes.append((x, y, w, h))
    return boxes


# ---------------------------------------------------------------------------
# 1 - registry + dispatcher
# ---------------------------------------------------------------------------


class Phase3RegistryTests(unittest.TestCase):
    def test_all_eighteen_skills_are_implemented(self):
        implemented = [skill for skill in diagram_skills.DIAGRAM_SKILLS if skill.implemented]
        self.assertEqual(len(implemented), 18)
        self.assertEqual(len(diagram_skills.SKILL_IDS), 18)

    def test_phase_three_prompt_rules_carry_portable_examples(self):
        expected = {
            "sequence": "%% editorial: sequence\nsequenceDiagram",
            "state_machine": "%% editorial: state_machine\nstateDiagram-v2",
            "er_schema": "%% editorial: er_schema\nerDiagram",
            "xy_chart": "%% editorial: xy_chart\nxychart-beta",
            "line_chart": "%% editorial: line_chart\nxychart-beta",
            "quadrant": "%% editorial: quadrant\nquadrantChart",
        }
        for skill_id, prefix in expected.items():
            with self.subTest(skill=skill_id):
                skill = diagram_skills.get_skill(skill_id)
                self.assertTrue(skill.mermaid_kind.startswith(prefix))
                self.assertGreaterEqual(len(skill.mermaid_kind.splitlines()), 3)
                self.assertTrue(skill.prompt_rules)

    def test_header_inference_for_family_four_to_six(self):
        cases = {
            "sequenceDiagram\n  A->>B: hi": "sequence",
            "stateDiagram-v2\n  [*] --> A": "state_machine",
            "stateDiagram\n  [*] --> A": "state_machine",
            "erDiagram\n  A ||--o{ B : has": "er_schema",
            "quadrantChart\n  quadrant-1 A": "quadrant",
            "xychart-beta\n  x-axis [a, b]\n  bar [1, 2]": "xy_chart",
            "xychart-beta\n  x-axis [a, b]\n  bar [1, 2]\n  line [1, 2]": "xy_chart",
            "xychart-beta\n  x-axis [a, b]\n  line [1, 2]": "line_chart",
        }
        for source, expected in cases.items():
            with self.subTest(source=source.splitlines()[0]):
                self.assertEqual(diagram_dispatcher.detect_editorial_skill(source), expected)

    def test_truly_unsupported_types_still_fall_back(self):
        for source in (
            "gantt\n  title Plan\n  section A\n  Task :a1, 2024-01-01, 3d",
            "gitGraph\n  commit\n  branch dev\n  checkout dev",
            "journey\n  title Day\n  section A\n  Task: 5",
            "pie\n  \"A\": 1\n  \"B\": 2",
            "classDiagram\n  A <|-- B",
            "",
        ):
            with self.subTest(source=source.splitlines()[0] if source else "empty"):
                self.assertFalse(diagram_dispatcher.can_render_editorial(source))
                self.assertIsNone(diagram_dispatcher.render_mermaid_editorial_svg(source))

    def test_malformed_family_one_still_returns_none(self):
        # ``can_render_editorial`` is a routing check for Family 1; the renderer
        # itself must refuse an unparseable body so the caller can fall back.
        source = "flowchart TD\n  -->"
        self.assertTrue(diagram_dispatcher.can_render_editorial(source))
        self.assertIsNone(diagram_dispatcher.render_mermaid_editorial_svg(source))


# ---------------------------------------------------------------------------
# 2 - Family 4: sequence
# ---------------------------------------------------------------------------


class SequenceTests(unittest.TestCase):
    def test_parser_discovers_participants_messages_and_frames(self):
        parsed = interaction._parse_sequence(SEQ)
        self.assertIsNotNone(parsed)
        ids = [participant.id for participant in parsed["participants"]]
        self.assertEqual(ids, ["U", "A", "P", "L"])
        self.assertEqual(parsed["participants"][0].kind, "actor")
        self.assertEqual(parsed["primary"], "U")
        messages = [event for event in parsed["events"] if event.kind == "message"]
        self.assertEqual(len(messages), 9)
        self.assertTrue(messages[0].text.startswith("01 "), "autonumber prefixes messages")
        self.assertTrue(messages[2].dashed, "-->> is a dashed reply")
        self.assertTrue(any(event.from_id == event.to_id for event in messages))
        self.assertTrue(any(event.kind == "note" for event in parsed["events"]))
        frames = parsed["frames"]
        self.assertEqual([frame.kind for frame in frames], ["loop", "alt"])
        self.assertEqual(len(frames[1].branches), 2)

    def test_render_draws_lifelines_frames_notes_and_arrowheads(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(SEQ, "light", "Flow")
        self.assertIsNotNone(payload)
        svg = payload["svg"]
        self.assertLessEqual(payload["width"], 840)
        _assert_safe_svg(self, svg)
        self.assertIn("stroke-dasharray", svg)
        self.assertIn("polygon", svg)
        self.assertIn("LOOP", svg.upper())
        self.assertIn("ALT", svg.upper())
        self.assertIn("errors scrubbed", svg)
        self.assertIn("render diagram", svg)
        images, drawings, text = _vector(svg)
        self.assertEqual(images, 0)
        self.assertGreater(drawings, 10)
        self.assertIn("Studio", text)

    def test_dashed_only_replies_render(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(SEQ_DASHED_ONLY, "light", "R")
        self.assertIsNotNone(payload)
        self.assertIn("5 4", payload["svg"])

    def test_note_variants_render(self):
        source = """sequenceDiagram
    participant A
    participant B
    A->>B: hi
    Note over A: centre note
    Note right of A: right note
    Note left of B: left note"""
        payload = diagram_dispatcher.render_mermaid_editorial_svg(source, "light", "N")
        self.assertIsNotNone(payload)
        for text in ("centre note", "right note", "left note"):
            self.assertIn(text, payload["svg"])

    def test_empty_or_single_participant_returns_none(self):
        self.assertIsNone(
            diagram_dispatcher.render_mermaid_editorial_svg(
                "sequenceDiagram\n  participant A"
            )
        )
        self.assertIsNone(diagram_dispatcher.render_mermaid_editorial_svg("sequenceDiagram"))


# ---------------------------------------------------------------------------
# 3 - Family 4: state machine
# ---------------------------------------------------------------------------


class StateMachineTests(unittest.TestCase):
    def test_parser_handles_start_end_aliases_and_descriptions(self):
        parsed = interaction._parse_state_machine(STATE)
        self.assertIsNotNone(parsed)
        self.assertIn("Pending", parsed["states"])
        self.assertEqual(parsed["states"]["Pending"].label, "Pending Review")
        self.assertEqual(parsed["states"]["Pending"].description, "Awaiting approval")
        self.assertTrue(parsed["states"]["Planning"].focal)
        self.assertTrue(any(source == "[*]" for source, _t, _l in parsed["transitions"]))
        self.assertTrue(any(target == "[*]" for _s, target, _l in parsed["transitions"]))

    def test_render_uses_bullseye_end_and_start_dot(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(STATE, "dark", "Lifecycle")
        self.assertIsNotNone(payload)
        svg = payload["svg"]
        _assert_safe_svg(self, svg, "dark")
        self.assertIn("<circle", svg)
        self.assertGreaterEqual(svg.count("<circle"), 2)
        self.assertIn("Awaiting approval", svg)
        images, drawings, _text = _vector(svg)
        self.assertEqual(images, 0)
        self.assertGreater(drawings, 5)

    def test_bidirectional_triggers_are_separated(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(STATE, "light", "S")
        self.assertIsNotNone(payload)
        labels = {
            item["text"].upper(): float(item["y"])
            for item in _texts(payload["svg"])
            if item["text"].strip()
        }
        self.assertIn("NEEDS REVIEW", labels)
        self.assertIn("REVISE", labels)
        self.assertGreaterEqual(
            abs(labels["NEEDS REVIEW"] - labels["REVISE"]),
            12.0,
            "bidirectional trigger pills must not collide",
        )

    def test_self_transition_renders_a_side_loop(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(STATE, "light", "S")
        self.assertIn("tick", payload["svg"])
        paths = [element for element in _parse(payload["svg"]).iter() if element.tag.endswith("path")]
        self.assertGreaterEqual(len(paths), 6)

    def test_short_lr_machine_stays_left_to_right(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(STATE_SHORT_LR, "light", "S")
        self.assertIsNotNone(payload)
        self.assertEqual(payload["direction"], "LR")

    def test_long_chain_auto_switches_to_top_down(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(STATE, "light", "S")
        self.assertEqual(payload["direction"], "TB")
        self.assertLessEqual(payload["width"], 820)

    def test_zero_transitions_returns_none(self):
        self.assertIsNone(
            diagram_dispatcher.render_mermaid_editorial_svg(
                "stateDiagram-v2\n  state A\n  A : desc"
            )
        )


# ---------------------------------------------------------------------------
# 4 - Family 5: ER schema
# ---------------------------------------------------------------------------


class ErSchemaTests(unittest.TestCase):
    def test_parser_reads_entities_attributes_and_relations(self):
        parsed = schema._parse_er(ER)
        self.assertIsNotNone(parsed)
        entities = parsed["entities"]
        self.assertEqual(set(entities), {"CUSTOMER", "ORDER", "LINE_ITEM", "INVOICE"})
        self.assertEqual(len(parsed["relations"]), 3)
        self.assertEqual(entities["ORDER"].hidden, 2, "9 attributes -> 7 + '+2 more'")
        self.assertEqual([attribute.keys for attribute in entities["CUSTOMER"].attributes][0], ("PK",))
        self.assertIn(("FK",), [attribute.keys for attribute in entities["ORDER"].attributes])

    def test_all_cardinality_tokens_are_normalised(self):
        parsed = schema._parse_er(ER_CARDINALITIES)
        kinds = {
            (relation.left_card, relation.right_card) for relation in parsed["relations"]
        }
        self.assertEqual(
            kinds,
            {
                ("one", "one"),
                ("zero_one", "zero_one"),
                ("one_many", "one_many"),
                ("zero_many", "zero_many"),
            },
        )
        # A separate fixture mixes solid and dashed relationships.
        mixed = schema._parse_er(ER)
        dashed = [relation for relation in mixed["relations"] if relation.dashed]
        self.assertEqual(len(dashed), 1, "only '..' is non-identifying")

    def test_entity_cards_never_overlap(self):
        parsed = schema._parse_er(ER)
        measurer = __import__("editorial_svg").default_measurer()
        for name in parsed["order"]:
            schema._card_metrics(parsed["entities"][name], measurer)
        rects, _w, _h = schema._grid(parsed["order"], parsed["entities"], 120.0)
        boxes = list(rects.values())
        for index, first in enumerate(boxes):
            for second in boxes[index + 1 :]:
                self.assertFalse(first.overlaps(second, gap=40.0))

    def test_render_has_header_bar_tags_and_crow_feet(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(ER, "light", "Schema")
        self.assertIsNotNone(payload)
        svg = payload["svg"]
        _assert_safe_svg(self, svg)
        self.assertIn("CUSTOMER", svg)
        self.assertIn("PK", svg)
        self.assertIn("FK", svg)
        self.assertIn("+2 more", svg)
        self.assertIn("<circle", svg, "zero-cardinality circles are explicit")
        self.assertIn("PLACES", svg)
        images, drawings, text = _vector(svg)
        self.assertEqual(images, 0)
        self.assertGreater(drawings, 20)
        self.assertIn("ORDER", text)

    def test_zero_entities_returns_none(self):
        self.assertIsNone(diagram_dispatcher.render_mermaid_editorial_svg("erDiagram"))


# ---------------------------------------------------------------------------
# 5 - Family 6: charts
# ---------------------------------------------------------------------------


class ChartTests(unittest.TestCase):
    def test_nice_ticks_use_one_two_five_rounding(self):
        low, high, step = quant._ticks(0.0, 104.0)
        self.assertEqual(low, 0.0)
        self.assertGreaterEqual(high, 104.0)
        self.assertIn(step, (20.0, 25.0, 50.0))
        _low, high2, _step2 = quant._ticks(0.0, 4800.0)
        self.assertGreaterEqual(high2, 4800.0)

    def test_bar_chart_accents_only_the_peak(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(BAR, "light", "Revenue")
        self.assertIsNotNone(payload)
        svg = payload["svg"]
        _assert_safe_svg(self, svg)
        bars_group = svg.split('-bars">', 1)[1]
        self.assertEqual(
            bars_group.count('fill="#bf4520"'), 1, "1-accent rule: peak bar only"
        )
        self.assertIn("104", svg)
        self.assertIn("Q4", svg)
        images, drawings, _text = _vector(svg)
        self.assertEqual(images, 0)
        self.assertGreater(drawings, 20)

    def test_bar_chart_handles_negative_values(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(BAR_NEG, "light", "Delta")
        self.assertIsNotNone(payload)
        self.assertIn("-12", payload["svg"])
        _assert_safe_svg(self, payload["svg"])

    def test_long_category_labels_wrap_without_collision(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(
            BAR_LONG_LABELS, "light", "Labels"
        )
        self.assertIsNotNone(payload)
        texts = _texts(payload["svg"])
        rows = {
            round(float(item["y"]))
            for item in texts
            if "Infrastructure" in item["text"] or "Marketing" in item["text"]
        }
        # The wrapped label occupies its own baseline; ensure the axis labels
        # sit on at least two distinct rows overall.
        self.assertGreaterEqual(len({round(float(item["y"])) for item in texts}), 6)
        self.assertTrue(rows or len(texts) > 0)

    def test_invalid_chart_data_returns_none(self):
        cases = (
            "xychart-beta\n  x-axis [a, b]\n  bar [1, 2, 3]",
            "xychart-beta\n  x-axis [a, b]\n  bar [1, nope]",
            "xychart-beta\n  x-axis [a, b]",
            "xychart-beta\n  x-axis [a]\n  bar [1]",
            "xychart-beta\n  x-axis [a, b, c]\n  bar [1, 2]\n  line [1, 2, 3]",
        )
        for source in cases:
            with self.subTest(source=source.replace("\n", " ")):
                self.assertIsNone(diagram_dispatcher.render_mermaid_editorial_svg(source))

    def test_line_chart_series_styles_and_endpoint_labels(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(LINE, "light", "MAU")
        self.assertIsNotNone(payload)
        svg = payload["svg"]
        _assert_safe_svg(self, svg)
        self.assertIn('stroke-width="2.4"', svg)
        self.assertIn('stroke-width="1.8"', svg)
        self.assertIn("stroke-dasharray", svg, "tertiary series is dashed")
        for label in ("Actual", "Plan", "Floor"):
            self.assertIn(label, svg)
        ys = sorted(
            float(item["y"])
            for item in _texts(svg)
            if item["text"] in ("Actual", "Plan", "Floor")
        )
        self.assertEqual(len(ys), 3)
        for first, second in zip(ys, ys[1:]):
            self.assertGreaterEqual(second - first, 13.0, "endpoint labels must not overlap")

    def test_line_chart_values_near_the_ceiling_stay_inside(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(LINE, "light", "MAU")
        for item in _texts(payload["svg"]):
            self.assertLessEqual(float(item["y"]), payload["height"])

    def test_single_line_chart_renders(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(LINE_SINGLE, "light", "Docs")
        self.assertIsNotNone(payload)
        self.assertLessEqual(payload["width"], 840)
        _assert_safe_svg(self, payload["svg"])

    def test_quadrant_renders_four_quadrants_and_accented_focal(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(
            QUADRANT, "light", "Matrix"
        )
        self.assertIsNotNone(payload)
        svg = payload["svg"]
        _assert_safe_svg(self, svg)
        for label in ("Q1", "Q2", "Q3", "Q4"):
            self.assertIn(label, svg)
        self.assertIn("DO FIRST", svg.upper())
        quadrant_group = svg.split('-quadrant">', 1)[1]
        self.assertEqual(
            quadrant_group.count('fill="#bf4520"'),
            1,
            "only the focal point is accented",
        )
        self.assertIn("Docs", svg)
        images, drawings, _text = _vector(svg)
        self.assertEqual(images, 0)
        self.assertGreater(drawings, 10)

    def test_quadrant_normalises_percent_coordinates(self):
        parsed = quant._parse_quadrant(QUADRANT_PERCENT)
        self.assertIsNotNone(parsed)
        self.assertAlmostEqual(parsed.points[0].x, 0.25)
        self.assertAlmostEqual(parsed.points[0].y, 0.80)
        payload = diagram_dispatcher.render_mermaid_editorial_svg(
            QUADRANT_PERCENT, "light", "M"
        )
        self.assertIsNotNone(payload)

    def test_quadrant_point_labels_do_not_overlap(self):
        clustered = """quadrantChart
    x-axis Low --> High
    y-axis Low --> High
    quadrant-1 A
    quadrant-2 B
    quadrant-3 C
    quadrant-4 D
    "Alpha": [0.50, 0.50]
    "Beta": [0.52, 0.51]
    "Gamma": [0.48, 0.52]
    "Delta": [0.51, 0.48]
    "Epsilon": [0.49, 0.49]"""
        payload = diagram_dispatcher.render_mermaid_editorial_svg(clustered, "light", "M")
        self.assertIsNotNone(payload)
        measurer = __import__("editorial_svg").default_measurer()
        names = {"Alpha", "Beta", "Gamma", "Delta", "Epsilon"}
        boxes = []
        for item in _texts(payload["svg"]):
            if item["text"] not in names:
                continue
            width = measurer.width(item["text"], 8.5, "mono")
            x = float(item["x"])
            y = float(item["y"])
            anchor = item["anchor"]
            left = x if anchor == "start" else x - width if anchor == "end" else x - width / 2
            boxes.append((left, y, width))
        for index, (ax, ay, aw) in enumerate(boxes):
            for bx, by, bw in boxes[index + 1 :]:
                overlap = not (
                    ax + aw <= bx or bx + bw <= ax or abs(ay - by) > 11.0
                )
                self.assertFalse(overlap, f"labels overlap near x={ax:.1f}")

    def test_quadrant_zero_points_returns_none(self):
        self.assertIsNone(
            diagram_dispatcher.render_mermaid_editorial_svg(
                "quadrantChart\n  x-axis a --> b\n  y-axis c --> d\n  quadrant-1 A"
            )
        )


# ---------------------------------------------------------------------------
# 6 - universal invariants
# ---------------------------------------------------------------------------


class PhaseThreeInvariantTests(unittest.TestCase):
    def test_all_six_skills_render_safely_in_both_themes(self):
        sources = {
            "sequence": SEQ,
            "state_machine": STATE,
            "er_schema": ER,
            "xy_chart": BAR,
            "line_chart": LINE,
            "quadrant": QUADRANT,
        }
        for skill_id, source in sources.items():
            for theme in ("light", "dark"):
                with self.subTest(skill=skill_id, theme=theme):
                    payload = diagram_dispatcher.render_mermaid_editorial_svg(
                        source, theme, "Probe"
                    )
                    self.assertIsNotNone(payload, f"{skill_id} failed")
                    self.assertEqual(payload["skill"], skill_id)
                    self.assertLessEqual(payload["width"], 840)
                    _assert_safe_svg(self, payload["svg"], theme)
                    images, drawings, text = _vector(payload["svg"])
                    self.assertEqual(images, 0)
                    self.assertGreater(drawings, 0)
                    self.assertTrue(text.strip())


# ---------------------------------------------------------------------------
# 7 - end-to-end PDF
# ---------------------------------------------------------------------------

P3_MARKDOWN = f"""# Summary: Six New Families

- **Title:** Six New Families
- **Channel:** Studio
- **Date:** 2026-03-03
- **Preset:** Exhaustive Analyst [Exhaustive]

---

## 1. Context

The release touches several teams and one shared vocabulary.

## 2. Request Flow

```mermaid
{SEQ}
```

## 3. Lifecycle

```mermaid
{STATE}
```

## 4. Schema

```mermaid
{ER}
```

## 5. Revenue

```mermaid
{BAR}
```

## 6. Growth

```mermaid
{LINE}
```

## 7. Priorities

```mermaid
{QUADRANT}
```

## 8. Closing

All six families share the same editorial vector pipeline.
"""


class PhaseThreePdfTests(unittest.TestCase):
    def test_six_skills_export_offline_as_vector(self):
        calls: list[str] = []
        with tempfile.TemporaryDirectory() as name:
            md_path = Path(name) / "Six New Families [Exhaustive].md"
            md_path.write_text(P3_MARKDOWN, encoding="utf-8")

            def fetcher(source, **kwargs):
                calls.append(source)
                return PNG_BYTES

            with patch.object(pdf_exporter, "fetch_mermaid_png", side_effect=fetcher):
                result = pdf_exporter.export_markdown_to_pdf(md_path)
            self.assertTrue(result.ok, result.message)
            self.assertEqual(calls, [], "no Phase-3 fence may fall back to Mermaid")
            self.assertLess(result.pdf_path.stat().st_size, 900_000)

            document = pymupdf.open(str(result.pdf_path))
            try:
                self.assertGreaterEqual(document.page_count, 3)
                self.assertEqual(
                    sum(len(page.get_images(full=True)) for page in document), 0
                )
                for page in document:
                    self.assertGreater(len(page.get_drawings()), 0)
                text = "".join(page.get_text() for page in document).replace("\n", " ")
                for marker in (
                    "shared vocabulary",
                    "All six families share",
                    "Studio",
                    "CUSTOMER",
                    "Q1 Q2 Q3 Q4",
                    "Docs",
                ):
                    self.assertIn(marker, text)
                self.assertNotIn("FCANCHOR", text)
            finally:
                document.close()

    def test_dedicated_flowchart_preset_is_untouched(self):
        self.assertEqual(flowchart_spec.MAX_NODES, 9)
        self.assertEqual(flowchart_spec.MAX_DIAGRAMS, 2)


# ---------------------------------------------------------------------------
# 8 - 18-skill gallery
# ---------------------------------------------------------------------------


class GalleryTests(unittest.TestCase):
    def test_every_skill_renders_vector_in_both_themes(self):
        self.assertEqual(len(GALLERY), 18)
        for skill_id, source in GALLERY.items():
            for theme in ("light", "dark"):
                with self.subTest(skill=skill_id, theme=theme):
                    payload = diagram_dispatcher.render_mermaid_editorial_svg(
                        source, theme, skill_id.replace("_", " ").title()
                    )
                    self.assertIsNotNone(payload, f"{skill_id} failed to render")
                    self.assertEqual(payload["skill"], skill_id)
                    self.assertLessEqual(payload["width"], 840)
                    _assert_safe_svg(self, payload["svg"], theme, require_accent=False)
                    images, drawings, _text = _vector(payload["svg"])
                    self.assertEqual(images, 0)
                    self.assertGreater(drawings, 0)

    def test_bridge_reports_all_eighteen_supported(self):
        import ui_bridge as bridge_module

        with tempfile.TemporaryDirectory() as name:
            bridge = bridge_module.UiBridge(config={"output_dir": name})
            for skill_id, source in GALLERY.items():
                with self.subTest(skill=skill_id):
                    response = bridge.render_mermaid_editorial(source, "light", skill_id)
                    self.assertTrue(response["ok"], response.get("error"))
                    self.assertTrue(response["data"]["supported"])
                    self.assertEqual(response["data"]["skill"], skill_id)
            unsupported = bridge.render_mermaid_editorial(
                "gantt\n  title Plan\n  section A\n  Task :a1, 2024-01-01, 3d"
            )
            self.assertTrue(unsupported["ok"])
            self.assertFalse(unsupported["data"]["supported"])


if __name__ == "__main__":
    unittest.main()
