"""v1.2 Stage 1 TDD: library indexer, PyWebView bridge and portable launcher."""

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
import library_index  # noqa: E402
import pdf_exporter  # noqa: E402
import prompt_manager  # noqa: E402
import secret_vault  # noqa: E402
import summarizer  # noqa: E402
import ui_bridge  # noqa: E402

# Safe bootstrap/save payloads add the write-only Notion token fields (Stage 2)
# and the M1.2 vault health fields (non-secret status + sanitized warning).
CONFIG_KEYS = set(config_manager.DEFAULT_CONFIG) | {
    "notion_token_status",
    "notion_token_hint",
    "vault_status",
    "vault_warning",
}
JPG_BYTES = b"\xff\xd8\xff\xe0" + b"fake-jpeg" * 4
PDF_BYTES = b"%PDF-1.4\n%fake\n"


class ImmediateThread:
    """Deterministic thread double: runs the target synchronously on start()."""

    def __init__(self, target, daemon=True):
        self._target = target

    def start(self):
        self._target()


def write_transcript(path: Path, *, title: str, channel: str, date: str, video_id: str, url: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        f"title: {title}\n"
        f"channel: {channel}\n"
        f"published: {date}\n"
        f"url: {url}\n"
        f"video_id: {video_id}\n"
        "---\n"
        f"# {title}\n\nBody text.\n",
        encoding="utf-8",
    )


class LibraryIndexTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        # Canonical long form: the CI temp root can be an 8.3 short path.
        self.root = Path(temporary.name).resolve()
        channel_a = self.root / "ChannelA"
        for name in ("Transcript", "Summary", "assets"):
            (channel_a / name).mkdir(parents=True)
        self.transcript = channel_a / "Transcript" / "2026-01-10 - Alpha Video.md"
        write_transcript(
            self.transcript, title="Alpha Video", channel="ChannelA",
            date="2026-01-10", video_id="abcdefghijk", url="https://youtu.be/abcdefghijk",
        )
        self.summary_md = channel_a / "Summary" / "2026-01-10 - Alpha Video [Exhaustive].md"
        self.summary_md.write_text(
            "# Summary: Alpha Video\n\n- **Title:** Alpha Video\n- **Preset:** Exhaustive Analyst [Exhaustive]\n",
            encoding="utf-8",
        )
        self.summary_pdf = self.summary_md.with_suffix(".pdf")
        self.summary_pdf.write_bytes(PDF_BYTES)
        self.thumbnail = channel_a / "assets" / "abcdefghijk.jpg"
        self.thumbnail.write_bytes(JPG_BYTES)

        legacy_dir = self.root / "ChannelB"
        legacy_dir.mkdir()
        self.legacy = legacy_dir / "2026-01-05 - Legacy Video.md"
        write_transcript(
            self.legacy, title="Legacy Video", channel="ChannelB",
            date="2026-01-05", video_id="lmnopqrstuv", url="https://youtu.be/lmnopqrstuv",
        )

        # Deterministic newest-first ordering: Alpha (PDF mtime) > Legacy > Alpha md.
        os_times = {
            self.transcript: 1_000,
            self.summary_md: 2_000,
            self.summary_pdf: 2_500,
            self.thumbnail: 2_600,
            self.legacy: 1_500,
        }
        for path, stamp in os_times.items():
            import os
            os.utime(path, (stamp, stamp))

        self.config = {"output_dir": str(self.root)}

    def test_library_index_groups_v11_and_legacy_v10_artifacts(self):
        result = library_index.scan_library(self.config)
        self.assertTrue(result["ok"] if "ok" in result else True)
        items = result["items"]
        self.assertEqual(len(items), 2)
        self.assertEqual([item["channel"] for item in items], ["ChannelA", "ChannelB"])

        alpha = items[0]
        self.assertEqual(alpha["title"], "Alpha Video")
        self.assertEqual(alpha["video_id"], "abcdefghijk")
        self.assertEqual(alpha["url"], "https://youtu.be/abcdefghijk")
        self.assertEqual(alpha["date"], "2026-01-10")
        self.assertEqual(Path(alpha["transcript_path"]), self.transcript)
        self.assertEqual(Path(alpha["thumbnail_path"]), self.thumbnail)
        self.assertEqual(len(alpha["summaries"]), 1)
        summary = alpha["summaries"][0]
        self.assertEqual(summary["preset_tag"], "Exhaustive")
        self.assertEqual(Path(summary["md_path"]), self.summary_md)
        self.assertEqual(Path(summary["pdf_path"]), self.summary_pdf)
        self.assertEqual(alpha["updated_at"], 2_500)

        legacy = items[1]
        self.assertEqual(legacy["title"], "Legacy Video")
        self.assertEqual(Path(legacy["transcript_path"]), self.legacy)
        self.assertEqual(legacy["summaries"], [])
        self.assertEqual(result["channels"], ["ChannelA", "ChannelB"])

        text = library_index.read_document(self.transcript, config=self.config)
        self.assertIn("Body text.", text)
        with self.assertRaises(PermissionError):
            library_index.read_document(Path(tempfile.gettempdir()) / "outside.md", config=self.config)

        data_url = library_index.thumbnail_data_url(self.thumbnail, config=self.config)
        self.assertTrue(data_url.startswith("data:image/jpeg;base64,"))


class BridgeBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.prompts_path = Path(self.temporary.name) / "prompts.json"
        self.path_patch = patch.object(prompt_manager, "PROMPTS_PATH", self.prompts_path)
        self.path_patch.start()
        self.addCleanup(self.path_patch.stop)
        self.config = dict(config_manager.DEFAULT_CONFIG)
        self.config.update({
            "cooldown_min_sec": 0,
            "cooldown_max_sec": -5,
            "paragraph_pause_sec": -1.0,
            "ai_chunk_char_limit": 999_999,
            "ai_selected_preset": "bogus",
            "ai_api_key": "sk-stage1-secret",
        })
        self.patcher = patch.object(
            config_manager, "save_config",
            side_effect=lambda config: config_manager.normalize_config(config)[0],
        )
        self.save_mock = self.patcher.start()
        self.addCleanup(self.patcher.stop)
        # Isolated vault holding the same sentinel key the legacy config had.
        self.vault_patch = patch.object(
            secret_vault, "VAULT_PATH", Path(self.temporary.name) / "data" / "secrets.dat"
        )
        self.vault_patch.start()
        self.addCleanup(self.vault_patch.stop)
        secret_vault.set_secret("openai-default", "sk-stage1-secret")

    def test_bridge_bootstrap_and_settings_clamp_all_17_keys(self):
        bridge = ui_bridge.UiBridge(config=self.config)
        bootstrap = bridge.get_bootstrap()
        self.assertTrue(bootstrap["ok"], bootstrap)
        data = bootstrap["data"]
        self.assertEqual(data["version"], "1.14.0")
        self.assertIn("ytdlp_version", data)
        self.assertEqual(set(data["config"]), CONFIG_KEYS)
        # Write-only contract (ADR 0009): the raw key is ABSENT everywhere;
        # only status + 4-char hint reach the frontend.
        self.assertNotIn("ai_api_key", data["config"])
        self.assertNotIn("sk-stage1-secret", json.dumps(data))
        active = next(
            p for p in data["config"]["ai_profiles"]
            if p["id"] == data["config"]["ai_active_profile_id"]
        )
        self.assertEqual(active["api_key_status"], "configured")
        self.assertEqual(active["api_key_hint"], "••••cret")
        self.assertEqual(len(data["presets"]), len(config_manager.AI_PRESET_IDS))
        self.assertIsInstance(data["archive_count"], int)
        self.assertIn("Output", data["output_dir"])

        result = bridge.save_settings({
            "cooldown_min_sec": 0,
            "cooldown_max_sec": 4,
            "paragraph_pause_sec": -3,
            "ai_chunk_char_limit": 999_999,
            "ai_selected_preset": "brief",
        })
        self.assertTrue(result["ok"], result)
        saved = result["data"]["config"]
        self.assertEqual(set(saved), CONFIG_KEYS)
        self.assertNotIn("ai_api_key", saved)
        self.assertNotIn("sk-stage1-secret", json.dumps(result))
        self.assertGreaterEqual(saved["cooldown_min_sec"], 1)
        self.assertGreaterEqual(saved["cooldown_max_sec"], saved["cooldown_min_sec"])
        self.assertGreaterEqual(saved["paragraph_pause_sec"], 0)
        self.assertGreaterEqual(saved["ai_chunk_char_limit"], 8_000)
        self.assertLessEqual(saved["ai_chunk_char_limit"], 120_000)
        self.assertEqual(saved["ai_selected_preset"], "brief")
        self.save_mock.assert_called()


class BridgeJobLockTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.patcher = patch.object(
            config_manager, "save_config",
            side_effect=lambda config: config_manager.normalize_config(config)[0],
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.bridge = ui_bridge.UiBridge(config=dict(config_manager.DEFAULT_CONFIG))

    def test_bridge_single_job_lock_blocks_concurrent_jobs_and_tests(self):
        self.assertTrue(self.bridge.job_controller.try_acquire("download"))
        try:
            for result in (
                self.bridge.start_download_batch("https://youtu.be/abcdefghijk"),
                self.bridge.start_summary_batch(["some.md"], "exhaustive"),
                self.bridge.update_ytdlp(),
                self.bridge.test_ai_connection("https://api.openai.com/v1", "key", "model"),
                self.bridge.fetch_ai_models("https://api.openai.com/v1", "key"),
            ):
                self.assertFalse(result["ok"], result)
                self.assertIn("active", result["error"].lower())
            self.assertEqual(self.bridge.job_controller.active_job, "download")
        finally:
            self.bridge.job_controller.release("download")


class BridgeLogTests(unittest.TestCase):
    def test_bridge_log_events_scrub_api_key(self):
        events: list[tuple[str, dict]] = []
        config = dict(config_manager.DEFAULT_CONFIG)
        config["ai_api_key"] = "sk-super-secret-key-123"
        bridge = ui_bridge.UiBridge(config=config, emit=lambda kind, payload: events.append((kind, payload)))
        bridge.emit("log", {
            "level": "INFO", "scope": "test",
            "message": "request used sk-super-secret-key-123", "ts": 1.0,
        })
        self.assertEqual(events[0][0], "log")
        serialized = json.dumps(events)
        self.assertNotIn("sk-super-secret-key-123", serialized)
        self.assertIn("[REDACTED]", serialized)


class BridgePresetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.prompts_path = Path(self.temporary.name) / "prompts.json"
        self.path_patch = patch.object(prompt_manager, "PROMPTS_PATH", self.prompts_path)
        self.path_patch.start()
        self.addCleanup(self.path_patch.stop)
        self.save_patch = patch.object(
            config_manager, "save_config",
            side_effect=lambda config: config_manager.normalize_config(config)[0],
        )
        self.save_patch.start()
        self.addCleanup(self.save_patch.stop)
        self.bridge = ui_bridge.UiBridge(config=dict(config_manager.DEFAULT_CONFIG))

    def test_bridge_preset_save_sets_customized_and_reset_restores(self):
        result = self.bridge.save_preset("exhaustive", "MY CUSTOM PROMPT", name="Mine")
        self.assertTrue(result["ok"], result)
        saved = next(p for p in prompt_manager.load_presets() if p["id"] == "exhaustive")
        self.assertEqual(saved["system_prompt"], "MY CUSTOM PROMPT")
        self.assertTrue(saved["customized"])

        reset = self.bridge.reset_preset("exhaustive")
        self.assertTrue(reset["ok"], reset)
        restored = next(p for p in prompt_manager.load_presets() if p["id"] == "exhaustive")
        self.assertFalse(restored["customized"])
        self.assertEqual(
            restored["system_prompt"],
            next(p for p in prompt_manager.default_presets() if p["id"] == "exhaustive")["system_prompt"],
        )


class BridgeSummaryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.prompts_path = self.root / "prompts.json"
        self.path_patch = patch.object(prompt_manager, "PROMPTS_PATH", self.prompts_path)
        self.path_patch.start()
        self.addCleanup(self.path_patch.stop)
        self.save_patch = patch.object(
            config_manager, "save_config",
            side_effect=lambda config: config_manager.normalize_config(config)[0],
        )
        self.save_patch.start()
        self.addCleanup(self.save_patch.stop)
        self.events: list[tuple[str, dict]] = []
        self.bridge = ui_bridge.UiBridge(
            config=dict(config_manager.DEFAULT_CONFIG),
            emit=lambda kind, payload: self.events.append((kind, payload)),
            thread_factory=ImmediateThread,
        )

    def test_bridge_summary_passes_unsaved_custom_prompt_and_triggers_pdf_repair(self):
        summary_md = self.root / "summary.md"
        summary_md.write_text("# Summary\n\nText\n", encoding="utf-8")
        summary_result = summarizer.SummaryResult(
            "success", self.root / "input.md", summary_md, "exhaustive", "Exhaustive", 1, "ok"
        )
        captured: dict = {}

        def fake_summarize(paths, config, **kwargs):
            captured["paths"] = list(paths)
            captured["kwargs"] = kwargs
            return [summary_result]

        def fake_pdf(md_path, **kwargs):
            captured["pdf_path"] = md_path
            captured["pdf_kwargs"] = kwargs
            return pdf_exporter.PdfExportResult(True, summary_md.with_suffix(".pdf"), "ok")

        with patch.object(ui_bridge.summarizer, "summarize_paths", side_effect=fake_summarize), \
             patch.object(ui_bridge.pdf_exporter, "export_markdown_to_pdf", side_effect=fake_pdf):
            result = self.bridge.start_summary_batch(
                [str(self.root / "input.md")],
                "exhaustive",
                custom_prompt_text="UNSAVED CUSTOM PROMPT",
                overwrite=True,
                export_pdf=True,
            )
        self.assertTrue(result["ok"], result)
        self.assertEqual(captured["kwargs"]["custom_prompt"], "UNSAVED CUSTOM PROMPT")
        self.assertEqual(captured["kwargs"]["preset_key"], "exhaustive")
        self.assertTrue(captured["kwargs"]["overwrite"])
        self.assertEqual(captured["pdf_path"], summary_md)
        self.assertIsNotNone(captured["pdf_kwargs"].get("repair_fn"))
        self.assertTrue(any(kind == "library_updated" for kind, _payload in self.events))


class WebAppPortabilityTests(unittest.TestCase):
    def test_web_app_uses_portable_storage_path_under_app_root(self):
        import web_app

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.object(web_app, "app_root", return_value=root):
                storage = web_app.storage_path()
        self.assertEqual(storage, root / "data" / "webview")
        self.assertEqual(storage.parent, root / "data")


if __name__ == "__main__":
    unittest.main()
