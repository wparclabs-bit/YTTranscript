"""Backend tests for Fetch Models and OpenAI-compatible model discovery (all HTTP mocked)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import requests  # noqa: E402

import summarizer  # noqa: E402

SENTINEL = "sk-MODEL-DROPDOWN-TEST-SECRET-5678"


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload


class ModelsUrlTests(unittest.TestCase):
    def test_build_models_url_across_providers(self):
        cases = {
            "https://api.openai.com/v1": "https://api.openai.com/v1/models",
            "https://api.openai.com/v1/": "https://api.openai.com/v1/models",
            "https://openrouter.ai/api/v1": "https://openrouter.ai/api/v1/models",
            "https://generativelanguage.googleapis.com/v1beta/openai":
                "https://generativelanguage.googleapis.com/v1beta/openai/models",
            "http://localhost:11434/v1": "http://localhost:11434/v1/models",
            "http://localhost:1234/v1/": "http://localhost:1234/v1/models",
            "https://api.x.test/v1/chat/completions": "https://api.x.test/v1/models",
            "https://api.x.test/v1/models": "https://api.x.test/v1/models",
            "  https://api.x.test/v1  ": "https://api.x.test/v1/models",
        }
        for base, expected in cases.items():
            self.assertEqual(summarizer._build_models_url(base), expected)

    def test_empty_base_url_is_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            summarizer._build_models_url("   ")
        self.assertEqual(str(ctx.exception), "API Base URL is required.")


class FetchModelsTests(unittest.TestCase):
    def test_parses_normalizes_deduplicates_and_sorts(self):
        calls = []

        def fake_get(url, **kwargs):
            calls.append((url, kwargs))
            return FakeResponse(200, {"data": [
                {"id": "models/gemini-2.0-flash"},
                {"id": "  gpt-4o  "},
                {"id": "gpt-4o"},
                {"id": "LLaMA"},
                {"id": ""},
                {"id": "alpha"},
            ]})

        with patch.object(summarizer.requests, "get", side_effect=fake_get):
            result = summarizer.fetch_models("https://api.openai.com/v1/", SENTINEL)

        self.assertTrue(result.ok)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(
            result.models,
            ["alpha", "gemini-2.0-flash", "gpt-4o", "LLaMA"],
        )
        self.assertEqual(result.message, "Found 4 model(s).")
        self.assertEqual(calls[0][0], "https://api.openai.com/v1/models")
        self.assertEqual(calls[0][1]["headers"]["Accept"], "application/json")
        self.assertEqual(calls[0][1]["headers"]["Authorization"], f"Bearer {SENTINEL}")
        self.assertEqual(calls[0][1]["timeout"], (10, 25))

    def test_alternate_shapes_and_blank_api_key(self):
        for payload in (
            [{"id": "models/zulu"}, {"id": "beta"}],
            {"models": [{"id": "models/zulu"}, {"id": "beta"}]},
        ):
            with patch.object(summarizer.requests, "get", return_value=FakeResponse(200, payload)) as get:
                result = summarizer.fetch_models("http://localhost:11434/v1")
            self.assertTrue(result.ok)
            self.assertEqual(result.models, ["beta", "zulu"])
            self.assertNotIn("Authorization", get.call_args.kwargs["headers"])

    def test_errors_are_secret_safe(self):
        scenarios = [
            FakeResponse(401, text=f"bad key {SENTINEL}"),
            FakeResponse(404, text=f"not found {SENTINEL}"),
            FakeResponse(200, {"data": []}),
            FakeResponse(200, None),
        ]
        for response in scenarios:
            with patch.object(summarizer.requests, "get", return_value=response):
                result = summarizer.fetch_models("https://api.openai.com/v1", SENTINEL)
            self.assertFalse(result.ok)
            self.assertEqual(result.models, [])
            self.assertTrue(result.message)
            self.assertNotIn(SENTINEL, result.message)

        failure = requests.exceptions.ConnectionError(f"cannot reach {SENTINEL}")
        with patch.object(summarizer.requests, "get", side_effect=failure):
            result = summarizer.fetch_models("http://localhost:1234/v1", SENTINEL)
        self.assertFalse(result.ok)
        self.assertNotIn(SENTINEL, result.message)

        with patch.object(summarizer.requests, "get") as get:
            result = summarizer.fetch_models("", SENTINEL)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "API Base URL is required.")
        self.assertNotIn(SENTINEL, result.message)
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
