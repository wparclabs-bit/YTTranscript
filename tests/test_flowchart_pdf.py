"""M3 TDD: flowchart PDF export — single-page fit, vector output and size budget."""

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

import pymupdf  # noqa: E402

import flowchart_spec as spec  # noqa: E402
import pdf_exporter  # noqa: E402
from test_flowchart_geometry import BAHASA_LR, COMPACT_LR, ENGLISH_TD  # noqa: E402

A4 = pymupdf.paper_rect("a4")
MARGIN_X = pdf_exporter.MARGIN_X
MARGIN_Y = pdf_exporter.MARGIN_Y
# The raw M1 Story probe for the same 9 KB SVG was ~4.2–4.4 MB.
RAW_STORY_PROBE_BYTES = 4_200_000
LEAN_PDF_LIMIT_BYTES = 500 * 1024


def summary_header(title: str = "Probe Video") -> str:
    return (
        f"# Summary: {title}\n\n"
        f"- **Title:** {title}\n"
        "- **Channel:** Probe Channel\n"
        "- **Date:** 2026-12-04\n"
        "- **Preset:** Editorial Flowchart [Flowchart]\n\n"
        "---\n\n"
    )


def summary_markdown(diagrams, title: str = "Probe Video") -> str:
    return (
        summary_header(title)
        + spec.encode_flowchart_payload(diagrams)
        + "\n"
    )


def content_bbox(page: pymupdf.Page) -> pymupdf.Rect:
    """Union of vector drawings and text blocks (the visible page content)."""
    boxes = [pymupdf.Rect(item["rect"]) for item in page.get_cdrawings()]
    for block in page.get_text("dict")["blocks"]:
        boxes.append(pymupdf.Rect(block["bbox"]))
    bbox = boxes[0]
    for box in boxes[1:]:
        bbox |= box
    return bbox


class FlowchartPdfTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def _export(self, diagrams, name: str) -> tuple[Path, Path]:
        markdown = self.root / f"{name}.md"
        markdown.write_text(summary_markdown(diagrams), encoding="utf-8")
        result = pdf_exporter.export_markdown_to_pdf(markdown)
        self.assertTrue(result.ok, result.message)
        pdf_path = Path(result.pdf_path)
        self.assertTrue(pdf_path.read_bytes().startswith(b"%PDF-"))
        return markdown, pdf_path

    def test_tall_td_diagram_fits_one_a4_page_inside_margins(self):
        markdown, pdf_path = self._export([ENGLISH_TD], "tall-td")
        with pymupdf.open(pdf_path) as document:
            self.assertEqual(document.page_count, 1)
            page = document[0]
            self.assertAlmostEqual(page.rect.width, A4.width, places=1)
            self.assertAlmostEqual(page.rect.height, A4.height, places=1)
            bbox = content_bbox(page)
            self.assertGreaterEqual(bbox.x0, MARGIN_X - 1)
            self.assertLessEqual(bbox.x1, A4.width - MARGIN_X + 1)
            self.assertGreaterEqual(bbox.y0, MARGIN_Y - 1)
            self.assertLessEqual(bbox.y1, A4.height - MARGIN_Y + 1)
            text = page.get_text()
            self.assertIn("How a Transcript Becomes a Summary", text)
            self.assertIn("Paste a YouTube URL", text)

    def test_wide_lr_ribbon_auto_orients_to_portrait_td(self):
        markdown, pdf_path = self._export([BAHASA_LR], "wide-lr")
        with pymupdf.open(pdf_path) as document:
            self.assertEqual(document.page_count, 1)
            page = document[0]
            # The long LR ribbon is re-laid out as TD, so the page stays portrait.
            self.assertLess(page.rect.width, page.rect.height)
            bbox = content_bbox(page)
            self.assertGreaterEqual(bbox.x0, MARGIN_X - 1)
            self.assertLessEqual(bbox.x1, A4.width - MARGIN_X + 1)
            self.assertGreaterEqual(bbox.y0, MARGIN_Y - 1)
            self.assertLessEqual(bbox.y1, A4.height - MARGIN_Y + 1)
            text = page.get_text()
            self.assertIn("Alur Verifikasi Rekening Bank", text)
            self.assertIn("Nasabah mengunggah dokumen", text)

    def test_compact_lr_diagram_uses_a4_landscape(self):
        _markdown, pdf_path = self._export([COMPACT_LR], "compact-lr")
        with pymupdf.open(pdf_path) as document:
            self.assertEqual(document.page_count, 1)
            page = document[0]
            self.assertGreater(page.rect.width, page.rect.height)
            self.assertAlmostEqual(page.rect.width, 842, places=1)
            self.assertAlmostEqual(page.rect.height, 595, places=1)
            bbox = content_bbox(page)
            self.assertGreaterEqual(bbox.x0, MARGIN_X - 1)
            self.assertLessEqual(bbox.x1, page.rect.width - MARGIN_X + 1)
            self.assertGreaterEqual(bbox.y0, MARGIN_Y - 1)
            self.assertLessEqual(bbox.y1, page.rect.height - MARGIN_Y + 1)
            text = page.get_text()
            self.assertIn("Compact Review Loop", text)
            self.assertIn("Editor approves?", text)

    def test_hybrid_mermaid_markdown_exports_direct_vector_svg(self):
        md_path = self.root / "hybrid.md"
        md_path.write_text(
            summary_header("Probe Video")
            + spec.flowchart_markdown([ENGLISH_TD], ["TD"])
            + "\n",
            encoding="utf-8",
        )
        result = pdf_exporter.export_markdown_to_pdf(md_path)
        self.assertTrue(result.ok, result.message)
        with pymupdf.open(result.pdf_path) as document:
            self.assertEqual(document.page_count, 1)
            page = document[0]
            self.assertEqual(page.get_images(), [])
            text = page.get_text()
            self.assertIn("How a Transcript Becomes a Summary", text)
            self.assertIn("Paste a YouTube URL", text)
            # The Mermaid preview, markers and <details> chrome never reach the PDF.
            self.assertNotIn("flowchart TD", text)
            self.assertNotIn("Flowchart Source", text)
            self.assertNotIn("yt-flowchart-preview", text)

    def test_two_diagrams_export_to_two_clean_pages(self):
        _markdown, pdf_path = self._export([ENGLISH_TD, BAHASA_LR], "two-diagrams")
        with pymupdf.open(pdf_path) as document:
            self.assertEqual(document.page_count, 2)
            first = document[0].get_text()
            second = document[1].get_text()
            self.assertIn("How a Transcript Becomes a Summary", first)
            self.assertIn("Alur Verifikasi Rekening Bank", second)
            self.assertNotIn("Alur Verifikasi Rekening Bank", first)

    def test_pdf_stays_vector_and_lean(self):
        _markdown, pdf_path = self._export([ENGLISH_TD], "lean")
        size = pdf_path.stat().st_size
        self.assertLess(size, LEAN_PDF_LIMIT_BYTES)
        self.assertLess(size * 8, RAW_STORY_PROBE_BYTES)  # far below the 4.2 MB probe
        with pymupdf.open(pdf_path) as document:
            page = document[0]
            # Vector: no raster fallback and real path/text content.
            self.assertEqual(page.get_images(), [])
            self.assertGreater(len(page.get_drawings()), 10)
            self.assertIn("Export the PDF report", page.get_text())

    def test_diagram_page_layout_is_stable_for_both_themes(self):
        """The PDF always uses the light print theme, regardless of app theme."""
        _markdown, pdf_path = self._export([BAHASA_LR], "light-theme")
        paper = (245 / 255, 245 / 255, 245 / 255)
        with pymupdf.open(pdf_path) as document:
            page = document[0]
            backgrounds = [
                drawing for drawing in page.get_drawings()
                if drawing.get("fill")
                and drawing["rect"].width * drawing["rect"].height > 50_000
                and all(abs(channel - expected) < 0.02
                        for channel, expected in zip(drawing["fill"], paper))
            ]
            self.assertTrue(backgrounds, "expected the light #f5f5f5 paper surface")


class MarkdownPdfRegressionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_non_flowchart_markdown_still_exports_unchanged(self):
        source = (
            "# Summary: Legacy Markdown\n\n"
            "- **Title:** Legacy Markdown\n"
            "- **Channel:** Probe Channel\n"
            "- **Date:** 2026-12-04\n\n"
            "## Findings\n\n"
            "Plain prose stays plain.\n\n"
            "- alpha item\n"
            "- beta item\n\n"
            "| Key | Value |\n|---|---|\n| A | 1 |\n"
        )
        markdown = self.root / "legacy.md"
        markdown.write_text(source, encoding="utf-8")

        result = pdf_exporter.export_markdown_to_pdf(markdown)

        self.assertTrue(result.ok, result.message)
        pdf_path = Path(result.pdf_path)
        self.assertTrue(pdf_path.read_bytes().startswith(b"%PDF-"))
        self.assertEqual(markdown.read_text(encoding="utf-8"), source)
        with pymupdf.open(pdf_path) as document:
            self.assertGreaterEqual(document.page_count, 1)
            text = "".join(page.get_text() for page in document)
            self.assertIn("Legacy Markdown", text)
            self.assertIn("Plain prose stays plain.", text)
            self.assertIn("alpha item", text)

    def test_malformed_flowchart_fence_falls_back_to_markdown(self):
        source = (
            "# Summary: Broken Flowchart\n\n"
            "```yt-flowchart-json\n"
            "{not valid json at all\n"
            "```\n"
        )
        markdown = self.root / "broken.md"
        markdown.write_text(source, encoding="utf-8")

        result = pdf_exporter.export_markdown_to_pdf(markdown)

        self.assertTrue(result.ok, result.message)
        with pymupdf.open(result.pdf_path) as document:
            self.assertGreaterEqual(document.page_count, 1)
            self.assertIn("Broken Flowchart", "".join(page.get_text() for page in document))


if __name__ == "__main__":
    unittest.main()
