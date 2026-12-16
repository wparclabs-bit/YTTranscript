"""v1.8.0 Stage 2 TDD: cloud STT, DPAPI STT keys and 429 checkpoints.

All HTTP is mocked through ``stt_engine.requests.request``. Vault tests use the
injectable cipher backend and a temporary vault path, never the real DPAPI file.
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import audio_engine  # noqa: E402
import config_manager  # noqa: E402
import secret_vault  # noqa: E402
import stt_engine  # noqa: E402
import ui_bridge  # noqa: E402

SENTINEL = "AIzaSTT_SENTINEL_1234567890"
AI_SENTINEL = "AIzaAI_PROFILE_SENTINEL_987654321"
DEEPGRAM_SENTINEL = "dg_STT_SENTINEL_abcdef123456"


def xor_cipher(data: bytes) -> bytes:
    return bytes(byte ^ 0x5A for byte in data)


class FakeResponse:
    def __init__(self, payload=None, status_code=200, headers=None, text=""):
        self._payload = payload
        self.status_code = status_code
        self.headers = headers or {}
        self.text = text if text else (json.dumps(payload) if payload is not None else "")
        self.content = self.text.encode("utf-8")

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON payload")
        return self._payload


def route(calls, routes):
    """Return a requests.request side effect driven by (method, url) predicates."""

    def handler(method, url, **kwargs):
        calls.append((method, url, kwargs))
        for predicate, response in routes:
            if predicate(method, url):
                return response(method, url, kwargs) if callable(response) else response
        raise AssertionError(f"unexpected HTTP call: {method} {url}")

    return handler


def chunk(tmp: Path, index: int, start_sec: float, duration_sec: float = 600.0) -> audio_engine.AudioChunk:
    path = tmp / f"chunk_{index:03d}.mp3"
    path.write_bytes(b"ID3" + bytes([index]) * 256)
    return audio_engine.AudioChunk(
        index=index, path=path, start_sec=start_sec,
        duration_sec=duration_sec, size_bytes=path.stat().st_size,
    )


class ConfigSttTests(unittest.TestCase):
    def test_defaults_are_safe_and_indo_english_first(self):
        self.assertEqual(config_manager.DEFAULT_CONFIG["stt_provider"], "gemini")
        self.assertEqual(config_manager.DEFAULT_CONFIG["stt_model"], "")
        self.assertEqual(config_manager.DEFAULT_CONFIG["stt_language"], "id_en")
        self.assertTrue(config_manager.DEFAULT_CONFIG["stt_diarize"])
        self.assertEqual(config_manager.DEFAULT_CONFIG["stt_speechmatics_region"], "eu1")
        self.assertEqual(config_manager.DEFAULT_CONFIG["stt_chunk_minutes"], 25)
        self.assertTrue(config_manager.DEFAULT_CONFIG["stt_reuse_gemini_ai_key"])
        self.assertTrue(config_manager.DEFAULT_CONFIG["stt_delete_temp_audio"])

    def test_normalizes_invalid_values_and_clamps_chunks(self):
        config, warnings = config_manager.normalize_config({
            "stt_provider": "UNKNOWN",
            "stt_language": "klingon",
            "stt_speechmatics_region": "mars",
            "stt_chunk_minutes": "1",
            "stt_diarize": "false",
            "stt_reuse_gemini_ai_key": 0,
            "stt_delete_temp_audio": "no",
            "stt_model": "  custom-model  ",
        })
        self.assertEqual(config["stt_provider"], "gemini")
        self.assertEqual(config["stt_language"], "id_en")
        self.assertEqual(config["stt_speechmatics_region"], "eu1")
        self.assertEqual(config["stt_chunk_minutes"], 5)
        self.assertFalse(config["stt_diarize"])
        self.assertFalse(config["stt_reuse_gemini_ai_key"])
        self.assertFalse(config["stt_delete_temp_audio"])
        self.assertEqual(config["stt_model"], "custom-model")
        self.assertTrue(warnings)

        config, _ = config_manager.normalize_config({"stt_chunk_minutes": 99})
        self.assertEqual(config["stt_chunk_minutes"], 45)
        config, _ = config_manager.normalize_config({"stt_provider": "DEEPGRAM"})
        self.assertEqual(config["stt_provider"], "deepgram")

    def test_stray_stt_secret_fields_are_stripped(self):
        config, warnings = config_manager.normalize_config({
            "stt_api_key": SENTINEL,
            "stt_gemini_api_key": SENTINEL,
            "stt_provider": "gemini",
        })
        self.assertNotIn(SENTINEL, json.dumps(config))
        self.assertNotIn("stt_api_key", config)
        self.assertNotIn("stt_gemini_api_key", config)
        self.assertTrue(any("never stored" in warning for warning in warnings))

    def test_save_config_never_serializes_stt_keys(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "config.json"
            with patch.object(config_manager, "CONFIG_PATH", target):
                saved = config_manager.save_config({
                    **config_manager.DEFAULT_CONFIG,
                    "stt_api_key": SENTINEL,
                    "stt_speechmatics_api_key": SENTINEL,
                })
            text = target.read_text(encoding="utf-8")
        self.assertNotIn(SENTINEL, text)
        self.assertNotIn(SENTINEL, json.dumps(saved))
        self.assertIn("stt_provider", saved)


class SpeakerAndMarkdownTests(unittest.TestCase):
    def test_speaker_label_normalization(self):
        cases = {
            "S1": "Speaker 1",
            "S2": "Speaker 2",
            "Speaker 1": "Speaker 1",
            "[Speaker 2]": "Speaker 2",
            "Speaker A": "Speaker 1",
            "Speaker B": "Speaker 2",
            "0": "Speaker 1",
            "1": "Speaker 2",
            "A": "Speaker 1",
            "B": "Speaker 2",
            "": "",
        }
        for raw, expected in cases.items():
            self.assertEqual(stt_engine.normalize_speaker_label(raw), expected, raw)

    def test_timestamp_formatting(self):
        self.assertEqual(stt_engine.format_timestamp(0), "00:00")
        self.assertEqual(stt_engine.format_timestamp(65.4), "01:05")
        self.assertEqual(stt_engine.format_timestamp(3661), "01:01:01")
        self.assertEqual(stt_engine.format_timestamp(-5), "00:00")

    def test_markdown_lines_are_clean_and_normalized(self):
        segments = [
            stt_engine.TranscriptSegment(5, 9, "S1", "Halo semua."),
            stt_engine.TranscriptSegment(12, 15, "Speaker B", "Hello everyone."),
            stt_engine.TranscriptSegment(20, 22, "", "No speaker here."),
        ]
        markdown = stt_engine.render_transcript_markdown(segments)
        self.assertIn("[00:05] **[Speaker 1]**: Halo semua.", markdown)
        self.assertIn("[00:12] **[Speaker 2]**: Hello everyone.", markdown)
        self.assertIn("[00:20] No speaker here.", markdown)
        self.assertNotIn("S1", markdown)
        self.assertNotIn("Speaker B", markdown)


class RetryPolicyTests(unittest.TestCase):
    def test_429_honors_retry_after_header(self):
        calls = []
        responses = [
            FakeResponse({}, 429, {"Retry-After": "2"}),
            FakeResponse({"ok": True}, 200),
        ]

        def handler(method, url, **kwargs):
            calls.append((method, url))
            return responses.pop(0)

        sleeps = []
        with patch.object(stt_engine.requests, "request", side_effect=handler), \
             patch.object(stt_engine.time, "sleep", side_effect=sleeps.append):
            response = stt_engine._request_with_retry(
                "GET", "https://example.test", max_retries=2
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(sleeps, [2.0])
        self.assertEqual(len(calls), 2)

    def test_transient_5xx_uses_exponential_backoff(self):
        responses = [
            FakeResponse({}, 503),
            FakeResponse({}, 503),
            FakeResponse({"ok": True}, 200),
        ]

        def handler(method, url, **kwargs):
            return responses.pop(0)

        sleeps = []
        with patch.object(stt_engine.requests, "request", side_effect=handler), \
             patch.object(stt_engine.time, "sleep", side_effect=sleeps.append):
            response = stt_engine._request_with_retry(
                "GET", "https://example.test", max_retries=3, retry_base=0.5
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(sleeps, [0.5, 1.0])

    def test_auth_errors_are_not_retried_or_leaked(self):
        calls = []

        def handler(method, url, **kwargs):
            calls.append(url)
            return FakeResponse({}, 401, text=f"bad key {SENTINEL}")

        with patch.object(stt_engine.requests, "request", side_effect=handler):
            with self.assertRaises(stt_engine.SttAuthError) as raised:
                stt_engine._request_with_retry(
                    "GET", "https://example.test", max_retries=2, api_key=SENTINEL
                )
        self.assertEqual(len(calls), 1)
        self.assertNotIn(SENTINEL, str(raised.exception))


class GeminiTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.audio = self.tmp / "chunk_000.mp3"
        self.audio.write_bytes(b"ID3" + b"gemini-audio" * 100)

    def test_inline_base64_generate_content(self):
        calls = []
        response = FakeResponse({
            "candidates": [{"content": {"parts": [{
                "text": "[00:01] [Speaker 1]: Halo semua\n[00:05] [Speaker 2]: Hello everyone"
            }]}}]
        })
        with patch.object(stt_engine.requests, "request", side_effect=route(calls, [
            (lambda method, url: "generateContent" in url, response),
        ])):
            result = stt_engine.transcribe_chunk(
                "gemini", self.audio, api_key=SENTINEL, language="id_en", diarize=True
            )

        self.assertEqual(result.model, "gemini-3.8-flash")
        self.assertEqual(len(calls), 1)
        method, url, kwargs = calls[0]
        self.assertEqual(method, "POST")
        self.assertIn("models/gemini-3.8-flash:generateContent", url)
        self.assertNotIn("key=", url)
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], SENTINEL)
        parts = kwargs["json"]["contents"][0]["parts"]
        self.assertIn("Indonesian", parts[0]["text"])
        self.assertEqual(parts[1]["inlineData"]["mimeType"], "audio/mpeg")
        self.assertIn("gemini-audio", str(__import__("base64").b64decode(parts[1]["inlineData"]["data"])))
        self.assertEqual([seg.speaker for seg in result.segments], ["Speaker 1", "Speaker 2"])
        self.assertEqual(result.segments[0].text, "Halo semua")

    def test_files_api_upload_poll_generate_and_delete(self):
        self.audio.write_bytes(b"ID3" + b"x" * (stt_engine.GEMINI_INLINE_LIMIT + 64))
        calls = []
        uploaded = {"file": {
            "name": "files/abc123",
            "uri": "https://generativelanguage.googleapis.com/v1beta/files/abc123",
            "state": "PROCESSING",
        }}
        active = {"name": "files/abc123", "uri": uploaded["file"]["uri"], "state": "ACTIVE"}
        generated = {"candidates": [{"content": {"parts": [{
            "text": "[00:01] [Speaker 1]: Hello from a long file"
        }]}}]}

        def handler(method, url, **kwargs):
            calls.append((method, url, kwargs))
            if "upload/v1beta/files" in url:
                return FakeResponse(uploaded)
            if method == "GET" and "/files/abc123" in url:
                return FakeResponse(active)
            if method == "DELETE":
                return FakeResponse({})
            if "generateContent" in url:
                return FakeResponse(generated)
            raise AssertionError(url)

        with patch.object(stt_engine.requests, "request", side_effect=handler), \
             patch.object(stt_engine.time, "sleep", return_value=None):
            result = stt_engine.transcribe_chunk("gemini", self.audio, api_key=SENTINEL)

        self.assertEqual(result.segments[0].text, "Hello from a long file")
        self.assertTrue(any(method == "DELETE" for method, _, _ in calls))
        generate = next(call for call in calls if "generateContent" in call[1])
        part = generate[2]["json"]["contents"][0]["parts"][1]
        self.assertEqual(part["fileData"]["fileUri"], uploaded["file"]["uri"])
        self.assertNotIn("inlineData", part)

    def test_files_api_delete_runs_even_when_generate_fails(self):
        self.audio.write_bytes(b"ID3" + b"x" * (stt_engine.GEMINI_INLINE_LIMIT + 64))
        calls = []

        def handler(method, url, **kwargs):
            calls.append((method, url))
            if "upload/v1beta/files" in url:
                return FakeResponse({"file": {
                    "name": "files/zzz", "uri": "https://example.test/files/zzz", "state": "ACTIVE",
                }})
            if method == "DELETE":
                return FakeResponse({})
            if "generateContent" in url:
                return FakeResponse({}, 400, text="bad request")
            raise AssertionError(url)

        with patch.object(stt_engine.requests, "request", side_effect=handler), \
             patch.object(stt_engine.time, "sleep", return_value=None):
            with self.assertRaises(stt_engine.SttRequestError):
                stt_engine.transcribe_chunk("gemini", self.audio, api_key=SENTINEL)
        self.assertTrue(any(method == "DELETE" for method, _ in calls))

    def test_files_api_delete_runs_when_poll_fails(self):
        self.audio.write_bytes(b"ID3" + b"x" * (stt_engine.GEMINI_INLINE_LIMIT + 64))
        calls = []

        def handler(method, url, **kwargs):
            calls.append((method, url))
            if "upload/v1beta/files" in url:
                return FakeResponse({"file": {
                    "name": "files/stuck", "uri": "https://example.test/files/stuck",
                    "state": "PROCESSING",
                }})
            if method == "GET" and "/files/stuck" in url:
                return FakeResponse({}, 400, text="poll failed")
            if method == "DELETE":
                return FakeResponse({})
            raise AssertionError(url)

        with patch.object(stt_engine.requests, "request", side_effect=handler), \
             patch.object(stt_engine.time, "sleep", return_value=None):
            with self.assertRaises(stt_engine.SttRequestError):
                stt_engine.transcribe_chunk("gemini", self.audio, api_key=SENTINEL)
        self.assertTrue(any(method == "DELETE" for method, _ in calls))

    def test_404_model_falls_back_to_25_flash(self):
        calls = []
        success = FakeResponse({"candidates": [{"content": {"parts": [{
            "text": "[00:00] [Speaker 1]: Fallback works"
        }]}}]})

        def handler(method, url, **kwargs):
            calls.append(url)
            if "gemini-3.8-flash" in url:
                return FakeResponse({}, 404, text="model not found")
            return success

        with patch.object(stt_engine.requests, "request", side_effect=handler):
            result = stt_engine.transcribe_chunk("gemini", self.audio, api_key=SENTINEL)

        self.assertEqual(result.model, "gemini-2.5-flash")
        self.assertEqual(len(calls), 2)
        self.assertIn("gemini-2.5-flash", calls[1])
        self.assertNotIn("gemini-3.8-flash", calls[1])

    def test_direct_youtube_url_uses_file_data(self):
        calls = []
        response = FakeResponse({"candidates": [{"content": {"parts": [{
            "text": "[00:03] [Speaker 1]: Direct URL transcript"
        }]}}]})

        def handler(method, url, **kwargs):
            calls.append((method, url, kwargs))
            return response

        with patch.object(stt_engine.requests, "request", side_effect=handler):
            result = stt_engine.transcribe_youtube_url_gemini(
                "https://www.youtube.com/watch?v=abcdefghijk",
                api_key=SENTINEL, duration_sec=120,
            )

        part = calls[0][2]["json"]["contents"][0]["parts"][1]
        self.assertEqual(
            part["fileData"]["fileUri"], "https://www.youtube.com/watch?v=abcdefghijk"
        )
        self.assertEqual(result.chunks_total, 1)
        self.assertIn("[00:03] **[Speaker 1]**", result.markdown)

    def test_direct_youtube_url_rejects_non_youtube_urls(self):
        with self.assertRaises(stt_engine.SttError):
            stt_engine.transcribe_youtube_url_gemini("file:///C:/secret.mp3", api_key=SENTINEL)
        with self.assertRaises(stt_engine.SttError):
            stt_engine.transcribe_youtube_url_gemini("https://example.com/video", api_key=SENTINEL)


class SpeechmaticsTests(unittest.TestCase):
    def test_submit_poll_and_group_words_into_speaker_turns(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        audio = Path(temporary.name) / "chunk_000.mp3"
        audio.write_bytes(b"ID3" + b"speechmatics")
        calls = []
        transcript = {"results": [
            {"type": "word", "start_time": 0.2, "end_time": 0.5, "speaker": "S1",
             "alternatives": [{"content": "Halo"}]},
            {"type": "word", "start_time": 0.6, "end_time": 0.9, "speaker": "S1",
             "alternatives": [{"content": "semua"}]},
            {"type": "punctuation", "start_time": 0.9, "end_time": 0.9, "speaker": "S1",
             "alternatives": [{"content": "."}]},
            {"type": "speaker_change", "time": 1.0, "speaker": "S2"},
            {"type": "word", "start_time": 1.2, "end_time": 1.5, "speaker": "S2",
             "alternatives": [{"content": "Hello"}]},
        ]}

        def handler(method, url, **kwargs):
            calls.append((method, url, kwargs))
            if method == "POST" and url.endswith("/v2/jobs"):
                return FakeResponse({"job": {"id": "job-1"}})
            if method == "GET" and url.endswith("/v2/jobs/job-1"):
                return FakeResponse({"job": {"id": "job-1", "status": "done"}})
            if "transcript?format=json-v2" in url:
                return FakeResponse(transcript)
            raise AssertionError(url)

        with patch.object(stt_engine.requests, "request", side_effect=handler), \
             patch.object(stt_engine.time, "sleep", return_value=None):
            result = stt_engine.transcribe_chunk(
                "speechmatics", audio, api_key=SENTINEL, language="id_en",
                diarize=True, region="eu1",
            )

        self.assertEqual(result.model, "enhanced")
        self.assertEqual(len(result.segments), 2)
        self.assertEqual(result.segments[0].speaker, "S1")
        self.assertEqual(result.segments[0].text, "Halo semua.")
        self.assertEqual(result.segments[1].speaker, "S2")
        self.assertEqual(result.segments[1].text, "Hello")

        submit = next(call for call in calls if call[0] == "POST" and call[1].endswith("/v2/jobs"))
        config = json.loads(submit[2]["data"]["config"])
        self.assertEqual(config["transcription_config"]["language"], "id")
        self.assertEqual(config["transcription_config"]["operating_point"], "enhanced")
        self.assertEqual(config["transcription_config"]["diarization"], "speaker")
        self.assertIn("data_file", submit[2]["files"])


class DeepgramTests(unittest.TestCase):
    def test_utterances_params_and_same_speaker_merging(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        audio = Path(temporary.name) / "chunk_000.mp3"
        audio.write_bytes(b"ID3" + b"deepgram")
        calls = []
        payload = {"results": {"utterances": [
            {"speaker": 0, "start": 0.0, "end": 0.4, "transcript": "Hello"},
            {"speaker": 0, "start": 0.45, "end": 0.8, "transcript": "there"},
            {"speaker": 0, "start": 0.9, "end": 1.1, "transcript": "friend"},
            {"speaker": 1, "start": 3.0, "end": 3.5, "transcript": "Hi"},
        ]}}

        def handler(method, url, **kwargs):
            calls.append((method, url, kwargs))
            return FakeResponse(payload)

        with patch.object(stt_engine.requests, "request", side_effect=handler):
            result = stt_engine.transcribe_chunk(
                "deepgram", audio, api_key=DEEPGRAM_SENTINEL, language="id_en", diarize=True
            )

        self.assertEqual(len(result.segments), 2)
        self.assertEqual(result.segments[0].speaker, "0")
        self.assertEqual(result.segments[0].text, "Hello there friend")
        self.assertEqual(result.segments[0].end_sec, 1.1)
        self.assertEqual(result.segments[1].speaker, "1")

        method, url, kwargs = calls[0]
        query = parse_qs(urlparse(url).query)
        self.assertEqual(query["model"], ["nova-3"])
        self.assertEqual(query["language"], ["multi"])
        self.assertEqual(query["diarize"], ["true"])
        self.assertEqual(query["smart_format"], ["true"])
        self.assertEqual(query["utterances"], ["true"])
        self.assertEqual(kwargs["headers"]["Authorization"], f"Token {DEEPGRAM_SENTINEL}")
        self.assertEqual(kwargs["headers"]["Content-Type"], "audio/mpeg")
        self.assertEqual(kwargs["data"], audio.read_bytes())

    def test_language_mapping_allows_model_override(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        audio = Path(temporary.name) / "chunk_000.mp3"
        audio.write_bytes(b"ID3")
        urls = []

        def handler(method, url, **kwargs):
            urls.append(url)
            return FakeResponse({"results": {}})

        with patch.object(stt_engine.requests, "request", side_effect=handler):
            for language, expected in (("id", "id"), ("en", "en"), ("auto", "multi")):
                stt_engine.transcribe_chunk(
                    "deepgram", audio, api_key=DEEPGRAM_SENTINEL,
                    language=language, model="nova-2",
                )
                query = parse_qs(urlparse(urls[-1]).query)
                self.assertEqual(query["language"], [expected])
                self.assertEqual(query["model"], ["nova-2"])

    def test_nova3_id_en_sends_repeated_language_hints(self):
        """Stage 3 micro-check: nova-3 + id_en must hint id AND en explicitly."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        audio = Path(temporary.name) / "chunk_000.mp3"
        audio.write_bytes(b"ID3")
        urls = []

        def handler(method, url, **kwargs):
            urls.append(url)
            return FakeResponse({"results": {}})

        with patch.object(stt_engine.requests, "request", side_effect=handler):
            stt_engine.transcribe_chunk(
                "deepgram", audio, api_key=DEEPGRAM_SENTINEL,
                language="id_en", diarize=True,
            )
            query = parse_qs(urlparse(urls[-1]).query)
            self.assertEqual(query["model"], ["nova-3"])
            self.assertEqual(query["language"], ["multi"])
            self.assertEqual(query["language_hint"], ["id", "en"])
            # Encoded wire form: repeated params, never a Python list repr.
            self.assertIn("language=multi", urls[-1])
            self.assertIn("&language_hint=id&language_hint=en", urls[-1])
            self.assertNotIn("%5B", urls[-1])  # no "['id', 'en']" bracket encoding
            self.assertNotIn("+", urls[-1].split("language_hint=", 1)[1])

            # hints are specific to nova-3 + id_en: never sent elsewhere.
            for language, model in (("id", "nova-3"), ("en", "nova-3"),
                                    ("auto", "nova-3"), ("id_en", "nova-2")):
                stt_engine.transcribe_chunk(
                    "deepgram", audio, api_key=DEEPGRAM_SENTINEL,
                    language=language, model=model,
                )
                query = parse_qs(urlparse(urls[-1]).query)
                self.assertNotIn("language_hint", query, f"{model}/{language}")


class AdapterScrubTests(unittest.TestCase):
    """Exact-value scrubbing must hold at the adapter boundary, not just in HTTP."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.audio = Path(temporary.name) / "chunk_000.mp3"
        self.audio.write_bytes(b"ID3")

    def test_adapter_exceptions_are_exactly_scrubbed(self):
        # Non-prefixed keys (Deepgram / Speechmatics / AssemblyAI shapes) match
        # no TOKEN_RE pattern, so only exact-value scrubbing can protect them.
        keys = {
            "deepgram": "dgplainKEY0123456789abcdef",
            "speechmatics": "smplainKEY9876543210fedcba",
            "assemblyai": "aaplainKEYabcdef0123456789",
            "gemini": "geminiPLAINKEY0123456789",
        }
        for provider, key in keys.items():
            with self.subTest(provider=provider):
                with patch.object(
                    stt_engine, f"_transcribe_{provider}",
                    side_effect=stt_engine.SttError(f"provider rejected {key}"),
                ):
                    with self.assertRaises(stt_engine.SttError) as raised:
                        stt_engine.transcribe_chunk(provider, self.audio, api_key=key)
                self.assertNotIn(key, str(raised.exception), provider)

    def test_transcribe_chunks_partial_warning_is_scrubbed(self):
        key = "dgplainKEY0123456789abcdef"
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        item = audio_engine.AudioChunk(
            index=0, path=self.audio, start_sec=0.0, duration_sec=1.0,
            size_bytes=self.audio.stat().st_size,
        )
        with patch.object(
            stt_engine, "_transcribe_deepgram",
            side_effect=stt_engine.SttError(f"boom {key}"),
        ):
            result = stt_engine.transcribe_chunks(
                [item], provider="deepgram", api_key=key,
                checkpoint_dir=folder / "checkpoints", checkpoint_key="scrub",
                min_interval_sec=0,
            )
        self.assertTrue(result.partial)
        self.assertNotIn(key, json.dumps(result.to_dict()))


class AssemblyAiTests(unittest.TestCase):
    def test_auto_language_uses_detection(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        audio = Path(temporary.name) / "chunk_000.mp3"
        audio.write_bytes(b"ID3")
        calls = []

        def handler(method, url, **kwargs):
            calls.append((method, url, kwargs))
            if url.endswith("/v2/upload"):
                return FakeResponse({"upload_url": "https://cdn.assemblyai.test/u"})
            if url.endswith("/v2/transcript") and method == "POST":
                return FakeResponse({"id": "tid-2"})
            if url.endswith("/v2/transcript/tid-2"):
                return FakeResponse({
                    "status": "completed", "speech_model": "universal-2",
                    "text": "Auto detected text.",
                })
            raise AssertionError(url)

        with patch.object(stt_engine.requests, "request", side_effect=handler):
            result = stt_engine.transcribe_chunk(
                "assemblyai", audio, api_key=SENTINEL, language="auto"
            )
        self.assertEqual(result.segments[0].text, "Auto detected text.")
        submit = next(call for call in calls if call[0] == "POST" and call[1].endswith("/v2/transcript"))
        body = submit[2]["json"]
        self.assertTrue(body["language_detection"])
        self.assertNotIn("language_code", body)

    def test_upload_submit_poll_and_normalize_utterances(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        audio = Path(temporary.name) / "chunk_000.mp3"
        audio.write_bytes(b"ID3" + b"assembly")
        calls = []
        polls = {"count": 0}

        def handler(method, url, **kwargs):
            calls.append((method, url, kwargs))
            if url.endswith("/v2/upload"):
                return FakeResponse({"upload_url": "https://cdn.assemblyai.test/upload"})
            if url.endswith("/v2/transcript") and method == "POST":
                return FakeResponse({"id": "tid-1", "status": "queued"})
            if url.endswith("/v2/transcript/tid-1"):
                polls["count"] += 1
                if polls["count"] < 2:
                    return FakeResponse({"id": "tid-1", "status": "processing"})
                return FakeResponse({
                    "id": "tid-1", "status": "completed", "speech_model": "universal-2",
                    "utterances": [
                        {"speaker": "A", "start": 100, "end": 1500, "text": "Halo."},
                        {"speaker": "B", "start": 2000, "end": 2600, "text": "Hello."},
                    ],
                })
            raise AssertionError(url)

        with patch.object(stt_engine.requests, "request", side_effect=handler), \
             patch.object(stt_engine.time, "sleep", return_value=None):
            result = stt_engine.transcribe_chunk(
                "assemblyai", audio, api_key=SENTINEL, language="id_en", diarize=True
            )

        self.assertEqual(len(result.segments), 2)
        self.assertEqual(result.segments[0].speaker, "A")
        self.assertAlmostEqual(result.segments[0].start_sec, 0.1)
        self.assertAlmostEqual(result.segments[0].end_sec, 1.5)
        self.assertEqual(result.segments[1].speaker, "B")

        submit = next(call for call in calls if call[0] == "POST" and call[1].endswith("/v2/transcript"))
        body = submit[2]["json"]
        self.assertEqual(body["speech_models"], ["universal-2"])
        self.assertTrue(body["speaker_labels"])
        self.assertEqual(body["language_code"], "id")
        upload = next(call for call in calls if call[1].endswith("/v2/upload"))
        self.assertEqual(upload[2]["headers"]["authorization"], SENTINEL)


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.checkpoints = self.tmp / "checkpoints"
        self.chunks = [chunk(self.tmp, index, index * 600.0) for index in range(3)]

    def _segment(self, start, text, speaker="S1"):
        return stt_engine.TranscriptSegment(start, start + 2, speaker, text)

    def test_multi_chunk_offsets_and_speaker_mapping(self):
        def fake(provider, item, **kwargs):
            if item.index == 0:
                return stt_engine.ChunkTranscript(
                    [self._segment(5, "First", "S1")], "gemini-3.8-flash"
                )
            speaker = "S1" if item.index == 1 else "S2"
            return stt_engine.ChunkTranscript(
                [self._segment(7, "Second", speaker)], "gemini-3.8-flash"
            )

        with patch.object(stt_engine, "_transcribe_chunk", side_effect=fake):
            result = stt_engine.transcribe_chunks(
                self.chunks, provider="gemini", api_key=SENTINEL,
                checkpoint_dir=self.checkpoints, min_interval_sec=0,
            )

        self.assertFalse(result.partial)
        self.assertEqual(result.chunks_completed, 3)
        self.assertEqual(result.chunks_total, 3)
        self.assertEqual([segment.start_sec for segment in result.segments], [5.0, 607.0, 1207.0])
        self.assertEqual([segment.speaker for segment in result.segments], [
            "Speaker 1", "Speaker 1", "Speaker 2",
        ])
        self.assertIn("[00:05] **[Speaker 1]**: First", result.markdown)
        self.assertIn("[10:07] **[Speaker 1]**: Second", result.markdown)
        self.assertIn("[20:07] **[Speaker 2]**: Second", result.markdown)

    def test_partial_failure_persists_checkpoint_and_resume_skips_completed(self):
        calls = []

        def fail_second(provider, item, **kwargs):
            calls.append(item.index)
            if item.index == 1:
                raise stt_engine.SttError("quota exhausted")
            return stt_engine.ChunkTranscript([self._segment(1, f"chunk {item.index}")], "m")

        with patch.object(stt_engine, "_transcribe_chunk", side_effect=fail_second):
            partial = stt_engine.transcribe_chunks(
                self.chunks, provider="gemini", api_key=SENTINEL,
                checkpoint_dir=self.checkpoints, min_interval_sec=0,
            )

        self.assertTrue(partial.partial)
        self.assertEqual(partial.chunks_completed, 1)
        self.assertEqual(partial.chunks_total, 3)
        checkpoint_path = Path(partial.checkpoint_path)
        self.assertTrue(checkpoint_path.is_file())
        saved = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        self.assertEqual(set(saved["chunks"]), {"0"})
        self.assertIn("quota exhausted", " ".join(partial.warnings))
        self.assertEqual(calls, [0, 1])

        resumed_calls = []

        def succeed(provider, item, **kwargs):
            resumed_calls.append(item.index)
            return stt_engine.ChunkTranscript([self._segment(2, f"resumed {item.index}")], "m")

        with patch.object(stt_engine, "_transcribe_chunk", side_effect=succeed):
            complete = stt_engine.transcribe_chunks(
                self.chunks, provider="gemini", api_key=SENTINEL,
                checkpoint_dir=self.checkpoints, min_interval_sec=0,
            )

        self.assertFalse(complete.partial)
        self.assertEqual(resumed_calls, [1, 2])
        self.assertEqual(complete.chunks_completed, 3)
        self.assertEqual(complete.checkpoint_path, "")
        self.assertFalse(checkpoint_path.exists())
        self.assertIn("[00:01] **[Speaker 1]**: chunk 0", complete.markdown)

    def test_strict_mode_raises_typed_partial_error(self):
        def fail(provider, item, **kwargs):
            raise stt_engine.SttRateLimitError("429 from provider")

        with patch.object(stt_engine, "_transcribe_chunk", side_effect=fail):
            with self.assertRaises(stt_engine.SttPartialError) as raised:
                stt_engine.transcribe_chunks(
                    self.chunks, provider="deepgram", api_key=SENTINEL,
                    checkpoint_dir=self.checkpoints, min_interval_sec=0,
                    allow_partial=False,
                )
        self.assertTrue(raised.exception.result.partial)
        self.assertEqual(raised.exception.result.chunks_completed, 0)

    def test_fingerprint_changes_with_provider_or_settings(self):
        first = stt_engine.checkpoint_fingerprint(
            self.chunks, provider="gemini", model="m", language="id_en", diarize=True
        )
        second = stt_engine.checkpoint_fingerprint(
            self.chunks, provider="deepgram", model="m", language="id_en", diarize=True
        )
        self.assertNotEqual(first, second)
        self.assertEqual(first, stt_engine.checkpoint_fingerprint(
            self.chunks, provider="gemini", model="m", language="id_en", diarize=True
        ))


class FileTranscriptionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.source = self.tmp / "meeting.mp3"
        self.source.write_bytes(b"ID3" + b"x" * 512)
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.chunks = [chunk(self.work, index, index * 600.0) for index in range(2)]

    def test_success_cleans_temp_workdir(self):
        def fake(provider, item, **kwargs):
            return stt_engine.ChunkTranscript(
                [stt_engine.TranscriptSegment(1, 3, "S1", "Hello")], "gemini-3.8-flash"
            )

        with patch.object(audio_engine, "split_audio_chunks", return_value=self.chunks), \
             patch.object(stt_engine, "_transcribe_chunk", side_effect=fake), \
             patch.object(audio_engine, "cleanup_audio_workdir") as cleanup:
            result = stt_engine.transcribe_audio(
                self.source, provider="gemini", api_key=SENTINEL,
                workdir=self.work, checkpoint_dir=self.tmp / "cp",
                min_interval_sec=0,
            )
        self.assertFalse(result.partial)
        cleanup.assert_called_once_with(self.work)

    def test_partial_keeps_temp_workdir_for_resume(self):
        def fail(provider, item, **kwargs):
            raise stt_engine.SttError("quota exhausted")

        with patch.object(audio_engine, "split_audio_chunks", return_value=self.chunks), \
             patch.object(stt_engine, "_transcribe_chunk", side_effect=fail), \
             patch.object(audio_engine, "cleanup_audio_workdir") as cleanup:
            result = stt_engine.transcribe_audio(
                self.source, provider="gemini", api_key=SENTINEL,
                workdir=self.work, checkpoint_dir=self.tmp / "cp",
                min_interval_sec=0,
            )
        self.assertTrue(result.partial)
        cleanup.assert_not_called()
        self.assertTrue(any("Temporary audio kept" in warning for warning in result.warnings))


class VaultResolutionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        secret_vault.set_vault_path(self.tmp / "secrets.dat")
        secret_vault.set_cipher_backend(xor_cipher, xor_cipher)
        self.addCleanup(secret_vault.reset_cipher_backend)
        self.addCleanup(secret_vault.set_vault_path, None)

    def _config_with_gemini_ai(self):
        config, _ = config_manager.normalize_config({})
        config["ai_profiles"] = [{
            "id": "gemini-default", "label": "Google Gemini", "kind": "gemini",
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "default_model": "", "requires_key": True,
        }]
        config["ai_active_profile_id"] = "gemini-default"
        return config

    def test_dedicated_key_wins(self):
        secret_vault.set_secret("stt:gemini", SENTINEL)
        key, status, reused = stt_engine.resolve_stt_key("gemini", config={})
        self.assertEqual(key, SENTINEL)
        self.assertEqual(status, "configured")
        self.assertFalse(reused)

    def test_gemini_falls_back_to_ai_profile_key(self):
        config = self._config_with_gemini_ai()
        secret_vault.set_secret("gemini-default", AI_SENTINEL)
        key, status, reused = stt_engine.resolve_stt_key("gemini", config=config)
        self.assertEqual(key, AI_SENTINEL)
        self.assertEqual(status, "reusing_ai_profile")
        self.assertTrue(reused)

    def test_reuse_toggle_disables_ai_fallback(self):
        config = self._config_with_gemini_ai()
        config["stt_reuse_gemini_ai_key"] = False
        secret_vault.set_secret("gemini-default", AI_SENTINEL)
        key, status, reused = stt_engine.resolve_stt_key("gemini", config=config)
        self.assertEqual(key, "")
        self.assertEqual(status, "missing")
        self.assertFalse(reused)

    def test_status_map_is_masked_and_never_returns_raw_keys(self):
        secret_vault.set_secret("stt:deepgram", DEEPGRAM_SENTINEL)
        config = self._config_with_gemini_ai()
        secret_vault.set_secret("gemini-default", AI_SENTINEL)
        statuses = stt_engine.stt_key_statuses(config)
        # Phase B (ADR 0012): whisper_local joined as a keyless 5th provider.
        self.assertEqual(
            set(statuses),
            {"gemini", "speechmatics", "deepgram", "assemblyai", "whisper_local"})
        self.assertEqual(statuses["whisper_local"]["status"], "configured")
        self.assertEqual(statuses["whisper_local"]["hint"], "local")
        self.assertEqual(statuses["deepgram"]["status"], "configured")
        self.assertEqual(statuses["deepgram"]["hint"], "••••3456")
        self.assertEqual(statuses["gemini"]["status"], "reusing_ai_profile")
        self.assertTrue(statuses["gemini"]["reused_from_ai"])
        payload = json.dumps(statuses)
        self.assertNotIn(DEEPGRAM_SENTINEL, payload)
        self.assertNotIn(AI_SENTINEL, payload)

    def test_locked_entries_report_locked_without_hint(self):
        with patch.object(secret_vault, "get_status_and_hint", side_effect=lambda key: (
            ("locked_other_pc", "blob") if key == "stt:speechmatics" else ("missing", "")
        )):
            statuses = stt_engine.stt_key_statuses({})
        self.assertEqual(statuses["speechmatics"]["status"], "locked_other_pc")
        self.assertEqual(statuses["speechmatics"]["hint"], "")

    def test_readiness_uses_the_job_resolver_for_all_providers(self):
        secret_vault.set_secret("stt:gemini", SENTINEL)
        secret_vault.set_secret("stt:deepgram", DEEPGRAM_SENTINEL)
        config = self._config_with_gemini_ai()
        secret_vault.set_secret("gemini-default", AI_SENTINEL)
        readiness = stt_engine.stt_readiness(config)
        self.assertEqual(set(readiness), set(config_manager.STT_PROVIDERS))
        for provider in config_manager.STT_PROVIDERS:
            key, status, reused = stt_engine.resolve_stt_key(provider, config)
            entry = readiness[provider]
            if provider in stt_engine.STT_KEYLESS_PROVIDERS:
                # Keyless local provider (ADR 0012): readiness mirrors the
                # installed binary/model/ffmpeg, not a vault key. In this
                # clean test environment nothing is installed, so it must
                # honestly report not-ready while staying "configured".
                self.assertEqual(key, "", provider)
                self.assertFalse(entry["ready"], provider)
                self.assertTrue(entry["configured"], provider)
                self.assertFalse(entry["reused_from_ai"], provider)
                self.assertFalse(entry["locked"], provider)
                self.assertEqual(
                    set(entry),
                    {"ready", "configured", "reused_from_ai", "locked"},
                    provider,
                )
                continue
            self.assertEqual(entry["ready"], bool(key), provider)
            self.assertEqual(entry["configured"], status == "configured", provider)
            self.assertEqual(entry["reused_from_ai"], reused, provider)
            self.assertEqual(entry["locked"], status == "locked_other_pc", provider)
            self.assertEqual(
                set(entry),
                {"ready", "configured", "reused_from_ai", "locked"},
                provider,
            )
            self.assertTrue(
                all(isinstance(value, bool) for value in entry.values()), provider
            )
        payload = json.dumps(readiness)
        for secret in (SENTINEL, AI_SENTINEL, DEEPGRAM_SENTINEL):
            self.assertNotIn(secret, payload)
        self.assertNotIn("hint", payload)

    def test_readiness_gemini_reuse_and_explicit_clear(self):
        config = self._config_with_gemini_ai()
        secret_vault.set_secret("gemini-default", AI_SENTINEL)
        readiness = stt_engine.stt_readiness(config)["gemini"]
        self.assertTrue(readiness["ready"])
        self.assertFalse(readiness["configured"])
        self.assertTrue(readiness["reused_from_ai"])
        self.assertFalse(readiness["locked"])

        secret_vault.clear_secret("gemini-default")
        readiness = stt_engine.stt_readiness(config)["gemini"]
        self.assertFalse(readiness["ready"])
        self.assertFalse(readiness["reused_from_ai"])

    def test_locked_key_never_reports_ai_reuse_readiness(self):
        config = self._config_with_gemini_ai()
        secret_vault.set_secret("gemini-default", AI_SENTINEL)

        def fake_get(key):
            if key == "stt:gemini":
                return "", "locked_other_pc"
            if key == "gemini-default":
                return AI_SENTINEL, "configured"
            return "", "missing"

        with patch.object(secret_vault, "get_secret", side_effect=fake_get):
            readiness = stt_engine.stt_readiness(config)["gemini"]
        self.assertFalse(readiness["ready"])
        self.assertFalse(readiness["reused_from_ai"])
        self.assertTrue(readiness["locked"])


class BridgeSttTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        secret_vault.set_vault_path(self.tmp / "secrets.dat")
        secret_vault.set_cipher_backend(xor_cipher, xor_cipher)
        self.addCleanup(secret_vault.reset_cipher_backend)
        self.addCleanup(secret_vault.set_vault_path, None)
        self.bridge = ui_bridge.UiBridge(config=dict(config_manager.DEFAULT_CONFIG))

    def test_set_and_clear_stt_key_returns_status_only(self):
        result = self.bridge.set_stt_api_key("deepgram", DEEPGRAM_SENTINEL)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["provider"], "deepgram")
        self.assertEqual(
            result["data"]["stt_key_statuses"]["deepgram"]["status"], "configured"
        )
        self.assertNotIn(DEEPGRAM_SENTINEL, json.dumps(result))

        cleared = self.bridge.clear_stt_api_key("deepgram")
        self.assertTrue(cleared["ok"], cleared)
        self.assertEqual(
            cleared["data"]["stt_key_statuses"]["deepgram"]["status"], "missing"
        )

    def test_bootstrap_and_key_payloads_expose_boolean_readiness_only(self):
        result = self.bridge.set_stt_api_key("deepgram", DEEPGRAM_SENTINEL)
        self.assertTrue(result["ok"], result)
        readiness = result["data"]["stt_readiness"]
        self.assertTrue(readiness["deepgram"]["ready"])
        self.assertTrue(readiness["deepgram"]["configured"])
        self.assertEqual(
            set(readiness["deepgram"]),
            {"ready", "configured", "reused_from_ai", "locked"},
        )
        self.assertNotIn(DEEPGRAM_SENTINEL, json.dumps(result))
        self.assertNotIn("hint", json.dumps(readiness))

        boot = self.bridge.get_bootstrap()["data"]
        self.assertTrue(boot["stt_readiness"]["deepgram"]["ready"])
        self.assertNotIn(DEEPGRAM_SENTINEL, json.dumps(boot))
        self.assertNotIn("hint", json.dumps(boot["stt_readiness"]))

        cleared = self.bridge.clear_stt_api_key("deepgram")
        self.assertTrue(cleared["ok"], cleared)
        self.assertFalse(cleared["data"]["stt_readiness"]["deepgram"]["ready"])
        self.assertFalse(
            self.bridge.get_bootstrap()["data"]["stt_readiness"]["deepgram"]["ready"]
        )

    def test_bootstrap_gemini_reuse_is_ready_and_boolean_only(self):
        config = dict(config_manager.DEFAULT_CONFIG)
        config["ai_profiles"] = [{
            "id": "gemini-default", "label": "Google Gemini", "kind": "gemini",
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "default_model": "", "requires_key": True,
        }]
        config["ai_active_profile_id"] = "gemini-default"
        secret_vault.set_secret("gemini-default", AI_SENTINEL)
        bridge = ui_bridge.UiBridge(config=config)
        readiness = bridge.get_bootstrap()["data"]["stt_readiness"]["gemini"]
        self.assertTrue(readiness["ready"])
        self.assertFalse(readiness["configured"])
        self.assertTrue(readiness["reused_from_ai"])
        self.assertNotIn(AI_SENTINEL, json.dumps(readiness))

    def test_invalid_provider_is_rejected(self):
        result = self.bridge.set_stt_api_key("not-a-provider", "secret")
        self.assertFalse(result["ok"])
        self.assertIn("Unknown STT provider", result["error"])

    def test_test_connection_without_key_is_actionable(self):
        result = self.bridge.test_stt_connection("assemblyai")
        self.assertFalse(result["ok"])
        self.assertIn("Missing", result["error"])
        self.assertNotIn("Traceback", result["error"])

    def test_test_connection_uses_resolved_key_and_scrubs(self):
        self.bridge.set_stt_api_key("gemini", SENTINEL)
        expected = stt_engine.SttConnectionResult(False, f"bad key {SENTINEL}", 401)
        with patch.object(stt_engine, "test_stt_connection", return_value=expected) as probe:
            result = self.bridge.test_stt_connection("gemini")
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["data"]["ok"])
        self.assertEqual(result["data"]["provider"], "gemini")
        self.assertNotIn(SENTINEL, json.dumps(result))
        self.assertNotIn(SENTINEL, json.dumps(self.bridge.events))
        probe.assert_called_once()
        self.assertEqual(probe.call_args.kwargs.get("api_key"), SENTINEL)

    def test_bootstrap_exposes_statuses_and_does_not_create_checkpoints(self):
        checkpoints = self.tmp / "stt_checkpoints"
        with patch.object(stt_engine, "CHECKPOINT_DIR", checkpoints):
            result = self.bridge.get_bootstrap()
        self.assertTrue(result["ok"], result)
        statuses = result["data"]["stt_key_statuses"]
        # Phase B (ADR 0012): whisper_local joined as a keyless 5th provider.
        self.assertEqual(
            set(statuses),
            {"gemini", "speechmatics", "deepgram", "assemblyai", "whisper_local"})
        self.assertFalse(checkpoints.exists())
        for field in (
            "stt_provider", "stt_model", "stt_language", "stt_diarize",
            "stt_speechmatics_region", "stt_chunk_minutes",
            "stt_reuse_gemini_ai_key", "stt_delete_temp_audio",
        ):
            self.assertIn(field, result["data"]["config"])

    def test_sentinel_never_leaks_into_config_or_bootstrap(self):
        self.bridge.config["stt_api_key"] = SENTINEL
        self.bridge.set_stt_api_key("gemini", SENTINEL)
        bootstrap = json.dumps(self.bridge.get_bootstrap())
        safe_config = json.dumps(self.bridge._safe_config())
        self.assertNotIn(SENTINEL, bootstrap)
        self.assertNotIn(SENTINEL, safe_config)
        self.assertNotIn("stt_api_key", json.dumps(self.bridge._safe_config()))
        self.assertNotIn(SENTINEL, self.bridge._scrub(f"failure {SENTINEL}"))
        self.assertNotIn(SENTINEL, json.dumps(self.bridge.events))


class ConnectionTesterTests(unittest.TestCase):
    def test_all_providers_use_cheap_metadata_endpoints(self):
        cases = {
            "gemini": ("/v1beta/models", "x-goog-api-key", SENTINEL),
            "speechmatics": ("/v2/jobs?limit=1", "Authorization", f"Bearer {SENTINEL}"),
            "deepgram": ("/v1/projects", "Authorization", f"Token {SENTINEL}"),
            "assemblyai": ("/v2/transcript?limit=1", "authorization", SENTINEL),
        }
        for provider, (needle, header, expected) in cases.items():
            calls = []

            def handler(method, url, **kwargs):
                calls.append((method, url, kwargs))
                return FakeResponse({})

            with self.subTest(provider=provider), \
                 patch.object(stt_engine.requests, "request", side_effect=handler):
                result = stt_engine.test_stt_connection(provider, SENTINEL)
            self.assertTrue(result.ok, provider)
            self.assertIn(needle, calls[0][1])
            self.assertEqual(calls[0][2]["headers"][header], expected)
            self.assertNotIn("key=", calls[0][1])

    def test_gemini_probe_is_cheap_and_uses_header_key(self):
        calls = []

        def handler(method, url, **kwargs):
            calls.append((method, url, kwargs))
            return FakeResponse({"models": []})

        with patch.object(stt_engine.requests, "request", side_effect=handler):
            result = stt_engine.test_stt_connection("gemini", SENTINEL)

        self.assertTrue(result.ok)
        self.assertEqual(calls[0][0], "GET")
        self.assertIn("/v1beta/models", calls[0][1])
        self.assertNotIn("key=", calls[0][1])
        self.assertEqual(calls[0][2]["headers"]["x-goog-api-key"], SENTINEL)

    def test_provider_error_messages_are_scrubbed(self):
        def handler(method, url, **kwargs):
            return FakeResponse({}, 401, text=f"invalid {SENTINEL}")

        with patch.object(stt_engine.requests, "request", side_effect=handler):
            result = stt_engine.test_stt_connection("deepgram", SENTINEL)
        self.assertFalse(result.ok)
        self.assertNotIn(SENTINEL, result.message)
        self.assertIn("401", result.message)


class CancellationTests(unittest.TestCase):
    """Stage 4A: cancel stops before the next chunk and keeps resume state."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.checkpoints = self.root / "checkpoints"
        self.chunks = [
            chunk(self.root, 0, 0.0),
            chunk(self.root, 1, 600.0),
            chunk(self.root, 2, 1200.0),
        ]

    def _handler(self, calls, event):
        def handler(method, url, **kwargs):
            calls.append(url)
            event.set()
            return FakeResponse({"results": {"utterances": [
                {"speaker": 0, "start": 0.0, "end": 1.0, "transcript": "halo"},
            ]}})

        return handler

    def test_cancel_between_chunks_keeps_checkpoint_and_resumes(self):
        event = threading.Event()
        calls: list[str] = []
        with patch.object(
            stt_engine.requests, "request", side_effect=self._handler(calls, event)
        ):
            result = stt_engine.transcribe_chunks(
                self.chunks,
                provider="deepgram",
                api_key=DEEPGRAM_SENTINEL,
                checkpoint_dir=self.checkpoints,
                checkpoint_key="cancel-run",
                min_interval_sec=0,
                cancel_event=event,
            )
        self.assertEqual(len(calls), 1)
        self.assertTrue(result.partial)
        self.assertEqual(result.chunks_completed, 1)
        self.assertEqual(result.chunks_total, 3)
        self.assertTrue(any("cancel" in warning.lower() for warning in result.warnings))
        checkpoint = self.checkpoints / "cancel-run.json"
        self.assertTrue(checkpoint.is_file())

        event.clear()
        calls.clear()

        def pass_through(method, url, **kwargs):
            calls.append(url)
            return FakeResponse({"results": {"utterances": [
                {"speaker": 0, "start": 0.0, "end": 1.0, "transcript": "halo"},
            ]}})

        with patch.object(stt_engine.requests, "request", side_effect=pass_through):
            resumed = stt_engine.transcribe_chunks(
                self.chunks,
                provider="deepgram",
                api_key=DEEPGRAM_SENTINEL,
                checkpoint_dir=self.checkpoints,
                checkpoint_key="cancel-run",
                min_interval_sec=0,
                cancel_event=event,
            )
        # Only the two unfinished chunks are re-sent; the completed chunk is
        # never re-billed, and the checkpoint is removed on completion.
        self.assertEqual(len(calls), 2)
        self.assertFalse(resumed.partial)
        self.assertEqual(resumed.chunks_completed, 3)
        self.assertFalse(checkpoint.exists())

    def test_cancel_strict_mode_raises_typed_partial_error(self):
        event = threading.Event()
        event.set()
        with self.assertRaises(stt_engine.SttPartialError) as raised:
            stt_engine.transcribe_chunks(
                self.chunks,
                provider="deepgram",
                api_key=DEEPGRAM_SENTINEL,
                checkpoint_dir=self.checkpoints,
                checkpoint_key="cancel-strict",
                min_interval_sec=0,
                allow_partial=False,
                cancel_event=event,
            )
        self.assertTrue(raised.exception.result.partial)
        self.assertEqual(raised.exception.result.chunks_completed, 0)


if __name__ == "__main__":
    unittest.main()
