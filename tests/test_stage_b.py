"""Stage B unit tests — all HTTP is mocked; no live network or real secrets."""

from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import requests  # noqa: E402

import config_manager  # noqa: E402
import exporters  # noqa: E402
import prompt_manager  # noqa: E402
import summarizer  # noqa: E402

SENTINEL = "sk-STAGE-B-TEST-SECRET-9f8e7d6c"
VIDEO_ID = "abc12345678"
OLD_ID = "bbbb2222222"
NEW_ID = "cccc3333333"


class FakeResponse:
    """Minimal OpenAI-compatible response used by the mocked HTTP layer."""

    def __init__(self, status_code: int = 200, content: str | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._content = content
        self.text = text

    def json(self):
        if self._content is None:
            raise ValueError("no json body")
        return {"choices": [{"message": {"content": self._content}}]}


class StageBTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.prompts_path = self.tmp / "prompts.json"
        prompts_patcher = patch.object(prompt_manager, "PROMPTS_PATH", self.prompts_path)
        prompts_patcher.start()
        self.addCleanup(prompts_patcher.stop)
        sleep_patcher = patch.object(summarizer.time, "sleep", lambda seconds: None)
        sleep_patcher.start()
        self.addCleanup(sleep_patcher.stop)

    def config(self, root: Path, **overrides) -> dict:
        config = dict(config_manager.DEFAULT_CONFIG)
        config.update({
            "output_dir": str(root),
            "ai_api_key": SENTINEL,
            "ai_active_model": "gpt-4o-mini",
            "ai_chunk_char_limit": 8000,
        })
        config.update(overrides)
        return config

    def write_transcript(
        self,
        root: Path,
        *,
        channel: str = "Chan",
        title: str = "Sample Video",
        date: str = "20240102",
        video_id: str = VIDEO_ID,
        thumbnail: bool = True,
        paragraphs: list[str] | None = None,
    ) -> Path:
        blocks = paragraphs or ["A short transcript body with [00:05] detail."]
        grouped = [{
            "title": "Transcript",
            "start_sec": 0,
            "paragraphs": [
                {"start_sec": index * 10, "text": text} for index, text in enumerate(blocks)
            ],
        }]
        metadata = {
            "title": title,
            "channel": channel,
            "video_id": video_id,
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "upload_date": date,
        }
        markdown = exporters.render_markdown(
            metadata, grouped, video_id, thumbnail_saved=thumbnail
        )
        target = exporters.build_transcript_path(root, channel, date, title)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(markdown, encoding="utf-8")
        if thumbnail:
            assets = root / channel / "assets"
            assets.mkdir(parents=True, exist_ok=True)
            (assets / f"{video_id}.jpg").write_bytes(b"fake-jpeg")
        return target

    def long_paragraphs(self) -> list[str]:
        return [f"[00:{index:02d}] " + ("palabra " * 400) for index in range(1, 7)]

    # 1 — endpoint and header normalization ---------------------------------

    def test_endpoint_normalization_and_empty_key_headers(self):
        cases = {
            "https://api.openai.com/v1": "https://api.openai.com/v1/chat/completions",
            "https://api.openai.com/v1/": "https://api.openai.com/v1/chat/completions",
            "https://openrouter.ai/api/v1": "https://openrouter.ai/api/v1/chat/completions",
            "https://generativelanguage.googleapis.com/v1beta/openai/":
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            "https://api.x.test/v1/chat/completions": "https://api.x.test/v1/chat/completions",
            "http://localhost:11434/v1": "http://localhost:11434/v1/chat/completions",
            "http://localhost:1234/v1/": "http://localhost:1234/v1/chat/completions",
        }
        for base, expected in cases.items():
            self.assertEqual(summarizer.build_endpoint(base), expected)
        self.assertNotIn("Authorization", summarizer._headers(""))
        self.assertNotIn("Authorization", summarizer._headers("   "))
        self.assertEqual(
            summarizer._headers(f"  {SENTINEL} ")["Authorization"], f"Bearer {SENTINEL}"
        )

        calls = []

        def fake(url, **kwargs):
            calls.append((url, kwargs))
            return FakeResponse(200, "OK")

        with patch.object(summarizer.requests, "post", side_effect=fake):
            result = summarizer.test_connection("http://localhost:11434/v1", "", "llama3")
        self.assertTrue(result.ok)
        self.assertEqual(calls[0][0], "http://localhost:11434/v1/chat/completions")
        self.assertNotIn("Authorization", calls[0][1]["headers"])
        self.assertEqual(calls[0][1]["json"]["max_tokens"], 16)
        self.assertEqual(calls[0][1]["json"]["model"], "llama3")

    # 2 — connection test success / 401 / network failure --------------------

    def test_connection_success_auth_failure_and_network_error(self):
        with patch.object(summarizer.requests, "post", return_value=FakeResponse(200, "OK")):
            ok = summarizer.test_connection("https://api.openai.com/v1", SENTINEL, "gpt-4o-mini")
        self.assertTrue(ok.ok)
        self.assertEqual(ok.status_code, 200)

        unauthorized = FakeResponse(401, text=f"Invalid key {SENTINEL}")
        with patch.object(summarizer.requests, "post", return_value=unauthorized) as post:
            bad = summarizer.test_connection("https://api.openai.com/v1", SENTINEL, "gpt-4o-mini")
        self.assertFalse(bad.ok)
        self.assertEqual(bad.status_code, 401)
        self.assertNotIn(SENTINEL, bad.message)
        self.assertEqual(post.call_count, 1)

        failure = requests.exceptions.ConnectionError(f"connect failed with {SENTINEL}")
        with patch.object(summarizer.requests, "post", side_effect=failure):
            offline = summarizer.test_connection("http://localhost:1234/v1", SENTINEL, "local-model")
        self.assertFalse(offline.ok)
        self.assertNotIn(SENTINEL, offline.message)

    # 3 — transcript parsing, both layouts, thumbnail verification -----------

    def test_parse_new_and_legacy_transcripts_and_summary_paths(self):
        root = self.tmp / "Output"
        new_path = self.write_transcript(root)
        parsed = summarizer.parse_transcript_markdown(new_path)
        self.assertEqual(parsed.channel_dir, root / "Chan")
        self.assertEqual(parsed.title, "Sample Video")
        self.assertEqual(parsed.channel, "Chan")
        self.assertEqual(parsed.date_str, "2024-01-02")
        self.assertEqual(parsed.video_id, VIDEO_ID)
        self.assertEqual(parsed.thumbnail_rel_path, f"../assets/{VIDEO_ID}.jpg")
        self.assertIn("A short transcript body", parsed.body_text)
        self.assertNotIn("title:", parsed.body_text)
        self.assertNotIn("# Sample Video", parsed.body_text)

        target = exporters.build_summary_path(
            root, parsed.channel, parsed.date_str, parsed.title, "Exhaustive"
        )
        self.assertEqual(
            target, root / "Chan" / "Summary" / "2024-01-02 - Sample Video [Exhaustive].md"
        )
        self.assertLessEqual(len(str(target)), 240)

        legacy_path = self.write_transcript(
            root, channel="LegacyChan", title="Old Talk", date="20200101",
            video_id=OLD_ID, thumbnail=False,
        )
        legacy = summarizer.parse_transcript_markdown(legacy_path)
        self.assertEqual(legacy.channel_dir, root / "LegacyChan")
        self.assertEqual(legacy.date_str, "2020-01-01")
        self.assertIsNone(legacy.thumbnail_rel_path)
        legacy_target = exporters.build_summary_path(
            root, legacy.channel, legacy.date_str, legacy.title, "Brief"
        )
        self.assertEqual(
            legacy_target, root / "LegacyChan" / "Summary" / "2020-01-01 - Old Talk [Brief].md"
        )

        manual = self.tmp / "Manual" / "Notes.md"
        manual.parent.mkdir(parents=True, exist_ok=True)
        manual.write_text("# My Notes\n\nPlain transcript text.", encoding="utf-8")
        plain = summarizer.parse_transcript_markdown(manual)
        self.assertEqual(plain.title, "My Notes")
        self.assertEqual(plain.channel, "Manual")
        self.assertEqual(plain.body_text, "Plain transcript text.")

    # 4 — overwrite / skip before any API call -------------------------------

    def test_overwrite_skip_and_tag_isolation(self):
        root = self.tmp / "Output"
        source = self.write_transcript(root)
        existing = exporters.build_summary_path(
            root, "Chan", "2024-01-02", "Sample Video", "Exhaustive"
        )
        existing.parent.mkdir(parents=True, exist_ok=True)
        existing.write_text("OLD SUMMARY", encoding="utf-8")
        config = self.config(root, ai_overwrite_existing=False)
        calls = []

        def fake(url, **kwargs):
            calls.append(kwargs)
            return FakeResponse(200, "NEW SUMMARY")

        with patch.object(summarizer.requests, "post", side_effect=fake):
            skipped = summarizer.summarize_file(source, config, preset_key="exhaustive")
            self.assertEqual(skipped.status, "skipped")
            self.assertEqual(skipped.chunks_used, 0)
            self.assertEqual(calls, [])
            self.assertEqual(existing.read_text(encoding="utf-8"), "OLD SUMMARY")

            other = summarizer.summarize_file(source, config, preset_key="brief")
            self.assertEqual(other.status, "success")
            self.assertTrue(other.summary_path.name.endswith("[Brief].md"))
            self.assertEqual(len(calls), 1)

            regenerated = summarizer.summarize_file(
                source, config, preset_key="exhaustive", overwrite=True
            )
            self.assertEqual(regenerated.status, "success")
            self.assertEqual(len(calls), 2)
        self.assertIn("NEW SUMMARY", existing.read_text(encoding="utf-8"))

    # 5 — single pass writes header, body and same-language prompt -----------

    def test_single_pass_summary_markdown_and_language_rule(self):
        root = self.tmp / "Output"
        source = self.write_transcript(root)
        config = self.config(root)
        progress: list[str] = []
        calls = []

        def fake(url, **kwargs):
            calls.append(kwargs)
            return FakeResponse(200, "## Executive Summary\nResumen exacto.")

        with patch.object(summarizer.requests, "post", side_effect=fake):
            result = summarizer.summarize_file(
                source, config, preset_key="exhaustive", progress_cb=progress.append
            )

        self.assertEqual(result.status, "success")
        self.assertEqual(result.chunks_used, 1)
        self.assertEqual(result.preset_tag, "Exhaustive")
        self.assertIn("Summarizing (single pass)...", progress)
        self.assertEqual(len(calls), 1)
        system_prompt = calls[0]["json"]["messages"][0]["content"]
        self.assertIn("output language", system_prompt.lower())
        self.assertIn("never translate", system_prompt.lower())
        self.assertIn("Executive Summary", system_prompt)

        text = result.summary_path.read_text(encoding="utf-8")
        for token in (
            "# Summary: Sample Video",
            "- **Title:** Sample Video",
            "- **Channel:** Chan",
            "- **Date:** 2024-01-02",
            "- **Source URL:** https://www.youtube.com/watch?v=",
            "- **Preset:** Exhaustive Analyst [Exhaustive]",
            f"![Thumbnail](../assets/{VIDEO_ID}.jpg)",
            "Resumen exacto.",
        ):
            self.assertIn(token, text)

    # 6 — Map-Reduce chunking, prompts and progress ---------------------------

    def test_map_reduce_chunking_progress_and_language_rule(self):
        root = self.tmp / "Output"
        source = self.write_transcript(root, paragraphs=self.long_paragraphs())
        parsed = summarizer.parse_transcript_markdown(source)
        chunks = summarizer.chunk_text(parsed.body_text, 8000)
        self.assertGreaterEqual(len(chunks), 3)
        self.assertTrue(all(len(chunk) <= 8000 for chunk in chunks))
        self.assertTrue(any("[00:" in chunk for chunk in chunks))

        calls = []
        progress: list[str] = []

        def fake(url, **kwargs):
            calls.append(kwargs)
            if len(calls) <= len(chunks):
                return FakeResponse(200, f"Segmento {len(calls)} [00:10] dato exacto.")
            return FakeResponse(200, "## Resumen final\nSintesis final.")

        with patch.object(summarizer.requests, "post", side_effect=fake):
            result = summarizer.summarize_file(
                source, self.config(root), preset_key="exhaustive", progress_cb=progress.append
            )

        self.assertEqual(result.status, "success")
        self.assertEqual(result.chunks_used, len(chunks))
        self.assertEqual(len(calls), len(chunks) + 1)
        for index in range(1, len(chunks) + 1):
            self.assertIn(f"Chunk {index}/{len(chunks)}...", progress)
        self.assertIn("Synthesizing final summary...", progress)
        for call in calls:  # map AND reduce prompts both enforce language
            self.assertIn("output language", call["json"]["messages"][0]["content"].lower())
            self.assertIn("never translate", call["json"]["messages"][0]["content"].lower())
        self.assertIn("Sintesis final.", result.summary_path.read_text(encoding="utf-8"))

    # 7 — cancellation stops mid-Map-Reduce with no partial file -------------

    def test_cancellation_writes_no_partial_summary(self):
        root = self.tmp / "Output"
        source = self.write_transcript(root, paragraphs=self.long_paragraphs())
        cancel_event = threading.Event()
        calls = []

        def fake(url, **kwargs):
            calls.append(kwargs)
            cancel_event.set()
            return FakeResponse(200, "Segmento parcial.")

        with patch.object(summarizer.requests, "post", side_effect=fake):
            result = summarizer.summarize_file(
                source, self.config(root), preset_key="exhaustive", cancel_event=cancel_event
            )
        self.assertEqual(result.status, "cancelled")
        self.assertEqual(len(calls), 1)
        self.assertIsNone(result.summary_path)
        target = exporters.build_summary_path(
            root, "Chan", "2024-01-02", "Sample Video", "Exhaustive"
        )
        self.assertFalse(target.exists())

    # 8 — bounded retry, fail-fast auth and secret scrubbing -----------------

    def test_transient_retry_fail_fast_auth_and_secret_scrubbing(self):
        root = self.tmp / "Output"
        source = self.write_transcript(root)
        for transient in (429, 503):
            responses = [
                FakeResponse(transient, text=f"rate limited; bad key {SENTINEL}"),
                FakeResponse(200, "Recovered summary."),
            ]
            logs: list[str] = []

            def fake(url, **kwargs):
                return responses.pop(0)

            with patch.object(summarizer.requests, "post", side_effect=fake):
                result = summarizer.summarize_file(
                    source, self.config(root), preset_key="brief",
                    overwrite=True, log_cb=logs.append,
                )
            self.assertEqual(result.status, "success", f"status {transient} should retry")
            self.assertIn("Recovered summary.", result.summary_path.read_text(encoding="utf-8"))
            self.assertNotIn(SENTINEL, result.message)
            self.assertNotIn(SENTINEL, " ".join(logs))

        calls = []

        def unauthorized(url, **kwargs):
            calls.append(kwargs)
            return FakeResponse(401, text=f"bad key {SENTINEL}")

        logs = []
        with patch.object(summarizer.requests, "post", side_effect=unauthorized):
            result = summarizer.summarize_file(
                source, self.config(root), preset_key="sop", log_cb=logs.append
            )
        self.assertEqual(result.status, "error")
        self.assertEqual(len(calls), 1)
        self.assertIn("401", result.message)
        self.assertNotIn(SENTINEL, result.message)
        self.assertNotIn(SENTINEL, " ".join(logs))

        def echo_exception(url, **kwargs):
            raise requests.exceptions.ConnectionError(f"socket reset by {SENTINEL}")

        logs = []
        with patch.object(summarizer.requests, "post", side_effect=echo_exception):
            result = summarizer.summarize_file(
                source, self.config(root), preset_key="study", log_cb=logs.append
            )
        self.assertEqual(result.status, "error")
        self.assertNotIn(SENTINEL, result.message)
        self.assertNotIn(SENTINEL, " ".join(logs))

    # 9 — batch discovery across layouts ------------------------------------

    def test_summarize_paths_mixed_layouts_and_ignored_folders(self):
        root = self.tmp / "Output"
        new_file = self.write_transcript(
            root, channel="NewChan", title="New Talk", video_id=NEW_ID
        )
        legacy_file = self.write_transcript(
            root, channel="OldChan", title="Old Talk", date="20200101",
            video_id=OLD_ID, thumbnail=False,
        )
        noise_summary = root / "NewChan" / "Summary" / "not-a-transcript.md"
        noise_asset = root / "NewChan" / "assets" / "also-not-a-transcript.md"
        for noise in (noise_summary, noise_asset):
            noise.parent.mkdir(parents=True, exist_ok=True)
            noise.write_text("# noise", encoding="utf-8")

        calls = []

        def fake(url, **kwargs):
            calls.append(kwargs)
            return FakeResponse(200, "Batch summary body.")

        with patch.object(summarizer.requests, "post", side_effect=fake):
            results = summarizer.summarize_paths(root, self.config(root), preset_key="brief")

        self.assertEqual(len(results), 2)
        self.assertTrue(all(item.status == "success" for item in results))
        self.assertEqual({item.source_path for item in results}, {new_file, legacy_file})
        self.assertEqual(len(calls), 2)
        for item in results:
            self.assertEqual(item.summary_path.parent.name, "Summary")
            self.assertLessEqual(len(str(item.summary_path)), 240)
            self.assertIn("Batch summary body.", item.summary_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
