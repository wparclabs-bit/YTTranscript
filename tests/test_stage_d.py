"""Stage D tests - shared job lock and post-download cooldown pipeline."""

from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
