"""v1.11 Wave 1 TDD: meta_summarizer preflight, prompts, execution (fake LLM)."""

from __future__ import annotations

import math
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import library_index  # noqa: E402
import meta_summarizer  # noqa: E402


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def make_transcript(
    root: Path, channel: str, filename: str, *, title: str, video_id: str,
    body: str, language: str = "en", date: str = "2026-01-10",
) -> Path:
    text = (
        "---\n"
        f"title: {title}\n"
        f"channel: {channel}\n"
        f"published: {date}\n"
        f"url: https://youtu.be/{video_id}\n"
        f"video_id: {video_id}\n"
        f"language: {language}\n"
        "---\n"
        f"# {title}\n\n{body}\n"
    )
    return write(root / channel / "Transcript" / filename, text)


def distinct_body(seed: str, *, lines: int = 12, words_per_line: int = 12) -> str:
    out = []
    for i in range(lines):
        words = [f"{seed}w{i}_{j}" for j in range(words_per_line)]
        out.append(" ".join(words))
    return "\n".join(out)


class MetaFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.config = {"output_dir": str(self.root), "ai_chunk_char_limit": 30000}
        self.fake_provider = SimpleNamespace(model="fake-model", kind="openai_compatible")

    def add_video(self, n: int, *, body: str | None = None, language: str = "en", title: str | None = None, video_id: str | None = None, channel: str = "ChannelA") -> str:
        vid = video_id or f"video{n:06d}x"
        body = body if body is not None else distinct_body(f"t{n}")
        make_transcript(
            self.root, channel, f"2026-01-10 - {title or f'Video {n}'}.md",
            title=title or f"Video {n}", video_id=vid, body=body, language=language,
        )
        return vid

    def scan_ids(self):
        return {i["id"]: i for i in library_index.scan_library(self.config)["items"]}


class PreflightValidationTests(MetaFixture):
    def setUp(self):
        super().setUp()
        self.id1 = self.add_video(1)
        self.id2 = self.add_video(2)

    def test_too_few(self):
        with self.assertRaises(meta_summarizer.MetaSummaryError) as ctx:
            meta_summarizer.inspect_meta_sources(self.config, [self.id1])
        self.assertEqual(ctx.exception.code, "META_TOO_FEW_SOURCES")

    def test_too_many(self):
        with self.assertRaises(meta_summarizer.MetaSummaryError) as ctx:
            meta_summarizer.inspect_meta_sources(self.config, [f"dummy{i}" for i in range(11)])
        self.assertEqual(ctx.exception.code, "META_TOO_MANY_SOURCES")

    def test_duplicate_item_ids(self):
        with self.assertRaises(meta_summarizer.MetaSummaryError) as ctx:
            meta_summarizer.inspect_meta_sources(self.config, [self.id1, self.id2, self.id1])
        self.assertEqual(ctx.exception.code, "META_TOO_MANY_DUPLICATES")

    def test_missing_source(self):
        with self.assertRaises(meta_summarizer.MetaSummaryError) as ctx:
            meta_summarizer.inspect_meta_sources(self.config, [self.id1, "missing-id"])
        self.assertEqual(ctx.exception.code, "META_SOURCE_NOT_FOUND")

    def test_meta_summary_input_rejected(self):
        write(
            self.root / "_MetaSummaries" / "2026-01-12 - Some Meta [Master Guide].md",
            '---\ntitle: "Some Meta"\nsource_type: "meta_summary"\ndate: "2026-01-12"\nmode: "master_guide"\n---\n# Some Meta\n\nBody.\n',
        )
        items = library_index.scan_library(self.config)["items"]
        meta = next(i for i in items if i["source_type"] == "meta_summary")
        with self.assertRaises(meta_summarizer.MetaSummaryError) as ctx:
            meta_summarizer.inspect_meta_sources(self.config, [self.id1, meta["id"]])
        self.assertEqual(ctx.exception.code, "META_INVALID_SOURCE_TYPE")

    def test_invalid_mode(self):
        calls = []
        def fake(resolved, system, user, **kw):
            calls.append(user)
            return "x"
        with patch.object(meta_summarizer, "chat_completion", fake):
            with self.assertRaises(meta_summarizer.MetaSummaryError) as ctx:
                meta_summarizer.generate_meta_summary(
                    self.config, [self.id1, self.id2], mode="bogus_mode",
                    provider_config=self.fake_provider,
                )
        self.assertEqual(ctx.exception.code, "META_INVALID_MODE")
        self.assertEqual(calls, [])

    def test_no_usable_content(self):
        tiny1 = self.add_video(3, body="one two three four five")
        tiny2 = self.add_video(4, body="alpha beta gamma delta")
        def fake(resolved, system, user, **kw):
            raise AssertionError("chat must not be called")
        with patch.object(meta_summarizer, "chat_completion", fake):
            with self.assertRaises(meta_summarizer.MetaSummaryError) as ctx:
                meta_summarizer.generate_meta_summary(
                    self.config, [tiny1, tiny2], provider_config=self.fake_provider,
                )
        self.assertEqual(ctx.exception.code, "META_NO_USABLE_CONTENT")


class PreflightDetectionTests(MetaFixture):
    def test_nine_tutorials_plus_one_music(self):
        ids = []
        for n in range(1, 10):
            # distinct substantive vocabulary per tutorial
            ids.append(self.add_video(n, title=f"Tutorial Topic {n} Guide"))
        lyric_lines = "\n".join(["♪ la la love song tonight ♪"] * 20 + ["[Music] instrumental break plays here"] * 5 + [f"unique lyric line {i} about dancing under moonlight" for i in range(10)])
        music_id = self.add_video(
            10, title="Some Artist - Love Song (Official Music Video)",
            body=lyric_lines, channel="Some Artist - Topic", video_id="musicvid001",
        )
        result = meta_summarizer.inspect_meta_sources(self.config, ids + [music_id])
        self.assertEqual(result["sources"][-1]["source_ref"], "S10")
        music_src = result["sources"][-1]
        codes = [w["code"] for w in music_src["warnings"]]
        self.assertIn("music_or_lyrics", codes)
        self.assertFalse(music_src["recommended_selected"])
        for src in result["sources"][:9]:
            self.assertNotIn("music_or_lyrics", [w["code"] for w in src["warnings"]])
            self.assertTrue(src["recommended_selected"])
        self.assertEqual(result["usable_count"], 10)
        self.assertGreaterEqual(result["flagged_count"], 1)

    def test_empty_or_too_short_thresholds(self):
        short_id = self.add_video(1, body=" ".join(["word"] * 10))
        warn_id = self.add_video(2, body=distinct_body("warnbody", lines=3, words_per_line=10))  # 30 words
        ok_id = self.add_video(3, body=distinct_body("okbody", lines=10, words_per_line=10))
        result = meta_summarizer.inspect_meta_sources(self.config, [short_id, warn_id, ok_id])
        by_ref = {s["id"]: s for s in result["sources"]}
        short_warn = next(w for w in by_ref[short_id]["warnings"] if w["code"] == "empty_or_too_short")
        self.assertEqual(short_warn["severity"], "error")
        self.assertFalse(by_ref[short_id]["recommended_selected"])
        warn_warn = next(w for w in by_ref[warn_id]["warnings"] if w["code"] == "empty_or_too_short")
        self.assertEqual(warn_warn["severity"], "warning")
        self.assertTrue(by_ref[warn_id]["recommended_selected"])
        self.assertNotIn("empty_or_too_short", [w["code"] for w in by_ref[ok_id]["warnings"]])
        self.assertEqual(result["usable_count"], 2)

    def test_possible_duplicate_same_video_id_via_paths(self):
        body_a = distinct_body("alphaunique", lines=10, words_per_line=10)
        body_b = distinct_body("betaunique", lines=10, words_per_line=10)
        p1 = make_transcript(self.root, "ChanA", "2026-01-10 - Dup One.md", title="Dup One", video_id="sharedvid01", body=body_a)
        p2 = make_transcript(self.root, "ChanB", "2026-01-10 - Dup Two.md", title="Dup Two", video_id="sharedvid01", body=body_b)
        ok = self.add_video(9, body=distinct_body("okother", lines=10, words_per_line=10))
        result = meta_summarizer.inspect_meta_sources(self.config, [str(p1.resolve()), str(p2.resolve()), ok])
        dup_sources = [s for s in result["sources"] if any(w["code"] == "possible_duplicate" for w in s["warnings"])]
        self.assertTrue(dup_sources)
        for s in dup_sources:
            warn = next(w for w in s["warnings"] if w["code"] == "possible_duplicate")
            self.assertIn("duplicate_of", warn)
        self.assertEqual(len(dup_sources), 2)

    def test_possible_duplicate_jaccard(self):
        body = distinct_body("identicalbody", lines=12, words_per_line=12)
        id_a = self.add_video(1, body=body, video_id="jaccardaa1")
        id_b = self.add_video(2, body=body, video_id="jaccardbb1")
        id_c = self.add_video(3, body=distinct_body("differentzz", lines=12, words_per_line=12), video_id="jaccardcc1")
        result = meta_summarizer.inspect_meta_sources(self.config, [id_a, id_b, id_c])
        by_id = {s["id"]: s for s in result["sources"]}
        self.assertIn("possible_duplicate", [w["code"] for w in by_id[id_a]["warnings"]])
        self.assertIn("possible_duplicate", [w["code"] for w in by_id[id_b]["warnings"]])
        self.assertNotIn("possible_duplicate", [w["code"] for w in by_id[id_c]["warnings"]])

    def test_summary_only_fallback(self):
        chan = self.root / "SoloChan" / "Summary"
        chan.mkdir(parents=True)
        summary_body = distinct_body("summaryonly", lines=10, words_per_line=12)
        (chan / "2026-01-05 - Solo Notes [Brief].md").write_text(f"# Solo Notes\n\n{summary_body}\n", encoding="utf-8")
        ok1 = self.add_video(1)
        ok2 = self.add_video(2)
        items = library_index.scan_library(self.config)["items"]
        solo = next(i for i in items if i["title"] == "Solo Notes")
        result = meta_summarizer.inspect_meta_sources(self.config, [ok1, ok2, solo["id"]])
        src = result["sources"][2]
        self.assertEqual(src["content_origin"], "summary_only")
        codes = [w["code"] for w in src["warnings"]]
        self.assertIn("summary_only", codes)
        warn = next(w for w in src["warnings"] if w["code"] == "summary_only")
        self.assertEqual(warn["severity"], "info")
        self.assertGreater(src["word_count"], 50)

    def test_counts_strategy_and_language(self):
        body_en = distinct_body("englishmetrics", lines=5, words_per_line=10)
        id1 = self.add_video(1, body=distinct_body("enone", lines=5, words_per_line=10), language="en")
        id2 = self.add_video(2, body=body_en, language="en")
        result = meta_summarizer.inspect_meta_sources(self.config, [id1, id2])
        src2 = result["sources"][1]
        self.assertEqual(src2["char_count"], len(body_en))
        self.assertEqual(src2["est_tokens"], math.ceil(len(body_en) / 4))
        self.assertEqual(src2["detected_language"], "en")
        self.assertEqual(result["strategy"], "direct")
        self.assertEqual(result["char_limit"], 30000)
        self.assertEqual(result["recommended_output_language"], "en")
        self.assertEqual(result["total_chars"], sum(s["char_count"] for s in result["sources"]))
        self.assertEqual(result["total_est_tokens"], sum(s["est_tokens"] for s in result["sources"]))

        # map_reduce strategy with small raw limit
        cfg = dict(self.config, ai_chunk_char_limit=100)
        result2 = meta_summarizer.inspect_meta_sources(cfg, [id1, id2])
        self.assertEqual(result2["strategy"], "map_reduce")
        self.assertEqual(result2["char_limit"], 100)

    def test_recommended_language_indonesian_majority(self):
        id_body = ("ini adalah penjelasan yang sangat penting untuk memahami topik ini dan juga cara menerapkannya dengan benar dalam praktik sehari hari yang nyata. " * 4)
        a = self.add_video(1, body=id_body, language="id")
        b = self.add_video(2, body=id_body + " tambahan unik kedua", language="id")
        c = self.add_video(3, body=distinct_body("englishone", lines=6, words_per_line=12), language="en")
        result = meta_summarizer.inspect_meta_sources(self.config, [a, b, c])
        self.assertEqual(result["sources"][0]["detected_language"], "id")
        self.assertEqual(result["recommended_output_language"], "id")

    def test_heuristic_indonesian_without_language_metadata(self):
        # No parsed language (empty) -> body heuristic should detect Indonesian.
        id_body = ("kami akan menjelaskan bagaimana cara ini bekerja dan mengapa hal itu penting untuk diikuti dengan langkah yang benar dan jelas. " * 6)
        path = write(
            self.root / "ChanX" / "Transcript" / "2026-01-10 - Indo Heuristic.md",
            f"---\ntitle: Indo Heuristic\nchannel: ChanX\npublished: 2026-01-10\nurl: https://youtu.be/heurist001\nvideo_id: heurist001\n---\n# Indo Heuristic\n\n{id_body}\n",
        )
        ok = self.add_video(5, body=distinct_body("heurok", lines=8, words_per_line=12), language="en")
        result = meta_summarizer.inspect_meta_sources(self.config, ["heurist001", ok])
        self.assertEqual(result["sources"][0]["detected_language"], "id")


class PromptContractTests(unittest.TestCase):
    def test_map_prompt_contract(self):
        prompt = meta_summarizer._build_map_system_prompt("belajar python", "id")
        self.assertIn("strict research analyst", prompt.lower())
        self.assertIn("signal filter", prompt.lower())
        for token in ("CONTENT_CLASS", "SUBSTANTIVE", "MUSIC_OR_LYRICS", "PROMO_OR_SPAM", "LOW_SIGNAL_NOISE", "FRAGMENT_OR_UNUSABLE"):
            self.assertIn(token, prompt)
        self.assertIn("RELEVANCE_TO_ANCHOR", prompt)
        for token in ("DIRECT", "PARTIAL", "OFF_TOPIC"):
            self.assertIn(token, prompt)
        self.assertIn("PRIMARY_TOPIC", prompt)
        self.assertIn("KEY_CLAIMS_AND_EVIDENCE", prompt)
        self.assertIn("UNIQUE_NUANCES_OR_CAVEATS", prompt)
        self.assertIn("belajar python", prompt)
        self.assertIn("MUSIC_OR_LYRICS", prompt)
        # hard rule: no metaphorical extraction for songs
        lowered = prompt.lower()
        self.assertTrue("metaphor" in lowered or "metafor" in lowered)

    def test_synthesis_prompt_all_modes_and_rules(self):
        for mode, specid in meta_summarizer.META_MODES.items():
            with self.subTest(mode=mode):
                self.assertEqual(specid["id"], mode)
                self.assertTrue(specid["label"])
                self.assertTrue(specid["file_tag"])
                prompt_en = meta_summarizer._build_synthesis_system_prompt(mode, "panel surya", "en", "", 3)
                self.assertIn("Skipped & Outlier Sources", prompt_en)
                self.assertIn("[S1, S4]", prompt_en)
                self.assertIn("[S3]", prompt_en)  # range upper bound S{source_count}
                self.assertIn("panel surya", prompt_en)
                self.assertIn("100%", prompt_en)
                self.assertIn("Multi-Topic Fallback", prompt_en)
                self.assertIn("INCLUDED", prompt_en)
                self.assertIn("EXCLUDED", prompt_en)
                # at least one blueprint heading from EN blueprint present
                first_heading = next((ln.strip() for ln in specid["blueprint_en"].splitlines() if ln.strip().startswith("#")), "")
                if first_heading:
                    self.assertIn(first_heading, prompt_en)

                prompt_id = meta_summarizer._build_synthesis_system_prompt(mode, "panel surya", "id", "fokus tabel", 3)
                self.assertIn("Sumber Dilewati & Outlier", prompt_id)
                self.assertIn("Bahasa Indonesia", prompt_id)
                self.assertIn("fokus tabel", prompt_id)
                first_id = next((ln.strip() for ln in specid["blueprint_id"].splitlines() if ln.strip().startswith("#")), "")
                if first_id:
                    self.assertIn(first_id, prompt_id)

    def test_sanitize_citations(self):
        cleaned, invalid = meta_summarizer.sanitize_citations("[S1] ok [S0] gone [S99] gone [S2, S15] kept [S2, S3] fine", 3)
        self.assertIn("[S1]", cleaned)
        self.assertNotIn("[S0]", cleaned)
        self.assertNotIn("S99", cleaned)
        self.assertIn("[S2]", cleaned)
        self.assertNotIn("S15", cleaned)
        self.assertIn("[S2, S3]", cleaned)
        self.assertEqual(invalid, 3)


class ExecutionTests(MetaFixture):
    def setUp(self):
        super().setUp()
        self.id1 = self.add_video(1, title="Alpha Video", video_id="abcdefghijk")
        self.id2 = self.add_video(2, title="Beta Video", video_id="lmnopqrstuv")

    def test_direct_execution_post_processing_and_progress(self):
        calls = []
        events = []
        synthesis = (
            "## Executive Summary\n\nTemuan utama [S1] dan [S0] dan [S99] serta [S2, S15] selesai.\n\n"
            "## Source Index\n\n| ID | Title |\n| S9 | Fake |"
        )
        def fake(resolved, system, user, **kw):
            calls.append((system, user, kw))
            self.assertIn("=== [S1] ===", user)
            self.assertIn("=== [S2] ===", user)
            self.assertIn("Preflight Flags:", user)
            return synthesis

        def progress(**kw):
            events.append(kw)

        with patch.object(meta_summarizer, "chat_completion", fake):
            result = meta_summarizer.generate_meta_summary(
                self.config, [self.id1, self.id2], mode="master_guide",
                focus_topic="topik uji", output_language="en", title="My Meta Title",
                provider_config=self.fake_provider, progress_cb=progress,
            )
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["strategy"], "direct")
        self.assertEqual(result["mode"], "master_guide")
        self.assertEqual(result["invalid_citations_stripped"], 3)
        md_path = Path(result["md_path"])
        self.assertTrue(md_path.is_file())
        self.assertEqual(md_path.parent.name, "_MetaSummaries")
        self.assertRegex(md_path.name, r"^\d{4}-\d{2}-\d{2} - My Meta Title \[Master Guide\]\.md$")
        text = md_path.read_text(encoding="utf-8")
        self.assertIn('title: "My Meta Title"', text)
        self.assertIn('source_type: "meta_summary"', text)
        self.assertIn("# My Meta Title", text)
        self.assertIn("[S1]", text)
        self.assertIn("[S2]", text)
        self.assertNotIn("[S0]", text)
        self.assertNotIn("S99", text)
        self.assertNotIn("S15", text)
        # deterministic source index exactly once with original urls
        self.assertEqual(text.count("## Source Index"), 1)
        self.assertIn("https://youtu.be/abcdefghijk", text)
        self.assertIn("https://youtu.be/lmnopqrstuv", text)
        self.assertIn("| ID | Title | Channel | Date | Type | Link |", text)
        stages = [e.get("stage") for e in events]
        self.assertEqual(stages, ["preparing", "synthesizing", "finalizing", "done"])

        # library scan sees generated meta
        metas = [i for i in library_index.scan_library(self.config)["items"] if i["source_type"] == "meta_summary"]
        self.assertEqual(len(metas), 1)
        self.assertEqual(metas[0]["meta"]["sources"][0]["url"], "https://youtu.be/abcdefghijk")

    def test_map_reduce_execution_chunking_and_progress(self):
        long_body = "\n".join(
            f"baris panjang nomor {i} dengan banyak kata unik kata{i}alpha beta{i} gamma delta epsilon{i} zeta eta theta" for i in range(400)
        )
        self.assertGreater(len(long_body), 16000)
        id_long = self.add_video(3, title="Long Video", body=long_body, video_id="longvideo01")
        cfg = dict(self.config, ai_chunk_char_limit=1000)
        calls = []
        events = []

        def fake(resolved, system, user, **kw):
            calls.append((system, user))
            if "CONTENT_CLASS" in system:
                # brief must identify its source package
                ref = "S?" 
                for cand in ("[S1]", "[S2]", "[S3]"):
                    if f"=== {cand} ===" in user:
                        ref = cand
                return f"BRIEF {ref} CONTENT_CLASS: SUBSTANTIVE ringkasan isi sumber"
            return "## Executive Summary\n\nSintesis akhir [S1] [S2] [S3]."

        def progress(**kw):
            events.append(kw)

        with patch.object(meta_summarizer, "chat_completion", fake):
            result = meta_summarizer.generate_meta_summary(
                cfg, [self.id1, self.id2, id_long], mode="master_guide",
                output_language="en", title="Map Meta",
                provider_config=self.fake_provider, progress_cb=progress,
            )
        self.assertEqual(result["strategy"], "map_reduce")
        map_calls = [c for c in calls if "CONTENT_CLASS" in c[0]]
        synth_calls = [c for c in calls if "CONTENT_CLASS" not in c[0]]
        # at least one pass1 per source, plus extra chunks for long source
        self.assertGreaterEqual(len(map_calls), 4)
        self.assertEqual(len(synth_calls), 1)
        # pass2 user contains briefs
        self.assertIn("BRIEF [S1]", synth_calls[0][1])
        self.assertIn("BRIEF [S3]", synth_calls[0][1])
        analyzing = [e for e in events if e.get("stage") == "analyzing_source"]
        self.assertEqual([e["active_index"] for e in analyzing], [1, 2, 3])
        progresses = [e["progress"] for e in analyzing]
        self.assertEqual(progresses, sorted(progresses))
        self.assertAlmostEqual(progresses[0], 0.05)
        synth_events = [e for e in events if e.get("stage") == "synthesizing"]
        self.assertTrue(any(abs(e.get("progress", -1) - 0.75) < 1e-9 for e in synth_events))
        self.assertTrue(Path(result["md_path"]).is_file())

    def test_cancel_during_map_pass1_no_file(self):
        cancel = threading.Event()
        cfg = dict(self.config, ai_chunk_char_limit=100)
        calls = []
        def fake(resolved, system, user, **kw):
            calls.append((system, user))
            cancel.set()
            if "CONTENT_CLASS" in system:
                return "CONTENT_CLASS: SUBSTANTIVE brief"
            return "should not happen"
        with patch.object(meta_summarizer, "chat_completion", fake):
            with self.assertRaises(meta_summarizer.MetaSummaryError) as ctx:
                meta_summarizer.generate_meta_summary(
                    cfg, [self.id1, self.id2], output_language="en", title="Cancel Meta",
                    provider_config=self.fake_provider, cancel_event=cancel,
                )
        self.assertEqual(ctx.exception.code, "META_CANCELLED")
        meta_dir = self.root / "_MetaSummaries"
        files = list(meta_dir.glob("*.md")) if meta_dir.exists() else []
        self.assertEqual(files, [])

    def test_duplicate_filename_suffix(self):
        def fake(resolved, system, user, **kw):
            return "## Executive Summary\n\nHasil [S1] [S2]."
        with patch.object(meta_summarizer, "chat_completion", fake):
            r1 = meta_summarizer.generate_meta_summary(self.config, [self.id1, self.id2], title="Same Title", output_language="en", provider_config=self.fake_provider)
            r2 = meta_summarizer.generate_meta_summary(self.config, [self.id1, self.id2], title="Same Title", output_language="en", provider_config=self.fake_provider)
        self.assertNotEqual(Path(r1["md_path"]).name, Path(r2["md_path"]).name)
        self.assertIn("(2)", Path(r2["md_path"]).name)
        self.assertTrue(Path(r1["md_path"]).is_file())
        self.assertTrue(Path(r2["md_path"]).is_file())

    def test_provider_error_sanitized(self):
        def fake(resolved, system, user, **kw):
            raise RuntimeError("boom sk-1234567890abcdef secret")
        with patch.object(meta_summarizer, "chat_completion", fake):
            with self.assertRaises(meta_summarizer.MetaSummaryError) as ctx:
                meta_summarizer.generate_meta_summary(self.config, [self.id1, self.id2], provider_config=self.fake_provider)
        self.assertEqual(ctx.exception.code, "META_PROVIDER_ERROR")
        self.assertNotIn("sk-1234567890abcdef", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
