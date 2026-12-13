"""v1.10 Wave 1 TDD: the native window must never be squeezed below 960x640."""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import web_app  # noqa: E402


class _FakeEvents:
    def __init__(self):
        self.handlers: list = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self


class _FakeWindow:
    def __init__(self):
        self.events = types.SimpleNamespace(closing=_FakeEvents())


class _FakeBridge:
    def __init__(self):
        self.window = None
        self.shutdowns = 0

    def set_window(self, window):
        self.window = window

    def shutdown_recorder(self):
        self.shutdowns += 1


class WindowMinSizeTests(unittest.TestCase):
    def test_create_window_sets_safe_minimum_size(self):
        captured: dict = {}

        def fake_create_window(*args, **kwargs):
            captured["args"] = args
            captured["kwargs"] = kwargs
            return _FakeWindow()

        fake = types.SimpleNamespace(create_window=fake_create_window)
        bridge = _FakeBridge()
        with patch.dict(sys.modules, {"webview": fake}):
            window = web_app.create_window(bridge)

        self.assertIsNotNone(window)
        self.assertEqual(captured["kwargs"]["width"], 1280)
        self.assertEqual(captured["kwargs"]["height"], 820)
        self.assertEqual(captured["kwargs"]["min_size"], (960, 640))
        self.assertIs(bridge.window, window)


if __name__ == "__main__":
    unittest.main()
