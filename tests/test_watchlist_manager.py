"""v1.7.0 Stage 3 TDD: watched channels/playlists sync (ADR 0010 §3).

Covers the watchlist store (CRUD, atomic save, corrupt-file fallback), the
metadata-only `--flat-playlist` listing helper in ytdlp_engine (playlist and
channel payload parsing, cookies passthrough), archive+dismissed diffing,
the UiBridge watchlist surface, and packaging/Git exclusion of
``watchlist.json``. All yt-dlp/HTTP work is mocked — no live network.
"""

from __future__ import annotations

import importlib.util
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

import config_manager  # noqa: E402
import ui_bridge  # noqa: E402
import watchlist_manager  # noqa: E402
import ytdlp_engine  # noqa: E402

PLAYLIST_URL = "https://www.youtube.com/playlist?list=PLtest1234567890"
CHANNEL_URL = "https://www.youtube.com/@TechTalks/videos"
ARCHIVED_ID = "archived001"
DISMISSED_ID = "dismissed01"
NEW_ID_1 = "newvideo001"
NEW_ID_2 = "newvideo002"


def sample_listing() -> dict:
    return {
        "title": "Tech Talks Uploads",
        "videos": [
            {"video_id": NEW_ID_1, "title": "New One", "url": f"https://www.youtube.com/watch?v={NEW_ID_1}",
             "channel": "Tech Talks", "duration_sec": 612, "upload_date": "2026-12-10"},
            {"video_id": ARCHIVED_ID, "title": "Already Downloaded", "url": f"https://www.youtube.com/watch?v={ARCHIVED_ID}",
             "channel": "Tech Talks", "duration_sec": 300, "upload_date": "2026-12-01"},
            {"video_id": DISMISSED_ID, "title": "Dismissed Earlier", "url": f"https://www.youtube.com/watch?v={DISMISSED_ID}",
             "channel": "Tech Talks", "duration_sec": 240, "upload_date": "2026-11-30"},
            {"video_id": NEW_ID_2, "title": "New Two", "url": f"https://www.youtube.com/watch?v={NEW_ID_2}",
             "channel": "Tech Talks", "duration_sec": None, "upload_date": ""},
        ],
    }


class WatchlistStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "data" / "watchlist.json"

    def test_missing_file_loads_empty_store(self):
        data = watchlist_manager.load_watchlist(self.path)
        self.assertEqual(data, {"version": 1, "items": []})
        self.assertFalse(self.path.exists(), "loading must not create the file")

    def test_add_playlist_detects_kind_and_defaults(self):
        item = watchlist_manager.add_watch_item(
            {"url": PLAYLIST_URL, "label": "My AI Playlist"}, path=self.path
        )
        self.assertTrue(item["id"].startswith("wl-"), item)
        self.assertEqual(item["kind"], "playlist")
        self.assertEqual(item["label"], "My AI Playlist")
        self.assertEqual(item["max_items"], 25)
        self.assertTrue(item["enabled"])
        self.assertEqual(item["last_checked_at"], "")
        self.assertEqual(item["last_new_count"], 0)
        self.assertEqual(item["dismissed_video_ids"], [])
        self.assertEqual(item["new_videos"], [])
        on_disk = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk["version"], 1)
        self.assertEqual(on_disk["items"][0]["url"], PLAYLIST_URL)

    def test_add_channel_detects_kind_and_label_fallback(self):
        item = watchlist_manager.add_watch_item({"url": CHANNEL_URL}, path=self.path)
        self.assertEqual(item["kind"], "channel")
        self.assertEqual(item["label"], CHANNEL_URL)

    def test_add_clamps_max_items_between_1_and_100(self):
        low = watchlist_manager.add_watch_item(
            {"url": PLAYLIST_URL, "max_items": 0}, path=self.path
        )
        self.assertEqual(low["max_items"], 1)
        high = watchlist_manager.add_watch_item(
            {"url": CHANNEL_URL, "max_items": 250}, path=self.path
        )
        self.assertEqual(high["max_items"], 100)
        garbage = watchlist_manager.add_watch_item(
            {"url": "https://www.youtube.com/channel/UCtest1234567", "max_items": "lots"},
            path=self.path,
        )
        self.assertEqual(garbage["max_items"], 25)

    def test_add_rejects_non_youtube_and_missing_urls(self):
        for payload in (
            {},
            {"url": ""},
            {"url": "https://example.com/playlist?list=x"},
            {"url": "https://www.youtube.com/watch?v=newvideo001"},
            {"url": "not a url"},
        ):
            with self.assertRaises(ValueError, msg=str(payload)):
                watchlist_manager.add_watch_item(payload, path=self.path)

    def test_add_rejects_duplicate_url(self):
        watchlist_manager.add_watch_item({"url": PLAYLIST_URL}, path=self.path)
        with self.assertRaises(ValueError):
            watchlist_manager.add_watch_item({"url": f"  {PLAYLIST_URL} "}, path=self.path)

    def test_update_and_delete_round_trip(self):
        item = watchlist_manager.add_watch_item({"url": PLAYLIST_URL}, path=self.path)
        updated = watchlist_manager.update_watch_item(
            item["id"], {"label": "Renamed", "enabled": False, "max_items": 5}, path=self.path
        )
        self.assertEqual(updated["label"], "Renamed")
        self.assertFalse(updated["enabled"])
        self.assertEqual(updated["max_items"], 5)
        self.assertIsNone(watchlist_manager.update_watch_item("wl-missing", {"label": "x"}, path=self.path))
        self.assertTrue(watchlist_manager.delete_watch_item(item["id"], path=self.path))
        self.assertFalse(watchlist_manager.delete_watch_item(item["id"], path=self.path))
        self.assertEqual(watchlist_manager.load_watchlist(self.path)["items"], [])

    def test_save_is_atomic_and_leaves_no_temp_file(self):
        watchlist_manager.add_watch_item({"url": PLAYLIST_URL}, path=self.path)
        leftovers = [p.name for p in self.path.parent.iterdir() if p.name != "watchlist.json"]
        self.assertEqual(leftovers, [])

    def test_corrupt_file_falls_back_to_empty_store(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for content in ("{not json", '["a", "list"]', '{"version": 1, "items": "nope"}', ""):
            self.path.write_text(content, encoding="utf-8")
            data = watchlist_manager.load_watchlist(self.path)
            self.assertEqual(data, {"version": 1, "items": []}, content)

    def test_load_normalizes_and_drops_bad_items(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "items": [
                {"id": "wl-a", "url": PLAYLIST_URL, "kind": "bogus", "max_items": 999,
                 "dismissed_video_ids": [NEW_ID_1, NEW_ID_1, "bad", 7],
                 "new_videos": [{"video_id": NEW_ID_2, "title": "Kept", "duration_sec": 61.6},
                                {"video_id": "bad"}]},
                {"url": "https://example.com/nope"},
                "not-a-dict",
            ],
        }
        self.path.write_text(json.dumps(payload), encoding="utf-8")
        items = watchlist_manager.load_watchlist(self.path)["items"]
        self.assertEqual(len(items), 1, items)
        self.assertEqual(items[0]["kind"], "playlist")
        self.assertEqual(items[0]["max_items"], 100)
        self.assertEqual(items[0]["dismissed_video_ids"], [NEW_ID_1])
        self.assertEqual(len(items[0]["new_videos"]), 1)
        self.assertEqual(items[0]["new_videos"][0]["duration_sec"], 62)
        self.assertEqual(items[0]["last_new_count"], 1)

    def test_dismiss_adds_ids_and_clears_new_videos(self):
        item = watchlist_manager.add_watch_item({"url": CHANNEL_URL}, path=self.path)
        listing = sample_listing()
        watchlist_manager.check_watch_item(
            item["id"], archive=set(), path=self.path, fetch=lambda **kw: listing
        )
        stored = watchlist_manager.get_watch_item(item["id"], path=self.path)
        self.assertEqual(stored["last_new_count"], 4)
        after = watchlist_manager.dismiss_watch_videos(
            item["id"], [NEW_ID_1, "bad-id", NEW_ID_1, NEW_ID_2], path=self.path
        )
        self.assertEqual(after["dismissed_video_ids"], [NEW_ID_1, NEW_ID_2])
        remaining = [v["video_id"] for v in after["new_videos"]]
        self.assertEqual(remaining, [ARCHIVED_ID, DISMISSED_ID])
        self.assertEqual(after["last_new_count"], 2)
        self.assertIsNone(watchlist_manager.dismiss_watch_videos("wl-missing", [NEW_ID_1], path=self.path))


class WatchlistCheckTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "watchlist.json"
        self.item = watchlist_manager.add_watch_item({"url": CHANNEL_URL}, path=self.path)

    def test_check_diffs_against_archive_and_dismissed(self):
        watchlist_manager.dismiss_watch_videos(self.item["id"], [DISMISSED_ID], path=self.path)
        result = watchlist_manager.check_watch_item(
            self.item["id"], archive={ARCHIVED_ID}, path=self.path,
            fetch=lambda **kw: sample_listing(),
        )
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["halted"])
        self.assertEqual([v["video_id"] for v in result["new_videos"]], [NEW_ID_1, NEW_ID_2])
        stored = watchlist_manager.get_watch_item(self.item["id"], path=self.path)
        self.assertTrue(stored["last_checked_at"])
        self.assertEqual(stored["last_new_count"], 2)
        self.assertEqual([v["video_id"] for v in stored["new_videos"]], [NEW_ID_1, NEW_ID_2])

    def test_check_unknown_item_and_fetch_error_are_structured(self):
        unknown = watchlist_manager.check_watch_item("wl-missing", path=self.path, fetch=lambda **kw: sample_listing())
        self.assertFalse(unknown["ok"])
        self.assertIn("Unknown", unknown["error"])

        def boom(**kw):
            raise RuntimeError("listing exploded")

        failed = watchlist_manager.check_watch_item(self.item["id"], path=self.path, fetch=boom)
        self.assertFalse(failed["ok"])
        self.assertIn("exploded", failed["error"])
        stored = watchlist_manager.get_watch_item(self.item["id"], path=self.path)
        self.assertEqual(stored["last_checked_at"], "", "failed check must not stamp last_checked_at")

    def test_check_all_skips_disabled_and_continues_past_errors(self):
        other = watchlist_manager.add_watch_item({"url": PLAYLIST_URL}, path=self.path)
        watchlist_manager.update_watch_item(other["id"], {"enabled": False}, path=self.path)
        third = watchlist_manager.add_watch_item(
            {"url": "https://www.youtube.com/channel/UCtest1234567"}, path=self.path
        )
        calls: list[str] = []

        def fetch(url, max_items=25, cookies_path=""):
            calls.append(url)
            if "UCtest" in url:
                raise RuntimeError("channel gone")
            return sample_listing()

        results = watchlist_manager.check_all_watch_items(
            archive=set(), path=self.path, fetch=fetch
        )
        self.assertEqual([r["item_id"] for r in results], [self.item["id"], third["id"]])
        self.assertTrue(results[0]["ok"])
        self.assertFalse(results[1]["ok"])
        self.assertEqual(len(calls), 2, "disabled item must not be fetched")

    def test_check_all_halts_on_rate_limit(self):
        other = watchlist_manager.add_watch_item({"url": PLAYLIST_URL}, path=self.path)

        def fetch(url, max_items=25, cookies_path=""):
            raise ytdlp_engine.RateLimitError("HTTP 429 detected; queue halted")

        results = watchlist_manager.check_all_watch_items(path=self.path, fetch=fetch)
        self.assertEqual(len(results), 1, "429 must halt the sweep, not continue")
        self.assertTrue(results[0]["halted"])
        self.assertFalse(results[0]["ok"])
        self.assertIn("429", results[0]["error"])
        self.assertEqual(watchlist_manager.get_watch_item(other["id"], path=self.path)["last_checked_at"], "")


class FlatPlaylistParsingTests(unittest.TestCase):
    def test_parse_playlist_payload(self):
        payload = {
            "title": "My AI Playlist",
            "entries": [
                {"id": NEW_ID_1, "title": "First", "url": f"https://www.youtube.com/watch?v={NEW_ID_1}",
                 "channel": "Tech Talks", "duration": 3723.4, "upload_date": "20261210"},
                {"id": NEW_ID_2, "title": "Second", "url": f"/watch?v={NEW_ID_2}",
                 "uploader": "Fallback Channel", "duration": None},
                {"url": f"https://www.youtube.com/watch?v={ARCHIVED_ID}", "title": "Third"},
                {"title": "No id anywhere"},
                "not-a-dict",
            ],
        }
        parsed = ytdlp_engine.parse_flat_playlist(payload)
        self.assertEqual(parsed["title"], "My AI Playlist")
        videos = parsed["videos"]
        self.assertEqual([v["video_id"] for v in videos], [NEW_ID_1, NEW_ID_2, ARCHIVED_ID])
        self.assertEqual(videos[0]["duration_sec"], 3723)
        self.assertEqual(videos[0]["upload_date"], "2026-12-10")
        self.assertEqual(videos[0]["channel"], "Tech Talks")
        self.assertEqual(videos[1]["url"], f"https://www.youtube.com/watch?v={NEW_ID_2}")
        self.assertEqual(videos[1]["channel"], "Fallback Channel")
        self.assertIsNone(videos[1]["duration_sec"])
        self.assertEqual(videos[1]["upload_date"], "")
        self.assertEqual(videos[2]["channel"], "")

    def test_parse_channel_payload_uses_channel_title(self):
        payload = {
            "id": "UCtest1234567",
            "title": "Tech Talks",
            "channel": "Tech Talks",
            "entries": [
                {"id": NEW_ID_1, "title": "Upload", "channel": "Tech Talks",
                 "duration": 61, "upload_date": "2026-12-01T10:00:00Z"},
            ],
        }
        parsed = ytdlp_engine.parse_flat_playlist(payload)
        self.assertEqual(parsed["title"], "Tech Talks")
        self.assertEqual(parsed["videos"][0]["upload_date"], "2026-12-01")
        self.assertEqual(parsed["videos"][0]["url"], f"https://www.youtube.com/watch?v={NEW_ID_1}")

    def test_parse_non_dict_and_missing_entries(self):
        self.assertEqual(ytdlp_engine.parse_flat_playlist(None), {"title": "", "videos": []})
        self.assertEqual(ytdlp_engine.parse_flat_playlist({}), {"title": "", "videos": []})

    def test_detect_container_kind(self):
        self.assertEqual(ytdlp_engine.detect_container_kind(PLAYLIST_URL), "playlist")
        self.assertEqual(ytdlp_engine.detect_container_kind("https://www.youtube.com/watch?v=x&list=PL1"), "playlist")
        self.assertEqual(ytdlp_engine.detect_container_kind(CHANNEL_URL), "channel")
        self.assertEqual(ytdlp_engine.detect_container_kind("https://www.youtube.com/channel/UCx"), "channel")
        self.assertEqual(ytdlp_engine.detect_container_kind("https://www.youtube.com/watch?v=newvideo001"), "")


class ListWatchSourceTests(unittest.TestCase):
    def test_listing_args_honor_cookies_and_playlist_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            cookies = Path(tmp) / "cookies.txt"
            cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
            payload = json.dumps({"title": "T", "entries": []})
            with patch.object(ytdlp_engine, "run_ytdlp") as run:
                run.return_value = subprocess.CompletedProcess([], 0, payload, "")
                result = ytdlp_engine.list_watch_source(
                    CHANNEL_URL, max_items=40, cookies_path=str(cookies)
                )
        args = run.call_args[0][0]
        self.assertIn("--flat-playlist", args)
        self.assertIn("--dump-single-json", args)
        self.assertEqual(args[args.index("--playlist-end") + 1], "40")
        self.assertNotIn("--no-playlist", args)
        cookies_at = args.index("--cookies")
        self.assertEqual(args[cookies_at + 1], str(cookies))
        self.assertEqual(result, {"title": "T", "videos": []})

    def test_listing_without_cookies_file_omits_cookies_flag(self):
        payload = json.dumps({"title": "T", "entries": []})
        with patch.object(ytdlp_engine, "run_ytdlp") as run:
            run.return_value = subprocess.CompletedProcess([], 0, payload, "")
            ytdlp_engine.list_watch_source(PLAYLIST_URL, cookies_path="Z:\\nope\\cookies.txt")
        self.assertNotIn("--cookies", run.call_args[0][0])

    def test_listing_clamps_max_items(self):
        payload = json.dumps({"title": "T", "entries": []})
        with patch.object(ytdlp_engine, "run_ytdlp") as run:
            run.return_value = subprocess.CompletedProcess([], 0, payload, "")
            ytdlp_engine.list_watch_source(PLAYLIST_URL, max_items=500)
        args = run.call_args[0][0]
        self.assertEqual(args[args.index("--playlist-end") + 1], "100")

    def test_listing_failures_raise_runtime_error(self):
        with patch.object(ytdlp_engine, "run_ytdlp") as run:
            run.return_value = subprocess.CompletedProcess([], 1, "", "ERROR: Private playlist")
            with self.assertRaises(RuntimeError) as ctx:
                ytdlp_engine.list_watch_source(PLAYLIST_URL)
            self.assertIn("Private playlist", str(ctx.exception))
        with patch.object(ytdlp_engine, "run_ytdlp") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "not json", "")
            with self.assertRaises(RuntimeError):
                ytdlp_engine.list_watch_source(PLAYLIST_URL)


class WatchlistBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.watchlist_path = root / "data" / "watchlist.json"
        self.archive_path = root / "data" / "archive.txt"
        self.archive_path.parent.mkdir(parents=True, exist_ok=True)
        self.archive_path.write_text(ARCHIVED_ID + "\n", encoding="utf-8")
        self.events: list[tuple[str, dict]] = []
        self.bridge = ui_bridge.UiBridge(
            config=dict(config_manager.DEFAULT_CONFIG),
            emit=lambda kind, payload: self.events.append((kind, payload)),
        )
        for patcher in (
            patch.object(watchlist_manager, "WATCHLIST_PATH", self.watchlist_path),
            patch.object(config_manager, "ARCHIVE_PATH", self.archive_path),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_bootstrap_exposes_watchlist_state(self):
        data = self.bridge.get_bootstrap()["data"]
        self.assertEqual(data["watchlist"], [])
        self.assertEqual(data["watchlist_new_count"], 0)

    def test_crud_and_dismiss_envelopes(self):
        added = self.bridge.add_watch_item({"url": PLAYLIST_URL, "label": "AI", "max_items": 10})
        self.assertTrue(added["ok"], added)
        item = added["data"]["item"]
        self.assertEqual(item["kind"], "playlist")
        self.assertEqual(added["data"]["items"][0]["id"], item["id"])

        bad = self.bridge.add_watch_item({"url": "https://example.com/x"})
        self.assertFalse(bad["ok"])

        updated = self.bridge.update_watch_item(item["id"], {"enabled": False})
        self.assertTrue(updated["ok"], updated)
        self.assertFalse(updated["data"]["item"]["enabled"])

        missing = self.bridge.update_watch_item("wl-missing", {"label": "x"})
        self.assertFalse(missing["ok"])

        dismissed = self.bridge.dismiss_watch_videos(item["id"], [NEW_ID_1])
        self.assertTrue(dismissed["ok"], dismissed)
        self.assertEqual(dismissed["data"]["item"]["dismissed_video_ids"], [NEW_ID_1])

        listed = self.bridge.list_watchlist()
        self.assertTrue(listed["ok"], listed)
        self.assertEqual(listed["data"]["new_count"], 0)

        removed = self.bridge.delete_watch_item(item["id"])
        self.assertTrue(removed["ok"], removed)
        self.assertEqual(removed["data"]["items"], [])
        self.assertFalse(self.bridge.delete_watch_item(item["id"])["ok"])

    def test_sync_all_diffs_and_releases_lock(self):
        added = self.bridge.add_watch_item({"url": CHANNEL_URL})
        item_id = added["data"]["item"]["id"]
        with patch.object(ytdlp_engine, "list_watch_source", return_value=sample_listing()):
            result = self.bridge.sync_watchlist()
        self.assertTrue(result["ok"], result)
        data = result["data"]
        self.assertEqual(data["new_count"], 3, "archived video excluded; none dismissed yet")
        self.assertEqual(
            [v["video_id"] for v in data["results"][0]["new_videos"]],
            [NEW_ID_1, DISMISSED_ID, NEW_ID_2],
        )
        self.assertFalse(data["halted"])
        self.assertIsNone(self.bridge.job_controller.active_job)
        stored = data["items"][0]
        self.assertEqual(stored["id"], item_id)
        self.assertEqual(stored["last_new_count"], 3)
        self.assertTrue(any(kind == "watchlist_updated" for kind, _ in self.events))
        boot = self.bridge.get_bootstrap()["data"]
        self.assertEqual(boot["watchlist_new_count"], 3)

    def test_sync_single_item_and_busy_lock(self):
        item_id = self.bridge.add_watch_item({"url": CHANNEL_URL})["data"]["item"]["id"]
        with patch.object(ytdlp_engine, "list_watch_source", return_value=sample_listing()):
            single = self.bridge.sync_watchlist(item_id)
        self.assertTrue(single["ok"], single)
        self.assertEqual(len(single["data"]["results"]), 1)

        self.assertTrue(self.bridge.job_controller.try_acquire("download"))
        try:
            busy = self.bridge.sync_watchlist()
            self.assertFalse(busy["ok"])
            self.assertIn("Another job is active", busy["error"])
        finally:
            self.bridge.job_controller.release("download")

    def test_sync_surfaces_engine_failure_without_raising(self):
        self.bridge.add_watch_item({"url": CHANNEL_URL})
        with patch.object(ytdlp_engine, "list_watch_source", side_effect=RuntimeError("ERROR: Sign in to confirm")):
            result = self.bridge.sync_watchlist()
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["data"]["results"][0]["ok"])
        self.assertIn("Sign in", result["data"]["results"][0]["error"])
        self.assertIsNone(self.bridge.job_controller.active_job)


class WatchlistPackagingTests(unittest.TestCase):
    def test_watchlist_json_excluded_from_git_and_package(self):
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        stripped = {line.strip() for line in gitignore}
        self.assertIn("data/watchlist.json", stripped)
        self.assertIn("watchlist.json", stripped)
        self.assertIn("data/secrets.dat", stripped)
        self.assertIn("secrets.dat", stripped)

        spec = importlib.util.spec_from_file_location(
            "package_portable_watchlist", ROOT / "scripts" / "package_portable.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertIn("watchlist.json", module.FORBIDDEN_FILES)
        self.assertIn("secrets.dat", module.FORBIDDEN_FILES)
        source = (ROOT / "scripts" / "package_portable.py").read_text(encoding="utf-8")
        self.assertIn('"watchlist.json"', source.split("def audit_zip")[1])


if __name__ == "__main__":
    unittest.main()
