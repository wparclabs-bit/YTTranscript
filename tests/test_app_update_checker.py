"""v1.7.0 Stage 1 TDD: in-app update checker (ADR 0010).

Seams under test: ``updater.check_for_app_update`` / ``parse_semver`` /
``is_github_release_url`` with mocked HTTP, config normalisation defaults,
the ``UiBridge.check_app_update`` / ``dismiss_app_update`` /
``open_external_url`` contracts, and a yt-dlp-updater regression guard.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import requests  # noqa: E402

import config_manager  # noqa: E402
import updater  # noqa: E402
import ui_bridge  # noqa: E402

RELEASE_URL = "https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.7.0"


class FakeResponse:
    def __init__(self, payload=None, status_code=200, json_error=None):
        self._payload = payload
        self.status_code = status_code
        self._json_error = json_error
        self.text = ""

    def json(self):
        if self._json_error is not None:
            raise self._json_error
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def release_payload(tag="v1.6.0", url=RELEASE_URL, body="Bug fixes.", **extra):
    payload = {
        "tag_name": tag,
        "html_url": url,
        "body": body,
        "published_at": "2026-12-11T10:00:00Z",
    }
    payload.update(extra)
    return payload


class ParseSemverTests(unittest.TestCase):
    def test_valid_tags(self):
        self.assertEqual(updater.parse_semver("v1.6.0"), (1, 6, 0))
        self.assertEqual(updater.parse_semver("1.6.0"), (1, 6, 0))
        self.assertEqual(updater.parse_semver("V2.0.1"), (2, 0, 1))
        self.assertEqual(updater.parse_semver("v1.6.0-beta.1"), (1, 6, 0))
        self.assertEqual(updater.parse_semver(" v1.10.0 "), (1, 10, 0))

    def test_numeric_not_lexicographic(self):
        self.assertGreater(updater.parse_semver("v1.10.0"), updater.parse_semver("v1.6.0"))
        self.assertGreater(updater.parse_semver("v1.10.0"), updater.parse_semver("v1.9.9"))

    def test_invalid_tags(self):
        for bad in ("", None, "banana", "v1.6", "1.6.x", "v1..0", 123):
            self.assertIsNone(updater.parse_semver(bad), bad)


class GithubReleaseUrlTests(unittest.TestCase):
    def test_allows_canonical_repo_release_url(self):
        self.assertTrue(updater.is_github_release_url(RELEASE_URL))
        self.assertTrue(
            updater.is_github_release_url(
                "https://github.com/wparclabs-bit/YTTranscript/releases/latest"
            )
        )

    def test_rejects_spoofs_and_other_hosts(self):
        for bad in (
            "https://evil.example/phish",
            "https://github.com.evil.example/wparclabs-bit/YTTranscript/releases/tag/v1.7.0",
            "https://github.com@evil.example/wparclabs-bit/YTTranscript/releases/tag/v1.7.0",
            "http://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.7.0",
            "https://github.com/other-user/other-repo/releases/tag/v1.7.0",
            "https://github.com/wparclabs-bit/YTTranscript/issues/1",
            "https://user:pass@github.com/wparclabs-bit/YTTranscript/releases/tag/v1.7.0",
            "javascript:alert(1)",
            "",
            None,
        ):
            self.assertFalse(updater.is_github_release_url(bad), bad)


class CheckForAppUpdateTests(unittest.TestCase):
    def _check(self, response_or_exc, current="1.6.0"):
        captured = {}

        def fake_get(url, **kwargs):
            captured["url"] = url
            captured["kwargs"] = kwargs
            if isinstance(response_or_exc, BaseException):
                raise response_or_exc
            return response_or_exc

        with patch.object(updater.requests, "get", side_effect=fake_get), \
                patch.object(updater, "log_error") as log_error:
            result = updater.check_for_app_update(current)
        self.assertEqual(log_error.call_count, 0, "checker must stay silent in error.log")
        return result, captured

    def test_up_to_date(self):
        result, captured = self._check(FakeResponse(release_payload("v1.6.0")), "1.6.0")
        self.assertEqual(result.status, "up_to_date")
        self.assertEqual(result.current_version, "1.6.0")
        self.assertEqual(result.latest_version, "1.6.0")
        self.assertEqual(result.published_at, "2026-12-11T10:00:00Z")
        self.assertTrue(result.checked_at)
        self.assertEqual(captured["url"], updater.APP_RELEASES_API_URL)
        self.assertEqual(captured["kwargs"].get("timeout"), (5, 10))

    def test_update_available_v1_10_beats_v1_6(self):
        payload = release_payload(
            "v1.10.0",
            url="https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.10.0",
            body="x" * 900,
        )
        result, _ = self._check(FakeResponse(payload), "1.6.0")
        self.assertEqual(result.status, "update_available")
        self.assertEqual(result.latest_version, "1.10.0")
        self.assertEqual(
            result.release_url,
            "https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.10.0",
        )
        self.assertLessEqual(len(result.release_notes_excerpt), 500)
        self.assertTrue(result.release_notes_excerpt.startswith("xxx"))

    def test_older_latest_is_up_to_date(self):
        result, _ = self._check(FakeResponse(release_payload("v1.5.0")), "1.6.0")
        self.assertEqual(result.status, "up_to_date")

    def test_offline_and_timeout_are_error_not_exception(self):
        for exc in (requests.ConnectionError("offline"), requests.Timeout("slow")):
            result, _ = self._check(exc, "1.6.0")
            self.assertEqual(result.status, "error")
            self.assertEqual(result.latest_version, "")
            self.assertEqual(result.release_url, "")
            self.assertTrue(result.message)
            self.assertTrue(result.checked_at)

    def test_rate_limit_is_error(self):
        result, _ = self._check(FakeResponse({}, status_code=429), "1.6.0")
        self.assertEqual(result.status, "error")
        self.assertIn("rate limit", result.message.lower())

    def test_http_error_is_error(self):
        result, _ = self._check(FakeResponse({}, status_code=500), "1.6.0")
        self.assertEqual(result.status, "error")

    def test_malformed_json_is_error(self):
        result, _ = self._check(FakeResponse(json_error=ValueError("no json")), "1.6.0")
        self.assertEqual(result.status, "error")

    def test_malformed_payloads_are_error(self):
        for payload in (None, [], {}, {"tag_name": "banana"}, {"tag_name": ""}, {"tag_name": "v1.6"}):
            result, _ = self._check(FakeResponse(payload), "1.6.0")
            self.assertEqual(result.status, "error", payload)
            self.assertEqual(result.release_url, "")

    def test_evil_release_url_is_rejected(self):
        result, _ = self._check(
            FakeResponse(release_payload("v1.7.0", url="https://evil.example/phish")), "1.6.0"
        )
        self.assertEqual(result.status, "error")
        self.assertEqual(result.release_url, "")

    def test_missing_html_url_is_constructed_from_validated_tag(self):
        payload = release_payload("v1.7.0")
        del payload["html_url"]
        result, _ = self._check(FakeResponse(payload), "1.6.0")
        self.assertEqual(result.status, "update_available")
        self.assertEqual(result.release_url, RELEASE_URL)

    def test_draft_or_prerelease_is_not_a_stable_update(self):
        for extra in ({"draft": True}, {"prerelease": True}):
            result, _ = self._check(FakeResponse(release_payload("v9.9.9", **extra)), "1.6.0")
            self.assertNotEqual(result.status, "update_available", extra)

    def test_default_current_version_is_canonical(self):
        self.assertEqual(updater.APP_VERSION, "1.14.0")
        result, _ = self._check_default()
        self.assertEqual(result.current_version, "1.14.0")

    def _check_default(self):
        with patch.object(
            updater.requests, "get", return_value=FakeResponse(release_payload("v1.6.0"))
        ):
            return updater.check_for_app_update(), {}


class AppUpdateConfigTests(unittest.TestCase):
    def test_defaults(self):
        self.assertIs(config_manager.DEFAULT_CONFIG["app_update_check_on_startup"], True)
        self.assertEqual(config_manager.DEFAULT_CONFIG["app_update_dismissed_version"], "")

    def test_normalize_defaults_and_coercion(self):
        config, _ = config_manager.normalize_config({})
        self.assertIs(config["app_update_check_on_startup"], True)
        self.assertEqual(config["app_update_dismissed_version"], "")

        config, _ = config_manager.normalize_config(
            {"app_update_check_on_startup": "false", "app_update_dismissed_version": "  v1.7.0 "}
        )
        self.assertIs(config["app_update_check_on_startup"], False)
        self.assertEqual(config["app_update_dismissed_version"], "v1.7.0")

        config, _ = config_manager.normalize_config({"app_update_dismissed_version": "junk!!"})
        self.assertEqual(config["app_update_dismissed_version"], "")


class BridgeAppUpdateTests(unittest.TestCase):
    def setUp(self):
        self.bridge = ui_bridge.UiBridge(config=dict(config_manager.DEFAULT_CONFIG))

    def test_check_app_update_envelope_uses_canonical_version(self):
        expected = updater.AppUpdateResult(
            status="update_available",
            current_version="1.6.0",
            latest_version="1.7.0",
            release_url=RELEASE_URL,
            release_notes_excerpt="Notes",
            published_at="2026-12-11T10:00:00Z",
            checked_at="2026-12-11T11:00:00+00:00",
            message="Update available",
        )
        with patch.object(
            ui_bridge.updater, "check_for_app_update", return_value=expected
        ) as check:
            result = self.bridge.check_app_update(True)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["status"], "update_available")
        self.assertEqual(result["data"]["latest_version"], "1.7.0")
        self.assertIn(ui_bridge.UiBridge.VERSION, str(check.call_args))

    def test_check_app_update_surfaces_error_status_without_envelope_error(self):
        expected = updater.AppUpdateResult(
            status="error", current_version="1.6.0", latest_version="",
            release_url="", release_notes_excerpt="", published_at="",
            checked_at="2026-12-11T11:00:00+00:00", message="offline",
        )
        with patch.object(ui_bridge.updater, "check_for_app_update", return_value=expected):
            result = self.bridge.check_app_update()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["status"], "error")

    def test_dismiss_app_update_persists_version(self):
        def fake_save(config):
            return config_manager.normalize_config(config)[0]

        with patch.object(config_manager, "save_config", side_effect=fake_save):
            result = self.bridge.dismiss_app_update(" v1.7.0 ")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["dismissed_version"], "v1.7.0")
        self.assertEqual(self.bridge.config["app_update_dismissed_version"], "v1.7.0")
        self.assertEqual(result["data"]["config"]["app_update_dismissed_version"], "v1.7.0")

    def test_open_external_url_github_release_url_allowed(self):
        with patch.object(ui_bridge.webbrowser, "open", return_value=True) as opener:
            result = self.bridge.open_external_url(RELEASE_URL)
        self.assertTrue(result["ok"], result)
        opener.assert_called_once_with(RELEASE_URL)

    def test_open_external_url_rejects_unsafe_urls(self):
        with patch.object(ui_bridge.webbrowser, "open", return_value=True) as opener:
            for bad in (
                "file:///C:/Windows/win.ini",
                "javascript:alert(1)",
                "https://user:pass@github.com/wparclabs-bit/YTTranscript/releases/tag/v1.7.0",
                "https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.7.0\n",
            ):
                result = self.bridge.open_external_url(bad)
                self.assertFalse(result["ok"], (bad, result))
        opener.assert_not_called()


class YtdlpUpdaterRegressionTests(unittest.TestCase):
    """The yt-dlp updater path must stay byte-for-byte behaviourally intact."""

    def test_constants_unchanged(self):
        self.assertEqual(
            updater.API_URL, "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
        )
        self.assertEqual(updater.TIMEOUT, 20)
        self.assertEqual(updater.EXPECTED_ASSET, "yt-dlp.exe")

    def test_fetch_latest_release_still_works(self):
        payload = {"tag_name": "2026.12.01", "assets": []}
        with patch.object(
            updater.requests, "get", return_value=FakeResponse(payload)
        ) as get:
            fetched = updater.fetch_latest_release()
        self.assertEqual(fetched["tag_name"], "2026.12.01")
        self.assertEqual(get.call_args.kwargs.get("timeout"), 20)

    def test_version_tuple_still_handles_ytdlp_style(self):
        self.assertEqual(updater.version_tuple("2026.12.01"), (2026, 12, 1))


if __name__ == "__main__":
    unittest.main()
