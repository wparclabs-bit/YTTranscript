"""v1.12.0 Wave 1 TDD: ui_language config core + UiBridge.set_ui_language.

Strict isolation: the DPAPI vault path and every config write are redirected
to a TemporaryDirectory; no real secret, audio device, data/ or output/ path
of the user is touched.
"""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config_manager  # noqa: E402
import secret_vault  # noqa: E402
import ui_bridge  # noqa: E402


class UiLanguageNormalizeTests(unittest.TestCase):
    def test_default_config_carries_ui_language_en(self):
        self.assertEqual(config_manager.DEFAULT_CONFIG["ui_language"], "en")
        # 40 pre-existing keys -> 41; safe payload adds notion_token_status/hint.
        self.assertEqual(len(config_manager.DEFAULT_CONFIG), 41)

    def test_normalize_config_accepts_en_and_id_case_insensitively(self):
        for raw, expected in (("en", "en"), ("EN", "en"), ("id", "id"), (" ID ", "id"), ("Id", "id")):
            with self.subTest(raw=raw):
                config, _ = config_manager.normalize_config({"ui_language": raw})
                self.assertEqual(config["ui_language"], expected)

    def test_normalize_config_falls_back_to_en_for_invalid_values(self):
        for raw in ("fr", "", "english", "indonesian", None, 123, True, ["id"]):
            with self.subTest(raw=raw):
                config, _ = config_manager.normalize_config({"ui_language": raw})
                self.assertEqual(config["ui_language"], "en")

    def test_normalize_config_defaults_when_key_is_missing(self):
        config, _ = config_manager.normalize_config({})
        self.assertEqual(config["ui_language"], "en")

    def test_safe_payload_config_keys_is_45(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault_patch = patch.object(secret_vault, "VAULT_PATH", Path(tmp) / "secrets.dat")
            save_patch = patch.object(
                config_manager, "save_config",
                side_effect=lambda cfg: config_manager.normalize_config(cfg)[0],
            )
            with vault_patch, save_patch:
                bridge = ui_bridge.UiBridge(config=dict(config_manager.DEFAULT_CONFIG))
                safe = bridge._safe_config()
        # 43 pre-M1.2 keys + vault_status/vault_warning (M1.2 hardening pass).
        self.assertEqual(len(safe), 45)
        self.assertEqual(safe["ui_language"], "en")


class SetUiLanguageBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.vault_patch = patch.object(
            secret_vault, "VAULT_PATH", Path(self.temporary.name) / "secrets.dat"
        )
        self.vault_patch.start()
        self.addCleanup(self.vault_patch.stop)
        self.saved: list[dict] = []

        def fake_save(cfg):
            self.saved.append(copy.deepcopy(cfg))
            return config_manager.normalize_config(cfg)[0]

        self.save_patch = patch.object(config_manager, "save_config", side_effect=fake_save)
        self.save_patch.start()
        self.addCleanup(self.save_patch.stop)
        config = dict(config_manager.DEFAULT_CONFIG)
        config.update({"ui_language": "en", "cookies_path": "C:/cookies.txt", "output_dir": "Output"})
        self.bridge = ui_bridge.UiBridge(config=config)

    def test_set_ui_language_persists_only_that_key(self):
        before = copy.deepcopy(self.bridge.config)
        result = self.bridge.set_ui_language(" ID ")
        self.assertEqual(result, {"ok": True, "ui_language": "id"})
        self.assertEqual(len(self.saved), 1)
        persisted = self.saved[0]
        self.assertEqual(persisted["ui_language"], "id")
        for key, value in before.items():
            if key == "ui_language":
                continue
            self.assertEqual(persisted[key], value, key)
        self.assertEqual(self.bridge.config["ui_language"], "id")

    def test_set_ui_language_accepts_en(self):
        self.bridge.set_ui_language("id")
        result = self.bridge.set_ui_language("EN")
        self.assertEqual(result, {"ok": True, "ui_language": "en"})
        self.assertEqual(self.bridge.config["ui_language"], "en")

    def test_set_ui_language_write_failure_is_write_failed_and_reverts(self):
        with patch.object(config_manager, "save_config", side_effect=OSError("disk full")):
            result = self.bridge.set_ui_language("id")
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error_code"], "WRITE_FAILED")
        self.assertNotEqual(result["error_code"], "PATH_DENIED")
        self.assertIn("disk full", result["error"])
        self.assertEqual(self.bridge.config["ui_language"], "en")

    def test_set_ui_language_rejects_invalid_without_writing(self):
        for raw in ("fr", "", "   ", None, 123, True, ["id"]):
            with self.subTest(raw=raw):
                self.saved.clear()
                result = self.bridge.set_ui_language(raw)
                self.assertFalse(result["ok"], result)
                self.assertEqual(result["error_code"], "INVALID_INPUT")
                self.assertTrue(result["error"].strip())
                self.assertEqual(self.saved, [])
                self.assertEqual(self.bridge.config["ui_language"], "en")


class BridgeErrorCodeStandardizationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        vault_patch = patch.object(
            secret_vault, "VAULT_PATH", Path(self.temporary.name) / "secrets.dat"
        )
        vault_patch.start()
        self.addCleanup(vault_patch.stop)
        save_patch = patch.object(
            config_manager, "save_config",
            side_effect=lambda cfg: config_manager.normalize_config(cfg)[0],
        )
        save_patch.start()
        self.addCleanup(save_patch.stop)
        config = dict(config_manager.DEFAULT_CONFIG)
        # Two profiles so delete reaches the unknown-profile branch instead of
        # the "cannot delete the last profile" guard.
        config["ai_profiles"] = [
            *config_manager.normalize_config(config)[0]["ai_profiles"],
            {
                "id": "extra-profile",
                "label": "Extra",
                "kind": "openai_compatible",
                "base_url": "https://example.com/v1",
                "default_model": "",
                "requires_key": True,
            },
        ]
        self.bridge = ui_bridge.UiBridge(config=config)

    def test_busy_when_another_job_is_active(self):
        self.assertTrue(self.bridge.job_controller.try_acquire("download"))
        try:
            result = self.bridge.start_download_batch("https://youtu.be/abcdefghijk")
        finally:
            self.bridge.job_controller.release("download")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_code"], "BUSY")
        self.assertIn("active", result["error"].lower())

    def test_invalid_settings_patch_is_invalid_input(self):
        result = self.bridge.save_settings("not-an-object")  # type: ignore[arg-type]
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_code"], "INVALID_INPUT")

    def test_unknown_provider_profile_is_not_found(self):
        result = self.bridge.delete_ai_profile("no-such-profile")
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error_code"], "NOT_FOUND")


class Wave2AErrorCodeTests(unittest.TestCase):
    """Wave 2A views surface stable codes (English messages preserved)."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        vault_patch = patch.object(
            secret_vault, "VAULT_PATH", Path(self.temporary.name) / "secrets.dat"
        )
        vault_patch.start()
        self.addCleanup(vault_patch.stop)
        save_patch = patch.object(
            config_manager, "save_config",
            side_effect=lambda cfg: config_manager.normalize_config(cfg)[0],
        )
        save_patch.start()
        self.addCleanup(save_patch.stop)
        prompts_patch = patch.object(
            ui_bridge.prompt_manager, "PROMPTS_PATH", Path(self.temporary.name) / "prompts.json"
        )
        prompts_patch.start()
        self.addCleanup(prompts_patch.stop)
        self.bridge = ui_bridge.UiBridge(
            config=dict(config_manager.DEFAULT_CONFIG),
            recordings_root=Path(self.temporary.name) / "recordings",
        )

    def test_recording_session_not_found_is_not_found(self):
        for result in (
            self.bridge.recover_recording_session("missing-session"),
            self.bridge.delete_recording_session("missing-session"),
        ):
            self.assertFalse(result["ok"], result)
            self.assertEqual(result["error_code"], "NOT_FOUND")
            self.assertIn("not found", result["error"].lower())

    def test_transcribe_recording_invalid_payload_is_invalid_input(self):
        for payload in (None, "nope", {}, {"session_id": "  "}):
            with self.subTest(payload=payload):
                result = self.bridge.transcribe_recording_session(payload)
                self.assertFalse(result["ok"], result)
                self.assertEqual(result["error_code"], "INVALID_INPUT")

    def test_rename_unknown_library_item_is_not_found(self):
        result = self.bridge.rename_library_item("missing-item", "New Title")
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error_code"], "NOT_FOUND")

    def test_read_document_missing_file_is_not_found(self):
        output_dir = Path(self.temporary.name) / "Output"
        output_dir.mkdir(parents=True, exist_ok=True)
        self.bridge.config["output_dir"] = str(output_dir)
        missing = output_dir / "missing.md"
        result = self.bridge.read_library_document(str(missing))
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error_code"], "NOT_FOUND")


class Wave2BSettingsErrorCodeTests(unittest.TestCase):
    """Wave 2B: Settings paths surface stable codes (English messages kept)."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        vault_patch = patch.object(
            secret_vault, "VAULT_PATH", Path(self.temporary.name) / "secrets.dat"
        )
        vault_patch.start()
        self.addCleanup(vault_patch.stop)
        save_patch = patch.object(
            config_manager, "save_config",
            side_effect=lambda cfg: config_manager.normalize_config(cfg)[0],
        )
        save_patch.start()
        self.addCleanup(save_patch.stop)
        prompts_patch = patch.object(
            ui_bridge.prompt_manager, "PROMPTS_PATH", Path(self.temporary.name) / "prompts.json"
        )
        prompts_patch.start()
        self.addCleanup(prompts_patch.stop)
        self.bridge = ui_bridge.UiBridge(config=dict(config_manager.DEFAULT_CONFIG))

    def test_save_settings_write_failure_is_write_failed(self):
        with patch.object(config_manager, "save_config", side_effect=OSError("disk full")):
            result = self.bridge.save_settings({})
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error_code"], "WRITE_FAILED")
        self.assertIn("disk full", result["error"])

    def test_unknown_preset_save_and_reset_are_not_found(self):
        for result in (
            self.bridge.save_preset("no-such-preset", "prompt"),
            self.bridge.reset_preset("no-such-preset"),
        ):
            self.assertFalse(result["ok"], result)
            self.assertEqual(result["error_code"], "NOT_FOUND")
            self.assertIn("Unknown preset", result["error"])

    def test_upsert_profile_locked_vault_is_vault_locked(self):
        with patch.object(
            secret_vault, "set_secret",
            side_effect=Exception("key is locked to another Windows PC/user"),
        ):
            result = self.bridge.upsert_ai_profile(
                {"label": "LockedProf", "transient_api_key": "sk-secret-value"}
            )
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error_code"], "VAULT_LOCKED")
        self.assertNotIn("sk-secret-value", result["error"])

    def test_set_stt_key_locked_vault_is_vault_locked(self):
        with patch.object(
            secret_vault, "set_secret",
            side_effect=Exception("The key is locked to another PC"),
        ):
            result = self.bridge.set_stt_api_key("deepgram", "dg-secret-value")
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error_code"], "VAULT_LOCKED")
        self.assertNotIn("dg-secret-value", result["error"])

    def test_delete_unknown_whisper_model_is_not_found(self):
        result = self.bridge.delete_whisper_model("no-such-model")
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error_code"], "NOT_FOUND")
        self.assertFalse(self.bridge.job_controller.is_active())

    def test_install_whisper_model_without_id_is_invalid_input(self):
        result = self.bridge.install_whisper_model("")
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error_code"], "INVALID_INPUT")
        self.assertFalse(self.bridge.job_controller.is_active())


if __name__ == "__main__":
    unittest.main()
