"""Phase C Slice C2 TDD: dual-track post-recording pipeline (100% offline).

Every test builds a fake recording session in a TemporaryDirectory, injects a
fake STT transcription function, and never touches ``data/``, the DPAPI vault,
ffmpeg or a real audio device.
"""

from __future__ import annotations

import array
import json
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import audio_recorder  # noqa: E402
import config_manager  # noqa: E402
import library_index  # noqa: E402
import meeting_intake  # noqa: E402
import meeting_recorder_pipeline as pipeline  # noqa: E402
import prompt_manager  # noqa: E402
import stt_engine  # noqa: E402
import summarizer  # noqa: E402

RATE = 8000


def write_wav(
    path: Path, *, frames: int, channels: int = 1, sample_rate: int = RATE,
    values: list[int] | None = None,
) -> Path:
    pattern = list(values or [0])
    samples = array.array(
        "h", [int(pattern[index % len(pattern)]) for index in range(frames * channels)])
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(samples.tobytes())
    return path


def read_wav(path: Path):
    with wave.open(str(path), "rb") as handle:
        params = handle.getparams()
        raw = handle.readframes(handle.getnframes())
    samples = array.array("h")
    samples.frombytes(raw)
    return params, samples


def segment_entry(path: Path, *, sample_rate: int = RATE) -> dict:
    params, samples = read_wav(path)
    peak = max((abs(value) for value in samples), default=0) / 32768.0
    return {
        "file": path.name,
        "frames": params.nframes,
        "duration_sec": round(params.nframes / sample_rate, 3),
        "rms": round(peak, 6),
        "peak": round(peak, 6),
        "has_signal": peak >= audio_recorder.SILENCE_PEAK_THRESHOLD,
    }


def transcript_segment(start: float, end: float, speaker: str, text: str):
    return stt_engine.TranscriptSegment(start, end, speaker, text)


class FakeStt:
    """Deterministic per-track STT with recorded call parameters."""

    def __init__(self, responses, *, partial: bool = False, fail: set[str] | None = None):
        self.responses = dict(responses)
        self.partial = partial
        self.fail = set(fail or ())
        self.calls: list[dict] = []

    def __call__(self, chunks, **kwargs):
        path = Path(chunks[0].path)
        track = "mic" if path.name.startswith("mic") else "system"
        self.calls.append({
            "track": track,
            "path": path,
            "chunks": list(chunks),
            "diarize": bool(kwargs.get("diarize")),
            "provider": kwargs.get("provider"),
            "api_key": kwargs.get("api_key"),
            "cancel_event": kwargs.get("cancel_event"),
        })
        if track in self.fail:
            raise RuntimeError(f"{track} provider unavailable")
        segments = self.responses.get(track, [])
        return stt_engine.SttResult(
            provider=str(kwargs.get("provider") or "deepgram"),
            model="test-model",
            segments=list(segments),
            markdown="",
            duration_sec=float(getattr(chunks[0], "duration_sec", 0.0) or 1.0),
            chunks_completed=1,
            chunks_total=1,
            partial=self.partial,
            warnings=[],
        )


class PipelineTestCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.recordings = self.root / "recordings"
        self.output = self.root / "Output"
        self.workdir = self.root / "work"
        self.config = {
            **config_manager.DEFAULT_CONFIG,
            "output_dir": str(self.output),
            "stt_provider": "deepgram",
            "stt_language": "id_en",
            "stt_delete_temp_audio": True,
        }

    def make_session(
        self,
        session_id: str = "rec_live",
        *,
        mic: list[list[int]] | None = None,
        system: list[list[int]] | None = None,
        mic_frames: int = 8000,
        system_frames: int = 8000,
        channels: int = 1,
        rate: int = RATE,
        mode: str = "dual",
        status: str = "completed",
        started_at: str = "2026-12-12T09:00:00+00:00",
    ) -> tuple[Path, dict]:
        session_dir = self.recordings / session_id
        session_dir.mkdir(parents=True)
        segments: list[dict] = []
        count = max(len(mic or []), len(system or []))
        for index in range(count):
            entry = {"index": index, "mic": None, "system": None}
            if mic is not None and index < len(mic):
                path = write_wav(
                    session_dir / f"mic_{index:03d}.wav",
                    frames=mic_frames, channels=channels, sample_rate=rate,
                    values=mic[index])
                entry["mic"] = segment_entry(path, sample_rate=rate)
            if system is not None and index < len(system):
                path = write_wav(
                    session_dir / f"sys_{index:03d}.wav",
                    frames=system_frames, channels=channels, sample_rate=rate,
                    values=system[index])
                entry["system"] = segment_entry(path, sample_rate=rate)
            segments.append(entry)
        duration = round(count * max(mic_frames, system_frames) / rate, 3)
        manifest = {
            "version": 1,
            "session_id": session_id,
            "status": status,
            "mode": mode,
            "started_at": started_at,
            "ended_at": "2026-12-12T09:05:00+00:00",
            "active_duration_sec": duration,
            "devices": {
                "mic": ({"index": 20, "name": "Mic (test)",
                         "sample_rate": rate, "channels": channels}
                        if mic is not None or mode in ("dual", "mic_only") else None),
                "system": ({"index": 25, "name": "Out (test) [Loopback]",
                            "sample_rate": rate, "channels": channels}
                           if system is not None or mode in ("dual", "system_only") else None),
            },
            "segments": segments,
            "warnings": [],
        }
        (session_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8")
        return session_dir, manifest

    def run_pipeline(self, stt: FakeStt | None, **kwargs):
        kwargs.setdefault("recordings_root", self.recordings)
        kwargs.setdefault("workdir", self.workdir)
        kwargs.setdefault("ffmpeg_available", False)
        with patch.object(
            stt_engine, "resolve_stt_key",
            return_value=("test-key", "configured", False),
        ):
            return pipeline.run_recording_pipeline(
                kwargs.pop("session_id", "rec_live"),
                kwargs.pop("config", self.config),
                **({"stt_fn": stt} if stt is not None else {}),
                **kwargs,
            )

    def transcript_text(self, result) -> str:
        return Path(result.transcript_path).read_text(encoding="utf-8")

    def expected_event_dir(self, manifest: dict, title: str) -> Path:
        day = pipeline.session_started(manifest).date()
        plan = meeting_intake.media_output_plan(self.output, "meeting", title, day=day)
        return Path(plan["document_dir"])


class StitchTests(PipelineTestCase):
    def test_stitch_track_concatenates_segments_in_order(self):
        session_dir, manifest = self.make_session(
            mic=[[5000], [7000]], mic_frames=800, channels=1,
            system=None, mode="mic_only")
        stitched = pipeline.stitch_track(
            session_dir, manifest, "mic", self.workdir)
        self.assertEqual(stitched.track, "mic")
        self.assertEqual(stitched.channels, 1)
        self.assertEqual(stitched.sample_rate, RATE)
        self.assertEqual(stitched.frames, 1600)
        self.assertEqual(stitched.segments, 2)
        params, samples = read_wav(stitched.path)
        self.assertEqual(params.nframes, 1600)
        self.assertTrue(all(value == 5000 for value in samples[:800]))
        self.assertTrue(all(value == 7000 for value in samples[800:]))
        self.assertEqual(list(self.workdir.glob("*.tmp")), [])

    def test_stitch_track_rejects_mismatched_segment_formats(self):
        session_dir, manifest = self.make_session(
            mic=[[5000]], mic_frames=800, channels=1,
            system=None, mode="mic_only")
        write_wav(session_dir / "mic_001.wav", frames=400, channels=2,
                  values=[1000, 2000])
        manifest["segments"].append({
            "index": 1,
            "mic": segment_entry(session_dir / "mic_001.wav"),
            "system": None,
        })
        with self.assertRaises(pipeline.RecordingPipelineError) as raised:
            pipeline.stitch_track(session_dir, manifest, "mic", self.workdir)
        self.assertIn("does not match", str(raised.exception))
        self.assertEqual(list(self.workdir.glob("*.tmp")), [])

    def test_stitch_track_pads_unreadable_segments_without_shifting_audio(self):
        session_dir, manifest = self.make_session(
            mic=[[5000], [7000]], mic_frames=800, channels=1,
            system=None, mode="mic_only")
        (session_dir / "mic_000.wav").write_bytes(b"")  # crash-truncated file
        stitched = pipeline.stitch_track(
            session_dir, manifest, "mic", self.workdir)
        params, samples = read_wav(stitched.path)
        self.assertEqual(params.nframes, 1600)
        self.assertTrue(all(value == 0 for value in samples[:800]))
        self.assertTrue(all(value == 7000 for value in samples[800:]))
        self.assertTrue(any("unreadable" in warning for warning in stitched.warnings))

    def test_no_ffmpeg_downmixes_stereo_to_mono_when_it_fits(self):
        session_dir, manifest = self.make_session(
            mic=[[4000, 6000]], mic_frames=8000, channels=2,
            system=None, mode="mic_only")
        stitched = pipeline.stitch_track(
            session_dir, manifest, "mic", self.workdir)
        self.assertEqual(stitched.channels, 2)
        with patch.object(pipeline, "MAX_PASSTHROUGH_BYTES", 20000):
            prepared, warnings = pipeline.prepare_track_media(
                stitched, self.workdir, ffmpeg_available=False)
        self.assertEqual(len(prepared.chunks), 1)
        self.assertEqual(prepared.chunks[0].path.name, "mic_mono.wav")
        self.assertEqual(prepared.chunks[0].duration_sec, 1.0)
        params, samples = read_wav(prepared.chunks[0].path)
        self.assertEqual(params.nchannels, 1)
        self.assertEqual(params.nframes, 8000)
        self.assertTrue(all(value == 5000 for value in samples))
        self.assertTrue(any("Downmixed" in warning for warning in warnings))

    def test_no_ffmpeg_guard_points_at_settings_engine(self):
        session_dir, manifest = self.make_session(
            mic=[[4000, 6000]], mic_frames=8000, channels=2,
            system=None, mode="mic_only")
        stitched = pipeline.stitch_track(
            session_dir, manifest, "mic", self.workdir)
        with patch.object(pipeline, "MAX_PASSTHROUGH_BYTES", 10000):
            with self.assertRaises(pipeline.RecordingPipelineError) as raised:
                pipeline.prepare_track_media(
                    stitched, self.workdir, ffmpeg_available=False)
        self.assertIn("Settings → Engine", str(raised.exception))

    def test_passthrough_limit_matches_the_intake_contract(self):
        self.assertEqual(
            pipeline.MAX_PASSTHROUGH_BYTES, meeting_intake.MAX_DIRECT_BYTES)
        self.assertEqual(pipeline.MAX_PASSTHROUGH_BYTES, 18 * 1024 * 1024)

    def test_ffmpeg_available_routes_through_the_existing_intake(self):
        self.make_session(mic=[[5000]], system=None, mode="mic_only")
        stt = FakeStt({"mic": [transcript_segment(0.0, 1.0, "", "Local")]})
        prepared_path = self.workdir / "mic_prepared.mp3"
        self.workdir.mkdir(parents=True)
        prepared_path.write_bytes(b"ID3" + b"x" * 128)
        prepared = meeting_intake.PreparedAudio(
            chunks=[__import__("audio_engine").AudioChunk(
                0, prepared_path, 0.0, 1.0, prepared_path.stat().st_size)],
            workdir=self.workdir, direct=False, duration_sec=1.0)
        with patch.object(
            meeting_intake, "prepare_audio", return_value=prepared
        ) as prepare:
            result = self.run_pipeline(
                stt, title="Ffmpeg", auto_summarize=False,
                ffmpeg_available=True)
        self.assertTrue(result.ok, result.message)
        prepare.assert_called_once()
        self.assertTrue(prepare.call_args.kwargs["ffmpeg_available"])
        self.assertEqual(stt.calls[0]["path"].name, "mic_prepared.mp3")


class SilenceThresholdTests(PipelineTestCase):
    def test_quiet_normal_level_is_ready_and_transcribed(self):
        # -34 dBFS RMS with ~0.07 peak (2294 int16) is a normal speaking level;
        # the silence floor is peak 0.01 / 327 int16, far below it.
        self.assertLess(audio_recorder.SILENCE_PEAK_THRESHOLD, 0.07)
        self.assertLess(audio_recorder.SILENCE_PEAK_INT16, 2294)
        _session_dir, manifest = self.make_session(
            mic=[[2294, -1500, 900]], system=[[2294, -1500, 900]], mode="dual")
        plan = pipeline.plan_tracks(manifest)
        for track in ("mic", "system"):
            self.assertEqual(plan[track]["status"], "ready", plan[track])
            self.assertTrue(plan[track]["entries"][0]["has_signal"])
        stt = FakeStt({
            "mic": [transcript_segment(0.0, 0.1, "Speaker 1", "Quiet local")],
            "system": [transcript_segment(0.0, 0.1, "Speaker 1", "Quiet remote")],
        })
        result = self.run_pipeline(stt, title="Quiet Sync", auto_summarize=False)
        self.assertTrue(result.ok, result.message)
        self.assertEqual([call["track"] for call in stt.calls], ["mic", "system"])
        self.assertEqual(result.tracks["system"]["status"], "transcribed")


class DualTrackMappingTests(PipelineTestCase):
    def test_cloud_diarization_maps_you_and_numbered_remote_speakers(self):
        _session_dir, manifest = self.make_session(
            mic=[[5000]], system=[[6000]], started_at="2026-12-12T09:00:00+00:00")
        stt = FakeStt({
            "mic": [transcript_segment(0.2, 0.8, "Speaker 1", "Hello from me")],
            "system": [
                transcript_segment(0.5, 1.2, "Speaker 1", "Hi there"),
                transcript_segment(1.0, 1.5, "Speaker 2", "Second remote"),
            ],
        })
        result = self.run_pipeline(
            stt, title="Weekly Sync", auto_summarize=False)
        self.assertTrue(result.ok, result.message)
        self.assertEqual([call["track"] for call in stt.calls], ["mic", "system"])
        self.assertFalse(stt.calls[0]["diarize"])
        self.assertTrue(stt.calls[1]["diarize"])
        self.assertEqual(result.provider, "deepgram")
        self.assertEqual(result.model, "test-model")
        self.assertEqual(result.tracks["mic"]["speakers"], ["You"])
        self.assertEqual(
            result.tracks["system"]["speakers"], ["Remote 1", "Remote 2"])
        text = self.transcript_text(result)
        you = text.index("**[You]**: Hello from me")
        remote_one = text.index("**[Remote 1]**: Hi there")
        remote_two = text.index("**[Remote 2]**: Second remote")
        self.assertLess(you, remote_one)
        self.assertLess(remote_one, remote_two)
        self.assertIn("[00:00] **[You]**", text)
        self.assertIn("[00:01] **[Remote 2]**", text)
        expected = self.expected_event_dir(manifest, "Weekly Sync")
        self.assertEqual(Path(result.transcript_path).parent,
                         expected / "Transcript")
        library = library_index.scan_library(self.config)
        self.assertEqual(library["count"], 1, library)
        item = library["items"][0]
        self.assertEqual(item["title"], "Weekly Sync")
        self.assertEqual(item["channel"], "Meeting")
        self.assertEqual(item["transcript_path"],
                         str(Path(result.transcript_path).resolve()))
        self.assertIn("source_file: \"Live recording rec_live\"", text)

    def test_whisper_local_collapses_remote_speakers_with_a_warning(self):
        self.make_session(mic=[[5000]], system=[[6000]], rate=16000)
        config = {**self.config, "stt_provider": "whisper_local"}
        stt = FakeStt({
            "mic": [transcript_segment(0.0, 1.0, "", "Local speech")],
            "system": [
                transcript_segment(1.0, 2.0, "Speaker 1", "Remote one"),
                transcript_segment(2.0, 3.0, "Speaker 2", "Remote two"),
            ],
        })
        result = self.run_pipeline(
            stt, config=config, title="Offline Sync", auto_summarize=False)
        self.assertTrue(result.ok, result.message)
        self.assertFalse(stt.calls[0]["diarize"])
        self.assertFalse(stt.calls[1]["diarize"])
        self.assertEqual(result.tracks["mic"]["speakers"], ["You"])
        self.assertEqual(result.tracks["system"]["speakers"], ["Remote"])
        self.assertTrue(any(
            "diarization is unavailable for whisper_local" in warning
            for warning in result.warnings), result.warnings)
        text = self.transcript_text(result)
        self.assertNotIn("Remote 1", text)
        self.assertIn("**[Remote]**: Remote one", text)
        self.assertIn("**[Remote]**: Remote two", text)

    def test_single_detected_remote_speaker_is_labeled_remote(self):
        self.make_session(mic=[[5000]], system=[[6000]])
        stt = FakeStt({
            "mic": [transcript_segment(0.0, 1.0, "", "Local")],
            "system": [transcript_segment(1.0, 2.0, "Speaker 1", "Only remote")],
        })
        result = self.run_pipeline(stt, title="Pair Call", auto_summarize=False)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.tracks["system"]["speakers"], ["Remote"])
        self.assertIn("**[Remote]**: Only remote", self.transcript_text(result))

    def test_silent_mic_is_skipped_with_one_stt_call(self):
        self.make_session(mic=[[0]], system=[[6000]])
        stt = FakeStt({
            "system": [transcript_segment(0.0, 1.0, "Speaker 1", "Remote only")],
        })
        result = self.run_pipeline(stt, title="No Mic", auto_summarize=False)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(len(stt.calls), 1)
        self.assertEqual(stt.calls[0]["track"], "system")
        self.assertEqual(result.tracks["mic"]["status"], "silent")
        self.assertTrue(any(
            "microphone signal" in warning.lower() for warning in result.warnings))
        text = self.transcript_text(result)
        self.assertNotIn("[You]", text)
        self.assertIn("**[Remote]**", text)

    def test_both_tracks_silent_fails_before_any_stt_call(self):
        self.make_session(mic=[[0]], system=[[0]])
        stt = FakeStt({})
        with self.assertRaises(pipeline.RecordingPipelineError) as raised:
            self.run_pipeline(stt, title="Silent")
        self.assertIn("No speech was captured", str(raised.exception))
        self.assertEqual(stt.calls, [])
        self.assertFalse(self.output.exists())

    def test_system_only_mode_never_opens_the_mic_track(self):
        self.make_session(mic=None, system=[[6000]], mode="system_only")
        stt = FakeStt({
            "system": [transcript_segment(0.0, 1.0, "Speaker 1", "Shared audio")],
        })
        result = self.run_pipeline(stt, title="Shared", auto_summarize=False)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(len(stt.calls), 1)
        self.assertEqual(result.tracks["mic"]["status"], "disabled")
        self.assertEqual(result.tracks["system"]["speakers"], ["Remote"])


class OutputAndPolicyTests(PipelineTestCase):
    def test_auto_summarize_writes_the_mom_summary_and_exports_it(self):
        self.make_session(mic=[[5000]], system=[[6000]])
        stt = FakeStt({
            "mic": [transcript_segment(0.0, 1.0, "", "Local")],
            "system": [transcript_segment(1.0, 2.0, "Speaker 1", "Remote")],
        })
        summarized: list[dict] = []
        exported: list[Path] = []

        def fake_summary(transcript, config, **kwargs):
            summarized.append({"path": transcript, **kwargs})
            preset = prompt_manager.get_preset(kwargs.get("preset_key"))
            summary = transcript.parent.parent / "Summary" / (
                f"{transcript.stem}_{preset['id']}.md")
            summary.parent.mkdir(parents=True, exist_ok=True)
            summary.write_text("# Summary\n\nBody\n", encoding="utf-8")
            return summarizer.SummaryResult(
                "success", transcript, summary, preset["id"],
                preset["file_tag"], 1, "ok")

        result = self.run_pipeline(
            stt, title="Weekly Sync", participants="Pak Vincent, Mbak Wulan",
            preset_id="meeting_mom", auto_summarize=True,
            summarize_fn=fake_summary,
            export_fn=lambda path, config, **kwargs: exported.append(Path(path)),
        )
        self.assertTrue(result.ok, result.message)
        self.assertTrue(Path(result.summary_path).is_file())
        self.assertEqual(exported, [Path(result.summary_path)])
        self.assertEqual(summarized[0]["preset_key"], "meeting_mom")
        self.assertEqual(summarized[0]["participants"], "Pak Vincent, Mbak Wulan")
        self.assertEqual(
            Path(result.summary_path).parent,
            Path(result.document_dir) / "Summary")
        library = library_index.scan_library(self.config)
        self.assertEqual(library["count"], 1)
        self.assertEqual(len(library["items"][0]["summaries"]), 1)
        self.assertEqual(
            library["items"][0]["summaries"][0]["preset_tag"], "meeting_mom")
        text = self.transcript_text(result)
        self.assertIn("Participants:", text)
        self.assertIn("Pak Vincent", text)

    def test_delete_recording_after_false_keeps_the_session(self):
        session_dir, _manifest = self.make_session(mic=[[5000]], system=None,
                                                   mode="mic_only")
        stt = FakeStt({"mic": [transcript_segment(0.0, 1.0, "", "Local")]})
        result = self.run_pipeline(
            stt, title="Keep", auto_summarize=False,
            delete_recording_after=False)
        self.assertTrue(result.ok, result.message)
        self.assertFalse(result.recording_deleted)
        self.assertTrue(session_dir.is_dir())

    def test_delete_recording_after_true_removes_the_session_on_success(self):
        session_dir, _manifest = self.make_session(mic=[[5000]], system=None,
                                                   mode="mic_only")
        stt = FakeStt({"mic": [transcript_segment(0.0, 1.0, "", "Local")]})
        result = self.run_pipeline(
            stt, title="Delete", auto_summarize=False,
            delete_recording_after=True)
        self.assertTrue(result.ok, result.message)
        self.assertTrue(result.recording_deleted)
        self.assertFalse(session_dir.exists())

    def test_delete_recording_after_true_keeps_audio_on_failure(self):
        session_dir, _manifest = self.make_session(mic=[[5000]], system=None,
                                                   mode="mic_only")
        stt = FakeStt({}, fail={"mic"})
        result = self.run_pipeline(
            stt, title="Fail", auto_summarize=False,
            delete_recording_after=True)
        self.assertFalse(result.ok)
        self.assertFalse(result.recording_deleted)
        self.assertTrue(session_dir.is_dir())
        self.assertIsNone(result.transcript_path)

    def test_cancel_before_stt_writes_nothing_and_keeps_the_recording(self):
        session_dir, _manifest = self.make_session(mic=[[5000]], system=None,
                                                   mode="mic_only")
        stt = FakeStt({"mic": [transcript_segment(0.0, 1.0, "", "Local")]})
        event = threading.Event()
        event.set()
        result = self.run_pipeline(
            stt, title="Cancelled", cancel_event=event,
            delete_recording_after=True)
        self.assertFalse(result.ok)
        self.assertTrue(result.cancelled)
        self.assertEqual(stt.calls, [])
        self.assertIsNone(result.transcript_path)
        self.assertTrue(session_dir.is_dir())
        self.assertFalse(self.output.exists())

    def test_cancel_during_stt_discards_the_transcript_and_keeps_audio(self):
        session_dir, _manifest = self.make_session(mic=[[5000]], system=None,
                                                   mode="mic_only")
        event = threading.Event()

        class CancellingStt(FakeStt):
            def __call__(self, chunks, **kwargs):
                result = super().__call__(chunks, **kwargs)
                kwargs["cancel_event"].set()
                return result

        stt = CancellingStt({
            "mic": [transcript_segment(0.0, 1.0, "", "Local")]})
        result = self.run_pipeline(
            stt, title="Late Cancel", cancel_event=event,
            delete_recording_after=True)
        self.assertTrue(result.cancelled)
        self.assertIsNone(result.transcript_path)
        self.assertTrue(session_dir.is_dir())
        self.assertFalse(self.output.exists())

    def test_partial_transcription_writes_the_transcript_but_keeps_the_recording(self):
        session_dir, _manifest = self.make_session(mic=[[5000]], system=None,
                                                   mode="mic_only")
        stt = FakeStt({"mic": [transcript_segment(0.0, 1.0, "", "Local")]},
                      partial=True)
        result = self.run_pipeline(
            stt, title="Partial", auto_summarize=False,
            delete_recording_after=True)
        self.assertTrue(result.ok, result.message)
        self.assertTrue(result.partial)
        self.assertTrue(Path(result.transcript_path).is_file())
        self.assertTrue(session_dir.is_dir())
        self.assertFalse(result.recording_deleted)
        self.assertIn("Partial", result.message)

    def test_success_cleans_the_temporary_workdir(self):
        self.make_session(mic=[[5000]], system=None, mode="mic_only")
        stt = FakeStt({"mic": [transcript_segment(0.0, 1.0, "", "Local")]})
        result = self.run_pipeline(stt, title="Clean", auto_summarize=False)
        self.assertTrue(result.ok, result.message)
        self.assertFalse(self.workdir.exists())

    def test_active_or_paused_session_is_rejected(self):
        self.make_session(mic=[[5000]], system=None, mode="mic_only",
                          status="recording")
        with self.assertRaises(pipeline.RecordingPipelineError) as raised:
            self.run_pipeline(FakeStt({}), title="Active")
        self.assertIn("still marked recording", str(raised.exception))

    def test_missing_stt_key_is_actionable(self):
        self.make_session(mic=[[5000]], system=None, mode="mic_only")
        with patch.object(
            stt_engine, "resolve_stt_key",
            return_value=("", "missing", False),
        ):
            with self.assertRaises(pipeline.RecordingPipelineError) as raised:
                pipeline.run_recording_pipeline(
                    "rec_live", self.config,
                    recordings_root=self.recordings, workdir=self.workdir,
                    ffmpeg_available=False,
                    stt_fn=FakeStt({}), title="No Key")
        self.assertIn("Settings → Transcription", str(raised.exception))

    def test_unknown_session_id_is_rejected_without_disk_access(self):
        with self.assertRaises(pipeline.RecordingPipelineError):
            self.run_pipeline(FakeStt({}), session_id="rec_missing")
        with self.assertRaises(pipeline.RecordingPipelineError):
            self.run_pipeline(FakeStt({}), session_id="../escape")


class ProductionSttPathTests(PipelineTestCase):
    """Audit: the real stt_engine.transcribe_chunks path, not just the fake seam."""

    def test_mic_forces_diarize_off_and_system_enables_it_without_mutating_config(self):
        self.make_session(mic=[[5000]], system=[[6000]])
        fingerprints: list[dict] = []
        chunk_calls: list[dict] = []

        def fake_chunk(provider, chunk, **kwargs):
            chunk_calls.append({
                "provider": provider,
                "diarize": bool(kwargs.get("diarize")),
                "path": Path(chunk.path).name,
            })
            return stt_engine.ChunkTranscript(
                segments=[stt_engine.TranscriptSegment(0.0, 1.0, "Speaker 1", "Halo")],
                model="nova-3",
            )

        original = stt_engine.checkpoint_fingerprint

        def spy(chunks, **kwargs):
            value = original(chunks, **kwargs)
            fingerprints.append({"fingerprint": value, **kwargs})
            return value

        config_before = json.dumps(self.config, sort_keys=True)
        checkpoints = self.root / "checkpoints"
        with patch.object(stt_engine, "CHECKPOINT_DIR", checkpoints), \
                patch.object(stt_engine, "checkpoint_fingerprint", side_effect=spy), \
                patch.object(stt_engine, "_transcribe_chunk", side_effect=fake_chunk):
            result = self.run_pipeline(
                None, title="Real STT", auto_summarize=False)
        self.assertTrue(result.ok, result.message)
        self.assertEqual([call["diarize"] for call in chunk_calls], [False, True])
        self.assertEqual(
            [call["path"] for call in chunk_calls],
            ["mic_stitched.wav", "system_stitched.wav"])
        # Two independent checkpoint keys, one per track.
        self.assertEqual(len(fingerprints), 2)
        self.assertFalse(fingerprints[0]["diarize"])
        self.assertTrue(fingerprints[1]["diarize"])
        self.assertNotEqual(
            fingerprints[0]["fingerprint"], fingerprints[1]["fingerprint"])
        keys = [
            pipeline.track_checkpoint_key(
                "rec_live", track, [],
                provider="deepgram", model="", language="id_en", diarize=diarize)
            for track, diarize in (("mic", False), ("system", True))
        ]
        self.assertNotEqual(keys[0], keys[1])
        self.assertTrue(keys[0].startswith("rec-rec_live-mic-"))
        self.assertTrue(keys[1].startswith("rec-rec_live-system-"))
        self.assertEqual(json.dumps(self.config, sort_keys=True), config_before)
        self.assertEqual(list(checkpoints.glob("*.json")), [])

    def test_checkpoint_key_separates_tracks_for_identical_audio(self):
        self.workdir.mkdir(parents=True)
        audio = self.workdir / "same.wav"
        audio.write_bytes(b"RIFF" + b"\x00" * 200)
        chunk = __import__("audio_engine").AudioChunk(
            0, audio, 0.0, 1.0, audio.stat().st_size)
        mic = pipeline.track_checkpoint_key(
            "../same", "mic", [chunk], provider="whisper_local",
            model="ggml-small.bin", language="id_en", diarize=False)
        system = pipeline.track_checkpoint_key(
            "../same", "system", [chunk], provider="whisper_local",
            model="ggml-small.bin", language="id_en", diarize=False)
        self.assertNotEqual(mic, system)
        self.assertNotIn("..", mic)
        self.assertNotIn("\\", mic)
        self.assertNotIn("/", mic)

    def test_whisper_local_without_ffmpeg_rejects_non_16khz_mono(self):
        self.make_session(mic=[[5000]], system=None, mode="mic_only", rate=48000)
        stt = FakeStt({"mic": [transcript_segment(0.0, 1.0, "", "Local")]})
        with self.assertRaises(pipeline.RecordingPipelineError) as raised:
            self.run_pipeline(
                stt, config={**self.config, "stt_provider": "whisper_local"},
                title="Local", auto_summarize=False)
        self.assertIn("Settings → Engine", str(raised.exception))
        self.assertIn("16 kHz mono", str(raised.exception))
        self.assertEqual(stt.calls, [])

    def test_whisper_local_without_ffmpeg_accepts_16khz_mono(self):
        self.make_session(mic=[[5000]], system=None, mode="mic_only", rate=16000)
        stt = FakeStt({"mic": [transcript_segment(0.0, 1.0, "", "Local")]})
        result = self.run_pipeline(
            stt, config={**self.config, "stt_provider": "whisper_local"},
            title="Local", auto_summarize=False)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(len(stt.calls), 1)
        self.assertEqual(stt.calls[0]["path"].name, "mic_stitched.wav")

    def test_success_records_transcription_metadata_in_the_manifest(self):
        session_dir, _manifest = self.make_session(
            mic=[[5000]], system=None, mode="mic_only")
        stt = FakeStt({"mic": [transcript_segment(0.0, 1.0, "", "Local")]})
        result = self.run_pipeline(stt, title="Metadata", auto_summarize=False)
        self.assertTrue(result.ok, result.message)
        on_disk = json.loads((session_dir / "manifest.json").read_text("utf-8"))
        self.assertEqual(on_disk["output_dir"], str(Path(result.document_dir)))
        self.assertTrue(on_disk["transcribed_at"])
        self.assertRegex(
            on_disk["transcribed_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
        summary = audio_recorder.load_session_manifest(
            "rec_live", self.recordings)
        self.assertEqual(summary["output_dir"], on_disk["output_dir"])

    def test_partial_or_failed_runs_do_not_claim_transcription(self):
        session_dir, _manifest = self.make_session(
            mic=[[5000]], system=None, mode="mic_only")
        stt = FakeStt({"mic": [transcript_segment(0.0, 1.0, "", "Local")]},
                      partial=True)
        result = self.run_pipeline(stt, title="Partial", auto_summarize=False)
        self.assertTrue(result.partial)
        on_disk = json.loads((session_dir / "manifest.json").read_text("utf-8"))
        self.assertIsNone(on_disk.get("transcribed_at"))
        self.assertIsNone(on_disk.get("output_dir"))


if __name__ == "__main__":
    unittest.main()
