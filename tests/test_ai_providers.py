"""Protocol tests for src/ai_providers.py (all HTTP mocked)."""

from __future__ import annotations

import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import ai_providers  # noqa: E402
import config_manager  # noqa: E402
import requests  # noqa: E402
import secret_vault  # noqa: E402
import summarizer  # noqa: E402

SENTINEL = "sk-PROVIDER-TEST-SECRET-2222"


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload


def resolved(kind, base_url, model="m1", key=SENTINEL):
    return ai_providers.ResolvedProviderConfig(
        profile_id="p1", kind=kind, base_url=base_url, model=model,
        api_key=key, requires_key=bool(key), label="Test",
    )


class OpenAiProtocolTests(unittest.TestCase):
    def test_chat_success_headers_and_payload(self):
        calls = []

        def fake_post(url, **kwargs):
            calls.append((url, kwargs))
            return FakeResponse(200, {"choices": [{"message": {"content": "hello"}}]})

        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            text = ai_providers.chat_completion(
                resolved("openai_compatible", "https://api.openai.com/v1"),
                "SYS", "USER", temperature=0.2, max_tokens=99,
            )
        self.assertEqual(text, "hello")
        url, kwargs = calls[0]
        self.assertEqual(url, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], f"Bearer {SENTINEL}")
        self.assertEqual(kwargs["json"]["messages"][0], {"role": "system", "content": "SYS"})
        self.assertEqual(kwargs["json"]["temperature"], 0.2)
        self.assertEqual(kwargs["json"]["max_tokens"], 99)

    def test_local_openai_without_key_omits_auth_header(self):
        calls = []

        def fake_post(url, **kwargs):
            calls.append(kwargs)
            return FakeResponse(200, {"choices": [{"message": {"content": "ok"}}]})

        local = resolved("openai_compatible", "http://localhost:11434/v1", key="")
        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            ai_providers.chat_completion(local, "S", "U")
        self.assertNotIn("Authorization", calls[0]["headers"])

    def test_models_listing(self):
        def fake_get(url, **kwargs):
            return FakeResponse(200, {"data": [{"id": "b"}, {"id": "a"}, {"id": "a"}]})

        with patch.object(ai_providers.requests, "get", side_effect=fake_get):
            result = ai_providers.fetch_models_for(
                resolved("openai_compatible", "https://api.openai.com/v1/")
            )
        self.assertTrue(result.ok)
        self.assertEqual(result.models, ["a", "b"])


class AnthropicProtocolTests(unittest.TestCase):
    def test_chat_shape_headers_and_text_blocks(self):
        calls = []

        def fake_post(url, **kwargs):
            calls.append((url, kwargs))
            return FakeResponse(200, {"content": [
                {"type": "text", "text": "part one"},
                {"type": "thinking", "thinking": "ignored"},
                {"type": "text", "text": "part two"},
            ]})

        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            text = ai_providers.chat_completion(
                resolved("anthropic", "https://api.anthropic.com/v1", model="claude-x"),
                "SYS", "USER",
            )
        self.assertEqual(text, "part one\npart two")
        url, kwargs = calls[0]
        self.assertEqual(url, "https://api.anthropic.com/v1/messages")
        self.assertEqual(kwargs["headers"]["x-api-key"], SENTINEL)
        self.assertEqual(kwargs["headers"]["anthropic-version"], "2023-06-01")
        body = kwargs["json"]
        self.assertEqual(body["system"], "SYS")
        self.assertEqual(body["messages"], [{"role": "user", "content": "USER"}])
        self.assertEqual(body["max_tokens"], 8192)
        self.assertEqual(body["model"], "claude-x")

    def test_explicit_max_tokens_kept_and_empty_system_omitted(self):
        calls = []

        def fake_post(url, **kwargs):
            calls.append(kwargs)
            return FakeResponse(200, {"content": [{"type": "text", "text": "ok"}]})

        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            ai_providers.chat_completion(
                resolved("anthropic", "https://api.anthropic.com/v1", model="claude-x"),
                "", "USER", max_tokens=16384,
            )
        self.assertEqual(calls[0]["json"]["max_tokens"], 16384)
        self.assertNotIn("system", calls[0]["json"])

    def test_models_listing(self):
        def fake_get(url, **kwargs):
            self.assertEqual(kwargs["headers"]["x-api-key"], SENTINEL)
            return FakeResponse(200, {"data": [{"id": "claude-y"}, {"id": "claude-x"}]})

        with patch.object(ai_providers.requests, "get", side_effect=fake_get):
            result = ai_providers.fetch_models_for(resolved("anthropic", "https://api.anthropic.com/v1"))
        self.assertTrue(result.ok)
        self.assertEqual(result.models, ["claude-x", "claude-y"])


class GeminiProtocolTests(unittest.TestCase):
    def test_chat_shape_header_never_query_key(self):
        calls = []

        def fake_post(url, **kwargs):
            calls.append((url, kwargs))
            return FakeResponse(200, {"candidates": [
                {"content": {"parts": [{"text": "g1"}, {"text": "g2"}]}}
            ]})

        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            text = ai_providers.chat_completion(
                resolved("gemini", "https://generativelanguage.googleapis.com/v1beta",
                         model="gemini-2.0-flash"),
                "SYS", "USER", temperature=0.1, max_tokens=123,
            )
        self.assertEqual(text, "g1\ng2")
        url, kwargs = calls[0]
        self.assertIn("/models/gemini-2.0-flash:generateContent", url)
        self.assertNotIn("?key=", url)
        self.assertNotIn("key=", url)
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], SENTINEL)
        body = kwargs["json"]
        self.assertEqual(body["system_instruction"], {"parts": [{"text": "SYS"}]})
        self.assertEqual(body["contents"], [{"role": "user", "parts": [{"text": "USER"}]}])
        self.assertEqual(body["generationConfig"], {"temperature": 0.1, "maxOutputTokens": 123})

    def test_user_typed_models_prefix_never_double_prefixes(self):
        urls = []

        def fake_post(url, **kwargs):
            urls.append(url)
            return FakeResponse(200, {"candidates": [
                {"content": {"parts": [{"text": "ok"}]}}
            ]})

        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            for model_id in ("models/gemini-2.0-flash", "models/models/gemini-2.0-flash", "gemini-2.0-flash"):
                ai_providers.chat_completion(
                    resolved("gemini", "https://generativelanguage.googleapis.com/v1beta", model=model_id),
                    "S", "U",
                )
        for url in urls:
            self.assertTrue(url.endswith("/models/gemini-2.0-flash:generateContent"), url)
            self.assertNotIn("/models/models/", url)

    def test_models_filter_generate_content_and_strip_prefix(self):
        def fake_get(url, **kwargs):
            return FakeResponse(200, {"models": [
                {"name": "models/gemini-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/embed-1", "supportedGenerationMethods": ["embedContent"]},
                {"name": "models/gemini-pro"},
            ]})

        with patch.object(ai_providers.requests, "get", side_effect=fake_get):
            result = ai_providers.fetch_models_for(
                resolved("gemini", "https://generativelanguage.googleapis.com/v1beta")
            )
        self.assertTrue(result.ok)
        self.assertEqual(result.models, ["gemini-flash", "gemini-pro"])


class RetryAndErrorTests(unittest.TestCase):
    def test_transient_retries_then_succeeds(self):
        responses = [
            FakeResponse(503, text="busy"),
            FakeResponse(200, {"choices": [{"message": {"content": "ok"}}]}),
        ]

        def fake_post(url, **kwargs):
            return responses.pop(0)

        with patch.object(ai_providers.requests, "post", side_effect=fake_post), \
             patch.object(ai_providers.time, "sleep", lambda _s: None):
            text = ai_providers.chat_completion(
                resolved("openai_compatible", "https://api.openai.com/v1"), "S", "U"
            )
        self.assertEqual(text, "ok")

    def test_fatal_auth_fails_fast_and_scrubs_sentinel(self):
        calls = []

        def fake_post(url, **kwargs):
            calls.append(url)
            return FakeResponse(401, text=f"bad key {SENTINEL}")

        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            with self.assertRaises(ai_providers.ProviderError) as ctx:
                ai_providers.chat_completion(
                    resolved("openai_compatible", "https://api.openai.com/v1"), "S", "U"
                )
        self.assertEqual(len(calls), 1)
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertNotIn(SENTINEL, str(ctx.exception))

    def test_network_error_scrubbed_after_retries(self):
        def fake_post(url, **kwargs):
            raise requests.exceptions.ConnectionError(f"socket reset by {SENTINEL}")

        with patch.object(ai_providers.requests, "post", side_effect=fake_post), \
             patch.object(ai_providers.time, "sleep", lambda _s: None):
            with self.assertRaises(ai_providers.ProviderError) as ctx:
                ai_providers.chat_completion(
                    resolved("anthropic", "https://api.anthropic.com/v1"), "S", "U", max_retries=1
                )
        self.assertNotIn(SENTINEL, str(ctx.exception))

    def test_empty_and_malformed_responses_raise_provider_error(self):
        empty = FakeResponse(200, {"choices": [{"message": {"content": "  "}}]})
        with patch.object(ai_providers.requests, "post", return_value=empty):
            with self.assertRaises(ai_providers.ProviderError):
                ai_providers.chat_completion(
                    resolved("openai_compatible", "https://api.openai.com/v1"), "S", "U", max_retries=0
                )
        malformed = FakeResponse(200, None)
        with patch.object(ai_providers.requests, "post", return_value=malformed):
            with self.assertRaises(ai_providers.ProviderError) as ctx:
                ai_providers.chat_completion(
                    resolved("gemini", "https://generativelanguage.googleapis.com/v1beta"), "S", "U", max_retries=0
                )
        self.assertNotIn(SENTINEL, str(ctx.exception))

    def test_test_connection_scrubs_and_reports(self):
        def fake_post(url, **kwargs):
            return FakeResponse(401, text=f"nope {SENTINEL}")

        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            result = ai_providers.test_connection_for(
                resolved("gemini", "https://generativelanguage.googleapis.com/v1beta")
            )
        self.assertFalse(result.ok)
        self.assertEqual(result.status_code, 401)
        self.assertNotIn(SENTINEL, result.message)


FLOWCHART_JSON = json.dumps([{
    "schema": 1,
    "title": "Summary Workflow",
    "direction": "TD",
    "nodes": [
        {"id": "n1", "label": "Open the transcript", "kind": "start_end"},
        {"id": "n2", "label": "Choose a preset", "kind": "decision", "focal": True},
        {"id": "n3", "label": "Generate the summary", "kind": "step"},
        {"id": "n4", "label": "Archive the result", "kind": "store"},
    ],
    "edges": [
        {"from": "n1", "to": "n2"},
        {"from": "n2", "to": "n3", "label": "YES", "style": "solid"},
        {"from": "n3", "to": "n4", "label": "DONE"},
    ],
}])


def write_transcript(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        'title: "Sample Video"\n'
        'language: "en-US"\n'
        'channel: "Chan"\n'
        'published: "2024-01-02"\n'
        'url: "https://www.youtube.com/watch?v=abcdefghijk"\n'
        'video_id: "abcdefghijk"\n'
        "---\n\n# Sample Video\n\nA short English transcript with [00:05] detail.\n",
        encoding="utf-8",
    )
    return path


class RoutingThroughResolvedTests(unittest.TestCase):
    """Every summarizer LLM call must use the resolved provider protocol."""

    def seed_vault(self, tmp: str, profile_id: str) -> None:
        """M1.2: live keys resolve from the vault only — seed it isolated."""
        vault = Path(tmp) / "secrets.dat"
        patcher = patch.object(secret_vault, "VAULT_PATH", vault)
        patcher.start()
        self.addCleanup(patcher.stop)
        secret_vault.set_cipher_backend(
            lambda data: base64.b64encode(data[::-1]),
            lambda blob: base64.b64decode(blob)[::-1],
        )
        self.addCleanup(secret_vault.reset_cipher_backend)
        self.addCleanup(secret_vault.clear_tracked_secrets)
        secret_vault.set_secret(profile_id, SENTINEL)

    def test_cjk_retry_uses_anthropic_for_both_calls(self):
        calls = []
        responses = [
            FakeResponse(200, {"content": [{"type": "text", "text": "这是一个中文摘要，直接返回中文内容。" * 3}]}),
            FakeResponse(200, {"content": [{"type": "text", "text": "English summary text."}]}),
        ]

        def fake_post(url, **kwargs):
            calls.append((url, kwargs))
            return responses.pop(0)

        target = resolved("anthropic", "https://api.anthropic.com/v1", model="claude-x")
        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            text = summarizer._chat_with_language_retry(
                target, SENTINEL, "claude-x", "SYS", "source text", language="en-US"
            )
        self.assertEqual(text, "English summary text.")
        self.assertEqual(len(calls), 2)
        for url, kwargs in calls:
            self.assertTrue(url.endswith("/messages"), url)
            self.assertEqual(kwargs["headers"]["x-api-key"], SENTINEL)

    def test_flowchart_retry_uses_gemini_and_normalizes_model(self):
        calls = []
        responses = [
            FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}),
            FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": FLOWCHART_JSON}]}}]}),
        ]

        def fake_post(url, **kwargs):
            calls.append((url, kwargs))
            return responses.pop(0)

        target = resolved(
            "gemini", "https://generativelanguage.googleapis.com/v1beta",
            model="models/gemini-2.0-flash",
        )
        with patch.object(ai_providers.requests, "post", side_effect=fake_post):
            encoded = summarizer._chat_flowchart_with_retry(
                target, SENTINEL, "models/gemini-2.0-flash", "SYS", "source text", language="en-US"
            )
        self.assertIn("yt-flowchart-json", encoded)
        self.assertEqual(len(calls), 2)
        for url, kwargs in calls:
            self.assertTrue(url.endswith("/models/gemini-2.0-flash:generateContent"), url)
            self.assertNotIn("/models/models/", url)
            self.assertEqual(kwargs["headers"]["x-goog-api-key"], SENTINEL)

    def test_summarize_file_anthropic_planner_and_summary_both_messages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = write_transcript(root / "Output" / "Chan" / "Transcript" / "2024-01-02 - Sample.md")
            config, _ = config_manager.normalize_config({
                "output_dir": str(root / "Output"),
                "ai_profiles": [{
                    "id": "anthropic-default", "label": "Anthropic Claude", "kind": "anthropic",
                    "base_url": "https://api.anthropic.com/v1",
                    "default_model": "claude-sonnet-4-20250514", "requires_key": True,
                }],
                "ai_active_profile_id": "anthropic-default",
                "ai_active_model": "claude-sonnet-4-20250514",
                "ai_overwrite_existing": True,
            })
            self.seed_vault(tmp, "anthropic-default")
            calls = []

            def fake_post(url, **kwargs):
                calls.append((url, kwargs))
                system = str(kwargs["json"].get("system") or "")
                if "visual planner" in system:
                    return FakeResponse(200, {"content": [{"type": "text", "text": "[]"}]})
                return FakeResponse(200, {"content": [
                    {"type": "text", "text": "# Summary\n\n- Point [00:05]"}
                ]})

            with patch.object(ai_providers.requests, "post", side_effect=fake_post):
                result = summarizer.summarize_file(
                    source, config, preset_key="exhaustive", visual_planner=True
                )
            self.assertEqual(result.status, "success", result.message)
            self.assertGreaterEqual(len(calls), 2)  # planner + summary
            for url, kwargs in calls:
                self.assertTrue(url.endswith("/messages"), url)
                self.assertEqual(kwargs["headers"]["x-api-key"], SENTINEL)
                self.assertEqual(kwargs["json"]["max_tokens"] >= 8192 or "visual planner" in str(kwargs["json"].get("system") or ""), True)

    def test_resolve_ignores_stale_legacy_mirrors(self):
        resolved = ai_providers.resolve_provider_config({
            "ai_profiles": [{
                "id": "anthropic-default", "label": "Anthropic Claude", "kind": "anthropic",
                "base_url": "https://api.anthropic.com/v1",
                "default_model": "claude-sonnet-4-20250514", "requires_key": True,
            }],
            "ai_active_profile_id": "anthropic-default",
            "ai_active_model": "claude-sonnet-4-20250514",
            "ai_api_base_url": "https://wrong.example/v1",
            "ai_model": "wrong-model",
            "ai_api_key": SENTINEL,
        })
        self.assertEqual(resolved.kind, "anthropic")
        self.assertEqual(resolved.base_url, "https://api.anthropic.com/v1")
        self.assertEqual(resolved.model, "claude-sonnet-4-20250514")

    def test_summarize_file_gemini_never_calls_openai(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = write_transcript(root / "Output" / "Chan" / "Transcript" / "2024-01-02 - Sample.md")
            config, _ = config_manager.normalize_config({
                "output_dir": str(root / "Output"),
                "ai_profiles": [{
                    "id": "gemini-default", "label": "Google Gemini", "kind": "gemini",
                    "base_url": "https://generativelanguage.googleapis.com/v1beta",
                    "default_model": "gemini-2.0-flash", "requires_key": True,
                }],
                "ai_active_profile_id": "gemini-default",
                "ai_active_model": "gemini-2.0-flash",
                "ai_overwrite_existing": True,
            })
            self.seed_vault(tmp, "gemini-default")
            calls = []

            def fake_post(url, **kwargs):
                calls.append((url, kwargs))
                return FakeResponse(200, {"candidates": [
                    {"content": {"parts": [{"text": "# Brief\n\n- Point [00:05]"}]}}
                ]})

            with patch.object(ai_providers.requests, "post", side_effect=fake_post):
                result = summarizer.summarize_file(source, config, preset_key="brief")
            self.assertEqual(result.status, "success", result.message)
            self.assertEqual(len(calls), 1)
            url, kwargs = calls[0]
            self.assertTrue(url.endswith("/models/gemini-2.0-flash:generateContent"), url)
            self.assertEqual(kwargs["headers"]["x-goog-api-key"], SENTINEL)
            self.assertNotIn("Authorization", kwargs["headers"])


class BlankModelTests(unittest.TestCase):
    def test_fetch_models_succeeds_with_blank_model(self):
        def fake_get(url, **kwargs):
            return FakeResponse(200, {"data": [{"id": "gpt-4o-mini"}, {"id": "gpt-4o"}]})

        with patch.object(ai_providers.requests, "get", side_effect=fake_get):
            result = ai_providers.fetch_models_for(
                resolved("openai_compatible", "https://api.openai.com/v1", model="")
            )
            legacy = summarizer.fetch_models("https://api.openai.com/v1", SENTINEL)
        self.assertTrue(result.ok, result)
        self.assertEqual(result.models, ["gpt-4o", "gpt-4o-mini"])
        self.assertTrue(legacy.ok, legacy)

    def test_test_connection_blank_model_fails_fast_without_http(self):
        def forbidden_post(url, **kwargs):  # pragma: no cover - must never run
            raise AssertionError("HTTP must not be called with a blank model")

        with patch.object(ai_providers.requests, "post", side_effect=forbidden_post):
            result = ai_providers.test_connection_for(
                resolved("openai_compatible", "https://api.openai.com/v1", model="")
            )
            legacy = summarizer.test_connection("https://api.openai.com/v1", SENTINEL, "")
        for outcome in (result, legacy):
            self.assertFalse(outcome.ok)
            self.assertIn("No model selected", outcome.message)
            self.assertNotIn(SENTINEL, outcome.message)

    def test_summarize_file_blank_model_fails_fast_without_http_or_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = write_transcript(root / "Output" / "Chan" / "Transcript" / "2024-01-02 - Sample.md")
            config, _ = config_manager.normalize_config({
                "output_dir": str(root / "Output"),
                "ai_active_model": "",
                "ai_overwrite_existing": True,
            })
            # Hermetic empty vault: live resolution must not read the real
            # user vault (and must ignore any plaintext config key, M1.2).
            vault_patch = patch.object(secret_vault, "VAULT_PATH", root / "secrets.dat")
            vault_patch.start()
            self.addCleanup(vault_patch.stop)

            def forbidden_post(url, **kwargs):  # pragma: no cover - must never run
                raise AssertionError("HTTP must not be called with a blank model")

            with patch.object(ai_providers.requests, "post", side_effect=forbidden_post):
                result = summarizer.summarize_file(source, config, preset_key="brief")
            self.assertEqual(result.status, "error")
            self.assertIn("No model selected", result.message)
            self.assertIsNone(result.summary_path)
            written = [p for p in (root / "Output").rglob("*.md") if p != source]
            self.assertEqual(written, [])


if __name__ == "__main__":
    unittest.main()
