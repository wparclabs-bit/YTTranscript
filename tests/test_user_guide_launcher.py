"""v1.14.0 Wave 1: in-app User Guide resolution and launcher.

Every test runs inside a temporary fake ``app_root()`` and always mocks
``webbrowser.open``; no browser, native dialog or real user file is touched.
"""

from __future__ import annotations

import os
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
from bridge import settings_bridge

EN_FILE = "YTTranscript-User-Guide-EN.html"
ID_FILE = "YTTranscript-User-Guide-ID.html"


class UserGuideLauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.root = self.tmp / "app"
        self.root.mkdir()
        self.guide_dir = self.root / "UserGuide"
        self.dev_dir = self.root / "dist" / "guide"
        for patcher in (
            patch.object(settings_bridge, "app_root", return_value=self.root),
            patch.object(config_manager, "PROMPTS_PATH", self.tmp / "prompts.json"),
            patch.object(config_manager, "CONFIG_PATH", self.tmp / "config.json"),
            patch.object(secret_vault, "list_active_secrets", return_value=[]),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.bridge = ui_bridge.UiBridge(
            config=dict(config_manager.DEFAULT_CONFIG),
            recorder_factory=lambda **kwargs: object(),
        )

    def write_guide(self, directory: Path, lang: str = "en", text: str = "<html></html>") -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (ID_FILE if lang == "id" else EN_FILE)
        path.write_text(text, encoding="utf-8")
        return path

    def test_resolver_prefers_user_guide_folder_over_dist_guide(self):
        user = self.write_guide(self.guide_dir, "en", "<html>user</html>")
        self.write_guide(self.dev_dir, "en", "<html>dev</html>")
        self.assertEqual(ui_bridge.resolve_user_guide_path("en"), user.resolve())

    def test_resolver_falls_back_to_dist_guide(self):
        dev = self.write_guide(self.dev_dir, "id")
        self.assertEqual(ui_bridge.resolve_user_guide_path("ID"), dev.resolve())

    def test_language_mapping(self):
        self.write_guide(self.guide_dir, "en")
        self.write_guide(self.guide_dir, "id")
        for lang, expected in (
            ("id", ID_FILE),
            ("ID", ID_FILE),
            (" id ", ID_FILE),
            ("en", EN_FILE),
            ("", EN_FILE),
            (None, EN_FILE),
            ("fr", EN_FILE),
        ):
            with self.subTest(lang=lang):
                resolved = ui_bridge.resolve_user_guide_path(lang)
                self.assertIsNotNone(resolved)
                self.assertEqual(resolved.name, expected)

    def test_resolver_rejects_symlink_escape(self):
        outside = self.tmp / "outside.html"
        outside.write_text("<html>outside</html>", encoding="utf-8")
        self.guide_dir.mkdir(parents=True, exist_ok=True)
        link = self.guide_dir / EN_FILE
        try:
            os.symlink(outside, link)
        except OSError as exc:  # Windows without symlink privilege
            self.skipTest(f"symlink unavailable: {exc}")
        self.assertIsNone(ui_bridge.resolve_user_guide_path("en"))

    def test_resolver_rejects_empty_file_and_directory(self):
        empty = self.write_guide(self.guide_dir, "en", "")
        self.assertIsNone(ui_bridge.resolve_user_guide_path("en"))
        empty.unlink()
        (self.guide_dir / EN_FILE).mkdir()
        self.assertIsNone(ui_bridge.resolve_user_guide_path("en"))

    def test_open_uses_explicit_language(self):
        path = self.write_guide(self.guide_dir, "id")
        with patch.object(ui_bridge.webbrowser, "open", return_value=True) as opener:
            result = self.bridge.open_user_guide("id")
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"], {"path": str(path.resolve()), "lang": "id"})
        opener.assert_called_once_with(path.resolve().as_uri())

    def test_open_uses_config_ui_language_when_unspecified(self):
        path = self.write_guide(self.guide_dir, "id")
        config = {**config_manager.DEFAULT_CONFIG, "ui_language": "id"}
        with patch.object(config_manager, "load_config", return_value=(config, [])):
            with patch.object(ui_bridge.webbrowser, "open", return_value=True) as opener:
                result = self.bridge.open_user_guide()
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["lang"], "id")
        opener.assert_called_once_with(path.resolve().as_uri())

    def test_open_not_found_returns_error_code(self):
        with patch.object(ui_bridge.webbrowser, "open") as opener:
            result = self.bridge.open_user_guide("en")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_code"], "USER_GUIDE_NOT_FOUND")
        self.assertEqual(result["error"], "User Guide file not found.")
        opener.assert_not_called()

    def test_open_failed_when_browser_returns_false(self):
        self.write_guide(self.guide_dir, "en")
        with patch.object(ui_bridge.webbrowser, "open", return_value=False):
            result = self.bridge.open_user_guide("en")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_code"], "USER_GUIDE_OPEN_FAILED")

    def test_open_failed_when_browser_raises(self):
        self.write_guide(self.guide_dir, "en")
        with patch.object(ui_bridge.webbrowser, "open", side_effect=OSError("no browser")):
            result = self.bridge.open_user_guide("en")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_code"], "USER_GUIDE_OPEN_FAILED")
        self.assertIn("no browser", result["error"])


if __name__ == "__main__":
    unittest.main()
