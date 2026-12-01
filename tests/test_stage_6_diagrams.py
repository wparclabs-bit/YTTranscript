"""Stage 6 TDD tests: executive Mermaid theme, auto-repair and preset refresh."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import pdf_exporter  # noqa: E402
import prompt_manager  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"fake-png-payload"
BROKEN = """flowchart TD
  L --> Punya sertifikat sendiri M["A"]
  L -->|Belum punya N["B"]
  N --> O["C"]
  --> P["D"]
  $W-->$ X["E"]
  L
  0
  end
  Q["He said "yes""]
"""


class SanitizerTests(unittest.TestCase):
    def test_repairs_live_exportalk_patterns(self):
        clean = pdf_exporter.sanitize_mermaid_source(BROKEN)
        self.assertIn("L -->|Punya sertifikat sendiri| M['A']", clean)
        self.assertIn("L -->|Belum punya| N['B']", clean)
        self.assertIn("N --> O['C']", clean)
        self.assertIn("O --> P['D']", clean)
        self.assertIn("W --> X['E']", clean)
        self.assertIn("He said 'yes'", clean)
        self.assertNotIn("$", clean)
        self.assertNotIn("\n0\n", "\n" + clean + "\n")
        self.assertNotIn("\nL\n", "\n" + clean + "\n")
        self.assertIn("end", clean)


class ThemeAndRetryTests(unittest.TestCase):
    def test_theme_and_high_dpi_url(self):
        calls: dict[str, object] = {}

        def get(url, **kwargs):
            calls["get_url"] = url
            return 400, b"unsupported"

        def post(url, **kwargs):
            calls["post_data"] = kwargs["data"]
            return 200, PNG

        result = pdf_exporter.fetch_mermaid_png(
            "graph LR; A-->B", http_get=get, http_post=post
        )
        self.assertEqual(result, PNG)
        url = str(calls["get_url"])
        self.assertIn("type=png", url)
        self.assertIn("bgColor=FFFFFF", url)
        self.assertIn("scale=2", url)
        data = str(calls["post_data"])
        self.assertIn("%%{init:", data)
        self.assertIn("'theme': 'base'", data)
        self.assertIn("primaryColor", data)
        self.assertIn("fontSize", data)

        existing = "%%{init: {'theme': 'base'}}%%\nflowchart TD\n A-->B"
        pdf_exporter.fetch_mermaid_png(existing, http_get=get, http_post=post)
        self.assertEqual(str(calls["post_data"]).count("%%{init:"), 1)

    def test_one_shot_llm_retry_recovers_and_skips_offline(self):
        attempts = {"count": 0}
        repairs: list[tuple[str, str]] = []

        def get(url, **kwargs):
            attempts["count"] += 1
            if attempts["count"] == 1:
                return 400, b"bad"
            return 200, PNG

        def post(url, **kwargs):
            return 400, b"Parse error: Syntax error in text"

        def repair_fn(source, error):
            repairs.append((source, error))
            return "flowchart TD\n A-->B"

        result = pdf_exporter.fetch_mermaid_png(
            BROKEN, http_get=get, http_post=post, repair_fn=repair_fn
        )
        self.assertEqual(result, PNG)
        self.assertEqual(len(repairs), 1)
        self.assertIn("Parse error", repairs[0][1])
        self.assertIn("%%{init:", repairs[0][0])

        def offline(url, **kwargs):
            raise OSError("offline")

        repairs.clear()
        with patch.object(pdf_exporter, "record_warn") as warn:
            result = pdf_exporter.fetch_mermaid_png(
                BROKEN, http_get=offline, http_post=offline, repair_fn=repair_fn
            )
        self.assertIsNone(result)
        self.assertEqual(repairs, [])
        warn.assert_called_once()

    def test_retry_is_capped_when_repair_still_invalid(self):
        repairs: list[str] = []

        def bad_get(url, **kwargs):
            return 400, b"bad"

        def bad_post(url, **kwargs):
            return 400, b"Parse error: invalid token"

        def repair_fn(source, error):
            repairs.append(source)
            return "flowchart TD\n A -->|still bad| "

        with patch.object(pdf_exporter, "record_warn") as warn:
            result = pdf_exporter.fetch_mermaid_png(
                BROKEN, http_get=bad_get, http_post=bad_post, repair_fn=repair_fn
            )
        self.assertIsNone(result)
        self.assertEqual(len(repairs), 1)
        warn.assert_called_once()


class PresetRefreshTests(unittest.TestCase):
    def test_legacy_prompts_refresh_builtins_but_preserve_custom_and_edited(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "prompts.json"
        path.write_text(json.dumps({
            "version": 1,
            "presets": [
                {"id": "exhaustive", "name": "Exhaustive Analyst", "file_tag": "Exhaustive",
                 "system_prompt": "OLD EXHAUSTIVE PROMPT"},
                {"id": "brief", "name": "Executive Brief", "file_tag": "Brief",
                 "system_prompt": "CUSTOM BRIEF PROMPT", "customized": True},
                {"id": "my-custom", "name": "My Preset", "file_tag": "Mine",
                 "system_prompt": "USER CREATED"},
            ],
        }), encoding="utf-8")
        with patch.object(prompt_manager, "PROMPTS_PATH", path):
            presets = prompt_manager.load_presets()
        by_id = {item["id"]: item for item in presets}
        self.assertIn("6-10", by_id["exhaustive"]["system_prompt"])
        self.assertIn('A["..."] --> B{"..."}', by_id["exhaustive"]["system_prompt"])
        self.assertEqual(by_id["brief"]["system_prompt"], "CUSTOM BRIEF PROMPT")
        self.assertEqual(by_id["my-custom"]["system_prompt"], "USER CREATED")
        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["builtin_version"], prompt_manager.BUILTIN_PROMPTS_VERSION)


if __name__ == "__main__":
    unittest.main()
