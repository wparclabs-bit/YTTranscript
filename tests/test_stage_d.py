"""Stage D tests — shared job lock, cooldown pipeline, tab logic and geometry."""

from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import orchestration  # noqa: E402

SENTINEL = "sk-STAGE-D-TEST-SECRET-1234"


class FakeResult:
    def __init__(self, status="success", summary_path=None, preset_tag="Exhaustive"):
        self.status = status
        self.summary_path = summary_path
        self.preset_tag = preset_tag
        self.chunks_used = 1
        self.message = "ok"


class JobLockTests(unittest.TestCase):
    def test_mutual_exclusion_and_release_on_completion_and_exception(self):
        controller = orchestration.JobController()
        self.assertTrue(controller.try_acquire("download"))
        self.assertEqual(controller.active_job, "download")
        self.assertFalse(controller.try_acquire("summary"))
        self.assertFalse(controller.try_acquire("update"))
        controller.release("download")
        self.assertIsNone(controller.active_job)

        with controller.scope("summary"):
            self.assertEqual(controller.active_job, "summary")
            with self.assertRaises(orchestration.JobBusyError):
                with controller.scope("update"):
                    pass
        self.assertIsNone(controller.active_job)

        with self.assertRaises(RuntimeError):
            with controller.scope("update"):
                raise RuntimeError("boom")
        self.assertIsNone(controller.active_job, "lock must release after an exception")


class CooldownWindowTests(unittest.TestCase):
    def test_summary_faster_than_cooldown_sleeps_only_remainder(self):
        times = iter([0.0, 2.0])
        sleeps: list[float] = []
        calls: list[str] = []

        def work():
            calls.append("summary")

        remaining = orchestration.post_download_window(
            work, 45, clock=lambda: next(times), sleep=sleeps.append
        )
        self.assertEqual(calls, ["summary"])
        self.assertEqual(remaining, 2.0)
        self.assertEqual(sum(sleeps), 45.0 - 2.0)

    def test_summary_longer_than_cooldown_does_not_sleep(self):
        times = iter([0.0, 50.0])
        sleeps: list[float] = []
        orchestration.post_download_window(
            lambda: None, 45, clock=lambda: next(times), sleep=sleeps.append
        )
        self.assertEqual(sleeps, [])

    def test_last_video_has_no_trailing_cooldown(self):
        times = iter([0.0, 1.0])
        sleeps: list[float] = []
        orchestration.post_download_window(
            lambda: None, 75, clock=lambda: next(times), sleep=sleeps.append, has_next=False
        )
        self.assertEqual(sleeps, [])

    def test_cancellation_stops_before_work_and_during_cooldown(self):
        cancel = threading.Event()
        cancel.set()
        called: list[str] = []
        orchestration.post_download_window(
            lambda: called.append("work"), 45,
            clock=lambda: 0.0, sleep=lambda _: called.append("sleep"), cancel_event=cancel,
        )
        self.assertEqual(called, [], "cancelled work must not start")

        cancel.clear()
        sleeps: list[float] = []

        def cancel_after_first(seconds):
            sleeps.append(seconds)
            cancel.set()

        orchestration.post_download_window(
            lambda: None, 45, clock=lambda: 0.0, sleep=cancel_after_first, cancel_event=cancel
        )
        self.assertEqual(sleeps, [0.25], "cooldown must exit on cancellation")


class PostDownloadAiTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "summary.md"
        self.path.write_text("# summary", encoding="utf-8")
        self.config = {"api": SENTINEL, "ai_api_key": SENTINEL, "ai_export_pdf": True}

    def _run(self, *, summary=None, pdf=None, error=None, export_pdf=True):
        config = {**self.config, "ai_export_pdf": export_pdf}
        logs: list[str] = []

        def summarize(*args, **kwargs):
            if error:
                raise RuntimeError(f"provider failed with {SENTINEL}")
            return summary or FakeResult(summary_path=self.path)

        def export(*args, **kwargs):
            return pdf or orchestration.PdfExportResult(True, self.path.with_suffix(".pdf"), "ok")

        ok = orchestration.run_post_download_ai(
            self.path, config, log_cb=logs.append,
            summarize_fn=summarize, pdf_fn=export,
        )
        return ok, logs

    def test_pdf_export_is_optional_and_failures_are_isolated(self):
        ok, logs = self._run(export_pdf=False)
        self.assertTrue(ok)
        self.assertEqual(logs, [])

        failing_pdf = orchestration.PdfExportResult(False, None, "[WARN] PDF export unavailable")
        ok, logs = self._run(pdf=failing_pdf)
        self.assertTrue(ok, "failed PDF must not fail the summary")
        self.assertTrue(any("[WARN]" in item for item in logs))

        ok, logs = self._run(error=True)
        self.assertFalse(ok)
        self.assertTrue(logs and logs[0].startswith("[WARN]"))
        self.assertNotIn(SENTINEL, " ".join(logs), "API key leaked into a log line")

    def test_unsaved_prompt_text_is_honoured(self):
        saved = "SAVED PROMPT"
        self.assertEqual(orchestration.effective_custom_prompt(saved, saved), None)
        self.assertEqual(orchestration.effective_custom_prompt("EDITED PROMPT", saved), "EDITED PROMPT")

    def test_chunk_limit_clamps(self):
        self.assertEqual(orchestration.coerce_chunk_limit("999999"), 120000)
        self.assertEqual(orchestration.coerce_chunk_limit(10), 8000)
        self.assertEqual(orchestration.coerce_chunk_limit("45000"), 45000)


@unittest.skipUnless(sys.platform == "win32", "Tk logic check runs on the Windows desktop")
class GuiLogicTests(unittest.TestCase):
    def setUp(self):
        import config_manager
        import gui
        import prompt_manager as pm

        self.gui = gui
        prompt_file = Path(tempfile.gettempdir()) / "stage_d_logic_prompts.json"
        for patcher in (
            patch.object(gui, "load_config", return_value=(dict(config_manager.DEFAULT_CONFIG), [])),
            patch.object(gui, "read_archive", return_value=set()),
            patch.object(gui, "save_config", side_effect=lambda config: dict(config)),
            patch.object(pm, "PROMPTS_PATH", prompt_file),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(prompt_file.unlink, missing_ok=True)
        self.app = gui.App(perform_version_check=False)
        self.addCleanup(self.app.on_close)

    def test_preset_select_save_and_reset(self):
        self.app.on_ai_preset("Executive Brief")
        self.assertIn("Executive Brief", self.app.prompt_text.get("1.0", "end"))
        with patch.object(self.gui.prompt_manager, "update_preset") as update:
            self.app.on_save_prompt()
        self.assertEqual(update.call_args.args[0], "brief")
        with patch.object(self.gui.prompt_manager, "reset_preset") as reset:
            self.app.on_reset_prompt()
        self.assertEqual(reset.call_args.args[0], "brief")

    def test_secret_never_appears_in_gui_logs_or_status(self):
        self.app.config["ai_api_key"] = SENTINEL
        self.app._append_to(self.app.ai_log, f"provider said {SENTINEL}")
        self.app._connection_finished(False, f"connection failed with {SENTINEL}")
        combined = (
            self.app.ai_log.get("1.0", "end")
            + self.app.connection_status_label.cget("text")
        )
        self.assertNotIn(SENTINEL, combined)

    def test_overlapping_starts_are_rejected(self):
        self.assertTrue(self.app.job_controller.try_acquire("summary"))
        with patch.object(self.gui.updater, "verify_and_replace") as verify:
            self.app.on_update()
        verify.assert_not_called()
        self.assertIsNone(self.app.update_thread)
        self.app.job_controller.release("summary")

    def test_unsaved_prompt_text_is_passed_to_worker(self):
        transcript = Path(tempfile.gettempdir()) / "stage_d_logic.md"
        transcript.write_text("# t", encoding="utf-8")
        self.addCleanup(transcript.unlink, missing_ok=True)
        self.app.ai_selection = [transcript]
        self.app.prompt_text.delete("1.0", "end")
        self.app.prompt_text.insert("1.0", "EDITED PROMPT")
        captured: dict[str, object] = {}

        class FakeWorker:
            def __init__(self, app, paths, config, preset_key, custom_prompt, cancel_event):
                captured["custom_prompt"] = custom_prompt
                captured["paths"] = paths

            def start(self):
                pass

        with patch.object(self.gui, "SummaryWorker", FakeWorker):
            self.app.on_generate()
        self.assertEqual(captured["custom_prompt"], "EDITED PROMPT")
        self.assertEqual(captured["paths"], [transcript])
        self.app.job_controller.release("summary")


@unittest.skipUnless(sys.platform == "win32", "Tk geometry check runs on the Windows desktop")
class GeometryAndScreenshotTests(unittest.TestCase):
    """Real Tk: 3 tabs at 1100x720 and 960x640, plus six PNG captures."""

    def test_tabs_are_unclipped_at_both_sizes_and_capture_screenshots(self):
        import config_manager
        import gui
        import prompt_manager as pm

        shots = Path(__file__).resolve().parents[1] / "data" / "temp" / "stage_d_screenshots"
        shots.mkdir(parents=True, exist_ok=True)
        prompt_file = Path(tempfile.gettempdir()) / "stage_d_test_prompts.json"
        patchers = [
            patch.object(gui, "load_config", return_value=(dict(config_manager.DEFAULT_CONFIG), [])),
            patch.object(gui, "read_archive", return_value=set()),
            patch.object(pm, "PROMPTS_PATH", prompt_file),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(prompt_file.unlink, missing_ok=True)

        app = gui.App(perform_version_check=False)
        self.addCleanup(app.on_close)
        app.attributes("-topmost", True)
        app.deiconify()
        app.lift()
        app.focus_force()
        queried = app.tk.call("wm", "minsize", app._w)
        self.assertEqual(tuple(int(value) for value in queried), (960, 640))

        groups = {
            "Download Queue": ["url_text", "start_button", "auto_check", "preset_menu", "activity_log"],
            "Settings & Maintenance": [
                "min_entry", "api_base_entry", "api_key_entry", "model_entry",
                "chunk_entry", "test_button", "pdf_check", "update_button",
            ],
            "AI Summary": ["ai_preset_menu", "prompt_text", "generate_button", "overwrite_check", "ai_log"],
        }
        import time
        from PIL import ImageGrab

        for width, height in ((1100, 720), (960, 640)):
            app.geometry(f"{width}x{height}")
            app.deiconify()
            app.lift()
            app.focus_force()
            app.update_idletasks()
            app.update()
            for tab_name, attributes in groups.items():
                app.tabs.set(tab_name)
                app.update_idletasks()
                app.update()
                time.sleep(0.2)  # let Tk map the newly raised tab before capture
                app.update()
                self.assertLess(
                    app.tabs._segmented_button.winfo_y(), 80,
                    f"tab strip drifted down on {tab_name}",
                )
                window_right = app.winfo_rootx() + app.winfo_width()
                window_bottom = app.winfo_rooty() + app.winfo_height()
                scroll_right = app.settings_scroll.winfo_rootx() + app.settings_scroll.winfo_width()
                for attribute in attributes:
                    widget = getattr(app, attribute)
                    self.assertNotEqual(widget.winfo_manager(), "", f"{attribute} is not mapped")
                    self.assertGreater(widget.winfo_width(), 0, attribute)
                    self.assertGreater(widget.winfo_height(), 0, attribute)
                    right = widget.winfo_rootx() + widget.winfo_width()
                    bottom = widget.winfo_rooty() + widget.winfo_height()
                    limit_x = scroll_right if tab_name == "Settings & Maintenance" else window_right
                    self.assertLessEqual(right, limit_x + 2, f"{attribute} clips horizontally")
                    if tab_name != "Settings & Maintenance":
                        self.assertLessEqual(bottom, window_bottom + 2, f"{attribute} clips vertically")

                filename = f"stage_d_{tab_name.split()[0].lower()}_{width}x{height}.png"
                ImageGrab.grab(
                    bbox=(
                        app.winfo_rootx(), app.winfo_rooty(),
                        window_right, window_bottom,
                    )
                ).save(shots / filename)
        self.assertEqual(len(list(shots.glob("stage_d_*.png"))), 6)


if __name__ == "__main__":
    unittest.main()
