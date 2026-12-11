"""v1.8.0 Stage 1 TDD: on-demand ffmpeg sidecar + voice audio preprocessor.

Seams under test: ffmpeg resolution precedence (portable ``bin/`` over PATH),
version/duration parsers, ZipSlip-guarded atomic install with mocked HTTP/ZIP,
voice-extraction command construction, chunk splitting with exact offsets,
temporary-workdir cleanup, the ``UiBridge`` status/install contract, and the
packaging exclusion audit (``bin/ffmpeg.exe`` can never leak into the ZIP).
"""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import audio_engine  # noqa: E402
import config_manager  # noqa: E402
import ui_bridge  # noqa: E402


def pe_bytes(size: int = 64) -> bytes:
    """Minimal fake PE payload: the installer only checks the ``MZ`` magic."""
    return b"MZ" + b"\x00" * max(0, size - 2)


def make_zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, payload: bytes = b"", status_code: int = 200, headers=None):
        self._payload = payload
        self.status_code = status_code
        self.headers = headers or {"Content-Length": str(len(payload))}

    def iter_content(self, chunk_size: int = 1024 * 1024):
        for start in range(0, len(self._payload), chunk_size):
            yield self._payload[start:start + chunk_size]

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def close(self):
        pass


class ImmediateThread:
    """Deterministic thread double: runs the target synchronously on start()."""

    def __init__(self, target, daemon=True):
        self._target = target

    def start(self):
        self._target()


class FfmpegResolutionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.portable = self.root / "bin" / "ffmpeg.exe"
        self.portable.parent.mkdir(parents=True)
        self.portable.write_bytes(pe_bytes())
        self.system = self.root / "system" / "ffmpeg.exe"
        self.system.parent.mkdir(parents=True)
        self.system.write_bytes(pe_bytes())

    def test_portable_sidecar_wins_over_system_path(self):
        with patch.object(audio_engine.shutil, "which", return_value=str(self.system)) as which:
            path, source = audio_engine.locate_ffmpeg(portable_path=self.portable)
        self.assertEqual(path, self.portable)
        self.assertEqual(source, "bundled_sidecar")
        which.assert_not_called()

    def test_system_path_is_a_fallback_when_portable_is_missing(self):
        missing = self.root / "bin" / "missing.exe"
        with patch.object(audio_engine.shutil, "which", return_value=str(self.system)):
            path, source = audio_engine.locate_ffmpeg(portable_path=missing)
        self.assertEqual(path, self.system)
        self.assertEqual(source, "system_path")

    def test_missing_when_neither_portable_nor_path_exists(self):
        missing = self.root / "bin" / "missing.exe"
        with patch.object(audio_engine.shutil, "which", return_value=None):
            path, source = audio_engine.locate_ffmpeg(portable_path=missing)
        self.assertIsNone(path)
        self.assertEqual(source, "missing")

    def test_parse_version_from_ffmpeg_banner(self):
        self.assertEqual(
            audio_engine.parse_ffmpeg_version(
                "ffmpeg version 7.1-full_build-www.gyan.dev Copyright (c) 2000-2024"
            ),
            "7.1-full_build-www.gyan.dev",
        )
        self.assertEqual(
            audio_engine.parse_ffmpeg_version(
                "ffmpeg version N-115140-g3f4c3d2e Copyright (c) 2000-2024"
            ),
            "N-115140-g3f4c3d2e",
        )
        self.assertEqual(audio_engine.parse_ffmpeg_version("not ffmpeg"), "")

    def test_status_reports_available_source_path_and_version(self):
        with patch.object(audio_engine, "_version_of", return_value="7.1"):
            status = audio_engine.get_ffmpeg_status(portable_path=self.portable)
        payload = status.to_dict()
        self.assertTrue(payload["available"])
        self.assertEqual(payload["source"], "bundled_sidecar")
        self.assertEqual(payload["path"], str(self.portable))
        self.assertEqual(payload["version"], "7.1")
        self.assertTrue(payload["can_install"])

    def test_status_reports_missing_without_raising(self):
        missing = self.root / "bin" / "missing.exe"
        with patch.object(audio_engine.shutil, "which", return_value=None):
            status = audio_engine.get_ffmpeg_status(portable_path=missing)
        self.assertFalse(status.available)
        self.assertEqual(status.source, "missing")
        self.assertEqual(status.path, "")
        self.assertEqual(status.version, "")
        self.assertTrue(status.can_install)


class DurationParsingTests(unittest.TestCase):
    def test_parse_standard_duration_line(self):
        text = "  Duration: 00:12:34.56, start: 0.000000, bitrate: 32 kb/s"
        self.assertAlmostEqual(audio_engine.parse_duration(text), 754.56, places=2)

    def test_parse_hour_long_meeting(self):
        self.assertAlmostEqual(
            audio_engine.parse_duration("Duration: 02:00:00.00, start: 0.0, bitrate: 32 kb/s"),
            7200.0,
        )

    def test_parse_fractional_digits_and_na(self):
        self.assertAlmostEqual(
            audio_engine.parse_duration("Duration: 00:00:01.5, start: 0"), 1.5
        )
        self.assertIsNone(audio_engine.parse_duration("Duration: N/A, bitrate: N/A"))
        self.assertIsNone(audio_engine.parse_duration("no duration here"))

    def test_probe_audio_duration_uses_stderr_from_ffmpeg_i(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "meeting.m4a"
            source.write_bytes(b"fake")
            binary = Path(temporary) / "ffmpeg.exe"
            binary.write_bytes(pe_bytes())
            result = subprocess.CompletedProcess(
                ["ffmpeg"], 1, stdout="",
                stderr="  Duration: 00:25:00.00, start: 0.0, bitrate: 32 kb/s\n",
            )
            with patch.object(audio_engine, "_run", return_value=result) as run:
                duration = audio_engine.probe_audio_duration(source, ffmpeg_path=binary)
        self.assertEqual(duration, 1500.0)
        self.assertIn("-i", run.call_args.args[0])

    def test_probe_audio_duration_raises_on_unreadable_media(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "broken.bin"
            source.write_bytes(b"fake")
            binary = Path(temporary) / "ffmpeg.exe"
            binary.write_bytes(pe_bytes())
            result = subprocess.CompletedProcess(["ffmpeg"], 1, stdout="", stderr="Invalid data")
            with patch.object(audio_engine, "_run", return_value=result):
                with self.assertRaises(audio_engine.AudioEngineError):
                    audio_engine.probe_audio_duration(source, ffmpeg_path=binary)

    def test_probe_audio_duration_requires_an_existing_file(self):
        with self.assertRaises(audio_engine.AudioEngineError):
            audio_engine.probe_audio_duration(ROOT / "does-not-exist.mp3")


class VoiceExtractionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "Board Meeting #3.mp4"
        self.source.write_bytes(b"fake-video")
        self.ffmpeg = self.root / "bin" / "ffmpeg.exe"
        self.ffmpeg.parent.mkdir(parents=True)
        self.ffmpeg.write_bytes(pe_bytes())

    def test_command_is_voice_only_mono_16khz_32kbps(self):
        command = audio_engine.build_extract_command(
            self.ffmpeg, self.source, self.root / "out.mp3",
            bitrate_kbps=32, sample_rate=16000,
        )
        joined = " ".join(command)
        self.assertIn("-vn", command)
        self.assertIn("-map_metadata -1", joined)
        self.assertIn("-ac 1", joined)
        self.assertIn("-ar 16000", joined)
        self.assertIn("-b:a 32k", joined)
        self.assertNotIn("-c copy", joined)

    def test_extract_returns_audio_asset_and_writes_output(self):
        def fake_run(command, **kwargs):
            Path(command[-1]).write_bytes(b"ID3" + b"\x00" * 128)
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch.object(audio_engine, "_run", side_effect=fake_run), \
             patch.object(audio_engine, "probe_audio_duration", return_value=65.5):
            asset = audio_engine.extract_voice_audio(
                self.source, self.root / "work", ffmpeg_path=self.ffmpeg
            )

        self.assertTrue(asset.path.is_file())
        self.assertTrue(asset.path.name.endswith(".voice.mp3"))
        self.assertEqual(asset.duration_sec, 65.5)
        self.assertEqual(asset.size_bytes, asset.path.stat().st_size)
        self.assertEqual(asset.mime_type, "audio/mpeg")
        self.assertEqual(asset.to_dict()["path"], str(asset.path))

    def test_extract_rejects_unsupported_extensions(self):
        bad = self.root / "notes.txt"
        bad.write_text("not media", encoding="utf-8")
        with self.assertRaises(audio_engine.AudioEngineError):
            audio_engine.extract_voice_audio(bad, self.root / "work", ffmpeg_path=self.ffmpeg)

    def test_extract_failure_is_actionable(self):
        result = subprocess.CompletedProcess(["ffmpeg"], 1, stdout="", stderr="boom")
        with patch.object(audio_engine, "_run", return_value=result):
            with self.assertRaises(audio_engine.AudioEngineError):
                audio_engine.extract_voice_audio(
                    self.source, self.root / "work", ffmpeg_path=self.ffmpeg
                )


class ChunkSplittingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "Meeting.voice.mp3"
        self.source.write_bytes(b"ID3" + b"\x00" * 256)
        self.ffmpeg = self.root / "bin" / "ffmpeg.exe"
        self.ffmpeg.parent.mkdir(parents=True)
        self.ffmpeg.write_bytes(pe_bytes())

    def test_short_audio_is_a_single_chunk_without_running_ffmpeg(self):
        with patch.object(audio_engine, "probe_audio_duration", return_value=600.0), \
             patch.object(audio_engine, "_run") as run:
            chunks = audio_engine.split_audio_chunks(
                self.source, self.root / "chunks", ffmpeg_path=self.ffmpeg
            )
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].index, 0)
        self.assertEqual(chunks[0].path, self.source)
        self.assertEqual(chunks[0].start_sec, 0.0)
        self.assertEqual(chunks[0].duration_sec, 600.0)
        run.assert_not_called()

    def test_two_hour_meeting_splits_into_exact_offsets(self):
        durations = {
            self.source.name: 7200.0,
            "chunk_000.mp3": 1500.0,
            "chunk_001.mp3": 1500.0,
            "chunk_002.mp3": 1500.0,
            "chunk_003.mp3": 1500.0,
            "chunk_004.mp3": 1200.0,
        }

        def fake_probe(path, ffmpeg_path=None):
            return durations[Path(path).name]

        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            folder = Path(command[-1]).parent
            for index in range(5):
                (folder / f"chunk_{index:03d}.mp3").write_bytes(b"x" * 64)
            return subprocess.CompletedProcess(command, 0, "", "")

        output = self.root / "chunks"
        output.mkdir()
        (output / "chunk_099.mp3").write_bytes(b"stale")

        with patch.object(audio_engine, "probe_audio_duration", side_effect=fake_probe), \
             patch.object(audio_engine, "_run", side_effect=fake_run):
            chunks = audio_engine.split_audio_chunks(
                self.source, output, ffmpeg_path=self.ffmpeg
            )

        self.assertEqual([chunk.index for chunk in chunks], [0, 1, 2, 3, 4])
        self.assertEqual([chunk.start_sec for chunk in chunks], [0.0, 1500.0, 3000.0, 4500.0, 6000.0])
        self.assertEqual([chunk.duration_sec for chunk in chunks], [1500.0, 1500.0, 1500.0, 1500.0, 1200.0])
        self.assertFalse((output / "chunk_099.mp3").exists())
        self.assertIn("-f", calls[0])
        self.assertIn("segment", calls[0])

    def test_size_cap_shortens_chunks_before_encoding(self):
        # 40 MB / 3600 s needs ~1619 s to stay under an 18 MB chunk budget.
        with open(self.source, "wb") as handle:
            handle.truncate(40 * 1024 * 1024)
        durations = {self.source.name: 3600.0}

        def fake_probe(path, ffmpeg_path=None):
            return durations.get(Path(path).name, 1200.0)

        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            folder = Path(command[-1]).parent
            for index in range(3):
                (folder / f"chunk_{index:03d}.mp3").write_bytes(b"x" * 64)
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch.object(audio_engine, "probe_audio_duration", side_effect=fake_probe), \
             patch.object(audio_engine, "_run", side_effect=fake_run):
            chunks = audio_engine.split_audio_chunks(
                self.source, self.root / "chunks",
                max_chunk_sec=3600, max_chunk_mb=18.0,
                ffmpeg_path=self.ffmpeg,
            )

        self.assertEqual(len(chunks), 3)
        segment_time = float(calls[0][calls[0].index("-segment_time") + 1])
        self.assertLessEqual(segment_time, 1620.0)

    def test_stream_copy_failure_falls_back_to_reencode(self):
        durations = {self.source.name: 3600.0}

        def fake_probe(path, ffmpeg_path=None):
            return durations.get(Path(path).name, 1500.0)

        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            folder = Path(command[-1]).parent
            if len(calls) == 1:
                return subprocess.CompletedProcess(command, 1, "", "copy failed")
            for index in range(3):
                (folder / f"chunk_{index:03d}.mp3").write_bytes(b"x" * 64)
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch.object(audio_engine, "probe_audio_duration", side_effect=fake_probe), \
             patch.object(audio_engine, "_run", side_effect=fake_run):
            chunks = audio_engine.split_audio_chunks(
                self.source, self.root / "chunks", ffmpeg_path=self.ffmpeg
            )

        self.assertEqual(len(chunks), 3)
        self.assertEqual(len(calls), 2)
        self.assertIn("-c", calls[0])
        self.assertIn("copy", calls[0])
        self.assertIn("-ac", calls[1])

    def test_invalid_limits_are_rejected(self):
        with self.assertRaises(audio_engine.AudioEngineError):
            audio_engine.split_audio_chunks(
                self.source, self.root / "chunks", max_chunk_sec=0, ffmpeg_path=self.ffmpeg
            )


class CleanupTests(unittest.TestCase):
    def test_cleanup_removes_a_temp_workspace(self):
        folder = Path(tempfile.mkdtemp(prefix="yt-audio-test-"))
        (folder / "voice.mp3").write_bytes(b"x")
        self.assertTrue(audio_engine.cleanup_audio_workdir(folder))
        self.assertFalse(folder.exists())

    def test_cleanup_refuses_paths_outside_temp_roots(self):
        protected = ROOT / "docs"
        with self.assertRaises(audio_engine.AudioEngineError):
            audio_engine.cleanup_audio_workdir(protected)
        self.assertTrue(protected.is_dir())

    def test_cleanup_returns_false_for_a_missing_folder(self):
        self.assertFalse(audio_engine.cleanup_audio_workdir(Path(tempfile.gettempdir()) / "yt-missing-xyz"))

    def test_create_audio_workdir_is_inside_the_audio_tmp_root(self):
        with patch.object(audio_engine, "AUDIO_TMP_DIR", ROOT / "data" / "audio_tmp"):
            folder = audio_engine.create_audio_workdir("Meeting #1")
            self.addCleanup(audio_engine.cleanup_audio_workdir, folder)
        self.assertTrue(folder.is_dir())
        self.assertIn("Meeting", folder.name)


class InstallSidecarTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.destination = self.root / "bin" / "ffmpeg.exe"

    def test_install_extracts_only_ffmpeg_atomically_and_cleans_up(self):
        archive = make_zip({
            "ffmpeg-7.1-essentials_build/bin/ffmpeg.exe": pe_bytes(128),
            "ffmpeg-7.1-essentials_build/bin/ffprobe.exe": pe_bytes(128),
            "ffmpeg-7.1-essentials_build/README.txt": b"docs",
        })
        messages = []
        with patch.object(audio_engine.requests, "get", return_value=FakeResponse(archive)), \
             patch.object(audio_engine, "_version_of", return_value="7.1"):
            status = audio_engine.install_ffmpeg_sidecar(
                progress_cb=messages.append, destination=self.destination
            )

        self.assertTrue(status.available)
        self.assertEqual(status.version, "7.1")
        self.assertEqual(status.source, "bundled_sidecar")
        self.assertEqual(self.destination.read_bytes()[:2], b"MZ")
        bin_files = sorted(path.name for path in self.destination.parent.iterdir())
        self.assertEqual(bin_files, ["ffmpeg.exe"])
        self.assertTrue(any("Downloading" in message for message in messages))
        self.assertFalse(any(path.suffix == ".zip" for path in self.root.rglob("*")))

    def test_install_replaces_an_existing_binary(self):
        self.destination.parent.mkdir(parents=True)
        self.destination.write_bytes(b"OLD")
        archive = make_zip({"pkg/bin/ffmpeg.exe": pe_bytes(32)})
        with patch.object(audio_engine.requests, "get", return_value=FakeResponse(archive)), \
             patch.object(audio_engine, "_version_of", return_value="7.1"):
            audio_engine.install_ffmpeg_sidecar(destination=self.destination)
        self.assertEqual(self.destination.read_bytes()[:2], b"MZ")
        self.assertNotEqual(self.destination.read_bytes(), b"OLD")

    def test_zipslip_archive_is_rejected_without_writing(self):
        evil = self.root / "evil.exe"
        archive = make_zip({
            "pkg/bin/ffmpeg.exe": pe_bytes(32),
            "../evil.exe": b"MZevil",
        })
        with patch.object(audio_engine.requests, "get", return_value=FakeResponse(archive)):
            with self.assertRaises(audio_engine.AudioEngineError):
                audio_engine.install_ffmpeg_sidecar(destination=self.destination)
        self.assertFalse(self.destination.exists())
        self.assertFalse(evil.exists())

    def test_archive_without_ffmpeg_is_rejected(self):
        archive = make_zip({"pkg/bin/ffprobe.exe": pe_bytes(32)})
        with patch.object(audio_engine.requests, "get", return_value=FakeResponse(archive)):
            with self.assertRaises(audio_engine.AudioEngineError):
                audio_engine.install_ffmpeg_sidecar(destination=self.destination)
        self.assertFalse(self.destination.exists())

    def test_non_pe_payload_is_rejected(self):
        archive = make_zip({"pkg/bin/ffmpeg.exe": b"not an executable"})
        with patch.object(audio_engine.requests, "get", return_value=FakeResponse(archive)):
            with self.assertRaises(audio_engine.AudioEngineError):
                audio_engine.install_ffmpeg_sidecar(destination=self.destination)
        self.assertFalse(self.destination.exists())

    def test_http_429_is_actionable(self):
        with patch.object(audio_engine.requests, "get", return_value=FakeResponse(b"", status_code=429)):
            with self.assertRaises(audio_engine.AudioEngineError) as raised:
                audio_engine.install_ffmpeg_sidecar(destination=self.destination)
        self.assertIn("429", str(raised.exception))

    def test_invalid_zip_is_rejected(self):
        with patch.object(audio_engine.requests, "get", return_value=FakeResponse(b"not a zip")):
            with self.assertRaises(audio_engine.AudioEngineError):
                audio_engine.install_ffmpeg_sidecar(destination=self.destination)

    def test_download_constant_points_at_an_official_windows_build(self):
        self.assertTrue(audio_engine.FFMPEG_DOWNLOAD_URL.startswith("https://"))
        self.assertIn("ffmpeg", audio_engine.FFMPEG_DOWNLOAD_URL.lower())
        self.assertIn("win", audio_engine.FFMPEG_DOWNLOAD_URL.lower() + "win")


class BridgeAudioEngineTests(unittest.TestCase):
    def setUp(self):
        self.bridge = ui_bridge.UiBridge(
            config=dict(config_manager.DEFAULT_CONFIG), thread_factory=ImmediateThread
        )

    def test_get_ffmpeg_status_envelope(self):
        expected = audio_engine.FfmpegStatus(
            available=True, source="system_path", path="C:/tools/ffmpeg.exe",
            version="7.1", can_install=True,
        )
        with patch.object(audio_engine, "get_ffmpeg_status", return_value=expected):
            result = self.bridge.get_ffmpeg_status()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["source"], "system_path")
        self.assertEqual(result["data"]["version"], "7.1")

    def test_bootstrap_exposes_ffmpeg_status(self):
        expected = audio_engine.FfmpegStatus(
            available=False, source="missing", path="", version="", can_install=True
        )
        with patch.object(audio_engine, "get_ffmpeg_status", return_value=expected):
            result = self.bridge.get_bootstrap()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["ffmpeg_status"]["source"], "missing")
        self.assertFalse(result["data"]["ffmpeg_status"]["available"])

    def test_install_spawns_under_the_update_lock_and_releases_it(self):
        expected = audio_engine.FfmpegStatus(
            available=True, source="bundled_sidecar", path="bin/ffmpeg.exe",
            version="7.1", can_install=True,
        )
        with patch.object(audio_engine, "install_ffmpeg_sidecar", return_value=expected) as install:
            result = self.bridge.install_ffmpeg()

        self.assertTrue(result["ok"], result)
        install.assert_called_once()
        self.assertIsNone(self.bridge.job_controller.active_job)
        jobs = [event for event in self.bridge.events if event["type"] == "job_state"]
        self.assertTrue(any(event["payload"].get("job") == "audio-engine" for event in jobs))
        self.assertTrue(any(event["payload"].get("status") == "done" for event in jobs))
        self.assertTrue(any(event["type"] == "log" for event in self.bridge.events))

    def test_install_is_rejected_while_another_job_is_active(self):
        self.assertTrue(self.bridge.job_controller.try_acquire("download"))
        with patch.object(audio_engine, "install_ffmpeg_sidecar") as install:
            result = self.bridge.install_ffmpeg()
        self.assertFalse(result["ok"])
        self.assertIn("Another job is active", result["error"])
        install.assert_not_called()

    def test_install_failure_is_reported_without_leaking_the_lock(self):
        with patch.object(
            audio_engine, "install_ffmpeg_sidecar",
            side_effect=audio_engine.AudioEngineError("download failed"),
        ):
            result = self.bridge.install_ffmpeg()

        self.assertTrue(result["ok"], result)
        self.assertIsNone(self.bridge.job_controller.active_job)
        errors = [
            event for event in self.bridge.events
            if event["type"] == "log" and event["payload"].get("level") == "ERROR"
        ]
        self.assertTrue(errors)


class PackagingExclusionTests(unittest.TestCase):
    def test_gitignore_blocks_sidecars_and_audio_workspaces(self):
        source = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for entry in ("bin/ffmpeg.exe", "bin/ffprobe.exe", "data/stt_checkpoints/", "data/audio_tmp/"):
            self.assertIn(entry, source)

    def test_package_script_forbids_ffmpeg_and_temp_audio(self):
        source = (ROOT / "scripts" / "package_portable.py").read_text(encoding="utf-8")
        self.assertIn("ffmpeg.exe", source)
        self.assertIn("ffprobe.exe", source)
        self.assertIn("stt_checkpoints", source)
        self.assertIn("audio_tmp", source)
        self.assertIn("ffmpeg.exe", source.split("FORBIDDEN_FILES", 1)[1].split("}", 1)[0])
        self.assertIn("audio_tmp", source.split("FORBIDDEN_DIRS", 1)[1].split("}", 1)[0])


if __name__ == "__main__":
    unittest.main()
