"""M2 tests: flowchart preset, payload codec and summarizer pipeline (mocked).

Every provider call is mocked; this module performs zero network I/O.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config_manager  # noqa: E402
import flowchart_spec  # noqa: E402
import prompt_manager  # noqa: E402
import summarizer  # noqa: E402

SENTINEL = "sk-FLOWCHART-M2-TEST-SECRET-123456"

ENGLISH_DIAGRAM = {
    "schema": 1,
    "title": "Summary Workflow",
    "subtitle": "From transcript to archive",
    "direction": "TD",
    "nodes": [
        {"id": "n1", "label": "Open the transcript", "kind": "start_end"},
        {
            "id": "n2",
            "label": "Choose a preset",
            "kind": "decision",
            "focal": True,
        },
        {"id": "n3", "label": "Generate the summary", "kind": "step"},
        {"id": "n4", "label": "Archive the result", "kind": "store"},
    ],
    "edges": [
        {"from": "n1", "to": "n2"},
        {"from": "n2", "to": "n3", "label": "YES", "style": "solid"},
        {"from": "n3", "to": "n4", "label": "DONE"},
    ],
}

# Long structural ids and enum values keep the raw string majority-English,
# while every visible string is Chinese. This is the CJK dilution regression.
CHINESE_DIAGRAM = {
    "schema": 1,
    "title": "中文流程总结和数据整理步骤说明",
    "direction": "TD",
    "nodes": [
        {
            "id": "start_node_alpha",
            "label": "打开视频字幕",
            "kind": "start_end",
        },
        {
            "id": "choose_preset_beta",
            "label": "选择分析预设",
            "kind": "decision",
            "focal": True,
        },
        {
            "id": "generate_summary_gamma",
            "label": "整理关键决策",
            "kind": "step",
        },
        {
            "id": "archive_result_delta",
            "label": "归档最终摘要",
            "kind": "store",
        },
    ],
    "edges": [
        {"from": "start_node_alpha", "to": "choose_preset_beta", "style": "solid"},
        {
            "from": "choose_preset_beta",
            "to": "generate_summary_gamma",
            "style": "solid",
        },
        {
            "from": "generate_summary_gamma",
            "to": "archive_result_delta",
            "style": "solid",
        },
    ],
}

ENGLISH_JSON = json.dumps([ENGLISH_DIAGRAM], ensure_ascii=False)
CHINESE_JSON = json.dumps([CHINESE_DIAGRAM], ensure_ascii=False)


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


class FlowchartTestBase(unittest.TestCase):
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
        config.update(
            {
                "output_dir": str(root),
                "ai_api_key": SENTINEL,
                "ai_chunk_char_limit": 8000,
                "ai_overwrite_existing": True,
            }
        )
        config.update(overrides)
        return config

    def run_flowchart_chat(self, responses: list[str], language: str = "en-US"):
        calls: list[dict] = []
        logs: list[str] = []

        def fake(*args, **kwargs):
            calls.append({"system": args[3], "user": args[4]})
            return responses[min(len(calls) - 1, len(responses) - 1)]

        with patch.object(summarizer, "_chat_completion", side_effect=fake):
            encoded = summarizer._chat_flowchart_with_retry(
                "https://example.invalid",
                "key",
                "model",
                "SYSTEM PROMPT",
                "source transcript text",
                language=language,
                log_cb=logs.append,
            )
        return encoded, calls, logs


# ---------------------------------------------------------------------------
# 1 — preset registration and backward compatibility
# ---------------------------------------------------------------------------


class FlowchartPresetTests(FlowchartTestBase):
    def test_preset_is_registered_and_selectable(self):
        preset = prompt_manager.get_preset("flowchart")
        self.assertIsNotNone(preset)
        self.assertEqual(preset["name"], "Editorial Flowchart")
        self.assertEqual(preset["file_tag"], "Flowchart")
        self.assertIn("flowchart", config_manager.AI_PRESET_IDS)
        self.assertEqual(
            [item["id"] for item in prompt_manager.default_presets()],
            list(config_manager.AI_PRESET_IDS),
        )

        config, warnings = config_manager.normalize_config(
            {**dict(config_manager.DEFAULT_CONFIG), "ai_selected_preset": "flowchart"}
        )
        self.assertEqual(config["ai_selected_preset"], "flowchart")
        self.assertEqual(warnings, [])

    def test_helper_accepts_id_or_preset_dict(self):
        self.assertTrue(prompt_manager.is_flowchart_preset("flowchart"))
        self.assertTrue(prompt_manager.is_flowchart_preset({"id": "FLOWCHART"}))
        self.assertFalse(prompt_manager.is_flowchart_preset("brief"))
        self.assertFalse(prompt_manager.is_flowchart_preset(None))

    def test_prompt_teaches_schema_v1_and_forbids_diagram_languages(self):
        text = prompt_manager.get_preset("flowchart")["system_prompt"]
        lowered = text.lower()
        for token in (
            "schema",
            "start_end",
            "decision",
            "store",
            "external",
            "solid",
            "dashed",
            "focal",
            "td",
            "lr",
            "4-9 objects",
            "at most 9 nodes each",
            "only one raw flowchart json v1",
        ):
            self.assertIn(token, lowered)
        self.assertIn("no mermaid", lowered)
        self.assertIn("no ascii art", lowered)
        self.assertIn("no markdown fences", lowered)
        self.assertIn("output language", lowered)
        self.assertIn("indonesian", lowered)
        self.assertIn("never mix languages", lowered)
        self.assertIn("prefer \"td\"", lowered)
        self.assertIn("compact 3-5 stage horizontal", lowered)

    def test_legacy_prompts_keep_custom_text_and_gain_flowchart(self):
        self.prompts_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "builtin_version": 1,
                    "presets": [
                        {
                            "id": "exhaustive",
                            "name": "Exhaustive Analyst",
                            "file_tag": "Exhaustive",
                            "system_prompt": "OLD EXHAUSTIVE PROMPT",
                        },
                        {
                            "id": "brief",
                            "name": "My Brief",
                            "file_tag": "Brief",
                            "system_prompt": "CUSTOM BRIEF PROMPT",
                            "customized": True,
                        },
                        {
                            "id": "my-custom",
                            "name": "My Preset",
                            "file_tag": "Mine",
                            "system_prompt": "USER CREATED",
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        presets = prompt_manager.load_presets()
        by_id = {item["id"]: item for item in presets}
        self.assertEqual(
            [item["id"] for item in presets[: len(config_manager.AI_PRESET_IDS)]],
            list(config_manager.AI_PRESET_IDS),
        )
        self.assertEqual(by_id["flowchart"]["name"], "Editorial Flowchart")
        self.assertIn("Flowchart JSON v1", by_id["flowchart"]["system_prompt"])
        self.assertEqual(by_id["brief"]["system_prompt"], "CUSTOM BRIEF PROMPT")
        self.assertEqual(by_id["brief"]["name"], "My Brief")
        self.assertEqual(by_id["my-custom"]["system_prompt"], "USER CREATED")
        # The unmodified built-in refreshes to the current default text.
        self.assertIn(
            "Mermaid Diagrams",
            by_id["exhaustive"]["system_prompt"],
        )
        saved = json.loads(self.prompts_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["builtin_version"], prompt_manager.BUILTIN_PROMPTS_VERSION)

    def test_existing_preset_text_is_unchanged_by_the_new_preset(self):
        defaults = {item["id"]: item for item in prompt_manager.DEFAULT_PRESETS}
        for preset_id in ("exhaustive", "brief", "study", "sop", "custom"):
            with self.subTest(preset_id=preset_id):
                self.assertNotIn("Flowchart JSON", defaults[preset_id]["system_prompt"])
                self.assertEqual(
                    prompt_manager.get_preset(preset_id)["system_prompt"],
                    defaults[preset_id]["system_prompt"],
                )


# ---------------------------------------------------------------------------
# 2 — payload codec and happy paths
# ---------------------------------------------------------------------------


class FlowchartCodecTests(unittest.TestCase):
    def test_round_trip_is_canonical(self):
        validated, _warnings = flowchart_spec.parse_flowcharts([ENGLISH_DIAGRAM])
        encoded = flowchart_spec.encode_flowchart_payload(validated)
        self.assertTrue(encoded.startswith("```yt-flowchart-json"))
        self.assertTrue(flowchart_spec.is_flowchart_payload(encoded))
        decoded = flowchart_spec.decode_flowchart_payload(encoded)
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded[0]["title"], "Summary Workflow")
        self.assertEqual(decoded[0]["nodes"][1]["focal"], True)
        self.assertEqual(decoded[0]["edges"][1]["label"], "YES")
        # Re-encoding canonical output is byte-stable.
        self.assertEqual(
            encoded,
            flowchart_spec.encode_flowchart_payload(decoded),
        )

    def test_plain_text_and_broken_tagged_json_are_not_payloads(self):
        self.assertFalse(flowchart_spec.is_flowchart_payload("## Summary\nplain markdown"))
        self.assertIsNone(flowchart_spec.decode_flowchart_payload("plain markdown"))
        broken = "```yt-flowchart-json\n{not json}\n```"
        self.assertTrue(flowchart_spec.is_flowchart_payload(broken))
        self.assertIsNone(flowchart_spec.decode_flowchart_payload(broken))

    def test_legacy_and_hybrid_markdown_both_round_trip(self):
        validated, _warnings = flowchart_spec.parse_flowcharts([ENGLISH_DIAGRAM])
        self.assertEqual(
            flowchart_spec.decode_flowchart_payload(
                flowchart_spec.encode_flowchart_payload(validated)
            ),
            validated,
        )

        hybrid = flowchart_spec.flowchart_markdown(validated, ["TD"])
        self.assertTrue(flowchart_spec.is_flowchart_payload(hybrid))
        self.assertEqual(flowchart_spec.decode_flowchart_payload(hybrid), validated)
        self.assertIn("<!-- yt-flowchart-preview:start -->", hybrid)
        self.assertIn("<!-- yt-flowchart-preview:end -->", hybrid)
        self.assertIn("```mermaid", hybrid)
        self.assertIn("flowchart TD", hybrid)
        self.assertIn("## Summary Workflow", hybrid)
        self.assertIn("*From transcript to archive*", hybrid)
        self.assertIn("<details>", hybrid)
        self.assertIn("<summary>Flowchart Source (YT-Transcript)</summary>", hybrid)
        self.assertIn(flowchart_spec.FLOWCHART_FENCE_TAG, hybrid)


class FlowchartHappyPathTests(FlowchartTestBase):
    def _assert_success(self, encoded: str):
        self.assertTrue(flowchart_spec.is_flowchart_payload(encoded))
        diagrams = flowchart_spec.decode_flowchart_payload(encoded)
        self.assertIsNotNone(diagrams)
        self.assertGreaterEqual(len(diagrams), 1)
        self.assertGreaterEqual(len(diagrams[0]["nodes"]), 2)
        self.assertEqual(diagrams[0]["title"], "Summary Workflow")
        return diagrams

    def test_array_object_and_wrapper_shapes(self):
        shapes = [
            ENGLISH_JSON,
            json.dumps(ENGLISH_DIAGRAM, ensure_ascii=False),
            json.dumps({"diagrams": [ENGLISH_DIAGRAM]}, ensure_ascii=False),
        ]
        for shape in shapes:
            with self.subTest(shape=shape[:30]):
                encoded, calls, logs = self.run_flowchart_chat([shape])
                self._assert_success(encoded)
                self.assertEqual(len(calls), 1)
                self.assertEqual(logs, [])

    def test_prose_and_fenced_responses_are_recovered(self):
        shapes = [
            "Here is the diagram you asked for:\n\n" + ENGLISH_JSON + "\n\nHope it helps.",
            "```json\n" + ENGLISH_JSON + "\n```",
            "```\n" + ENGLISH_JSON + "\n```",
        ]
        for shape in shapes:
            with self.subTest(shape=shape[:30]):
                encoded, calls, _logs = self.run_flowchart_chat([shape])
                self._assert_success(encoded)
                self.assertEqual(len(calls), 1)

    def test_summarize_file_writes_one_tagged_payload(self):
        root = self.tmp / "Output"
        source = write_transcript(
            root / "Chan" / "Transcript" / "2024-01-02 - Sample.md"
        )
        calls: list[dict] = []
        progress: list[str] = []

        def fake(*args, **kwargs):
            calls.append({"system": args[3], "user": args[4]})
            return ENGLISH_JSON

        with patch.object(summarizer, "_chat_completion", side_effect=fake):
            result = summarizer.summarize_file(
                source,
                self.config(root),
                preset_key="flowchart",
                progress_cb=progress.append,
            )

        self.assertEqual(result.status, "success", result.message)
        self.assertEqual(result.preset_key, "flowchart")
        self.assertEqual(result.preset_tag, "Flowchart")
        self.assertEqual(len(calls), 1)
        self.assertIn("Flowchart JSON v1", calls[0]["system"])
        text = result.summary_path.read_text(encoding="utf-8")
        self.assertTrue(flowchart_spec.is_flowchart_payload(text))
        self.assertEqual(text.count("```yt-flowchart-json"), 1)
        diagrams = flowchart_spec.decode_flowchart_payload(text)
        self.assertEqual(diagrams[0]["title"], "Summary Workflow")
        # Progress callbacks carry status only, never raw JSON fragments.
        self.assertTrue(any("flowchart" in line.lower() for line in progress))
        for line in progress:
            self.assertNotIn("{", line)
            self.assertNotIn("```", line)

    def test_summarize_file_writes_single_file_mermaid_hybrid(self):
        root = self.tmp / "Output"
        source = write_transcript(
            root / "Chan" / "Transcript" / "2024-01-02 - Sample.md"
        )

        with patch.object(summarizer, "_chat_completion", return_value=ENGLISH_JSON):
            result = summarizer.summarize_file(
                source, self.config(root), preset_key="flowchart"
            )

        self.assertEqual(result.status, "success", result.message)
        markdown_path = result.summary_path
        text = markdown_path.read_text(encoding="utf-8")

        # Single file: no auto-saved SVG sidecars.
        self.assertEqual(list(markdown_path.parent.glob("*.svg")), [])

        # Obsidian preview + collapsed JSON source.
        self.assertIn("<!-- yt-flowchart-preview:start -->", text)
        self.assertIn("<!-- yt-flowchart-preview:end -->", text)
        self.assertIn("## Summary Workflow", text)
        self.assertIn("```mermaid", text)
        self.assertIn("flowchart TD", text)
        self.assertNotIn("<br/>", text)  # no sublabel in this fixture
        self.assertIn("<details>", text)
        self.assertIn("<summary>Flowchart Source (YT-Transcript)</summary>", text)
        self.assertIn("</details>", text)
        self.assertEqual(text.count("```yt-flowchart-json"), 1)
        self.assertIsNotNone(flowchart_spec.decode_flowchart_payload(text))
        # The preview appears before the collapsed source.
        self.assertLess(
            text.index("yt-flowchart-preview:start"),
            text.index("<details>"),
        )


# ---------------------------------------------------------------------------
# 3 — CJK dilution regression
# ---------------------------------------------------------------------------


class FlowchartCjkDriftTests(FlowchartTestBase):
    def test_raw_keys_do_not_dilute_chinese_visible_text(self):
        parsed, _warnings = flowchart_spec.parse_flowcharts(CHINESE_JSON)
        visible = flowchart_spec.extract_visible_text(parsed)
        self.assertFalse(
            summarizer._looks_cjk(CHINESE_JSON),
            "premise: raw JSON must look mostly English because of its keys",
        )
        self.assertTrue(
            summarizer._looks_cjk(visible),
            "visible strings are Chinese and must trigger the guard",
        )

    def test_non_cjk_target_triggers_one_retry_and_returns_clean_output(self):
        encoded, calls, logs = self.run_flowchart_chat(
            [CHINESE_JSON, ENGLISH_JSON], "en-US"
        )
        self.assertEqual(len(calls), 2)
        self.assertIn("[OUTPUT LANGUAGE: English.", calls[0]["user"])
        self.assertIn("[OUTPUT LANGUAGE: English.", calls[1]["user"])
        self.assertIn("Chinese characters", calls[1]["user"])
        self.assertIn("ONLY one raw Flowchart JSON v1", calls[1]["user"])
        self.assertTrue(any("[WARN]" in line for line in logs))
        diagrams = flowchart_spec.decode_flowchart_payload(encoded)
        self.assertEqual(diagrams[0]["title"], "Summary Workflow")
        self.assertNotIn("中文", flowchart_spec.extract_visible_text(diagrams))

    def test_indonesian_target_also_guards_against_cjk(self):
        indonesian = json.dumps(
            [
                {
                    **ENGLISH_DIAGRAM,
                    "title": "Alur Ringkasan",
                    "nodes": [
                        {"id": "n1", "label": "Buka transkrip", "kind": "start_end"},
                        {"id": "n2", "label": "Pilih preset", "kind": "decision"},
                        {"id": "n3", "label": "Buat ringkasan", "kind": "step"},
                    ],
                }
            ],
            ensure_ascii=False,
        )
        encoded, calls, _logs = self.run_flowchart_chat(
            [CHINESE_JSON, indonesian], "id-ID"
        )
        self.assertEqual(len(calls), 2)
        self.assertIn("[OUTPUT LANGUAGE: Indonesian.", calls[1]["user"])
        diagrams = flowchart_spec.decode_flowchart_payload(encoded)
        self.assertEqual(diagrams[0]["title"], "Alur Ringkasan")


# ---------------------------------------------------------------------------
# 4/5 — malformed retry and double failure
# ---------------------------------------------------------------------------


class FlowchartRetryFailureTests(FlowchartTestBase):
    def test_mermaid_then_valid_json_succeeds_on_retry(self):
        mermaid = "flowchart TD\n  A[Start] --> B{Choose?}\n  B -->|YES| C[Go]"
        encoded, calls, logs = self.run_flowchart_chat([mermaid, ENGLISH_JSON])
        self.assertEqual(len(calls), 2)
        self.assertIn("ONLY one raw Flowchart JSON v1", calls[1]["user"])
        self.assertIn("no Mermaid", calls[1]["user"])
        self.assertTrue(any("invalid" in line.lower() for line in logs))
        self.assertEqual(
            flowchart_spec.decode_flowchart_payload(encoded)[0]["title"],
            "Summary Workflow",
        )

    def test_prose_then_valid_json_succeeds_on_retry(self):
        prose = "The video explains a four-step workflow with one decision."
        encoded, calls, _logs = self.run_flowchart_chat([prose, ENGLISH_JSON])
        self.assertEqual(len(calls), 2)
        self.assertIsNotNone(flowchart_spec.decode_flowchart_payload(encoded))

    def test_double_failure_raises_without_tagged_payload(self):
        with self.assertRaises(summarizer.ProviderError) as caught:
            self.run_flowchart_chat(
                ["flowchart TD\n A-->B", "I am sorry, I cannot draw that."]
            )
        message = str(caught.exception)
        self.assertIn("Flowchart JSON v1", message)
        self.assertNotIn(flowchart_spec.FLOWCHART_FENCE_TAG, message)

    def test_double_failure_summarize_file_returns_error_and_writes_nothing(self):
        root = self.tmp / "Output"
        source = write_transcript(
            root / "Chan" / "Transcript" / "2024-01-02 - Sample.md"
        )

        with patch.object(
            summarizer,
            "_chat_completion",
            side_effect=["flowchart TD\n A-->B", "not json at all"],
        ):
            result = summarizer.summarize_file(
                source, self.config(root), preset_key="flowchart"
            )

        self.assertEqual(result.status, "error")
        self.assertIsNone(result.summary_path)
        self.assertNotIn(flowchart_spec.FLOWCHART_FENCE_TAG, result.message)
        summaries = [
            path
            for path in root.rglob("*.md")
            if path.name != source.name
        ]
        self.assertEqual(summaries, [])


# ---------------------------------------------------------------------------
# 6 — long-transcript map/reduce
# ---------------------------------------------------------------------------


class FlowchartMapReduceTests(FlowchartTestBase):
    def test_map_stays_plain_text_and_only_final_reduce_emits_json(self):
        root = self.tmp / "Output"
        long_body = "\n\n".join(
            f"[00:{index:02d}] " + ("palabra " * 700) for index in range(6)
        )
        source = write_transcript(
            root / "Chan" / "Transcript" / "2024-01-02 - Sample.md",
            body=long_body,
        )
        map_systems: list[str] = []
        reduce_systems: list[str] = []
        final_systems: list[str] = []

        def fake(*args, **kwargs):
            system = args[3]
            user = args[4]
            if "ONE SEGMENT of a longer transcript" in system:
                map_systems.append(system)
                return "- decision: choose preset\n- step: archive result"
            if "merging segment notes" in system:
                reduce_systems.append(system)
                return "- merged notes"
            final_systems.append(system)
            self.assertIn("Design the final editorial flowchart", user)
            return ENGLISH_JSON

        with patch.object(summarizer, "_chat_completion", side_effect=fake):
            result = summarizer.summarize_file(
                source, self.config(root), preset_key="flowchart"
            )

        self.assertEqual(result.status, "success", result.message)
        self.assertGreaterEqual(result.chunks_used, 2)
        self.assertEqual(len(map_systems), result.chunks_used)
        self.assertEqual(reduce_systems, [])
        self.assertEqual(len(final_systems), 1)
        for system in map_systems:
            self.assertIn("plain-text bullets", system)
            self.assertNotIn("Flowchart JSON v1", system)
            self.assertNotIn("schema", system.lower())
        self.assertIn("Flowchart JSON v1", final_systems[0])
        text = result.summary_path.read_text(encoding="utf-8")
        self.assertEqual(text.count("```yt-flowchart-json"), 1)
        self.assertEqual(
            flowchart_spec.decode_flowchart_payload(text)[0]["title"],
            "Summary Workflow",
        )


# ---------------------------------------------------------------------------
# 7 — non-flowchart presets are untouched
# ---------------------------------------------------------------------------


class NonFlowchartRegressionTests(FlowchartTestBase):
    def test_brief_preset_keeps_plain_markdown_output(self):
        root = self.tmp / "Output"
        source = write_transcript(
            root / "Chan" / "Transcript" / "2024-01-02 - Sample.md"
        )
        calls: list[dict] = []

        def fake(*args, **kwargs):
            calls.append({"system": args[3], "user": args[4]})
            return "## Core Thesis\nThis is plain markdown output."

        with patch.object(summarizer, "_chat_completion", side_effect=fake):
            result = summarizer.summarize_file(
                source, self.config(root), preset_key="brief"
            )

        self.assertEqual(result.status, "success", result.message)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result.preset_tag, "Brief")
        self.assertNotIn("Flowchart JSON", calls[0]["system"])
        text = result.summary_path.read_text(encoding="utf-8")
        self.assertIn("plain markdown output", text)
        self.assertFalse(flowchart_spec.is_flowchart_payload(text))
        self.assertIsNone(flowchart_spec.decode_flowchart_payload(text))
        self.assertEqual(list(result.summary_path.parent.glob("*.svg")), [])


if __name__ == "__main__":
    unittest.main()
