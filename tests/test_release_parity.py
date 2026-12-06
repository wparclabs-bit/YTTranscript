"""v1.5.0 Phase 4 - one golden corpus through Studio, HTML and PDF."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf

SRC = Path(__file__).resolve().parents[1] / "src"
TESTS = Path(__file__).resolve().parent
for _path in (SRC, TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import config_manager  # noqa: E402
import html_exporter  # noqa: E402
import pdf_exporter  # noqa: E402
import ui_bridge  # noqa: E402
from test_diagram_suite_p3 import GALLERY  # noqa: E402

SOURCE_URL = "https://www.youtube.com/watch?v=abcdefghijk"
LEGACY = 'flowchart TD\n  LegacyOne["Legacy start"] --> LegacyTwo["Legacy end"]'
EXPECTED_DIAGRAMS = 19  # 18 skills + one legacy flowchart


def golden_markdown() -> str:
    header = (
        "# Summary: Golden Corpus\n\n"
        "- **Title:** Golden Corpus\n"
        "- **Channel:** Parity\n"
        "- **Date:** 2026-12-07\n"
        f"- **Source URL:** {SOURCE_URL}\n"
        "- **Preset:** Exhaustive Analyst [Exhaustive]\n\n"
        "---\n\n"
    )
    prose = (
        "## Plain prose\n\n"
        "A paragraph with **bold** text, *italics* and `inline code`.\n\n"
        "- first bullet\n"
        "- second bullet\n\n"
        "> A blockquote stays prose, not a diagram.\n\n"
    )
    diagrams = "\n\n".join(
        f"## {skill}\n\n```mermaid\n{source}\n```" for skill, source in GALLERY.items()
    )
    legacy = f"## Legacy flowchart\n\n```mermaid\n{LEGACY}\n```"
    return header + prose + diagrams + "\n\n" + legacy + "\n"


class GoldenCorpusParityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / "Output"
        self.summary_dir = self.output / "Parity" / "Summary"
        self.summary_dir.mkdir(parents=True)
        self.md = self.summary_dir / "2026-12-07 - Golden Corpus [Exhaustive].md"
        self.text = golden_markdown()
        self.md.write_text(self.text, encoding="utf-8")

    def test_studio_batch_resolves_every_golden_diagram(self):
        sources = re.findall(r"```mermaid[ \t]*\r?\n(.*?)```", self.text, re.DOTALL)
        self.assertEqual(len(sources), EXPECTED_DIAGRAMS)
        bridge = ui_bridge.UiBridge(config=dict(config_manager.DEFAULT_CONFIG))
        response = bridge.render_mermaid_editorial_batch(
            [{"id": str(index), "source": source} for index, source in enumerate(sources)],
            "light",
        )
        self.assertTrue(response["ok"], response)
        results = response["data"]["results"]
        self.assertEqual(len(results), EXPECTED_DIAGRAMS)
        self.assertEqual(
            sum(1 for entry in results if entry["supported"]), EXPECTED_DIAGRAMS
        )

    def test_html_export_has_the_same_diagram_count_and_no_external_assets(self):
        result = html_exporter.export_markdown_to_html(self.md, output_root=self.output)
        self.assertTrue(result.ok, result.message)
        html = Path(result.path).read_text(encoding="utf-8")
        self.assertEqual(html.count('class="diagram-light"'), EXPECTED_DIAGRAMS)
        self.assertEqual(html.count('class="diagram-dark"'), EXPECTED_DIAGRAMS)
        self.assertNotIn('class="mermaid-source"', html)
        self.assertNotIn("<link", html)
        self.assertNotIn("<script src", html)
        self.assertNotIn("<img", html)
        remainder = html.replace(SOURCE_URL, "")
        self.assertIsNone(re.search(r"https?://", remainder))

    def test_pdf_export_has_the_same_diagram_count_and_zero_raster_images(self):
        html, slots = pdf_exporter.build_html_document(
            self.text,
            self.md,
            pdf_exporter._font_archive(),
            editorial_mermaid=True,
        )
        self.assertIn("<html", html.lower())
        self.assertEqual(len(slots), EXPECTED_DIAGRAMS)

        result = pdf_exporter.export_markdown_to_pdf(self.md)
        self.assertTrue(result.ok, result.message)
        document = pymupdf.open(str(result.pdf_path))
        try:
            self.assertEqual(
                sum(len(page.get_images(full=True)) for page in document), 0
            )
            self.assertGreaterEqual(document.page_count, 1)
        finally:
            document.close()


if __name__ == "__main__":
    unittest.main()
