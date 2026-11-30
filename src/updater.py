"""SHA-256-verified yt-dlp.exe updater using the GitHub Releases API."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Callable

import requests

from config_manager import BIN_DIR, YTDLP_PATH, log_error

API_URL = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
CHECKSUM_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS"
HEADERS = {
    "User-Agent": "YTTranscript-Portable/1.1",
    "Accept": "application/vnd.github+json",
}
TIMEOUT = 20
CHUNK_SIZE = 64 * 1024
EXPECTED_ASSET = "yt-dlp.exe"
CHECKSUM_RE = re.compile(r"^\s*([0-9a-fA-F]{64})\s+\*?(\S.*?)\s*$")

StatusCallback = Callable[[str], None]


class UpdaterError(RuntimeError):
    """A recoverable update failure with a user-facing message."""


class SecurityError(UpdaterError):
    """Checksum missing or mismatched; the binary must not be replaced."""


def version_tuple(value: Any) -> tuple[int, ...]:
    """Numeric comparison for YYYY.MM.DD, .postN and prefixed tags."""
    numbers = tuple(int(part) for part in re.findall(r"\d+", str(value or "")))
    return numbers or (0,)


def local_version() -> str:
    """Read the installed engine version without a console window."""
    if not YTDLP_PATH.is_file():
        raise UpdaterError(f"yt-dlp.exe not found at {YTDLP_PATH}")
    kwargs: dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run([str(YTDLP_PATH), "--version"], timeout=TIMEOUT, **kwargs)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdaterError(f"Could not read yt-dlp version: {exc}") from exc
    if result.returncode != 0:
        raise UpdaterError(f"Could not read yt-dlp version: {result.stderr.strip()}")
    return (result.stdout or "").strip()


def _check_response(response: requests.Response, context: str) -> None:
    if response.status_code in (403, 429):
        raise UpdaterError(
            f"GitHub API rate limit reached while {context} (HTTP {response.status_code}). Try again later."
        )
    try:
        response.raise_for_status()
    except requests.RequestException as exc:
        raise UpdaterError(f"Failed while {context}: {exc}") from exc


def fetch_latest_release() -> dict[str, Any]:
    """Fetch the latest release JSON with explicit headers and timeout."""
    try:
        response = requests.get(API_URL, headers=HEADERS, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise UpdaterError(f"Could not reach GitHub: {exc}") from exc
    _check_response(response, "checking for updates")
    try:
        payload = response.json()
    except ValueError as exc:
        raise UpdaterError("GitHub returned an invalid release response") from exc
    if not isinstance(payload, dict):
        raise UpdaterError("GitHub returned an invalid release response")
    return payload


def find_asset(release: dict[str, Any], name: str = EXPECTED_ASSET) -> str | None:
    """Return the exact asset URL; never match yt-dlp_x86.exe or others."""
    for asset in release.get("assets") or []:
        if isinstance(asset, dict) and asset.get("name") == name:
            return str(asset.get("browser_download_url") or "") or None
    return None


def parse_checksums(content: str) -> dict[str, str]:
    """Map sha2-256sums lines to {filename: digest}, normalizing the '*' mode marker."""
    checksums: dict[str, str] = {}
    for line in str(content).splitlines():
        match = CHECKSUM_RE.match(line)
        if not match:
            continue
        digest, filename = match.group(1), match.group(2)
        checksums[filename.lstrip("*")] = digest.lower()
    return checksums


def verify_sha256(path: Path, expected: str) -> bool:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest().lower() == str(expected).strip().lower()


def download_file(url: str, destination: Path) -> Path:
    """Stream a release asset to disk with headers and timeout."""
    try:
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT, stream=True)
    except requests.RequestException as exc:
        raise UpdaterError(f"Could not download update: {exc}") from exc
    _check_response(response, "downloading the update")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(destination, "wb") as handle:
            for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                if chunk:
                    handle.write(chunk)
    except OSError as exc:
        raise UpdaterError(f"Could not write the update file: {exc}") from exc
    return destination


def verify_and_replace(on_status: StatusCallback | None = None) -> dict[str, Any]:
    """Check, download, verify and atomically replace bin/yt-dlp.exe."""
    def say(message: str) -> None:
        if on_status:
            on_status(message)

    try:
        say("Checking yt-dlp version...")
        current = local_version()
        release = fetch_latest_release()
        latest = str(release.get("tag_name") or "")
        if version_tuple(latest) <= version_tuple(current):
            return {
                "updated": False,
                "current": current,
                "latest": latest,
                "message": f"Already up to date ({current})",
            }

        asset_url = find_asset(release)
        if not asset_url:
            raise SecurityError("The latest release has no yt-dlp.exe asset")

        say("Fetching checksums...")
        try:
            sums_response = requests.get(CHECKSUM_URL, headers=HEADERS, timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise UpdaterError(f"Could not fetch checksums: {exc}") from exc
        _check_response(sums_response, "fetching checksums")
        expected = parse_checksums(sums_response.text).get(EXPECTED_ASSET)
        if not expected:
            raise SecurityError("No SHA2-256SUMS entry for yt-dlp.exe; update aborted")

        new_path = BIN_DIR / "yt-dlp.exe.new"
        try:
            say("Downloading yt-dlp.exe...")
            download_file(asset_url, new_path)
            say("Verifying SHA-256...")
            if not verify_sha256(new_path, expected):
                raise SecurityError("SHA-256 mismatch; update aborted")
            say("Replacing binary...")
            try:
                os.replace(new_path, YTDLP_PATH)
            except PermissionError as exc:
                raise UpdaterError(
                    "yt-dlp.exe is locked by a running process; close it and retry"
                ) from exc
        finally:
            try:
                if new_path.exists():
                    new_path.unlink()
            except OSError:
                pass

        say(f"Updated to {latest}")
        return {
            "updated": True,
            "current": current,
            "latest": latest,
            "message": f"Updated to {latest}",
        }
    except UpdaterError as exc:
        log_error("-", f"Updater: {exc}")
        raise
