"""Phase C Slice C1 TDD: live WASAPI recorder core (100% offline/fake).

No test opens real audio hardware, touches the DPAPI vault, or writes into
the repo ``data/`` tree: the backend is an injectable fake, the clock is
advanced manually, and recordings live in a TemporaryDirectory.
"""

from __future__ import annotations

import array
import contextlib
import json
import struct
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import audio_recorder  # noqa: E402
from audio_recorder import AudioDevice, RecorderController, RecorderError  # noqa: E402


def pcm_constant(value: int, frames: int, channels: int = 1) -> bytes:
    return array.array("h", [int(value)] * (frames * channels)).tobytes()


def pcm_float(value: float, frames: int, channels: int = 1) -> bytes:
    return struct.pack("<" + "f" * (frames * channels), *([float(value)] * (frames * channels)))


class FakeClock:
    def __init__(self, start: float = 1000.0):
        self.t = float(start)
        self._lock = threading.RLock()

    def monotonic(self) -> float:
        with self._lock:
            return self.t

    def advance(self, seconds: float) -> None:
        with self._lock:
            self.t += float(seconds)

    @contextlib.contextmanager
    def hold(self):
        """Keep the worker from observing a time jump before a packet is queued.

        Deterministic gap tests advance the clock and deliver audio inside this
        hold, so the drain always sees the packet as pending against the new
        wall clock instead of racing the worker's 10 ms poll.
        """
        with self._lock:
            yield


class FakeStream:
    def __init__(self, backend, device_index, channels, rate, format_name, callback):
        self.backend = backend
        self.device_index = device_index
        self.channels = channels
        self.rate = rate
        self.format_name = format_name
        self.callback = callback
        self.started = False
        self.closed = False
        self.stopped = False

    def start(self):
        self.backend.calls.append(("stream.start", threading.get_ident()))
        self.started = True

    def stop(self):
        self.backend.calls.append(("stream.stop", threading.get_ident()))
        self.stopped = True

    def close(self):
        self.backend.calls.append(("stream.close", threading.get_ident()))
        self.closed = True
        self.started = False


class FakeBackend:
    """Injectable backend recording every call + thread ident."""

    def __init__(self, devices, default_input_index=None, default_output_index=None,
                 *, reject_int16_for=(), start_error=None, fail_devices=()):
        self._devices = list(devices)
        self._default_in = default_input_index
        self._default_out = default_output_index
        self._reject_int16 = set(reject_int16_for)
        self._start_error = start_error
        self.fail_devices = set(fail_devices)
        self.calls: list[tuple[str, int]] = []
        self.open_calls: list[dict] = []
        self.streams: dict[int, FakeStream] = {}
        self.all_streams: list[FakeStream] = []
        self.terminated = False

    def _record(self, method: str) -> None:
        self.calls.append((method, threading.get_ident()))

    def start(self) -> None:
        self._record("start")
        if self._start_error is not None:
            raise self._start_error

    def enumerate_devices(self):
        self._record("enumerate_devices")
        return list(self._devices), self._default_in, self._default_out

    def open_stream(self, device_index, channels, rate, format_name, callback):
        self._record("open_stream")
        self.open_calls.append({
            "device_index": device_index, "channels": channels,
            "rate": rate, "format_name": format_name,
            "thread": threading.get_ident(),
        })
        if device_index in self.fail_devices:
            raise OSError(-9999, f"device {device_index} unavailable")
        if format_name == "paInt16" and device_index in self._reject_int16:
            raise OSError(-9996, "Invalid device")
        stream = FakeStream(self, device_index, channels, rate, format_name, callback)
        self.streams[device_index] = stream
        self.all_streams.append(stream)
        return stream

    def terminate(self) -> None:
        self._record("terminate")
        self.terminated = True

    def emit(self, device_index: int, raw: bytes, frames: int | None = None) -> None:
        stream = self.streams[device_index]
        if frames is None:
            width = 4 if stream.format_name == "paFloat32" else 2
            frames = len(raw) // (width * stream.channels)
        stream.callback(raw, frames)


def wasapi_devices():
    return [
        AudioDevice(1, "Microphone (Anker PowerConf C200)", "MME", 2, 0, 44100, False),
        AudioDevice(4, "FxSound Speakers (FxSound Audio Enhancer)", "MME", 0, 2, 44100, False),
        AudioDevice(20, "Microphone (Anker PowerConf C200)", "Windows WASAPI", 2, 0, 48000, False),
        AudioDevice(22, "Headphone (Realtek(R) Audio) [Loopback]", "Windows WASAPI", 6, 0, 48000, True),
        AudioDevice(25, "FxSound Speakers (FxSound Audio Enhancer) [Loopback]", "Windows WASAPI", 2, 0, 48000, True),
    ]


def small_devices():
    """8 kHz mono devices keep frame arithmetic tiny and exact."""
    return [
        AudioDevice(20, "Mic (test)", "Windows WASAPI", 1, 0, 8000, False),
        AudioDevice(25, "Out (test) [Loopback]", "Windows WASAPI", 1, 0, 8000, True),
    ]


def wait_until(predicate, timeout: float = 5.0, interval: float = 0.005) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return bool(predicate())


class RecorderTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "recordings"
        self.clock = FakeClock()
        self.levels: list[dict] = []
        self.free_bytes = 10 * 1024 ** 3
        self._controllers: list[RecorderController] = []

    def tearDown(self):
        for controller in self._controllers:
            try:
                controller.shutdown(timeout_sec=2.0)
            except Exception:
                pass

    def make_controller(self, backend, **kwargs) -> RecorderController:
        kwargs.setdefault("recordings_root", self.root)
        kwargs.setdefault("monotonic_fn", self.clock.monotonic)
        kwargs.setdefault("disk_usage_fn", lambda _p: type("U", (), {"free": self.free_bytes})())
        kwargs.setdefault("on_level", self.levels.append)
        controller = RecorderController(backend=backend, **kwargs)
        self._controllers.append(controller)
        return controller

    def read_wav(self, path: Path):
        with wave.open(str(path), "rb") as handle:
            params = handle.getparams()
            raw = handle.readframes(handle.getnframes())
        samples = array.array("h")
        samples.frombytes(raw[: len(raw) - (len(raw) % 2)])
        return params, samples


class DeviceSelectionTests(RecorderTestCase):
    def test_enumeration_selects_wasapi_twin_of_default_output(self):
        backend = FakeBackend(wasapi_devices(), default_input_index=1, default_output_index=4)
        controller = self.make_controller(backend)
        listing = controller.list_audio_devices()
        self.assertTrue(listing["available"], listing)
        mic_indexes = [d["index"] for d in listing["mics"]]
        loopback_indexes = [d["index"] for d in listing["loopbacks"]]
        self.assertEqual(mic_indexes, [20])          # WASAPI twin, not the MME default (1)
        self.assertEqual(loopback_indexes, [22, 25])
        self.assertEqual(listing["default_mic_index"], 20)
        self.assertEqual(listing["default_loopback_index"], 25)  # FxSound twin, not first loopback (22)
        self.assertTrue(listing["mics"][0]["is_default"])
        self.assertTrue(listing["loopbacks"][1]["is_default"])
        self.assertEqual(listing["mics"][0]["sample_rate"], 48000)

    def test_backend_unavailable_is_graceful(self):
        backend = FakeBackend([], start_error=ImportError("no pyaudiowpatch"))
        controller = self.make_controller(backend)
        listing = controller.list_audio_devices()
        self.assertFalse(listing["available"])
        self.assertEqual(listing["mics"], [])
        self.assertEqual(listing["loopbacks"], [])
        with self.assertRaises(RecorderError):
            controller.start_recording(mode="mic_only")

    def test_all_backend_calls_run_on_worker_thread(self):
        backend = FakeBackend(small_devices(), default_input_index=20, default_output_index=21)
        controller = self.make_controller(backend)
        controller.list_audio_devices()
        controller.start_recording(mode="mic_only")
        backend.emit(20, pcm_constant(1000, 8000))
        controller.stop_recording()
        idents = {ident for _method, ident in backend.calls}
        self.assertEqual(len(idents), 1, backend.calls)
        self.assertNotIn(threading.get_ident(), idents)


class CaptureTests(RecorderTestCase):
    def test_native_multichannel_open(self):
        devices = [
            AudioDevice(30, "HandsFree (test)", "Windows WASAPI", 1, 0, 16000, False),
            AudioDevice(31, "Surround Out (test) [Loopback]", "Windows WASAPI", 6, 0, 48000, True),
        ]
        backend = FakeBackend(devices, default_input_index=30, default_output_index=32)
        controller = self.make_controller(backend)
        controller.start_recording(mode="dual")
        opened = {call["device_index"]: call for call in backend.open_calls}
        self.assertEqual(opened[30]["channels"], 1)
        self.assertEqual(opened[30]["rate"], 16000)
        self.assertEqual(opened[31]["channels"], 6)
        self.assertEqual(opened[31]["rate"], 48000)
        controller.stop_recording()

    def test_float32_fallback_converts_to_int16(self):
        backend = FakeBackend(small_devices(), 20, 21, reject_int16_for={20})
        controller = self.make_controller(backend)
        manifest = None
        controller.start_recording(mode="mic_only")
        mic_open = [c for c in backend.open_calls if c["device_index"] == 20]
        self.assertEqual(mic_open[-1]["format_name"], "paFloat32")
        backend.emit(20, pcm_float(0.5, 8000))
        self.clock.advance(1.0)
        manifest = controller.stop_recording()
        session_dir = self.root / manifest["session_id"]
        _params, samples = self.read_wav(session_dir / "mic_000.wav")
        self.assertTrue(samples)
        self.assertGreater(max(abs(int(s)) for s in samples), 10000)

    def test_loopback_idle_stall_padded_to_timeline(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        controller.start_recording(mode="dual")
        self.clock.advance(2.0)
        backend.emit(20, pcm_constant(8000, 16000))   # mic: 2 s of audio
        self.assertTrue(wait_until(
            lambda: controller.get_status()["tracks"]["mic"]["frames_written"] >= 16000))
        self.clock.advance(1.0)
        backend.emit(25, pcm_constant(9000, 8000))    # loopback: 1 s, arrives at t=3s
        backend.emit(20, pcm_constant(8000, 8000))
        manifest = controller.stop_recording()
        session_dir = self.root / manifest["session_id"]
        _p, mic_samples = self.read_wav(session_dir / "mic_000.wav")
        _p, sys_samples = self.read_wav(session_dir / "sys_000.wav")
        self.assertEqual(len(mic_samples), 24000)
        self.assertEqual(len(sys_samples), 24000)      # padded to the 3 s timeline
        self.assertTrue(all(s == 0 for s in sys_samples[:16000]))  # 2 s stall padded silent
        self.assertTrue(all(s == 9000 for s in sys_samples[16000:]))

    def test_fully_silent_loopback_is_valid_wav_without_signal(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        controller.start_recording(mode="dual")
        self.clock.advance(2.0)
        backend.emit(20, pcm_constant(8000, 16000))
        manifest = controller.stop_recording()
        session_dir = self.root / manifest["session_id"]
        params, samples = self.read_wav(session_dir / "sys_000.wav")
        self.assertEqual(params.nframes, 16000)
        self.assertTrue(all(s == 0 for s in samples))
        segment = manifest["segments"][0]
        self.assertFalse(segment["system"]["has_signal"])
        self.assertTrue(segment["mic"]["has_signal"])

    def test_gap_silence_is_written_before_the_packet_that_follows_it(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        controller.start_recording(mode="mic_only")
        with self.clock.hold():
            self.clock.advance(0.5)
            backend.emit(20, pcm_constant(5000, 4000))   # [0.0, 0.5)
        self.assertTrue(wait_until(
            lambda: controller.get_status()["tracks"]["mic"]["frames_written"] >= 4000))
        # A 1 s idle gap, then a 0.5 s packet delivered right before Stop: both
        # may share one drain, but the 1 s of silence must precede the audio.
        with self.clock.hold():
            self.clock.advance(1.0)
            backend.emit(20, pcm_constant(9000, 4000))   # [1.5, 2.0)
        manifest = controller.stop_recording()
        _params, samples = self.read_wav(
            self.root / manifest["session_id"] / "mic_000.wav")
        self.assertEqual(len(samples), 12000)
        self.assertTrue(all(s == 5000 for s in samples[:4000]))
        self.assertTrue(all(s == 0 for s in samples[4000:8000]))
        self.assertTrue(all(s == 9000 for s in samples[8000:]))

    def test_sub_200ms_boundaries_pad_both_tracks_to_the_timeline(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        controller.start_recording(mode="dual")
        with self.clock.hold():
            self.clock.advance(0.1004)                  # 803 frames at 8 kHz
            backend.emit(20, pcm_constant(5000, 800))
        controller.pause_recording()
        controller.resume_recording()
        with self.clock.hold():
            self.clock.advance(0.1004)
            backend.emit(20, pcm_constant(5000, 800))
        manifest = controller.stop_recording()
        self.assertEqual([s["index"] for s in manifest["segments"]], [0, 1])
        session_dir = self.root / manifest["session_id"]
        totals = {"mic": 0, "system": 0}
        for segment in manifest["segments"]:
            for name in ("mic", "system"):
                self.assertEqual(segment[name]["frames"], 803)
                params, _samples = self.read_wav(session_dir / segment[name]["file"])
                self.assertEqual(params.nframes, 803)
                totals[name] += params.nframes
        self.assertEqual(totals, {"mic": 1606, "system": 1606})
        self.assertEqual(int(0.2008 * 8000), 1606)

    def test_stop_after_pause_does_not_duplicate_the_closed_segment(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        controller.start_recording(mode="mic_only")
        with self.clock.hold():
            self.clock.advance(1.0)
            backend.emit(20, pcm_constant(5000, 8000))
        self.assertTrue(wait_until(
            lambda: controller.get_status()["tracks"]["mic"]["frames_written"] >= 8000))
        controller.pause_recording()
        manifest = controller.stop_recording()
        self.assertEqual(manifest["status"], "completed")
        self.assertEqual(len(manifest["segments"]), 1)
        params, _samples = self.read_wav(
            self.root / manifest["session_id"] / "mic_000.wav")
        self.assertEqual(params.nframes, 8000)

    def test_second_stream_failure_closes_the_first_stream(self):
        backend = FakeBackend(small_devices(), 20, 21, fail_devices={25})
        controller = self.make_controller(backend)
        with self.assertRaises(RecorderError):
            controller.start_recording(mode="dual")
        self.assertTrue(backend.all_streams, backend.open_calls)
        self.assertTrue(all(stream.closed for stream in backend.all_streams))
        status = controller.get_status()
        self.assertEqual(status["state"], "error")
        self.assertIn("could not open system device", status["error"])

    def test_failed_resume_closes_reopened_streams_and_stop_still_finalizes(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        controller.start_recording(mode="dual")
        with self.clock.hold():
            self.clock.advance(1.0)
            backend.emit(20, pcm_constant(5000, 8000))
        self.assertTrue(wait_until(
            lambda: controller.get_status()["tracks"]["mic"]["frames_written"] >= 8000))
        controller.pause_recording()
        backend.fail_devices = {25}          # headset unplugged while paused
        with self.assertRaises(RecorderError):
            controller.resume_recording()
        self.assertEqual(controller.get_status()["state"], "paused")
        reopened = backend.all_streams[2:]
        self.assertTrue(reopened)
        self.assertTrue(all(stream.closed for stream in reopened))
        manifest = controller.stop_recording()
        self.assertEqual(manifest["status"], "completed")
        self.assertEqual(len(manifest["segments"]), 1)
        params, _samples = self.read_wav(
            self.root / manifest["session_id"] / "mic_000.wav")
        self.assertEqual(params.nframes, 8000)

    def test_manifest_exists_immediately_after_start_with_recording_status(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        manifest = controller.start_recording(mode="dual")
        manifest_path = self.root / manifest["session_id"] / "manifest.json"
        self.assertTrue(manifest_path.is_file())
        on_disk = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk["status"], "recording")
        self.assertEqual(on_disk["segments"], [])  # in-flight segment is not closed yet
        self.assertEqual(on_disk["session_id"], manifest["session_id"])
        # The live session belongs to this controller: never offer it back as
        # a crash-recovery candidate while it is still being recorded.
        self.assertEqual(controller.scan_recoverable_sessions(), [])
        controller.pause_recording()
        self.assertEqual(controller.scan_recoverable_sessions(), [])
        controller.stop_recording()

    def test_segment_rotation_writes_valid_segments_and_atomic_manifest(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend, segment_duration_sec=2.0)
        controller.start_recording(mode="mic_only")
        for step in range(5):
            self.clock.advance(1.0)
            backend.emit(20, pcm_constant(5000, 8000))
            self.assertTrue(wait_until(
                lambda step=step: controller.get_status()["tracks"]["mic"]["frames_written"] >= (step + 1) * 8000))
        manifest = controller.stop_recording()
        self.assertEqual([s["index"] for s in manifest["segments"]], [0, 1, 2])
        session_dir = self.root / manifest["session_id"]
        for seg, expected_frames in zip(manifest["segments"], [16000, 16000, 8000]):
            params, _samples = self.read_wav(session_dir / seg["mic"]["file"])
            self.assertEqual(params.nframes, expected_frames)
            self.assertEqual(seg["mic"]["frames"], expected_frames)
        self.assertEqual(list(session_dir.glob("*.tmp")), [])
        on_disk = json.loads((session_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["status"], "completed")

    def test_pause_excludes_time_and_reopens_streams(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        controller.start_recording(mode="mic_only")
        self.clock.advance(1.0)
        backend.emit(20, pcm_constant(5000, 8000))
        controller.pause_recording()
        first_stream = backend.streams[20]
        self.assertTrue(first_stream.closed)
        self.clock.advance(10.0)
        status = controller.get_status()
        self.assertAlmostEqual(status["active_duration_sec"], 1.0, places=3)
        controller.resume_recording()
        self.assertEqual(len([c for c in backend.open_calls if c["device_index"] == 20]), 2)
        self.clock.advance(1.0)
        backend.emit(20, pcm_constant(5000, 8000))
        manifest = controller.stop_recording()
        self.assertAlmostEqual(manifest["active_duration_sec"], 2.0, places=3)
        self.assertEqual(len(manifest["segments"]), 2)
        session_dir = self.root / manifest["session_id"]
        total = sum(self.read_wav(session_dir / s["mic"]["file"])[0].nframes for s in manifest["segments"])
        self.assertEqual(total, 16000)  # the 10 s pause wrote no audio

    def test_level_meter_throttled_and_rms_accurate(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        controller.start_recording(mode="mic_only")
        for step in range(20):
            self.clock.advance(0.05)
            backend.emit(20, pcm_constant(16384, 400))
            self.assertTrue(wait_until(
                lambda step=step: controller.get_status()["tracks"]["mic"]["frames_written"] >= (step + 1) * 400))
        ok = wait_until(lambda: len(self.levels) >= 3)
        self.assertTrue(ok, self.levels)
        stamps = [level["monotonic"] for level in self.levels]
        gaps = [b - a for a, b in zip(stamps, stamps[1:])]
        self.assertTrue(all(gap >= 0.13 for gap in gaps), gaps)
        last_mic = self.levels[-1]["mic"]
        self.assertAlmostEqual(last_mic["rms"], 0.5, delta=0.05)
        self.assertAlmostEqual(last_mic["peak"], 0.5, delta=0.05)
        controller.stop_recording()

    def test_mic_silence_detector_flags_and_resets(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        controller.start_recording(mode="mic_only")
        for _ in range(3):
            self.clock.advance(1.0)
            backend.emit(20, pcm_constant(0, 8000))
        self.assertFalse(controller.get_status()["mic_silent_warning"])
        for _ in range(3):
            self.clock.advance(1.0)
            backend.emit(20, pcm_constant(0, 8000))
        self.assertTrue(wait_until(lambda: controller.get_status()["mic_silent_warning"]))
        self.clock.advance(0.5)
        backend.emit(20, pcm_constant(12000, 8000))
        self.assertTrue(wait_until(lambda: not controller.get_status()["mic_silent_warning"]))
        controller.stop_recording()

    def test_disk_guard_warns_then_auto_stops(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        self.free_bytes = 1 * 1024 ** 3  # < 2 GB warning
        controller.start_recording(mode="mic_only")
        self.assertTrue(controller.get_status()["disk_warning"])
        backend.emit(20, pcm_constant(5000, 8000))
        self.assertTrue(wait_until(
            lambda: controller.get_status()["tracks"]["mic"]["frames_written"] >= 8000))
        self.free_bytes = 100 * 1024 ** 2  # < 250 MB auto-stop
        self.clock.advance(1.5)
        self.assertTrue(wait_until(lambda: controller.get_status()["state"] == "stopped"))
        status = controller.get_status()
        self.assertEqual(status["manifest"]["status"], "completed")
        session_dir = self.root / status["session_id"]
        params, _s = self.read_wav(session_dir / "mic_000.wav")
        self.assertGreater(params.nframes, 0)

    def test_testing_mode_writes_no_files_and_auto_times_out(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        controller.start_audio_test(duration_sec=1.0, mode="mic_only")
        self.assertEqual(controller.get_status()["state"], "testing")
        self.clock.advance(0.5)
        backend.emit(20, pcm_constant(9000, 8000))
        self.clock.advance(0.6)
        self.assertTrue(wait_until(lambda: controller.get_status()["state"] == "idle"))
        self.assertEqual(controller.list_sessions(), [])
        self.assertTrue(self.levels)

    def test_shutdown_finalizes_recording_without_hang(self):
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        controller.start_recording(mode="mic_only")
        self.clock.advance(1.0)
        backend.emit(20, pcm_constant(5000, 8000))
        self.assertTrue(controller.shutdown(timeout_sec=5.0))
        status = controller.get_status()
        self.assertFalse(status["worker_alive"])
        self.assertEqual(status["manifest"]["status"], "completed")
        session_dir = self.root / status["session_id"]
        params, _s = self.read_wav(session_dir / "mic_000.wav")
        self.assertGreater(params.nframes, 0)


class RecoveryAndSessionsTests(RecorderTestCase):
    def _write_broken_session(self, session_id: str, status_name: str = "recording", *, corrupt: bool = True) -> Path:
        session_dir = self.root / session_id
        session_dir.mkdir(parents=True)
        wav_path = session_dir / "mic_000.wav"
        with wave.open(str(wav_path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(8000)
            handle.writeframes(pcm_constant(4000, 8000))
        if corrupt:
            # Simulate a crash: RIFF and data sizes zeroed.
            with open(wav_path, "r+b") as handle:
                handle.seek(4)
                handle.write(struct.pack("<I", 0))
                handle.seek(40)
                handle.write(struct.pack("<I", 0))
        manifest = {
            "version": 1,
            "session_id": session_id,
            "status": status_name,
            "mode": "mic_only",
            "started_at": "2026-12-13T10:00:00+00:00",
            "ended_at": None,
            "active_duration_sec": 12.5,
            "devices": {"mic": {"index": 20, "name": "Mic (test)", "sample_rate": 8000, "channels": 1, "format": "paInt16"}, "system": None},
            "segments": [{
                "index": 0,
                "mic": {"file": "mic_000.wav", "frames": 999999, "duration_sec": 124.9,
                        "rms": 0.0, "peak": 0.0, "has_signal": False},
                "system": None,
            }],
            "warnings": [],
        }
        (session_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return session_dir

    def _write_manifest_only_session(
        self, session_id: str, *, segments: list[dict] | None = None
    ) -> Path:
        """A crash-state session: the manifest exists, the open segment does not."""
        session_dir = self.root / session_id
        session_dir.mkdir(parents=True)
        manifest = {
            "version": 1,
            "session_id": session_id,
            "status": "recording",
            "mode": "dual",
            "started_at": "2026-12-13T10:00:00+00:00",
            "ended_at": None,
            "active_duration_sec": 0.0,
            "devices": {
                "mic": {"index": 20, "name": "Mic (test)",
                        "sample_rate": 8000, "channels": 1},
                "system": {"index": 25, "name": "Out (test) [Loopback]",
                           "sample_rate": 8000, "channels": 1},
            },
            "segments": list(segments or []),
            "warnings": [],
        }
        (session_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8")
        return session_dir

    def _write_corrupt_wav(
        self, session_dir: Path, name: str, *, frames: int = 8000,
        value: int = 4000, rate: int = 8000, channels: int = 1,
        corrupt: bool = True,
    ) -> Path:
        path = session_dir / name
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(channels)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes(pcm_constant(value, frames, channels))
        if corrupt:
            with open(path, "r+b") as handle:
                handle.seek(4)
                handle.write(struct.pack("<I", 0))
                handle.seek(40)
                handle.write(struct.pack("<I", 0))
        return path

    def test_repair_wav_header_handles_empty_short_and_malformed_files(self):
        self.root.mkdir(parents=True, exist_ok=True)
        empty = self.root / "empty.wav"
        empty.write_bytes(b"")
        short = self.root / "short.wav"
        short.write_bytes(b"RIFF\x00\x00\x00\x00WAVE")
        # A data chunk first pushes fmt to offset 20; the fmt payload is then
        # truncated so the block-align read lands past EOF (struct.error).
        malformed = self.root / "malformed.wav"
        malformed.write_bytes(
            b"RIFF" + struct.pack("<I", 0) + b"WAVE"
            + b"data" + struct.pack("<I", 0)
            + b"fmt " + struct.pack("<I", 2)
            + b"\x00" * 12
        )
        self.assertEqual(len(malformed.read_bytes()), 40)
        for path in (empty, short, malformed):
            with self.subTest(name=path.name):
                self.assertFalse(audio_recorder.repair_wav_header(path))
        self.assertFalse(audio_recorder.repair_wav_header(self.root / "missing.wav"))

    def test_recovery_adds_orphan_segments_from_a_crash_before_rotation(self):
        session_dir = self._write_manifest_only_session("rec_orphan", segments=[])
        self._write_corrupt_wav(session_dir, "mic_000.wav", value=4000)
        self._write_corrupt_wav(session_dir, "sys_000.wav", value=0)
        recovered = audio_recorder.recover_session("rec_orphan", self.root)
        self.assertEqual(recovered["status"], "recovered")
        self.assertEqual(len(recovered["segments"]), 1)
        segment = recovered["segments"][0]
        self.assertEqual(segment["index"], 0)
        self.assertEqual(segment["mic"]["frames"], 8000)
        self.assertEqual(segment["system"]["frames"], 8000)
        self.assertTrue(segment["mic"]["has_signal"])
        self.assertFalse(segment["system"]["has_signal"])
        self.assertTrue(segment["recovered"])
        self.assertEqual(recovered["recovery"]["orphans_added"], 2)
        self.assertEqual(recovered["recovery"]["broken_files"], [])
        self.assertAlmostEqual(recovered["active_duration_sec"], 1.0, places=6)
        on_disk = json.loads((session_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["status"], "recovered")

    def test_recovery_merges_an_orphan_track_and_is_idempotent(self):
        segments = [{
            "index": 0,
            "mic": {"file": "mic_000.wav", "frames": 0, "duration_sec": 0.0,
                    "rms": 0.0, "peak": 0.0, "has_signal": False},
            "system": None,
        }]
        session_dir = self._write_manifest_only_session("rec_merge", segments=segments)
        self._write_corrupt_wav(session_dir, "mic_000.wav")
        self._write_corrupt_wav(session_dir, "sys_000.wav", value=0)
        self._write_corrupt_wav(session_dir, "mic_001.wav", frames=4000)
        first = audio_recorder.recover_session("rec_merge", self.root)
        self.assertEqual([s["index"] for s in first["segments"]], [0, 1])
        self.assertEqual(first["segments"][0]["mic"]["frames"], 8000)
        self.assertEqual(first["segments"][0]["system"]["frames"], 8000)
        self.assertEqual(first["segments"][1]["mic"]["frames"], 4000)
        self.assertIsNone(first["segments"][1]["system"])
        self.assertEqual(first["recovery"]["orphans_added"], 2)
        self.assertAlmostEqual(first["active_duration_sec"], 1.5, places=6)
        second = audio_recorder.recover_session("rec_merge", self.root)
        self.assertEqual(len(second["segments"]), 2)
        self.assertEqual(second["recovery"]["orphans_added"], 0)

    def test_recovery_flags_unreadable_orphans_without_crashing(self):
        session_dir = self._write_manifest_only_session("rec_broken_orphans", segments=[])
        (session_dir / "mic_999.wav").write_bytes(b"")
        (session_dir / "sys_999.wav").write_bytes(b"RIFF\x00\x00\x00\x00WAVE")
        recovered = audio_recorder.recover_session("rec_broken_orphans", self.root)
        self.assertEqual(recovered["segments"], [])
        self.assertEqual(recovered["active_duration_sec"], 0.0)
        self.assertEqual(
            recovered["recovery"]["broken_files"], ["mic_999.wav", "sys_999.wav"])

    def test_repair_wav_header_fixes_zeroed_sizes(self):
        session_dir = self._write_broken_session("rec_broken")
        wav_path = session_dir / "mic_000.wav"
        self.assertTrue(audio_recorder.repair_wav_header(wav_path))
        params, samples = self.read_wav(wav_path)
        self.assertEqual(params.nframes, 8000)
        self.assertTrue(all(s == 4000 for s in samples))

    def test_scan_and_recover_crashed_session(self):
        self._write_broken_session("rec_crashed", "recording")
        done_dir = self._write_broken_session("rec_done", "completed", corrupt=False)
        found = audio_recorder.scan_recoverable_sessions(self.root)
        self.assertEqual([s["session_id"] for s in found], ["rec_crashed"])
        recovered = audio_recorder.recover_session("rec_crashed", self.root)
        self.assertIsNotNone(recovered)
        self.assertEqual(recovered["status"], "recovered")
        self.assertEqual(recovered["segments"][0]["mic"]["frames"], 8000)
        self.assertAlmostEqual(recovered["segments"][0]["mic"]["duration_sec"], 1.0, places=6)
        params, _s = self.read_wav(done_dir / "mic_000.wav")
        self.assertEqual(params.nframes, 8000)  # untouched completed session still readable

    def test_controller_scan_lists_abandoned_but_not_the_live_session(self):
        self._write_manifest_only_session("rec_abandoned")
        self._write_corrupt_wav(self.root / "rec_abandoned", "mic_000.wav")
        backend = FakeBackend(small_devices(), 20, 21)
        controller = self.make_controller(backend)
        self.assertEqual(
            [item["session_id"] for item in controller.scan_recoverable_sessions()],
            ["rec_abandoned"],
        )
        controller.start_recording(mode="mic_only")
        self.assertEqual(
            [item["session_id"] for item in controller.scan_recoverable_sessions()],
            ["rec_abandoned"],
        )
        controller.pause_recording()
        self.assertEqual(
            [item["session_id"] for item in controller.scan_recoverable_sessions()],
            ["rec_abandoned"],
        )
        controller.stop_recording()
        self.assertEqual(
            [item["session_id"] for item in controller.scan_recoverable_sessions()],
            ["rec_abandoned"],
        )

    def test_list_and_delete_sessions_with_traversal_guard(self):
        self._write_broken_session("rec_keep")
        sessions = audio_recorder.list_sessions(self.root)
        self.assertEqual([s["session_id"] for s in sessions], ["rec_keep"])
        for bad in ("../rec_keep", "..\\rec_keep", "/tmp/rec_keep", "a/b", ""):
            with self.assertRaises(RecorderError, msg=bad):
                audio_recorder.delete_session(bad, self.root)
        self.assertTrue((self.root / "rec_keep").is_dir())
        self.assertTrue(audio_recorder.delete_session("rec_keep", self.root))
        self.assertFalse((self.root / "rec_keep").exists())
        self.assertFalse(audio_recorder.delete_session("rec_keep", self.root))


class LevelMathTests(unittest.TestCase):
    def test_compute_level_normalizes_rms_peak_dbfs(self):
        level = audio_recorder.compute_level(pcm_constant(16384, 8000), 1)
        self.assertAlmostEqual(level["rms"], 0.5, places=6)
        self.assertAlmostEqual(level["peak"], 0.5, places=6)
        self.assertAlmostEqual(level["dbfs"], -6.0206, delta=0.01)

    def test_compute_level_silence_and_empty(self):
        silent = audio_recorder.compute_level(pcm_constant(0, 8000), 1)
        self.assertEqual(silent["rms"], 0.0)
        self.assertEqual(silent["peak"], 0.0)
        self.assertLess(silent["dbfs"], -100.0)
        empty = audio_recorder.compute_level(b"", 2)
        self.assertEqual(empty["rms"], 0.0)


if __name__ == "__main__":
    unittest.main()
