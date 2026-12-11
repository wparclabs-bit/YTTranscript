"""Schema-v2 config migration + normalization tests (ADR 0009)."""

from __future__ import annotations

import json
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

SENTINEL = "sk-MIGRATION-TEST-SECRET-7777"


class IsolatedLayoutCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.config_path = root / "data" / "config.json"
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        patchers = [
            patch.object(config_manager, "CONFIG_PATH", self.config_path),
            patch.object(config_manager, "DATA_DIR", self.config_path.parent),
            patch.object(config_manager, "ensure_layout", lambda: None),
            patch.object(secret_vault, "VAULT_PATH", self.config_path.parent / "secrets.dat"),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_config(self, payload):
        self.config_path.write_text(json.dumps(payload), encoding="utf-8")

    def read_config_text(self):
        return self.config_path.read_text(encoding="utf-8")


class LegacyMigrationTests(IsolatedLayoutCase):
    def test_openai_legacy_key_migrated_to_vault_and_stripped_from_disk(self):
        self.write_config({
            "ai_api_base_url": "https://api.openai.com/v1",
            "ai_api_key": SENTINEL,
            "ai_model": "gpt-4o-mini",
        })
        config, _warnings = config_manager.load_config()

        self.assertNotIn("ai_api_key", config)
        on_disk = self.read_config_text()
        self.assertNotIn(SENTINEL, on_disk)
        self.assertNotIn("ai_api_key", json.loads(on_disk))

        profiles = config["ai_profiles"]
        self.assertEqual(len(profiles), 1)
        self.assertEqual(profiles[0]["kind"], "openai_compatible")
        self.assertEqual(config["ai_active_profile_id"], profiles[0]["id"])
        self.assertEqual(config["ai_active_model"], "gpt-4o-mini")

        plaintext, status = secret_vault.get_secret(profiles[0]["id"])
        self.assertEqual(status, "configured")
        self.assertEqual(plaintext, SENTINEL)

    def test_anthropic_and_gemini_kinds_inferred_from_legacy_url(self):
        cases = [
            ("https://api.anthropic.com/v1", "anthropic", "anthropic-default"),
            ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini", "gemini-default"),
            ("https://openrouter.ai/api/v1", "openai_compatible", "openrouter-default"),
            ("http://localhost:11434/v1", "openai_compatible", "openai-default"),
        ]
        for base_url, kind, profile_id in cases:
            with self.subTest(base_url=base_url):
                self.write_config({
                    "ai_api_base_url": base_url,
                    "ai_api_key": SENTINEL,
                    "ai_model": "some-model",
                })
                config, _ = config_manager.load_config()
                self.assertEqual(config["ai_profiles"][0]["kind"], kind)
                self.assertEqual(config["ai_profiles"][0]["id"], profile_id)
                self.assertNotIn(SENTINEL, self.read_config_text())

    def test_save_config_strips_accidental_legacy_key(self):
        config, _ = config_manager.normalize_config({})
        config["ai_api_key"] = SENTINEL  # accidental legacy key
        saved = config_manager.save_config(config)
        self.assertNotIn("ai_api_key", saved)
        self.assertNotIn(SENTINEL, self.read_config_text())
        plaintext, _status = secret_vault.get_secret(saved["ai_active_profile_id"])
        self.assertEqual(plaintext, SENTINEL)


class ProfileNormalizationTests(unittest.TestCase):
    def test_invalid_profiles_repaired_and_active_fallback(self):
        config, _ = config_manager.normalize_config({
            "ai_profiles": [
                {"id": "a", "label": "A", "kind": "bogus", "base_url": "https://x.test/v1/",
                 "default_model": "m1", "requires_key": "yes"},
                {"id": "a", "label": "dup", "kind": "anthropic"},
                "junk",
                {"label": "No Id", "kind": "gemini", "base_url": "https://g.test/v1beta",
                 "default_model": "g1"},
            ],
            "ai_active_profile_id": "missing-id",
            "ai_active_model": "",
        })
        ids = [p["id"] for p in config["ai_profiles"]]
        self.assertEqual(len(ids), 2)
        self.assertEqual(config["ai_profiles"][0]["kind"], "openai_compatible")
        self.assertTrue(config["ai_profiles"][0]["requires_key"])
        self.assertIn(config["ai_active_profile_id"], ids)

    def test_saved_and_recent_models_validated_deduped_capped(self):
        recent = [{"profile_id": "openai-default", "model": f"m{i}", "last_used_at": "2026-01-01"}
                  for i in range(25)]
        recent.append({"profile_id": "openai-default", "model": "m0"})  # duplicate
        recent.append({"profile_id": "ghost", "model": "nope"})
        config, _ = config_manager.normalize_config({
            "ai_profiles": [dict(config_manager.PROVIDER_TEMPLATES[0])],
            "ai_active_profile_id": "openai-default",
            "ai_recent_models": recent,
            "ai_saved_models": [
                {"profile_id": "openai-default", "model": "m1", "label": "Mine"},
                {"profile_id": "ghost", "model": "nope"},
            ],
        })
        self.assertEqual(len(config["ai_recent_models"]), 20)
        self.assertEqual(config["ai_recent_models"][0]["model"], "m0")
        self.assertEqual(len(config["ai_saved_models"]), 1)
        self.assertEqual(config["ai_saved_models"][0]["label"], "Mine")

    def test_mirrors_always_synced_from_active_profile(self):
        config, _ = config_manager.normalize_config({
            "ai_profiles": [
                dict(config_manager.PROVIDER_TEMPLATES[0]),
                {
                    "id": "anthropic-default", "label": "Anthropic Claude", "kind": "anthropic",
                    "base_url": "https://api.anthropic.com/v1",
                    "default_model": "claude-sonnet-4-20250514", "requires_key": True,
                },
            ],
            "ai_active_profile_id": "anthropic-default",
            "ai_active_model": "claude-x",
            "ai_api_base_url": "https://wrong.example/v1",
            "ai_model": "wrong-model",
        })
        self.assertEqual(config["ai_api_base_url"], "https://api.anthropic.com/v1")
        self.assertEqual(config["ai_model"], "claude-x")
        self.assertEqual(config["ai_active_model"], "claude-x")

    def test_helpers_record_toggle_remove(self):
        config, _ = config_manager.normalize_config({})
        config_manager.record_recent_model(config, "openai-default", "gpt-4o")
        config_manager.record_recent_model(config, "openai-default", "gpt-4o-mini")
        config_manager.record_recent_model(config, "openai-default", "gpt-4o")  # dedupe -> newest
        recent = config["ai_recent_models"]
        self.assertEqual([r["model"] for r in recent], ["gpt-4o", "gpt-4o-mini"])

        self.assertTrue(config_manager.toggle_saved_model(config, "openai-default", "gpt-4o"))
        self.assertEqual(len(config["ai_saved_models"]), 1)
        self.assertFalse(config_manager.toggle_saved_model(config, "openai-default", "gpt-4o"))
        self.assertEqual(config["ai_saved_models"], [])

        config_manager.remove_recent_model(config, "openai-default", "gpt-4o")
        self.assertEqual([r["model"] for r in config["ai_recent_models"]], ["gpt-4o-mini"])
        self.assertEqual(config_manager.get_active_profile(config)["id"], "openai-default")

    def test_templates_cover_all_kinds_and_local_no_key(self):
        templates = config_manager.builtin_provider_templates()
        kinds = {t["kind"] for t in templates}
        self.assertEqual(kinds, {"openai_compatible", "anthropic", "gemini"})
        labels = {t["label"] for t in templates}
        for expected in ("OpenAI", "NVIDIA NIM", "Anthropic Claude", "Google Gemini",
                         "OpenRouter", "Ollama (Local)"):
            self.assertIn(expected, labels)
        ollama = next(t for t in templates if t["label"] == "Ollama (Local)")
        self.assertFalse(ollama["requires_key"])
        # Every template ships a BLANK default model (user fetches/picks one).
        for template in templates:
            self.assertEqual(template["default_model"], "", template["label"])

    def test_nvidia_nim_template_shape(self):
        template = next(
            t for t in config_manager.builtin_provider_templates() if t["label"] == "NVIDIA NIM"
        )
        self.assertEqual(template["kind"], "openai_compatible")
        self.assertEqual(template["base_url"], "https://integrate.api.nvidia.com/v1")
        self.assertEqual(template["default_model"], "")
        self.assertTrue(template["requires_key"])

    def test_blank_model_preserved_and_rejected_from_lists(self):
        config, _ = config_manager.normalize_config({
            "ai_profiles": [dict(config_manager.PROVIDER_TEMPLATES[0])],
            "ai_active_profile_id": "openai-default",
            "ai_active_model": "",
            "ai_recent_models": [{"profile_id": "openai-default", "model": "", "last_used_at": "t"}],
            "ai_saved_models": [{"profile_id": "openai-default", "model": "  ", "label": "blank"}],
        })
        self.assertEqual(config["ai_active_model"], "")
        self.assertEqual(config["ai_model"], "")
        self.assertEqual(config["ai_profiles"][0]["default_model"], "")
        self.assertEqual(config["ai_recent_models"], [])
        self.assertEqual(config["ai_saved_models"], [])

        config_manager.record_recent_model(config, "openai-default", "")
        config_manager.record_recent_model(config, "openai-default", "   ")
        self.assertEqual(config["ai_recent_models"], [])
        self.assertFalse(config_manager.toggle_saved_model(config, "openai-default", ""))
        self.assertFalse(config_manager.toggle_saved_model(config, "openai-default", "  "))
        self.assertEqual(config["ai_saved_models"], [])


if __name__ == "__main__":
    unittest.main()
