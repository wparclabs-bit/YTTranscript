"""Original-language caption selection, download errors and bridge reporting."""

from __future__ import annotations

import contextlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import ui_bridge  # noqa: E402
from bridge import jobs_bridge
import ytdlp_engine as engine  # noqa: E402

VIDEO_ID = "H2nWsau3ItE"

# The 20 ``*-orig`` keys YouTube exposed for H2nWsau3ItE (auto-dubbed video).
ORIG_KEYS = [
    "bn-orig", "nl-orig", "en-orig", "fr-orig", "de-orig", "iw-orig",
    "hi-orig", "id-orig", "it-orig", "ja-orig", "ko-orig", "ml-orig",
    "pl-orig", "pt-orig", "pa-orig", "ru-orig", "es-orig", "ta-orig",
    "te-orig", "uk-orig",
]
AUTO_DUBBED = {key: [{}] for key in ORIG_KEYS}
AUTO_DUBBED.update({key: [{}] for key in ("en", "fr", "de", "nl", "es")})


def video(language=None, subtitles=None, automatic=None, formats=None):
    return {
        "id": VIDEO_ID,
        "title": "Auto-dubbed video",
        "language": language,
        "subtitles": subtitles or {},
        "automatic_captions": automatic or {},
        "formats": formats or [],
    }


class CaptionSelectionTests(unittest.TestCase):
    def test_manual_original_language_beats_automatic(self):
        info = video("en-US", {"en": [{}], "fr": [{}]}, {"en-orig": [{}], "fr": [{}]})
        track = engine.select_caption_track(info)
        self.assertIsNotNone(track)
        self.assertEqual(track["sub_langs"], "en")
        self.assertEqual(track["lang"], "en-US")
        self.assertEqual(track["source"], "manual")
        self.assertEqual(track["source_kind"], "manual")
        self.assertEqual(track["write_flag"], "--write-subs")

    def test_single_orig_track_is_used_when_language_is_unknown(self):
        track = engine.select_caption_track(video(None, {}, {"ar-orig": [{}]}))
        self.assertIsNotNone(track)
        self.assertEqual(track["sub_langs"], "ar-orig")
        self.assertEqual(track["lang"], "ar")
        self.assertEqual(track["source_kind"], "auto-orig")
        self.assertEqual(track["write_flag"], "--write-auto-subs")

    def test_auto_dubbed_video_selects_only_its_original_orig_track(self):
        info = video("en-US", {}, AUTO_DUBBED)
        track = engine.select_caption_track(info)
        self.assertIsNotNone(track)
        self.assertEqual(track["sub_langs"], "en-orig", "must pick English, not Bengali")
        self.assertEqual(track["source_kind"], "auto-orig")
        self.assertEqual(track["write_flag"], "--write-auto-subs")
        self.assertNotIn(",", track["sub_langs"], "exactly one track per request")
        self.assertNotIn("*", track["sub_langs"], "never a wildcard")
        self.assertNotEqual(track["sub_langs"], "en", "plain 'en' is a dub/translation")
        self.assertEqual(len(ORIG_KEYS), len(set(ORIG_KEYS)))
        self.assertGreaterEqual(len(ORIG_KEYS), 15)

    def test_regional_orig_variant_matches_regional_language(self):
        info = video("en-US", {}, {"en-US-orig": [{}], "fr-orig": [{}]})
        track = engine.select_caption_track(info)
        self.assertIsNotNone(track)
        self.assertEqual(track["sub_langs"], "en-US-orig")

    def test_no_captions_at_all_skips_cleanly(self):
        info = video("en", {}, {})
        self.assertIsNone(engine.select_caption_track(info))
        self.assertEqual(engine.describe_missing_track(info), "no captions available")

    def test_live_chat_only_is_not_a_caption(self):
        info = video("en", {"live_chat": [{}]}, {})
        self.assertIsNone(engine.select_caption_track(info))
        self.assertEqual(engine.describe_missing_track(info), "no captions available")

    def test_plain_auto_is_rejected_when_orig_tracks_exist(self):
        info = video("en-US", {}, {"fr-orig": [{}], "en": [{}], "fr": [{}]})
        self.assertIsNone(engine.select_caption_track(info))
        self.assertEqual(
            engine.describe_missing_track(info),
            "original language could not be determined",
        )

    def test_original_audio_format_supplies_language_when_tag_is_missing(self):
        formats = [
            {
                "format_note": "German (DE), medium",
                "language": "de-DE",
                "acodec": "mp4a.40.2",
                "language_preference": -1,
            },
            {
                "format_note": "English (US) original (default), medium",
                "language": "en-US",
                "acodec": "mp4a.40.2",
                "language_preference": 10,
            },
        ]
        info = video(None, {}, {"de-orig": [{}], "en-orig": [{}]}, formats)
        self.assertEqual(engine.detect_language(info), "en-US")
        track = engine.select_caption_track(info)
        self.assertIsNotNone(track)
        self.assertEqual(track["sub_langs"], "en-orig")

    def test_plain_auto_used_when_video_has_no_orig_tracks(self):
        info = video("pt-BR", {}, {"pt": [{}], "es": [{}]})
        track = engine.select_caption_track(info)
        self.assertIsNotNone(track)
        self.assertEqual(track["sub_langs"], "pt")
        self.assertEqual(track["source_kind"], "auto")
        self.assertEqual(track["write_flag"], "--write-auto-subs")


class CaptionFileTests(unittest.TestCase):
    def test_find_caption_file_matches_track_case_insensitively(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / "Video [id].fr-orig.vtt").write_text("", encoding="utf-8")
            (folder / "Video [id].EN-ORIG.json3").write_text("{}", encoding="utf-8")
            found = engine.find_caption_file(folder, "en-orig")
            self.assertIsNotNone(found)
            self.assertEqual(found.suffix, ".json3")
            self.assertIsNone(engine.find_caption_file(folder, "de-orig"))


class CaptionDownloadTests(unittest.TestCase):
    def _track(self, key: str = "en-orig") -> dict[str, str]:
        return {
            "lang": "en-US",
            "source": "auto-generated",
            "source_kind": "auto-orig",
            "write_flag": "--write-auto-subs",
            "sub_langs": key,
            "sub_format": "json3/vtt",
        }

    def test_no_subtitles_error_becomes_captions_unavailable(self):
        result = subprocess.CompletedProcess(
            [], 1, "", "ERROR: There are no subtitles for the requested languages"
        )
        with tempfile.TemporaryDirectory() as name:
            with patch.object(engine, "run_ytdlp", return_value=result):
                with self.assertRaises(engine.CaptionsUnavailable):
                    engine.download_captions(VIDEO_ID, self._track(), temp_dir=Path(name))

    def test_other_failures_become_caption_download_error(self):
        result = subprocess.CompletedProcess([], 1, "", "ERROR: Sign in to confirm your age")
        with tempfile.TemporaryDirectory() as name:
            with patch.object(engine, "run_ytdlp", return_value=result):
                with self.assertRaises(engine.CaptionDownloadError) as ctx:
                    engine.download_captions(VIDEO_ID, self._track(), temp_dir=Path(name))
        self.assertIn("Sign in", str(ctx.exception))

    def test_success_clears_stale_files_and_returns_the_requested_track(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            stale = folder / "Video.en.json3"
            stale.write_text("{}", encoding="utf-8")

            def fake_run(args, **kwargs):
                (folder / "Video.en-orig.json3").write_text("{}", encoding="utf-8")
                return subprocess.CompletedProcess(args, 0, "", "")

            with patch.object(engine, "run_ytdlp", side_effect=fake_run):
                caption = engine.download_captions(VIDEO_ID, self._track(), temp_dir=folder)

            self.assertEqual(caption.name, "Video.en-orig.json3")
            self.assertFalse(stale.exists(), "stale caption must not survive a new run")

    def test_missing_expected_file_is_a_download_error(self):
        result = subprocess.CompletedProcess([], 0, "", "")
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / "Video.en.json3").write_text("{}", encoding="utf-8")
            with patch.object(engine, "run_ytdlp", return_value=result):
                with self.assertRaises(engine.CaptionDownloadError):
                    engine.download_captions(VIDEO_ID, self._track(), temp_dir=folder)


class RateLimitDetectionTests(unittest.TestCase):
    def setUp(self):
        engine.CANCEL_REQUESTED = False

    def test_429_stderr_raises_rate_limit_error(self):
        class FakeProcess:
            returncode = 1

            def communicate(self):
                return (
                    "",
                    "ERROR: Unable to download video subtitles for 'en': "
                    "HTTP Error 429: Too Many Requests",
                )

            def poll(self):
                return self.returncode

        with tempfile.TemporaryDirectory() as name:
            binary = Path(name) / "yt-dlp.exe"
            binary.write_bytes(b"")
            with patch.object(engine, "YTDLP_PATH", binary), \
                    patch.object(engine.subprocess, "Popen", return_value=FakeProcess()), \
                    patch.object(engine, "log_error"):
                with self.assertRaises(engine.RateLimitError):
                    engine.run_ytdlp(["--version"], video_id=VIDEO_ID)


class BridgeCaptionReportingTests(unittest.TestCase):
    def _run(self, info, track, download=None):
        events: list[tuple[str, dict]] = []
        bridge = ui_bridge.UiBridge(
            config={
                "cooldown_min_sec": 0,
                "cooldown_max_sec": 0,
                # Stage 3: no-caption STT fallback is opt-out; this test pins the
                # legacy skip message, so the fallback stays disabled here.
                "auto_transcribe_no_caption": False,
            },
            emit=lambda event_type, payload: events.append((event_type, payload)),
        )
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(ui_bridge.engine, "fetch_metadata", return_value=info))
            stack.enter_context(patch.object(ui_bridge.engine, "select_caption_track", return_value=track))
            stack.enter_context(patch.object(jobs_bridge, "record_error"))
            if download is not None:
                stack.enter_context(patch.object(ui_bridge.engine, "download_captions", side_effect=download))
            bridge._run_download([VIDEO_ID], dict(bridge.config))
        return events

    @staticmethod
    def _logs(events):
        return [payload["message"] for kind, payload in events if kind == "log"]

    def test_missing_captions_message_is_accurate(self):
        events = self._run(video("en", {}, {}), None)
        self.assertIn(f"Skipped {VIDEO_ID}: no captions available", self._logs(events))

    def test_429_is_reported_as_rate_limit_not_missing_captions(self):
        track = {
            "lang": "en-US",
            "source": "auto-generated",
            "source_kind": "auto-orig",
            "write_flag": "--write-auto-subs",
            "sub_langs": "en-orig",
            "sub_format": "json3/vtt",
        }
        events = self._run(
            video("en-US", {}, {"en-orig": [{}]}),
            track,
            download=engine.RateLimitError("HTTP 429"),
        )
        logs = self._logs(events)
        self.assertIn(
            f"Failed {VIDEO_ID}: HTTP 429 rate-limited by YouTube", logs
        )
        self.assertFalse(any("no captions" in message for message in logs))
        final_counts = [
            payload.get("counts") for kind, payload in events if kind == "job_state"
        ][-1]
        self.assertEqual(final_counts["failed"], 1)

    def test_selected_track_is_logged_with_its_source(self):
        track = {
            "lang": "en-US",
            "source": "auto-generated",
            "source_kind": "auto-orig",
            "write_flag": "--write-auto-subs",
            "sub_langs": "en-orig",
            "sub_format": "json3/vtt",
        }
        events = self._run(
            video("en-US", {}, {"en-orig": [{}]}),
            track,
            download=engine.CaptionDownloadError("boom"),
        )
        logs = self._logs(events)
        self.assertTrue(any(
            f"{VIDEO_ID} captions: source=auto-orig track='en-orig'" in message
            for message in logs
        ))
        self.assertIn(
            f"Failed {VIDEO_ID}: caption download failed: boom", logs
        )


if __name__ == "__main__":
    unittest.main()
