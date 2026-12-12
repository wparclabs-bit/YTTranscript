"""Windows 8.3 short-path regression (CI run 48936754195).

The runner's ``%TEMP%`` is an 8.3 short path (``C:/Users/RUNNER~1/...``) while
product code returns canonical long paths. The affected test roots now resolve
before building expected paths; this test pins the product behaviour those
tests rely on, using a real existing system alias (no writes, no admin):

* ``error_log.log_path()`` resolves a short ``sys.executable`` to the long root.
* ``exporters._ensure_within_root()`` accepts short/long mixes and still rejects
  an outside path.

If the volume exposes no 8.3 alias at all, the test skips honestly.
"""
from __future__ import annotations

import ctypes
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import error_log  # noqa: E402
import exporters  # noqa: E402


def _short_path(path: Path) -> str:
    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, len(buffer))
    return buffer.value if length else ""


@unittest.skipUnless(os.name == "nt", "Windows path forms only")
class ShortPathProductTests(unittest.TestCase):
    def _alias(self) -> tuple[Path, Path]:
        candidates = [
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
        ]
        for long_dir in candidates:
            if not long_dir.is_dir():
                continue
            short = _short_path(long_dir)
            if short and Path(short) != long_dir:
                return Path(short), long_dir
        self.skipTest("no 8.3 short alias is available on this volume")

    def test_product_path_helpers_accept_a_real_8dot3_alias(self):
        short_root, long_root = self._alias()

        # error_log.log_path() must canonicalise a short sys.executable.
        exe_short = short_root / "YTTranscript" / "YTTranscript.exe"
        exe_long = long_root / "YTTranscript" / "YTTranscript.exe"
        with mock.patch.object(error_log.sys, "frozen", True, create=True), \
             mock.patch.object(error_log.sys, "executable", str(exe_short)):
            log = error_log.log_path()
        self.assertEqual(log, exe_long.parent / "error.log")
        self.assertEqual(log, (exe_long.parent / "error.log").resolve())

        # The export traversal guard must accept a short path under a long root
        # and a long path under a short root, then still reject an outside path.
        inside_short = short_root / "Common Files" / "yt-shortpath-probe.md"
        inside_long = long_root / "Common Files" / "yt-shortpath-probe.md"
        self.assertEqual(
            exporters._ensure_within_root(inside_short, long_root),
            inside_long.resolve(),
        )
        self.assertEqual(
            exporters._ensure_within_root(inside_long, short_root),
            inside_long.resolve(),
        )
        with self.assertRaises(PermissionError):
            exporters._ensure_within_root(
                Path(r"C:\Windows\System32\yt-shortpath-probe.md"), long_root
            )
