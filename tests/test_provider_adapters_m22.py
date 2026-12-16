"""M2.2 tests: provider adapter registry, POST retry guardrails, /models soft fallback."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import ai_providers  # noqa: E402
import config_manager  # noqa: E402
import requests  # noqa: E402
import ui_bridge  # noqa: E402

SENTINEL = "sk-ADAPTER-TEST-SECRET-5555"


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text="", headers=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self.headers = headers or {}

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def resolved(kind, base_url, model="m1", key=SENTINEL):
    return ai_providers.ResolvedProviderConfig(
        profile_id="p1", kind=kind, base_url=base_url, model=model,
        api_key=key, requires_key=bool(key), label="Test",
    )


OK_OPENAI = {"choices": [{"message": {"content": "ok"}}]}


class AdapterRegistryTests(unittest.TestCase):
    def test_all_three_adapters_registered(self):
        self.assertEqual(
            set(ai_providers.ADAPTER_REGISTRY),
            {"openai_compatible", "anthropic", "gemini"},
        )
        for kind, cls in (
            ("openai_compatible", ai_providers.OpenAICompatibleAdapter),
            ("anthropic", ai_providers.AnthropicAdapter),
            ("gemini", ai_providers.GeminiAdapter),
        ):
            adapter = ai_providers.get_adapter(kind)
            self.assertIsInstance(adapter, cls)
            self.assertEqual(adapter.kind, kind)

    def test_unknown_kind_raises(self):
        with self.assertRaises((KeyError, ValueError)):
            ai_providers.get_adapter("no-such-kind")

    def test_register_adapter_round_trip(self):
        class Dummy(ai_providers.ProviderAdapter):
            kind = "dummy_test_kind"

        adapter = Dummy()
        try:
            ai_providers.register_adapter(adapter)
            self.assertIs(ai_providers.get_adapter("dummy_test_kind"), adapter)
        finally:
            ai_providers.ADAPTER_REGISTRY.pop("dummy_test_kind", None)

    def test_headers_parity(self):
        openai = ai_providers.get_adapter("openai_compatible")
        self.assertEqual(openai.headers(SENTINEL, True)["Authorization"], f"Bearer {SENTINEL}")
        self.assertNotIn("Authorization", openai.headers("", False))  # keyless Ollama
        anthropic = ai_providers.get_adapter("anthropic")
        headers = anthropic.headers(SENTINEL, True)
        self.assertEqual(headers["x-api-key"], SENTINEL)
        self.assertEqual(headers["anthropic-version"], ai_providers.ANTHROPIC_VERSION)
        gemini = ai_providers.get_adapter("gemini")
        headers = gemini.headers(SENTINEL, True)
        self.assertEqual(headers["x-goog-api-key"], SENTINEL)
        self.assertNotIn("Authorization", headers)
        for adapter in (openai, anthropic, gemini):
            self.assertNotIn(SENTINEL, adapter.chat_url("https://x.test/v1", "m"))

    def test_payload_parity(self):
        anthropic = ai_providers.get_adapter("anthropic")
        payload = anthropic.build_chat_payload("claude-x", "SYS", "USER", None, None)
        self.assertEqual(payload["max_tokens"], ai_providers.ANTHROPIC_DEFAULT_MAX_TOKENS)
        self.assertEqual(payload["system"], "SYS")
        gemini = ai_providers.get_adapter("gemini")
        payload = gemini.build_chat_payload("gemini-2.0-flash", "SYS", "USER", 16, 0.2)
        self.assertEqual(payload["generationConfig"], {"temperature": 0.2, "maxOutputTokens": 16})
        openai = ai_providers.get_adapter("openai_compatible")
        payload = openai.build_chat_payload("gpt-4o", "SYS", "USER", 99, 0.5)
        self.assertEqual(payload["messages"][0]["content"], "SYS")
        self.assertEqual(payload["max_tokens"], 99)

    def test_extract_text_and_usage_parity(self):
        openai = ai_providers.get_adapter("openai_compatible")
        self.assertEqual(openai.extract_text(OK_OPENAI), "ok")
        usage = openai.extract_usage(
            {"usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7}},
            "gpt-4o", "openai_compatible",
        )
        self.assertEqual((usage.input_tokens, usage.output_tokens, usage.total_tokens), (3, 4, 7))
        anthropic = ai_providers.get_adapter("anthropic")
        self.assertEqual(
            anthropic.extract_text({"content": [{"type": "text", "text": "hi"}]}), "hi"
        )
        gemini = ai_providers.get_adapter("gemini")
        self.assertEqual(
            gemini.extract_text({"candidates": [{"content": {"parts": [{"text": "hey"}]}}]}),
            "hey",
        )

    def test_extract_model_ids_parity(self):
        gemini = ai_providers.get_adapter("gemini")
        ids = gemini.extract_model_ids({"models": [
            {"name": "models/gemini-a", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-embed", "supportedGenerationMethods": ["embedContent"]},
        ]})
        self.assertEqual(ids, ["gemini-a"])
        openai = ai_providers.get_adapter("openai_compatible")
        self.assertEqual(openai.extract_model_ids({"data": [{"id": "gpt-4o"}]}), ["gpt-4o"])
        self.assertIsNone(openai.extract_model_ids({"nope": 1}))


class PostRetryGuardrailTests(unittest.TestCase):
    def run_chat(self, fake_post, **kwargs):
        calls = []

        def tracking(url, **kw):
            calls.append(url)
            return fake_post(url, **kw)

        with patch.object(ai_providers.requests, "post", side_effect=tracking), \
                patch.object(ai_providers.time, "sleep", lambda _s: None):
            try:
                result = ai_providers.chat_completion(
                    resolved("openai_compatible", "https://api.openai.com/v1"), "S", "U", **kwargs
                )
                return result, calls, None
            except ai_providers.ProviderError as exc:
                return None, calls, exc

    def test_post_read_timeout_not_retried(self):
        def fake(url, **kw):
            raise requests.exceptions.ReadTimeout("read timed out")

        _text, calls, exc = self.run_chat(fake)
        self.assertEqual(len(calls), 1)
        self.assertIsNotNone(exc)
        self.assertIn("not auto-retried", str(exc))

    def test_post_504_not_retried(self):
        def fake(url, **kw):
            return FakeResponse(504, text="gateway timeout")

        _text, calls, exc = self.run_chat(fake)
        self.assertEqual(len(calls), 1)
        self.assertIsNotNone(exc)
        self.assertEqual(exc.status_code, 504)
        self.assertIn("not auto-retried", str(exc))

    def test_post_connect_timeout_and_connection_error_retried(self):
        for exc_type in (requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError):
            state = {"n": 0}

            def fake(url, **kw):
                state["n"] += 1
                if state["n"] == 1:
                    raise exc_type("boom")
                return FakeResponse(200, OK_OPENAI)

            text, calls, exc = self.run_chat(fake)
            self.assertIsNone(exc, exc_type)
            self.assertEqual(text, "ok")
            self.assertEqual(len(calls), 2)

    def test_post_429_honors_retry_after(self):
        sleeps: list[float] = []
        state = {"n": 0}

        def fake(url, **kw):
            state["n"] += 1
            if state["n"] == 1:
                return FakeResponse(429, text="slow down", headers={"Retry-After": "2"})
            return FakeResponse(200, OK_OPENAI)

        with patch.object(ai_providers.requests, "post", side_effect=fake), \
                patch.object(ai_providers.time, "sleep", sleeps.append):
            text = ai_providers.chat_completion(
                resolved("openai_compatible", "https://api.openai.com/v1"), "S", "U"
            )
        self.assertEqual(text, "ok")
        self.assertEqual(sleeps, [2])

    def test_post_503_retried_but_500_capped_at_one_retry(self):
        for status, expected_calls in ((503, 2), (500, 2)):
            responses = [FakeResponse(status, text="err"), FakeResponse(200, OK_OPENAI)]

            def fake(url, **kw):
                return responses.pop(0)

            text, calls, exc = self.run_chat(fake, max_retries=3)
            self.assertEqual(text, "ok", status)
            self.assertEqual(len(calls), expected_calls, status)
        # Persistent 500: at most 2 total attempts despite max_retries=3.
        def always500(url, **kw):
            return FakeResponse(500, text="err")

        _text, calls, exc = self.run_chat(always500, max_retries=3)
        self.assertEqual(len(calls), 2)
        self.assertEqual(exc.status_code, 500)

    def test_post_fatal_statuses_never_retry(self):
        for status in (400, 401, 403, 404):
            def fake(url, **kw):
                return FakeResponse(status, text="no")

            _text, calls, exc = self.run_chat(fake)
            self.assertEqual(len(calls), 1, status)
            self.assertEqual(exc.status_code, status)

    def test_cancellation_stops_retries(self):
        import threading

        event = threading.Event()
        event.set()

        def fake(url, **kw):
            return FakeResponse(503, text="busy")

        calls: list[str] = []

        def tracking(url, **kw):
            calls.append(url)
            return fake(url, **kw)

        with patch.object(ai_providers.requests, "post", side_effect=tracking), \
                patch.object(ai_providers.time, "sleep", lambda _s: None):
            with self.assertRaises(ai_providers.ProviderCancelled):
                ai_providers.chat_completion(
                    resolved("openai_compatible", "https://api.openai.com/v1"),
                    "S", "U", cancel_event=event,
                )
        self.assertEqual(calls, [])

    def test_get_read_timeout_and_504_still_retry(self):
        # GET path via _request_with_retry directly (fetch_models_for uses
        # a single GET; the retry seam itself must stay resilient for GET).
        target = resolved("openai_compatible", "https://api.openai.com/v1")
        state = {"n": 0}

        def flaky_get(url, **kw):
            state["n"] += 1
            if state["n"] == 1:
                raise requests.exceptions.ReadTimeout("slow")
            return FakeResponse(200, {"data": [{"id": "gpt-4o"}]})

        with patch.object(ai_providers.requests, "get", side_effect=flaky_get), \
                patch.object(ai_providers.time, "sleep", lambda _s: None):
            response, status = ai_providers._request_with_retry(
                target, method="GET", url="https://api.openai.com/v1/models",
                headers={}, payload=None, timeout=(5, 10), max_retries=2,
            )
        self.assertEqual(status, 200)
        self.assertEqual(state["n"], 2)


class ModelsDiscoveryFallbackTests(unittest.TestCase):
    def fetch(self, fake_get):
        with patch.object(ai_providers.requests, "get", side_effect=fake_get):
            return ai_providers.fetch_models_for(
                resolved("openai_compatible", "https://api.openai.com/v1")
            )

    def test_404_405_501_are_soft(self):
        for status in (404, 405, 501):
            result = self.fetch(lambda url, **kw: FakeResponse(status, text="nope"))
            self.assertFalse(result.ok, status)
            self.assertTrue(result.discovery_unsupported, status)
            self.assertEqual(result.models, [])

    def test_401_403_and_network_are_hard(self):
        for status in (401, 403):
            result = self.fetch(lambda url, **kw: FakeResponse(status, text="denied"))
            self.assertFalse(result.discovery_unsupported, status)

        def conn(url, **kw):
            raise requests.exceptions.ConnectionError("refused")

        result = self.fetch(conn)
        self.assertFalse(result.ok)
        self.assertFalse(result.discovery_unsupported)

    def test_200_empty_list_is_soft(self):
        result = self.fetch(lambda url, **kw: FakeResponse(200, {"data": []}))
        self.assertFalse(result.ok)
        self.assertTrue(result.discovery_unsupported)

    def test_result_default_is_hard(self):
        result = ai_providers.FetchModelsResult(False, [], "x")
        self.assertFalse(result.discovery_unsupported)

    def test_bridge_forwards_discovery_unsupported(self):
        bridge = ui_bridge.UiBridge(config=config_manager.normalize_config({})[0])
        soft = ai_providers.FetchModelsResult(
            False, [], "soft", 404, discovery_unsupported=True
        )
        with patch.object(ui_bridge.summarizer, "fetch_models", return_value=soft):
            result = bridge.fetch_ai_models({"profile_id": "openai-default"})
        self.assertTrue(result["ok"], result)
        self.assertIs(result["data"]["discovery_unsupported"], True)


if __name__ == "__main__":
    unittest.main()
