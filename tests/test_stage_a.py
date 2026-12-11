"""Stage A unit tests: output layout, config schema and prompt presets."""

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
import exporters  # noqa: E402
import prompt_manager  # noqa: E402

VIDEO_ID = "abc12345678"  # 11-character YouTube ID
GROUPED = [{"title": "Transcript", "start_sec": 0, "paragraphs": []}]


class ExporterLayoutTests(unittest.TestCase):
    def test_transcript_path_uses_new_subfolder_and_sanitizes(self):
        path = exporters.build_transcript_path(
            Path("C:\\Portable"), "My Channel", "20240102", "Sample / Title: Part 1"
        )
        self.assertEqual(path.parent.name, "Transcript")
        self.assertEqual(path.parent.parent.name, "My Channel")
        self.assertEqual(path.name, "2024-01-02 - Sample Title Part 1.md")
        self.assertLessEqual(len(str(path)), 240)

    def test_summary_path_tag_sanitization_truncation_and_pdf(self):
        path = exporters.build_summary_path(
            Path("C:\\Portable"), "My Channel", "20240102", "A" * 300, "Study Notes"
        )
        self.assertEqual(path.parent.name, "Summary")
        self.assertLessEqual(len(str(path)), 240)
        self.assertTrue(path.name.startswith("2024-01-02 - "))
        self.assertTrue(path.name.endswith("[Study Notes].md"))

        tagged = exporters.build_summary_path(
            Path("C:\\Portable"), "My Channel", "20240102", "Title", "SOP/Unsafe:*?"
        )
        self.assertEqual(tagged.name, "2024-01-02 - Title [SOP Unsafe].md")

        pdf = exporters.build_summary_path(
            Path("C:\\Portable"), "My Channel", "20240102", "Title", "Brief", extension=".pdf"
        )
        self.assertEqual(pdf.suffix, ".pdf")
        self.assertTrue(pdf.name.endswith("[Brief].pdf"))
        self.assertTrue(pdf.name.startswith("2024-01-02 - "))

    def test_write_all_writes_transcript_with_relative_asset_link(self):
        def fake_thumbnail(metadata, video_id, dest_dir):
            destination = Path(dest_dir) / f"{video_id}.jpg"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"fake-jpeg")
            return destination

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(exporters, "download_thumbnail", side_effect=fake_thumbnail), \
                 patch.object(exporters, "append_archive", return_value=True), \
                 patch.object(exporters, "cleanup_temp"):
                result = exporters.write_all(
                    {"title": "Sample Video", "channel": "Chan", "upload_date": "20240102"},
                    [],
                    GROUPED,
                    {},
                    VIDEO_ID,
                    output_root=root,
                )

            self.assertEqual(result["md"].parent, root / "Chan" / "Transcript")
            self.assertEqual(result["md"].name, "2024-01-02 - Sample Video.md")
            self.assertEqual(result["summary_dir"], root / "Chan" / "Summary")
            text = result["md"].read_text(encoding="utf-8")
            self.assertIn(f"![Thumbnail](../assets/{VIDEO_ID}.jpg)", text)
            self.assertTrue((root / "Chan" / "assets" / f"{VIDEO_ID}.jpg").is_file())

    def test_discover_transcripts_supports_both_layouts_and_ignores_helpers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Output"
            legacy = root / "Chan" / "2020-01-01 - Legacy.md"
            new = root / "Chan" / "Transcript" / "2021-01-01 - New.md"
            other = root / "Chan2" / "Transcript" / "2022-01-01 - Other.md"
            summary = root / "Chan" / "Summary" / "2021-01-01 - New [Brief].md"
            asset = root / "Chan" / "assets" / "note.md"
            for path in (legacy, new, other, summary, asset):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("# test", encoding="utf-8")

            self.assertEqual(exporters.discover_transcripts(root), [legacy, new, other])
            self.assertEqual(exporters.discover_transcripts(root / "Chan"), [legacy, new])
            self.assertEqual(exporters.discover_transcripts([new, legacy, new]), [new, legacy])
            self.assertEqual(exporters.discover_transcripts(new), [new])
            self.assertEqual(exporters.discover_transcripts(summary), [])
            self.assertEqual(exporters.discover_transcripts(asset), [])
            self.assertEqual(exporters.discover_transcripts(None), [])


class ConfigSchemaTests(unittest.TestCase):
    def test_ai_defaults(self):
        config, warnings = config_manager.normalize_config({})
        self.assertIs(config["ai_auto_summarize"], False)
        self.assertEqual(config["ai_api_base_url"], "https://api.openai.com/v1")
        self.assertNotIn("ai_api_key", config)
        self.assertEqual(config["config_schema_version"], 2)
        self.assertEqual(config["ai_active_profile_id"], "openai-default")
        self.assertEqual(config["ai_profiles"][0]["kind"], "openai_compatible")
        self.assertEqual(config["ai_model"], "")
        self.assertEqual(config["ai_active_model"], "")
        self.assertEqual(config["ai_selected_preset"], "exhaustive")
        self.assertEqual(config["ai_chunk_char_limit"], 30000)
        self.assertIs(config["ai_export_pdf"], True)
        self.assertIs(config["ai_overwrite_existing"], False)
        self.assertEqual(warnings, [])

    def test_ai_normalization_and_clamps(self):
        config, warnings = config_manager.normalize_config({
            "ai_auto_summarize": "yes",
            "ai_export_pdf": "false",
            "ai_overwrite_existing": 1,
            "ai_chunk_char_limit": "999999",
            "ai_api_base_url": " https://example.test/v1/ ",
            "ai_model": "   ",
            "ai_api_key": "",
            "ai_selected_preset": "bogus",
        })
        self.assertIs(config["ai_auto_summarize"], True)
        self.assertIs(config["ai_export_pdf"], False)
        self.assertIs(config["ai_overwrite_existing"], True)
        self.assertEqual(config["ai_chunk_char_limit"], 120000)
        self.assertEqual(config["ai_api_base_url"], "https://example.test/v1")
        self.assertEqual(config["ai_model"], "")  # blank model preserved, not auto-filled
        self.assertNotIn("ai_api_key", config)
        self.assertEqual(config["ai_selected_preset"], "exhaustive")
        self.assertTrue(any("chunk" in message for message in warnings))

        low, _ = config_manager.normalize_config({"ai_chunk_char_limit": 1})
        self.assertEqual(low["ai_chunk_char_limit"], 8000)
        valid, _ = config_manager.normalize_config({"ai_chunk_char_limit": "45000"})
        self.assertEqual(valid["ai_chunk_char_limit"], 45000)
        self.assertTrue(any(message == "ai_chunk_char_limit was not a number; reset to default" for message in
                            config_manager.normalize_config({"ai_chunk_char_limit": "abc"})[1]))

    def test_legacy_keys_migrate_without_breaking_old_config(self):
        config, warnings = config_manager.normalize_config({
            "ai_summary_enabled": True,
            "ai_api_endpoint": "https://openrouter.ai/api/v1/chat/completions",
        })
        self.assertIs(config["ai_auto_summarize"], True)
        self.assertEqual(config["ai_api_base_url"], "https://openrouter.ai/api/v1")
        self.assertTrue(warnings)

        newer, _ = config_manager.normalize_config({
            "ai_summary_enabled": True,
            "ai_auto_summarize": False,
            "ai_api_endpoint": "https://legacy.test/v1/chat/completions",
            "ai_api_base_url": "https://new.test/v1",
        })
        self.assertIs(newer["ai_auto_summarize"], False)
        self.assertEqual(newer["ai_api_base_url"], "https://new.test/v1")

    def test_load_config_upgrades_legacy_file_on_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "ai_summary_enabled": True,
                "ai_api_endpoint": "https://openrouter.ai/api/v1/chat/completions",
            }), encoding="utf-8")
            with patch.object(config_manager, "CONFIG_PATH", path), \
                 patch.object(config_manager, "ensure_layout", lambda: None):
                config, _ = config_manager.load_config()
            self.assertIs(config["ai_auto_summarize"], True)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn("ai_auto_summarize", saved)
            self.assertIn("ai_selected_preset", saved)
            self.assertNotIn("ai_summary_enabled", saved)


class PromptManagerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "prompts.json"
        patcher = patch.object(prompt_manager, "PROMPTS_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_missing_file_is_autocreated_with_builtin_presets(self):
        presets = prompt_manager.load_presets()
        self.assertTrue(self.path.is_file())
        self.assertEqual([p["id"] for p in presets], list(config_manager.AI_PRESET_IDS))
        expected = {
            "exhaustive": ("Exhaustive Analyst", "Exhaustive"),
            "brief": ("Executive Brief", "Brief"),
            "study": ("Deep Study Notes", "Study Notes"),
            "sop": ("Actionable SOP / Playbook", "SOP"),
            "meeting_mom": ("Minutes of Meeting (MoM)", "MoM"),
            "flowchart": ("Editorial Flowchart", "Flowchart"),
            "custom": ("Custom Prompt", "Custom"),
        }
        for preset in presets:
            self.assertEqual((preset["name"], preset["file_tag"]), expected[preset["id"]])
            self.assertIn("output language", preset["system_prompt"].lower())
            self.assertIn("indonesian", preset["system_prompt"].lower())
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(len(payload["presets"]), len(config_manager.AI_PRESET_IDS))

    def test_edit_save_and_reload(self):
        prompt_manager.update_preset("brief", system_prompt="CUSTOM BRIEF INSTRUCTIONS")
        self.assertIn(
            "CUSTOM BRIEF INSTRUCTIONS",
            prompt_manager.get_preset("brief")["system_prompt"],
        )
        edited = prompt_manager.load_presets()
        edited[0]["name"] = "My Analyst"
        prompt_manager.save_presets(edited)
        self.assertEqual(prompt_manager.get_preset("exhaustive")["name"], "My Analyst")
        self.assertEqual(prompt_manager.get_preset("brief")["system_prompt"], "CUSTOM BRIEF INSTRUCTIONS")

    def test_reset_preset_and_reset_all(self):
        prompt_manager.update_preset("exhaustive", system_prompt="TEMP")
        prompt_manager.update_preset("brief", name="Renamed")
        restored = prompt_manager.reset_preset("exhaustive")
        self.assertEqual(restored[0]["system_prompt"], prompt_manager.DEFAULT_PRESETS[0]["system_prompt"])
        self.assertEqual(restored[1]["name"], "Renamed")
        with self.assertRaises(ValueError):
            prompt_manager.reset_preset("does-not-exist")
        all_defaults = prompt_manager.reset_all_presets()
        self.assertEqual(all_defaults, prompt_manager.default_presets())

    def test_corrupt_file_is_repaired(self):
        self.path.write_text("{not json", encoding="utf-8")
        presets = prompt_manager.load_presets()
        self.assertEqual(presets, prompt_manager.default_presets())
        json.loads(self.path.read_text(encoding="utf-8"))

    def test_prompts_contain_no_file_pdf_or_font_instructions(self):
        for preset in prompt_manager.DEFAULT_PRESETS:
            text = preset["system_prompt"].lower()
            for banned in ("pdf", "font", "create a file", "save the file"):
                self.assertNotIn(banned, text)


if __name__ == "__main__":
    unittest.main()
