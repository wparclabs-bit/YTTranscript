"""Phase C Slice C2 TDD: UiBridge recorder API, events and lifecycle hooks.

No test touches real audio hardware: the RecorderController is built through
the injected recorder factory with a fake backend, a fake clock and a
TemporaryDirectory recordings root.
"""

from __future__ import annotations

import array
import json
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import audio_engine  # noqa: E402
import audio_recorder  # noqa: E402
import config_manager  # noqa: E402
import library_index  # noqa: E402
import meeting_recorder_pipeline  # noqa: E402
import stt_engine  # noqa: E402
import ui_bridge  # noqa: E402
from bridge import recorder_bridge
from audio_recorder import AudioDevice, RecorderController  # noqa: E402


def wait_until(predicate, timeout: float = 5.0, interval: float = 0.01) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return bool(predicate())


def pcm_constant(value: int, frames: int, channels: int = 1) -> bytes:
    return array.array("h", [int(value)] * (frames * channels)).tobytes()


class FakeClock:
    def __init__(self, start: float = 2000.0):
        self.t = float(start)
        self._lock = threading.Lock()

    def monotonic(self) -> float:
        with self._lock:
            return self.t

    def advance(self, seconds: float) -> None:
        with self._lock:
            self.t += float(seconds)


class FakeStream:
    def __init__(self, backend, device_index, channels, rate, format_name, callback):
        self.backend = backend
        self.device_index = device_index
        self.channels = channels
        self.rate = rate
        self.format_name = format_name
        self.callback = callback
        self.closed = False

    def start(self):
        self.backend.calls.append(("stream.start", threading.get_ident()))

    def stop(self):
        pass

    def close(self):
        self.backend.calls.append(("stream.close", threading.get_ident()))
        self.closed = True


class FakeBackend:
    def __init__(self, devices, default_input_index=None, default_output_index=None):
        self._devices = list(devices)
        self._default_in = default_input_index
        self._default_out = default_output_index
        self.calls: list[tuple[str, int]] = []
        self.streams: dict[int, FakeStream] = {}
        self.terminated = False

    def start(self) -> None:
        self.calls.append(("start", threading.get_ident()))

    def enumerate_devices(self):
        self.calls.append(("enumerate_devices", threading.get_ident()))
        return list(self._devices), self._default_in, self._default_out

    def open_stream(self, device_index, channels, rate, format_name, callback):
        self.calls.append(("open_stream", threading.get_ident()))
        stream = FakeStream(self, device_index, channels, rate, format_name, callback)
        self.streams[device_index] = stream
        return stream

    def terminate(self) -> None:
        self.calls.append(("terminate", threading.get_ident()))
        self.terminated = True

    def emit(self, device_index: int, raw: bytes) -> None:
        stream = self.streams[device_index]
        stream.callback(raw, len(raw) // (2 * stream.channels))


def devices() -> list[AudioDevice]:
    return [
        AudioDevice(20, "Mic (test)", "Windows WASAPI", 1, 0, 8000, False),
        AudioDevice(25, "Out (test) [Loopback]", "Windows WASAPI", 1, 0, 8000, True),
    ]


class RecorderBridgeTestCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.recordings = self.root / "recordings"
        self.output = self.root / "Output"
        self.clock = FakeClock()
        self.events: list[tuple[str, dict]] = []
        self.bridges: list[ui_bridge.UiBridge] = []
        self.config = {
            **config_manager.DEFAULT_CONFIG,
            "output_dir": str(self.output),
            "stt_provider": "deepgram",
        }

    def tearDown(self):
        for bridge in self.bridges:
            try:
                bridge.shutdown()
            except Exception:
                pass

    def make_bridge(self) -> ui_bridge.UiBridge:
        backend = FakeBackend(devices(), 20, 21)
        self.backend = backend

        def factory(**callbacks):
            return RecorderController(
                backend=backend,
                recordings_root=self.recordings,
                monotonic_fn=self.clock.monotonic,
                disk_usage_fn=lambda _path: SimpleNamespace(free=10 * 1024 ** 3),
                on_level=callbacks["on_level"],
                on_state=callbacks["on_state"],
            )

        bridge = ui_bridge.UiBridge(
            config=self.config,
            emit=lambda kind, payload: self.events.append((kind, payload)),
            recorder_factory=factory,
            recordings_root=self.recordings,
        )
        self.bridges.append(bridge)
        return bridge

    def kinds(self, kind: str) -> list[dict]:
        return [payload for name, payload in self.events if name == kind]

    def logs(self) -> list[dict]:
        return self.kinds("log")

    def start(self, bridge: ui_bridge.UiBridge, mode: str = "mic_only") -> dict:
        result = bridge.start_recording({"mode": mode})
        self.assertTrue(result["ok"], result)
        return result["data"]

    def write_completed_session(
        self, session_id: str = "rec_done", *, audio: bool = False
    ) -> Path:
        session_dir = self.recordings / session_id
        session_dir.mkdir(parents=True)
        segments: list[dict] = []
        if audio:
            path = session_dir / "mic_000.wav"
            with wave.open(str(path), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(8000)
                handle.writeframes(pcm_constant(5000, 8000))
            segments.append({
                "index": 0,
                "mic": {"file": "mic_000.wav", "frames": 8000,
                        "duration_sec": 1.0, "rms": 0.15, "peak": 0.15,
                        "has_signal": True},
                "system": None,
            })
        manifest = {
            "version": 1,
            "session_id": session_id,
            "status": "completed",
            "mode": "mic_only",
            "started_at": "2026-12-12T09:00:00+00:00",
            "ended_at": "2026-12-12T09:01:00+00:00",
            "active_duration_sec": 1.0,
            "devices": {"mic": {"index": 20, "name": "Mic (test)",
                                "sample_rate": 8000, "channels": 1},
                        "system": None},
            "segments": segments,
            "warnings": [],
        }
        (session_dir / "manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        return session_dir

    def write_crashed_session(self, session_id: str = "rec_crash") -> Path:
        session_dir = self.recordings / session_id
        session_dir.mkdir(parents=True)
        with wave.open(str(session_dir / "mic_000.wav"), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(8000)
            handle.writeframes(pcm_constant(4000, 800))
        manifest = {
            "version": 1,
            "session_id": session_id,
            "status": "recording",
            "mode": "mic_only",
            "started_at": "2026-12-12T10:00:00+00:00",
            "ended_at": None,
            "active_duration_sec": 0.0,
            "devices": {"mic": {"index": 20, "name": "Mic (test)",
                                "sample_rate": 8000, "channels": 1},
                        "system": None},
            "segments": [],
            "warnings": [],
        }
        (session_dir / "manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        return session_dir


class BootstrapAndDevicesTests(RecorderBridgeTestCase):
    def test_bootstrap_includes_recorder_status_and_recovery_banner(self):
        self.write_crashed_session("rec_crash")
        bridge = self.make_bridge()
        result = bridge.get_bootstrap()
        self.assertTrue(result["ok"], result)
        data = result["data"]
        status = data["recorder_status"]
        self.assertEqual(status["state"], "idle")
        self.assertIsNone(status["session_id"])
        self.assertEqual(status["levels"], {"mic": None, "system": None})
        self.assertEqual(status["devices"], {"mic": None, "system": None})
        self.assertEqual(status["recoverable_sessions"][0]["session_id"], "rec_crash")
        self.assertEqual(data["recoverable_sessions"][0]["session_id"], "rec_crash")
        self.assertEqual(status["warnings"], [])
        alias = bridge.get_bootstrap_status()
        self.assertTrue(alias["ok"])
        self.assertEqual(alias["data"]["recorder_status"], status)

    def test_list_audio_devices_uses_the_worker_thread(self):
        bridge = self.make_bridge()
        result = bridge.list_audio_devices()
        self.assertTrue(result["ok"], result)
        listing = result["data"]
        self.assertTrue(listing["available"])
        self.assertEqual([item["index"] for item in listing["mics"]], [20])
        self.assertEqual([item["index"] for item in listing["loopbacks"]], [25])
        self.assertEqual(listing["default_mic_index"], 20)
        self.assertEqual(listing["default_loopback_index"], 25)
        self.assertTrue(listing["loopbacks"][0]["is_default"])
        thread_ids = {ident for _name, ident in self.backend.calls}
        self.assertEqual(len(thread_ids), 1)
        self.assertNotIn(threading.get_ident(), thread_ids)


class RecordingLifecycleTests(RecorderBridgeTestCase):
    def test_start_pause_resume_stop_emits_state_and_level_events(self):
        bridge = self.make_bridge()
        status = self.start(bridge)
        self.assertEqual(status["state"], "recording")
        session_id = status["session_id"]
        self.assertTrue(session_id)
        self.assertEqual(status["mode"], "mic_only")
        self.assertEqual(status["devices"]["mic"]["index"], 20)

        self.backend.emit(20, pcm_constant(16384, 8000))
        self.assertTrue(wait_until(lambda: bridge.get_recorder_status()[
            "data"]["tracks"]["mic"]["frames_written"] >= 8000))
        self.assertTrue(wait_until(lambda: any(
            level["mic"] is not None for level in self.kinds("recorder_level"))))

        self.clock.advance(0.5)
        paused = bridge.pause_recording()
        self.assertTrue(paused["ok"], paused)
        self.assertEqual(paused["data"]["state"], "paused")
        resumed = bridge.resume_recording()
        self.assertTrue(resumed["ok"], resumed)
        self.assertEqual(resumed["data"]["state"], "recording")
        self.clock.advance(0.5)
        stopped = bridge.stop_recording()
        self.assertTrue(stopped["ok"], stopped)
        self.assertEqual(stopped["data"]["state"], "stopped")
        self.assertEqual(stopped["data"]["manifest_status"], "completed")
        self.assertGreaterEqual(stopped["data"]["active_duration_sec"], 1.0)
        self.assertEqual(stopped["data"]["segments"], 2)  # rotation on pause

        states = [payload["state"] for payload in self.kinds("recorder_state")]
        for expected in ("recording", "paused", "stopped"):
            self.assertIn(expected, states)
        level = self.kinds("recorder_level")[0]
        self.assertEqual(level["session_id"], session_id)
        self.assertNotIn("monotonic", level)
        self.assertGreater(level["mic"]["peak"], 0.3)
        self.assertFalse(any(
            payload.get("scope") == "recorder" and payload.get("level") == "recorder_level"
            for payload in self.logs()))
        messages = [payload["message"] for payload in self.logs()
                    if payload.get("scope") == "recorder"]
        self.assertIn("Recording started", messages)
        self.assertIn("Recording paused", messages)
        self.assertIn("Recording resumed", messages)
        self.assertTrue(any(
            "not started automatically" in message for message in messages))
        # A paused session finalizes into one complete session directory.
        manifest = json.loads(
            (self.recordings / session_id / "manifest.json").read_text("utf-8"))
        self.assertEqual(manifest["status"], "completed")

    def test_state_events_are_deduplicated_across_ticks(self):
        bridge = self.make_bridge()
        self.start(bridge)
        time.sleep(0.3)
        states = self.kinds("recorder_state")
        self.assertLessEqual(len(states), 4, states)
        self.assertEqual(states[-1]["state"], "recording")
        bridge.stop_recording()

    def test_audio_test_mode_and_stop(self):
        bridge = self.make_bridge()
        started = bridge.start_audio_test(
            {"duration_sec": 1.0, "mode": "mic_only"})
        self.assertTrue(started["ok"], started)
        self.assertEqual(started["data"]["state"], "testing")
        self.backend.emit(20, pcm_constant(12000, 800))
        stopped = bridge.stop_audio_test()
        self.assertTrue(stopped["ok"], stopped)
        self.assertEqual(stopped["data"]["state"], "idle")
        sessions = bridge.list_recording_sessions()
        self.assertEqual(sessions["data"]["sessions"], [])
        self.assertTrue(bridge.get_recorder_status()["ok"])

    def test_audio_test_duration_above_ten_seconds_is_not_clamped_to_ten(self):
        bridge = self.make_bridge()
        started = bridge.start_audio_test(
            {"duration_sec": 20.0, "mode": "mic_only", "mic_device_index": 20})
        self.assertTrue(started["ok"], started)
        self.assertEqual(started["data"]["state"], "testing")
        self.clock.advance(15.0)
        self.backend.emit(20, pcm_constant(12000, 800))
        time.sleep(0.3)
        self.assertEqual(
            bridge.get_recorder_status()["data"]["state"], "testing",
            "a 20s test must still be running at 15s (not clamped to 10s)")
        self.clock.advance(5.5)
        self.backend.emit(20, pcm_constant(12000, 800))
        self.assertTrue(wait_until(
            lambda: bridge.get_recorder_status()["data"]["state"] == "idle"))
        bridge.stop_audio_test()

    def test_audio_test_status_reports_resolved_system_device(self):
        bridge = self.make_bridge()
        started = bridge.start_audio_test({
            "duration_sec": 5.0,
            "mode": "system_only",
            "loopback_device_index": None,
        })
        self.assertTrue(started["ok"], started)
        system = started["data"]["devices"]["system"]
        self.assertIsNotNone(system, started["data"])
        self.assertEqual(system["index"], 25)
        self.assertEqual(system["name"], "Out (test) [Loopback]")
        stopped = bridge.stop_audio_test()
        self.assertTrue(stopped["ok"], stopped)

    def test_cancel_active_job_never_stops_a_live_recording(self):
        bridge = self.make_bridge()
        status = self.start(bridge, mode="dual")
        cancelled = bridge.cancel_active_job()
        self.assertTrue(cancelled["ok"])
        after = bridge.get_recorder_status()["data"]
        self.assertEqual(after["state"], "recording")
        self.assertEqual(after["session_id"], status["session_id"])

    def test_shutdown_recorder_finalizes_an_active_recording(self):
        bridge = self.make_bridge()
        status = self.start(bridge)
        self.backend.emit(20, pcm_constant(5000, 8000))
        self.assertTrue(wait_until(lambda: bridge.get_recorder_status()[
            "data"]["tracks"]["mic"]["frames_written"] >= 8000))
        result = bridge.shutdown_recorder()
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["data"]["stopped"])
        after = result["data"]["status"]
        self.assertEqual(after["state"], "stopped")
        self.assertEqual(after["manifest_status"], "completed")
        self.assertFalse(after["worker_alive"])
        manifest_path = self.recordings / status["session_id"] / "manifest.json"
        on_disk = json.loads(manifest_path.read_text("utf-8"))
        self.assertEqual(on_disk["status"], "completed")
        with wave.open(str(self.recordings / status["session_id"] / "mic_000.wav"),
                       "rb") as handle:
            self.assertEqual(handle.getnframes(), 8000)


class RecoveryAndDeleteTests(RecorderBridgeTestCase):
    def test_recover_recording_session_reports_a_summary(self):
        self.write_crashed_session("rec_crash")
        bridge = self.make_bridge()
        result = bridge.recover_recording_session("rec_crash")
        self.assertTrue(result["ok"], result)
        session = result["data"]["session"]
        self.assertEqual(session["session_id"], "rec_crash")
        self.assertEqual(session["status"], "recovered")
        self.assertEqual(session["segments"], 1)
        self.assertEqual(session["active_duration_sec"], 0.1)
        self.assertEqual(result["data"]["recoverable_sessions"], [])
        missing = bridge.recover_recording_session("rec_missing")
        self.assertFalse(missing["ok"])
        traversal = bridge.recover_recording_session("../escape")
        self.assertFalse(traversal["ok"])

    def test_delete_recording_session_guards_the_active_session(self):
        bridge = self.make_bridge()
        status = self.start(bridge)
        blocked = bridge.delete_recording_session(status["session_id"])
        self.assertFalse(blocked["ok"])
        self.assertIn("Stop the active recording", blocked["error"])
        bridge.stop_recording()
        removed = bridge.delete_recording_session(status["session_id"])
        self.assertTrue(removed["ok"], removed)
        self.assertFalse((self.recordings / status["session_id"]).exists())
        again = bridge.delete_recording_session(status["session_id"])
        self.assertFalse(again["ok"])

    def test_list_recording_sessions_returns_compact_summaries(self):
        self.write_completed_session("rec_done")
        self.write_crashed_session("rec_crash")
        bridge = self.make_bridge()
        result = bridge.list_recording_sessions()
        self.assertTrue(result["ok"], result)
        sessions = {item["session_id"]: item for item in result["data"]["sessions"]}
        self.assertEqual(set(sessions), {"rec_done", "rec_crash"})
        self.assertEqual(sessions["rec_done"]["status"], "completed")
        self.assertEqual(sessions["rec_done"]["mode"], "mic_only")
        self.assertEqual(sessions["rec_done"]["segments"], 0)
        self.assertEqual(sessions["rec_crash"]["status"], "recording")


class TranscribeBridgeTests(RecorderBridgeTestCase):
    def test_transcribe_rejects_payload_without_session_id(self):
        bridge = self.make_bridge()
        self.assertFalse(bridge.transcribe_recording_session("nope")["ok"])
        missing = bridge.transcribe_recording_session({})
        self.assertFalse(missing["ok"])
        self.assertIn("session_id", missing["error"])

    def test_transcribe_refuses_while_the_session_is_still_active(self):
        bridge = self.make_bridge()
        status = self.start(bridge)
        result = bridge.transcribe_recording_session(
            {"session_id": status["session_id"]})
        self.assertFalse(result["ok"])
        self.assertIn("Stop the recording", result["error"])
        self.assertIsNone(bridge.job_controller.active_job)
        bridge.stop_recording()

    def test_start_recording_refuses_while_a_media_job_is_active(self):
        bridge = self.make_bridge()
        self.assertTrue(bridge.job_controller.try_acquire("media"))
        try:
            result = bridge.start_recording({"mode": "mic_only"})
        finally:
            bridge.job_controller.release("media")
        self.assertFalse(result["ok"])
        self.assertIn("media/transcription job", result["error"])

    def test_transcribe_runs_under_the_media_lock_and_releases_it(self):
        self.write_completed_session("rec_done")
        bridge = self.make_bridge()
        transcript = self.output / "_Meetings" / "day" / "Transcript" / "T.md"
        transcript.parent.mkdir(parents=True)
        transcript.write_text("# T\n", encoding="utf-8")
        release = threading.Event()
        started = threading.Event()
        calls: list[dict] = []

        def fake_pipeline(session_id, config, **kwargs):
            calls.append({"session_id": session_id, "config": config, **kwargs})
            started.set()
            release.wait(5)
            kwargs["progress_cb"]("Stitching microphone…")
            kwargs["progress_cb"]("Transcribing microphone…")
            kwargs["log_cb"]("[WARN] a safe warning")
            return meeting_recorder_pipeline.RecordingPipelineResult(
                ok=True,
                transcript_path=transcript,
                document_dir=transcript.parent.parent,
                provider="deepgram",
                model="nova-3",
                message="Transcript saved.",
            )

        with patch.object(recorder_bridge, "run_recording_pipeline", side_effect=fake_pipeline):
            result = bridge.transcribe_recording_session({
                "session_id": "rec_done",
                "title": "Weekly Sync",
                "participants": "Pak Vincent",
                "auto_summarize": "false",
                "delete_recording_after": "true",
            })
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["data"]["session_id"], "rec_done")
            self.assertTrue(started.wait(5))
            self.assertEqual(bridge.job_controller.active_job, "media")
            second = bridge.transcribe_recording_session(
                {"session_id": "rec_done"})
            self.assertFalse(second["ok"])
            self.assertIn("Another job is active", second["error"])
            release.set()
            self.assertTrue(wait_until(
                lambda: bridge.job_controller.active_job is None))

        self.assertEqual(len(calls), 1)
        call = calls[0]
        self.assertEqual(call["session_id"], "rec_done")
        self.assertEqual(call["title"], "Weekly Sync")
        self.assertEqual(call["participants"], "Pak Vincent")
        self.assertFalse(call["auto_summarize"])   # JS string coerced
        self.assertTrue(call["delete_recording_after"])
        self.assertEqual(Path(call["recordings_root"]), self.recordings)
        self.assertIs(call["cancel_event"], bridge._cancel_event)
        stages = [payload.get("stage") for payload in self.kinds("job_state")
                  if payload.get("job") == "recorder"]
        self.assertIn("transcribing", stages)
        self.assertEqual(stages[-1], "done")
        self.assertTrue(any(
            payload.get("message") == "[WARN] a safe warning"
            and payload.get("scope") == "recorder"
            for payload in self.logs()))
        allowed = {"INFO", "OK", "WARN", "ERROR", "STT", "AI"}
        recorder_logs = [
            payload for payload in self.logs()
            if payload.get("scope") == "recorder"
        ]
        self.assertTrue(recorder_logs)
        self.assertTrue(
            all(payload["level"] in allowed for payload in recorder_logs),
            recorder_logs)
        self.assertTrue(any(
            payload["message"].startswith("Stitching")
            and payload["level"] == "INFO"
            for payload in recorder_logs), recorder_logs)
        self.assertTrue(any(
            payload["message"].startswith("Transcribing")
            and payload["level"] == "STT"
            for payload in recorder_logs), recorder_logs)
        self.assertTrue(any(
            payload.get("reason") == "recorder" for payload in self.kinds("library_updated")))

    def test_transcribe_end_to_end_with_the_real_pipeline(self):
        self.write_completed_session("rec_done", audio=True)
        bridge = self.make_bridge()
        calls: list[dict] = []

        def fake_stt(chunks, **kwargs):
            calls.append({"chunks": list(chunks), **kwargs})
            return stt_engine.SttResult(
                provider="deepgram",
                model="nova-3",
                segments=[stt_engine.TranscriptSegment(0.0, 1.0, "Speaker 1", "Halo")],
                markdown="",
                duration_sec=1.0,
                chunks_completed=1,
                chunks_total=1,
            )

        audio_tmp = self.root / "audio_tmp"
        audio_tmp.mkdir()
        ffmpeg_missing = audio_engine.FfmpegStatus(False, "missing", "", "", True)
        with patch.object(audio_engine, "AUDIO_TMP_DIR", audio_tmp), \
                patch.object(audio_engine, "get_ffmpeg_status",
                             return_value=ffmpeg_missing), \
                patch.object(stt_engine, "resolve_stt_key",
                             return_value=("test-key", "configured", False)), \
                patch.object(stt_engine, "transcribe_chunks", side_effect=fake_stt):
            result = bridge.transcribe_recording_session({
                "session_id": "rec_done",
                "title": "E2E Sync",
                "auto_summarize": False,
            })
            self.assertTrue(result["ok"], result)
            self.assertTrue(wait_until(
                lambda: bridge.job_controller.active_job is None))
        self.assertEqual(len(calls), 1)
        library = library_index.scan_library(self.config)
        self.assertEqual(library["count"], 1, library)
        transcript = Path(library["items"][0]["transcript_path"])
        self.assertTrue(transcript.is_file())
        self.assertIn("**[You]**: Halo", transcript.read_text("utf-8"))
        self.assertEqual(
            [payload.get("stage") for payload in self.kinds("job_state")
             if payload.get("job") == "recorder"][-1], "done")
        self.assertFalse(audio_tmp.joinpath("rec-rec_done").exists())

    def test_transcribe_pipeline_failure_is_logged_and_unlocks(self):
        self.write_completed_session("rec_done")
        bridge = self.make_bridge()

        def boom(*args, **kwargs):
            raise meeting_recorder_pipeline.RecordingPipelineError("no readable audio")

        with patch.object(recorder_bridge, "run_recording_pipeline", side_effect=boom):
            result = bridge.transcribe_recording_session(
                {"session_id": "rec_done"})
            self.assertTrue(result["ok"], result)
            self.assertTrue(wait_until(
                lambda: bridge.job_controller.active_job is None))
        final = [payload for payload in self.kinds("job_state")
                 if payload.get("job") == "recorder"][-1]
        self.assertEqual(final["status"], "error")
        self.assertTrue(any(
            payload.get("level") == "ERROR" and "no readable audio" in payload.get("message", "")
            for payload in self.logs()))

    def test_cancel_active_job_cancels_the_post_recording_transcription(self):
        self.write_completed_session("rec_done")
        bridge = self.make_bridge()
        release = threading.Event()

        def fake_pipeline(session_id, config, **kwargs):
            kwargs["progress_cb"]("Transcribing microphone…")
            release.wait(5)
            return meeting_recorder_pipeline.RecordingPipelineResult(
                ok=False, cancelled=True, message="Cancelled; recording kept.")

        with patch.object(recorder_bridge, "run_recording_pipeline", side_effect=fake_pipeline):
            self.assertTrue(bridge.transcribe_recording_session(
                {"session_id": "rec_done"})["ok"])
            self.assertTrue(wait_until(
                lambda: bridge.job_controller.active_job == "media"))
            bridge.cancel_active_job()
            self.assertTrue(bridge._cancel_event.is_set())
            release.set()
            self.assertTrue(wait_until(
                lambda: bridge.job_controller.active_job is None))
        final = [payload for payload in self.kinds("job_state")
                 if payload.get("job") == "recorder"][-1]
        self.assertEqual(final["status"], "cancelled")


class AuditC2HardeningTests(RecorderBridgeTestCase):
    def test_recoverable_sessions_exclude_the_live_recording(self):
        self.write_crashed_session("rec_abandoned")
        bridge = self.make_bridge()
        status = self.start(bridge)
        self.assertIn("session_id", status)
        ids = [
            item["session_id"]
            for item in bridge.get_recorder_status()["data"]["recoverable_sessions"]
        ]
        self.assertEqual(ids, ["rec_abandoned"])
        bridge.pause_recording()
        ids = [
            item["session_id"]
            for item in bridge.get_recorder_status()["data"]["recoverable_sessions"]
        ]
        self.assertEqual(ids, ["rec_abandoned"])
        bridge.resume_recording()
        self.assertEqual(
            bridge.recorder.scan_recoverable_sessions()[0]["session_id"],
            "rec_abandoned")
        bridge.stop_recording()
        ids = [
            item["session_id"]
            for item in bridge.get_recorder_status()["data"]["recoverable_sessions"]
        ]
        self.assertEqual(ids, ["rec_abandoned"])

    def test_recover_and_delete_reject_the_live_session(self):
        bridge = self.make_bridge()
        status = self.start(bridge)
        session_id = status["session_id"]
        for action in (bridge.recover_recording_session,
                       bridge.delete_recording_session):
            blocked = action(session_id)
            self.assertFalse(blocked["ok"], action)
            self.assertIn("active recording", blocked["error"].lower())
        bridge.pause_recording()
        for action in (bridge.recover_recording_session,
                       bridge.delete_recording_session):
            blocked = action(session_id)
            self.assertFalse(blocked["ok"], action)
            self.assertIn("active recording", blocked["error"].lower())
        bridge.stop_recording()

    def test_recover_and_delete_reject_a_session_under_transcription(self):
        self.write_completed_session("rec_done", audio=True)
        bridge = self.make_bridge()
        release = threading.Event()
        started = threading.Event()

        def fake_pipeline(session_id, config, **kwargs):
            started.set()
            release.wait(5)
            return meeting_recorder_pipeline.RecordingPipelineResult(
                ok=True, message="Transcript saved.")

        with patch.object(recorder_bridge, "run_recording_pipeline",
                          side_effect=fake_pipeline):
            self.assertTrue(bridge.transcribe_recording_session(
                {"session_id": "rec_done"})["ok"])
            self.assertTrue(started.wait(5))
            for action in (bridge.recover_recording_session,
                           bridge.delete_recording_session):
                blocked = action("rec_done")
                self.assertFalse(blocked["ok"], action)
                self.assertIn("transcrib", blocked["error"].lower())
            release.set()
            self.assertTrue(wait_until(
                lambda: bridge.job_controller.active_job is None))
        removed = bridge.delete_recording_session("rec_done")
        self.assertTrue(removed["ok"], removed)

    def test_state_heartbeat_never_scans_the_disk(self):
        bridge = self.make_bridge()
        snapshot = {
            "state": "recording",
            "session_id": "rec_live",
            "mode": "mic_only",
            "active_duration_sec": 1.0,
            "levels": {"mic": None, "system": None},
            "tracks": {},
            "mic_silent_warning": False,
            "disk_warning": False,
            "disk_free_bytes": 1,
            "error": None,
            "backend_available": True,
            "worker_alive": True,
            "manifest": {
                "status": "recording", "segments": [],
                "devices": {}, "warnings": [],
            },
        }
        clock_values = iter([100.0, 100.5, 101.6])
        with patch.object(
            bridge.recorder, "scan_recoverable_sessions",
            side_effect=AssertionError("disk scan during heartbeat"),
        ), patch.object(
            ui_bridge.time, "monotonic",
            side_effect=lambda: next(clock_values),
        ):
            bridge._on_recorder_state(dict(snapshot, active_duration_sec=1.0))
            bridge._on_recorder_state(dict(snapshot, active_duration_sec=1.5))
            bridge._on_recorder_state(dict(snapshot, active_duration_sec=2.1))
        states = self.kinds("recorder_state")
        self.assertEqual(len(states), 2)  # transition + 1 Hz heartbeat
        self.assertEqual(states[-1]["state"], "recording")

    def test_session_summary_reports_size_signals_and_metadata(self):
        self.write_completed_session("rec_done", audio=True)
        bridge = self.make_bridge()
        summary = bridge.list_recording_sessions()["data"]["sessions"][0]
        self.assertGreater(summary["size_bytes"], 0)
        self.assertTrue(summary["has_mic_signal"])
        self.assertFalse(summary["has_system_signal"])
        self.assertIsNone(summary["transcribed_at"])
        self.assertIsNone(summary["output_dir"])
        output_dir = str(self.output / "_Meetings" / "2026-12-12_Weekly Sync")
        audio_recorder.update_session_manifest(
            "rec_done",
            {"transcribed_at": "2026-12-12T09:06:00+00:00", "output_dir": output_dir},
            self.recordings,
        )
        summary = bridge.list_recording_sessions()["data"]["sessions"][0]
        self.assertEqual(summary["transcribed_at"], "2026-12-12T09:06:00+00:00")
        self.assertEqual(summary["output_dir"], output_dir)
        self.write_crashed_session("rec_crash")
        recoverable = bridge.get_recorder_status()["data"]["recoverable_sessions"]
        self.assertEqual([item["session_id"] for item in recoverable], ["rec_crash"])
        self.assertIn("size_bytes", recoverable[0])
        self.assertTrue(recoverable[0]["has_mic_signal"])


class WindowClosingHookTests(RecorderBridgeTestCase):
    def test_create_window_registers_a_graceful_recorder_shutdown(self):
        import web_app

        class ClosingEvent:
            def __init__(self):
                self.handlers = []

            def __iadd__(self, handler):
                self.handlers.append(handler)
                return self

        class FakeWindow:
            def __init__(self):
                self.events = SimpleNamespace(closing=ClosingEvent())

        fake_window = FakeWindow()
        calls: list[bool] = []
        bridge = self.make_bridge()
        bridge.shutdown_recorder = lambda: calls.append(True) or {"ok": True}
        fake_webview = SimpleNamespace(
            create_window=lambda *args, **kwargs: fake_window)
        with patch.dict(sys.modules, {"webview": fake_webview}):
            window = web_app.create_window(bridge, html="<html></html>")
        self.assertIs(window, fake_window)
        self.assertEqual(len(fake_window.events.closing.handlers), 1)
        fake_window.events.closing.handlers[0]()
        self.assertEqual(calls, [True])


if __name__ == "__main__":
    unittest.main()
