"""Stage 2 slice 1: secret-scrubbed, lazy, portable-root error.log tests."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote, quote_plus

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import config_manager  # noqa: E402
import error_log  # noqa: E402
import exporters  # noqa: E402
import secret_safety  # noqa: E402

KEY = "sk-STAGE2-SECRET-1234"


class SecretSafetyTests(unittest.TestCase):
    def test_pattern_scrubbing_without_explicit_key(self):
        text = (
            f"Authorization: Bearer {KEY} "
            f"api_key={KEY} x-api-key: sk-ant-abcdef123456 AIzaSyDUMMYKEY123456 gsk_dummy123456 xai-dummy123456"
        )
        safe = secret_safety.sanitize(text)
        self.assertNotIn(KEY, safe)
        self.assertNotIn("sk-ant-abcdef123456", safe)
        self.assertNotIn("AIzaSyDUMMYKEY123456", safe)
        self.assertNotIn("gsk_dummy123456", safe)
        self.assertNotIn("xai-dummy123456", safe)
        self.assertIn("[REDACTED]", safe)

    def test_explicit_key_and_url_encoded_forms(self):
        text = f"key {KEY} encoded {quote(KEY)} plus {quote_plus(KEY)}"
        safe = secret_safety.sanitize(text, KEY)
        self.assertNotIn(KEY, safe)
        self.assertNotIn(quote(KEY), safe)
        self.assertNotIn(quote_plus(KEY), safe)


class ErrorLogTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        # Canonical long form: the CI temp root can be an 8.3 short path.
        self.root = Path(temporary.name).resolve()
        patcher = patch.object(error_log, "app_root", return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.path = self.root / "error.log"

    def test_log_path_is_portable_root_and_does_not_create_file(self):
        self.assertEqual(error_log.log_path(), self.path)
        self.assertFalse(self.path.exists())

    def test_frozen_executable_root_not_internal_or_data(self):
        exe = self.root / "YTTranscript" / "YTTranscript.exe"
        with patch.object(error_log.sys, "frozen", True, create=True), \
             patch.object(error_log.sys, "executable", str(exe)):
            resolved = error_log.log_path()
        self.assertEqual(resolved, exe.parent / "error.log")
        self.assertNotIn("_internal", resolved.parts)
        self.assertNotIn("data", resolved.parts)
        self.assertFalse(resolved.exists())

    def test_lazy_create_then_append(self):
        self.assertFalse(self.path.exists())
        error_log.record_warn("first warning")
        self.assertTrue(self.path.is_file())
        error_log.record_error("second error")
        lines = self.path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("[WARN]", lines[0])
        self.assertIn("[ERROR]", lines[1])

    def test_every_line_is_scrubbed(self):
        error_log.record_warn(f"provider rejected Bearer {KEY} and api_key={KEY}", api_key=KEY)
        error_log.record_error(f"fatal with {quote(KEY)}", api_key=KEY)
        text = self.path.read_text(encoding="utf-8")
        self.assertNotIn(KEY, text)
        self.assertNotIn(quote(KEY), text)
        self.assertIn("[REDACTED]", text)

    def test_duplicate_level_prefix_stripped(self):
        error_log.record_warn("[WARN] [WARN] duplicated warning")
        line = self.path.read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(line.count("[WARN]"), 1)

    def test_legacy_writers_delegate_to_error_log(self):
        config_manager.log_error("-", f"legacy {KEY}")
        exporters.log_warning("id12345678", f"legacy warning {KEY}")
        text = self.path.read_text(encoding="utf-8")
        self.assertNotIn(KEY, text)
        self.assertTrue(any("[ERROR]" in line for line in text.splitlines()))
        self.assertTrue(any("[WARN]" in line for line in text.splitlines()))


if __name__ == "__main__":
    unittest.main()
