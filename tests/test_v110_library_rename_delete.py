"""v1.10 Wave 2B TDD: Library rename/delete (isolated temp Output tree)."""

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
import library_index  # noqa: E402
import secret_vault  # noqa: E402
import ui_bridge  # noqa: E402

JPG_BYTES = b"\xff\xd8\xff\xe0" + b"fake-jpeg" * 4
PDF_BYTES = b"%PDF-1.4\n%fake\n"


def write_transcript(path: Path, *, title: str, channel: str, date: str, video_id: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        f"title: {title}\n"
        f"channel: {channel}\n"
        f"published: {date}\n"
        f"url: https://youtu.be/{video_id}\n"
        f"video_id: {video_id}\n"
        "---\n"
        f"# {title}\n\nBody text.\n",
        encoding="utf-8",
    )


class LibraryRenameDeleteTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.outside = self.root.parent / f"{self.root.name}-outside.md"
        self.outside.write_text("outside\n", encoding="utf-8")
        self.addCleanup(lambda: self.outside.unlink(missing_ok=True))

        channel_a = self.root / "ChannelA"
        for name in ("Transcript", "Summary", "assets"):
            (channel_a / name).mkdir(parents=True)
        self.transcript = channel_a / "Transcript" / "2026-01-10 - Alpha Video.md"
        write_transcript(
            self.transcript, title="Alpha Video", channel="ChannelA",
            date="2026-01-10", video_id="abcdefghijk",
        )
        self.summary_md = channel_a / "Summary" / "2026-01-10 - Alpha Video [Exhaustive].md"
        self.summary_md.write_text("# Summary: Alpha Video\n\nBody.\n", encoding="utf-8")
        self.summary_pdf = self.summary_md.with_suffix(".pdf")
        self.summary_pdf.write_bytes(PDF_BYTES)
        self.thumbnail = channel_a / "assets" / "abcdefghijk.jpg"
        self.thumbnail.write_bytes(JPG_BYTES)

        # Second item on the same date (collision target + delete survivor).
        self.beta = channel_a / "Transcript" / "2026-01-10 - Beta Video.md"
        write_transcript(
            self.beta, title="Beta Video", channel="ChannelA",
            date="2026-01-10", video_id="lmnopqrstuv",
        )
        # Summary-only item (no transcript) in its own channel folder.
        channel_b = self.root / "ChannelB" / "Summary"
        channel_b.mkdir(parents=True)
        self.solo_summary = channel_b / "2026-01-05 - Solo Notes [Brief].md"
        self.solo_summary.write_text("# Summary\n", encoding="utf-8")

        self.config = {"output_dir": str(self.root)}

    def _scan_by_id(self, item_id: str):
        items = library_index.scan_library(self.config)["items"]
        return next((item for item in items if item["id"] == item_id), None)

    def test_rename_success_keeps_summary_linked_and_thumbnail(self):
        updated = library_index.rename_library_item(
            self.config, "abcdefghijk", "Alpha Renamed"
        )
        self.assertEqual(updated["title"], "Alpha Renamed")
        self.assertEqual(updated["id"], "abcdefghijk")

        new_transcript = self.transcript.parent / "2026-01-10 - Alpha Renamed.md"
        self.assertFalse(self.transcript.exists())
        self.assertTrue(new_transcript.is_file())
        self.assertIn("# Alpha Renamed", new_transcript.read_text(encoding="utf-8"))
        self.assertIn("title: \"Alpha Renamed\"", new_transcript.read_text(encoding="utf-8"))

        new_summary = self.summary_md.parent / "2026-01-10 - Alpha Renamed [Exhaustive].md"
        self.assertFalse(self.summary_md.exists())
        self.assertTrue(new_summary.is_file())
        self.assertTrue(new_summary.with_suffix(".pdf").is_file())
        self.assertTrue(self.thumbnail.is_file())

        rescanned = self._scan_by_id("abcdefghijk")
        self.assertIsNotNone(rescanned)
        self.assertEqual(rescanned["title"], "Alpha Renamed")
        self.assertEqual(len(rescanned["summaries"]), 1)
        self.assertEqual(rescanned["summaries"][0]["preset_tag"], "Exhaustive")
        self.assertEqual(Path(rescanned["thumbnail_path"]), self.thumbnail.resolve())

    def test_rename_summary_only_item(self):
        before = library_index.scan_library(self.config)["items"]
        solo = next(item for item in before if item["title"] == "Solo Notes")
        updated = library_index.rename_library_item(self.config, solo["id"], "Solo Renamed")
        self.assertEqual(updated["title"], "Solo Renamed")
        renamed = self.solo_summary.parent / "2026-01-05 - Solo Renamed [Brief].md"
        self.assertTrue(renamed.is_file())
        self.assertFalse(self.solo_summary.exists())

    def test_rename_empty_title_rejected(self):
        with self.assertRaises(ValueError):
            library_index.rename_library_item(self.config, "abcdefghijk", "   ")
        self.assertTrue(self.transcript.is_file())

    def test_rename_title_with_path_separator_rejected(self):
        with self.assertRaises(ValueError):
            library_index.rename_library_item(self.config, "abcdefghijk", "Bad/Title")
        self.assertTrue(self.transcript.is_file())

    def test_rename_colliding_title_rejected_without_touching_files(self):
        with self.assertRaises(FileExistsError):
            library_index.rename_library_item(self.config, "abcdefghijk", "Beta Video")
        self.assertTrue(self.transcript.is_file())
        self.assertTrue(self.beta.is_file())
        self.assertTrue(self.summary_md.is_file())

    def test_delete_success_removes_only_item_files(self):
        result = library_index.delete_library_item(self.config, "abcdefghijk")
        self.assertTrue(result["deleted"])
        self.assertGreaterEqual(result["removed_files"], 3)
        self.assertFalse(self.transcript.exists())
        self.assertFalse(self.summary_md.exists())
        self.assertFalse(self.summary_pdf.exists())
        self.assertFalse(self.thumbnail.exists())
        # Survivor + shared folders remain.
        self.assertTrue(self.beta.is_file())
        self.assertTrue((self.root / "ChannelA").is_dir())
        items = library_index.scan_library(self.config)["items"]
        self.assertNotIn("abcdefghijk", [item["id"] for item in items])
        self.assertIn("lmnopqrstuv", [item["id"] for item in items])

    def test_delete_missing_item_is_clear_error(self):
        with self.assertRaises(FileNotFoundError):
            library_index.delete_library_item(self.config, "missing-id")

    def test_traversal_ids_rejected_and_nothing_deleted(self):
        with self.assertRaises(PermissionError):
            library_index.delete_library_item(self.config, str(self.outside))
        with self.assertRaises(PermissionError):
            library_index.rename_library_item(self.config, str(self.outside), "Hijacked")
        with self.assertRaises(PermissionError):
            library_index.delete_library_item(self.config, str(self.root))
        with self.assertRaises(PermissionError):
            library_index.delete_library_item(self.config, "..\\..\\outside.md")
        self.assertTrue(self.outside.is_file())
        self.assertTrue(self.root.is_dir())
        self.assertTrue(self.transcript.is_file())


class LibraryRenameDeleteBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        channel = self.root / "ChannelA" / "Transcript"
        self.transcript = channel / "2026-01-10 - Alpha Video.md"
        write_transcript(
            self.transcript, title="Alpha Video", channel="ChannelA",
            date="2026-01-10", video_id="abcdefghijk",
        )
        self.vault_patch = patch.object(
            secret_vault, "VAULT_PATH", self.root / "data" / "secrets.dat"
        )
        self.vault_patch.start()
        self.addCleanup(self.vault_patch.stop)
        self.save_patch = patch.object(
            config_manager, "save_config",
            side_effect=lambda config: config_manager.normalize_config(config)[0],
        )
        self.save_patch.start()
        self.addCleanup(self.save_patch.stop)
        config = dict(config_manager.DEFAULT_CONFIG)
        config["output_dir"] = str(self.root)
        self.bridge = ui_bridge.UiBridge(config=config)

    def test_bridge_rename_and_delete_envelopes(self):
        renamed = self.bridge.rename_library_item("abcdefghijk", "Bridge Renamed")
        self.assertTrue(renamed["ok"], renamed)
        self.assertEqual(renamed["data"]["item"]["title"], "Bridge Renamed")

        rejected = self.bridge.rename_library_item("abcdefghijk", "  ")
        self.assertFalse(rejected["ok"])

        deleted = self.bridge.delete_library_item("abcdefghijk")
        self.assertTrue(deleted["ok"], deleted)
        self.assertTrue(deleted["data"]["deleted"])

        missing = self.bridge.delete_library_item("abcdefghijk")
        self.assertFalse(missing["ok"])


if __name__ == "__main__":
    unittest.main()
