"""M1.4 tests: PlatformCapabilities Python mirror in get_bootstrap (ADR 0014 §2)."""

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
import secret_vault  # noqa: E402
import ui_bridge  # noqa: E402

CAP_KEYS = {
    "platform", "can_download_media", "can_transcribe_local_whisper",
    "can_record_system_audio", "can_export_pdf", "can_export_html",
    "can_open_output_folder", "supports_watchlist", "supports_share_intent",
}


class PlatformCapabilitiesBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for patcher in (
            patch.object(config_manager, "CONFIG_PATH", root / "data" / "config.json"),
            patch.object(secret_vault, "VAULT_PATH", root / "data" / "secrets.dat"),
            patch.object(config_manager, "ensure_layout", lambda: None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.bridge = ui_bridge.UiBridge(config=config_manager.normalize_config({})[0])

    def test_bootstrap_carries_desktop_capabilities(self):
        result = self.bridge.get_bootstrap()
        self.assertTrue(result["ok"], result)
        caps = result["data"]["platform_capabilities"]
        self.assertEqual(set(caps.keys()), CAP_KEYS)
        # Desktop Python runtime: every desktop capability on, share intent off.
        self.assertIn(caps["platform"], ("windows", "macos"))
        for key in CAP_KEYS - {"platform", "supports_share_intent"}:
            self.assertIs(caps[key], True, key)
        self.assertIs(caps["supports_share_intent"], False)

    def test_get_platform_capabilities_envelope(self):
        result = self.bridge.get_platform_capabilities()
        self.assertEqual(set(result.keys()), {"ok", "data"})
        self.assertIs(result["ok"], True)
        self.assertEqual(set(result["data"].keys()), CAP_KEYS)

    def test_platform_detection_win32_and_darwin(self):
        import ui_bridge as bridge_module

        with patch.object(bridge_module.sys, "platform", "win32"):
            caps = bridge_module.UiBridge._platform_capabilities()
        self.assertEqual(caps["platform"], "windows")
        self.assertIs(caps["can_record_system_audio"], True)
        with patch.object(bridge_module.sys, "platform", "darwin"):
            caps = bridge_module.UiBridge._platform_capabilities()
        self.assertEqual(caps["platform"], "macos")
        # WASAPI loopback is Windows-only: macOS reports False.
        self.assertIs(caps["can_record_system_audio"], False)
        self.assertTrue(caps["can_download_media"])

    def test_safe_config_key_count_unchanged(self):
        # Capabilities ride the bootstrap envelope, NOT the safe config
        # payload (the pinned 45-key contract from M1.2 stays intact).
        safe = self.bridge._safe_config()
        self.assertEqual(len(safe), 45)
        self.assertNotIn("platform_capabilities", safe)


if __name__ == "__main__":
    unittest.main()
