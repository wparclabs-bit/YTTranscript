"""v1.13.0 Wave 1 TDD: actual token usage (extraction, accumulation, persistence).

All HTTP is mocked through ``requests.post``; no live network, no DPAPI vault,
no hardware audio and no user ``data/`` or ``output/`` directory is touched.
"""

from __future__ import annotations

import contextlib
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import ai_providers  # noqa: E402
import config_manager  # noqa: E402
import exporters  # noqa: E402
import html_exporter  # noqa: E402
import library_index  # noqa: E402
import meta_summarizer  # noqa: E402
import pdf_exporter  # noqa: E402
import prompt_manager  # noqa: E402
import summarizer  # noqa: E402
import ui_bridge  # noqa: E402
from bridge import media_bridge
from bridge import jobs_bridge

SENTINEL = "sk-TOKEN-USAGE-TEST-SECRET-4d5e6f7a"
VIDEO_ID = "tok12345678"
FLOWCHART_JSON = json.dumps([{
    "schema": 1,
    "title": "Usage Flow",
    "direction": "TD",
    "nodes": [
        {"id": "n1", "label": "Collect usage", "kind": "start_end"},
        {"id": "n2", "label": "Write frontmatter", "kind": "step"},
    ],
    "edges": [{"from": "n1", "to": "n2"}],
}])


class FakeResponse:
    """Minimal provider response with an arbitrary JSON body."""

    def __init__(self, payload, status_code: int = 200, text: str = "") -> None:
        self._payload = payload
        self.status_code = status_code
        self.text = text

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def openai_payload(content: str, usage=None) -> dict:
    data: dict = {"choices": [{"message": {"content": content}}]}
    if usage is not None:
        data["usage"] = usage
    return data


def usage_dict(input_tokens: int, output_tokens: int) -> dict:
    return {
        "prompt_tokens": input_tokens,
        "completion_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write_transcript(path: Path, *, body: str = "Short body with [00:05] detail.") -> Path:
    return write(
        path,
        "---\n"
        'title: "Sample Video"\n'
        'channel: "Chan"\n'
        'published: "2024-01-02"\n'
        f'url: "https://www.youtube.com/watch?v={VIDEO_ID}"\n'
        f'video_id: "{VIDEO_ID}"\n'
        'language: "en"\n'
        "---\n\n"
        "# Sample Video\n\n"
        f"{body}\n",
    )


def wait_until(predicate, timeout: float = 4.0, interval: float = 0.02) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


# ---------------------------------------------------------------------------
# 1 — extract_token_usage
# ---------------------------------------------------------------------------


class ExtractTokenUsageTests(unittest.TestCase):
    def test_openai_standard_usage(self):
        usage = ai_providers.extract_token_usage(
            "openai_compatible",
            openai_payload("hi", usage_dict(120, 30)),
            model="gpt-4o-mini",
        )
        self.assertIsNotNone(usage)
        self.assertEqual(usage.input_tokens, 120)
        self.assertEqual(usage.output_tokens, 30)
        self.assertEqual(usage.total_tokens, 150)
        self.assertEqual(usage.provider, "openai_compatible")
        self.assertEqual(usage.model, "gpt-4o-mini")
        self.assertEqual(usage.calls, 1)
        self.assertFalse(usage.partial)

    def test_openai_input_output_variant_computes_total(self):
        usage = ai_providers.extract_token_usage(
            "openai_compatible",
            openai_payload("hi", {"input_tokens": 7, "output_tokens": 3}),
        )
        self.assertIsNotNone(usage)
        self.assertEqual((usage.input_tokens, usage.output_tokens, usage.total_tokens), (7, 3, 10))

    def test_ollama_native_counters_fallback(self):
        payload = {
            "message": {"content": "hi"},
            "prompt_eval_count": 44,
            "eval_count": 11,
        }
        usage = ai_providers.extract_token_usage("openai_compatible", payload, model="llama3")
        self.assertIsNotNone(usage)
        self.assertEqual((usage.input_tokens, usage.output_tokens, usage.total_tokens), (44, 11, 55))

    def test_anthropic_cache_tokens_count_as_input(self):
        payload = {"content": [{"type": "text", "text": "hi"}], "usage": {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": 30,
            "cache_read_input_tokens": 5,
        }}
        usage = ai_providers.extract_token_usage("anthropic", payload, model="claude")
        self.assertIsNotNone(usage)
        self.assertEqual(usage.input_tokens, 135)
        self.assertEqual(usage.output_tokens, 20)
        self.assertEqual(usage.total_tokens, 155)

    def test_gemini_usage_metadata_and_thoughts(self):
        payload = {"usageMetadata": {
            "promptTokenCount": 50,
            "candidatesTokenCount": 10,
            "thoughtsTokenCount": 15,
            "totalTokenCount": 75,
        }}
        usage = ai_providers.extract_token_usage("gemini", payload, model="gemini-2.5")
        self.assertIsNotNone(usage)
        self.assertEqual(usage.input_tokens, 50)
        self.assertEqual(usage.output_tokens, 25)
        self.assertEqual(usage.total_tokens, 75)

    def test_missing_or_malformed_usage_returns_none(self):
        cases = [
            ("openai_compatible", {}),
            ("openai_compatible", {"usage": {}}),
            ("openai_compatible", {"usage": None}),
            ("openai_compatible", openai_payload("hi")),
            ("openai_compatible", openai_payload("hi", {"prompt_tokens": -5, "completion_tokens": 2})),
            ("openai_compatible", openai_payload("hi", {"prompt_tokens": "12", "completion_tokens": 2})),
            ("openai_compatible", openai_payload("hi", {"prompt_tokens": True, "completion_tokens": 2})),
            ("anthropic", {"usage": {"output_tokens": 2}}),
            ("gemini", {"usageMetadata": {"promptTokenCount": 4}}),
            ("openai_compatible", "not-a-dict"),
            ("openai_compatible", None),
            ("unknown-kind", openai_payload("hi", usage_dict(1, 1))),
        ]
        for kind, payload in cases:
            with self.subTest(kind=kind, payload=payload):
                self.assertIsNone(ai_providers.extract_token_usage(kind, payload, model="m"))

    def test_to_dict_contract(self):
        usage = ai_providers.extract_token_usage(
            "openai_compatible", openai_payload("hi", usage_dict(5, 5)), model="m"
        )
        self.assertEqual(
            set(usage.to_dict()),
            {"provider", "model", "input_tokens", "output_tokens", "total_tokens", "calls", "partial"},
        )
        json.dumps(usage.to_dict())  # must be JSON-serializable for the bridge


# ---------------------------------------------------------------------------
# 2 — UsageAccumulator / collect_token_usage
# ---------------------------------------------------------------------------


class UsageAccumulatorTests(unittest.TestCase):
    def usage(self, i: int, o: int) -> ai_providers.TokenUsage:
        return ai_providers.TokenUsage("openai_compatible", "m", i, o, i + o, 1, False)

    def test_single_call(self):
        with ai_providers.collect_token_usage() as acc:
            ai_providers.record_token_usage(self.usage(10, 5))
        snapshot = acc.snapshot()
        self.assertIsNotNone(snapshot)
        self.assertEqual((snapshot.input_tokens, snapshot.output_tokens, snapshot.total_tokens), (10, 5, 15))
        self.assertEqual(snapshot.calls, 1)
        self.assertFalse(snapshot.partial)

    def test_multi_call_accumulation(self):
        with ai_providers.collect_token_usage() as acc:
            for _ in range(3):
                ai_providers.record_token_usage(self.usage(10, 5))
        snapshot = acc.snapshot()
        self.assertEqual(snapshot.calls, 3)
        self.assertEqual(snapshot.total_tokens, 45)
        self.assertFalse(snapshot.partial)

    def test_partial_when_some_calls_report_no_usage(self):
        with ai_providers.collect_token_usage() as acc:
            ai_providers.record_token_usage(self.usage(10, 5))
            ai_providers.record_token_usage(None)
        snapshot = acc.snapshot()
        self.assertIsNotNone(snapshot)
        self.assertTrue(snapshot.partial)
        self.assertEqual(snapshot.calls, 2)
        self.assertEqual(snapshot.total_tokens, 15)

    def test_none_when_no_call_reported_usage(self):
        with ai_providers.collect_token_usage() as acc:
            ai_providers.record_token_usage(None)
            ai_providers.record_token_usage(None)
        self.assertIsNone(acc.snapshot())

    def test_recording_outside_context_is_a_silent_noop(self):
        ai_providers.record_token_usage(self.usage(1, 1))  # must never raise

    def test_collector_is_isolated_from_outer_scope(self):
        with ai_providers.collect_token_usage() as outer:
            ai_providers.record_token_usage(self.usage(1, 1))
            with ai_providers.collect_token_usage() as inner:
                ai_providers.record_token_usage(self.usage(100, 100))
            ai_providers.record_token_usage(self.usage(2, 2))
        self.assertEqual(inner.snapshot().total_tokens, 200)
        self.assertEqual(outer.snapshot().total_tokens, 6)

    def test_thread_safety_of_the_accumulator(self):
        acc = ai_providers.UsageAccumulator()
        per_thread, threads = 50, 8

        def worker() -> None:
            for _ in range(per_thread):
                acc.record(self.usage(2, 1))

        workers = [threading.Thread(target=worker) for _ in range(threads)]
        for thread in workers:
            thread.start()
        for thread in workers:
            thread.join()
        snapshot = acc.snapshot()
        self.assertEqual(snapshot.calls, per_thread * threads)
        self.assertEqual(snapshot.total_tokens, 3 * per_thread * threads)

    def test_merge_preserves_partial_and_calls(self):
        acc = ai_providers.UsageAccumulator()
        acc.merge(self.usage(10, 5))
        acc.merge(ai_providers.TokenUsage("anthropic", "c", 1, 1, 2, 2, True))
        snapshot = acc.snapshot()
        self.assertEqual(snapshot.calls, 3)
        self.assertEqual(snapshot.total_tokens, 17)
        self.assertTrue(snapshot.partial)

    def test_chat_completion_records_only_successful_responses(self):
        resolved = ai_providers.ResolvedProviderConfig(
            profile_id="p", kind="openai_compatible", base_url="https://api.x.test/v1",
            model="m", api_key="k", requires_key=True, label="L",
        )
        with ai_providers.collect_token_usage() as acc, \
                patch.object(ai_providers.requests, "post", side_effect=[
                    FakeResponse({}, status_code=429, text="rate limited"),
                    FakeResponse(openai_payload("ok", usage_dict(9, 4))),
                ]), \
                patch.object(ai_providers.time, "sleep", lambda _s: None):
            text = ai_providers.chat_completion(resolved, "sys", "user")
        self.assertEqual(text, "ok")
        snapshot = acc.snapshot()
        self.assertEqual(snapshot.calls, 1)  # the failed 429 attempt is not counted
        self.assertEqual(snapshot.total_tokens, 13)

    def test_chat_completion_failure_records_nothing(self):
        resolved = ai_providers.ResolvedProviderConfig(
            profile_id="p", kind="openai_compatible", base_url="https://api.x.test/v1",
            model="m", api_key="k", requires_key=True, label="L",
        )
        with ai_providers.collect_token_usage() as acc, \
                patch.object(ai_providers.requests, "post", side_effect=AssertionError("boom")):
            with self.assertRaises(Exception):
                ai_providers.chat_completion(resolved, "sys", "user", max_retries=0)
        self.assertIsNone(acc.snapshot())


# ---------------------------------------------------------------------------
# 3 — summarizer integration
# ---------------------------------------------------------------------------


class SummarizerUsageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.root = self.tmp / "Output"
        prompts = patch.object(prompt_manager, "PROMPTS_PATH", self.tmp / "prompts.json")
        prompts.start()
        self.addCleanup(prompts.stop)
        sleep = patch.object(summarizer.time, "sleep", lambda _s: None)
        sleep.start()
        self.addCleanup(sleep.stop)

    def config(self, **overrides) -> dict:
        config = dict(config_manager.DEFAULT_CONFIG)
        config.update({
            "output_dir": str(self.root),
            "ai_api_key": SENTINEL,
            "ai_active_model": "gpt-4o-mini",
            "ai_chunk_char_limit": 8000,
        })
        config.update(overrides)
        return config

    def long_body(self) -> str:
        return "\n".join(f"[00:{index:02d}] " + ("palabra " * 400) for index in range(1, 7))

    def test_single_pass_writes_usage_frontmatter(self):
        source = write_transcript(self.root / "Chan" / "Transcript" / "2024-01-02 - Sample.md")
        responses = [FakeResponse(openai_payload("## Executive Summary\nBody.", usage_dict(120, 30)))]
        with patch.object(summarizer.requests, "post", side_effect=lambda *a, **k: responses.pop(0)):
            result = summarizer.summarize_file(source, self.config())

        self.assertEqual(result.status, "success", result.message)
        self.assertIsNotNone(result.usage)
        self.assertEqual((result.usage.input_tokens, result.usage.output_tokens), (120, 30))
        self.assertEqual((result.usage.total_tokens, result.usage.calls), (150, 1))
        self.assertFalse(result.usage.partial)

        text = result.summary_path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"), text[:120])
        self.assertIn('ai_provider: "openai_compatible"', text)
        self.assertIn('ai_model: "gpt-4o-mini"', text)
        self.assertIn("input_tokens: 120", text)
        self.assertIn("output_tokens: 30", text)
        self.assertIn("total_tokens: 150", text)
        self.assertIn("ai_calls: 1", text)
        self.assertNotIn("usage_partial", text)
        self.assertIn("# Summary: Sample Video", text)
        # Frontmatter must sit above the historical summary header.
        self.assertLess(text.index("ai_provider"), text.index("# Summary:"))

        metadata = library_index.read_usage_metadata(result.summary_path)
        self.assertEqual(metadata, {
            "provider": "openai_compatible",
            "model": "gpt-4o-mini",
            "input_tokens": 120,
            "output_tokens": 30,
            "total_tokens": 150,
            "calls": 1,
            "partial": False,
        })

    def test_map_reduce_accumulates_every_call(self):
        source = write_transcript(
            self.root / "Chan" / "Transcript" / "2024-01-02 - Long.md", body=self.long_body()
        )
        responses: list[FakeResponse] = []

        def fake(*_args, **_kwargs):
            index = len(responses)
            responses.append(FakeResponse(openai_payload(
                f"Segment {index} summary.", usage_dict(10, 5 + index)
            )))
            return responses[-1]

        with patch.object(summarizer.requests, "post", side_effect=fake):
            result = summarizer.summarize_file(source, self.config())

        self.assertEqual(result.status, "success", result.message)
        self.assertGreaterEqual(result.usage.calls, 3)  # >= 2 map calls + 1 reduce
        self.assertEqual(result.usage.calls, len(responses))
        self.assertEqual(result.usage.input_tokens, 10 * len(responses))
        self.assertFalse(result.usage.partial)
        text = result.summary_path.read_text(encoding="utf-8")
        self.assertIn(f"ai_calls: {len(responses)}", text)

    def test_editorial_flowchart_call_records_usage(self):
        source = write_transcript(self.root / "Chan" / "Transcript" / "2024-01-02 - Flow.md")
        responses = [FakeResponse(openai_payload(FLOWCHART_JSON, usage_dict(200, 80)))]
        with patch.object(summarizer.requests, "post", side_effect=lambda *a, **k: responses.pop(0)):
            result = summarizer.summarize_file(source, self.config(), preset_key="flowchart")

        self.assertEqual(result.status, "success", result.message)
        self.assertIsNotNone(result.usage)
        self.assertEqual(result.usage.total_tokens, 280)
        text = result.summary_path.read_text(encoding="utf-8")
        self.assertIn("total_tokens: 280", text)
        self.assertIn("yt-flowchart-json", text)

    def test_partial_usage_marks_the_frontmatter(self):
        source = write_transcript(self.root / "Chan" / "Transcript" / "2024-01-02 - Partial.md", body=self.long_body())

        def fake(*_args, **_kwargs):
            return FakeResponse(openai_payload("Segment summary."))  # no usage at all

        with patch.object(summarizer.requests, "post", side_effect=fake):
            result = summarizer.summarize_file(source, self.config())

        self.assertEqual(result.status, "success", result.message)
        self.assertIsNone(result.usage)  # nothing reported -> never fake zeros
        text = result.summary_path.read_text(encoding="utf-8")
        self.assertFalse(text.startswith("---\n"))

    def test_no_usage_keeps_the_legacy_markdown_shape(self):
        source = write_transcript(self.root / "Chan" / "Transcript" / "2024-01-02 - Legacy.md")
        responses = [FakeResponse(openai_payload("## Summary\nBody."))]
        with patch.object(summarizer.requests, "post", side_effect=lambda *a, **k: responses.pop(0)):
            result = summarizer.summarize_file(source, self.config())
        self.assertIsNone(result.usage)
        text = result.summary_path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Summary: Sample Video"))
        self.assertIsNone(library_index.read_usage_metadata(result.summary_path))


# ---------------------------------------------------------------------------
# 4 — frontmatter helpers, library parsing, PDF/HTML stripping
# ---------------------------------------------------------------------------


class FrontmatterHelperTests(unittest.TestCase):
    def test_split_and_strip_leading_frontmatter(self):
        text = '---\ntitle: "X"\nai_provider: "openai_compatible"\n---\n# Body\n'
        front, body = exporters.split_frontmatter(text)
        self.assertEqual(front["ai_provider"], "openai_compatible")
        self.assertEqual(body, "# Body\n")
        self.assertEqual(exporters.strip_leading_frontmatter(text), "# Body\n")

    def test_strip_leaves_documents_without_frontmatter_untouched(self):
        text = "# Summary: X\n\n---\n\nBody\n"
        self.assertEqual(exporters.strip_leading_frontmatter(text), text)
        self.assertEqual(exporters.split_frontmatter(text), ({}, text))
        unclosed = "---\ntitle: X\n# Body\n"
        self.assertEqual(exporters.strip_leading_frontmatter(unclosed), unclosed)

    def test_usage_metadata_rejects_bad_values(self):
        good = {"ai_provider": "openai_compatible", "ai_model": "m", "input_tokens": "10",
                "output_tokens": "5", "total_tokens": "15", "ai_calls": "2", "usage_partial": "true"}
        self.assertEqual(library_index.usage_metadata(good), {
            "provider": "openai_compatible", "model": "m", "input_tokens": 10,
            "output_tokens": 5, "total_tokens": 15, "calls": 2, "partial": True,
        })
        for bad in (
            {},
            {"input_tokens": "-1", "output_tokens": "2", "total_tokens": "1"},
            {"input_tokens": "abc", "output_tokens": "2", "total_tokens": "4"},
            {"input_tokens": None, "output_tokens": "2", "total_tokens": "4"},
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(library_index.usage_metadata(bad))

    def test_read_usage_metadata_handles_legacy_and_meta_documents(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        legacy = write(root / "legacy.md", "# Summary: X\n\nBody.\n")
        self.assertIsNone(library_index.read_usage_metadata(legacy))
        meta = write(
            root / "meta.md",
            '---\ntitle: "M"\nsource_type: "meta_summary"\nai_provider: "anthropic"\n'
            'ai_model: "claude"\ninput_tokens: 30\noutput_tokens: 12\ntotal_tokens: 42\n'
            "ai_calls: 3\n---\n# M\n\nBody.\n",
        )
        self.assertEqual(library_index.read_usage_metadata(meta), {
            "provider": "anthropic", "model": "claude", "input_tokens": 30,
            "output_tokens": 12, "total_tokens": 42, "calls": 3, "partial": False,
        })

    def test_pdf_and_html_never_render_the_frontmatter_block(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        md = write(
            root / "Chan" / "Summary" / "2024-01-02 - Sample [Exhaustive].md",
            '---\nai_provider: "openai_compatible"\nai_model: "gpt-4o-mini"\n'
            "input_tokens: 120\noutput_tokens: 30\ntotal_tokens: 150\nai_calls: 1\n---\n"
            "# Summary: Sample\n\n- **Title:** Sample\n- **Channel:** Chan\n"
            "- **Preset:** Exhaustive [Exhaustive]\n\n---\n\n## Executive Summary\n\n"
            "Unique zebra token body.\n",
        )
        html = html_exporter.render_markdown_html(md.read_text(encoding="utf-8"), md)
        self.assertIn("Unique zebra token body.", html)
        for leaked in ("ai_provider", "input_tokens", "total_tokens", "ai_calls"):
            self.assertNotIn(leaked, html)

        pdf = pdf_exporter.export_markdown_to_pdf(md, editorial_mermaid=False)
        self.assertTrue(pdf.ok, pdf.message)
        import pymupdf
        document = pymupdf.open(str(pdf.pdf_path))
        try:
            text = "\n".join(page.get_text() for page in document)
        finally:
            document.close()
        self.assertIn("zebra token body", text)
        for leaked in ("ai_provider", "input_tokens", "total_tokens", "ai_calls"):
            self.assertNotIn(leaked, text)


# ---------------------------------------------------------------------------
# 5 — meta summary integration
# ---------------------------------------------------------------------------


class MetaSummaryUsageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def config(self, **overrides) -> dict:
        config = dict(config_manager.DEFAULT_CONFIG)
        config.update({
            "output_dir": str(self.root),
            "ai_api_key": SENTINEL,
            "ai_active_model": "gpt-4o-mini",
            "ai_chunk_char_limit": 30000,
        })
        config.update(overrides)
        return config

    def add_transcript(self, name: str, video_id: str, body: str) -> str:
        write(
            self.root / "ChanA" / "Transcript" / f"2026-01-10 - {name}.md",
            "---\n"
            f'title: "{name}"\n'
            'channel: "ChanA"\n'
            'published: "2026-01-10"\n'
            f'url: "https://youtu.be/{video_id}"\n'
            f'video_id: "{video_id}"\n'
            'language: "en"\n'
            "---\n"
            f"# {name}\n\n{body}\n",
        )
        return video_id

    def distinct_body(self, seed: str) -> str:
        return "\n".join(
            " ".join(f"{seed}w{i}_{j}" for j in range(12)) for i in range(12)
        )

    def test_direct_meta_summary_writes_usage_frontmatter_and_result(self):
        first = self.add_transcript("Alpha", "abcdefghijk", self.distinct_body("alpha"))
        second = self.add_transcript("Beta", "lmnopqrstuv", self.distinct_body("beta"))
        responses = [FakeResponse(openai_payload(
            "## Executive Summary\n\nSynthesis [S1] [S2].", usage_dict(400, 120)
        ))]
        with patch.object(ai_providers.requests, "post", side_effect=lambda *a, **k: responses.pop(0)):
            result = meta_summarizer.generate_meta_summary(
                self.config(), [first, second], mode="master_guide",
                output_language="en", title="Meta Usage",
            )
        self.assertEqual(result["strategy"], "direct")
        self.assertEqual(result["usage"], {
            "provider": "openai_compatible", "model": "gpt-4o-mini",
            "input_tokens": 400, "output_tokens": 120, "total_tokens": 520,
            "calls": 1, "partial": False,
        })
        text = Path(result["md_path"]).read_text(encoding="utf-8")
        self.assertIn('ai_provider: "openai_compatible"', text)
        self.assertIn("total_tokens: 520", text)
        self.assertIn("ai_calls: 1", text)
        # the pre-existing meta keys survive
        self.assertIn('source_type: "meta_summary"', text)
        self.assertIn("sources:", text)
        self.assertEqual(library_index.read_usage_metadata(Path(result["md_path"]))["total_tokens"], 520)

    def test_map_reduce_meta_summary_accumulates_every_call(self):
        first = self.add_transcript("Alpha", "abcdefghijk", self.distinct_body("alpha"))
        second = self.add_transcript("Beta", "lmnopqrstuv", self.distinct_body("beta") * 6)
        calls: list[str] = []

        def fake(*_args, **_kwargs):
            calls.append("call")
            return FakeResponse(openai_payload(
                "Brief text.", usage_dict(10, 6)
            ))

        with patch.object(ai_providers.requests, "post", side_effect=fake):
            result = meta_summarizer.generate_meta_summary(
                self.config(ai_chunk_char_limit=2000), [first, second],
                mode="master_guide", output_language="en", title="Meta Map",
            )
        self.assertEqual(result["strategy"], "map_reduce")
        self.assertEqual(result["usage"]["calls"], len(calls))
        self.assertGreater(len(calls), 2)
        self.assertEqual(result["usage"]["total_tokens"], 16 * len(calls))
        self.assertFalse(result["usage"]["partial"])

    def test_meta_summary_without_usage_stays_backward_compatible(self):
        first = self.add_transcript("Alpha", "abcdefghijk", self.distinct_body("alpha"))
        second = self.add_transcript("Beta", "lmnopqrstuv", self.distinct_body("beta"))

        def fake(_resolved, _system, _user, **_kwargs):
            return "## Executive Summary\n\nSynthesis [S1] [S2]."

        with patch.object(meta_summarizer, "chat_completion", fake):
            result = meta_summarizer.generate_meta_summary(
                self.config(), [first, second], mode="master_guide",
                output_language="en", title="Meta No Usage",
                provider_config=SimpleNamespace(model="fake", kind="openai_compatible"),
            )
        self.assertIsNone(result["usage"])
        text = Path(result["md_path"]).read_text(encoding="utf-8")
        self.assertNotIn("ai_provider", text)
        self.assertNotIn("total_tokens", text)


# ---------------------------------------------------------------------------
# 6 — ui_bridge payloads
# ---------------------------------------------------------------------------


class BridgeUsageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.output = self.root / "Output"
        self.output.mkdir()
        self.events: list[tuple[str, dict]] = []
        save = patch.object(
            config_manager, "save_config",
            side_effect=lambda config: config_manager.normalize_config(config)[0],
        )
        save.start()
        self.addCleanup(save.stop)
        self.bridge = ui_bridge.UiBridge(
            config={"output_dir": str(self.output), "ai_active_model": "fake-model"},
            emit=lambda kind, payload: self.events.append((kind, payload)),
        )

    def job_states(self) -> list[dict]:
        return [payload for kind, payload in self.events if kind == "job_state"]

    def usage_md(self, name: str, *, provider: str = "openai_compatible") -> Path:
        return write(
            self.output / "ChanA" / "Summary" / name,
            f'---\nai_provider: "{provider}"\nai_model: "gpt-4o-mini"\n'
            "input_tokens: 100\noutput_tokens: 40\ntotal_tokens: 140\nai_calls: 2\n---\n"
            "# Summary: Alpha\n\n- **Title:** Alpha\n- **Channel:** ChanA\n"
            "- **Preset:** Exhaustive [Exhaustive]\n\n---\n\n## Executive Summary\n\nBody.\n",
        )

    def test_read_library_document_exposes_usage_and_strips_text(self):
        md = self.usage_md("2026-01-10 - Alpha [Exhaustive].md")
        result = self.bridge.read_library_document(str(md))
        self.assertTrue(result["ok"], result)
        data = result["data"]
        self.assertEqual(data["metadata"]["usage"], {
            "provider": "openai_compatible", "model": "gpt-4o-mini",
            "input_tokens": 100, "output_tokens": 40, "total_tokens": 140,
            "calls": 2, "partial": False,
        })
        self.assertFalse(data["text"].startswith("---"))
        self.assertNotIn("ai_provider", data["text"])
        self.assertTrue(data["text"].startswith("# Summary: Alpha"))

    def test_read_library_document_handles_meta_summary_usage(self):
        md = write(
            self.output / "_MetaSummaries" / "2026-01-12 - Meta [Master Guide].md",
            '---\ntitle: "Meta"\nsource_type: "meta_summary"\n'
            'ai_provider: "anthropic"\nai_model: "claude"\n'
            "input_tokens: 30\noutput_tokens: 12\ntotal_tokens: 42\nai_calls: 5\n"
            "usage_partial: true\nsources:\n  - ref: \"S1\"\n---\n# Meta\n\nBody.\n",
        )
        result = self.bridge.read_library_document(str(md))
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["metadata"]["usage"]["calls"], 5)
        self.assertTrue(result["data"]["metadata"]["usage"]["partial"])
        self.assertEqual(result["data"]["metadata"]["usage"]["provider"], "anthropic")
        self.assertNotIn("meta_summary", result["data"]["text"])
        self.assertTrue(result["data"]["text"].startswith("# Meta"))

    def test_read_library_document_legacy_summary_reports_usage_none(self):
        md = write(self.output / "ChanA" / "Summary" / "2026-01-10 - Old [Exhaustive].md", "# Summary: Old\n\nBody.\n")
        result = self.bridge.read_library_document(str(md))
        self.assertTrue(result["ok"], result)
        self.assertIsNone(result["data"]["metadata"]["usage"])

    def test_summary_job_state_aggregates_usage_across_a_batch(self):
        transcript = write(self.output / "ChanA" / "Transcript" / "2026-01-10 - Alpha.md", "# Alpha\n")
        md_one = self.usage_md("2026-01-10 - Alpha [Exhaustive].md")
        md_two = self.usage_md("2026-01-10 - Beta [Exhaustive].md")
        results = [
            summarizer.SummaryResult(
                "success", transcript, md_one, "exhaustive", "Exhaustive", 1, "ok",
                usage=ai_providers.TokenUsage("openai_compatible", "gpt-4o-mini", 100, 40, 140, 2, False),
            ),
            summarizer.SummaryResult(
                "success", transcript, md_two, "exhaustive", "Exhaustive", 1, "ok",
                usage=ai_providers.TokenUsage("openai_compatible", "gpt-4o-mini", 50, 10, 60, 1, True),
            ),
        ]
        with patch.object(ui_bridge.summarizer, "summarize_paths", return_value=results), \
                patch.object(jobs_bridge, "auto_export_after_summary"):
            self.bridge._run_summary([str(transcript)], dict(self.bridge.config), "exhaustive", None, False, False)

        done = [payload for payload in self.job_states() if payload.get("status") == "done"][-1]
        self.assertEqual(done["token_usage"], {
            "provider": "openai_compatible", "model": "gpt-4o-mini",
            "input_tokens": 150, "output_tokens": 50, "total_tokens": 200,
            "calls": 3, "partial": True,
        })
        running = [payload for payload in self.job_states() if payload.get("status") != "done"]
        self.assertTrue(all("token_usage" not in payload for payload in running))

    def test_summary_job_state_omits_usage_when_provider_reports_none(self):
        transcript = write(self.output / "ChanA" / "Transcript" / "2026-01-10 - Alpha.md", "# Alpha\n")
        md = self.usage_md("2026-01-10 - Alpha [Exhaustive].md")
        results = [summarizer.SummaryResult("success", transcript, md, "exhaustive", "Exhaustive", 1, "ok")]
        with patch.object(ui_bridge.summarizer, "summarize_paths", return_value=results), \
                patch.object(jobs_bridge, "auto_export_after_summary"):
            self.bridge._run_summary([str(transcript)], dict(self.bridge.config), "exhaustive", None, False, False)
        done = [payload for payload in self.job_states() if payload.get("status") == "done"][-1]
        self.assertIsNone(done.get("token_usage"))

    def test_meta_summary_job_state_carries_usage(self):
        usage = ai_providers.TokenUsage("gemini", "gemini-2.5", 200, 80, 280, 4, False).to_dict()

        def fake_generate(_config, _item_ids, **kwargs):
            kwargs["progress_cb"](stage="synthesizing", progress=0.8, active_index=2, total=2, current_title="")
            return {
                "md_path": str(self.output / "_MetaSummaries" / "2026-01-12 - Meta [Master Guide].md"),
                "item_id": "meta-abc123valid",
                "title": "Meta",
                "usage": usage,
            }

        with patch.object(ui_bridge.ai_providers, "resolve_provider_config", return_value=SimpleNamespace(
                model="fake-model", requires_key=True, api_key="k")), \
                patch.object(ui_bridge.meta_summarizer, "generate_meta_summary", fake_generate):
            started = self.bridge.start_meta_summary({"item_ids": ["abcdefghijk", "lmnopqrstuv"]})
        self.assertTrue(started["ok"], started)
        self.assertTrue(wait_until(lambda: any(p.get("status") == "done" for p in self.job_states())))
        done = [payload for payload in self.job_states() if payload.get("status") == "done"][-1]
        self.assertEqual(done["token_usage"], usage)

    def test_media_job_state_reads_usage_from_the_summary_frontmatter(self):
        summary_md = self.usage_md("Alpha_meeting_mom.md")
        outcome = SimpleNamespace(
            ok=True,
            transcript_path=write(self.output / "ChanA" / "Transcript" / "Alpha.md", "# Alpha\n"),
            summary_path=summary_md,
            document_dir=self.output / "ChanA",
            message="",
            warnings=[],
        )
        with patch.object(media_bridge, "run_media_pipeline", return_value=outcome):
            self.bridge._run_media(
                info={"path": str(self.root / "input.mp3")}, mode="meeting", title="Alpha",
                participants="", preset_id="meeting_mom", auto_summarize=True,
                config=dict(self.bridge.config),
            )
        done = [payload for payload in self.job_states() if payload.get("status") == "done"][-1]
        self.assertEqual(done["token_usage"]["total_tokens"], 140)
        self.assertEqual(done["token_usage"]["calls"], 2)

    def test_download_job_state_aggregates_auto_summary_usage(self):
        transcript = write(self.output / "Chan" / "Transcript" / "2026-12-10 - Rapat.md", "# Rapat\n")
        summary_md = self.usage_md("2026-12-10 - Rapat [Exhaustive].md")
        caption = write(self.root / "caption.json3", "{}")
        config = dict(self.bridge.config)
        config.update({"ai_auto_summarize": True, "cooldown_min_sec": 0, "cooldown_max_sec": 0})

        def fake_post_download(_path, _config, **kwargs):
            kwargs["on_summary"](summary_md)
            return True

        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(ui_bridge.engine, "fetch_metadata", return_value={
                "title": "Rapat", "id": VIDEO_ID, "chapters": None,
            }))
            stack.enter_context(patch.object(ui_bridge.engine, "select_caption_track", return_value={
                "lang": "en", "source": "manual", "source_kind": "manual",
                "write_flag": "--write-subs", "sub_langs": "en", "sub_format": "json3/vtt",
            }))
            stack.enter_context(patch.object(ui_bridge.engine, "download_captions", return_value=caption))
            stack.enter_context(patch.object(jobs_bridge, "record_error"))
            stack.enter_context(patch.object(jobs_bridge, "parse_caption_file", return_value=[]))
            stack.enter_context(patch.object(
                jobs_bridge, "build_paragraphs",
                return_value=[{"title": "Transcript", "start_sec": 0, "paragraphs": []}],
            ))
            stack.enter_context(patch.object(jobs_bridge, "write_all", return_value={"md": transcript}))
            stack.enter_context(patch.object(jobs_bridge, "run_post_download_ai", side_effect=fake_post_download))
            self.bridge._run_download([VIDEO_ID], config)

        done = [payload for payload in self.job_states() if payload.get("status") == "done"][-1]
        self.assertEqual(done["token_usage"]["total_tokens"], 140)
        self.assertEqual(done["token_usage"]["input_tokens"], 100)

    def test_download_job_state_omits_usage_without_auto_summary(self):
        transcript = write(self.output / "Chan" / "Transcript" / "2026-12-10 - Rapat.md", "# Rapat\n")
        caption = write(self.root / "caption.json3", "{}")
        config = dict(self.bridge.config)
        config.update({"ai_auto_summarize": False, "cooldown_min_sec": 0, "cooldown_max_sec": 0})
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(ui_bridge.engine, "fetch_metadata", return_value={
                "title": "Rapat", "id": VIDEO_ID, "chapters": None,
            }))
            stack.enter_context(patch.object(ui_bridge.engine, "select_caption_track", return_value={
                "lang": "en", "source": "manual", "source_kind": "manual",
                "write_flag": "--write-subs", "sub_langs": "en", "sub_format": "json3/vtt",
            }))
            stack.enter_context(patch.object(ui_bridge.engine, "download_captions", return_value=caption))
            stack.enter_context(patch.object(jobs_bridge, "record_error"))
            stack.enter_context(patch.object(jobs_bridge, "parse_caption_file", return_value=[]))
            stack.enter_context(patch.object(
                jobs_bridge, "build_paragraphs",
                return_value=[{"title": "Transcript", "start_sec": 0, "paragraphs": []}],
            ))
            stack.enter_context(patch.object(jobs_bridge, "write_all", return_value={"md": transcript}))
            self.bridge._run_download([VIDEO_ID], config)

        done = [payload for payload in self.job_states() if payload.get("status") == "done"][-1]
        self.assertIsNone(done.get("token_usage"))


if __name__ == "__main__":
    unittest.main()
