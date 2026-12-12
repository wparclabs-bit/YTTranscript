"""M3 TDD: bridge render endpoint and SVG/HTML diagram export."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
TESTS = Path(__file__).resolve().parent
for path in (SRC, TESTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import exporters  # noqa: E402
import flowchart_spec as spec  # noqa: E402
import ui_bridge  # noqa: E402
from test_flowchart_geometry import BAHASA_LR, ENGLISH_TD  # noqa: E402


class FlowchartBridgeExportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        # Canonical long form: the CI temp root can be an 8.3 short path.
        self.root = Path(temporary.name).resolve()
        self.channel = "Probe Channel"
        self.summary_dir = self.root / self.channel / "Summary"
        self.summary_dir.mkdir(parents=True)
        self.md_path = self.summary_dir / "2026-12-04 - Probe Video [Flowchart].md"
        self.md_path.write_text(self._markdown([ENGLISH_TD, BAHASA_LR]), encoding="utf-8")
        self.bridge = ui_bridge.UiBridge(config={"output_dir": str(self.root)})

    @staticmethod
    def _markdown(diagrams, title: str = "Probe Video") -> str:
        return (
            f"# Summary: {title}\n\n"
            f"- **Title:** {title}\n"
            "- **Channel:** Probe Channel\n"
            "- **Date:** 2026-12-04\n"
            "- **Preset:** Editorial Flowchart [Flowchart]\n\n"
            "---\n\n"
            + spec.encode_flowchart_payload(diagrams)
            + "\n"
        )

    # -- render endpoint -----------------------------------------------------
    def test_render_endpoint_returns_theme_specific_svg(self):
        text = self.md_path.read_text(encoding="utf-8")
        light = self.bridge.render_flowchart(text, "light")
        self.assertTrue(light["ok"], light)
        self.assertEqual(len(light["data"]["diagrams"]), 2)
        light_svg = light["data"]["diagrams"][0]["svg"]
        self.assertIn("#f5f5f5", light_svg)  # light paper
        self.assertIn("#bf4520", light_svg)  # light accent
        self.assertNotIn("#1b1917", light_svg)

        dark = self.bridge.render_flowchart(text, "dark")
        self.assertTrue(dark["ok"], dark)
        dark_svg = dark["data"]["diagrams"][0]["svg"]
        self.assertIn("#1b1917", dark_svg)  # dark paper
        self.assertIn("#d97757", dark_svg)  # dark accent
        self.assertNotIn("#f5f5f5", dark_svg)

        for entry in light["data"]["diagrams"] + dark["data"]["diagrams"]:
            self.assertTrue(entry["svg"].startswith("<svg"))
            self.assertGreater(entry["width"], 0)
            self.assertGreater(entry["height"], 0)
            self.assertNotIn("<script", entry["svg"])
            self.assertTrue(entry["title"])

    def test_render_endpoint_handles_malformed_and_plain_text(self):
        malformed = self.bridge.render_flowchart(
            "```yt-flowchart-json\n{definitely not json\n```", "dark"
        )
        self.assertTrue(malformed["ok"], malformed)
        self.assertEqual(malformed["data"]["diagrams"], [])
        self.assertTrue(malformed["data"]["malformed"])

        plain = self.bridge.render_flowchart("Just a normal Markdown summary.", "light")
        self.assertTrue(plain["ok"], plain)
        self.assertEqual(plain["data"]["diagrams"], [])
        self.assertFalse(plain["data"]["malformed"])

    def test_history_loading_reports_flowchart_payloads(self):
        loaded = self.bridge.read_library_document(str(self.md_path))
        self.assertTrue(loaded["ok"], loaded)
        self.assertTrue(loaded["data"]["flowchart"])
        self.assertEqual(loaded["data"]["diagram_count"], 2)

    def test_hybrid_mermaid_markdown_is_detected_loaded_and_rendered(self):
        hybrid = self.summary_dir / "2026-12-04 - Hybrid Flow [Flowchart].md"
        hybrid.write_text(
            "# Summary: Hybrid Flow\n\n"
            "- **Title:** Hybrid Flow\n"
            "- **Channel:** Probe Channel\n"
            "- **Date:** 2026-12-04\n"
            "- **Preset:** Editorial Flowchart [Flowchart]\n\n"
            "---\n\n"
            + spec.flowchart_markdown([ENGLISH_TD], ["TD"])
            + "\n",
            encoding="utf-8",
        )
        self.assertEqual(list(self.summary_dir.glob("*.svg")), [])
        loaded = self.bridge.read_library_document(str(hybrid))
        self.assertTrue(loaded["ok"], loaded)
        self.assertTrue(loaded["data"]["flowchart"])
        self.assertEqual(loaded["data"]["diagram_count"], 1)

        rendered = self.bridge.render_flowchart(loaded["data"]["text"], "light")
        self.assertTrue(rendered["ok"], rendered)
        self.assertEqual(len(rendered["data"]["diagrams"]), 1)
        self.assertEqual(rendered["data"]["diagrams"][0]["title"],
                         "How a Transcript Becomes a Summary")

        exported = self.bridge.export_flowchart_svg(str(hybrid), "light")
        self.assertTrue(exported["ok"], exported)
        path = Path(exported["data"]["paths"][0])
        self.assertEqual(path.name, "2026-12-04 - Hybrid Flow [Diagram 1].svg")
        self.assertEqual(path.parent, self.summary_dir)
        self.assertTrue(path.read_text(encoding="utf-8").startswith("<svg"))

        html = self.bridge.export_flowchart_html(str(hybrid), "light")
        self.assertTrue(html["ok"], html)
        content = Path(html["data"]["path"]).read_text(encoding="utf-8")
        self.assertIn("<svg", content)
        self.assertNotIn("<script", content.lower())
        self.assertNotIn("src=", content)

    # -- SVG export ----------------------------------------------------------
    def test_svg_export_writes_one_file_per_diagram(self):
        result = self.bridge.export_flowchart_svg(str(self.md_path), "dark")
        self.assertTrue(result["ok"], result)
        paths = [Path(item) for item in result["data"]["paths"]]
        self.assertEqual(len(paths), 2)
        self.assertEqual(
            [path.name for path in paths],
            [
                "2026-12-04 - Probe Video [Diagram 1].svg",
                "2026-12-04 - Probe Video [Diagram 2].svg",
            ],
        )
        for path in paths:
            self.assertTrue(path.is_file())
            self.assertEqual(path.parent, self.summary_dir)
            content = path.read_text(encoding="utf-8")
            self.assertTrue(content.startswith("<svg"))
            self.assertIn("#1b1917", content)  # dark paper requested explicitly

    def test_svg_export_defaults_to_light_theme(self):
        result = self.bridge.export_flowchart_svg(str(self.md_path))
        self.assertTrue(result["ok"], result)
        content = Path(result["data"]["paths"][0]).read_text(encoding="utf-8")
        self.assertIn("#f5f5f5", content)

    def test_svg_export_keeps_long_titles_inside_the_path_budget(self):
        long_title = "Judul Ringkasan Yang Sangat Panjang " * 6
        self.md_path.write_text(
            self._markdown([BAHASA_LR], title=long_title.strip()), encoding="utf-8"
        )
        result = self.bridge.export_flowchart_svg(str(self.md_path))
        self.assertTrue(result["ok"], result)
        path = Path(result["data"]["paths"][0])
        self.assertTrue(path.is_file())
        self.assertLessEqual(len(str(path)), exporters.MAX_PATH_LEN)
        self.assertEqual(path.parent, self.summary_dir)

    def test_svg_export_neutralises_traversal_in_metadata(self):
        self.md_path.write_text(
            self._markdown([ENGLISH_TD], title="..\\..\\evil"), encoding="utf-8"
        )
        result = self.bridge.export_flowchart_svg(str(self.md_path))
        self.assertTrue(result["ok"], result)
        path = Path(result["data"]["paths"][0]).resolve()
        self.assertEqual(path.parent, self.summary_dir.resolve())
        self.assertTrue(path.is_file())

    def test_export_rejects_markdown_outside_the_output_folder(self):
        outside = self.root.parent / "outside-summary.md"
        outside.write_text(self._markdown([ENGLISH_TD]), encoding="utf-8")
        self.addCleanup(outside.unlink, missing_ok=True)
        for result in (
            self.bridge.export_flowchart_svg(str(outside)),
            self.bridge.export_flowchart_html(str(outside)),
        ):
            self.assertFalse(result["ok"], result)
            self.assertIn("outside", result["error"].lower())

    def test_export_rejects_documents_without_a_payload(self):
        plain = self.summary_dir / "2026-12-04 - Plain [Brief].md"
        plain.write_text("# Summary: Plain\n\nNo diagrams here.\n", encoding="utf-8")
        for result in (
            self.bridge.export_flowchart_svg(str(plain)),
            self.bridge.export_flowchart_html(str(plain)),
        ):
            self.assertFalse(result["ok"], result)
            self.assertIn("payload", result["error"].lower())

    # -- HTML export ---------------------------------------------------------
    def test_html_export_is_self_contained_and_offline(self):
        result = self.bridge.export_flowchart_html(str(self.md_path), "dark")
        self.assertTrue(result["ok"], result)
        path = Path(result["data"]["path"])
        self.assertEqual(path.name, "2026-12-04 - Probe Video [Diagram].html")
        self.assertEqual(path.parent, self.summary_dir)
        content = path.read_text(encoding="utf-8")
        self.assertTrue(content.startswith("<!DOCTYPE html>"))
        self.assertNotIn("<script", content.lower())
        self.assertNotIn("<link", content.lower())
        self.assertNotIn("src=", content)
        self.assertNotIn("@import", content)
        self.assertNotIn("https://", content)
        # The only http:// reference is the SVG XML namespace.
        self.assertEqual(
            content.count("http://"), content.count("http://www.w3.org/2000/svg")
        )
        self.assertIn("#1b1917", content)
        self.assertEqual(content.count("<figure class=\"fc-figure\">"), 2)


if __name__ == "__main__":
    unittest.main()
