"""M1.3 tests: shared provider/model catalogs (ADR 0014 §4)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
ROOT = Path(__file__).resolve().parents[1]
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config_manager  # noqa: E402
import shared_catalog  # noqa: E402

EXPECTED_TEMPLATE_IDS = [
    "openai-default", "nvidia-default", "anthropic-default", "gemini-default",
    "openrouter-default", "ollama-local", "custom-openai-compatible",
]


class ProvidersSchemaTests(unittest.TestCase):
    def test_schema_version_and_kinds(self):
        catalog = shared_catalog.load_providers_catalog()
        self.assertEqual(catalog["schema_version"], 1)
        self.assertEqual(catalog["provider_kinds"], ["openai_compatible", "anthropic", "gemini"])
        self.assertEqual(list(shared_catalog.get_provider_kinds()), catalog["provider_kinds"])

    def test_templates_shape_unique_and_valid_kinds(self):
        templates = shared_catalog.get_provider_templates()
        self.assertEqual([t["id"] for t in templates], EXPECTED_TEMPLATE_IDS)
        kinds = set(shared_catalog.get_provider_kinds())
        for template in templates:
            self.assertEqual(
                set(template.keys()),
                {"id", "label", "kind", "base_url", "default_model", "requires_key"},
                template,
            )
            self.assertIn(template["kind"], kinds)
            self.assertIsInstance(template["requires_key"], bool)
            self.assertTrue(template["label"])
            self.assertTrue(template["base_url"].startswith("http"))
        ollama = next(t for t in templates if t["id"] == "ollama-local")
        self.assertFalse(ollama["requires_key"])

    def test_config_manager_parity(self):
        catalog = shared_catalog.load_providers_catalog()
        self.assertEqual(list(config_manager.PROVIDER_KINDS), catalog["provider_kinds"])
        self.assertEqual(
            [dict(t) for t in config_manager.PROVIDER_TEMPLATES],
            [dict(t) for t in catalog["templates"]],
        )
        # Deep-copy isolation: mutating a returned template must not poison cache.
        mutated = shared_catalog.get_provider_templates()
        mutated[0]["label"] = "MUTATED"
        self.assertEqual(shared_catalog.get_provider_templates()[0]["label"], "OpenAI")
        self.assertEqual(config_manager.PROVIDER_TEMPLATES[0]["label"], "OpenAI")


class ModelsSchemaTests(unittest.TestCase):
    def test_schema_defaults_and_entries(self):
        catalog = shared_catalog.load_models_catalog()
        self.assertEqual(catalog["schema_version"], 1)
        defaults = catalog["defaults"]
        for key in ("context_window_tokens", "max_output_tokens", "recommended_chunk_chars"):
            self.assertGreater(defaults[key], 0, key)
        self.assertIsInstance(defaults["supports_streaming"], bool)
        ids = [entry["id"] for entry in catalog["models"]]
        self.assertEqual(len(ids), len(set(ids)), "model ids must be unique")
        kinds = set(shared_catalog.get_provider_kinds())
        for entry in catalog["models"]:
            self.assertEqual(entry["id"], entry["id"].lower())
            self.assertIn(entry["provider_kind"], kinds)
            self.assertGreater(entry["context_window_tokens"], 0, entry)
            self.assertGreater(entry["max_output_tokens"], 0, entry)
            self.assertGreater(entry["recommended_chunk_chars"], 0, entry)
            self.assertIsInstance(entry["supports_streaming"], bool)
        # Curated coverage anchors.
        for anchor in ("gpt-4o", "gpt-4.1", "gpt-5", "claude-sonnet-4",
                       "claude-3-5-sonnet", "gemini-2.5-flash", "gemini-2.0-flash"):
            self.assertIn(anchor, ids)

    def test_no_secrets_in_catalog_files(self):
        for name in ("providers.json", "models.json"):
            raw = (ROOT / "shared" / name).read_text(encoding="utf-8")
            json.loads(raw)  # valid JSON
            self.assertNotIn("api_key", raw)
            self.assertNotIn("sk-", raw)


class ResolveCapabilitiesTests(unittest.TestCase):
    def assert_cap(self, model_id, provider_kind, matched_id):
        caps = shared_catalog.resolve_model_capabilities(model_id, provider_kind)
        if matched_id is None:
            self.assertFalse(caps.matched, caps)
            self.assertIsNone(caps.matched_id)
            defaults = shared_catalog.load_models_catalog()["defaults"]
            self.assertEqual(caps.context_window_tokens, defaults["context_window_tokens"])
        else:
            self.assertTrue(caps.matched, caps)
            self.assertEqual(caps.matched_id, matched_id)
        return caps

    def test_exact_match(self):
        self.assert_cap("gpt-4o", None, "gpt-4o")
        self.assert_cap("gpt-4o", "openai_compatible", "gpt-4o")

    def test_provider_prefix_stripping(self):
        self.assert_cap("openai/gpt-4o", None, "gpt-4o")
        self.assert_cap("models/gemini-2.5-flash", None, "gemini-2.5-flash")
        self.assert_cap("somevendor/qwen2.5-32b", "openai_compatible", "qwen")

    def test_longest_prefix_match(self):
        self.assert_cap("gpt-4o-mini-2024-07-18", None, "gpt-4o-mini")
        self.assert_cap("claude-sonnet-4-20250514", "anthropic", "claude-sonnet-4")
        self.assert_cap("llama3.1:8b", "openai_compatible", "llama")

    def test_case_insensitive(self):
        self.assert_cap("GPT-4O", None, "gpt-4o")
        self.assert_cap("Gemini-2.5-Flash", "gemini", "gemini-2.5-flash")

    def test_kind_filter_excludes_other_provider_entries(self):
        self.assert_cap("gpt-4o", "anthropic", None)

    def test_unknown_model_falls_back_to_defaults(self):
        caps = self.assert_cap("my-custom-model-9000", None, None)
        self.assertTrue(caps.supports_streaming)


class PackagingTests(unittest.TestCase):
    def test_spec_bundles_shared_catalog(self):
        spec = (ROOT / "YTTranscript.spec").read_text(encoding="utf-8")
        self.assertIn('"shared"', spec)
        self.assertIn("shared", spec)

    def test_loader_resolution_prefers_meipass(self):
        with tempfile.TemporaryDirectory() as tmp:
            shared = Path(tmp) / "shared"
            shared.mkdir()
            (shared / "providers.json").write_text(
                json.dumps({"schema_version": 1, "provider_kinds": ["x"], "templates": []}),
                encoding="utf-8",
            )
            (shared / "models.json").write_text(
                json.dumps({"schema_version": 1, "defaults": {}, "models": []}),
                encoding="utf-8",
            )
            with patch.object(shared_catalog.sys, "_MEIPASS", tmp, create=True):
                self.assertEqual(shared_catalog.shared_dir(), shared)


if __name__ == "__main__":
    unittest.main()
