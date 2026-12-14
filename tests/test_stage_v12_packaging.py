"""v1.2 Stage 4 TDD: entrypoint cutover, smoke-out report and packaging spec."""

from __future__ import annotations

import inspect
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import main  # noqa: E402
import ui_bridge  # noqa: E402
import web_app  # noqa: E402


class EntrypointTests(unittest.TestCase):
    def test_main_routes_to_web_app_run_without_customtkinter(self):
        argv = ["--smoke", "0.1", "--smoke-out", "probe.json"]
        with patch.object(web_app, "run", return_value=0) as run:
            self.assertEqual(main.main(argv), 0)
            run.assert_called_once_with(argv)

        source = inspect.getsource(main)
        self.assertNotRegex(source, r"(?m)^\s*(?:from|import)\s+gui\b")
        self.assertNotRegex(source, r"(?m)^\s*(?:from|import)\s+customtkinter\b")
        self.assertIn("enable_dpi_awareness()", source)

        code = (
            "import sys; sys.path.insert(0, 'src'); import main; "
            "print('customtkinter' in sys.modules)"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(result.stdout.strip(), "False")

    def test_version_is_release_1_13_0(self):
        self.assertEqual(ui_bridge.UiBridge.VERSION, "1.13.0")


class SmokeOutTests(unittest.TestCase):
    def test_smoke_out_writes_valid_json_atomically(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "nested" / "probe.json"
            payload = {"mode": "real", "ready": True, "version": "1.13.0"}
            written = web_app.write_smoke_report(target, payload)
            self.assertEqual(written, target)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), payload)
            self.assertFalse(target.with_name(target.name + ".tmp").exists())

    def test_run_forwards_dev_url_and_smoke_out(self):
        with tempfile.TemporaryDirectory() as temporary:
            probe = Path(temporary) / "probe.json"
            with patch.object(web_app, "start", return_value=None) as start:
                code = web_app.run(["--dev-url", "http://localhost:5173", "--smoke", "1.5", "--smoke-out", str(probe)])
        self.assertEqual(code, 0)
        start.assert_called_once()
        kwargs = start.call_args.kwargs
        self.assertEqual(kwargs["dev_url"], "http://localhost:5173")
        self.assertEqual(kwargs["smoke_seconds"], 1.5)
        self.assertEqual(kwargs["smoke_out"], str(probe))


class FrozenPathTests(unittest.TestCase):
    def test_resolve_frontend_dist_dev_and_frozen_layout(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dist = root / "frontend" / "dist"
            dist.mkdir(parents=True)
            (dist / "index.html").write_text("<html></html>", encoding="utf-8")
            with patch.object(web_app, "app_root", return_value=root):
                self.assertEqual(web_app.resolve_frontend_dist(), dist)
                self.assertEqual(web_app.storage_path(), root / "data" / "webview")

        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary)
            dist = bundle / "frontend" / "dist"
            dist.mkdir(parents=True)
            (dist / "index.html").write_text("<html></html>", encoding="utf-8")
            with patch.object(web_app.sys, "_MEIPASS", str(bundle), create=True), \
                 patch.object(web_app, "app_root", return_value=Path(temporary) / "missing"):
                self.assertEqual(web_app.resolve_frontend_dist(), dist)


class SpecTests(unittest.TestCase):
    def test_spec_bundles_frontend_and_webview_stack_without_tk(self):
        spec = (ROOT / "YTTranscript.spec").read_text(encoding="utf-8")
        self.assertIn("frontend", spec)
        self.assertIn("frontend/dist", spec.replace("\\\\", "/"))
        for package in ("webview", "pythonnet", "clr_loader"):
            self.assertIn(f'"{package}"', spec)
        self.assertIn("collect_all", spec)
        self.assertIn("'tkinter'", spec)
        self.assertIn("'customtkinter'", spec)
        self.assertIn("console=False", spec)

    def test_package_script_targets_v19_and_audits_state(self):
        source = (ROOT / "scripts" / "package_portable.py").read_text(encoding="utf-8")
        self.assertIn("YTTranscript-v1.13.0-Portable-win64.zip", source)
        self.assertIn("data/webview", source)
        self.assertIn("audit_zip", source)
        self.assertIn("testzip", source)


if __name__ == "__main__":
    unittest.main()
