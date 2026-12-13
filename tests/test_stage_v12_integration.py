"""v1.2 Stage 3 TDD: live bridge contract, async PDF, links, roots, launcher."""

from __future__ import annotations

import inspect
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config_manager  # noqa: E402
import pdf_exporter  # noqa: E402
import summarizer  # noqa: E402
import ui_bridge  # noqa: E402
import web_app  # noqa: E402

BRIDGE_TS = ROOT / "frontend" / "src" / "lib" / "bridge.ts"

EXPECTED_TS_METHODS = {
    "get_bootstrap",
    "save_settings",
    "inspect_urls",
    "start_download_batch",
    "toggle_pause_download",
    "cancel_active_job",
    "discover_transcripts_from_paths",
    "start_summary_batch",
    "export_single_pdf",
    "inspect_meta_sources",
    "start_meta_summary",
    "export_markdown_to_html",
    "export_document_bundle",
    "render_mermaid_editorial_batch",
    "list_presets",
    "save_preset",
    "reset_preset",
    "reset_all_presets",
    "get_library",
    "read_library_document",
    "get_thumbnail_data_url",
    "test_ai_connection",
    "fetch_ai_models",
    "upsert_ai_profile",
    "delete_ai_profile",
    "set_profile_api_key",
    "clear_profile_api_key",
    "set_active_ai_selection",
    "toggle_saved_model",
    "remove_recent_model",
    "check_app_update",
    "dismiss_app_update",
    "pick_obsidian_vault_dir",
    "export_summary_to_obsidian",
    "set_notion_token",
    "clear_notion_token",
    "test_notion_connection",
    "export_summary_to_notion",
    "list_watchlist",
    "add_watch_item",
    "update_watch_item",
    "delete_watch_item",
    "dismiss_watch_videos",
    "sync_watchlist",
    "update_ytdlp",
    "get_ffmpeg_status",
    "install_ffmpeg",
    "set_stt_api_key",
    "clear_stt_api_key",
    "test_stt_connection",
    "pick_media_file",
    "start_media_job",
    "clear_archive",
    "open_output_folder",
    "open_result_folder",
    "open_archive_file",
    "open_path",
    "reveal_in_explorer",
    "open_external_url",
    "read_clipboard",
    "report_probe",
    "pick_url_txt_file",
    "pick_cookies_file",
    "pick_transcript_files",
    "pick_transcript_folder",
    "shutdown",
}


def wait_until(predicate, timeout: float = 4.0, interval: float = 0.02) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


class BridgeContractTests(unittest.TestCase):
    def test_bridge_ts_python_method_contract_parity(self):
        source = BRIDGE_TS.read_text(encoding="utf-8")
        called = set(re.findall(r'this\.call(?:<[^>]*>)?\(\s*"([a-z0-9_]+)"', source))
        self.assertEqual(EXPECTED_TS_METHODS - called, set(), "bridge.ts is missing calls")
        for name in called:
            method = getattr(ui_bridge.UiBridge, name, None)
            self.assertTrue(callable(method), f"UiBridge.{name} is missing")
            self.assertFalse(name.startswith("_"), f"private method exposed to JS: {name}")

        def params(name: str) -> list[str]:
            return list(inspect.signature(getattr(ui_bridge.UiBridge, name)).parameters)

        self.assertEqual(params("start_download_batch"), ["self", "text", "overrides"])
        self.assertEqual(
            params("start_summary_batch"),
            ["self", "paths", "preset_id", "custom_prompt_text", "overwrite", "export_pdf"],
        )
        self.assertEqual(
            params("save_preset"),
            ["self", "preset_id", "system_prompt", "name", "file_tag"],
        )
        self.assertEqual(params("test_ai_connection"), ["self", "args", "kwargs"])
        self.assertEqual(params("fetch_ai_models"), ["self", "args", "kwargs"])
        for name in ("upsert_ai_profile", "delete_ai_profile", "set_profile_api_key",
                     "clear_profile_api_key", "set_active_ai_selection",
                     "toggle_saved_model", "remove_recent_model"):
            self.assertEqual(params(name), ["self", "args", "kwargs"], name)
        self.assertEqual(params("export_single_pdf"), ["self", "md_path"])
        self.assertEqual(params("inspect_meta_sources"), ["self", "item_ids"])
        self.assertEqual(params("start_meta_summary"), ["self", "payload"])
        self.assertEqual(params("open_result_folder"), ["self", "path"])
        self.assertEqual(params("open_external_url"), ["self", "url"])
        self.assertEqual(params("check_app_update"), ["self", "force"])
        self.assertEqual(params("dismiss_app_update"), ["self", "version"])
        self.assertEqual(params("pick_obsidian_vault_dir"), ["self"])
        self.assertEqual(params("export_summary_to_obsidian"), ["self", "summary_path"])
        self.assertEqual(params("export_summary_to_notion"), ["self", "summary_path"])
        self.assertEqual(params("clear_notion_token"), ["self"])
        self.assertEqual(params("set_notion_token"), ["self", "args", "kwargs"])
        self.assertEqual(params("get_ffmpeg_status"), ["self"])
        self.assertEqual(params("install_ffmpeg"), ["self"])
        self.assertEqual(params("pick_media_file"), ["self"])
        self.assertEqual(params("start_media_job"), ["self", "payload"])
        for name in ("set_stt_api_key", "clear_stt_api_key", "test_stt_connection"):
            self.assertEqual(params(name), ["self", "args", "kwargs"], name)
        self.assertEqual(params("test_notion_connection"), ["self", "args", "kwargs"])
        self.assertEqual(params("list_watchlist"), ["self"])
        self.assertEqual(params("add_watch_item"), ["self", "payload"])
        self.assertEqual(params("update_watch_item"), ["self", "item_id", "patch"])
        self.assertEqual(params("delete_watch_item"), ["self", "item_id"])
        self.assertEqual(params("dismiss_watch_videos"), ["self", "item_id", "video_ids"])
        self.assertEqual(params("sync_watchlist"), ["self", "item_id"])


class AsyncPdfExportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.md_path = self.root / "2026-11-28 - Panduan Ekspor [Exhaustive].md"
        self.md_path.write_text("# Summary\n\nBody\n", encoding="utf-8")
        self.events: list[tuple[str, dict]] = []
        config = dict(config_manager.DEFAULT_CONFIG)
        config["output_dir"] = str(self.root)
        self.bridge = ui_bridge.UiBridge(
            config=config,
            emit=lambda kind, payload: self.events.append((kind, payload)),
        )

    def _done(self) -> bool:
        stages = [
            payload.get("stage")
            for kind, payload in self.events
            if kind == "job_state"
        ]
        return "done" in stages or "error" in stages

    def test_export_single_pdf_runs_async_and_emits_events(self):
        pdf_path = self.md_path.with_suffix(".pdf")
        success = pdf_exporter.PdfExportResult(True, pdf_path, "ok")
        with patch.object(ui_bridge.pdf_exporter, "export_markdown_to_pdf", return_value=success) as export:
            result = self.bridge.export_single_pdf(str(self.md_path))
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["data"]["started"], result)
        self.assertTrue(wait_until(self._done, timeout=3.0), self.events)
        self.assertIsNone(self.bridge.job_controller.active_job)
        export.assert_called_once()
        stages = [payload.get("stage") for kind, payload in self.events if kind == "job_state"]
        self.assertIn("exporting_pdf", stages)
        self.assertIn("done", stages)
        self.assertTrue(any(kind == "library_updated" for kind, _ in self.events))

    def test_export_single_pdf_releases_lock_on_failure(self):
        failure = pdf_exporter.PdfExportResult(False, None, "PDF failed")
        with patch.object(ui_bridge.pdf_exporter, "export_markdown_to_pdf", return_value=failure):
            result = self.bridge.export_single_pdf(str(self.md_path))
        self.assertTrue(result["ok"], result)
        self.assertTrue(wait_until(self._done, timeout=3.0), self.events)
        self.assertIsNone(self.bridge.job_controller.active_job)
        stages = [payload.get("stage") for kind, payload in self.events if kind == "job_state"]
        self.assertIn("exporting_pdf", stages)
        self.assertIn("error", stages)


class ExternalLinkTests(unittest.TestCase):
    def test_open_external_url_validates_scheme(self):
        bridge = ui_bridge.UiBridge(config=dict(config_manager.DEFAULT_CONFIG))
        with patch.object(ui_bridge.webbrowser, "open", return_value=True) as opener:
            ok = bridge.open_external_url("https://www.youtube.com/watch?v=abc")
            self.assertTrue(ok["ok"], ok)
            opener.assert_called_once_with("https://www.youtube.com/watch?v=abc")
            for bad in ("file:///C:/Windows/win.ini", "javascript:alert(1)", "cmd.exe", "mailto:a@b.c"):
                result = bridge.open_external_url(bad)
                self.assertFalse(result["ok"], (bad, result))
            self.assertEqual(opener.call_count, 1)


class PickedRootTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / "Output"
        self.output.mkdir()
        self.external = self.root / "external"
        self.external.mkdir()
        self.picked = self.external / "picked.md"
        self.picked.write_text("# Picked\n\nBody\n", encoding="utf-8")
        self.sibling = self.external / "sibling.md"
        self.sibling.write_text("# Sibling\n\nBody\n", encoding="utf-8")
        self.outside = self.root / "outside.md"
        self.outside.write_text("# Outside\n\nBody\n", encoding="utf-8")
        self.dialog_kind = "transcripts"

    def _dialog(self, kind: str):
        if kind == "transcripts":
            return [str(self.picked)]
        if kind == "transcript_folder":
            return [str(self.external)]
        return None

    def test_picked_transcript_roots_allow_scoped_reads_only(self):
        bridge = ui_bridge.UiBridge(
            config={"output_dir": str(self.output)}, dialog_handler=self._dialog
        )
        picked = bridge.pick_transcript_files()
        self.assertTrue(picked["ok"], picked)
        self.assertTrue(bridge.read_library_document(str(self.picked))["ok"])
        self.assertFalse(bridge.read_library_document(str(self.sibling))["ok"])
        self.assertFalse(bridge.read_library_document(str(self.outside))["ok"])

        folder = bridge.pick_transcript_folder()
        self.assertTrue(folder["ok"], folder)
        self.assertTrue(bridge.read_library_document(str(self.sibling))["ok"])
        self.assertFalse(bridge.read_library_document(str(self.outside))["ok"])


class DialogConstantsTests(unittest.TestCase):
    def test_pywebview_dialog_constants_valid(self):
        import webview

        self.assertTrue(hasattr(webview, "FileDialog"))
        self.assertTrue(hasattr(webview.FileDialog, "OPEN"))
        self.assertTrue(hasattr(webview.FileDialog, "FOLDER"))
        self.assertEqual(ui_bridge.UiBridge._dialog_type(folder=False), webview.FileDialog.OPEN)
        self.assertEqual(ui_bridge.UiBridge._dialog_type(folder=True), webview.FileDialog.FOLDER)


class WebAppDistTests(unittest.TestCase):
    def test_web_app_resolves_frontend_dist_and_portable_storage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dist = root / "frontend" / "dist"
            dist.mkdir(parents=True)
            (dist / "index.html").write_text("<html></html>", encoding="utf-8")
            with patch.object(web_app, "app_root", return_value=root):
                self.assertEqual(web_app.resolve_frontend_dist(), dist)
                self.assertEqual(web_app.storage_path(), root / "data" / "webview")

        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary)
            dist = bundle / "frontend" / "dist"
            dist.mkdir(parents=True)
            (dist / "index.html").write_text("<html></html>", encoding="utf-8")
            with patch.object(web_app.sys, "_MEIPASS", str(bundle), create=True), \
                 patch.object(web_app, "app_root", return_value=Path(temporary) / "nope"):
                self.assertEqual(web_app.resolve_frontend_dist(), dist)


class ImmediateThread:
    """Deterministic thread double: runs the target synchronously on start()."""

    def __init__(self, target, daemon=True):
        self._target = target

    def start(self):
        self._target()


class ResultFolderEventTests(unittest.TestCase):
    """A finished job reports where its results landed (Open Result Folder)."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / "Output"
        self.summary_dir = self.output / "ChannelA" / "Summary"
        self.summary_dir.mkdir(parents=True)
        self.events: list[tuple[str, dict]] = []
        self.save_patch = patch.object(
            ui_bridge,
            "save_config",
            side_effect=lambda config: config_manager.normalize_config(config)[0],
        )
        self.save_patch.start()
        self.addCleanup(self.save_patch.stop)
        self.bridge = ui_bridge.UiBridge(
            config={"output_dir": str(self.output)},
            emit=lambda kind, payload: self.events.append((kind, payload)),
            thread_factory=ImmediateThread,
        )

    def _done_state(self) -> dict:
        done = [
            payload
            for kind, payload in self.events
            if kind == "job_state" and payload.get("status") == "done"
        ]
        self.assertTrue(done, self.events)
        return done[-1]

    def test_start_summary_batch_reports_single_result_dir_and_path(self):
        md = self.summary_dir / "2026-12-02 - Alpha [Exhaustive].md"
        md.write_text("# Summary\n", encoding="utf-8")
        result = summarizer.SummaryResult(
            "success", self.root / "input.md", md, "exhaustive", "Exhaustive", 1, "ok"
        )
        with patch.object(ui_bridge.summarizer, "summarize_paths", return_value=[result]):
            response = self.bridge.start_summary_batch(
                [str(self.root / "input.md")], "exhaustive", export_pdf=False
            )
        self.assertTrue(response["ok"], response)
        state = self._done_state()
        self.assertEqual(state["result_dir"], str(self.summary_dir.resolve()))
        self.assertEqual(state["result_path"], str(md.resolve()))

    def test_summary_batch_spanning_directories_uses_common_parent(self):
        first = self.summary_dir / "2026-12-02 - Alpha [Exhaustive].md"
        second_dir = self.output / "ChannelB" / "Summary"
        second_dir.mkdir(parents=True)
        second = second_dir / "2026-12-02 - Beta [Exhaustive].md"
        first.write_text("# Summary\n", encoding="utf-8")
        second.write_text("# Summary\n", encoding="utf-8")
        results = [
            summarizer.SummaryResult(
                "success", self.root / f"input{index}.md", path,
                "exhaustive", "Exhaustive", 1, "ok",
            )
            for index, path in enumerate((first, second))
        ]
        with patch.object(ui_bridge.summarizer, "summarize_paths", return_value=results):
            response = self.bridge.start_summary_batch(
                [str(self.root / "input0.md"), str(self.root / "input1.md")],
                "exhaustive",
                export_pdf=False,
            )
        self.assertTrue(response["ok"], response)
        state = self._done_state()
        self.assertEqual(state["result_dir"], str(self.output.resolve()))
        self.assertNotIn("result_path", state)

    def test_export_single_pdf_reports_result_dir_and_path(self):
        md = self.summary_dir / "2026-12-02 - Alpha [Exhaustive].md"
        md.write_text("# Summary\n", encoding="utf-8")
        pdf = md.with_suffix(".pdf")
        pdf.write_bytes(b"%PDF-1.4\n%fake\n")
        success = pdf_exporter.PdfExportResult(True, pdf, "ok")
        with patch.object(ui_bridge.pdf_exporter, "export_markdown_to_pdf", return_value=success):
            response = self.bridge.export_single_pdf(str(md))
        self.assertTrue(response["ok"], response)
        state = self._done_state()
        self.assertEqual(state["result_dir"], str(self.summary_dir.resolve()))
        self.assertEqual(state["result_path"], str(pdf.resolve()))


class OpenResultFolderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / "Output"
        self.summary_dir = self.output / "ChannelA" / "Summary"
        self.summary_dir.mkdir(parents=True)
        self.summary_md = self.summary_dir / "2026-12-02 - Alpha [Exhaustive].md"
        self.summary_md.write_text("# Summary\n", encoding="utf-8")
        self.external = self.root / "external"
        self.external.mkdir()

    def test_open_result_folder_opens_allowed_dirs_and_rejects_outside(self):
        bridge = ui_bridge.UiBridge(
            config={"output_dir": str(self.output)},
            dialog_handler=lambda kind: [str(self.external)],
        )
        with patch.object(ui_bridge.os, "startfile", create=True) as startfile:
            allowed = bridge.open_result_folder(str(self.summary_dir))
            self.assertTrue(allowed["ok"], allowed)
            startfile.assert_called_once_with(str(self.summary_dir.resolve()))

            startfile.reset_mock()
            as_file = bridge.open_result_folder(str(self.summary_md))
            self.assertTrue(as_file["ok"], as_file)
            startfile.assert_called_once_with(str(self.summary_dir.resolve()))

            startfile.reset_mock()
            default = bridge.open_result_folder()
            self.assertTrue(default["ok"], default)
            startfile.assert_called_once_with(str(self.output.resolve()))

            startfile.reset_mock()
            picked = bridge.pick_transcript_folder()
            self.assertTrue(picked["ok"], picked)
            self.assertTrue(bridge.open_result_folder(str(self.external))["ok"])
            startfile.assert_called_once_with(str(self.external.resolve()))

            startfile.reset_mock()
            denied = bridge.open_result_folder("C:\\Windows")
            self.assertFalse(denied["ok"], denied)
            startfile.assert_not_called()


class ShellPathValidationTests(unittest.TestCase):
    """Native shell helpers must enforce the same output-root allowlist."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / "Output"
        self.summary_dir = self.output / "ChannelA" / "Summary"
        self.summary_dir.mkdir(parents=True)
        self.summary_md = self.summary_dir / "2026-12-07 - Alpha [Exhaustive].md"
        self.summary_md.write_text("# Summary\n", encoding="utf-8")
        self.external = self.root / "external"
        self.external.mkdir()
        self.evil = self.external / "evil.exe"
        self.evil.write_bytes(b"MZ")
        self.bridge = ui_bridge.UiBridge(config={"output_dir": str(self.output)})

    def test_open_path_stays_inside_the_output_root(self):
        with patch.object(ui_bridge.os, "startfile") as startfile:
            allowed = self.bridge.open_path(str(self.summary_md))
            self.assertTrue(allowed["ok"], allowed)
            startfile.assert_called_once_with(str(self.summary_md.resolve()))
            denied = self.bridge.open_path(str(self.evil))
            self.assertFalse(denied["ok"], denied)
            startfile.assert_called_once()

    def test_reveal_in_explorer_stays_inside_the_output_root(self):
        with patch.object(ui_bridge.subprocess, "Popen") as popen:
            allowed = self.bridge.reveal_in_explorer(str(self.summary_md))
            self.assertTrue(allowed["ok"], allowed)
            popen.assert_called_once()
            denied = self.bridge.reveal_in_explorer(str(self.evil))
            self.assertFalse(denied["ok"], denied)
            popen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
