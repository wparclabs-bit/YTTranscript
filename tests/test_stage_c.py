"""Stage C tests — PDF exporter, offline assets and live Edge verification."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import pdf_exporter  # noqa: E402

VIDEO_ID = "demo123"


def _summary_markdown(*, mermaid: bool = True) -> str:
    diagram = """
```mermaid
flowchart LR
  A[Start] --> B{Valid?}
  B -- yes --> C[Summarize]
  B -- no --> D[Check transcript]
```
"""
    return f"""# Ringkasan: Video Demo

## Executive Summary

This video explains **workflow automation** with a steady 30% gain.
Sesi ini menjelaskan otomasi alur kerja dengan peningkatan 30%.

## Key Pillars

| Pillar | Metric | Timestamp |
|---|---|---|
| Setup | 5 menit | [02:15] |
| Result | 30% faster | [08:40] |

`code --flag value` and a normal paragraph.

![Thumbnail](../assets/{VIDEO_ID}.jpg)

{diagram if mermaid else ''}
"""


class EdgeDiscoveryTests(unittest.TestCase):
    def test_override_is_respected(self):
        fake = Path(tempfile.gettempdir()) / "ytc-fake-msedge.exe"
        fake.write_bytes(b"fake")
        self.addCleanup(fake.unlink, missing_ok=True)
        self.assertEqual(pdf_exporter.find_msedge(fake), fake)

    def test_missing_binary_returns_none(self):
        environment = {"ProgramFiles(x86)": "", "ProgramFiles": "", "LOCALAPPDATA": ""}
        with patch.dict(os.environ, environment, clear=False), \
             patch.object(pdf_exporter.shutil, "which", return_value=None):
            self.assertIsNone(pdf_exporter.find_msedge())


class HtmlRenderingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.assets = self.root / "assets"
        self.assets.mkdir(parents=True, exist_ok=True)
        summary_dir = self.root / "Summary"
        summary_dir.mkdir(parents=True, exist_ok=True)
        self.md_path = summary_dir / "summary.md"
        self.md_path.write_text(_summary_markdown(), encoding="utf-8")

    def test_render_html_fonts_styling_and_no_external_resources(self):
        html = pdf_exporter.render_summary_html(self.md_path)
        for token in (
            "<h1", "Executive Summary", "<table", "<code", "code --flag value",
            "Ringkasan", "menit", "[02:15]", "language-mermaid",
            "@font-face", "Host Grotesk", "Carlito", "JetBrains Mono",
            '"Segoe UI", "Microsoft YaHei", sans-serif', "@page",
            "break-inside", "max-width: 100%",
        ):
            self.assertIn(token, html)
        self.assertNotIn("Times New Roman", html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        self.assertIn("mermaid.min.js", html)

    def test_relative_thumbnail_rewrite_when_asset_exists_and_when_missing(self):
        thumbnail = self.assets / f"{VIDEO_ID}.jpg"
        thumbnail.write_bytes(
            b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
        )
        html = pdf_exporter.render_summary_html(self.md_path)
        self.assertIn(thumbnail.as_uri(), html)
        self.assertNotIn('src="../assets/', html)

        thumbnail.unlink()
        html_missing = pdf_exporter.render_summary_html(self.md_path)
        self.assertIn('src="../assets/', html_missing)

    def test_no_mermaid_script_when_no_diagram(self):
        self.md_path.write_text(_summary_markdown(mermaid=False), encoding="utf-8")
        html = pdf_exporter.render_summary_html(self.md_path)
        self.assertNotIn("mermaid.min.js", html)
        self.assertNotIn("language-mermaid", html)


class PdfExportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.assets = self.root / "assets"
        self.assets.mkdir(parents=True, exist_ok=True)
        (self.assets / f"{VIDEO_ID}.jpg").write_bytes(b"\xff\xd8\xff\xd9")
        self.summary_dir = self.root / "Summary"
        self.summary_dir.mkdir(parents=True, exist_ok=True)
        self.md_path = self.summary_dir / "summary.md"
        self.original = _summary_markdown()
        self.md_path.write_text(self.original, encoding="utf-8")
        self.pdf_path = self.summary_dir / "summary.pdf"
        self.fake_edge = Path(tempfile.gettempdir()) / "ytc-msedge.exe"
        self.fake_edge.write_bytes(b"fake")
        self.addCleanup(self.fake_edge.unlink, missing_ok=True)

    def _run_success(self, cmd, **kwargs):
        self.cmd = cmd
        self.kwargs = kwargs
        destination = next(
            arg.split("=", 1)[1] for arg in cmd if arg.startswith("--print-to-pdf=")
        )
        Path(destination).write_bytes(b"%PDF-1.4\n" + b"x" * 2048)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def test_export_passes_expected_flags_and_writes_pdf_atomically(self):
        logs: list[str] = []
        with patch.object(pdf_exporter, "find_msedge", return_value=self.fake_edge), \
             patch.object(pdf_exporter.subprocess, "run", side_effect=self._run_success):
            result = pdf_exporter.export_markdown_to_pdf(
                self.md_path, self.pdf_path, log_cb=logs.append
            )
        self.assertTrue(result.ok)
        self.assertEqual(result.pdf_path, self.pdf_path)
        self.assertEqual(logs, [])
        for token in (
            "--headless=new", "--disable-gpu", "--no-first-run",
            "--no-default-browser-check", "--allow-file-access-from-files",
            "--no-pdf-header-footer", "--virtual-time-budget=6000",
        ):
            self.assertIn(token, self.cmd)
        for prefix in ("--user-data-dir=", "--print-to-pdf="):
            self.assertTrue(any(arg.startswith(prefix) for arg in self.cmd), prefix)
        profile = next(a.split("=", 1)[1] for a in self.cmd if a.startswith("--user-data-dir="))
        self.assertFalse(Path(profile).exists())
        self.assertTrue(self.cmd[-1].startswith("file:///"))
        if sys.platform == "win32":
            self.assertEqual(
                self.kwargs["creationflags"], getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            )
        self.assertTrue(self.pdf_path.read_bytes().startswith(b"%PDF-"))
        self.assertEqual(self.md_path.read_text(encoding="utf-8"), self.original)

    def _assert_warn_result(self, result, logs, *, patch_target):
        self.assertFalse(result.ok)
        self.assertIsNone(result.pdf_path)
        self.assertTrue(result.message.startswith("[WARN]"), result.message)
        self.assertTrue(any(item.startswith("[WARN]") for item in logs), logs)
        self.assertFalse(self.pdf_path.exists())
        self.assertEqual(self.md_path.read_text(encoding="utf-8"), self.original)

    def test_warn_when_edge_missing(self):
        logs: list[str] = []
        with patch.object(pdf_exporter, "find_msedge", return_value=None), \
             patch.object(pdf_exporter.subprocess, "run") as run:
            result = pdf_exporter.export_markdown_to_pdf(
                self.md_path, self.pdf_path, log_cb=logs.append
            )
        self._assert_warn_result(result, logs, patch_target="missing")
        run.assert_not_called()

    def test_warn_when_edge_returns_nonzero(self):
        logs: list[str] = []

        def failing(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 1, "", "print failed")

        with patch.object(pdf_exporter, "find_msedge", return_value=self.fake_edge), \
             patch.object(pdf_exporter.subprocess, "run", side_effect=failing):
            result = pdf_exporter.export_markdown_to_pdf(
                self.md_path, self.pdf_path, log_cb=logs.append
            )
        self._assert_warn_result(result, logs, patch_target="rc")

    def test_warn_when_edge_times_out(self):
        logs: list[str] = []

        def slow(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, 1)

        with patch.object(pdf_exporter, "find_msedge", return_value=self.fake_edge), \
             patch.object(pdf_exporter.subprocess, "run", side_effect=slow):
            result = pdf_exporter.export_markdown_to_pdf(
                self.md_path, self.pdf_path, log_cb=logs.append, timeout=1
            )
        self._assert_warn_result(result, logs, patch_target="timeout")

    def test_warn_on_invalid_or_empty_pdf(self):
        for body in (b"", b"not a pdf"):
            logs: list[str] = []

            def invalid(cmd, **kwargs):
                destination = next(
                    a.split("=", 1)[1] for a in cmd if a.startswith("--print-to-pdf=")
                )
                Path(destination).write_bytes(body)
                return subprocess.CompletedProcess(cmd, 0, "", "")

            with patch.object(pdf_exporter, "find_msedge", return_value=self.fake_edge), \
                 patch.object(pdf_exporter.subprocess, "run", side_effect=invalid):
                result = pdf_exporter.export_markdown_to_pdf(
                    self.md_path, self.pdf_path, log_cb=logs.append
                )
            self._assert_warn_result(result, logs, patch_target="pdf")

    def test_warn_when_markdown_unreadable(self):
        logs: list[str] = []
        missing = self.summary_dir / "missing.md"
        with patch.object(pdf_exporter, "find_msedge", return_value=self.fake_edge), \
             patch.object(pdf_exporter.subprocess, "run") as run:
            result = pdf_exporter.export_markdown_to_pdf(missing, log_cb=logs.append)
        self.assertFalse(result.ok)
        self.assertTrue(result.message.startswith("[WARN]"))
        run.assert_not_called()


@unittest.skipUnless(pdf_exporter.find_msedge() is not None, "msedge.exe not found")
class LiveEdgeTests(unittest.TestCase):
    """Real Edge + offline Mermaid; skipped cleanly on machines without Edge."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        output = self.root / "Output" / "DemoChannel"
        self.summary_dir = output / "Summary"
        self.summary_dir.mkdir(parents=True, exist_ok=True)
        assets = output / "assets"
        assets.mkdir(parents=True, exist_ok=True)
        (assets / f"{VIDEO_ID}.jpg").write_bytes(
            __import__("base64").b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
                "z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="
            )
        )

    def _export(self, name: str, markdown_text: str) -> tuple[Path, Path, object]:
        md_path = self.summary_dir / name
        md_path.write_text(markdown_text, encoding="utf-8")
        work_dirs: list[Path] = []
        real_mkdtemp = pdf_exporter.tempfile.mkdtemp

        def tracking_mkdtemp(*args, **kwargs):
            path = real_mkdtemp(*args, **kwargs)
            work_dirs.append(Path(path))
            return path

        with patch.object(pdf_exporter.tempfile, "mkdtemp", side_effect=tracking_mkdtemp):
            result = pdf_exporter.export_markdown_to_pdf(md_path, timeout=90)
        self.assertTrue(work_dirs, "exporter did not create a temp profile")
        self.assertTrue(
            all(not path.exists() for path in work_dirs),
            "temporary Edge profile was not cleaned up",
        )
        self.assertEqual(md_path.read_text(encoding="utf-8"), markdown_text)
        self.assertTrue(result.ok, result.message)
        pdf_path = self.summary_dir / name.replace(".md", ".pdf")
        self.assertTrue(pdf_path.is_file())
        self.assertTrue(pdf_path.read_bytes().startswith(b"%PDF-"))
        self.assertGreater(pdf_path.stat().st_size, 15_000)
        return md_path, pdf_path, result

    def test_live_pdf_with_offline_mermaid_and_bilingual_content(self):
        md_path, pdf_path, _ = self._export(
            "2026-11-30 - Video Demo [Exhaustive].md", _summary_markdown()
        )
        html_path = self.summary_dir / "verify.html"
        html_path.write_text(pdf_exporter.render_summary_html(md_path), encoding="utf-8")
        profile = Path(tempfile.mkdtemp(prefix="ytc-dom-check-"))
        self.addCleanup(shutil.rmtree, profile, True)
        edge = pdf_exporter.find_msedge()
        command = [
            str(edge), "--headless=new", "--disable-gpu", "--no-first-run",
            "--allow-file-access-from-files", f"--user-data-dir={profile}",
            "--virtual-time-budget=6000", "--dump-dom", html_path.as_uri(),
        ]
        options = {"capture_output": True, "text": True, "encoding": "utf-8",
                   "errors": "replace", "timeout": 90}
        if sys.platform == "win32":
            options["creationflags"] = subprocess.CREATE_NO_WINDOW
        dom = subprocess.run(command, **options).stdout
        self.assertIn("<svg", dom, "Mermaid did not render an SVG")
        self.assertNotIn(
            '<pre><code class="language-mermaid">', dom,
            "raw Mermaid code block survived rendering",
        )
        self.assertGreater(pdf_path.stat().st_size, 15_000)

    def test_broken_mermaid_still_produces_valid_pdf(self):
        broken = _summary_markdown(mermaid=False) + """
```mermaid
not valid syntax >>>
```
"""
        _, _, result = self._export("2026-11-30 - Broken Diagram [Brief].md", broken)
        self.assertTrue(result.ok, result.message)


if __name__ == "__main__":
    unittest.main()
