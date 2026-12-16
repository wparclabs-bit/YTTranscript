"""Light tests for scripts/build_user_guide.py (Markdown -> HTML/PDF).

Every test works in a temporary folder with a tiny fixture guide, so the suite
never touches dist/ and stays fast.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def _load_builder():
    spec = importlib.util.spec_from_file_location(
        "build_user_guide", ROOT / "scripts" / "build_user_guide.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


builder = _load_builder()
sys.modules.setdefault("build_user_guide", builder)

IMAGE_LINK_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")

GUIDE_OUTPUTS = (
    "YTTranscript-User-Guide-EN.html",
    "YTTranscript-User-Guide-ID.html",
    "YTTranscript-User-Guide-EN.pdf",
    "YTTranscript-User-Guide-ID.pdf",
)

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


def _h2_titles(path: Path) -> list[str]:
    """H2 headings outside fenced code blocks."""
    titles = []
    in_fence = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence and line.startswith("## "):
            titles.append(line[3:].strip())
    return titles


class VersionResolutionTests(unittest.TestCase):
    def test_resolve_app_version_matches_ui_bridge(self) -> None:
        from ui_bridge import UiBridge  # noqa: PLC0415 - heavy module, import on demand

        self.assertEqual(builder.resolve_app_version(), UiBridge.VERSION)


class GuideSourceTests(unittest.TestCase):
    """Anti-drift: the shipped guides must stay complete and screenshot-true."""

    def test_both_guides_have_the_same_fourteen_chapters(self) -> None:
        english = _h2_titles(ROOT / "docs" / "USER_GUIDE.md")
        indonesian = _h2_titles(ROOT / "docs" / "USER_GUIDE.id.md")
        self.assertEqual(len(english), 14)
        self.assertEqual(len(english), len(indonesian))

    def test_every_screenshot_is_linked_and_every_png_is_used(self) -> None:
        pngs = {path.name for path in (ROOT / "docs" / "screenshots").glob("*.png")}
        self.assertTrue(pngs)
        used: set[str] = set()
        for guide in ("USER_GUIDE.md", "USER_GUIDE.id.md"):
            text = (ROOT / "docs" / guide).read_text(encoding="utf-8")
            links = IMAGE_LINK_RE.findall(text)
            self.assertTrue(links, f"{guide} has no screenshots")
            for link in links:
                self.assertTrue(link.startswith("screenshots/"), f"{guide}: not relative: {link}")
                path = (ROOT / "docs" / link).resolve()
                self.assertTrue(path.is_file(), f"{guide}: missing {link}")
                used.add(path.name)
        self.assertEqual(sorted(pngs - used), [])


def _load_packager():
    spec = importlib.util.spec_from_file_location(
        "package_portable", ROOT / "scripts" / "package_portable.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


packager = _load_packager()


class PortablePackagingTests(unittest.TestCase):
    """UserGuide/ is bundled into the portable folder and audited in the ZIP."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._saved = {
            name: getattr(packager, name)
            for name in ("ROOT", "DIST", "PORTABLE", "ARCHIVE")
        }
        packager.ROOT = self.root
        packager.DIST = self.root / "dist"
        packager.PORTABLE = packager.DIST / "YTTranscript"
        packager.ARCHIVE = packager.DIST / "YTTranscript-v1.13.0-Portable-win64.zip"
        self._seed_repo()
        self._seed_portable()

    def tearDown(self) -> None:
        for name, value in self._saved.items():
            setattr(packager, name, value)
        self._tmp.cleanup()

    def _seed_repo(self) -> None:
        (self.root / "bin").mkdir(parents=True)
        (self.root / "bin" / "yt-dlp.exe").write_bytes(b"yt-dlp")
        (self.root / "README.md").write_text("# YTTranscript\n", encoding="utf-8")
        fonts = self.root / "assets" / "fonts"
        fonts.mkdir(parents=True)
        for index in range(6):
            (fonts / f"font-{index}.ttf").write_bytes(b"font")

    def _seed_portable(self) -> None:
        studio = packager.PORTABLE / "_internal" / "frontend" / "dist"
        studio.mkdir(parents=True)
        (studio / "index.html").write_text("<html></html>", encoding="utf-8")
        (packager.PORTABLE / "YTTranscript.exe").write_bytes(b"exe")

    def _stub_build(self):
        calls: list[Path] = []

        def fake_build_all_guides(output_dir=None, **_kwargs):
            target = Path(output_dir or (self.root / "guide"))
            calls.append(target)
            target.mkdir(parents=True, exist_ok=True)
            written = []
            for name in GUIDE_OUTPUTS:
                path = target / name
                path.write_bytes(b"guide-content")
                written.append(path)
            return written

        fake_build_all_guides.calls = calls  # type: ignore[attr-defined]
        return fake_build_all_guides

    def _zip_entries(self) -> dict[str, bytes]:
        entries = {
            "YTTranscript/README.md": b"readme",
            "YTTranscript/YTTranscript.exe": b"exe",
            "YTTranscript/_internal/frontend/dist/index.html": b"<html></html>",
            "YTTranscript/_internal/shared/providers.json": b"{}",
            "YTTranscript/_internal/shared/models.json": b"{}",
        }
        for name in GUIDE_OUTPUTS:
            entries[f"YTTranscript/UserGuide/{name}"] = b"guide"
        return entries

    def _write_zip(self, entries: dict[str, bytes]) -> None:
        packager.ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(packager.ARCHIVE, "w") as bundle:
            for name, payload in entries.items():
                bundle.writestr(name, payload)

    def test_assemble_copies_the_four_guide_files(self) -> None:
        stub = self._stub_build()
        packager.build_all_guides = stub
        packager.assemble()

        guide_dir = packager.PORTABLE / "UserGuide"
        self.assertEqual(
            sorted(path.name for path in guide_dir.iterdir()), sorted(GUIDE_OUTPUTS)
        )
        for name in GUIDE_OUTPUTS:
            self.assertGreater((guide_dir / name).stat().st_size, 0)
        self.assertEqual(stub.calls, [packager.DIST / "guide"])

    def test_audit_accepts_a_complete_bundle(self) -> None:
        packager.build_all_guides = self._stub_build()
        packager.assemble()
        packager.audit()  # must not raise

    def test_audit_rejects_a_missing_guide_file(self) -> None:
        packager.build_all_guides = self._stub_build()
        packager.assemble()
        (packager.PORTABLE / "UserGuide" / GUIDE_OUTPUTS[0]).unlink()
        with self.assertRaises(AssertionError):
            packager.audit()

    def test_audit_rejects_an_empty_guide_file(self) -> None:
        packager.build_all_guides = self._stub_build()
        packager.assemble()
        (packager.PORTABLE / "UserGuide" / GUIDE_OUTPUTS[1]).write_bytes(b"")
        with self.assertRaises(AssertionError):
            packager.audit()

    def test_audit_zip_accepts_complete_guide_entries(self) -> None:
        self._write_zip(self._zip_entries())
        packager.audit_zip()  # must not raise

    def test_audit_zip_rejects_a_missing_guide_entry(self) -> None:
        entries = self._zip_entries()
        del entries[f"YTTranscript/UserGuide/{GUIDE_OUTPUTS[2]}"]
        self._write_zip(entries)
        with self.assertRaises(AssertionError):
            packager.audit_zip()

    def test_audit_zip_rejects_an_empty_guide_entry(self) -> None:
        entries = self._zip_entries()
        entries[f"YTTranscript/UserGuide/{GUIDE_OUTPUTS[3]}"] = b""
        self._write_zip(entries)
        with self.assertRaises(AssertionError):
            packager.audit_zip()


if __name__ == "__main__":
    unittest.main()
