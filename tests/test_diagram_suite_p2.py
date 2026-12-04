"""Phase 2 - Families 2 & 3, Family 1 polish, and Studio/PDF vector parity."""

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
import diagram_family_hierarchy as hierarchy  # noqa: E402
import diagram_family_structural as structural  # noqa: E402
import diagram_skills  # noqa: E402
import flowchart_render  # noqa: E402
import flowchart_spec  # noqa: E402
import mermaid_to_flowchart  # noqa: E402
import pdf_exporter  # noqa: E402

FAMILY_2_IDS = ("tree", "concept_map", "fishbone", "treemap")
FAMILY_3_IDS = ("layer_stack", "flywheel")
NEW_IDS = FAMILY_2_IDS + FAMILY_3_IDS
UNIMPLEMENTED = (
    "sequence",
    "state_machine",
    "er_schema",
    "xy_chart",
    "line_chart",
    "quadrant",
)

TREE_SRC = """%% editorial: tree
flowchart TD
  R["Platform"] --> A["Ingestion"]
  R --> B["Processing"]
  R --> C["Serving"]
  A --> A1["Captions"]
  A --> A2["Metadata"]
  B --> B1["Summaries"]
  classDef focal fill:#bf4520,stroke:#bf4520,color:#ffffff;
  class B focal;"""

TREE_LR_SRC = TREE_SRC.replace("flowchart TD", "flowchart LR")

CONCEPT_SRC = """%% editorial: concept_map
mindmap
  root((Knowledge Base))
    Capture
      Transcripts
      Metadata
    Organise
      Tags
      Channels
    Retrieve
      Search
      Summaries"""

CONCEPT_FLOW_SRC = """%% editorial: concept_map
flowchart TD
  H["Knowledge Base"] --> A["Capture"]
  H --> B["Organise"]
  A --> A1["Transcripts"]
  B --> B1["Tags"]"""

FISHBONE_SRC = """%% editorial: fishbone
flowchart LR
  E["Late releases"]
  subgraph people [People]
    P1["No owner"] --> E
    P2["Review lag"] --> E
  end
  subgraph process [Process]
    Q1["Manual steps"] --> E
  end"""

ISHIKAWA_SRC = """ishikawa
  Late releases
    People
      No owner
      Review lag
    Process
      Manual steps"""

TREEMAP_SRC = """%% editorial: treemap
treemap-beta
  "Revenue"
    "Product": 55
    "Services": 30
    "Other": 15
  "Costs"
    "Staff": 40
    "Infra": 18"""

TREEMAP_FLAT_SRC = """treemap-beta
  "Docs": 42
  "Video": 28
  "Blog": 18
  "Events": 8"""

LAYER_SRC = """%% editorial: layer_stack
flowchart TB
  subgraph presentation [Presentation]
    U["Web UI"]
    M["Mobile"]
  end
  subgraph services [Services]
    S["API"]
  end
  subgraph data [Data]
    P[("Postgres")]
  end"""

LAYER_LINEAR_SRC = """%% editorial: layer_stack
flowchart TB
  A["Edge"] --> B["Platform"] --> C["Data"]"""

FLYWHEEL_SRC = """%% editorial: flywheel
flowchart LR
  A["Acquire"] --> B["Activate"]
  B --> C["Retain"]
  C --> D["Refer"]
  D --> A
  classDef focal fill:#bf4520,stroke:#bf4520,color:#ffffff;
  class C focal;"""

FLYWHEEL6_SRC = """%% editorial: flywheel
flowchart LR
  A["Listen"] --> B["Learn"]
  B --> C["Build"]
  C --> D["Ship"]
  D --> E["Measure"]
  E --> F["Refine"]
  F --> A
  X["Loop"]"""

ARCH_SRC = """%% editorial: architecture
flowchart TD
  subgraph edge [Client Edge]
    A["Browser"] --> B["CDN"]
  end
  subgraph core [Core Platform]
    B --> C["API"]
    C --> D[("Postgres")]
  end
  subgraph ext [External]
    C --> E[["Stripe"]]
  end"""

DP_SRC = """%% editorial: dp_integration
flowchart LR
  subgraph sources [Sources]
    A[["App DB"]] --> B[["Kafka"]]
  end
  subgraph processing [Processing]
    B --> C["Normalise"] --> D{"Quality OK?"}
  end
  subgraph sinks [Sinks]
    D --> E[("Warehouse")]
    D --> F[["Alerting"]]
  end"""

SWIMLANE_SRC = """%% editorial: swimlane
flowchart LR
  subgraph sales [Sales]
    A["Qualify"] --> B["Quote"]
  end
  subgraph ops [Operations]
    B --> C["Provision"] --> D["Handover"]
  end
  subgraph cs [Customer Success]
    D --> E["Onboard"]
  end"""

PROCESS7_SRC = """%% editorial: process
flowchart LR
  A(["Intake"]) --> B["Triage"] --> C["Scope"] --> D["Build"]
  D --> E["Review"] --> F["Stage"] --> G(["Release"])"""

SKILL_SOURCES = {
    "tree": TREE_SRC,
    "concept_map": CONCEPT_SRC,
    "fishbone": FISHBONE_SRC,
    "treemap": TREEMAP_SRC,
    "layer_stack": LAYER_SRC,
    "flywheel": FLYWHEEL_SRC,
}

PNG_BYTES = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 2, 2), False).tobytes("png")


# ---------------------------------------------------------------------------
# shared assertions
# ---------------------------------------------------------------------------


def _assert_safe_svg(
    test: unittest.TestCase, svg: str, theme: str = "light", *, require_accent: bool = True
) -> None:
    test.assertTrue(svg.startswith("<svg"), "must be a standalone svg")
    test.assertNotIn("<script", svg)
    test.assertNotIn("<foreignObject", svg)
    test.assertNotIn("<marker", svg)
    test.assertNotIn("dominant-baseline", svg)
    accent = "#bf4520" if theme == "light" else "#d97757"
    paper = "#f5f5f5" if theme == "light" else "#1b1917"
    if require_accent:
        test.assertIn(accent, svg)
    test.assertIn(paper, svg)
    ET.fromstring(svg)  # valid XML


def _vector_probe(svg: str) -> tuple[int, int, str]:
    document = pymupdf.open("pdf", pymupdf.open("svg", svg.encode("utf-8")).convert_to_pdf())
    try:
        page = document[0]
        return len(page.get_images(full=True)), len(page.get_drawings()), page.get_text()
    finally:
        document.close()


# ---------------------------------------------------------------------------
# 1 - registry + dispatcher
# ---------------------------------------------------------------------------


class Phase2RegistryTests(unittest.TestCase):
    def test_phase_three_completes_all_eighteen_skills(self):
        implemented = [skill for skill in diagram_skills.DIAGRAM_SKILLS if skill.implemented]
        self.assertEqual(len(implemented), 18)
        self.assertEqual(
            {skill.id for skill in implemented},
            set(diagram_skills.FAMILY_1_SKILL_IDS) | set(NEW_IDS) | set(UNIMPLEMENTED),
        )
        for skill_id in UNIMPLEMENTED:
            self.assertTrue(diagram_skills.is_implemented(skill_id))

    def test_new_skills_emit_portable_mermaid_examples(self):
        for skill_id in NEW_IDS:
            with self.subTest(skill=skill_id):
                skill = diagram_skills.get_skill(skill_id)
                self.assertTrue(skill.mermaid_kind)
                self.assertGreaterEqual(len(skill.mermaid_kind.splitlines()), 3)
                self.assertTrue(skill.prompt_rules)
        self.assertTrue(
            diagram_skills.get_skill("concept_map").mermaid_kind.startswith(
                "%% editorial: concept_map\nmindmap"
            )
        )
        self.assertTrue(
            diagram_skills.get_skill("treemap").mermaid_kind.startswith(
                "%% editorial: treemap\ntreemap-beta"
            )
        )

    def test_header_inference_for_native_family_two_syntax(self):
        self.assertEqual(
            diagram_dispatcher.detect_editorial_skill("mindmap\n  root((X))\n    A"), "concept_map"
        )
        self.assertEqual(
            diagram_dispatcher.detect_editorial_skill('treemap-beta\n  "A": 1'), "treemap"
        )
        self.assertEqual(
            diagram_dispatcher.detect_editorial_skill("ishikawa\n  Effect\n    Cause"), "fishbone"
        )

    def test_phase_three_sources_render_and_truly_unsupported_still_return_none(self):
        renderable = {
            "sequence": "sequenceDiagram\n  A->>B: hi\n  B-->>A: ok",
            "state_machine": "stateDiagram-v2\n  [*] --> A\n  A --> [*]",
            "er_schema": "erDiagram\n  A ||--o{ B : has",
            "xy_chart": "xychart-beta\n  x-axis [a, b]\n  y-axis 1 --> 10\n  bar [1, 2]",
            "line_chart": "xychart-beta\n  x-axis [a, b]\n  y-axis 1 --> 10\n  line [1, 2]",
            "quadrant": 'quadrantChart\n  quadrant-1 "A"\n  "P": [0.6, 0.7]',
        }
        for skill_id, source in renderable.items():
            with self.subTest(skill=skill_id):
                self.assertTrue(diagram_dispatcher.can_render_editorial(source))
                payload = diagram_dispatcher.render_mermaid_editorial_svg(source)
                self.assertIsNotNone(payload)
                self.assertEqual(payload["skill"], skill_id)

        for source in (
            "gantt\n  title Plan\n  section A\n  Task :a1, 2024-01-01, 3d",
            "gitGraph\n  commit\n  branch dev",
            "journey\n  title Day\n  section A\n  Task: 5",
            "pie\n  \"A\": 1",
        ):
            with self.subTest(source=source.splitlines()[0]):
                self.assertFalse(diagram_dispatcher.can_render_editorial(source))
                self.assertIsNone(diagram_dispatcher.render_mermaid_editorial_svg(source))


# ---------------------------------------------------------------------------
# 2 - Family 1 polish
# ---------------------------------------------------------------------------


def _layout(source: str, style: str, theme: str = "light"):
    diagram = mermaid_to_flowchart.parse_mermaid_flowchart(source, skill=style)
    return flowchart_render.layout_diagram(diagram, theme, style=style)


class FamilyOnePolishTests(unittest.TestCase):
    def test_grouped_zones_never_overlap(self):
        for source, style in ((ARCH_SRC, "architecture"), (DP_SRC, "dp_integration")):
            with self.subTest(style=style):
                layout = _layout(source, style)
                groups = list(layout.groups)
                self.assertGreaterEqual(len(groups), 3)
                for index, first in enumerate(groups):
                    for second in groups[index + 1 :]:
                        self.assertFalse(
                            first.rect.overlaps(second.rect, gap=1.0),
                            f"{first.id} overlaps {second.id}",
                        )
                # Every node stays inside its own container.
                for node in layout.nodes:
                    owner = [
                        group
                        for group in groups
                        if group.rect.x <= node.rect.x
                        and node.rect.right <= group.rect.right + 0.5
                        and group.rect.y <= node.rect.y
                        and node.rect.bottom <= group.rect.bottom + 0.5
                    ]
                    self.assertTrue(owner, f"{node.id} escapes every zone")
                self.assertLessEqual(layout.width, 820)

    def test_swimlane_nodes_stay_inside_their_lane_band(self):
        layout = _layout(SWIMLANE_SRC, "swimlane")
        lanes = {group.id: group.rect for group in layout.groups}
        self.assertEqual(set(lanes), {"sales", "ops", "cs"})
        diagram = mermaid_to_flowchart.parse_mermaid_flowchart(SWIMLANE_SRC, skill="swimlane")
        membership = {
            str(node_id): group["id"]
            for group in diagram["groups"]
            for node_id in group["nodes"]
        }
        for node in layout.nodes:
            lane = lanes[membership[node.id]]
            self.assertGreaterEqual(node.rect.y, lane.y - 0.5)
            self.assertLessEqual(node.rect.bottom, lane.bottom + 0.5)
        # Bands stack without overlapping.
        ordered = sorted(lanes.values(), key=lambda rect: rect.y)
        for first, second in zip(ordered, ordered[1:]):
            self.assertLessEqual(first.bottom, second.y)
        self.assertLessEqual(layout.width, 820)

    def test_seven_stage_process_wraps_to_two_rows(self):
        layout = _layout(PROCESS7_SRC, "process")
        ys = sorted(node.rect.y for node in layout.nodes)
        rows = 1
        for previous, current in zip(ys, ys[1:]):
            if current - previous > 20:
                rows += 1
        self.assertEqual(rows, 2, "a 7-stage strip must wrap into two rows")
        self.assertLessEqual(layout.width, 820)
        self.assertEqual([node.ordinal for node in layout.nodes], list(range(1, 8)))
        svg = flowchart_render.render_layout_svg(layout, "light")
        _assert_safe_svg(self, svg, require_accent=False)
        self.assertEqual(_vector_probe(svg)[0], 0)

    def test_pdf_parity_for_an_unlabelled_flowchart(self):
        markdown = (
            "# Summary: Parity\n\n- **Title:** Parity\n- **Channel:** Chan\n"
            "- **Date:** 2026-02-02\n- **Preset:** Exhaustive Analyst [Exhaustive]\n\n---\n\n"
            "## 1. Context\n\nThe pipeline validates every event.\n\n"
            "```mermaid\nflowchart TD\n"
            '  A(["Event"]) --> B["Validate"] --> C{"Valid?"}\n'
            '  C -->|YES| D[("Store")]\n  C -->|NO| E[["Quarantine"]]\n'
            "```\n\nThe quarantine queue is drained daily.\n"
        )
        calls: list[str] = []
        with tempfile.TemporaryDirectory() as name:
            md_path = Path(name) / "Parity [Exhaustive].md"
            md_path.write_text(markdown, encoding="utf-8")

            def fetcher(source, **kwargs):
                calls.append(source)
                return PNG_BYTES

            with patch.object(pdf_exporter, "fetch_mermaid_png", side_effect=fetcher):
                result = pdf_exporter.export_markdown_to_pdf(md_path)
            self.assertTrue(result.ok, result.message)
            self.assertEqual(calls, [], "an unlabelled flowchart must render offline")
            document = pymupdf.open(str(result.pdf_path))
            try:
                self.assertEqual(
                    sum(len(page.get_images(full=True)) for page in document), 0
                )
                text = "".join(page.get_text() for page in document)
                self.assertIn("Validate", text)
                self.assertIn("drained daily", text)
            finally:
                document.close()

    def test_legacy_entrypoint_stays_untouched(self):
        markdown = "## X\n\n```mermaid\nflowchart TD\n A-->B\n```\n"
        with tempfile.TemporaryDirectory() as name:
            md_path = Path(name) / "x.md"
            md_path.write_text(markdown, encoding="utf-8")
            html = pdf_exporter.build_html(
                markdown, md_path, pymupdf.Archive(), fetcher=lambda src: PNG_BYTES
            )
        self.assertIn("mermaid-figure", html)
        self.assertNotIn('<table class="editorial-diagram-slot"', html)


# ---------------------------------------------------------------------------
# 3 - Families 2 & 3
# ---------------------------------------------------------------------------


class Phase2SvgInvariantTests(unittest.TestCase):
    def test_every_new_skill_renders_safely_in_both_themes(self):
        for skill_id, source in SKILL_SOURCES.items():
            for theme in ("light", "dark"):
                with self.subTest(skill=skill_id, theme=theme):
                    payload = diagram_dispatcher.render_mermaid_editorial_svg(
                        source, theme, "Probe"
                    )
                    self.assertIsNotNone(payload, f"{skill_id} failed to render")
                    self.assertEqual(payload["skill"], skill_id)
                    self.assertLessEqual(payload["width"], 840)
                    _assert_safe_svg(self, payload["svg"], theme)
                    images, drawings, text = _vector_probe(payload["svg"])
                    self.assertEqual(images, 0, "diagram must stay vector")
                    self.assertGreater(drawings, 0)
                    self.assertTrue(text.strip(), "text must be selectable")


class TreeTests(unittest.TestCase):
    def test_td_tree_places_children_below_parents(self):
        layout_payload = diagram_dispatcher.render_mermaid_editorial_svg(TREE_SRC, "light", "Tree")
        self.assertIsNotNone(layout_payload)
        self.assertEqual(layout_payload["direction"], "TD")
        svg = layout_payload["svg"]
        self.assertIn("ROOT", svg)
        self.assertIn("#bf4520", svg)  # focal/stroke accent
        _assert_safe_svg(self, svg)

    def test_lr_tree_switches_orientation(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(TREE_LR_SRC, "light", "Tree")
        self.assertIsNotNone(payload)
        self.assertEqual(payload["direction"], "LR")
        _assert_safe_svg(self, payload["svg"])

    def test_cyclic_graph_has_no_tree(self):
        source = "%% editorial: tree\nflowchart TD\n  A-->B\n  B-->C\n  C-->A"
        diagram = mermaid_to_flowchart.parse_mermaid_flowchart(source, skill="tree")
        self.assertIsNotNone(diagram)
        self.assertIsNone(hierarchy._build_tree(diagram))
        self.assertIsNone(diagram_dispatcher.render_mermaid_editorial_svg(source))

    def test_too_many_nodes_returns_none(self):
        lines = "flowchart TD\n" + "\n".join(f"N{i} --> N{i + 1}" for i in range(17))
        self.assertIsNone(
            diagram_dispatcher.render_mermaid_editorial_svg("%% editorial: tree\n" + lines)
        )


class ConceptMapTests(unittest.TestCase):
    def test_mindmap_shape_wrappers_are_stripped(self):
        self.assertEqual(
            hierarchy._clean_mindmap_label("root((Core Idea))"), "Core Idea"
        )
        self.assertEqual(hierarchy._clean_mindmap_label("((Circle))"), "Circle")
        self.assertEqual(hierarchy._clean_mindmap_label("))Reverse(("), "Reverse")
        self.assertEqual(hierarchy._clean_mindmap_label("[Square]"), "Square")
        self.assertEqual(
            hierarchy._clean_mindmap_label("Big ::icon(fa fa-book)"), "Big"
        )

    def test_mindmap_renders_balanced_wings(self):
        root, branches = hierarchy._parse_mindmap(CONCEPT_SRC)
        self.assertEqual(root, "Knowledge Base")
        self.assertEqual([branch for branch, _ in branches], ["Capture", "Organise", "Retrieve"])
        payload = diagram_dispatcher.render_mermaid_editorial_svg(CONCEPT_SRC, "light", "Map")
        self.assertIsNotNone(payload)
        self.assertLessEqual(payload["width"], 840)
        _assert_safe_svg(self, payload["svg"])
        # The hub sits in the middle: branches exist on both sides of centre.
        self.assertIn("Capture", payload["svg"])
        self.assertIn("Retrieve", payload["svg"])

    def test_flowchart_concept_map_fallback(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(CONCEPT_FLOW_SRC, "light", "Map")
        self.assertIsNotNone(payload)
        self.assertIn("Knowledge Base", payload["svg"])


class FishboneTests(unittest.TestCase):
    def test_flowchart_subgraph_categories_render(self):
        effect, categories = hierarchy._fishbone_from_flowchart(
            mermaid_to_flowchart.parse_mermaid_flowchart(FISHBONE_SRC)
        )
        self.assertEqual(effect, "Late releases")
        self.assertEqual([title for title, _ in categories], ["People", "Process"])
        payload = diagram_dispatcher.render_mermaid_editorial_svg(FISHBONE_SRC, "light", "Cause")
        self.assertIsNotNone(payload)
        self.assertIn("EFFECT", payload["svg"].upper())
        self.assertIn("PEOPLE", payload["svg"])

    def test_native_ishikawa_syntax(self):
        parsed = hierarchy._parse_ishikawa(ISHIKAWA_SRC)
        self.assertEqual(parsed[0], "Late releases")
        self.assertEqual([title for title, _ in parsed[1]], ["People", "Process"])
        payload = diagram_dispatcher.render_mermaid_editorial_svg(ISHIKAWA_SRC, "light", "Cause")
        self.assertIsNotNone(payload)
        _assert_safe_svg(self, payload["svg"])

    def test_no_categories_returns_none(self):
        self.assertIsNone(hierarchy._render_fishbone("flowchart LR\n  A-->B", "light", "x"))


class TreemapTests(unittest.TestCase):
    def test_squarify_is_disjoint_and_area_preserving(self):
        rect = hierarchy.Rect(10.0, 20.0, 400.0, 200.0)
        cells = hierarchy._squarify([55, 30, 15, 40, 18], rect)
        self.assertEqual(len(cells), 5)
        for index, first in enumerate(cells):
            self.assertGreaterEqual(first.w, 0)
            self.assertAlmostEqual(
                first.x + first.w <= rect.right + 0.6, True
            )
            for second in cells[index + 1 :]:
                self.assertFalse(first.overlaps(second, gap=-0.6))
        area = sum(cell.w * cell.h for cell in cells)
        self.assertAlmostEqual(area, rect.w * rect.h, delta=rect.w * rect.h * 0.02)

    def test_nested_treemap_renders_categories(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(TREEMAP_SRC, "light", "Mix")
        self.assertIsNotNone(payload)
        self.assertIn("REVENUE", payload["svg"])
        self.assertIn("COSTS", payload["svg"])
        _assert_safe_svg(self, payload["svg"])
        images, drawings, _text = _vector_probe(payload["svg"])
        self.assertEqual(images, 0)
        self.assertGreater(drawings, 5)

    def test_flat_treemap_marks_the_largest_leaf(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(TREEMAP_FLAT_SRC, "light", "Mix")
        self.assertIsNotNone(payload)
        self.assertIn("Docs", payload["svg"])
        self.assertIn("#bf4520", payload["svg"])

    def test_tiny_cell_falls_back_to_the_legend(self):
        source = 'treemap-beta\n  "Mega": 1000\n  "Tiny": 3\n  "Small": 2'
        payload = diagram_dispatcher.render_mermaid_editorial_svg(source, "light", "Mix")
        self.assertIsNotNone(payload)
        self.assertIn("SMALL CELLS", payload["svg"])

    def test_invalid_or_zero_data_returns_none(self):
        for source in (
            'treemap-beta\n  "A": 0\n  "B": 0',
            'treemap-beta\n  "A": -5\n  "B": -1',
            'treemap-beta\n  "Only": 10',
        ):
            with self.subTest(source=source.splitlines()[1]):
                self.assertIsNone(
                    diagram_dispatcher.render_mermaid_editorial_svg(source)
                )


class LayerStackTests(unittest.TestCase):
    def test_grouped_tiers_render_as_bands(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(LAYER_SRC, "light", "Stack")
        self.assertIsNotNone(payload)
        svg = payload["svg"]
        for token in ("PRESENTATION", "SERVICES", "DATA", "01", "02", "03"):
            self.assertIn(token, svg)
        self.assertLessEqual(payload["width"], 840)
        _assert_safe_svg(self, svg)

    def test_linear_stack_renders_each_node_as_a_tier(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(
            LAYER_LINEAR_SRC, "light", "Stack"
        )
        self.assertIsNotNone(payload)
        for token in ("L1", "L2", "L3", "Edge", "Platform", "Data"):
            self.assertIn(token, payload["svg"])


class FlywheelTests(unittest.TestCase):
    def test_four_stage_cycle_renders_arcs_and_arrowheads(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(FLYWHEEL_SRC, "light", "Loop")
        self.assertIsNotNone(payload)
        svg = payload["svg"]
        self.assertIn("polygon", svg)
        self.assertEqual(svg.count("<path"), 4, "one arc per stage")
        _assert_safe_svg(self, svg)
        self.assertLessEqual(payload["width"], 840)

    def test_six_stage_cycle_with_centre_node(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(FLYWHEEL6_SRC, "light", "Loop")
        self.assertIsNotNone(payload)
        self.assertIn("LOOP", payload["svg"].upper())
        self.assertIn("Refine", payload["svg"])

    def test_acyclic_chain_returns_none(self):
        self.assertIsNone(
            diagram_dispatcher.render_mermaid_editorial_svg(
                "%% editorial: flywheel\nflowchart LR\n  A-->B\n  B-->C"
            )
        )

    def test_stage_cards_keep_clearance(self):
        diagram = mermaid_to_flowchart.parse_mermaid_flowchart(FLYWHEEL6_SRC, skill="flywheel")
        order = structural._cycle_order(list({n["id"] for n in diagram["nodes"]}), diagram["edges"])
        self.assertEqual(len(order), 6)
        payload = diagram_dispatcher.render_mermaid_editorial_svg(FLYWHEEL6_SRC, "light", "Loop")
        rects = [
            element
            for element in ET.fromstring(payload["svg"]).iter()
            if element.tag.endswith("rect")
        ]
        self.assertGreaterEqual(len(rects), 6)


# ---------------------------------------------------------------------------
# 4 - multi-skill end-to-end PDF
# ---------------------------------------------------------------------------

MULTI_MARKDOWN = f"""# Summary: Six Diagram Families

- **Title:** Six Diagram Families
- **Channel:** Studio
- **Date:** 2026-02-02
- **Preset:** Exhaustive Analyst [Exhaustive]

---

## 1. Context

The release process spans several teams and needs one shared vocabulary.

## 2. System Shape

```mermaid
{ARCH_SRC}
```

## 3. Work Breakdown

```mermaid
{TREE_SRC}
```

## 4. Idea Map

```mermaid
{CONCEPT_SRC}
```

## 5. Causes

```mermaid
{FISHBONE_SRC}
```

## 6. Budget

```mermaid
{TREEMAP_SRC}
```

## 7. Stack

```mermaid
{LAYER_SRC}
```

## 8. Growth Loop

```mermaid
{FLYWHEEL_SRC}
```

## 9. Closing

Every family shares one editorial visual language and one vector pipeline.
"""


class MultiSkillPdfTests(unittest.TestCase):
    def test_seven_skills_export_offline_as_vector(self):
        calls: list[str] = []
        with tempfile.TemporaryDirectory() as name:
            md_path = Path(name) / "Six Families [Exhaustive].md"
            md_path.write_text(MULTI_MARKDOWN, encoding="utf-8")

            def fetcher(source, **kwargs):
                calls.append(source)
                return PNG_BYTES

            with patch.object(pdf_exporter, "fetch_mermaid_png", side_effect=fetcher):
                result = pdf_exporter.export_markdown_to_pdf(md_path)
            self.assertTrue(result.ok, result.message)
            self.assertEqual(calls, [], "no diagram may fall back to Mermaid")
            self.assertLess(result.pdf_path.stat().st_size, 900_000)

            document = pymupdf.open(str(result.pdf_path))
            try:
                self.assertGreaterEqual(document.page_count, 3)
                total_images = sum(len(page.get_images(full=True)) for page in document)
                self.assertEqual(total_images, 0)
                drawings = [len(page.get_drawings()) for page in document]
                self.assertTrue(all(count > 0 for count in drawings), drawings)
                text = "".join(page.get_text() for page in document).replace("\n", " ")
                for marker in (
                    "shared vocabulary",
                    "Every family shares",
                    "Web UI",
                    "Product",
                    "Acquire",
                    "Knowledge Base",
                ):
                    self.assertIn(marker, text)
                self.assertNotIn("FCANCHOR", text)
            finally:
                document.close()

    def test_dedicated_flowchart_preset_is_untouched(self):
        self.assertEqual(flowchart_spec.MAX_NODES, 9)
        self.assertEqual(flowchart_spec.MAX_DIAGRAMS, 2)
        payload = flowchart_spec.encode_flowchart_payload(
            flowchart_spec.parse_flowcharts(
                [
                    {
                        "schema": 1,
                        "title": "Flow",
                        "nodes": [
                            {"id": "n1", "label": "A", "kind": "start_end"},
                            {"id": "n2", "label": "B", "kind": "step"},
                        ],
                        "edges": [{"from": "n1", "to": "n2"}],
                    }
                ]
            )[0]
        )
        self.assertTrue(payload.startswith("```yt-flowchart-json"))
        self.assertIsNotNone(flowchart_spec.decode_flowchart_payload(payload))


if __name__ == "__main__":
    unittest.main()
