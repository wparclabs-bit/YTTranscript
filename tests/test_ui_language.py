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

    def test_safe_payload_config_keys_is_43(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault_patch = patch.object(secret_vault, "VAULT_PATH", Path(tmp) / "secrets.dat")
            save_patch = patch.object(
                ui_bridge, "save_config",
                side_effect=lambda cfg: config_manager.normalize_config(cfg)[0],
            )
            with vault_patch, save_patch:
                bridge = ui_bridge.UiBridge(config=dict(config_manager.DEFAULT_CONFIG))
                safe = bridge._safe_config()
        self.assertEqual(len(safe), 43)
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

        self.save_patch = patch.object(ui_bridge, "save_config", side_effect=fake_save)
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
        with patch.object(ui_bridge, "save_config", side_effect=OSError("disk full")):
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
            ui_bridge, "save_config",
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


if __name__ == "__main__":
    unittest.main()
