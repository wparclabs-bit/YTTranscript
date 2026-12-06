"""v1.5.0 Phase 3 - diagram craft polish regressions (Light + Dark)."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import pymupdf

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import config_manager  # noqa: E402
import diagram_dispatcher  # noqa: E402
import html_exporter  # noqa: E402
import pdf_exporter  # noqa: E402
import ui_bridge  # noqa: E402

THEMES = ("light", "dark")

DENSE_QUADRANT = (
    "%% editorial: quadrant\n"
    "quadrantChart\n"
    "  title Dense Cluster\n"
    "  x-axis Low --> High\n"
    "  y-axis Low --> High\n"
    + "\n".join(f"  Cluster{i}: [0.52, 0.52]" for i in range(10))
)

STATE_BACK_EDGE = """%% editorial: state_machine
stateDiagram-v2
  [*] --> Draft
  Draft --> Review
  Review --> Approved
  Approved --> Published
  Published --> Draft : revise"""

SEQ_EIGHT = """%% editorial: sequence
sequenceDiagram
    participant U as User
    participant UI as Studio
    participant B as Bridge
    participant S as Summarizer
    participant L as LLM
    participant P as PDF
    participant X as HTML
    participant FS as Files
    U->>UI: Open document
    UI->>B: read document
    B->>FS: read markdown
    FS-->>B: text
    B-->>UI: markdown
    UI->>S: generate summary
    S->>L: chat completion
    L-->>S: summary
    S-->>UI: result
    UI->>P: export pdf
    P->>FS: write pdf
    UI->>X: export html
    X->>FS: write html"""

WIDE_DP = """%% editorial: dp_integration
flowchart LR
  subgraph ingest [Ingestion Layer]
    A[["Orders Database"]] --> B[["Payment Gateway"]]
    C[["Event Stream"]] --> B
    D[["Partner Feed"]] --> B
  end
  subgraph stream [Streaming Layer]
    B --> E[["Kafka Topic"]]
    E --> F[["Schema Registry"]]
    E --> G[["Stream Transform"]]
    E --> H[["Dead Letter Queue"]]
  end
  subgraph serve [Serving Layer]
    G --> I[("Analytics Warehouse")]
    G --> J[("Feature Store")]
    H --> K[("Replay Bucket")]
    F --> I
  end
  subgraph observe [Observability]
    I --> L[("Dashboard")]
    J --> L
    K --> L
  end"""

ER_LONG_VERB = """%% editorial: er_schema
erDiagram
  CUSTOMER ||--o{ ORDER : places_every_single_supported_order_on_the_platform
  ORDER ||--|{ LINE_ITEM : contains
  CUSTOMER {
    string id PK
    string email UK
    datetime created_at
    datetime updated_at
    string region
    string plan
    string status
    string source
    string notes
    string flags
    string tags
    string locale
  }"""

LONG_VERB = "places_every_single_supported_order_on_the_platform"


def render(source: str, theme: str) -> dict:
    payload = diagram_dispatcher.render_mermaid_editorial_svg(source, theme)
    assert payload is not None, (theme, source.splitlines()[0])
    return payload


def parse(svg: str) -> ET.Element:
    return ET.fromstring(svg)


def elements(root: ET.Element, suffix: str):
    return [element for element in root.iter() if element.tag.endswith(suffix)]


def texts(root: ET.Element) -> list[str]:
    return [(element.text or "") for element in elements(root, "text")]


def rects(root: ET.Element, rx: str | None = None):
    boxes = []
    for element in elements(root, "rect"):
        if rx is not None and element.get("rx") != rx:
            continue
        try:
            boxes.append(
                (
                    float(element.get("x", 0)),
                    float(element.get("y", 0)),
                    float(element.get("width", 0)),
                    float(element.get("height", 0)),
                )
            )
        except ValueError:
            continue
    return boxes


def overlaps(a, b, tolerance: float = 1.0) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return (
        ax + tolerance < bx + bw
        and bx + tolerance < ax + aw
        and ay + tolerance < by + bh
        and by + tolerance < ay + ah
    )


class QuadrantLabelTests(unittest.TestCase):
    def test_every_point_keeps_a_visible_label(self):
        for theme in THEMES:
            payload = render(DENSE_QUADRANT, theme)
            root = parse(payload["svg"])
            labels = texts(root)
            for index in range(10):
                self.assertIn(f"Cluster{index}", labels, theme)
            # Labels that could not sit beside their point get a leader line.
            leader_lines = [
                element
                for element in elements(root, "line")
                if element.get("stroke-width") == "0.6"
            ]
            self.assertGreater(len(leader_lines), 0, theme)


class StateGutterTests(unittest.TestCase):
    def test_back_edges_never_cross_a_state_card(self):
        for theme in THEMES:
            payload = render(STATE_BACK_EDGE, theme)
            root = parse(payload["svg"])
            cards = rects(root, rx="12")
            self.assertGreaterEqual(len(cards), 4, theme)
            for element in elements(root, "path"):
                path = element.get("d") or ""
                points = [
                    (float(x), float(y))
                    for x, y in re.findall(
                        r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)", path
                    )
                ]
                for (x0, y0), (x1, y1) in zip(points, points[1:]):
                    for step in range(1, 20):
                        t = step / 20.0
                        px = x0 + (x1 - x0) * t
                        py = y0 + (y1 - y0) * t
                        for card in cards:
                            cx, cy, cw, ch = card
                            self.assertFalse(
                                cx + 1.5 < px < cx + cw - 1.5
                                and cy + 1.5 < py < cy + ch - 1.5,
                                f"{theme}: edge crosses a state card at ({px:.1f}, {py:.1f})",
                            )


class GridlineContrastTests(unittest.TestCase):
    SOURCE = (
        "%% editorial: xy_chart\n"
        "xychart-beta\n"
        "  title Ticks\n"
        "  x-axis [Alpha, Beta, Gamma]\n"
        "  y-axis 0 --> 10\n"
        "  bar [3, 5, 8]"
    )

    def test_dark_gridlines_are_more_contrast(self):
        for theme, predicate in (
            ("light", lambda value: value == 0.35),
            ("dark", lambda value: 0.5 <= value <= 0.55),
        ):
            payload = render(self.SOURCE, theme)
            opacities = [
                float(value)
                for value in re.findall(r'opacity="([0-9.]+)"', payload["svg"])
            ]
            self.assertTrue(opacities, theme)
            self.assertTrue(all(predicate(value) for value in opacities), (theme, opacities))


class DensityFallbackTests(unittest.TestCase):
    def test_eight_participant_sequence_stays_compact(self):
        for theme in THEMES:
            payload = render(SEQ_EIGHT, theme)
            self.assertLessEqual(payload["width"], 840)
            root = parse(payload["svg"])
            header_cards = rects(root, rx="7")
            self.assertGreaterEqual(len(header_cards), 8, theme)
            for index, card in enumerate(header_cards):
                for other in header_cards[index + 1:]:
                    self.assertFalse(overlaps(card, other), (theme, card, other))
            labels = texts(root)
            for name in ("User", "Studio", "Bridge", "Summarizer", "LLM", "PDF", "HTML", "Files"):
                self.assertIn(name, labels, theme)

    def test_wide_grouped_pipeline_wraps_within_the_width_budget(self):
        for theme in THEMES:
            payload = render(WIDE_DP, theme)
            self.assertLessEqual(payload["width"], 840, theme)


class ErPolishTests(unittest.TestCase):
    def test_long_relationship_verb_stays_off_the_entity_cards(self):
        for theme in THEMES:
            payload = render(ER_LONG_VERB, theme)
            root = parse(payload["svg"])
            cards = rects(root, rx="6")
            pills = rects(root, rx="7.5")
            self.assertTrue(cards, theme)
            self.assertTrue(pills, theme)
            for pill in pills:
                for card in cards:
                    self.assertFalse(overlaps(pill, card), (theme, pill, card))
            # The verb is wrapped/ellipsized rather than emitted as one long run.
            labels = texts(root)
            self.assertFalse(any(LONG_VERB in label for label in labels), theme)
            self.assertTrue(
                any(label.upper().startswith("PLACES") for label in labels), theme
            )

    def test_attribute_cap_reports_the_exact_remainder(self):
        for total in (8, 9, 12):
            attributes = "\n".join(f"    string attr{index}" for index in range(total))
            source = (
                "%% editorial: er_schema\n"
                "erDiagram\n"
                "  ENTITY ||--o{ OTHER : has\n"
                f"  ENTITY {{\n{attributes}\n  }}\n"
                "  OTHER {\n    string id PK\n  }"
            )
            payload = render(source, "light")
            labels = texts(parse(payload["svg"]))
            expected = total - 7 if total > 8 else 0
            if expected:
                self.assertIn(f"+{expected} more", labels, total)
            else:
                self.assertFalse(any(label.startswith("+") for label in labels), total)


class CrossFormatPolishTests(unittest.TestCase):
    def test_polished_diagrams_survive_studio_html_and_pdf(self):
        sources = [DENSE_QUADRANT, STATE_BACK_EDGE, SEQ_EIGHT, WIDE_DP, ER_LONG_VERB]
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        output = root / "Output"
        summary_dir = output / "ChannelA" / "Summary"
        summary_dir.mkdir(parents=True)
        md_path = summary_dir / "2026-12-07 - Polish [Exhaustive].md"
        md_path.write_text(
            "# Summary: Polish\n\n"
            + "\n\n".join(
                f"## Diagram {index + 1}\n\n```mermaid\n{source}\n```"
                for index, source in enumerate(sources)
            )
            + "\n",
            encoding="utf-8",
        )

        # Studio: the batch seam reports every polished fence as supported.
        bridge = ui_bridge.UiBridge(config=dict(config_manager.DEFAULT_CONFIG))
        batch = bridge.render_mermaid_editorial_batch(
            [{"id": str(index), "source": source} for index, source in enumerate(sources)],
            "light",
        )
        self.assertTrue(batch["ok"], batch)
        self.assertTrue(all(entry["supported"] for entry in batch["data"]["results"]))

        # HTML: five diagrams, each with a Light and a Dark slot, no fallback.
        html_result = html_exporter.export_markdown_to_html(md_path, output_root=output)
        self.assertTrue(html_result.ok, html_result.message)
        html = Path(html_result.path).read_text(encoding="utf-8")
        self.assertEqual(html.count('class="diagram-light"'), 5)
        self.assertEqual(html.count('class="diagram-dark"'), 5)
        self.assertNotIn('class="mermaid-source"', html)

        # PDF: the same five diagrams stay vector (0 raster images).
        pdf_result = pdf_exporter.export_markdown_to_pdf(md_path)
        self.assertTrue(pdf_result.ok, pdf_result.message)
        document = pymupdf.open(str(pdf_result.pdf_path))
        try:
            self.assertEqual(
                sum(len(page.get_images(full=True)) for page in document), 0
            )
            self.assertGreaterEqual(document.page_count, 1)
        finally:
            document.close()


if __name__ == "__main__":
    unittest.main()
