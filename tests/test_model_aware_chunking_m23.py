"""M2.3 (Issue #22): model-aware chunking + rich ai_saved_models presets.

All HTTP is mocked at the summarizer seam; no live network or real secrets.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config_manager  # noqa: E402
import exporters  # noqa: E402
import prompt_manager  # noqa: E402
import secret_vault  # noqa: E402
import shared_catalog  # noqa: E402
import summarizer  # noqa: E402
import ui_bridge  # noqa: E402

VIDEO_ID = "abc12345678"


def gemini_config(root: Path, **overrides) -> dict:
    """Normalized config whose active profile/model is Gemini 2.5 Flash."""
    raw = {
        "output_dir": str(root),
        "ai_profiles": [{
            "id": "gemini-test", "label": "Gemini Test", "kind": "gemini",
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "default_model": "gemini-2.5-flash", "requires_key": False,
        }],
        "ai_active_profile_id": "gemini-test",
        "ai_active_model": "gemini-2.5-flash",
        "ai_selected_preset": "exhaustive",
        "ai_chunk_char_limit": 30000,
    }
    raw.update(overrides)
    config, _ = config_manager.normalize_config(raw)
    return config


def write_transcript(root: Path, paragraphs: list[str], title: str = "Sample Video") -> Path:
    grouped = [{
        "title": "Transcript", "start_sec": 0,
        "paragraphs": [
            {"start_sec": index * 10, "text": text} for index, text in enumerate(paragraphs)
        ],
    }]
    metadata = {
        "title": title, "channel": "Chan", "video_id": VIDEO_ID,
        "url": f"https://www.youtube.com/watch?v={VIDEO_ID}", "upload_date": "20240102",
    }
    markdown = exporters.render_markdown(metadata, grouped, VIDEO_ID, thumbnail_saved=False)
    target = exporters.build_transcript_path(root, "Chan", "20240102", title)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(markdown, encoding="utf-8")
    return target


class ResolveEffectiveChunkLimitTests(unittest.TestCase):
    def test_large_context_model_adopts_recommended_at_default_limit(self):
        # Gemini 2.5 Flash: recommended 120000 chars in shared/models.json.
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit("gemini-2.5-flash", "gemini", 30000),
            120000,
        )
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit("claude-sonnet-4", "anthropic", 30000),
            90000,
        )

    def test_small_model_gets_smaller_safe_ceiling_for_custom_limit(self):
        # Mistral catalog entry: 32768 ctx / 8192 max-out ->
        # (32768 - 8192 - 2000) * 3 = 67728 safe ceiling.
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit("mistral", "openai_compatible", 120000),
            67728,
        )
        # At the untouched default it keeps its recommended 30000.
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit("mistral", "openai_compatible", 30000),
            30000,
        )

    def test_local_llama_prefix_match_uses_recommended(self):
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit("llama3.1:8b", "openai_compatible", 30000),
            60000,
        )

    def test_unknown_model_falls_back_to_defaults(self):
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit("my-custom-model-9000", None, 30000),
            30000,
        )
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit("my-custom-model-9000", None, 45000),
            45000,
        )

    def test_preset_override_wins_within_hard_bounds_and_ceiling(self):
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit(
                "gemini-2.5-flash", "gemini", 30000, preset_chunk_override=20000
            ),
            20000,
        )
        # Above the hard max -> clamped to AI_CHUNK_MAX (ceiling is larger).
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit(
                "gemini-2.5-flash", "gemini", 30000, preset_chunk_override=999999
            ),
            120000,
        )
        # Below the hard min -> floored to AI_CHUNK_MIN.
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit(
                "gemini-2.5-flash", "gemini", 30000, preset_chunk_override=100
            ),
            8000,
        )
        # Preset override is still capped by a small model's safe ceiling.
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit(
                "mistral", "openai_compatible", 30000, preset_chunk_override=120000
            ),
            67728,
        )

    def test_custom_user_limit_honored_but_capped_on_small_models(self):
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit("gemini-2.5-flash", "gemini", 45000),
            45000,
        )
        self.assertEqual(
            summarizer.resolve_effective_chunk_limit("mistral", "openai_compatible", 100000),
            67728,
        )

    def test_tiny_ceiling_floors_to_hard_min_never_breaks(self):
        caps = shared_catalog.ModelCapabilities(
            model_id="tiny", matched=True, matched_id="tiny",
            provider_kind="openai_compatible", context_window_tokens=1000,
            max_output_tokens=900, recommended_chunk_chars=500,
            supports_streaming=False,
        )
        with patch.object(
            shared_catalog, "resolve_model_capabilities", return_value=caps
        ):
            self.assertEqual(
                summarizer.resolve_effective_chunk_limit("tiny", "openai_compatible", 30000),
                8000,
            )

    def test_effective_limit_from_config_is_model_aware(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = gemini_config(Path(tmp))
            self.assertEqual(summarizer._effective_limit(config), 120000)


class RichSavedModelConfigTests(unittest.TestCase):
    def _config_with_saved(self, saved_entry: dict) -> dict:
        config, _ = config_manager.normalize_config({
            "ai_profiles": [dict(config_manager.PROVIDER_TEMPLATES[0])],
            "ai_active_profile_id": "openai-default",
            "ai_active_model": "gpt-4o",
            "ai_saved_models": [saved_entry],
        })
        return config

    def test_legacy_entry_without_overrides_loads_cleanly(self):
        config = self._config_with_saved({
            "profile_id": "openai-default", "model": "gpt-4o", "label": "Mine",
        })
        entry = config["ai_saved_models"][0]
        self.assertEqual(entry["label"], "Mine")
        self.assertIsNone(entry.get("chunk_char_limit"))
        self.assertIsNone(entry.get("max_tokens"))
        self.assertIsNone(entry.get("temperature"))
        self.assertIsNone(entry.get("prompt_preset_id"))

    def test_valid_overrides_persist_through_normalize(self):
        config = self._config_with_saved({
            "profile_id": "openai-default", "model": "gpt-4o",
            "chunk_char_limit": 20000, "max_tokens": 4096,
            "temperature": 0.7, "prompt_preset_id": "study",
        })
        entry = config["ai_saved_models"][0]
        self.assertEqual(entry["chunk_char_limit"], 20000)
        self.assertEqual(entry["max_tokens"], 4096)
        self.assertEqual(entry["temperature"], 0.7)
        self.assertEqual(entry["prompt_preset_id"], "study")

    def test_out_of_range_overrides_clamp_safely(self):
        config = self._config_with_saved({
            "profile_id": "openai-default", "model": "gpt-4o",
            "chunk_char_limit": 999999, "max_tokens": 10, "temperature": 9.5,
        })
        entry = config["ai_saved_models"][0]
        self.assertEqual(entry["chunk_char_limit"], 120000)
        self.assertEqual(entry["max_tokens"], 256)
        self.assertEqual(entry["temperature"], 2.0)

        config = self._config_with_saved({
            "profile_id": "openai-default", "model": "gpt-4o",
            "chunk_char_limit": 10, "max_tokens": 999999, "temperature": -1,
        })
        entry = config["ai_saved_models"][0]
        self.assertEqual(entry["chunk_char_limit"], 8000)
        self.assertEqual(entry["max_tokens"], 65536)
        self.assertEqual(entry["temperature"], 0.0)

    def test_invalid_overrides_become_none_not_crash(self):
        config = self._config_with_saved({
            "profile_id": "openai-default", "model": "gpt-4o",
            "chunk_char_limit": "abc", "max_tokens": "many",
            "temperature": "hot", "prompt_preset_id": "bad id!",
        })
        entry = config["ai_saved_models"][0]
        self.assertIsNone(entry.get("chunk_char_limit"))
        self.assertIsNone(entry.get("max_tokens"))
        self.assertIsNone(entry.get("temperature"))
        self.assertIsNone(entry.get("prompt_preset_id"))

    def test_update_saved_model_preset_helper(self):
        config = self._config_with_saved({
            "profile_id": "openai-default", "model": "gpt-4o",
        })
        saved_id = config["ai_saved_models"][0]["id"]
        updated = config_manager.update_saved_model_preset(
            config, saved_id,
            {"temperature": 0.35, "chunk_char_limit": 15000, "api_key": "sk-nope"},
        )
        self.assertIsNotNone(updated)
        self.assertEqual(updated["temperature"], 0.35)
        self.assertEqual(updated["chunk_char_limit"], 15000)
        self.assertNotIn("api_key", updated)
        # Clearing with None removes the override key (back to legacy shape).
        cleared = config_manager.update_saved_model_preset(
            config, saved_id, {"temperature": None}
        )
        self.assertNotIn("temperature", cleared)
        # Unknown id -> None, config untouched.
        self.assertIsNone(
            config_manager.update_saved_model_preset(config, "ghost::x", {"temperature": 1})
        )

    def test_active_saved_model_lookup(self):
        config = self._config_with_saved({
            "profile_id": "openai-default", "model": "gpt-4o", "temperature": 0.9,
        })
        active = config_manager.active_saved_model(config)
        self.assertIsNotNone(active)
        self.assertEqual(active["temperature"], 0.9)
        config["ai_active_model"] = "gpt-4o-mini"
        self.assertIsNone(config_manager.active_saved_model(config))


class SummarizeRuntimeM23Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        prompts_patcher = patch.object(
            prompt_manager, "PROMPTS_PATH", self.tmp / "prompts.json"
        )
        prompts_patcher.start()
        self.addCleanup(prompts_patcher.stop)

    def _capture_chat(self, calls: list):
        def fake_chat(endpoint, api_key, model, system_prompt, user_text, **kwargs):
            calls.append(kwargs)
            return "## Summary\n\nCaptured summary body."
        return fake_chat

    def test_saved_preset_chunk_temp_and_max_tokens_reach_chat(self):
        root = self.tmp / "Output"
        body = "word " * 5000  # ~25000 chars: single pass at 30000 default.
        source = write_transcript(root, [body])
        config = gemini_config(
            root,
            ai_saved_models=[{
                "id": "gemini-test::gemini-2.5-flash",
                "profile_id": "gemini-test", "model": "gemini-2.5-flash",
                "label": "Gemini Test · gemini-2.5-flash", "pinned_at": "",
                "chunk_char_limit": 8000, "max_tokens": 4096, "temperature": 0.7,
            }],
        )
        calls: list = []
        with patch.object(summarizer, "_chat_completion", side_effect=self._capture_chat(calls)):
            result = summarizer.summarize_file(source, config)
        self.assertEqual(result.status, "success", result.message)
        # Preset chunk override forces map-reduce despite the large model.
        self.assertGreater(result.chunks_used, 1)
        self.assertGreater(len(calls), 1)
        for kwargs in calls:
            self.assertEqual(kwargs.get("temperature"), 0.7)
            self.assertEqual(kwargs.get("max_tokens"), 4096)

    def test_gemini_default_limit_single_passes_long_transcript(self):
        root = self.tmp / "Output"
        body = "word " * 8000  # ~40000 chars: > 30000 default, < 120000 Gemini.
        source = write_transcript(root, [body])
        config = gemini_config(root)
        calls: list = []
        with patch.object(summarizer, "_chat_completion", side_effect=self._capture_chat(calls)):
            result = summarizer.summarize_file(source, config)
        self.assertEqual(result.status, "success", result.message)
        self.assertEqual(result.chunks_used, 1)
        self.assertEqual(len(calls), 1)

    def test_saved_prompt_preset_paired_when_no_explicit_preset(self):
        root = self.tmp / "Output"
        source = write_transcript(root, ["Short transcript body."])
        config = gemini_config(
            root,
            ai_saved_models=[{
                "id": "gemini-test::gemini-2.5-flash",
                "profile_id": "gemini-test", "model": "gemini-2.5-flash",
                "label": "x", "pinned_at": "", "prompt_preset_id": "study",
            }],
        )
        calls: list = []
        with patch.object(summarizer, "_chat_completion", side_effect=self._capture_chat(calls)):
            result = summarizer.summarize_file(source, config)
        self.assertEqual(result.status, "success", result.message)
        self.assertEqual(result.preset_key, "study")

    def test_deleted_saved_prompt_preset_falls_back_gracefully(self):
        root = self.tmp / "Output"
        source = write_transcript(root, ["Short transcript body."])
        config = gemini_config(
            root,
            ai_selected_preset="brief",
            ai_saved_models=[{
                "id": "gemini-test::gemini-2.5-flash",
                "profile_id": "gemini-test", "model": "gemini-2.5-flash",
                "label": "x", "pinned_at": "", "prompt_preset_id": "deleted-preset-xyz",
            }],
        )
        calls: list = []
        with patch.object(summarizer, "_chat_completion", side_effect=self._capture_chat(calls)):
            result = summarizer.summarize_file(source, config)
        self.assertEqual(result.status, "success", result.message)
        self.assertEqual(result.preset_key, "brief")


class UpdateSavedModelPresetBridgeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        patchers = [
            patch.object(config_manager, "CONFIG_PATH", root / "data" / "config.json"),
            patch.object(secret_vault, "VAULT_PATH", root / "data" / "secrets.dat"),
            patch.object(config_manager, "ensure_layout", lambda: None),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.bridge = ui_bridge.UiBridge(config=config_manager.normalize_config({})[0])
        pinned = self.bridge.toggle_saved_model("openai-default", "gpt-4o")
        self.assertTrue(pinned["ok"], pinned)

    def test_update_saved_model_preset_persists_clamped_overrides(self):
        result = self.bridge.update_saved_model_preset(
            "openai-default::gpt-4o",
            {"chunk_char_limit": 999999, "temperature": 0.7, "max_tokens": 2048},
        )
        self.assertTrue(result["ok"], result)
        entry = result["data"]["saved_model"]
        self.assertEqual(entry["chunk_char_limit"], 120000)
        self.assertEqual(entry["temperature"], 0.7)
        self.assertEqual(entry["max_tokens"], 2048)
        config = result["data"]["config"]
        self.assertEqual(config["ai_saved_models"][0]["temperature"], 0.7)

    def test_update_saved_model_preset_unknown_id_is_not_found(self):
        result = self.bridge.update_saved_model_preset(
            "ghost::nope", {"temperature": 0.7}
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result.get("error_code"), "NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
