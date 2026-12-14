"""Light tests for scripts/build_user_guide.py (Markdown -> HTML/PDF).

Every test works in a temporary folder with a tiny fixture guide, so the suite
never touches dist/ and stays fast.
"""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_builder():
    spec = importlib.util.spec_from_file_location(
        "build_user_guide", ROOT / "scripts" / "build_user_guide.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


builder = _load_builder()

FIXTURE_MD = """# Fixture Guide

[English](USER_GUIDE.md) | **Bahasa Indonesia (Aktif)**

Intro paragraph for the fixture.

**Daftar Isi**

1. [Bab Pertama](#1-bab-pertama)

---

## 1. Bab Pertama

Some text with a [link](#2-bab-kedua).

> **Tip:** Keep it short.

| Kolom A | Kolom B |
|---|---|
| 1 | 2 |

![Tangkapan layar kecil](screenshots/tiny.png)

## 2. Bab Kedua

More text in the second chapter.
"""


def _tiny_png() -> bytes:
    pix = builder.fitz.Pixmap(builder.fitz.csRGB, builder.fitz.IRect(0, 0, 160, 100), 0)
    pix.clear_with(200)
    return pix.tobytes("png")


class UserGuideBuilderTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "screenshots").mkdir()
        (self.root / "screenshots" / "tiny.png").write_bytes(_tiny_png())
        self.md = self.root / "guide.md"
        self.md.write_text(FIXTURE_MD, encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_strip_navigation_drops_title_switcher_and_contents(self) -> None:
        text = builder.strip_navigation(FIXTURE_MD)
        self.assertNotIn("# Fixture Guide", text)
        self.assertNotIn("(Aktif)", text)
        self.assertNotIn("**Daftar Isi**", text)
        self.assertIn("## 1. Bab Pertama", text)
        self.assertIn("Intro paragraph for the fixture.", text)

    def test_markdown_to_html_keeps_headings_tables_and_callouts(self) -> None:
        body = builder.markdown_to_html(builder.strip_navigation(FIXTURE_MD))
        self.assertIn('<h2 id="1-bab-pertama">', body)
        self.assertIn("<table>", body)
        self.assertIn("<blockquote>", body)

        body = builder.classify_callouts(body)
        self.assertIn("callout callout-tip", body)

    def test_build_html_embeds_screenshot_and_generates_sidebar(self) -> None:
        out = builder.build_html(self.md, self.root / "out" / "guide.html", "id")
        text = out.read_text(encoding="utf-8")

        self.assertEqual(text.count("data:image/png;base64,"), 1)
        self.assertNotIn('src="screenshots/', text)
        self.assertIn('class="toc-link toc-h2"', text)
        self.assertIn("callout-tip", text)
        self.assertIn('lang="id"', text)
        self.assertIn('id="lightbox"', text)
        self.assertNotIn("__TOC__", text)

    def test_build_pdf_has_cover_toc_and_content_pages(self) -> None:
        out = builder.build_pdf(self.md, self.root / "out" / "guide.pdf", "en")
        data = out.read_bytes()
        self.assertTrue(data.startswith(b"%PDF-"))
        self.assertGreater(len(data), 10_000)

        doc = builder.fitz.open(out)
        try:
            self.assertGreaterEqual(doc.page_count, 3)
            self.assertIn("YTTranscript User Guide", doc[0].get_text())
            self.assertIn("Contents", doc[1].get_text())
            self.assertIn("Page 1 /", doc[1].get_text())

            content = "\n".join(
                doc[index].get_text() for index in range(2, doc.page_count)
            )
            self.assertIn("Intro paragraph for the fixture.", content)
            self.assertIn("Bab Pertama", content)
            self.assertIn("More text in the second chapter.", content)
            for ligature in ("\ufb00", "\ufb01", "\ufb02", "\ufb03", "\ufb04"):
                self.assertNotIn(ligature, content, "PDF text must extract as plain letters")
            self.assertIn(f"Page {doc.page_count - 1} / {doc.page_count - 1}",
                          doc[doc.page_count - 1].get_text())

            content_images = sum(
                len(doc[index].get_images()) for index in range(2, doc.page_count)
            )
            self.assertGreaterEqual(content_images, 1)
        finally:
            doc.close()


if __name__ == "__main__":
    unittest.main()
