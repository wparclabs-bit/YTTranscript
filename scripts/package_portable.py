"""Assemble and zip the portable YTTranscript folder after a PyInstaller build.

Build first, then run: python scripts/package_portable.py

The script creates dist/YTTranscript/ from the PyInstaller output plus only
the files a shipped app needs, audits exclusions, and writes
dist/YTTranscript-v1.1-Portable-win64.zip with a top-level YTTranscript/ folder.

No user state ships: data/ and Output/ are created empty, and config.json /
prompts.json / error.log / archive.txt are regenerated on first launch.
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


DIST = ROOT / "dist"
PORTABLE = DIST / "YTTranscript"
ARCHIVE = DIST / "YTTranscript-v1.1-Portable-win64.zip"
FORBIDDEN_DIRS = {"src", "docs", ".taste-skill", "build", "__pycache__", "tests", "temp"}
FORBIDDEN_FILES = {"config.json", "prompts.json", "error.log", "archive.txt"}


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

    js_dst = PORTABLE / "assets" / "js"
    js_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "assets" / "js" / "mermaid.min.js", js_dst / "mermaid.min.js")

    # Fresh, empty writable folders: the app regenerates all state on first run.
    (PORTABLE / "Output").mkdir(parents=True, exist_ok=True)
    (PORTABLE / "data").mkdir(parents=True, exist_ok=True)


def audit() -> None:
    """Fail if dev files or user state leaked into the portable folder."""
    found = sorted(
        str(path.relative_to(PORTABLE))
        for path in PORTABLE.rglob("*")
        if path.is_dir() and path.name in FORBIDDEN_DIRS
    )
    assert not found, f"forbidden directories present: {found}"
    leaked = sorted(
        str(path.relative_to(PORTABLE))
        for path in PORTABLE.rglob("*")
        if path.is_file() and path.name in FORBIDDEN_FILES
    )
    assert not leaked, f"user/runtime state present in package: {leaked}"
    assert (PORTABLE / "README.md").is_file(), "README.md missing from portable folder"
    assert (PORTABLE / "YTTranscript.exe").is_file(), "frozen executable missing"
    assert (PORTABLE / "data" / "config.json").exists() is False
    assert (PORTABLE / "assets" / "js" / "mermaid.min.js").is_file()
    assert len(list((PORTABLE / "assets" / "fonts").glob("*.ttf"))) >= 6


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
