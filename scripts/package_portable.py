"""Assemble and zip the portable YTTranscript folder after a PyInstaller build.

Build first, then run: py -3.12 scripts/package_portable.py

The script creates dist/YTTranscript/ from the PyInstaller output plus only
the files a shipped app needs, audits exclusions, and writes
dist/YTTranscript-v1.14.0-Portable-win64.zip with a top-level YTTranscript/ folder.
The frozen v1.12.0/v1.11.0/v1.10.0/v1.9.0/v1.8.2/v1.8.1/v1.8.0/v1.7.0/v1.6.0/v1.5.1/v1.5.0/v1.4.0/v1.3.2/v1.3.1/v1.3.0/v1.2.1/v1.2/v1.1 ZIPs are never touched.
On-demand audio sidecars (`bin/ffmpeg.exe`, `bin/ffprobe.exe`) and audio temp
state (`data/audio_tmp/`, `data/stt_checkpoints/`) are never packaged (ADR 0011).
The Phase B local whisper sidecar (`bin/whisper/`), its GGML models
(`data/models/`, `*.gguf`, `ggml-*.bin`) are likewise user state and never
packaged (ADR 0012). Phase C live recordings (`data/recordings/`, any raw
`*.wav` under `data/`) are likewise rejected (ADR 0013).

No user state ships: data/ and Output/ are created empty for local use and are
omitted from the ZIP (the app regenerates them on first launch).
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from build_user_guide import build_all_guides  # noqa: E402  (import path set above)

DIST = ROOT / "dist"
PORTABLE = DIST / "YTTranscript"
ARCHIVE = DIST / "YTTranscript-v1.14.0-Portable-win64.zip"
USER_GUIDE_FILES = (
    "YTTranscript-User-Guide-EN.html",
    "YTTranscript-User-Guide-ID.html",
    "YTTranscript-User-Guide-EN.pdf",
    "YTTranscript-User-Guide-ID.pdf",
)
FORBIDDEN_DIRS = {
    "src", "docs", ".taste-skill", "build", "__pycache__", "tests", "temp", "node_modules",
    "stt_checkpoints", "audio_tmp",
    # Phase B local whisper user state (ADR 0012): sidecar + downloaded models.
    "whisper", "models",
    # Phase C live recordings (ADR 0013): raw session audio never ships.
    "recordings",
}
FORBIDDEN_FILES = {
    "config.json", "prompts.json", "error.log", "archive.txt", "secrets.dat", "watchlist.json",
    # Vault backup is a credential copy (M1.2) and never ships.
    "secrets.dat.bak",
    # On-demand audio sidecars are user state (ADR 0011) and never ship.
    "ffmpeg.exe", "ffprobe.exe",
}


def _is_forbidden_filename(name: str) -> bool:
    """Exact forbidden names plus every ``secrets.dat.*`` vault sidecar
    (``.bak``, ``.tmp``, ``.corrupt.<timestamp>`` quarantine copies)."""
    return name in FORBIDDEN_FILES or name.startswith("secrets.dat.")


def assemble() -> None:
    """Copy only shipping files into a clean portable folder."""
    for name in ("bin", "data", "Output", "assets", "UserGuide"):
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

    # Offline User Guide (EN/ID HTML + PDF), rebuilt from docs/ at package time.
    for guide in build_all_guides(output_dir=DIST / "guide"):
        shutil.copy2(guide, PORTABLE / "UserGuide" / guide.name)

    # Fresh, empty writable folders for local runs; excluded from the ZIP.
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
        if path.is_file() and _is_forbidden_filename(path.name)
    )
    assert not leaked, f"user/runtime state present in package: {leaked}"

    assert not (PORTABLE / "data" / "webview").exists(), "WebView2 profile leaked"
    assert not (PORTABLE / "data" / "temp").exists(), "temp folder leaked"
    assert not (PORTABLE / "data" / "audio_tmp").exists(), "audio temp workspace leaked"
    assert not (PORTABLE / "data" / "stt_checkpoints").exists(), "STT checkpoints leaked"
    assert not (PORTABLE / "bin" / "ffmpeg.exe").exists(), "on-demand ffmpeg sidecar leaked"
    assert not (PORTABLE / "bin" / "ffprobe.exe").exists(), "on-demand ffprobe sidecar leaked"
    assert not (PORTABLE / "bin" / "whisper").exists(), "local whisper sidecar leaked"
    assert not (PORTABLE / "data" / "models").exists(), "whisper models leaked"
    assert not (PORTABLE / "data" / "recordings").exists(), "live recordings leaked"
    leaked_data = sorted(
        str(path.relative_to(PORTABLE))
        for path in (PORTABLE / "data").rglob("*")
        if path.is_file()
    )
    assert not leaked_data, f"user data present in package: {leaked_data[:5]}"
    leaked_wavs = sorted(
        str(path.relative_to(PORTABLE))
        for path in PORTABLE.rglob("*.wav")
        if path.is_file()
    )
    assert not leaked_wavs, f"raw WAV files present in package: {leaked_wavs[:5]}"
    leaked_weights = sorted(
        str(path.relative_to(PORTABLE))
        for path in PORTABLE.rglob("*")
        if path.is_file()
        and (path.suffix == ".gguf"
             or (path.name.startswith("ggml-") and path.name.endswith(".bin")))
    )
    assert not leaked_weights, f"whisper model weights present in package: {leaked_weights[:5]}"
    output_files = [
        str(path.relative_to(PORTABLE))
        for path in (PORTABLE / "Output").rglob("*") if path.is_file()
    ] if (PORTABLE / "Output").exists() else []
    assert not output_files, f"user output leaked: {output_files[:5]}"
    stray_pyc = sorted(
        str(path.relative_to(PORTABLE))
        for path in PORTABLE.rglob("*.pyc")
        if path.parts and path.parts[0] != "_internal"
    )
    assert not stray_pyc, f"bytecode outside the bundle: {stray_pyc[:5]}"

    assert (PORTABLE / "README.md").is_file(), "README.md missing from portable folder"
    assert (PORTABLE / "YTTranscript.exe").is_file(), "frozen executable missing"
    assert (PORTABLE / "_internal" / "frontend" / "dist" / "index.html").is_file(), (
        "bundled React Studio missing from _internal/frontend/dist"
    )
    guide_dir = PORTABLE / "UserGuide"
    assert guide_dir.is_dir(), "UserGuide/ folder missing from portable folder"
    guide_entries = sorted(path.name for path in guide_dir.iterdir())
    assert guide_entries == sorted(USER_GUIDE_FILES), (
        f"UserGuide/ must contain exactly {len(USER_GUIDE_FILES)} files, found: {guide_entries}"
    )
    empty_guides = [
        name for name in USER_GUIDE_FILES if (guide_dir / name).stat().st_size == 0
    ]
    assert not empty_guides, f"empty User Guide files: {empty_guides}"
    assert not (PORTABLE / "assets" / "js").exists(), "obsolete browser Mermaid asset shipped"
    assert len(list((PORTABLE / "assets" / "fonts").glob("*.ttf"))) >= 6


def zip_portable() -> None:
    """Create the distributable ZIP with a top-level YTTranscript/ folder.

    Only files are written, so empty data/ and Output/ never become ZIP entries.
    """
    if ARCHIVE.exists():
        ARCHIVE.unlink()
    with zipfile.ZipFile(ARCHIVE, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in sorted(PORTABLE.rglob("*")):
            if not path.is_file():
                continue
            arcname = "YTTranscript/" + str(path.relative_to(PORTABLE)).replace("\\", "/")
            bundle.write(path, arcname)


def audit_zip() -> None:
    """Assert the ZIP carries no user state, dev files or stray bytecode."""
    with zipfile.ZipFile(ARCHIVE) as bundle:
        names = bundle.namelist()
        assert "YTTranscript/README.md" in names, "README.md missing from ZIP"
        assert "YTTranscript/YTTranscript.exe" in names, "exe missing from ZIP"
        assert "YTTranscript/_internal/frontend/dist/index.html" in names, "React Studio missing from ZIP"
        # M1.3: shared provider/model catalogs ship inside _internal/shared.
        assert "YTTranscript/_internal/shared/providers.json" in names, "shared/providers.json missing from ZIP"
        assert "YTTranscript/_internal/shared/models.json" in names, "shared/models.json missing from ZIP"
        guide_entries = [f"YTTranscript/UserGuide/{name}" for name in USER_GUIDE_FILES]
        missing_guides = [entry for entry in guide_entries if entry not in names]
        assert not missing_guides, f"User Guide entries missing from ZIP: {missing_guides}"
        empty_guides = [
            entry for entry in guide_entries if bundle.getinfo(entry).file_size == 0
        ]
        assert not empty_guides, f"empty User Guide entries in ZIP: {empty_guides}"
        assert bundle.testzip() is None, "ZIP failed its integrity test"
    forbidden_parts = (
        "/node_modules/", "/data/webview/", "/data/temp/", "/Output/",
        "/data/audio_tmp/", "/data/stt_checkpoints/",
        "/bin/whisper/", "/data/models/", "/data/recordings/",
    )
    assert not any(part in name for name in names for part in forbidden_parts), "forbidden path in ZIP"
    assert not any(name.startswith("YTTranscript/data/") for name in names), (
        "data/ user state must not be packaged"
    )
    forbidden_names = {
        "config.json", "prompts.json", "error.log", "archive.txt", "secrets.dat", "watchlist.json",
        "ffmpeg.exe", "ffprobe.exe",
    }
    assert not any(_is_forbidden_filename(name.rsplit("/", 1)[-1]) for name in names), "user state in ZIP"
    assert not any(name.rsplit("/", 1)[-1] in forbidden_names for name in names), "user state in ZIP"
    assert "YTTranscript/bin/ffmpeg.exe" not in names, "on-demand ffmpeg sidecar in ZIP"
    assert "YTTranscript/bin/ffprobe.exe" not in names, "on-demand ffprobe sidecar in ZIP"
    assert "YTTranscript/bin/whisper/whisper-cli.exe" not in names, "local whisper sidecar in ZIP"
    leaked_weights = [
        name for name in names
        if name.endswith(".gguf")
        or (name.rsplit("/", 1)[-1].startswith("ggml-")
            and name.rsplit("/", 1)[-1].endswith(".bin"))
    ]
    assert not leaked_weights, f"whisper model weights in ZIP: {leaked_weights[:5]}"
    leaked_wavs = [
        name for name in names
        if name.endswith(".wav")
    ]
    assert not leaked_wavs, f"raw WAV files in ZIP: {leaked_wavs[:5]}"
    stray_pyc = [name for name in names if name.endswith(".pyc") and "/_internal/" not in name]
    assert not stray_pyc, f"bytecode outside bundle in ZIP: {stray_pyc[:5]}"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def report() -> None:
    files = [path for path in PORTABLE.rglob("*") if path.is_file()]
    total = sum(path.stat().st_size for path in files)
    print("portable folder:", PORTABLE)
    print("file count:", len(files))
    print("total bytes:", total, f"({total / 1024 / 1024:.1f} MiB)")
    print("archive:", ARCHIVE, ARCHIVE.stat().st_size, "bytes")
    print("sha256:", sha256(ARCHIVE))
    print("top-level entries:", sorted(path.name for path in PORTABLE.iterdir()))
    print("README present:", (PORTABLE / "README.md").stat().st_size, "bytes")
    guide_dir = PORTABLE / "UserGuide"
    guide_files = sorted(guide_dir.iterdir()) if guide_dir.is_dir() else []
    print("UserGuide:", len(guide_files), "files")
    for path in guide_files:
        print("  ", path.name, path.stat().st_size, "bytes")
    print("excluded directories found:", [])
    print("NOTE: ship only this folder; the exe under build/ is an intermediate and will not run.")


def main() -> None:
    if not (PORTABLE / "YTTranscript.exe").exists():
        raise SystemExit("Run PyInstaller first; dist/YTTranscript/YTTranscript.exe is missing")
    assemble()
    audit()
    zip_portable()
    audit_zip()
    report()
    print("PACKAGE: PASS")


if __name__ == "__main__":
    main()
