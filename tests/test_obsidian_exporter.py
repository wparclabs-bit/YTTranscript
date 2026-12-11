"""v1.7.0 Stage 2 TDD: Obsidian vault exporter (ADR 0010 §2)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config_manager  # noqa: E402
import obsidian_exporter  # noqa: E402

SUMMARY = """# Summary: Sample Title

- **Title:** Sample Title
- **Channel:** Sample Channel
- **Date:** 2026-12-02
- **Source URL:** https://www.youtube.com/watch?v=abc123XYZ_- 
- **Preset:** Exhaustive Analyst [Exhaustive]

![Thumbnail](../assets/abc123XYZ_-.jpg)
![Diagram](diagrams/flow.svg)

Body with **bold** text.
"""


class ObsidianExporterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault = self.root / "Vault"
        self.vault.mkdir()
        self.summary_dir = self.root / "Output" / "Sample Channel" / "Summary"
        self.summary_dir.mkdir(parents=True)
        self.summary = self.summary_dir / "2026-12-02 - Sample Title [Exhaustive].md"
        self.summary.write_text(SUMMARY, encoding="utf-8")
        assets = self.summary_dir.parent / "assets"
        assets.mkdir()
        (assets / "abc123XYZ_-.jpg").write_bytes(b"\xff\xd8fake-jpeg")
        diagrams = self.summary_dir / "diagrams"
        diagrams.mkdir()
        (diagrams / "flow.svg").write_text("<svg></svg>", encoding="utf-8")

    def test_export_writes_frontmatter_and_copies_assets(self):
        result = obsidian_exporter.export_summary_to_obsidian(
            self.summary, str(self.vault), subfolder="YTTranscript"
        )
        self.assertTrue(result.ok, result.message)
        self.assertTrue(result.path)
        target = Path(result.path)
        self.assertEqual(target.parent, (self.vault / "YTTranscript").resolve())
        self.assertTrue(target.is_file())
        text = target.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"), text[:200])
        front = text.split("---", 2)[1]
        self.assertIn('title: "Sample Title"', front)
        self.assertIn('channel: "Sample Channel"', front)
        self.assertIn('video_id: "abc123XYZ_-"', front)
        self.assertIn("source_url:", front)
        self.assertIn("https://www.youtube.com/watch?v=abc123XYZ_-", front)
        self.assertIn("preset:", front)
        self.assertIn("exported_at:", front)
        self.assertIn("tags: [youtube, transcript-summary]", front)
        # Assets copied and links rewritten to the vault assets folder.
        copied = self.vault / "YTTranscript" / "assets"
        self.assertEqual((copied / "abc123XYZ_-.jpg").read_bytes(), b"\xff\xd8fake-jpeg")
        self.assertTrue((copied / "flow.svg").is_file())
        self.assertIn("(assets/abc123XYZ_-.jpg)", text)
        self.assertIn("(assets/flow.svg)", text)
        self.assertNotIn("../assets/", text)
        self.assertIn("Body with **bold** text.", text)
        # Source file untouched.
        self.assertEqual(self.summary.read_text(encoding="utf-8"), SUMMARY)

    def test_missing_vault_is_structured_error(self):
        result = obsidian_exporter.export_summary_to_obsidian(
            self.summary, str(self.root / "nope")
        )
        self.assertFalse(result.ok)
        self.assertIn("vault", result.message.lower())
        self.assertIsNone(result.path)

    def test_empty_vault_is_structured_error(self):
        result = obsidian_exporter.export_summary_to_obsidian(self.summary, "")
        self.assertFalse(result.ok)
        self.assertTrue(result.message)

    def test_missing_summary_is_structured_error(self):
        result = obsidian_exporter.export_summary_to_obsidian(
            self.root / "missing.md", str(self.vault)
        )
        self.assertFalse(result.ok)
        self.assertIn("not found", result.message.lower())

    def test_subfolder_traversal_rejected(self):
        result = obsidian_exporter.export_summary_to_obsidian(
            self.summary, str(self.vault), subfolder="../outside"
        )
        self.assertFalse(result.ok)
        self.assertFalse((self.root / "outside").exists())

    def test_existing_frontmatter_stripped_and_not_duplicated(self):
        self.summary.write_text(
            "---\ntitle: \"Old\"\nvideo_id: \"old-id\"\n---\n\n" + SUMMARY,
            encoding="utf-8",
        )
        result = obsidian_exporter.export_summary_to_obsidian(self.summary, str(self.vault))
        self.assertTrue(result.ok, result.message)
        text = Path(result.path).read_text(encoding="utf-8")
        self.assertEqual(text.count("\n---\n"), 1, text[:500])
        self.assertNotIn("old-id\" \n", text)
        self.assertIn('video_id: "abc123XYZ_-"', text)

    def test_config_defaults_and_normalization(self):
        self.assertEqual(config_manager.DEFAULT_CONFIG["obsidian_vault_dir"], "")
        self.assertEqual(config_manager.DEFAULT_CONFIG["obsidian_subfolder"], "YTTranscript")
        self.assertIs(config_manager.DEFAULT_CONFIG["obsidian_auto_export"], False)
        config, _ = config_manager.normalize_config({})
        self.assertEqual(config["obsidian_vault_dir"], "")
        self.assertEqual(config["obsidian_subfolder"], "YTTranscript")
        self.assertIs(config["obsidian_auto_export"], False)
        config, _ = config_manager.normalize_config(
            {
                "obsidian_vault_dir": "  D:\\Vault  ",
                "obsidian_subfolder": "  Notes/YT ",
                "obsidian_auto_export": "true",
            }
        )
        self.assertEqual(config["obsidian_vault_dir"], "D:\\Vault")
        self.assertEqual(config["obsidian_subfolder"], "Notes/YT")
        self.assertIs(config["obsidian_auto_export"], True)
        # Empty subfolder falls back to the default.
        config, _ = config_manager.normalize_config({"obsidian_subfolder": "   "})
        self.assertEqual(config["obsidian_subfolder"], "YTTranscript")


if __name__ == "__main__":
    unittest.main()
