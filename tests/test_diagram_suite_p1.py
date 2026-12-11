"""Phase 1 — multi-diagram planner, dispatcher and Family 1 editorial SVGs.

Everything here is offline: no HTTP, no browser, no Node. The PDF suite asserts
that a prose document with ``%% editorial:`` fences exports as an inline, fully
vector PDF without ever calling ``fetch_mermaid_png``.
"""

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
import diagram_skills  # noqa: E402
import flowchart_spec  # noqa: E402
import mermaid_to_flowchart  # noqa: E402
import pdf_exporter  # noqa: E402
import prompt_manager  # noqa: E402
import summarizer  # noqa: E402
import ui_bridge  # noqa: E402

PNG_BYTES = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 2, 2), False).tobytes("png")


class _FakeResponse:
    """Minimal OpenAI-compatible response for `requests.post` patches."""

    def __init__(self, content: str, status: int = 200) -> None:
        self.status_code = status
        self.content = content.encode("utf-8")
        self.text = content
        self._content = content

    def json(self) -> dict:
        return {"choices": [{"message": {"content": self._content}}]}

FLOWCHART_SRC = """%% editorial: flowchart
flowchart TD
  A(["Ingest"]) --> B["Validate"] --> C{"Passes?"}
  C -->|YES| D[("Publish")]
  C -->|NO| E[["Fix queue"]]
  classDef focal fill:#bf4520,stroke:#bf4520,color:#ffffff;
  class D focal;"""

ARCHITECTURE_SRC = """%% editorial: architecture
flowchart TD
  subgraph edge [Client Edge]
    A["Browser SDK"] --> B["CDN"]
  end
  subgraph core [Core Platform]
    B --> C["API"]
    C --> D[("Postgres")]
  end
  subgraph ext [External]
    C --> E[["Stripe billing"]]
  end"""

SWIMLANE_SRC = """%% editorial: swimlane
flowchart LR
  subgraph sales [Sales]
    A["Qualify"] --> B["Quote"]
  end
  subgraph ops [Operations]
    B --> C["Provision"] --> D["Handover"]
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

PROCESS_SRC = """%% editorial: process
flowchart LR
  A(["Kickoff"]) --> B["Design"] --> C["Build"] --> D["Verify"] --> E(["Ship"])"""

PROCEDURE_SRC = """%% editorial: procedure_chart
flowchart TD
  A(["Start runbook"]) --> B["Freeze deploys"] --> C{"Smoke green?"}
  C -->|PASS| D(["Resume"])
  C -->|FAIL| E["Rollback"] -.-> B
  classDef focal fill:#bf4520,stroke:#bf4520,color:#ffffff;
  class C focal;"""

SKILL_SOURCES = {
    "flowchart": FLOWCHART_SRC,
    "architecture": ARCHITECTURE_SRC,
    "swimlane": SWIMLANE_SRC,
    "dp_integration": DP_SRC,
    "process": PROCESS_SRC,
    "procedure_chart": PROCEDURE_SRC,
}


# ---------------------------------------------------------------------------
# 1 — registry
# ---------------------------------------------------------------------------


class SkillRegistryTests(unittest.TestCase):
    def test_registry_has_all_eighteen_skills(self):
        skills = diagram_skills.DIAGRAM_SKILLS
        self.assertEqual(len(skills), 18)
        self.assertEqual(len({skill.id for skill in skills}), 18)
        self.assertEqual({skill.family for skill in skills}, {1, 2, 3, 4, 5, 6})

    def test_family_one_is_the_implemented_half_dozen(self):
        self.assertEqual(
            set(diagram_skills.FAMILY_1_SKILL_IDS),
            {
                "flowchart",
                "architecture",
                "swimlane",
                "dp_integration",
                "process",
                "procedure_chart",
            },
        )
        # Phase 2 adds Families 2-3, Phase 3 completes Families 4-6.
        self.assertTrue(
            set(diagram_skills.FAMILY_1_SKILL_IDS)
            <= set(diagram_skills.IMPLEMENTED_SKILL_IDS)
        )
        self.assertEqual(len(diagram_skills.IMPLEMENTED_SKILL_IDS), 18)

    def test_every_family_one_skill_emits_the_editorial_directive(self):
        for skill in diagram_skills.DIAGRAM_SKILLS:
            if skill.family != 1:
                continue
            with self.subTest(skill=skill.id):
                self.assertTrue(skill.implemented)
                self.assertTrue(
                    skill.mermaid_kind.startswith(f"%% editorial: {skill.id}")
                )
                self.assertTrue(skill.prompt_rules)

    def test_every_family_renders_after_phase_three(self):
        for skill_id in (
            "tree",
            "concept_map",
            "fishbone",
            "treemap",
            "layer_stack",
            "flywheel",
            "sequence",
            "state_machine",
            "er_schema",
            "xy_chart",
            "line_chart",
            "quadrant",
        ):
            with self.subTest(skill=skill_id):
                self.assertTrue(diagram_skills.is_implemented(skill_id))

    def test_trigger_table_lists_every_skill_once(self):
        table = diagram_skills.planner_trigger_table()
        for skill in diagram_skills.DIAGRAM_SKILLS:
            self.assertEqual(table.count(f"- {skill.id} |"), 1)


# ---------------------------------------------------------------------------
# 2 — selective prompt injection
# ---------------------------------------------------------------------------


class SelectiveInjectionTests(unittest.TestCase):
    def test_prompt_rules_cover_only_the_selected_skills(self):
        block = diagram_skills.prompt_rules_for(["architecture", "process"])
        self.assertIn("### SKILL: architecture", block)
        self.assertIn("### SKILL: process", block)
        self.assertNotIn("### SKILL: swimlane", block)
        self.assertNotIn("### SKILL: sequence", block)
        self.assertEqual(diagram_skills.prompt_rules_for([]), "")

    def test_plan_block_is_injected_into_the_final_system_prompt(self):
        preset = prompt_manager.get_preset("exhaustive")
        plan = [
            {"section": "Ingestion", "skill": "architecture", "title": "Zones", "reason": "parts"},
        ]
        injected = summarizer._system_prompt(preset, None, "en-US", plan)
        self.assertIn("VISUAL PLAN", injected)
        self.assertIn("### SKILL: architecture", injected)
        self.assertIn("%% editorial: <skill_id>", injected)
        self.assertIn("4-9 nodes preferred, absolute maximum 12", injected)
        self.assertNotIn("### SKILL: swimlane", injected)
        self.assertNotIn("### SKILL: procedure_chart", injected)

    def test_untouched_prompts_are_byte_identical_to_before(self):
        preset = prompt_manager.get_preset("brief")
        self.assertEqual(
            summarizer._system_prompt(preset, None, "en-US"),
            preset["system_prompt"] + summarizer._language_block("en-US"),
        )

    def test_empty_plan_forbids_diagrams(self):
        block = summarizer._diagram_plan_block([])
        self.assertIn("Do NOT include any Mermaid diagram", block)
        self.assertNotIn("### SKILL:", block)

    def test_builtin_prompt_version_refreshes_but_keeps_customised(self):
        self.assertGreaterEqual(prompt_manager.BUILTIN_PROMPTS_VERSION, 7)
        defaults = {item["id"]: item for item in prompt_manager.DEFAULT_PRESETS}
        self.assertIn("VISUAL PLAN", defaults["exhaustive"]["system_prompt"])
        self.assertIn("VISUAL PLAN", defaults["study"]["system_prompt"])
        self.assertNotIn("VISUAL PLAN", defaults["brief"]["system_prompt"])
        self.assertNotIn("VISUAL PLAN", defaults["sop"]["system_prompt"])
        self.assertNotIn("Flowchart JSON", defaults["exhaustive"]["system_prompt"])


# ---------------------------------------------------------------------------
# 3 — visual planner
# ---------------------------------------------------------------------------


class VisualPlannerTests(unittest.TestCase):
    SHORT = "word " * 500
    MEDIUM = "word " * 2000
    LONG = "word " * 5000

    def _plan(self, raw, content=None, logs=None, side_effect=None):
        patches = (
            {"side_effect": side_effect}
            if side_effect is not None
            else {"return_value": raw}
        )
        with patch.object(summarizer, "_chat_completion", **patches):
            return summarizer.plan_diagrams(
                content or self.MEDIUM,
                "en-US",
                "https://example.invalid/v1/chat/completions",
                "key",
                "model",
                log_cb=(logs.append if logs is not None else None),
            )

    def test_budget_scales_with_content_length(self):
        self.assertEqual(summarizer._planner_budget(500), (0, 1))
        self.assertEqual(summarizer._planner_budget(1200), (1, 3))
        self.assertEqual(summarizer._planner_budget(4500), (1, 3))
        self.assertEqual(summarizer._planner_budget(4501), (2, 4))

    def test_planner_prompt_states_the_budget_and_skill_table(self):
        prompt = summarizer._visual_planner_prompt("id-ID", 2, 4)
        self.assertIn("between 2 and 4 diagrams", prompt)
        self.assertIn("architecture", prompt)
        self.assertIn("sequence", prompt)
        self.assertIn("Bahasa Indonesia", prompt)

    def test_valid_plan_is_parsed_and_normalised(self):
        raw = (
            "Here you go:\n```json\n"
            '[{"section": "  Data flow ", "skill": "Data Pipeline", '
            '"title": "Pipeline", "reason": "sources to sinks"}]\n```'
        )
        plan = self._plan(raw, content=self.LONG)
        self.assertEqual(len(plan), 1)
        self.assertEqual(plan[0]["section"], "Data flow")
        self.assertEqual(plan[0]["skill"], "dp_integration")
        self.assertEqual(plan[0]["title"], "Pipeline")

    def test_empty_array_means_no_diagram(self):
        self.assertEqual(self._plan("[]", content=self.SHORT), [])

    def test_invalid_json_falls_back_to_the_default_diagram(self):
        logs: list[str] = []
        plan = self._plan("I could not decide, sorry.", logs=logs)
        self.assertEqual(plan, [dict(item) for item in summarizer.DEFAULT_DIAGRAM_PLAN])
        self.assertTrue(any("invalid JSON" in line for line in logs))

    def test_unknown_skills_only_also_falls_back(self):
        raw = '[{"section": "X", "skill": "not_a_skill", "title": "Y"}]'
        plan = self._plan(raw)
        self.assertEqual(plan, [dict(item) for item in summarizer.DEFAULT_DIAGRAM_PLAN])

    def test_planner_failure_never_breaks_the_summary(self):
        logs: list[str] = []
        plan = self._plan(
            None, logs=logs, side_effect=summarizer.ProviderError("provider down")
        )
        self.assertEqual(plan, [dict(item) for item in summarizer.DEFAULT_DIAGRAM_PLAN])
        self.assertTrue(any("[WARN] Visual planner unavailable" in line for line in logs))

    def test_plan_is_truncated_to_the_length_budget(self):
        raw = (
            "["
            + ",".join(
                f'{{"section": "S{i}", "skill": "flowchart", "title": "T{i}"}}'
                for i in range(6)
            )
            + "]"
        )
        self.assertEqual(len(self._plan(raw, content=self.LONG)), 4)
        self.assertEqual(len(self._plan(raw, content=self.SHORT)), 1)

    def test_planner_cancellation_propagates(self):
        with self.assertRaises(summarizer._Cancelled):
            self._plan(None, side_effect=summarizer._Cancelled("stop"))

    def test_planner_is_opt_in_for_library_callers(self):
        """Direct callers keep the legacy single-call pattern."""
        calls: list[dict] = []

        def fake(*args, **kwargs):
            calls.append(kwargs.get("json") or {})
            return _FakeResponse("Summary body")

        with patch.object(summarizer.requests, "post", side_effect=fake):
            with tempfile.TemporaryDirectory() as name:
                root = Path(name) / "Output"
                source = _write_transcript(root)
                config = _config(root)
                result = summarizer.summarize_file(
                    source, config, preset_key="exhaustive"
                )
                self.assertEqual(result.status, "success")
                self.assertEqual(len(calls), 1)
                system = calls[0]["messages"][0]["content"]
                self.assertNotIn("VISUAL PLAN (apply on top", system)
                self.assertNotIn("### SKILL:", system)


# ---------------------------------------------------------------------------
# 4 — Mermaid parser
# ---------------------------------------------------------------------------


class MermaidParserTests(unittest.TestCase):
    def test_td_shapes_labels_and_focal(self):
        diagram = mermaid_to_flowchart.parse_mermaid_flowchart(FLOWCHART_SRC, title="Ingest")
        self.assertIsNotNone(diagram)
        self.assertEqual(diagram["direction"], "TD")
        self.assertEqual(diagram["title"], "Ingest")
        kinds = {node["id"]: node["kind"] for node in diagram["nodes"]}
        self.assertEqual(kinds["A"], "start_end")
        self.assertEqual(kinds["B"], "step")
        self.assertEqual(kinds["C"], "decision")
        self.assertEqual(kinds["D"], "store")
        self.assertEqual(kinds["E"], "external")
        self.assertEqual([n["id"] for n in diagram["nodes"] if n.get("focal")], ["D"])
        labels = {(e["from"], e["to"]): e.get("label") for e in diagram["edges"]}
        self.assertEqual(labels[("C", "D")], "YES")
        self.assertEqual(labels[("C", "E")], "NO")

    def test_lr_inline_labels_dashed_and_emphasis(self):
        source = """graph LR
  S[Source] -- Normalise --> T(Transform)
  T -.-> R[Retry]
  T ==> W[Warehouse]"""
        diagram = mermaid_to_flowchart.parse_mermaid_flowchart(source)
        self.assertEqual(diagram["direction"], "LR")
        edges = {(e["from"], e["to"]): e for e in diagram["edges"]}
        self.assertEqual(edges[("S", "T")]["label"], "NORMALISE")
        self.assertEqual(edges[("T", "R")]["style"], "dashed")
        self.assertTrue(edges[("T", "W")]["emphasis"])

    def test_br_splits_label_and_sublabel(self):
        source = 'flowchart TD\n  A["Build image<br/>tag every release"] --> B["Ship"]'
        diagram = mermaid_to_flowchart.parse_mermaid_flowchart(source)
        node = diagram["nodes"][0]
        self.assertEqual(node["label"], "Build image")
        self.assertEqual(node["sublabel"], "tag every release")

    def test_subgraphs_become_groups(self):
        diagram = mermaid_to_flowchart.parse_mermaid_flowchart(ARCHITECTURE_SRC)
        groups = {group["id"]: group for group in diagram["groups"]}
        self.assertEqual(set(groups), {"edge", "core", "ext"})
        self.assertEqual(groups["core"]["title"], "Core Platform")
        self.assertEqual(groups["core"]["nodes"], ["C", "D"])

    def test_init_directive_and_comments_are_stripped(self):
        source = """%%{init: {'theme': 'base', 'flowchart': {'curve': 'basis'}}}%%
%% a plain comment
%% editorial: swimlane
flowchart LR
  A --> B"""
        body, directive, _title = mermaid_to_flowchart.strip_mermaid_decorations(source)
        self.assertEqual(directive, "swimlane")
        self.assertNotIn("%%{init", body)
        self.assertNotIn("plain comment", body)
        diagram = mermaid_to_flowchart.parse_mermaid_flowchart(source)
        self.assertEqual([n["id"] for n in diagram["nodes"]], ["A", "B"])

    def test_ten_to_twelve_nodes_are_kept_without_splitting(self):
        source = "flowchart TD\n" + "\n".join(
            f"N{i}[Step {i}] --> N{i + 1}[Step {i + 1}]" for i in range(11)
        )
        diagram = mermaid_to_flowchart.parse_mermaid_flowchart(source)
        self.assertEqual(len(diagram["nodes"]), 12)
        self.assertEqual(len(diagram["edges"]), 11)

    def test_more_than_twelve_nodes_returns_none(self):
        source = "flowchart TD\n" + "\n".join(
            f"N{i} --> N{i + 1}" for i in range(12)
        )
        self.assertIsNone(mermaid_to_flowchart.parse_mermaid_flowchart(source))

    def test_unsupported_diagram_types_return_none(self):
        for source in (
            "sequenceDiagram\n  Alice->>Bob: Hello",
            "gantt\n  title Plan\n  section A\n  Task :a1, 2024-01-01, 3d",
            "classDiagram\n  A <|-- B",
            "erDiagram\n  A ||--o{ B : has",
            "not a diagram at all",
            "",
        ):
            with self.subTest(source=source[:24]):
                self.assertIsNone(mermaid_to_flowchart.parse_mermaid_flowchart(source))

    def test_dedicated_preset_limits_are_untouched(self):
        self.assertEqual(flowchart_spec.MAX_NODES, 9)
        self.assertEqual(flowchart_spec.MAX_DIAGRAMS, 2)


# ---------------------------------------------------------------------------
# 5 — dispatcher + Family 1 SVG rendering
# ---------------------------------------------------------------------------


class DispatcherTests(unittest.TestCase):
    def test_directive_wins_over_the_header(self):
        self.assertEqual(
            diagram_dispatcher.detect_editorial_skill(SWIMLANE_SRC), "swimlane"
        )

    def test_inference_maps_mermaid_headers(self):
        cases = {
            "flowchart TD\n A-->B": "flowchart",
            "graph LR\n A-->B": "flowchart",
            "sequenceDiagram\n A->>B: hi": "sequence",
            "stateDiagram-v2\n [*] --> A": "state_machine",
            "erDiagram\n A ||--o{ B : has": "er_schema",
            "quadrantChart\n quadrant-1 A": "quadrant",
        }
        for source, expected in cases.items():
            with self.subTest(source=source.splitlines()[0]):
                self.assertEqual(
                    diagram_dispatcher.detect_editorial_skill(source), expected
                )

    def test_inference_can_be_disabled_for_export_paths(self):
        self.assertIsNone(
            diagram_dispatcher.detect_editorial_skill(
                "flowchart TD\n A-->B", infer=False
            )
        )
        self.assertEqual(
            diagram_dispatcher.detect_editorial_skill(FLOWCHART_SRC, infer=False),
            "flowchart",
        )

    def test_unknown_and_gantt_headers_have_no_skill(self):
        self.assertIsNone(diagram_dispatcher.detect_editorial_skill("gantt\n title X"))
        self.assertIsNone(diagram_dispatcher.detect_editorial_skill("pie\n \"A\": 1"))


class FamilyOneSvgTests(unittest.TestCase):
    def test_all_six_skills_render_in_both_themes(self):
        for skill_id, source in SKILL_SOURCES.items():
            for theme, paper, accent in (
                ("light", "#f5f5f5", "#bf4520"),
                ("dark", "#1b1917", "#d97757"),
            ):
                with self.subTest(skill=skill_id, theme=theme):
                    payload = diagram_dispatcher.render_mermaid_editorial_svg(
                        source, theme, "Probe"
                    )
                    self.assertIsNotNone(payload)
                    self.assertEqual(payload["skill"], skill_id)
                    self.assertGreater(payload["width"], 0)
                    self.assertGreater(payload["height"], 0)
                    svg = payload["svg"]
                    self.assertTrue(svg.startswith("<svg"))
                    self.assertIn(paper, svg)
                    self.assertNotIn("<script", svg)
                    self.assertNotIn("<foreignObject", svg)
                    self.assertNotIn("<marker", svg)
                    self.assertNotIn("dominant-baseline", svg)
                    self.assertNotIn("http://", svg.replace(
                        'xmlns="http://www.w3.org/2000/svg"', ""
                    ))
                    ET.fromstring(svg)  # valid XML
                    if skill_id in ("architecture", "swimlane", "dp_integration"):
                        self.assertIn("-groups", svg)

    def test_focal_accent_is_used_by_flowchart_and_procedure_chart(self):
        for skill_id in ("flowchart", "procedure_chart"):
            payload = diagram_dispatcher.render_mermaid_editorial_svg(
                SKILL_SOURCES[skill_id], "light"
            )
            self.assertIn("#bf4520", payload["svg"])

    def test_process_strip_is_left_to_right_and_numbered(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(
            PROCESS_SRC, "light", "Stages"
        )
        self.assertEqual(payload["direction"], "LR")
        svg = payload["svg"]
        for ordinal in ("01", "02", "03", "04", "05"):
            self.assertIn(f">{ordinal}</text>", svg)

    def test_procedure_chart_is_top_down_and_numbered(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(
            PROCEDURE_SRC, "light", "Runbook"
        )
        self.assertEqual(payload["direction"], "TD")
        self.assertIn(">01</text>", payload["svg"])

    def test_unparseable_or_unsupported_sources_return_none(self):
        self.assertIsNone(
            diagram_dispatcher.render_mermaid_editorial_svg(
                "gantt\n  title Plan\n  section A\n  Task :a1, 2024-01-01, 3d"
            )
        )
        self.assertIsNone(
            diagram_dispatcher.render_mermaid_editorial_svg("flowchart TD\n  A-->")
        )
        self.assertIsNone(diagram_dispatcher.render_mermaid_editorial_svg(""))

    def test_svg_converts_to_vector_pdf_with_zero_images(self):
        payload = diagram_dispatcher.render_mermaid_editorial_svg(
            ARCHITECTURE_SRC, "light", "Zones"
        )
        document = pymupdf.open(
            "pdf", pymupdf.open("svg", payload["svg"].encode("utf-8")).convert_to_pdf()
        )
        try:
            page = document[0]
            self.assertEqual(len(page.get_images(full=True)), 0)
            self.assertGreater(len(page.get_drawings()), 0)
            self.assertIn("Browser SDK", page.get_text())
        finally:
            document.close()


# ---------------------------------------------------------------------------
# 6 — end-to-end Exhaustive-style PDF
# ---------------------------------------------------------------------------

PDF_MARKDOWN = """# Summary: Building a Reliable Data Platform

- **Title:** Building a Reliable Data Platform
- **Channel:** Tech Talks
- **Date:** 2026-01-14
- **Preset:** Exhaustive Analyst [Exhaustive]

---

## 1. Executive Summary

The platform moves product events into a warehouse within five minutes and keeps
an audit trail.

## 2. Ingestion Path

Events land on the API before they are written to Postgres.

```mermaid
%% editorial: flowchart
flowchart TD
  A(["Client event"]) --> B["Validate"] --> C{"Valid?"}
  C -->|YES| D[("Event store")]
  C -->|NO| E[["Quarantine queue"]]
```

The quarantine queue is drained daily by the platform team.

## 3. Release Train

```mermaid
%% editorial: process
flowchart LR
  A(["Kickoff"]) --> B["Design"] --> C["Build"] --> D(["Ship"])
```

The release train leaves every Thursday and never waits.

## 4. Service Topology

```mermaid
%% editorial: architecture
flowchart TD
  subgraph edge [Client Edge]
    A["Browser SDK"] --> B["CDN"]
  end
  subgraph core [Core Platform]
    B --> C["Gateway"]
  end
```

Only the gateway crosses zone borders.
"""


class EditorialPdfTests(unittest.TestCase):
    def _export(self, markdown: str, *, name: str = "Probe [Exhaustive].md"):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        md_path = root / name
        md_path.write_text(markdown, encoding="utf-8")
        calls: list[str] = []

        def fetcher(source: str, **kwargs):
            calls.append(source)
            return PNG_BYTES

        with patch.object(pdf_exporter, "fetch_mermaid_png", side_effect=fetcher):
            result = pdf_exporter.export_markdown_to_pdf(md_path)
        return result, calls

    def test_exhaustive_markdown_exports_inline_vector_without_network(self):
        result, calls = self._export(PDF_MARKDOWN)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(calls, [], "editorial fences must never reach Mermaid")
        self.assertLess(result.pdf_path.stat().st_size, 500_000)

        document = pymupdf.open(str(result.pdf_path))
        try:
            self.assertGreaterEqual(document.page_count, 2)
            self.assertLessEqual(
                document.page_count, 4, "three diagrams must not become six pages"
            )
            total_images = sum(
                len(page.get_images(full=True)) for page in document
            )
            self.assertEqual(total_images, 0, "diagrams must stay vector")

            pages = [(page.get_text(), page) for page in document]
            for label in ("Client event", "Kickoff", "Browser SDK"):
                page_text, page = next(
                    ((text, page) for text, page in pages if label in text), (None, None)
                )
                self.assertIsNotNone(page, f"{label} is missing from the PDF")
                self.assertGreater(
                    len(page.get_drawings()), 0, "the diagram must be vector art"
                )
                self.assertEqual(len(page.get_images(full=True)), 0)
                self.assertGreater(
                    len(page_text), 200, "the diagram must share its page with prose"
                )
            self.assertNotIn(
                "FCANCHOR",
                "".join(text for text, _page in pages),
                "the reservation marker must be removed",
            )
        finally:
            document.close()

    def test_no_prose_is_lost_around_the_inline_slots(self):
        """Story clips content after a split-unsafe block; the table slot must not.

        Phrases avoid ``tf``/``ti``/``fi`` because MuPDF's text extraction maps
        those Carlito ligatures to non-obvious code points (a pre-existing
        extraction quirk, not a rendering problem).
        """
        result, _calls = self._export(PDF_MARKDOWN)
        self.assertTrue(result.ok, result.message)
        document = pymupdf.open(str(result.pdf_path))
        try:
            text = "".join(page.get_text() for page in document).replace("\n", " ")
            for sentence in (
                "product events into a warehouse",
                "Events land on the API",
                "drained daily by the",
                "release train leaves every",
                "Only the gateway crosses zone borders",
            ):
                self.assertIn(sentence, text)
        finally:
            document.close()

    def test_unimplemented_diagram_type_keeps_the_png_path(self):
        """Plain flowcharts and live families render as vector; only truly
        unsupported Mermaid types (gantt/gitGraph/journey/pie) keep the PNG."""
        legacy = PDF_MARKDOWN.replace(
            "```mermaid\n%% editorial: flowchart\nflowchart TD\n"
            '  A(["Client event"]) --> B["Validate"] --> C{"Valid?"}\n'
            '  C -->|YES| D[("Event store")]\n  C -->|NO| E[["Quarantine queue"]]\n'
            "```",
            "```mermaid\ngantt\n  title Plan\n  section A\n  Task :a1, 2024-01-01, 3d\n```",
        )
        self.assertIn("gantt", legacy)
        result, calls = self._export(legacy)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(len(calls), 1, "an unimplemented diagram type still uses Mermaid")
        document = pymupdf.open(str(result.pdf_path))
        try:
            total_images = sum(
                len(page.get_images(full=True)) for page in document
            )
            self.assertGreaterEqual(total_images, 1)
        finally:
            document.close()

    def test_malformed_editorial_fence_falls_back_to_mermaid(self):
        broken = PDF_MARKDOWN.replace(
            'flowchart TD\n  A(["Client event"]) --> B["Validate"] --> C{"Valid?"}\n'
            '  C -->|YES| D[("Event store")]\n  C -->|NO| E[["Quarantine queue"]]',
            "flowchart TD\n  ??? ==> definitely not a diagram",
        )
        self.assertNotEqual(broken, PDF_MARKDOWN)
        result, calls = self._export(broken)
        self.assertTrue(result.ok, result.message)
        # Only the unparseable fence falls back; the other two stay editorial.
        self.assertEqual(len(calls), 1)


# ---------------------------------------------------------------------------
# 7 — bridge endpoint
# ---------------------------------------------------------------------------


class BridgeEditorialTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.bridge = ui_bridge.UiBridge(config={"output_dir": temporary.name})

    def test_supported_family_one_returns_theme_specific_svg(self):
        response = self.bridge.render_mermaid_editorial(FLOWCHART_SRC, "dark", "Ingest")
        self.assertTrue(response["ok"], response.get("error"))
        data = response["data"]
        self.assertTrue(data["supported"])
        self.assertEqual(data["skill"], "flowchart")
        self.assertEqual(data["title"], "Ingest")
        self.assertIn("#1b1917", data["svg"])
        self.assertGreater(data["width"], 0)

    def test_unsupported_diagram_type_returns_supported_false(self):
        response = self.bridge.render_mermaid_editorial(
            "gantt\n  title Plan\n  section A\n  Task :a1, 2024-01-01, 3d", "light"
        )
        self.assertTrue(response["ok"], response.get("error"))
        data = response["data"]
        self.assertFalse(data["supported"])
        self.assertEqual(data["svg"], "")
        self.assertEqual(data["width"], 0)

    def test_plain_text_is_not_an_error(self):
        response = self.bridge.render_mermaid_editorial("just words", "light")
        self.assertTrue(response["ok"])
        self.assertFalse(response["data"]["supported"])


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _config(root: Path) -> dict:
    import config_manager

    config = dict(config_manager.DEFAULT_CONFIG)
    config.update(
        {
            "output_dir": str(root),
            "ai_api_key": "test-key",
            "ai_active_model": "gpt-4o-mini",
            "ai_chunk_char_limit": 80000,
            "ai_overwrite_existing": True,
        }
    )
    return config


def _write_transcript(root: Path) -> Path:
    path = root / "Chan" / "Transcript" / "2024-01-02 - Sample.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        'title: "Sample Video"\n'
        "channel: Chan\n"
        "upload_date: 2024-01-02\n"
        "language: en-US\n"
        "video_id: abcdefghijk\n"
        "---\n\n"
        "## Transcript\n\n**[00:00](https://youtu.be/abcdefghijk?t=0)**\n\n"
        "The platform ingests events and publishes them to a warehouse.\n",
        encoding="utf-8",
    )
    return path


if __name__ == "__main__":
    unittest.main()
