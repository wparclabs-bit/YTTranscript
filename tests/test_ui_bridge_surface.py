"""M2.1 contract: UiBridge JS-API surface parity after the modular split.

PyWebView exposes public methods found directly on the js_api object, so
the split into src/bridge/* mixins must preserve the exact public method
set (101 methods after M2.3 added ``update_saved_model_preset``), with no
duplicates across the MRO.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config_manager  # noqa: E402
import ui_bridge  # noqa: E402

EXPECTED_PUBLIC_METHODS = [
    'add_watch_item', 'cancel_active_job', 'cancel_whisper_download', 'check_app_update',
    'clear_archive', 'clear_notion_token', 'clear_profile_api_key', 'clear_stt_api_key',
    'delete_ai_profile', 'delete_library_item', 'delete_preset', 'delete_recording_session',
    'delete_watch_item', 'delete_whisper_model', 'discover_transcripts_from_paths',
    'dismiss_app_update', 'dismiss_watch_videos', 'emit', 'export_document_bundle',
    'export_flowchart_html', 'export_flowchart_svg', 'export_markdown_to_html',
    'export_presets_pack', 'export_single_pdf', 'export_summary_to_notion',
    'export_summary_to_obsidian', 'fetch_ai_models', 'get_bootstrap', 'get_bootstrap_status',
    'get_ffmpeg_status', 'get_library', 'get_platform_capabilities', 'get_recorder_status',
    'get_thumbnail_data_url', 'get_whisper_status', 'import_presets_pack',
    'inspect_meta_sources', 'inspect_urls', 'install_ffmpeg', 'install_whisper_binary',
    'install_whisper_model', 'list_audio_devices', 'list_presets', 'list_recording_sessions',
    'list_watchlist', 'open_archive_file', 'open_external_url', 'open_output_folder',
    'open_path', 'open_result_folder', 'open_user_guide', 'pause_recording',
    'pick_cookies_file', 'pick_media_file', 'pick_obsidian_vault_dir', 'pick_transcript_files',
    'pick_transcript_folder', 'pick_url_txt_file', 'read_clipboard', 'read_library_document',
    'recover_recording_session', 'remove_recent_model', 'rename_library_item',
    'render_flowchart', 'render_mermaid_editorial', 'render_mermaid_editorial_batch',
    'report_probe', 'reset_all_presets', 'reset_corrupt_vault', 'reset_preset',
    'resume_recording', 'reveal_in_explorer', 'save_preset', 'save_settings',
    'set_active_ai_selection', 'set_notion_token', 'set_profile_api_key', 'set_stt_api_key',
    'set_ui_language', 'set_window', 'shutdown', 'shutdown_recorder', 'start_audio_test',
    'start_download_batch', 'start_media_job', 'start_meta_summary', 'start_recording',
    'start_summary_batch', 'stop_audio_test', 'stop_recording', 'sync_watchlist',
    'test_ai_connection', 'test_notion_connection', 'test_stt_connection',
    'toggle_pause_download', 'toggle_saved_model', 'transcribe_recording_session',
    'update_saved_model_preset', 'update_watch_item', 'update_ytdlp', 'upsert_ai_profile',
]


def public_methods(cls) -> list[str]:
    return sorted(
        name for name in dir(cls)
        if not name.startswith("_") and callable(getattr(cls, name))
    )


class UiBridgeSurfaceTests(unittest.TestCase):
    def test_public_method_surface_parity(self):
        self.assertEqual(len(EXPECTED_PUBLIC_METHODS), 101)
        self.assertEqual(public_methods(ui_bridge.UiBridge), EXPECTED_PUBLIC_METHODS)

    def test_no_duplicate_method_definitions_across_mro(self):
        counts: dict[str, int] = {}
        for klass in ui_bridge.UiBridge.__mro__:
            if klass is object:
                continue
            for name in vars(klass):
                if name.startswith("__") and name.endswith("__"):
                    continue  # __module__/__doc__/__dict__/__weakref__ per class
                counts[name] = counts.get(name, 0) + 1
        duplicates = {name: n for name, n in counts.items() if n > 1}
        self.assertEqual(duplicates, {})

    def test_instantiates_and_bootstrap_envelopes(self):
        bridge = ui_bridge.UiBridge(config=config_manager.normalize_config({})[0])
        boot = bridge.get_bootstrap()
        self.assertTrue(boot["ok"], boot)
        self.assertIn("platform_capabilities", boot["data"])
        self.assertIn("config", boot["data"])
        caps = bridge.get_platform_capabilities()
        self.assertEqual(set(caps.keys()), {"ok", "data"})
        self.assertIs(caps["ok"], True)
        self.assertEqual(caps["data"]["platform"], boot["data"]["platform_capabilities"]["platform"])


if __name__ == "__main__":
    unittest.main()
