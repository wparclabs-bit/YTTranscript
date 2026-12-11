"""Two-rule output language policy and bounded CJK retry for AI summaries."""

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
import summarizer  # noqa: E402

CJK_RESPONSE = "这是一个中文摘要。" * 12
ENGLISH_RESPONSE = "## Executive Summary\nThis is an English summary."
INDONESIAN_RESPONSE = "## Ringkasan Eksekutif\nIni adalah ringkasan dalam Bahasa Indonesia."


def write_transcript(
    path: Path,
    *,
    language_line: str = 'language: "en-US"',
    body: str = "A short English transcript with [00:05] detail.",
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        'title: "Sample Video"\n'
        f"{language_line}\n"
        'channel: "Chan"\n'
        'published: "2024-01-02"\n'
        'url: "https://www.youtube.com/watch?v=abcdefghijk"\n'
        'video_id: "abcdefghijk"\n'
        "---\n\n"
        "# Sample Video\n\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return path


class FakeResponse:
    def __init__(self, content: str, status_code: int = 200) -> None:
        self.status_code = status_code
        self._content = content
        self.text = ""

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


class SummaryLanguagePolicyTests(unittest.TestCase):
    def test_indonesian_codes_map_to_indonesian(self):
        for value in ("id", "ID", "id-ID", "id_ID", "in", "Indonesian", "  indonesian  ", '"id-ID"'):
            with self.subTest(value=value):
                self.assertEqual(summarizer.summary_language(value), "Indonesian")

    def test_everything_else_maps_to_english(self):
        for value in ("en", "en-US", "ja", "zh-Hans", "Spanish", "", None, "und", '"en-US"'):
            with self.subTest(value=value):
                self.assertEqual(summarizer.summary_language(value), "English")

    def test_frontmatter_language_is_stripped(self):
        cases = {
            'language: "en-US"': "en-US",
            "language: 'id-ID'": "id-ID",
            'language: "  id-ID  "': "id-ID",
            "language: Indonesian": "Indonesian",
        }
        with tempfile.TemporaryDirectory() as name:
            for index, (line, expected) in enumerate(cases.items()):
                with self.subTest(line=line):
                    path = write_transcript(
                        Path(name) / f"v{index}" / "Chan" / "Transcript"
                        / "2024-01-02 - Sample.md",
                        language_line=line,
                    )
                    self.assertEqual(
                        summarizer.parse_transcript_markdown(path).language, expected
                    )

    def test_system_prompt_contains_the_two_rule_policy(self):
        preset = summarizer._resolve_preset(
            dict(config_manager.DEFAULT_CONFIG), "exhaustive"
        )
        indonesian = summarizer._system_prompt(preset, None, "id-ID")
        english = summarizer._system_prompt(preset, None, "en-US")
        self.assertIn("original language is Indonesian", indonesian)
        self.assertIn("Bahasa Indonesia", indonesian)
        self.assertIn("original language is not Indonesian", english)
        self.assertIn("write the entire output in english", english.lower())

    def test_user_prompt_states_the_target_language(self):
        self.assertIn(
            "[OUTPUT LANGUAGE: Indonesian.",
            summarizer._user_prompt("body", "id-ID"),
        )
        self.assertIn(
            "[OUTPUT LANGUAGE: English.",
            summarizer._user_prompt("body", "en-US"),
        )


class CjkRetryTests(unittest.TestCase):
    def _run(self, language: str, responses: list[str]):
        calls: list[str] = []
        logs: list[str] = []

        def fake(*args, **kwargs):
            calls.append(args[4])
            return responses[min(len(calls) - 1, len(responses) - 1)]

        with patch.object(summarizer, "_chat_completion", side_effect=fake):
            result = summarizer._chat_with_language_retry(
                "https://example.invalid",
                "key",
                "model",
                "system",
                "source text",
                language=language,
                log_cb=logs.append,
            )
        return result, calls, logs

    def test_english_target_retries_once_then_returns_english(self):
        result, calls, logs = self._run("en-US", [CJK_RESPONSE, ENGLISH_RESPONSE])
        self.assertEqual(result, ENGLISH_RESPONSE)
        self.assertEqual(len(calls), 2)
        self.assertIn("[OUTPUT LANGUAGE: English.", calls[1])
        self.assertIn("previous response was in Chinese", calls[1])
        self.assertEqual(logs, [])

    def test_indonesian_target_retries_once_then_returns_indonesian(self):
        result, calls, logs = self._run("id-ID", [CJK_RESPONSE, INDONESIAN_RESPONSE])
        self.assertEqual(result, INDONESIAN_RESPONSE)
        self.assertEqual(len(calls), 2)
        self.assertIn("[OUTPUT LANGUAGE: Indonesian.", calls[1])
        self.assertEqual(logs, [])

    def test_retry_is_bounded_and_warns_when_still_cjk(self):
        result, calls, logs = self._run("en-US", [CJK_RESPONSE])
        self.assertEqual(result, CJK_RESPONSE)
        self.assertEqual(len(calls), 2, "only one retry, never a loop")
        self.assertTrue(any("[WARN]" in line for line in logs))

    def test_plain_latin_response_is_not_retried(self):
        result, calls, logs = self._run("en-US", [ENGLISH_RESPONSE])
        self.assertEqual(result, ENGLISH_RESPONSE)
        self.assertEqual(len(calls), 1)
        self.assertEqual(logs, [])


class LanguageEndToEndTests(unittest.TestCase):
    def _config(self, root: Path) -> dict:
        config = dict(config_manager.DEFAULT_CONFIG)
        config.update({
            "output_dir": str(root),
            "ai_api_key": "test-key",
            "ai_active_model": "gpt-4o-mini",
            "ai_chunk_char_limit": 8000,
            "ai_overwrite_existing": True,
        })
        return config

    def test_summary_retries_chinese_output_into_english(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name) / "Output"
            source = write_transcript(
                root / "Chan" / "Transcript" / "2024-01-02 - Sample.md",
                language_line='language: "en-US"',
            )
            calls: list[dict] = []

            def fake(*args, **kwargs):
                calls.append(kwargs["json"])
                content = CJK_RESPONSE if len(calls) == 1 else ENGLISH_RESPONSE
                return FakeResponse(content)

            with patch.object(summarizer.requests, "post", side_effect=fake):
                result = summarizer.summarize_file(source, self._config(root))

            self.assertEqual(result.status, "success")
            self.assertEqual(len(calls), 2)
            text = result.summary_path.read_text(encoding="utf-8")
            self.assertIn("English summary", text)
            self.assertNotIn("中文", text)

    def test_indonesian_transcript_prompt_targets_indonesian(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name) / "Output"
            source = write_transcript(
                root / "Chan" / "Transcript" / "2024-01-02 - Sample.md",
                language_line='language: "id-ID"',
                body="Transkrip singkat dalam Bahasa Indonesia dengan [00:05] detail.",
            )
            calls: list[dict] = []

            def fake(*args, **kwargs):
                calls.append(kwargs["json"])
                return FakeResponse(INDONESIAN_RESPONSE)

            with patch.object(summarizer.requests, "post", side_effect=fake):
                result = summarizer.summarize_file(source, self._config(root))

            self.assertEqual(result.status, "success")
            self.assertEqual(len(calls), 1)
            system_prompt = calls[0]["messages"][0]["content"]
            user_prompt = calls[0]["messages"][1]["content"]
            self.assertIn("Bahasa Indonesia", system_prompt)
            self.assertIn("[OUTPUT LANGUAGE: Indonesian.", user_prompt)
            self.assertIn("Ringkasan Eksekutif", result.summary_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
