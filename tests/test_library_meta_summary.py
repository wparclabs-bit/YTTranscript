"""v1.11 Wave 1 TDD: library_index source_type + _MetaSummaries isolation."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import library_index  # noqa: E402
import meta_summarizer  # noqa: E402

PDF_BYTES = b"%PDF-1.4\n%fake\n"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def transcript_text(
    *, title: str, channel: str, date: str, video_id: str,
    source_type: str | None = None, language: str = "en", body: str = "Body text here.",
) -> str:
    lines = [
        "---",
        f"title: {title}",
        f"channel: {channel}",
        f"published: {date}",
        f"url: https://youtu.be/{video_id}",
        f"video_id: {video_id}",
        f"language: {language}",
    ]
    if source_type:
        lines.append(f"source_type: {source_type}")
    lines += ["---", f"# {title}", "", body, ""]
    return "\n".join(lines)


def meta_text(
    *,
    title: str,
    date: str = "2026-01-12",
    mode: str = "master_guide",
    mode_label: str = "Master Guide",
    meta_id: str | None = None,
    body: str = "Meta body [S1].",
) -> str:
    lines = [
        "---",
        f'title: "{title}"',
        'source_type: "meta_summary"',
    ]
    if meta_id is not None:
        lines.append(f'meta_id: "{meta_id}"')
    lines += [
        f'date: "{date}"',
        f'mode: "{mode}"',
        f'mode_label: "{mode_label}"',
        'focus_topic: "tutorial wajib"',
        'output_language: "id"',
        'strategy: "direct"',
        "source_count: 2",
        "invalid_citations_stripped: 0",
        "sources:",
        '  - ref: "S1"',
        '    id: "abcdefghijk"',
        '    title: "Alpha Video"',
        '    channel: "ChannelA"',
        '    date: "2026-01-10"',
        '    source_type: "youtube"',
        '    url: "https://youtu.be/abcdefghijk"',
        "---",
        f"# {title}",
        "",
        body,
        "",
    ]
    return "\n".join(lines)


class LibraryMetaSummaryScanTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.config = {"output_dir": str(self.root)}

        # YouTube channel (default source_type when frontmatter omits it)
        write(
            self.root / "ChannelA" / "Transcript" / "2026-01-10 - Alpha Video.md",
            transcript_text(title="Alpha Video", channel="ChannelA", date="2026-01-10", video_id="abcdefghijk"),
        )
        write(
            self.root / "ChannelA" / "Summary" / "2026-01-10 - Alpha Video [Exhaustive].md",
            "# Summary: Alpha Video\n\nBody.\n",
        )
        # Frontmatter source_type wins over youtube path fallback
        write(
            self.root / "ChannelA" / "Transcript" / "2026-01-10 - Odd Typed.md",
            transcript_text(title="Odd Typed", channel="ChannelA", date="2026-01-10", video_id="oddtyped111", source_type="local_media"),
        )
        # Meeting event group (path fallback -> meeting)
        write(
            self.root / "_Meetings" / "Team Sync" / "Transcript" / "2026-01-11 - Team Sync.md",
            transcript_text(title="Team Sync", channel="Team Sync", date="2026-01-11", video_id="", source_type=None),
        )
        write(
            self.root / "_Meetings" / "Team Sync" / "Summary" / "Team Sync_Exhaustive.md",
            "# Summary\n\nMeeting notes body.\n",
        )
        # Local media event group (path fallback -> local_media)
        write(
            self.root / "_LocalMedia" / "Recording One" / "Transcript" / "2026-01-11 - Recording One.md",
            transcript_text(title="Recording One", channel="Recording One", date="2026-01-11", video_id=""),
        )
        # Meta summary with stable meta_id + sibling pdf. Title/date deliberately
        # collide with Alpha Video to prove isolation from channel matching.
        self.meta_md = write(
            self.root / "_MetaSummaries" / "2026-01-10 - Alpha Video [Master Guide].md",
            meta_text(title="Alpha Video", meta_id="meta-abc123valid"),
        )
        self.meta_pdf = self.meta_md.with_suffix(".pdf")
        self.meta_pdf.write_bytes(PDF_BYTES)
        # Second meta: hash id + date only from filename prefix
        self.meta2_md = write(
            self.root / "_MetaSummaries" / "2026-01-15 - Second Meta [Comparison Matrix].md",
            "---\n"
            'title: "Second Meta"\n'
            'source_type: "meta_summary"\n'
            'mode: "comparison_matrix"\n'
            'mode_label: "Comparison Matrix"\n'
            'focus_topic: ""\n'
            'output_language: "en"\n'
            'strategy: "map_reduce"\n'
            "source_count: 3\n"
            "invalid_citations_stripped: 1\n"
            "sources:\n"
            '  - ref: "S1"\n'
            '    id: "x1"\n'
            '    title: "One"\n'
            '    channel: "Ch"\n'
            '    date: "2026-01-01"\n'
            '    source_type: "meeting"\n'
            '    url: ""\n'
            "---\n"
            "# Second Meta\n\nBody.\n",
        )
        # Invalid meta_id should fall back to hash id
        self.meta3_md = write(
            self.root / "_MetaSummaries" / "2026-01-16 - Third Meta [Study QA].md",
            meta_text(title="Third Meta", date="2026-01-16", mode="study_qa", mode_label="Study / Q&A Pack", meta_id="not valid!!"),
        )

    def _by_title(self, title):
        items = library_index.scan_library(self.config)["items"]
        return [item for item in items if item["title"] == title]

    def test_source_type_detection(self):
        by_id = {i["id"]: i for i in library_index.scan_library(self.config)["items"] if i.get("video_id")}
        self.assertEqual(by_id["abcdefghijk"]["source_type"], "youtube")
        self.assertEqual(by_id["oddtyped111"]["source_type"], "local_media")

        all_items = library_index.scan_library(self.config)["items"]
        meeting = next(i for i in all_items if i["title"] == "Team Sync")
        self.assertEqual(meeting["source_type"], "meeting")
        local = next(i for i in all_items if i["title"] == "Recording One")
        self.assertEqual(local["source_type"], "local_media")
        for item in all_items:
            self.assertIn(item["source_type"], {"youtube", "meeting", "local_media", "meta_summary"})

    def test_meta_summaries_indexed_in_isolation(self):
        items = library_index.scan_library(self.config)["items"]
        metas = [i for i in items if i["source_type"] == "meta_summary"]
        self.assertEqual(len(metas), 3)

        first = next(i for i in metas if i["id"] == "meta-abc123valid")
        self.assertEqual(first["channel"], "Meta-Summaries")
        self.assertEqual(first["date"], "2026-01-12")  # frontmatter date wins over filename 2026-01-10
        self.assertEqual(first["url"], "")
        self.assertEqual(first["video_id"], "")
        self.assertEqual(first["transcript_path"], "")
        self.assertEqual(first["thumbnail_path"], "")
        self.assertEqual(len(first["summaries"]), 1)
        self.assertEqual(first["summaries"][0]["preset_tag"], "Master Guide")
        self.assertEqual(Path(first["summaries"][0]["md_path"]), self.meta_md.resolve())
        self.assertEqual(Path(first["summaries"][0]["pdf_path"]), self.meta_pdf.resolve())
        self.assertIn("mtime", first["summaries"][0])
        self.assertIn("updated_at", first["summaries"][0])
        meta = first["meta"]
        self.assertEqual(meta["mode"], "master_guide")
        self.assertEqual(meta["focus_topic"], "tutorial wajib")
        self.assertEqual(meta["output_language"], "id")
        self.assertEqual(meta["strategy"], "direct")
        self.assertEqual(int(meta["source_count"]), 2)
        self.assertEqual(meta["sources"][0]["ref"], "S1")
        self.assertEqual(meta["sources"][0]["id"], "abcdefghijk")
        self.assertEqual(meta["sources"][0]["url"], "https://youtu.be/abcdefghijk")

        second = next(i for i in metas if i["title"] == "Second Meta")
        self.assertTrue(second["id"].startswith("meta-"))
        self.assertEqual(len(second["id"]), len("meta-") + 16)
        self.assertEqual(second["date"], "2026-01-15")  # filename prefix fallback
        self.assertIsNone(second["summaries"][0]["pdf_path"])

        # The youtube Alpha item must NOT absorb the meta file as a summary.
        youtube_alpha = next(i for i in items if i["id"] == "abcdefghijk")
        self.assertEqual(len(youtube_alpha["summaries"]), 1)
        self.assertEqual(youtube_alpha["summaries"][0]["preset_tag"], "Exhaustive")
        self.assertEqual(youtube_alpha["source_type"], "youtube")
        self.assertNotIn(str(self.meta_md.resolve()), [s["md_path"] for s in youtube_alpha["summaries"]])

    def test_rename_meta_summary_moves_md_pdf_and_rewrites_title(self):
        updated = library_index.rename_library_item(self.config, "meta-abc123valid", "Renamed Meta")
        self.assertEqual(updated["title"], "Renamed Meta")
        self.assertEqual(updated["source_type"], "meta_summary")
        new_md = self.root / "_MetaSummaries" / "2026-01-10 - Renamed Meta [Master Guide].md"
        self.assertFalse(self.meta_md.exists())
        self.assertFalse(self.meta_pdf.exists())
        self.assertTrue(new_md.is_file())
        self.assertTrue(new_md.with_suffix(".pdf").is_file())
        text = new_md.read_text(encoding="utf-8")
        self.assertIn('title: "Renamed Meta"', text)
        self.assertIn("# Renamed Meta", text)

    def test_rename_meta_collision_rejected_without_touching(self):
        # Second Meta shares date 2026-01-15? No: make collision by renaming
        # Second Meta to Third Meta's title is wrong date; instead create same-date pair.
        same_date = write(
            self.root / "_MetaSummaries" / "2026-01-15 - Other Meta [Comparison Matrix].md",
            meta_text(title="Other Meta", date="2026-01-15", mode="comparison_matrix", mode_label="Comparison Matrix"),
        )
        metas = [i for i in library_index.scan_library(self.config)["items"] if i["source_type"] == "meta_summary"]
        second = next(i for i in metas if i["title"] == "Second Meta")
        with self.assertRaises(FileExistsError):
            library_index.rename_library_item(self.config, second["id"], "Other Meta")
        self.assertTrue(self.meta2_md.is_file())
        self.assertTrue(same_date.is_file())

    def test_delete_meta_summary_removes_only_own_md_pdf(self):
        result = library_index.delete_library_item(self.config, "meta-abc123valid")
        self.assertTrue(result["deleted"])
        self.assertGreaterEqual(result["removed_files"], 2)
        self.assertFalse(self.meta_md.exists())
        self.assertFalse(self.meta_pdf.exists())
        self.assertTrue(self.meta2_md.is_file())
        # Source youtube item untouched
        self.assertTrue((self.root / "ChannelA" / "Transcript" / "2026-01-10 - Alpha Video.md").is_file())

    def test_rename_and_delete_source_do_not_touch_meta(self):
        library_index.rename_library_item(self.config, "abcdefghijk", "Alpha Source Renamed")
        self.assertTrue(self.meta_md.is_file())
        self.assertIn("# Alpha Video", self.meta_md.read_text(encoding="utf-8"))

        library_index.delete_library_item(self.config, "abcdefghijk")
        self.assertTrue(self.meta_md.is_file())
        self.assertTrue(self.meta_pdf.is_file())

    def test_meta_frontmatter_sources_roundtrip_difficult_titles(self):
        # Audit: source_type must always be a non-empty string on every record.
        for item in library_index.scan_library(self.config)["items"]:
            self.assertIsInstance(item.get("source_type"), str)
            self.assertTrue(item["source_type"].strip())

        body_a = " ".join(f"alfa{i}" for i in range(80))
        body_b = " ".join(f"beta{i}" for i in range(80))
        title_a = "Belajar: \"Python\" & 'Dasar' [Part 1]"
        title_b = "Lanjutan: \"Python\" & 'Dasar' [Part 2]"
        channel_a = "Chan: \"Alpha\" 'Beta'"
        write(
            self.root / "DifficultChan" / "Transcript" / "2026-01-10 - Difficult One.md",
            transcript_text(title=title_a, channel=channel_a, date="2026-01-10", video_id="difficult01", body=body_a),
        )
        write(
            self.root / "DifficultChan" / "Transcript" / "2026-01-10 - Difficult Two.md",
            transcript_text(title=title_b, channel="NormalChan", date="2026-01-10", video_id="difficult02", body=body_b),
        )

        def fake_chat(resolved, system, user, **kwargs):
            return "Synthesis [S1] [S2]."

        with patch.object(meta_summarizer, "chat_completion", fake_chat):
            result = meta_summarizer.generate_meta_summary(
                self.config, ["difficult01", "difficult02"], title="Roundtrip Meta",
                output_language="en", provider_config=SimpleNamespace(model="fake"),
            )

        items = library_index.scan_library(self.config)["items"]
        for item in items:
            self.assertIsInstance(item.get("source_type"), str)
            self.assertTrue(item["source_type"].strip())
        generated = next(item for item in items if item["id"] == result["id"])
        self.assertEqual(
            generated["meta"]["sources"],
            [
                {
                    "ref": "S1", "id": "difficult01", "title": title_a, "channel": channel_a,
                    "date": "2026-01-10", "source_type": "youtube",
                    "url": "https://youtu.be/difficult01",
                },
                {
                    "ref": "S2", "id": "difficult02", "title": title_b, "channel": "NormalChan",
                    "date": "2026-01-10", "source_type": "youtube",
                    "url": "https://youtu.be/difficult02",
                },
            ],
        )

    def test_meta_traversal_rejected(self):
        outside = self.root.parent / f"{self.root.name}-outside-meta.md"
        outside.write_text("outside\n", encoding="utf-8")
        self.addCleanup(lambda: outside.unlink(missing_ok=True))
        with self.assertRaises(PermissionError):
            library_index.delete_library_item(self.config, str(outside))
        with self.assertRaises(PermissionError):
            library_index.rename_library_item(self.config, str(outside), "Hijacked")
        self.assertTrue(outside.is_file())
        self.assertTrue(self.meta_md.is_file())


if __name__ == "__main__":
    unittest.main()
