"""Tests for Fetch Models and the editable model dropdown (all HTTP mocked)."""

from __future__ import annotations

import json
import sys
import tkinter as tk
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import requests  # noqa: E402

import summarizer  # noqa: E402

SENTINEL = "sk-MODEL-DROPDOWN-TEST-SECRET-5678"


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload


class ModelsUrlTests(unittest.TestCase):
    def test_build_models_url_across_providers(self):
        cases = {
            "https://api.openai.com/v1": "https://api.openai.com/v1/models",
            "https://api.openai.com/v1/": "https://api.openai.com/v1/models",
            "https://openrouter.ai/api/v1": "https://openrouter.ai/api/v1/models",
            "https://generativelanguage.googleapis.com/v1beta/openai":
                "https://generativelanguage.googleapis.com/v1beta/openai/models",
            "http://localhost:11434/v1": "http://localhost:11434/v1/models",
            "http://localhost:1234/v1/": "http://localhost:1234/v1/models",
            "https://api.x.test/v1/chat/completions": "https://api.x.test/v1/models",
            "https://api.x.test/v1/models": "https://api.x.test/v1/models",
            "  https://api.x.test/v1  ": "https://api.x.test/v1/models",
        }
        for base, expected in cases.items():
            self.assertEqual(summarizer._build_models_url(base), expected)

    def test_empty_base_url_is_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            summarizer._build_models_url("   ")
        self.assertEqual(str(ctx.exception), "API Base URL is required.")


class FetchModelsTests(unittest.TestCase):
    def test_parses_normalizes_deduplicates_and_sorts(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append((url, kwargs))
            return FakeResponse(200, {"data": [
                {"id": "models/gemini-2.0-flash"},
                {"id": "  gpt-4o  "},
                {"id": "gpt-4o"},
                {"id": "LLaMA"},
                {"id": ""},
                {"id": "alpha"},
            ]})

        with patch.object(summarizer.requests, "get", side_effect=fake_get):
            result = summarizer.fetch_models("https://api.openai.com/v1/", SENTINEL)

        self.assertTrue(result.ok)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(
            result.models,
            ["alpha", "gemini-2.0-flash", "gpt-4o", "LLaMA"],
        )
        self.assertEqual(result.message, "Found 4 model(s).")
        self.assertEqual(calls[0][0], "https://api.openai.com/v1/models")
        self.assertEqual(calls[0][1]["headers"]["Accept"], "application/json")
        self.assertEqual(calls[0][1]["headers"]["Authorization"], f"Bearer {SENTINEL}")
        self.assertEqual(calls[0][1]["timeout"], (10, 25))

    def test_alternate_shapes_and_blank_api_key(self):
        for payload in (
            [{"id": "models/zulu"}, {"id": "beta"}],
            {"models": [{"id": "models/zulu"}, {"id": "beta"}]},
        ):
            with patch.object(summarizer.requests, "get", return_value=FakeResponse(200, payload)) as get:
                result = summarizer.fetch_models("http://localhost:11434/v1")
            self.assertTrue(result.ok)
            self.assertEqual(result.models, ["beta", "zulu"])
            self.assertNotIn("Authorization", get.call_args.kwargs["headers"])

    def test_errors_are_secret_safe(self):
        scenarios = [
            FakeResponse(401, text=f"bad key {SENTINEL}"),
            FakeResponse(404, text=f"not found {SENTINEL}"),
            FakeResponse(200, {"data": []}),
            FakeResponse(200, None),
        ]
        for response in scenarios:
            with patch.object(summarizer.requests, "get", return_value=response):
                result = summarizer.fetch_models("https://api.openai.com/v1", SENTINEL)
            self.assertFalse(result.ok)
            self.assertEqual(result.models, [])
            self.assertTrue(result.message)
            self.assertNotIn(SENTINEL, result.message)

        failure = requests.exceptions.ConnectionError(f"cannot reach {SENTINEL}")
        with patch.object(summarizer.requests, "get", side_effect=failure):
            result = summarizer.fetch_models("http://localhost:1234/v1", SENTINEL)
        self.assertFalse(result.ok)
        self.assertNotIn(SENTINEL, result.message)

        with patch.object(summarizer.requests, "get") as get:
            result = summarizer.fetch_models("", SENTINEL)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "API Base URL is required.")
        self.assertNotIn(SENTINEL, result.message)
        get.assert_not_called()


@unittest.skipUnless(sys.platform == "win32", "Tk checks run on the Windows desktop")
class ModelDropdownGuiTests(unittest.TestCase):
    def setUp(self):
        import config_manager
        import gui
        import prompt_manager as pm

        self.gui = gui
        prompt_file = Path(tempfile.gettempdir()) / "model_dropdown_prompts.json"
        config = dict(config_manager.DEFAULT_CONFIG)
        config["ai_api_key"] = SENTINEL
        for patcher in (
            patch.object(gui, "load_config", return_value=(config, [])),
            patch.object(gui, "read_archive", return_value=set()),
            patch.object(gui, "save_config", side_effect=lambda value: dict(value)),
            patch.object(pm, "PROMPTS_PATH", prompt_file),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(prompt_file.unlink, missing_ok=True)
        self.app = gui.App(perform_version_check=False)
        self.addCleanup(self.app.on_close)
        self.app.tabs.set("Settings & Maintenance")
        self.app.update_idletasks()
        self.app.update()

    def test_model_widget_is_editable_combobox_seeded_from_config(self):
        import customtkinter as ctk

        widget = self.app.model_combobox
        self.assertIsInstance(widget, ctk.CTkComboBox)
        self.assertEqual(widget.cget("state"), "normal")
        self.assertEqual(widget.get(), "gpt-4o-mini")
        self.assertIn("gpt-4o-mini", list(widget.cget("values")))

    def test_fetch_success_updates_values_without_clobbering_custom_model(self):
        self.app.model_combobox.set("my-custom-model")
        result = summarizer.FetchModelsResult(
            True, ["alpha", "beta", "gpt-4o-mini"], "Found 3 model(s).", 200
        )
        self.app._models_finished(result)
        self.assertEqual(self.app.model_combobox.get(), "my-custom-model")
        self.assertEqual(list(self.app.model_combobox.cget("values")), ["alpha", "beta", "gpt-4o-mini"])

    def test_fetch_success_autofills_first_model_when_empty(self):
        self.app.model_combobox.set("")
        result = summarizer.FetchModelsResult(True, ["alpha", "beta"], "Found 2 model(s).", 200)
        self.app._models_finished(result)
        self.assertEqual(self.app.model_combobox.get(), "alpha")

    def test_failure_keeps_values_and_scrubs_secret(self):
        result = summarizer.FetchModelsResult(
            False, [], f"HTTP 401: bad key {SENTINEL}", 401
        )
        self.app._models_finished(result)
        self.assertEqual(self.app.model_combobox.get(), "gpt-4o-mini")
        self.assertNotIn(SENTINEL, self.app.connection_status_label.cget("text"))
        self.assertNotIn(SENTINEL, self.app.activity_log.get("1.0", "end"))

    def test_fetch_runs_on_daemon_thread_and_disables_buttons(self):
        with patch.object(self.gui.threading, "Thread") as thread_cls:
            self.app.on_fetch_models()
        thread_cls.assert_called_once()
        self.assertTrue(thread_cls.call_args.kwargs["daemon"])
        self.assertTrue(self.app.fetching_models)
        self.assertEqual(self.app.fetch_models_button.cget("state"), "disabled")
        self.assertEqual(self.app.test_button.cget("state"), "disabled")
        self.app._models_finished(summarizer.FetchModelsResult(True, ["gpt-4o-mini"], "Found 1 model(s).", 200))
        self.assertEqual(self.app.fetch_models_button.cget("state"), "normal")
        self.assertEqual(self.app.test_button.cget("state"), "normal")

    def test_fetch_rejected_while_job_lock_is_held(self):
        self.assertTrue(self.app.job_controller.try_acquire("download"))
        with patch.object(self.gui.summarizer, "fetch_models") as fetch:
            self.app.on_fetch_models()
        fetch.assert_not_called()
        self.assertEqual(self.app.fetch_models_button.cget("state"), "normal")
        self.app.job_controller.release("download")

    def test_typed_model_is_saved_to_config(self):
        self.app.model_combobox.set("typed/model-id")
        saved = self.app._apply_settings()
        self.assertEqual(saved["ai_model"], "typed/model-id")

    def test_model_controls_unclipped_at_both_sizes(self):
        for width, height in ((1100, 720), (960, 640)):
            self.app.geometry(f"{width}x{height}")
            self.app.update_idletasks()
            self.app.update()
            self.app.tabs.set("Settings & Maintenance")
            self.app.update_idletasks()
            self.app.update()
            limit = self.app.settings_scroll.winfo_rootx() + self.app.settings_scroll.winfo_width()
            for widget in (
                self.app.model_combobox, self.app.fetch_models_button,
                self.app.save_ai_button, self.app.test_button,
            ):
                self.assertEqual(widget.winfo_manager(), "grid")
                self.assertGreater(widget.winfo_width(), 0, f"{width}x{height}")
                self.assertGreater(widget.winfo_height(), 0, f"{width}x{height}")
                self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(), limit + 2)


@unittest.skipUnless(sys.platform == "win32", "Tk checks run on the Windows desktop")
class AiSettingsSaveTests(unittest.TestCase):
    def setUp(self):
        import config_manager
        import gui
        import prompt_manager as pm

        self.gui = gui
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config_path = self.root / "config.json"
        config = dict(config_manager.DEFAULT_CONFIG)
        config["ai_api_key"] = SENTINEL
        prompt_file = self.root / "prompts.json"
        for patcher in (
            patch.object(gui, "load_config", return_value=(config, [])),
            patch.object(gui, "read_archive", return_value=set()),
            patch.object(config_manager, "CONFIG_PATH", self.config_path),
            patch.object(config_manager, "ensure_layout", lambda: None),
            patch.object(gui, "save_config", side_effect=config_manager.save_config),
            patch.object(pm, "PROMPTS_PATH", prompt_file),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app = gui.App(perform_version_check=False)
        self.addCleanup(self.app.on_close)
        self.app.tabs.set("Settings & Maintenance")
        self.app.update_idletasks()
        self.app.update()

    def _saved(self) -> dict:
        return json.loads(self.config_path.read_text(encoding="utf-8"))

    def test_save_ai_settings_button_persists_key_and_model(self):
        self.app.api_base_entry.delete(0, "end")
        self.app.api_base_entry.insert(0, "http://localhost:11434/v1")
        self.app.model_combobox.set("llama3.2")
        self.app.chunk_entry.delete(0, "end")
        self.app.chunk_entry.insert(0, "999999")
        self.app.save_ai_button.invoke()
        saved = self._saved()
        self.assertEqual(saved["ai_api_key"], SENTINEL)
        self.assertEqual(saved["ai_model"], "llama3.2")
        self.assertEqual(saved["ai_api_base_url"], "http://localhost:11434/v1")
        self.assertEqual(saved["ai_chunk_char_limit"], 120000)
        self.assertIs(saved["ai_export_pdf"], True)
        self.assertIn("Saved AI settings", self.app.connection_status_label.cget("text"))
        self.assertNotIn(SENTINEL, self.app.connection_status_label.cget("text"))
        self.assertNotIn(SENTINEL, self.app.activity_log.get("1.0", "end"))

    def test_dropdown_selection_auto_saves_and_clamps(self):
        self.app.chunk_entry.delete(0, "end")
        self.app.chunk_entry.insert(0, "12")
        self.app.on_model_selected("gpt-4o")
        saved = self._saved()
        self.assertEqual(saved["ai_model"], "gpt-4o")
        self.assertEqual(saved["ai_chunk_char_limit"], 8000)
        self.assertEqual(saved["ai_api_key"], SENTINEL)
        self.assertIn("Saved AI settings", self.app.connection_status_label.cget("text"))
        self.assertNotIn(SENTINEL, self.app.connection_status_label.cget("text"))


@unittest.skipUnless(sys.platform == "win32", "Tk checks run on the Windows desktop")
class CloseButtonTests(unittest.TestCase):
    def setUp(self):
        import config_manager
        import gui
        import prompt_manager as pm

        self.gui = gui
        prompt_file = Path(tempfile.gettempdir()) / "close_button_prompts.json"
        for patcher in (
            patch.object(gui, "load_config", return_value=(dict(config_manager.DEFAULT_CONFIG), [])),
            patch.object(gui, "read_archive", return_value=set()),
            patch.object(gui, "save_config", side_effect=lambda value: dict(value)),
            patch.object(pm, "PROMPTS_PATH", prompt_file),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(prompt_file.unlink, missing_ok=True)
        self.app = gui.App(perform_version_check=False)
        self.app.update_idletasks()
        self.app.update()

    def _assert_destroyed(self) -> None:
        try:
            exists = self.app.winfo_exists()
        except tk.TclError:
            exists = 0  # Tk interpreter destroyed with the window
        self.assertEqual(exists, 0)

    def test_close_destroys_window_when_idle(self):
        self.app.on_close()
        self.app.update_idletasks()
        self.app.update()
        self._assert_destroyed()

    def test_close_destroys_window_while_busy(self):
        self.app.job_controller.try_acquire("download")
        self.app.batch_running = True
        self.app.summary_running = True
        self.app.fetching_models = True
        self.app.testing_connection = True
        self.app.cancel_event.set()
        self.app.ai_cancel_event.set()
        self.app.on_close()
        self.app.update_idletasks()
        self.app.update()
        self._assert_destroyed()

    def test_all_background_threads_are_daemon(self):
        workers = [
            self.gui.BatchWorker(self.app, [], self.app.config,
                                 self.app.cancel_event, self.app.pause_event),
            self.gui.SummaryWorker(self.app, [], self.app.config, "exhaustive",
                                   None, self.app.ai_cancel_event),
        ]
        self.assertTrue(all(worker.daemon for worker in workers))

        with patch.object(self.gui.threading, "Thread") as thread_cls:
            self.app.on_update()
            self.app.job_controller.release("update")
            self.app.on_test_connection()
            self.app._connection_finished(True, "Connection OK")
            self.app.on_fetch_models()
        app_threads = [call for call in thread_cls.call_args_list if "daemon" in call.kwargs]
        self.assertGreaterEqual(len(app_threads), 3)
        for call in app_threads:
            self.assertTrue(call.kwargs["daemon"], call)
        self.app.on_close()


if __name__ == "__main__":
    unittest.main()
