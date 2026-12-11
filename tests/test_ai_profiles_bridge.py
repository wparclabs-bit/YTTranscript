"""Write-only bridge tests for Provider Profiles + DPAPI vault (ADR 0009)."""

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

import ai_providers  # noqa: E402
import config_manager  # noqa: E402
import secret_vault  # noqa: E402
import ui_bridge  # noqa: E402

SENTINEL = "sk-BRIDGE-TEST-SECRET-9999"


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload


class BridgeProfileBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.config_path = root / "data" / "config.json"
        self.vault_path = root / "data" / "secrets.dat"
        patchers = [
            patch.object(config_manager, "CONFIG_PATH", self.config_path),
            patch.object(secret_vault, "VAULT_PATH", self.vault_path),
            patch.object(config_manager, "ensure_layout", lambda: None),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.bridge = ui_bridge.UiBridge(config=config_manager.normalize_config({})[0])

    def bootstrap_config(self):
        result = self.bridge.get_bootstrap()
        self.assertTrue(result["ok"], result)
        return result["data"]["config"]


class WriteOnlyKeyTests(BridgeProfileBase):
    def test_set_key_returns_hint_only_and_stores_encrypted(self):
        result = self.bridge.set_profile_api_key("openai-default", SENTINEL)
        self.assertTrue(result["ok"], result)
        self.assertNotIn(SENTINEL, json.dumps(result))
        data = result["data"]
        self.assertEqual(data["api_key_status"], "configured")
        self.assertEqual(data["api_key_hint"], "sk-B••••")
        self.assertNotIn(SENTINEL, self.vault_path.read_text(encoding="utf-8"))

        config = self.bootstrap_config()
        self.assertNotIn(SENTINEL, json.dumps(config))
        self.assertNotIn("ai_api_key", config)
        active = config["ai_profiles"][0]
        self.assertEqual((active["api_key_status"], active["api_key_hint"]), ("configured", "sk-B••••"))

    def test_clear_key_returns_missing(self):
        self.bridge.set_profile_api_key("openai-default", SENTINEL)
        result = self.bridge.clear_profile_api_key("openai-default")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["api_key_status"], "missing")
        self.assertEqual(result["data"]["api_key_hint"], "")
        self.assertEqual(secret_vault.get_secret("openai-default"), (None, "missing"))

    def test_locked_other_pc_status_blanks_hint(self):
        self.bridge.set_profile_api_key("openai-default", SENTINEL)

        def locked(_blob):
            raise secret_vault.VaultError("locked")

        with patch.object(secret_vault, "_custom_unprotect", locked):
            config = self.bootstrap_config()
            active = config["ai_profiles"][0]
            self.assertEqual(active["api_key_status"], "locked_other_pc")
            self.assertEqual(active["api_key_hint"], "")
            self.assertNotIn(SENTINEL, json.dumps(config))

    def test_log_events_scrub_vault_and_transient_secrets(self):
        events = []
        bridge = ui_bridge.UiBridge(
            config=config_manager.normalize_config({})[0],
            emit=lambda kind, payload: events.append((kind, payload)),
        )
        bridge.set_profile_api_key("openai-default", SENTINEL)
        bridge.emit("log", {"level": "INFO", "scope": "test",
                            "message": f"used {SENTINEL} and sk-TRANSIENTKEY123", "ts": 1.0})
        serialized = json.dumps(events)
        self.assertNotIn(SENTINEL, serialized)
        self.assertNotIn("sk-TRANSIENTKEY123", serialized.replace("[REDACTED]", ""))
        self.assertIn("[REDACTED]", serialized)


class ProfileCrudTests(BridgeProfileBase):
    def test_upsert_switch_toggle_and_delete(self):
        created = self.bridge.upsert_ai_profile({
            "label": "Claude Work",
            "kind": "anthropic",
            "base_url": "https://api.anthropic.com/v1",
            "default_model": "claude-sonnet-4-20250514",
            "requires_key": True,
        })
        self.assertTrue(created["ok"], created)
        profile_id = created["data"]["profile"]["id"]
        self.assertNotIn(SENTINEL, json.dumps(created))

        switched = self.bridge.set_active_ai_selection(profile_id, "claude-sonnet-4-20250514")
        self.assertTrue(switched["ok"], switched)
        self.assertEqual(switched["data"]["config"]["ai_active_profile_id"], profile_id)

        pinned = self.bridge.toggle_saved_model(profile_id, "claude-sonnet-4-20250514")
        self.assertTrue(pinned["data"]["saved"])
        self.assertEqual(len(pinned["data"]["saved_models"]), 1)
        unpinned = self.bridge.toggle_saved_model(profile_id, "claude-sonnet-4-20250514")
        self.assertFalse(unpinned["data"]["saved"])

        self.bridge.set_profile_api_key(profile_id, SENTINEL)
        deleted = self.bridge.delete_ai_profile(profile_id)
        self.assertTrue(deleted["ok"], deleted)
        self.assertEqual(secret_vault.get_secret(profile_id), (None, "missing"))
        config = self.bootstrap_config()
        self.assertEqual(config["ai_active_profile_id"], "openai-default")
        self.assertEqual([p["id"] for p in config["ai_profiles"]], ["openai-default"])

    def test_active_profile_switch_never_snaps_back(self):
        """3 -> 1 stays 1 across repeated bootstrap polls and a disk reload."""
        created = []
        for slot in (2, 3):
            result = self.bridge.upsert_ai_profile({
                "label": f"Slot {slot}",
                "kind": "openai_compatible",
                "base_url": "https://example.test/v1",
                "default_model": f"model-{slot}",
                "requires_key": False,
            })
            self.assertTrue(result["ok"], result)
            created.append(result["data"]["profile"]["id"])

        third = self.bridge.set_active_ai_selection(created[-1], "model-3")
        self.assertTrue(third["ok"], third)
        self.assertEqual(third["data"]["config"]["ai_active_profile_id"], created[-1])

        first = self.bridge.set_active_ai_selection("openai-default", "gpt-4o-mini")
        self.assertTrue(first["ok"], first)
        self.assertEqual(first["data"]["config"]["ai_active_profile_id"], "openai-default")
        self.assertEqual(first["data"]["config"]["ai_active_model"], "gpt-4o-mini")

        # The App polls get_bootstrap() after a save to refresh STT readiness;
        # those polls must never resurrect the previously saved profile.
        for _ in range(2):
            config = self.bootstrap_config()
            self.assertEqual(config["ai_active_profile_id"], "openai-default")
            self.assertEqual(config["ai_active_model"], "gpt-4o-mini")

        reloaded, _warnings = config_manager.load_config()
        self.assertEqual(reloaded["ai_active_profile_id"], "openai-default")
        self.assertEqual(reloaded["ai_active_model"], "gpt-4o-mini")

    def test_upsert_with_transient_key_unifies_model_and_saves_key(self):
        result = self.bridge.upsert_ai_profile({
            "id": "openai-default",
            "label": "OpenAI Work",
            "kind": "openai_compatible",
            "base_url": "https://api.openai.com/v1",
            "default_model": "gpt-4.1",
            "requires_key": True,
            "transient_api_key": SENTINEL,
        })
        self.assertTrue(result["ok"], result)
        self.assertNotIn(SENTINEL, json.dumps(result))
        self.assertEqual(result["data"]["profile"]["default_model"], "gpt-4.1")
        self.assertEqual(result["data"]["profile"]["api_key_status"], "configured")
        self.assertEqual(secret_vault.get_secret("openai-default")[0], SENTINEL)

    def test_cannot_delete_last_profile(self):
        result = self.bridge.delete_ai_profile("openai-default")
        self.assertFalse(result["ok"])
        self.assertIn("last", result["error"].lower())

    def test_remove_recent_model(self):
        config_manager.record_recent_model(self.bridge.config, "openai-default", "gpt-4o")
        result = self.bridge.remove_recent_model("openai-default", "gpt-4o")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["recent_models"], [])


class TestConnectionBridgeTests(BridgeProfileBase):
    def test_transient_key_success_records_recent_and_never_echoes_key(self):
        created = self.bridge.upsert_ai_profile({
            "label": "Anthropic Claude", "kind": "anthropic",
            "base_url": "https://api.anthropic.com/v1",
            "default_model": "claude-sonnet-4-20250514", "requires_key": True,
        })
        profile_id = created["data"]["profile"]["id"]

        def fake_post(url, **kwargs):
            self.assertEqual(kwargs["headers"]["x-api-key"], SENTINEL)
            return FakeResponse(200, {"content": [{"type": "text", "text": "OK"}]})

        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            result = self.bridge.test_ai_connection({
                "profile_id": profile_id,
                "transient_api_key": SENTINEL,
                "model": "claude-sonnet-4-20250514",
            })
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["data"]["ok"], result)
        self.assertNotIn(SENTINEL, json.dumps(result))

        config = self.bootstrap_config()
        recent = config["ai_recent_models"]
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["profile_id"], profile_id)
        self.assertEqual(recent[0]["model"], "claude-sonnet-4-20250514")

    def test_saved_key_used_for_fetch_models_without_transient(self):
        self.bridge.set_profile_api_key("openai-default", SENTINEL)
        seen = {}

        def fake_get(url, **kwargs):
            seen["url"] = url
            seen["headers"] = kwargs["headers"]
            return FakeResponse(200, {"data": [{"id": "gpt-4o-mini"}]})

        with patch.object(ai_providers.requests, "get", side_effect=fake_get):
            result = self.bridge.fetch_ai_models({"profile_id": "openai-default"})
        self.assertTrue(result["data"]["ok"], result)
        self.assertEqual(seen["headers"]["Authorization"], f"Bearer {SENTINEL}")

    def test_fetch_models_uses_draft_url_and_transient_key(self):
        seen = {}

        def fake_get(url, **kwargs):
            seen["url"] = url
            seen["headers"] = kwargs["headers"]
            return FakeResponse(200, {"data": [{"id": "draft-model"}]})

        with patch.object(ai_providers.requests, "get", side_effect=fake_get):
            result = self.bridge.fetch_ai_models({
                "profile_id": "openai-default",
                "kind": "openai_compatible",
                "base_url": "https://draft.example/v1",
                "model": "draft-model",
                "transient_api_key": SENTINEL,
            })
        self.assertTrue(result["data"]["ok"], result)
        self.assertTrue(seen["url"].startswith("https://draft.example/v1/"), seen["url"])
        self.assertEqual(seen["headers"]["Authorization"], f"Bearer {SENTINEL}")
        self.assertNotIn(SENTINEL, json.dumps(result))
        self.assertNotIn(SENTINEL, json.dumps(result))

    def test_legacy_positional_signature_still_works(self):
        def fake_post(url, **kwargs):
            return FakeResponse(200, {"choices": [{"message": {"content": "OK"}}]})

        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            result = self.bridge.test_ai_connection(
                "https://api.openai.com/v1", SENTINEL, "gpt-4o-mini"
            )
        self.assertTrue(result["data"]["ok"], result)
        self.assertNotIn(SENTINEL, json.dumps(result))


if __name__ == "__main__":
    unittest.main()
