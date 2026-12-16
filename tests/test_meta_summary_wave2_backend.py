"""v1.11 Wave 2 TDD: PDF frontmatter strip, export containment, batch ids, meta bridge."""

from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config_manager  # noqa: E402
import library_index  # noqa: E402
import meta_summarizer  # noqa: E402
import orchestration  # noqa: E402
import pdf_exporter  # noqa: E402
import summarizer  # noqa: E402
import ui_bridge  # noqa: E402

import pymupdf  # noqa: E402


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write_transcript(root: Path, channel: str, filename: str, *, title: str, video_id: str, body: str) -> Path:
    return write(
        root / channel / "Transcript" / filename,
        "---\n"
        f"title: {title}\n"
        f"channel: {channel}\n"
        f"published: 2026-01-10\n"
        f"url: https://youtu.be/{video_id}\n"
        f"video_id: {video_id}\n"
        "language: en\n"
        "---\n"
        f"# {title}\n\n{body}\n",
    )


def wait_until(predicate, timeout: float = 4.0, interval: float = 0.02) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


class PdfFrontmatterStripTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def test_leading_yaml_frontmatter_not_rendered_in_pdf(self):
        md = write(
            self.root / "_MetaSummaries" / "2026-01-12 - Meta Doc [Master Guide].md",
            "---\n"
            'title: "Meta Doc"\n'
            'source_type: "meta_summary"\n'
            'mode: "master_guide"\n'
            "source_count: 2\n"
            "sources:\n"
            '  - ref: "S1"\n'
            '    title: "Secret Internal Source"\n'
            "---\n"
            "# Meta Doc\n\n"
            "## Executive Summary\n\nBody unique zebra content here.\n\n"
            "## Source Index\n\n| S1 | Alpha | Chan | 2026-01-10 | youtube | https://youtu.be/abcdefghijk |\n",
        )
        result = pdf_exporter.export_markdown_to_pdf(md, editorial_mermaid=False)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(Path(result.pdf_path), md.with_suffix(".pdf"))
        doc = pymupdf.open(str(result.pdf_path))
        try:
            text = "\n".join(page.get_text() for page in doc)
        finally:
            doc.close()
        self.assertIn("zebra content", text)
        self.assertIn("Source Index", text)
        self.assertNotIn("meta_summary", text)
        self.assertNotIn("source_count", text)
        self.assertNotIn("Secret Internal Source", text)


class PdfFrontmatterStripUnitTests(unittest.TestCase):
    def test_strips_only_leading_closed_block(self):
        strip = pdf_exporter._strip_leading_frontmatter
        self.assertEqual(strip("---\ntitle: X\n---\n# Body\n"), "# Body\n")
        middle = "# Title\n\n---\n\nBody\n"
        self.assertEqual(strip(middle), middle)
        unclosed = "---\ntitle: X\n# Body\n"
        self.assertEqual(strip(unclosed), unclosed)
        self.assertEqual(
            strip("---\ntitle: X\n---\nIntro\n\n---\n\nMore\n"),
            "Intro\n\n---\n\nMore\n",
        )


class CreatedItemIdsHelperTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.config = {"output_dir": str(self.root)}
        body = " ".join(f"w{i}" for i in range(60))
        self.t1 = write_transcript(self.root, "ChanA", "2026-01-10 - Alpha.md", title="Alpha", video_id="abcdefghijk", body=body)
        self.s1 = write(self.root / "ChanA" / "Summary" / "2026-01-10 - Alpha [Exhaustive].md", "# Summary\n\nBody.\n")
        self.t2 = write_transcript(self.root, "ChanA", "2026-01-10 - Beta.md", title="Beta", video_id="lmnopqrstuv", body=body)

    def test_helper_dedupes_in_chronological_order(self):
        ids = orchestration.created_item_ids_for_paths(
            self.config, [self.t1, self.s1, self.t2, self.s1]
        )
        self.assertEqual(ids, ["abcdefghijk", "lmnopqrstuv"])

    def test_helper_empty_and_unknown_paths(self):
        self.assertEqual(orchestration.created_item_ids_for_paths(self.config, []), [])
        self.assertEqual(orchestration.created_item_ids_for_paths(self.config, [self.root / "nope.md"]), [])


class BridgeMetaTestBase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.output = self.root / "Output"
        self.output.mkdir()
        self.outside = write(self.root / "outside.md", "# Outside\n\nBody.\n")
        body_a = " ".join(f"alpha{i}" for i in range(80))
        body_b = " ".join(f"beta{i}" for i in range(80))
        write_transcript(self.output, "ChanA", "2026-01-10 - Alpha.md", title="Alpha", video_id="abcdefghijk", body=body_a)
        write_transcript(self.output, "ChanA", "2026-01-10 - Beta.md", title="Beta", video_id="lmnopqrstuv", body=body_b)
        self.events: list[tuple[str, dict]] = []
        self.save_patch = patch.object(
            config_manager, "save_config",
            side_effect=lambda config: config_manager.normalize_config(config)[0],
        )
        self.save_patch.start()
        self.addCleanup(self.save_patch.stop)
        self.bridge = ui_bridge.UiBridge(
            config={"output_dir": str(self.output), "ai_active_model": "fake-model"},
            emit=lambda kind, payload: self.events.append((kind, payload)),
        )

    def job_states(self):
        return [p for k, p in self.events if k == "job_state"]

    def fake_provider(self):
        return SimpleNamespace(model="fake-model", requires_key=True, api_key="fake-key-for-test-only")


class ExportSinglePdfContainmentTests(BridgeMetaTestBase):
    def test_traversal_outside_output_rejected_and_lock_released(self):
        with patch.object(ui_bridge.pdf_exporter, "export_markdown_to_pdf") as export:
            result = self.bridge.export_single_pdf(str(self.outside))
        self.assertFalse(result["ok"], result)
        export.assert_not_called()
        self.assertIsNone(self.bridge.job_controller.active_job)

    def test_meta_summaries_path_inside_output_accepted(self):
        meta_md = write(self.output / "_MetaSummaries" / "2026-01-12 - Meta [Master Guide].md", "# Meta\n\nBody.\n")
        success = pdf_exporter.PdfExportResult(True, meta_md.with_suffix(".pdf"), "ok")
        with patch.object(ui_bridge.pdf_exporter, "export_markdown_to_pdf", return_value=success):
            result = self.bridge.export_single_pdf(str(meta_md))
        self.assertTrue(result["ok"], result)
        self.assertTrue(wait_until(lambda: any(p.get("status") == "done" for p in self.job_states())))


class BridgeInspectMetaTests(BridgeMetaTestBase):
    def test_inspect_success_strips_bodies(self):
        result = self.bridge.inspect_meta_sources(["abcdefghijk", "lmnopqrstuv"])
        self.assertTrue(result["ok"], result)
        data = result["data"]
        self.assertEqual(data["strategy"], "direct")
        self.assertEqual(len(data["sources"]), 2)
        for source in data["sources"]:
            self.assertNotIn("body_text", source)
            self.assertNotIn("body", source)
            self.assertIn("source_ref", source)

    def test_err_code_helper_shape(self):
        self.assertEqual(
            self.bridge._err_code("something broke", "META_PROVIDER_ERROR"),
            {"ok": False, "error": "something broke", "error_code": "META_PROVIDER_ERROR"},
        )

    def test_inspect_error_carries_code(self):
        result = self.bridge.inspect_meta_sources(["abcdefghijk"])
        self.assertFalse(result["ok"])
        self.assertEqual(result.get("error_code"), "META_TOO_FEW_SOURCES")
        self.assertTrue(result.get("error"))


class BridgeStartMetaTests(BridgeMetaTestBase):
    def test_validation_too_few_synchronous(self):
        with patch.object(ui_bridge.ai_providers, "resolve_provider_config", return_value=self.fake_provider()):
            result = self.bridge.start_meta_summary({"item_ids": ["abcdefghijk"]})
        self.assertFalse(result["ok"])
        self.assertEqual(result.get("error_code"), "META_TOO_FEW_SOURCES")
        self.assertIsNone(self.bridge.job_controller.active_job)

    def test_validation_invalid_mode_synchronous(self):
        with patch.object(ui_bridge.ai_providers, "resolve_provider_config", return_value=self.fake_provider()):
            result = self.bridge.start_meta_summary(
                {"item_ids": ["abcdefghijk", "lmnopqrstuv"], "mode": "bogus"}
            )
        self.assertFalse(result["ok"])
        self.assertEqual(result.get("error_code"), "META_INVALID_MODE")
        self.assertIsNone(self.bridge.job_controller.active_job)

    def test_validation_provider_not_configured_synchronous(self):
        unconfigured = SimpleNamespace(model="", requires_key=True, api_key="")
        with patch.object(ui_bridge.ai_providers, "resolve_provider_config", return_value=unconfigured):
            result = self.bridge.start_meta_summary({"item_ids": ["abcdefghijk", "lmnopqrstuv"]})
        self.assertFalse(result["ok"])
        self.assertEqual(result.get("error_code"), "META_PROVIDER_ERROR")
        self.assertIsNone(self.bridge.job_controller.active_job)

    def test_success_flow_emits_progress_and_done(self):
        captured = {}

        def fake_generate(config, item_ids, **kwargs):
            captured["item_ids"] = item_ids
            captured["provider_config"] = kwargs.get("provider_config")
            captured["cancel_event"] = kwargs.get("cancel_event")
            kwargs["progress_cb"](stage="preparing", progress=0.0, active_index=0, total=2, current_title="")
            kwargs["progress_cb"](stage="analyzing_source", progress=0.05, active_index=1, total=2, current_title="Alpha")
            kwargs["progress_cb"](stage="synthesizing", progress=0.5, active_index=2, total=2, current_title="Beta")
            return {
                "md_path": str(self.output / "_MetaSummaries" / "2026-01-12 - Meta [Master Guide].md"),
                "item_id": "meta-abc123valid",
                "id": "meta-abc123valid",
                "title": "Meta Title",
            }

        with patch.object(ui_bridge.ai_providers, "resolve_provider_config", return_value=self.fake_provider()), \
                patch.object(ui_bridge.meta_summarizer, "generate_meta_summary", fake_generate):
            result = self.bridge.start_meta_summary(
                {"item_ids": ["abcdefghijk", "lmnopqrstuv"], "mode": "master_guide", "title": "Meta Title"}
            )
        self.assertTrue(result["ok"], result)
        self.assertTrue(wait_until(lambda: any(p.get("status") == "done" for p in self.job_states())))
        self.assertEqual(captured["item_ids"], ["abcdefghijk", "lmnopqrstuv"])
        self.assertIs(captured["cancel_event"], self.bridge._ai_cancel_event)
        done = [p for p in self.job_states() if p.get("status") == "done"][-1]
        self.assertEqual(done["job"], "meta_summary")
        self.assertEqual(done["progress"], 1.0)
        self.assertTrue(str(done["result_path"]).endswith(".md"))
        self.assertEqual(done["result_item_id"], "meta-abc123valid")
        self.assertEqual(done["current_title"], "Meta Title")
        self.assertEqual(done["counts"], {"success": 1, "skipped": 0, "failed": 0, "cancelled": 0})
        stages = [p.get("stage") for p in self.job_states()]
        self.assertIn("analyzing_source", stages)
        self.assertTrue(any(k == "library_updated" for k, _ in self.events))
        self.assertIsNone(self.bridge.job_controller.active_job)

    def test_cancelled_flow(self):
        def fake_generate(config, item_ids, **kwargs):
            kwargs["cancel_event"].set()
            raise meta_summarizer.MetaSummaryError("META_CANCELLED", "cancelled by user")

        with patch.object(ui_bridge.ai_providers, "resolve_provider_config", return_value=self.fake_provider()), \
                patch.object(ui_bridge.meta_summarizer, "generate_meta_summary", fake_generate):
            result = self.bridge.start_meta_summary({"item_ids": ["abcdefghijk", "lmnopqrstuv"]})
        self.assertTrue(result["ok"], result)
        self.assertTrue(wait_until(lambda: any(p.get("status") == "cancelled" for p in self.job_states())))
        self.assertIsNone(self.bridge.job_controller.active_job)

    def test_error_flow_sanitized_with_code(self):
        def fake_generate(config, item_ids, **kwargs):
            raise meta_summarizer.MetaSummaryError("META_PROVIDER_ERROR", "boom sk-1234567890abcdef")

        with patch.object(ui_bridge.ai_providers, "resolve_provider_config", return_value=self.fake_provider()), \
                patch.object(ui_bridge.meta_summarizer, "generate_meta_summary", fake_generate):
            result = self.bridge.start_meta_summary({"item_ids": ["abcdefghijk", "lmnopqrstuv"]})
        self.assertTrue(result["ok"], result)
        self.assertTrue(wait_until(lambda: any(p.get("status") == "error" for p in self.job_states())))
        err = [p for p in self.job_states() if p.get("status") == "error"][-1]
        self.assertEqual(err.get("error_code"), "META_PROVIDER_ERROR")
        self.assertNotIn("sk-1234567890abcdef", str(err))

    def test_busy_lock_rejected(self):
        self.bridge.job_controller.try_acquire("summary")
        try:
            with patch.object(ui_bridge.ai_providers, "resolve_provider_config", return_value=self.fake_provider()):
                result = self.bridge.start_meta_summary({"item_ids": ["abcdefghijk", "lmnopqrstuv"]})
            self.assertFalse(result["ok"])
            self.assertEqual(self.bridge.job_controller.active_job, "summary")
        finally:
            self.bridge.job_controller.release("summary")


class BatchCreatedItemIdsBridgeTests(BridgeMetaTestBase):
    def test_run_summary_done_payload_carries_created_item_ids(self):
        summary_md = write(self.output / "ChanA" / "Summary" / "2026-01-10 - Alpha [Exhaustive].md", "# Summary\n\nBody.\n")
        transcript = self.output / "ChanA" / "Transcript" / "2026-01-10 - Alpha.md"
        result_obj = summarizer.SummaryResult("success", transcript, summary_md, "exhaustive", "Exhaustive", 1, "ok")
        with patch.object(ui_bridge.summarizer, "summarize_paths", return_value=[result_obj]):
            self.bridge._run_summary([str(transcript)], dict(self.bridge.config), "exhaustive", None, False, False)
        done = [p for p in self.job_states() if p.get("status") == "done"]
        self.assertTrue(done, self.events)
        self.assertEqual(done[-1].get("created_item_ids"), ["abcdefghijk"])
        self.assertIn("result_dir", done[-1])
        self.assertIn("counts", done[-1])


if __name__ == "__main__":
    unittest.main()
