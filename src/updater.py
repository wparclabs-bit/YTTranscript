"""SHA-256-verified yt-dlp.exe updater using the GitHub Releases API."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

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

# --- App update check (v1.7.0 Stage 1, ADR 0010) ---------------------------
# Independent of the yt-dlp updater above: read-only, never downloads or
# executes anything, never logs. APP_VERSION mirrors UiBridge.VERSION
# (the bridge passes its canonical version explicitly on every check).
APP_VERSION = "1.10.0"
APP_REPO = "wparclabs-bit/YTTranscript"
APP_RELEASES_API_URL = f"https://api.github.com/repos/{APP_REPO}/releases/latest"
APP_RELEASE_URL_PREFIX = f"https://github.com/{APP_REPO}/releases/"
APP_UPDATE_TIMEOUT = (5, 10)
APP_NOTES_EXCERPT_LIMIT = 500
SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$", re.IGNORECASE)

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


# --- App update check (v1.7.0 Stage 1, ADR 0010) ---------------------------

def parse_semver(value: Any) -> tuple[int, int, int] | None:
    """Parse a strict ``vX.Y.Z`` tag (optional leading ``v``/suffix)."""
    if not isinstance(value, str):
        return None
    match = SEMVER_RE.match(value.strip())
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _version_display(parsed: tuple[int, int, int]) -> str:
    return ".".join(str(part) for part in parsed)


def is_github_release_url(url: Any) -> bool:
    """True only for canonical ``https://github.com/<repo>/releases/...`` URLs."""
    if not isinstance(url, str):
        return False
    candidate = url.strip()
    if not candidate or candidate != url or any(ch.isspace() for ch in candidate):
        return False
    try:
        parsed = urlparse(candidate)
        port = parsed.port
    except ValueError:
        return False
    if parsed.scheme.lower() != "https" or (parsed.hostname or "").lower() != "github.com":
        return False
    if parsed.username or parsed.password or port is not None or parsed.fragment:
        return False
    return parsed.path.startswith(f"/{APP_REPO}/releases/")


@dataclass(frozen=True)
class AppUpdateResult:
    """Structured outcome of one app-version check (never raises)."""

    status: str  # "up_to_date" | "update_available" | "error"
    current_version: str = ""
    latest_version: str = ""
    release_url: str = ""
    release_notes_excerpt: str = ""
    published_at: str = ""
    checked_at: str = ""
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def check_for_app_update(current_version: str | None = None) -> AppUpdateResult:
    """Check GitHub Releases for a newer YTTranscript; never raises, never logs.

    Offline, timeout, rate-limit (403/429), malformed JSON/tags and
    untrusted release URLs all return ``status="error"`` with an empty
    ``release_url`` so no unvalidated URL ever reaches the UI.
    """
    checked_at = datetime.now(timezone.utc).isoformat()
    current_raw = str(current_version or APP_VERSION).strip()
    current_tuple = parse_semver(current_raw)
    current_display = _version_display(current_tuple) if current_tuple else current_raw.lstrip("vV")

    def error(message: str, latest: str = "", excerpt: str = "", published: str = "") -> AppUpdateResult:
        return AppUpdateResult(
            status="error",
            current_version=current_display,
            latest_version=latest,
            release_url="",
            release_notes_excerpt=excerpt,
            published_at=published,
            checked_at=checked_at,
            message=message,
        )

    if current_tuple is None:
        return error("Current app version could not be determined.")

    headers = {
        "User-Agent": f"YTTranscript-Portable/{current_display}",
        "Accept": "application/vnd.github+json",
    }
    try:
        response = requests.get(
            APP_RELEASES_API_URL, headers=headers, timeout=APP_UPDATE_TIMEOUT
        )
    except requests.RequestException:
        return error(
            "Could not check for updates. You may be offline or GitHub is unreachable."
        )

    if response.status_code in (403, 429):
        return error("GitHub rate limit reached while checking for updates. Try again later.")
    if response.status_code != 200:
        return error(f"GitHub returned HTTP {response.status_code} while checking for updates.")

    try:
        payload = response.json()
    except ValueError:
        return error("GitHub returned an invalid release response.")
    if not isinstance(payload, dict):
        return error("GitHub returned an invalid release response.")

    tag = str(payload.get("tag_name") or "").strip()
    latest_tuple = parse_semver(tag)
    if latest_tuple is None:
        return error("GitHub returned an unrecognized release version.")
    latest_display = _version_display(latest_tuple)
    published_at = str(payload.get("published_at") or "")
    excerpt = " ".join(str(payload.get("body") or "").split())[:APP_NOTES_EXCERPT_LIMIT]

    if payload.get("draft") or payload.get("prerelease"):
        return AppUpdateResult(
            status="up_to_date",
            current_version=current_display,
            latest_version=latest_display,
            release_url="",
            release_notes_excerpt=excerpt,
            published_at=published_at,
            checked_at=checked_at,
            message="No new stable release available.",
        )

    html_url = str(payload.get("html_url") or "").strip()
    if html_url:
        if not is_github_release_url(html_url):
            return error(
                "GitHub returned an untrusted release link.",
                latest=latest_display, excerpt=excerpt, published=published_at,
            )
        release_url = html_url
    else:
        # Constructed from the validated tag under the canonical prefix.
        release_url = f"{APP_RELEASE_URL_PREFIX}tag/{tag}"

    if latest_tuple > current_tuple:
        return AppUpdateResult(
            status="update_available",
            current_version=current_display,
            latest_version=latest_display,
            release_url=release_url,
            release_notes_excerpt=excerpt,
            published_at=published_at,
            checked_at=checked_at,
            message=f"Update available: v{latest_display}",
        )
    return AppUpdateResult(
        status="up_to_date",
        current_version=current_display,
        latest_version=latest_display,
        release_url=release_url,
        release_notes_excerpt=excerpt,
        published_at=published_at,
        checked_at=checked_at,
        message=f"You are up to date (v{current_display}).",
    )
