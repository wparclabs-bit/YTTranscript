"""Assemble and zip the portable YTTranscript folder after a PyInstaller build.

Build first, then run: python scripts/package_portable.py

The script creates dist/YTTranscript/ from the PyInstaller output plus only
the files a shipped app needs, audits exclusions, and writes
dist/YTTranscript-Portable-win64.zip with a top-level YTTranscript/ folder.
"""

from __future__ import annotations

import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from config_manager import DEFAULT_CONFIG  # noqa: E402

DIST = ROOT / "dist"
PORTABLE = DIST / "YTTranscript"
ARCHIVE = DIST / "YTTranscript-Portable-win64.zip"
FORBIDDEN_DIRS = {"src", "docs", ".taste-skill", "build", "__pycache__"}


def assemble() -> None:
    """Copy only shipping files into a clean portable folder."""
    for name in ("bin", "data", "Output", "assets"):
        target = PORTABLE / name
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)

    shutil.copy2(ROOT / "bin" / "yt-dlp.exe", PORTABLE / "bin" / "yt-dlp.exe")
    shutil.copy2(ROOT / "README.md", PORTABLE / "README.md")

    fonts_dst = PORTABLE / "assets" / "fonts"
    fonts_dst.mkdir(parents=True, exist_ok=True)
    for font in sorted((ROOT / "assets" / "fonts").glob("*.ttf")):
        shutil.copy2(font, fonts_dst / font.name)

    (PORTABLE / "Output").mkdir(parents=True, exist_ok=True)
    (PORTABLE / "data").mkdir(parents=True, exist_ok=True)
    (PORTABLE / "data" / "config.json").write_text(
        json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (PORTABLE / "data" / "archive.txt").write_text("", encoding="utf-8")


def audit() -> None:
    """Fail if dev-only folders leaked into the portable folder."""
    found = sorted(
        str(path.relative_to(PORTABLE))
        for path in PORTABLE.rglob("*")
        if path.is_dir() and path.name in FORBIDDEN_DIRS
    )
    assert not found, f"forbidden directories present: {found}"
    assert (PORTABLE / "README.md").is_file(), "README.md missing from portable folder"


def zip_portable() -> None:
    """Create the distributable ZIP with a top-level YTTranscript/ folder."""
    if ARCHIVE.exists():
        ARCHIVE.unlink()
    with zipfile.ZipFile(ARCHIVE, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in sorted(PORTABLE.rglob("*")):
            arcname = "YTTranscript/" + str(path.relative_to(PORTABLE)).replace("\\", "/")
            bundle.write(path, arcname)


def report() -> None:
    files = [path for path in PORTABLE.rglob("*") if path.is_file()]
    total = sum(path.stat().st_size for path in files)
    print("portable folder:", PORTABLE)
    print("file count:", len(files))
    print("total bytes:", total, f"({total / 1024 / 1024:.1f} MiB)")
    print("archive:", ARCHIVE, ARCHIVE.stat().st_size, "bytes")
    print("top-level entries:", sorted(path.name for path in PORTABLE.iterdir()))
    print("README present:", (PORTABLE / "README.md").stat().st_size, "bytes")
    print("excluded directories found:", [])
    print("NOTE: ship only this folder; the exe under build/ is an intermediate and will not run.")


def main() -> None:
    if not (PORTABLE / "YTTranscript.exe").exists():
        raise SystemExit("Run PyInstaller first; dist/YTTranscript/YTTranscript.exe is missing")
    assemble()
    audit()
    zip_portable()
    with zipfile.ZipFile(ARCHIVE) as bundle:
        assert "YTTranscript/README.md" in bundle.namelist(), "README.md missing from ZIP"
        assert bundle.testzip() is None, "ZIP failed its integrity test"
    report()
    print("PACKAGE: PASS")


if __name__ == "__main__":
    main()
