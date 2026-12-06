"""v1.5.0 Phase 2 - batch editorial rendering and the summary bundle writer."""

from __future__ import annotations

import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

SRC = Path(__file__).resolve().parents[1] / "src"
TESTS = Path(__file__).resolve().parent
for _path in (SRC, TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import config_manager  # noqa: E402
import exporters  # noqa: E402
import ui_bridge  # noqa: E402
from test_diagram_suite_p3 import GALLERY  # noqa: E402

SOURCE_URL = "https://www.youtube.com/watch?v=abcdefghijk"

BUNDLE_MD = f"""# Summary: Bundle Test

- **Title:** Bundle Test
- **Channel:** ChannelA
- **Date:** 2026-12-07
- **Source URL:** {SOURCE_URL}
- **Preset:** Exhaustive Analyst [Exhaustive]

---

## Overview

Some prose before the diagram.

```mermaid
%% editorial: architecture
flowchart TD
  subgraph edge [Edge]
    A["Browser"] --> B["CDN"]
  end
  subgraph core [Core]
    B --> C["API"]
  end
```

## Closing

Prose after the diagram.
"""


def wait_until(predicate, timeout: float = 5.0, interval: float = 0.02) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


class BatchEditorialRenderTests(unittest.TestCase):
    def setUp(self):
        self.bridge = ui_bridge.UiBridge(config=dict(config_manager.DEFAULT_CONFIG))

    def test_batch_preserves_order_and_never_raises_on_one_bad_fence(self):
        items = [
            {"id": "first", "source": GALLERY["architecture"]},
            {"id": "broken", "source": "```not even mermaid```"},
            {"id": "third", "source": GALLERY["quadrant"]},
            {"id": "unsupported", "source": "gantt\n  title A plan"},
        ]
        response = self.bridge.render_mermaid_editorial_batch(items, "light")
        self.assertTrue(response["ok"], response)
        results = response["data"]["results"]
        self.assertEqual([entry["id"] for entry in results], ["first", "broken", "third", "unsupported"])
        self.assertEqual(response["data"]["theme"], "light")
        self.assertTrue(results[0]["supported"])
        self.assertEqual(results[0]["skill"], "architecture")
        self.assertTrue(results[0]["svg"].startswith("<svg"))
        for index in (1, 3):
            self.assertFalse(results[index]["supported"])
            self.assertEqual(results[index]["svg"], "")
        self.assertTrue(results[2]["supported"])
        self.assertEqual(results[2]["skill"], "quadrant")

    def test_ten_diagram_document_resolves_in_one_batch_call(self):
        skills = list(GALLERY)[:10]
        items = [
            {"id": f"d{index}", "source": GALLERY[skill]}
            for index, skill in enumerate(skills)
        ]
        with patch.object(
            ui_bridge.diagram_dispatcher,
            "render_mermaid_editorial_svg",
            wraps=ui_bridge.diagram_dispatcher.render_mermaid_editorial_svg,
        ) as render:
            response = self.bridge.render_mermaid_editorial_batch(items, "light")
        self.assertTrue(response["ok"], response)
        results = response["data"]["results"]
        self.assertEqual(len(results), 10)
        self.assertEqual([entry["id"] for entry in results], [item["id"] for item in items])
        self.assertTrue(all(entry["supported"] for entry in results))
        self.assertEqual(render.call_count, 10)

    def test_batch_accepts_empty_input_and_dark_theme(self):
        empty = self.bridge.render_mermaid_editorial_batch([], "dark")
        self.assertTrue(empty["ok"], empty)
        self.assertEqual(empty["data"]["results"], [])
        self.assertEqual(empty["data"]["theme"], "dark")

        response = self.bridge.render_mermaid_editorial_batch(
            [{"id": "a", "source": GALLERY["tree"]}], "dark"
        )
        self.assertTrue(response["ok"], response)
        svg = response["data"]["results"][0]["svg"]
        self.assertIn("#1b1917", svg)


class BundleWriterTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / "Output"
        self.summary_dir = self.output / "ChannelA" / "Summary"
        self.summary_dir.mkdir(parents=True)
        self.md = self.summary_dir / "2026-12-07 - Bundle Test [Exhaustive].md"
        self.md.write_text(BUNDLE_MD, encoding="utf-8")
        self.folder = self.summary_dir / "Bundle Test Bundle"

    def test_bundle_writes_md_html_pdf_into_one_folder(self):
        result = exporters.write_summary_bundle(
            self.md, self.folder, root=self.output
        )
        self.assertTrue(result["ok"], result)
        folder = Path(result["folder"])
        self.assertEqual(folder, self.folder.resolve())
        files = result["files"]
        for kind in ("md", "html", "pdf"):
            path = Path(files[kind])
            self.assertTrue(path.is_file(), (kind, files))
            self.assertEqual(path.parent, folder)
        self.assertTrue(Path(files["pdf"]).read_bytes().startswith(b"%PDF-"))
        html = Path(files["html"]).read_text(encoding="utf-8")
        self.assertEqual(html.count("<svg"), 2)  # one diagram, light + dark slot
        remainder = html.replace(SOURCE_URL, "")
        self.assertIsNone(re.search(r"https?://", remainder))
        # The PDF carries the same diagram as vector art, never a raster image.
        document = pymupdf.open(str(files["pdf"]))
        try:
            self.assertEqual(
                sum(len(page.get_images(full=True)) for page in document), 0
            )
            pdf_text = "".join(page.get_text() for page in document)
        finally:
            document.close()
        self.assertIn("Browser", pdf_text)
        # The source summary is never modified.
        self.assertEqual(self.md.read_text(encoding="utf-8"), BUNDLE_MD)

    def test_bundle_rejects_a_folder_outside_the_output_root(self):
        outside = self.root / "elsewhere"
        result = exporters.write_summary_bundle(self.md, outside, root=self.output)
        self.assertFalse(result["ok"], result)
        self.assertFalse(outside.exists())


class BundleBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / "Output"
        self.summary_dir = self.output / "ChannelA" / "Summary"
        self.summary_dir.mkdir(parents=True)
        self.md = self.summary_dir / "2026-12-07 - Bundle Test [Exhaustive].md"
        self.md.write_text(BUNDLE_MD, encoding="utf-8")
        self.events: list[tuple[str, dict]] = []
        self.bridge = ui_bridge.UiBridge(
            config={"output_dir": str(self.output)},
            emit=lambda kind, payload: self.events.append((kind, payload)),
        )

    def _done(self) -> bool:
        stages = [
            payload.get("stage") for kind, payload in self.events if kind == "job_state"
        ]
        return "done" in stages or "error" in stages

    def _stages(self) -> list[str]:
        return [payload.get("stage") for kind, payload in self.events if kind == "job_state"]

    def test_export_document_bundle_runs_async_and_reports_the_folder(self):
        response = self.bridge.export_document_bundle(str(self.md))
        self.assertTrue(response["ok"], response)
        expected = self.summary_dir / "2026-12-07 - Bundle Test [Exhaustive] Bundle"
        self.assertEqual(Path(response["data"]["folder"]), expected.resolve())
        self.assertTrue(wait_until(self._done, timeout=10.0), self.events)
        self.assertIsNone(self.bridge.job_controller.active_job)
        stages = self._stages()
        self.assertIn("exporting_bundle", stages)
        self.assertIn("done", stages)
        done = next(
            payload
            for kind, payload in self.events
            if kind == "job_state" and payload.get("stage") == "done"
        )
        self.assertEqual(done["result_dir"], str(expected.resolve()))
        for suffix in (".md", ".html", ".pdf"):
            self.assertTrue((expected / (self.md.stem + suffix)).is_file(), suffix)
        self.assertTrue(any(kind == "library_updated" for kind, _ in self.events))

    def test_export_document_bundle_rejects_outside_folders_and_sources(self):
        outside_folder = self.root / "elsewhere"
        denied = self.bridge.export_document_bundle(str(self.md), str(outside_folder))
        self.assertFalse(denied["ok"], denied)
        self.assertFalse(outside_folder.exists())
        self.assertIsNone(self.bridge.job_controller.active_job)

        outside_md = self.root / "outside.md"
        outside_md.write_text("# Outside\n", encoding="utf-8")
        denied_source = self.bridge.export_document_bundle(str(outside_md))
        self.assertFalse(denied_source["ok"], denied_source)
        self.assertIsNone(self.bridge.job_controller.active_job)


if __name__ == "__main__":
    unittest.main()
