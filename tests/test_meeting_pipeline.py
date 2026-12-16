"""v1.8.0 Stage 3 TDD: no-caption fallback, meeting intake, meeting_mom preset.

Every test here is offline: yt-dlp, ffmpeg and the four STT providers are
replaced by injected fakes, and temporary folders stand in for ``Output/``,
``data/audio_tmp`` and ``data/stt_checkpoints``.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import tempfile
import threading
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import audio_engine  # noqa: E402
import config_manager  # noqa: E402
import exporters  # noqa: E402
import html_exporter  # noqa: E402
import meeting_intake  # noqa: E402
import orchestration  # noqa: E402
import pdf_exporter  # noqa: E402
import prompt_manager  # noqa: E402
import stt_engine  # noqa: E402
import summarizer  # noqa: E402
import ui_bridge  # noqa: E402
from bridge import media_bridge
from bridge import jobs_bridge
import ytdlp_engine  # noqa: E402

VIDEO_ID = "abcdefghijk"


def write_transcript(
    path: Path,
    *,
    title: str = "Sample Video",
    body: str = "A short English transcript with [00:05] detail.",
    language_line: str = 'language: "en-US"',
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        f'title: "{title}"\n'
        f"{language_line}\n"
        'channel: "Chan"\n'
        'published: "2024-01-02"\n'
        'url: "https://www.youtube.com/watch?v=abcdefghijk"\n'
        'video_id: "abcdefghijk"\n'
        "---\n\n"
        f"# {title}\n\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return path


class FakeCompletion:
    """Capture every chat call and return one deterministic summary."""

    def __init__(self, response: str = "## Executive Summary\nBody.") -> None:
        self.calls: list[dict] = []
        self.response = response

    def __call__(self, resolved, api_key, model, system_prompt, user_prompt, **kwargs):
        self.calls.append({
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "model": model,
        })
        return self.response


class NoCaptionConfigTests(unittest.TestCase):
    def test_defaults_to_on(self):
        self.assertIs(
            config_manager.DEFAULT_CONFIG["auto_transcribe_no_caption"], True
        )

    def test_coerces_strings_and_ints(self):
        cases = {
            "false": False,
            "off": False,
            "0": False,
            0: False,
            "true": True,
            "on": True,
            1: True,
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                config, _ = config_manager.normalize_config(
                    {"auto_transcribe_no_caption": raw}
                )
                self.assertIs(config["auto_transcribe_no_caption"], expected)

    def test_survives_a_config_round_trip(self):
        with tempfile.TemporaryDirectory() as name:
            target = Path(name) / "config.json"
            with patch.object(config_manager, "CONFIG_PATH", target):
                saved = config_manager.save_config(
                    {**config_manager.DEFAULT_CONFIG, "auto_transcribe_no_caption": False}
                )
                loaded, _ = config_manager.load_config()
            self.assertIn("auto_transcribe_no_caption", json.loads(target.read_text("utf-8")))
            self.assertFalse(saved["auto_transcribe_no_caption"])
            self.assertFalse(loaded["auto_transcribe_no_caption"])


class MeetingMomPresetTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.prompts = Path(temporary.name) / "prompts.json"
        patcher = patch.object(prompt_manager, "PROMPTS_PATH", self.prompts)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_is_a_known_builtin_id(self):
        self.assertIn("meeting_mom", config_manager.AI_PRESET_IDS)
        preset = prompt_manager.get_preset("meeting_mom")
        self.assertIsNotNone(preset)
        self.assertEqual(preset["name"], "Minutes of Meeting (MoM)")
        self.assertEqual(preset["file_tag"], "MoM")
        self.assertFalse(preset["customized"])

    def test_structure_matches_the_stage_3_contract(self):
        prompt = prompt_manager.get_preset("meeting_mom")["system_prompt"]
        for heading in (
            "Executive Summary",
            "Key Takeaways",
            "Key Decisions",
            "Action Items",
            "Open Questions & Risks",
        ):
            self.assertIn(heading, prompt)
        # Action items are a strict Markdown table with PIC and Deadline.
        self.assertIn("| Task | PIC / Owner | Deadline | Status/Notes |", prompt)
        self.assertIn("|---|---|---|---|", prompt)
        # Two-rule output language policy (ADR 0006) still applies.
        self.assertIn("TWO-RULE OUTPUT LANGUAGE POLICY", prompt)
        # Never invent facts or names.
        self.assertIn("never invent", prompt.lower())
        # Participant mapping must be conditional on the dialogue.
        self.assertIn("PARTICIPANT LIST", prompt)
        self.assertIn("[Speaker N]", prompt)

    def test_prompt_refresh_adds_it_without_touching_custom_edits(self):
        self.prompts.write_text(
            json.dumps({
                "version": 1,
                "builtin_version": 1,
                "presets": [
                    {
                        "id": "exhaustive",
                        "name": "My Exhaustive",
                        "file_tag": "Exhaustive",
                        "system_prompt": "My own instructions",
                        "customized": True,
                    },
                ],
            }),
            encoding="utf-8",
        )
        presets = {preset["id"]: preset for preset in prompt_manager.load_presets()}
        self.assertIn("meeting_mom", presets)
        self.assertEqual(presets["meeting_mom"]["name"], "Minutes of Meeting (MoM)")
        self.assertEqual(presets["exhaustive"]["system_prompt"], "My own instructions")
        self.assertEqual(
            json.loads(self.prompts.read_text("utf-8"))["builtin_version"],
            prompt_manager.BUILTIN_PROMPTS_VERSION,
        )

    def test_reset_restores_the_builtin_text(self):
        prompt_manager.update_preset("meeting_mom", system_prompt="Custom MoM")
        self.assertEqual(
            prompt_manager.get_preset("meeting_mom")["system_prompt"], "Custom MoM"
        )
        presets = prompt_manager.reset_preset("meeting_mom")
        restored = next(item for item in presets if item["id"] == "meeting_mom")
        self.assertIn("Executive Summary", restored["system_prompt"])
        self.assertFalse(restored["customized"])


class ParticipantContextTests(unittest.TestCase):
    def test_normalizes_a_comma_separated_string(self):
        self.assertEqual(
            prompt_manager.normalize_participants(
                "Pak Vincent, Mbak Wulan; Rafli\nDimas"
            ),
            ["Pak Vincent", "Mbak Wulan", "Rafli", "Dimas"],
        )

    def test_handles_lists_and_drops_duplicates(self):
        self.assertEqual(
            prompt_manager.normalize_participants(["Wulan", " wulan ", "", None]),
            ["Wulan"],
        )
        self.assertEqual(prompt_manager.normalize_participants(None), [])

    def test_caps_count_and_length(self):
        names = prompt_manager.normalize_participants(
            ", ".join(f"Person {index}" for index in range(30))
        )
        self.assertLessEqual(len(names), 12)
        long_name = prompt_manager.normalize_participants("X" * 200)[0]
        self.assertLessEqual(len(long_name), 60)

    def test_context_block_is_explicit_about_no_hallucination(self):
        block = prompt_manager.participant_context(
            ["Pak Vincent", "Mbak Wulan", "Rafli"]
        )
        self.assertIn("Pak Vincent", block)
        self.assertIn("Mbak Wulan", block)
        self.assertIn("[Speaker N]", block)
        self.assertIn("never invent", block.lower())
        self.assertIn("only when", block.lower())
        # No participant list -> no block at all.
        self.assertEqual(prompt_manager.participant_context([]), "")

    def test_system_prompt_appends_participants_after_the_preset(self):
        preset = prompt_manager.get_preset("meeting_mom")
        base = summarizer._system_prompt(preset, None, "en-US")
        with_people = summarizer._system_prompt(
            preset, None, "en-US", None, participants="Pak Vincent, Rafli"
        )
        self.assertTrue(with_people.startswith(base))
        self.assertIn("Pak Vincent", with_people)
        self.assertIn("Rafli", with_people)
        self.assertNotIn("Pak Vincent", base)

    def test_summarize_file_injects_participants_once(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        transcript = write_transcript(
            root / "Output" / "Chan" / "Transcript" / "2024-01-02 - Sample.md"
        )
        fake = FakeCompletion()
        config = {
            **config_manager.DEFAULT_CONFIG,
            "output_dir": str(root / "Output"),
            "ai_active_model": "test-model",
        }
        with patch.object(summarizer, "_chat_completion", side_effect=fake), \
                patch.object(config_manager, "PROMPTS_PATH", root / "prompts.json"):
            result = summarizer.summarize_file(
                transcript,
                config,
                preset_key="meeting_mom",
                participants="Pak Vincent, Mbak Wulan",
            )
        self.assertEqual(result.status, "success", result.message)
        self.assertEqual(len(fake.calls), 1)
        system_prompt = fake.calls[0]["system_prompt"]
        self.assertIn("Pak Vincent", system_prompt)
        self.assertIn("Mbak Wulan", system_prompt)
        self.assertEqual(
            system_prompt.count("PARTICIPANT LIST (optional, provided by the user)"), 1
        )
        saved = result.summary_path.read_text(encoding="utf-8")
        self.assertIn("Minutes of Meeting (MoM)", saved)


class AudioDownloadTests(unittest.TestCase):
    def test_audio_only_command_keeps_anti_429_flags(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name) / "audio"
        folder.mkdir()
        cookies = Path(temporary.name) / "cookies.txt"
        cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
        calls: list[list[str]] = []

        def fake_run(args, **kwargs):
            calls.append(list(args))
            Path(kwargs["cwd"], f"{VIDEO_ID}.webm").write_bytes(b"ID3" + b"x" * 64)
            import subprocess

            return subprocess.CompletedProcess(args, 0, "", "")

        with patch.object(ytdlp_engine, "run_ytdlp", side_effect=fake_run):
            path = ytdlp_engine.download_audio_only(
                VIDEO_ID, temp_dir=folder, cookies_path=str(cookies)
            )
        self.assertEqual(path, folder / f"{VIDEO_ID}.webm")
        args = calls[0]
        self.assertIn("bestaudio/best", args)
        self.assertEqual(args[args.index("-f") + 1], "bestaudio/best")
        self.assertNotIn("--skip-download", args)
        self.assertNotIn("--write-subs", args)
        self.assertIn("--no-playlist", args)
        self.assertEqual(args[-1], ytdlp_engine.youtube_url(VIDEO_ID))
        self.assertIn("--sleep-requests", args)
        self.assertIn("--sleep-subtitles", args)
        self.assertIn("--cookies", args)

    def test_missing_output_file_is_an_audio_download_error(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        import subprocess

        with patch.object(
            ytdlp_engine, "run_ytdlp",
            return_value=subprocess.CompletedProcess([], 0, "", ""),
        ):
            with self.assertRaises(ytdlp_engine.AudioDownloadError):
                ytdlp_engine.download_audio_only(VIDEO_ID, temp_dir=folder)

    def test_429_still_raises_rate_limit_error(self):
        with patch.object(
            ytdlp_engine, "run_ytdlp",
            side_effect=ytdlp_engine.RateLimitError("HTTP 429"),
        ):
            with self.assertRaises(ytdlp_engine.RateLimitError):
                ytdlp_engine.download_audio_only(VIDEO_ID)


def stt_result(
    *,
    provider: str = "gemini",
    model: str = "gemini-3.8-flash",
    text: str = "Halo semua",
    partial: bool = False,
    warnings: list[str] | None = None,
) -> stt_engine.SttResult:
    segments = [stt_engine.TranscriptSegment(0.0, 5.0, "Speaker 1", text)]
    return stt_engine.SttResult(
        provider=provider,
        model=model,
        segments=segments,
        markdown=stt_engine.render_transcript_markdown(segments),
        duration_sec=5.0,
        chunks_completed=1,
        chunks_total=1,
        partial=partial,
        checkpoint_path="",
        warnings=list(warnings or []),
    )


YOUTUBE_INFO = {
    "id": VIDEO_ID,
    "title": "Rapat Mingguan",
    "channel": "Kantor",
    "upload_date": "2026-12-10",
    "duration": 600,
    "webpage_url": "https://www.youtube.com/watch?v=abcdefghijk",
}


class NoCaptionFallbackTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.output = self.root / "Output"
        self.audio_root = self.root / "audio_tmp"
        self.audio_root.mkdir(parents=True)
        self.archive = self.root / "archive.txt"
        self.config = {
            **config_manager.DEFAULT_CONFIG,
            "output_dir": str(self.output),
            "stt_provider": "gemini",
            "stt_language": "id_en",
            "stt_delete_temp_audio": True,
        }
        self.logs: list[str] = []

    def _fallback(self, *, direct=None, download=None, transcribe=None,
                  config=None, cookies_path="", cancel_event=None):
        import contextlib

        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(
                orchestration.stt_engine, "resolve_stt_key",
                return_value=("test-key", "configured", False),
            ))
            stack.enter_context(patch.object(
                config_manager, "ARCHIVE_PATH", self.archive
            ))
            return orchestration.transcribe_video_fallback(
                VIDEO_ID,
                YOUTUBE_INFO,
                dict(config or self.config),
                cookies_path=cookies_path,
                temp_root=self.audio_root,
                log_cb=self.logs.append,
                direct_fn=direct,
                download_fn=download,
                transcribe_fn=transcribe,
                cancel_event=cancel_event,
            )

    def test_gemini_direct_url_wins_and_skips_the_download(self):
        direct_calls: list[str] = []

        def direct_fn(url, api_key, **kwargs):
            direct_calls.append(url)
            return stt_result(text="Direct transcript")

        def download_fn(*args, **kwargs):  # pragma: no cover - must not run
            raise AssertionError("audio download must not run for a public video")

        result = self._fallback(direct=direct_fn, download=download_fn)
        self.assertEqual(direct_calls, [ytdlp_engine.youtube_url(VIDEO_ID)])
        transcript = Path(result["transcript_path"])
        self.assertTrue(transcript.is_file())
        text = transcript.read_text(encoding="utf-8")
        self.assertIn("transcribed_via:", text)
        self.assertIn("gemini", text)
        self.assertIn("Direct transcript", text)
        self.assertIn(VIDEO_ID, self.archive.read_text(encoding="utf-8"))
        self.assertEqual(result["provider"], "gemini")

    def test_direct_failure_falls_back_to_audio_download(self):
        downloaded: list[Path] = []
        transcribed: list[Path] = []

        def direct_fn(url, api_key, **kwargs):
            raise stt_engine.SttError("private or restricted video")

        def download_fn(video_id, folder, cookies):
            path = Path(folder) / f"{video_id}.webm"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"ID3" + b"x" * 128)
            downloaded.append(path)
            return path

        def transcribe_fn(source, workdir, **kwargs):
            transcribed.append(Path(source))
            return stt_result(provider="gemini", text="Fallback transcript")

        result = self._fallback(
            direct=direct_fn, download=download_fn, transcribe=transcribe_fn
        )
        self.assertEqual(len(downloaded), 1)
        self.assertEqual(transcribed, downloaded)
        self.assertTrue(any("falling back" in line.lower() for line in self.logs))
        self.assertIn("Fallback transcript", Path(result["transcript_path"]).read_text("utf-8"))

    def test_non_gemini_provider_skips_the_direct_path(self):
        direct_calls: list[str] = []

        result = self._fallback(
            config={**self.config, "stt_provider": "deepgram"},
            direct=lambda *args, **kwargs: direct_calls.append(args) or stt_result(),
            download=lambda video_id, folder, cookies: Path(folder) / "a.mp3",
            transcribe=lambda source, workdir, **kwargs: stt_result(provider="deepgram"),
        )
        self.assertEqual(direct_calls, [])
        self.assertEqual(result["provider"], "deepgram")

    def test_cookie_gated_video_skips_the_direct_path(self):
        direct_calls: list[str] = []
        self._fallback(
            cookies_path="C:/cookies.txt",
            direct=lambda *args, **kwargs: direct_calls.append(args) or stt_result(),
            download=lambda video_id, folder, cookies: Path(folder) / "a.mp3",
            transcribe=lambda source, workdir, **kwargs: stt_result(),
        )
        self.assertEqual(direct_calls, [])

    def test_missing_key_is_actionable_and_never_downloads(self):
        with patch.object(
            orchestration.stt_engine, "resolve_stt_key",
            return_value=("", "missing", False),
        ):
            with self.assertRaises(orchestration.NoCaptionFallbackError) as raised:
                orchestration.transcribe_video_fallback(
                    VIDEO_ID, YOUTUBE_INFO, dict(self.config),
                    temp_root=self.audio_root,
                    download_fn=lambda *args, **kwargs: (_ for _ in ()).throw(
                        AssertionError("must not download")
                    ),
                )
        message = str(raised.exception)
        self.assertIn("Settings → Transcription", message)
        self.assertIn("gemini", message)

    def test_cancel_before_transcription_writes_nothing_and_keeps_archive_clean(self):
        event = threading.Event()
        event.set()
        result = self._fallback(
            cancel_event=event,
            direct=lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("must not transcribe a cancelled job")
            ),
            download=lambda *args, **kwargs: (_ for _ in ()).throw(
                AssertionError("must not download a cancelled job")
            ),
        )
        self.assertTrue(result["cancelled"])
        self.assertFalse(result["archived"])
        self.assertIsNone(result["transcript_path"])
        self.assertFalse(self.archive.exists())
        self.assertTrue(result["workdir"])

    def test_cancel_during_stt_writes_no_transcript_and_no_archive(self):
        event = threading.Event()
        downloads: list[Path] = []

        def download_fn(video_id, folder, cookies):
            path = Path(folder) / f"{video_id}.webm"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"ID3" + b"x" * 128)
            downloads.append(path)
            return path

        def transcribe_fn(source, workdir, **kwargs):
            kwargs["cancel_event"].set()
            return stt_result()

        result = self._fallback(
            download=download_fn, transcribe=transcribe_fn, cancel_event=event
        )
        self.assertTrue(result["cancelled"])
        self.assertFalse(result["archived"])
        self.assertIsNone(result["transcript_path"])
        self.assertFalse(self.archive.exists())
        # Resume state is preserved for a later run.
        self.assertTrue(downloads[0].is_file())
        self.assertTrue(result["workdir"])

    def test_partial_result_writes_transcript_but_never_archives(self):
        downloads: list[Path] = []

        def download_fn(video_id, folder, cookies):
            path = Path(folder) / f"{video_id}.webm"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"ID3" + b"x" * 128)
            downloads.append(path)
            return path

        result = self._fallback(
            download=download_fn,
            transcribe=lambda source, workdir, **kwargs: stt_result(partial=True),
        )
        self.assertFalse(result["cancelled"])
        self.assertTrue(result["partial"])
        self.assertFalse(result["archived"])
        transcript = Path(result["transcript_path"])
        self.assertTrue(transcript.is_file())
        self.assertFalse(self.archive.exists())
        joined = " ".join(result["warnings"]).lower()
        self.assertIn("archive", joined)
        self.assertIn("resume", joined)
        self.assertTrue(downloads[0].is_file())

    def test_partial_stt_keeps_temp_audio_for_resume(self):
        downloads: list[Path] = []

        def download_fn(video_id, folder, cookies):
            path = Path(folder) / f"{video_id}.webm"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"ID3" + b"x" * 128)
            downloads.append(path)
            return path

        result = self._fallback(
            download=download_fn,
            transcribe=lambda source, workdir, **kwargs: stt_result(partial=True),
        )
        self.assertTrue(result["partial"])
        self.assertTrue(downloads[0].is_file())
        self.assertIn("kept", " ".join(result.get("warnings") or []).lower())

    def test_complete_stt_cleans_temp_audio(self):
        downloads: list[Path] = []

        def download_fn(video_id, folder, cookies):
            path = Path(folder) / f"{video_id}.webm"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"ID3" + b"x" * 128)
            downloads.append(path)
            return path

        with patch.object(orchestration.audio_engine, "cleanup_audio_workdir",
                          side_effect=lambda path: Path(path).exists() and __import__("shutil").rmtree(path) is None):
            result = self._fallback(
                download=download_fn,
                transcribe=lambda source, workdir, **kwargs: stt_result(),
            )
        self.assertFalse(result["partial"])
        self.assertFalse(downloads[0].parent.exists())


class PrepareAudioTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workdir = self.root / "work"
        self.workdir.mkdir()

    def test_ffmpeg_available_extracts_voice_then_chunks(self):
        source = self.root / "meeting.mp4"
        source.write_bytes(b"video")
        voice = self.root / "meeting.voice.mp3"
        voice.write_bytes(b"ID3" + b"v" * 32)
        chunk = audio_engine.AudioChunk(0, voice, 0.0, 10.0, voice.stat().st_size)
        with patch.object(
            meeting_intake.audio_engine, "extract_voice_audio",
            return_value=audio_engine.AudioAsset(voice, 10.0, voice.stat().st_size),
        ) as extract, patch.object(
            meeting_intake.audio_engine, "split_audio_chunks", return_value=[chunk]
        ) as split:
            prepared = meeting_intake.prepare_audio(
                source, self.workdir, ffmpeg_available=True
            )
        extract.assert_called_once()
        split.assert_called_once()
        self.assertEqual(prepared.chunks, [chunk])
        self.assertFalse(prepared.direct)
        self.assertEqual(prepared.duration_sec, 10.0)

    def test_small_native_audio_passes_through_without_ffmpeg(self):
        source = self.root / "voice.mp3"
        source.write_bytes(b"ID3" + b"x" * 256)
        prepared = meeting_intake.prepare_audio(
            source, self.workdir, ffmpeg_available=False
        )
        self.assertTrue(prepared.direct)
        self.assertEqual(len(prepared.chunks), 1)
        self.assertEqual(prepared.chunks[0].path, source)
        self.assertEqual(prepared.chunks[0].start_sec, 0.0)

    def test_large_native_audio_requires_ffmpeg(self):
        source = self.root / "long.mp3"
        source.write_bytes(b"ID3" + b"x" * (18 * 1024 * 1024 + 8))
        with self.assertRaises(meeting_intake.MediaIntakeError) as raised:
            meeting_intake.prepare_audio(source, self.workdir, ffmpeg_available=False)
        self.assertIn("Settings → Engine", str(raised.exception))

    def test_video_without_ffmpeg_is_actionable(self):
        source = self.root / "meeting.mov"
        source.write_bytes(b"video")
        with self.assertRaises(meeting_intake.MediaIntakeError) as raised:
            meeting_intake.prepare_audio(source, self.workdir, ffmpeg_available=False)
        self.assertIn("Settings → Engine", str(raised.exception))


class BridgeNoCaptionTests(unittest.TestCase):
    """The download worker must keep the caption path untouched and fall back on STT."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.output = self.root / "Output"
        self.events: list[tuple[str, dict]] = []
        config = {
            "cooldown_min_sec": 0,
            "cooldown_max_sec": 0,
            "output_dir": str(self.output),
            "ai_auto_summarize": False,
        }
        self.bridge = ui_bridge.UiBridge(
            config=config,
            emit=lambda kind, payload: self.events.append((kind, payload)),
        )

    def _run(self, *, track=None, fallback=None, extra_config=None):
        import contextlib

        if extra_config:
            self.bridge.config = config_manager.normalize_config(
                {**self.bridge.config, **extra_config}
            )[0]
        caption = self.root / "caption.json3"
        caption.write_text("{}", encoding="utf-8")
        written = self.output / "Chan" / "Transcript" / "2026-12-10 - Rapat.md"
        written.parent.mkdir(parents=True, exist_ok=True)
        written.write_text("# Rapat\n", encoding="utf-8")
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(
                ui_bridge.engine, "fetch_metadata", return_value=YOUTUBE_INFO
            ))
            stack.enter_context(patch.object(
                ui_bridge.engine, "select_caption_track", return_value=track
            ))
            stack.enter_context(patch.object(jobs_bridge, "record_error"))
            if track is not None:
                stack.enter_context(patch.object(
                    ui_bridge.engine, "download_captions", return_value=caption
                ))
                stack.enter_context(patch.object(jobs_bridge, "parse_caption_file", return_value=[]))
                stack.enter_context(patch.object(
                    jobs_bridge, "build_paragraphs",
                    return_value=[{"title": "Transcript", "start_sec": 0, "paragraphs": []}],
                ))
                stack.enter_context(patch.object(
                    jobs_bridge, "write_all", return_value={"md": written}
                ))
            fallback_mock = stack.enter_context(patch.object(
                jobs_bridge, "transcribe_video_fallback",
                side_effect=fallback,
            ))
            self.bridge._run_download([VIDEO_ID], dict(self.bridge.config))
        return fallback_mock

    @staticmethod
    def _logs(events):
        return [payload["message"] for kind, payload in events if kind == "log"]

    def _counts(self):
        states = [
            payload for kind, payload in self.events if kind == "job_state"
        ]
        return states[-1]["counts"] if states else {}

    def test_caption_path_never_calls_the_stt_fallback(self):
        track = {
            "lang": "en", "source": "manual", "source_kind": "manual",
            "write_flag": "--write-subs", "sub_langs": "en", "sub_format": "json3/vtt",
        }
        fallback = self._run(track=track)
        fallback.assert_not_called()
        self.assertEqual(self._counts().get("success"), 1)

    def test_no_caption_with_toggle_off_still_skips(self):
        fallback = self._run(
            track=None, extra_config={"auto_transcribe_no_caption": False}
        )
        fallback.assert_not_called()
        self.assertEqual(self._counts().get("skipped"), 1)
        self.assertIn(f"Skipped {VIDEO_ID}: no captions available", self._logs(self.events))

    def test_no_caption_fallback_saves_transcript_and_continues(self):
        transcript = self.output / "Chan" / "Transcript" / "2026-12-10 - Rapat.md"
        transcript.parent.mkdir(parents=True, exist_ok=True)
        transcript.write_text("# Rapat\n", encoding="utf-8")

        def fallback(*args, **kwargs):
            return {
                "transcript_path": transcript,
                "provider": "gemini",
                "model": "gemini-3.8-flash",
                "partial": False,
                "chunks_completed": 1,
                "chunks_total": 1,
                "duration_sec": 600.0,
                "workdir": str(self.root / "audio"),
                "warnings": [],
            }

        called = self._run(track=None, fallback=fallback)
        called.assert_called_once()
        stages = [
            payload.get("stage") for kind, payload in self.events if kind == "job_state"
        ]
        self.assertIn("transcribing", stages)
        self.assertEqual(self._counts().get("success"), 1)
        self.assertTrue(any(
            f"Saved: {transcript.name}" in line for line in self._logs(self.events)
        ))

    def test_missing_stt_key_is_actionable_and_counted_as_skipped(self):
        def fallback(*args, **kwargs):
            raise orchestration.NoCaptionFallbackError(
                "No captions are available and the gemini STT key is missing. "
                "Add it in Settings → Transcription to transcribe this video automatically."
            )

        self._run(track=None, fallback=fallback)
        self.assertEqual(self._counts().get("skipped"), 1)
        logs = " ".join(self._logs(self.events))
        self.assertIn("Settings → Transcription", logs)

    def test_cancelled_fallback_stops_the_batch_as_cancelled(self):
        def fallback(*args, **kwargs):
            self.bridge._cancel_event.set()
            return {
                "cancelled": True,
                "archived": False,
                "transcript_path": None,
                "provider": "gemini",
                "model": "gemini-3.8-flash",
                "partial": True,
                "chunks_completed": 0,
                "chunks_total": 1,
                "duration_sec": 600.0,
                "workdir": str(self.root / "audio"),
                "warnings": ["Temporary audio kept for resume"],
            }

        called = self._run(track=None, fallback=fallback)
        called.assert_called_once()
        counts = self._counts()
        self.assertEqual(counts.get("cancelled"), 1)
        self.assertEqual(counts.get("success"), 0)
        self.assertEqual(counts.get("skipped"), 0)
        self.assertFalse(any(
            "Saved:" in line for line in self._logs(self.events)
        ))
        final = [payload for kind, payload in self.events if kind == "job_state"][-1]
        self.assertEqual(final["status"], "cancelled")

    def test_fallback_summary_flows_into_the_existing_pipeline(self):
        transcript = self.output / "Chan" / "Transcript" / "2026-12-10 - Rapat.md"
        transcript.parent.mkdir(parents=True, exist_ok=True)
        transcript.write_text("# Rapat\n", encoding="utf-8")

        def fallback(*args, **kwargs):
            return {
                "transcript_path": transcript,
                "provider": "gemini",
                "model": "gemini-3.8-flash",
                "partial": False,
                "chunks_completed": 1,
                "chunks_total": 1,
                "duration_sec": 600.0,
                "workdir": str(self.root / "audio"),
                "warnings": [],
            }

        summarized: list[Path] = []

        def fake_post(path, config, **kwargs):
            summarized.append(Path(path))
            return True

        with patch.object(jobs_bridge, "run_post_download_ai", side_effect=fake_post):
            self._run(
                track=None,
                fallback=fallback,
                extra_config={"ai_auto_summarize": True},
            )
        self.assertEqual(summarized, [transcript])


class MediaIntakeValidationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_validates_supported_files(self):
        media = self.root / "Rapat_Mingguan.mp4"
        media.write_bytes(b"data" * 32)
        info = meeting_intake.validate_media_file(media)
        self.assertEqual(info["name"], "Rapat_Mingguan.mp4")
        self.assertEqual(info["ext"], ".mp4")
        self.assertEqual(info["size_bytes"], media.stat().st_size)
        self.assertEqual(info["path"], str(media.resolve()))
        self.assertEqual(info["title"], "Rapat Mingguan")

    def test_rejects_unknown_extension_with_the_supported_list(self):
        media = self.root / "notes.txt"
        media.write_text("hello", encoding="utf-8")
        with self.assertRaises(meeting_intake.MediaIntakeError) as raised:
            meeting_intake.validate_media_file(media)
        self.assertIn(".mp4", str(raised.exception))
        self.assertIn(".opus", str(raised.exception))

    def test_rejects_missing_and_empty_files(self):
        with self.assertRaises(meeting_intake.MediaIntakeError):
            meeting_intake.validate_media_file(self.root / "missing.mp3")
        empty = self.root / "empty.wav"
        empty.write_bytes(b"")
        with self.assertRaises(meeting_intake.MediaIntakeError) as raised:
            meeting_intake.validate_media_file(empty)
        self.assertIn("empty", str(raised.exception).lower())

    def test_routes_meetings_and_local_media(self):
        day = __import__("datetime").date(2026, 12, 12)
        meeting = meeting_intake.media_output_plan(
            self.root / "Output", "meeting", "Weekly Sync: Q4 / Review", day=day
        )
        self.assertEqual(
            meeting["document_dir"],
            self.root / "Output" / "_Meetings" / "2026-12-12_Weekly Sync Q4 Review",
        )
        self.assertEqual(
            meeting["transcript_path"].name, "Weekly Sync Q4 Review.md"
        )
        self.assertEqual(
            meeting["transcript_path"].parent,
            meeting["document_dir"] / "Transcript",
        )
        self.assertEqual(meeting["summary_dir"], meeting["document_dir"] / "Summary")

        local = meeting_intake.media_output_plan(
            self.root / "Output", "local_media", "Podcast Episode 12", day=day
        )
        self.assertEqual(
            local["document_dir"],
            self.root / "Output" / "_LocalMedia" / "Podcast Episode 12",
        )
        self.assertNotIn("2026-12-12", local["document_dir"].name)

    def test_unknown_mode_is_rejected(self):
        with self.assertRaises(meeting_intake.MediaIntakeError):
            meeting_intake.resolve_mode("webinar")

    def test_render_round_trips_through_the_transcript_parser(self):
        markdown = meeting_intake.render_stt_transcript_markdown(
            title="Weekly Sync",
            date="2026-12-12",
            channel="Meetings",
            body="[00:00] **[Speaker 1]**: Halo semua",
            mode="meeting",
            participants="Pak Vincent, Mbak Wulan",
            provider="deepgram",
            model="nova-3",
            duration_sec=3725.0,
            language="id_en",
            source_type="meeting",
            source_name="rapat.mp4",
        )
        target = self.root / "Output" / "_Meetings" / "2026-12-12_Weekly Sync" / "Transcript" / "Weekly Sync.md"
        target.parent.mkdir(parents=True)
        target.write_text(markdown, encoding="utf-8")
        parsed = summarizer.parse_transcript_markdown(target)
        self.assertEqual(parsed.title, "Weekly Sync")
        self.assertEqual(parsed.date_str, "2026-12-12")
        self.assertEqual(parsed.channel, "Meetings")
        self.assertEqual(parsed.video_id, "")
        self.assertEqual(parsed.video_url, "")
        self.assertIn("Speaker 1", parsed.body_text)
        self.assertIn("Participants:", markdown)
        self.assertIn("deepgram", markdown)
        self.assertIn("1:02:05", markdown)


class MediaPipelineTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        # Canonical long form: the CI temp root can be an 8.3 short path.
        self.root = Path(temporary.name).resolve()
        self.output = self.root / "Output"
        self.workdir = self.root / "audio-work"
        self.workdir.mkdir()
        self.config = {
            **config_manager.DEFAULT_CONFIG,
            "output_dir": str(self.output),
            "stt_provider": "gemini",
            "stt_delete_temp_audio": True,
        }
        self.progress: list[str] = []
        self.summarized: list[dict] = []

    def _summary(self, transcript: Path, config, **kwargs):
        preset = prompt_manager.get_preset(kwargs.get("preset_key") or "meeting_mom")
        summary = transcript.parent.parent / "Summary" / f"{transcript.stem}_{preset['id']}.md"
        summary.parent.mkdir(parents=True, exist_ok=True)
        summary.write_text(f"# Summary: {transcript.stem}\n\nBody\n", encoding="utf-8")
        self.summarized.append({"path": transcript, **kwargs})
        return summarizer.SummaryResult(
            "success", transcript, summary, preset["id"], preset["file_tag"], 1, "ok"
        )

    def _run(self, media: Path, **kwargs):
        import contextlib

        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(
                orchestration.stt_engine, "resolve_stt_key",
                return_value=("test-key", "configured", False),
            ))
            transcribe = stack.enter_context(patch.object(
                orchestration, "transcribe_media_source",
                side_effect=self._transcribe,
            ))
            result = orchestration.run_media_pipeline(
                media,
                self.config,
                workdir=self.workdir,
                progress_cb=self.progress.append,
                summarize_fn=self._summary,
                export_fn=lambda *args, **kwargs: None,
                **kwargs,
            )
        return result, transcribe

    def _transcribe(self, source, workdir, **kwargs):
        return stt_result(provider="gemini", text="[00:01] **[Speaker 1]**: Halo semua")

    def test_meeting_pipeline_writes_transcript_and_mom_summary(self):
        media = self.root / "rapat.mp4"
        media.write_bytes(b"video")
        result, _ = self._run(
            media,
            mode="meeting",
            title="Weekly Sync",
            participants="Pak Vincent, Mbak Wulan",
            preset_id="meeting_mom",
            auto_summarize=True,
        )
        self.assertTrue(result.ok, result.message)
        expected = self.output / "_Meetings" / __import__("datetime").date.today().strftime("%Y-%m-%d_Weekly Sync") / "Transcript" / "Weekly Sync.md"
        self.assertEqual(Path(result.transcript_path), expected)
        text = expected.read_text(encoding="utf-8")
        self.assertIn("mode: \"meeting\"", text)
        self.assertIn("Pak Vincent", text)
        self.assertEqual(self.summarized[0]["preset_key"], "meeting_mom")
        self.assertEqual(self.summarized[0]["participants"], "Pak Vincent, Mbak Wulan")
        self.assertTrue(Path(result.summary_path).is_file())
        joined = " | ".join(self.progress)
        for needle in ("Extracting", "Transcribing", "Saving transcript", "Summarizing", "Exporting"):
            self.assertIn(needle, joined)
        self.assertFalse(self.workdir.exists())

    def test_local_media_pipeline_routes_under_local_media(self):
        media = self.root / "Podcast Episode 12.mp3"
        media.write_bytes(b"ID3")
        result, _ = self._run(
            media, mode="local_media", preset_id="brief", auto_summarize=False
        )
        self.assertTrue(result.ok, result.message)
        expected = self.output / "_LocalMedia" / "Podcast Episode 12" / "Transcript" / "Podcast Episode 12.md"
        self.assertEqual(Path(result.transcript_path), expected)
        self.assertFalse((self.output / "_Meetings").exists())
        self.assertIsNone(result.summary_path)

    def test_two_hour_meeting_runs_end_to_end_with_mocked_stt(self):
        media = self.root / "Rapat Dua Jam.mp4"
        media.write_bytes(b"video")
        segments = [
            stt_engine.TranscriptSegment(
                float(start), float(start + 60), f"Speaker {(start // 600) % 2 + 1}",
                f"Diskusi menit {start // 60}",
            )
            for start in range(0, 7200, 900)
        ]
        long_result = stt_engine.SttResult(
            provider="deepgram",
            model="nova-3",
            segments=segments,
            markdown=stt_engine.render_transcript_markdown(segments),
            duration_sec=7200.0,
            chunks_completed=8,
            chunks_total=8,
        )

        with patch.object(
            orchestration, "transcribe_media_source", return_value=long_result
        ) as transcribe, patch.object(
            orchestration.stt_engine, "resolve_stt_key",
            return_value=("test-key", "configured", False),
        ):
            result = orchestration.run_media_pipeline(
                media, {**self.config, "stt_provider": "deepgram"},
                mode="meeting", title="Rapat Dua Jam",
                participants="Pak Vincent, Mbak Wulan",
                workdir=self.workdir,
                summarize_fn=self._summary,
                export_fn=lambda *args, **kwargs: None,
            )
        self.assertTrue(result.ok, result.message)
        transcribe.assert_called_once()
        self.assertEqual(result.provider, "deepgram")
        self.assertEqual(result.model, "nova-3")
        transcript = Path(result.transcript_path).read_text(encoding="utf-8")
        self.assertIn("2:00:00", transcript)
        self.assertIn("Diskusi menit 105", transcript)
        self.assertTrue(Path(result.summary_path).name.endswith("_meeting_mom.md"))
        self.assertEqual(
            Path(result.summary_path).parent,
            Path(result.document_dir) / "Summary",
        )

    def test_ffmpeg_missing_video_fails_with_settings_engine(self):
        media = self.root / "rapat.mp4"
        media.write_bytes(b"video")
        with patch.object(
            orchestration.audio_engine, "get_ffmpeg_status",
            return_value=audio_engine.FfmpegStatus(False, "missing", "", "", True),
        ):
            with self.assertRaises(meeting_intake.MediaIntakeError) as raised:
                orchestration.transcribe_media_source(
                    media, self.workdir, config=self.config,
                    provider="gemini", api_key="test-key",
                )
        self.assertIn("Settings → Engine", str(raised.exception))

    def test_partial_transcription_keeps_the_workdir(self):
        media = self.root / "rapat.mp4"
        media.write_bytes(b"video")

        def transcribe(source, workdir, **kwargs):
            return stt_result(partial=True, warnings=["Chunk 2/2 failed"])

        with patch.object(orchestration, "transcribe_media_source", side_effect=transcribe), \
                patch.object(
                    orchestration.stt_engine, "resolve_stt_key",
                    return_value=("test-key", "configured", False),
                ):
            result = orchestration.run_media_pipeline(
                media, self.config, mode="meeting", title="Weekly Sync",
                workdir=self.workdir, summarize_fn=self._summary, auto_summarize=False,
            )
        self.assertTrue(result.ok)
        self.assertTrue(result.partial)
        self.assertTrue(self.workdir.exists())
        self.assertTrue(any("kept" in warning.lower() for warning in result.warnings))

    def test_missing_stt_key_is_actionable(self):
        media = self.root / "rapat.mp4"
        media.write_bytes(b"video")
        with patch.object(
            orchestration.stt_engine, "resolve_stt_key",
            return_value=("", "missing", False),
        ):
            with self.assertRaises(meeting_intake.MediaIntakeError) as raised:
                orchestration.run_media_pipeline(
                    media, self.config, mode="meeting", title="Weekly Sync",
                    workdir=self.workdir, summarize_fn=self._summary,
                )
        self.assertIn("Settings → Transcription", str(raised.exception))


class LibraryAndExportParityTests(unittest.TestCase):
    """_Meetings/_LocalMedia documents must behave like any other library item."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.output = self.root / "Output"
        self.config = {**config_manager.DEFAULT_CONFIG, "output_dir": str(self.output)}
        self.transcript = (
            self.output / "_Meetings" / "2026-12-12_Weekly Sync"
            / "Transcript" / "Weekly Sync.md"
        )
        self.transcript.parent.mkdir(parents=True)
        self.transcript.write_text(
            meeting_intake.render_stt_transcript_markdown(
                title="Weekly Sync",
                date="2026-12-12",
                channel="Meetings",
                body="[00:00] **[Speaker 1]**: Halo semua",
                mode="meeting",
                participants="Pak Vincent, Mbak Wulan",
                provider="deepgram",
                model="nova-3",
                duration_sec=600.0,
                language="id_en",
                source_type="meeting",
                source_name="rapat.mp4",
            ),
            encoding="utf-8",
        )
        self.summary = (
            self.output / "_Meetings" / "2026-12-12_Weekly Sync"
            / "Summary" / "Weekly Sync_meeting_mom.md"
        )
        self.summary.parent.mkdir(parents=True)
        self.summary.write_text(
            "# Summary: Weekly Sync\n\n"
            "- **Title:** Weekly Sync\n"
            "- **Channel:** Meetings\n"
            "- **Date:** 2026-12-12\n"
            "- **Preset:** Minutes of Meeting (MoM) [MoM]\n\n"
            "---\n\n## Executive Summary\n\nAligned on the Q4 plan.\n\n"
            "| Task | PIC / Owner | Deadline | Status/Notes |\n"
            "|---|---|---|---|\n"
            "| Send deck | Rafli | 2026-12-15 | Draft |\n",
            encoding="utf-8",
        )

    def test_library_scans_meeting_events_and_attaches_the_summary(self):
        import library_index

        library = library_index.scan_library(self.config)
        self.assertEqual(library["count"], 1, library)
        item = library["items"][0]
        self.assertEqual(item["title"], "Weekly Sync")
        self.assertEqual(item["date"], "2026-12-12")
        self.assertEqual(item["channel"], "Meetings")
        self.assertEqual(item["video_id"], "")
        self.assertEqual(item["url"], "")
        self.assertIsNone(item["thumbnail_path"])
        self.assertEqual(item["transcript_path"], str(self.transcript.resolve()))
        self.assertEqual(len(item["summaries"]), 1)
        self.assertEqual(item["summaries"][0]["md_path"], str(self.summary.resolve()))
        self.assertEqual(item["summaries"][0]["preset_tag"], "meeting_mom")

    def test_library_scans_local_media_documents(self):
        import library_index

        local = (
            self.output / "_LocalMedia" / "Podcast Episode 12"
            / "Transcript" / "Podcast Episode 12.md"
        )
        local.parent.mkdir(parents=True)
        local.write_text(
            meeting_intake.render_stt_transcript_markdown(
                title="Podcast Episode 12",
                date="2026-12-11",
                channel="Local Media",
                body="[00:00] Text",
                mode="local_media",
                provider="assemblyai",
                model="universal-2",
                source_type="local_media",
            ),
            encoding="utf-8",
        )
        library = library_index.scan_library(self.config)
        titles = {item["title"] for item in library["items"]}
        self.assertIn("Podcast Episode 12", titles)
        self.assertIn("Weekly Sync", titles)

    def test_discover_transcripts_walks_event_folders(self):
        from exporters import discover_transcripts

        found = discover_transcripts(self.output)
        self.assertIn(self.transcript, found)
        self.assertNotIn(self.summary, found)

    def test_bridge_reads_a_meeting_document(self):
        bridge = ui_bridge.UiBridge(config=self.config)
        result = bridge.read_library_document(str(self.transcript))
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["metadata"]["title"], "Weekly Sync")
        self.assertEqual(result["data"]["metadata"]["url"], "")
        self.assertEqual(result["data"]["metadata"]["video_id"], "")

    def test_media_summary_target_uses_safe_title_and_preset(self):
        fake = FakeCompletion("## Executive Summary\nDone.")
        with patch.object(summarizer, "_chat_completion", side_effect=fake), \
                patch.object(config_manager, "PROMPTS_PATH", self.root / "prompts.json"):
            result = summarizer.summarize_file(
                self.transcript, self.config, preset_key="meeting_mom", overwrite=True
            )
        self.assertEqual(result.status, "success", result.message)
        self.assertEqual(Path(result.summary_path), self.summary)

    def test_html_pdf_obsidian_and_notion_export_the_media_summary(self):
        import notion_exporter
        import obsidian_exporter

        html_result = html_exporter.export_markdown_to_html(
            self.summary, output_root=self.output
        )
        self.assertTrue(html_result.ok, html_result.message)
        self.assertTrue(Path(html_result.path).is_file())

        pdf_result = pdf_exporter.export_markdown_to_pdf(self.summary)
        self.assertTrue(pdf_result.ok, pdf_result.message)
        self.assertTrue(Path(pdf_result.pdf_path).is_file())

        vault = self.root / "vault"
        vault.mkdir()
        obsidian_result = obsidian_exporter.export_summary_to_obsidian(
            self.summary,
            vault_dir=vault,
            subfolder="YTTranscript",
            config=self.config,
        )
        self.assertTrue(obsidian_result.ok, obsidian_result.message)
        exported = Path(obsidian_result.path).read_text(encoding="utf-8")
        self.assertIn('title: "Weekly Sync"', exported)
        self.assertIn('video_id: ""', exported)
        self.assertIn('source_url: ""', exported)

        captured: dict = {}

        def fake_create(title, blocks, parent_id="", parent_type="page", token="", **kwargs):
            captured["title"] = title
            captured["blocks"] = blocks
            return notion_exporter.NotionExportResult(
                True, page_id="p1", page_url="https://notion.so/p1",
                message="ok", blocks_count=len(blocks),
            )

        with patch.object(notion_exporter, "create_notion_page", side_effect=fake_create):
            notion_result = notion_exporter.export_summary_to_notion(
                self.summary, config=self.config
            )
        self.assertTrue(notion_result.ok, notion_result.message)
        self.assertEqual(captured["title"], "Weekly Sync")
        self.assertTrue(captured["blocks"])
        flat = json.dumps(captured["blocks"], ensure_ascii=False)
        self.assertIn("Send deck", flat)
        self.assertIn("Rafli", flat)
        self.assertIn("2026-12-15", flat)


class BridgeMediaTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.output = self.root / "Output"
        self.media = self.root / "Rapat_Mingguan.mp4"
        self.media.write_bytes(b"video" * 100)
        self.events: list[tuple[str, dict]] = []

    def _bridge(self, selected=None):
        return ui_bridge.UiBridge(
            config={"output_dir": str(self.output), "stt_provider": "gemini"},
            emit=lambda kind, payload: self.events.append((kind, payload)),
            dialog_handler=lambda kind: selected,
        )

    @staticmethod
    def _wait(predicate, timeout=3.0):
        import time

        deadline = time.time() + timeout
        while time.time() < deadline:
            if predicate():
                return True
            time.sleep(0.02)
        return predicate()

    def _states(self):
        return [payload for kind, payload in self.events if kind == "job_state"]

    def test_pick_media_file_returns_display_metadata(self):
        result = self._bridge([str(self.media)]).pick_media_file()
        self.assertTrue(result["ok"], result)
        data = result["data"]
        self.assertEqual(data["path"], str(self.media.resolve()))
        self.assertEqual(data["name"], "Rapat_Mingguan.mp4")
        self.assertEqual(data["ext"], ".mp4")
        self.assertEqual(data["size_bytes"], self.media.stat().st_size)
        self.assertEqual(data["title"], "Rapat Mingguan")

    def test_pick_media_file_cancel_returns_none(self):
        result = self._bridge(None).pick_media_file()
        self.assertTrue(result["ok"], result)
        self.assertIsNone(result["data"])

    def test_start_media_job_runs_pipeline_and_reports_document_dir(self):
        document_dir = self.output / "_Meetings" / "2026-12-12_Weekly Sync"
        transcript = document_dir / "Transcript" / "Weekly Sync.md"
        transcript.parent.mkdir(parents=True)
        transcript.write_text("# Weekly Sync\n", encoding="utf-8")
        captured: dict = {}

        def fake_pipeline(path, config, **kwargs):
            captured.update(kwargs)
            return orchestration.MediaJobResult(
                ok=True,
                transcript_path=transcript,
                summary_path=None,
                document_dir=document_dir,
                provider="gemini",
                model="gemini-3.8-flash",
                message="Transcript saved.",
            )

        bridge = self._bridge()
        with patch.object(media_bridge, "run_media_pipeline", side_effect=fake_pipeline):
            started = bridge.start_media_job({
                "file_path": str(self.media),
                "mode": "meeting",
                "title": "Weekly Sync",
                "participants": "Pak Vincent, Rafli",
                "preset_id": "meeting_mom",
                "auto_summarize": True,
            })
        self.assertTrue(started["ok"], started)
        self.assertTrue(started["data"]["started"])
        self.assertTrue(self._wait(lambda: any(
            state.get("status") == "done" for state in self._states()
        )), self.events)
        self.assertEqual(captured["mode"], "meeting")
        self.assertEqual(captured["preset_id"], "meeting_mom")
        self.assertEqual(captured["participants"], "Pak Vincent, Rafli")
        self.assertTrue(captured["auto_summarize"])
        final = self._states()[-1]
        self.assertEqual(final["job"], "media")
        self.assertEqual(final["result_dir"], str(document_dir.resolve()))
        self.assertEqual(final["counts"]["success"], 1)
        self.assertIsNone(bridge.job_controller.active_job)

    def test_start_media_job_rejects_unsupported_files(self):
        bad = self.root / "notes.txt"
        bad.write_text("x", encoding="utf-8")
        bridge = self._bridge()
        result = bridge.start_media_job({"file_path": str(bad), "mode": "meeting"})
        self.assertFalse(result["ok"], result)
        self.assertIsNone(bridge.job_controller.active_job)

    def test_start_media_job_holds_the_single_job_lock(self):
        bridge = self._bridge()
        bridge.job_controller.try_acquire("download")
        result = bridge.start_media_job({"file_path": str(self.media)})
        self.assertFalse(result["ok"], result)
        self.assertIn("download", result["error"])
        bridge.job_controller.release("download")

    def test_download_batch_is_rejected_while_a_media_job_runs(self):
        media = self.root / "rapat.mp3"
        media.write_bytes(b"ID3")
        gate = threading.Event()
        events: list[tuple[str, dict]] = []
        bridge = ui_bridge.UiBridge(
            config={"output_dir": str(self.output)},
            emit=lambda kind, payload: events.append((kind, payload)),
            dialog_handler=lambda kind: None,
        )

        def blocking_pipeline(path, config, **kwargs):
            gate.wait(3)
            return orchestration.MediaJobResult(ok=True, message="ok")

        with patch.object(media_bridge, "run_media_pipeline", side_effect=blocking_pipeline):
            started = bridge.start_media_job({"file_path": str(media)})
            self.assertTrue(started["ok"], started)
            rejected = bridge.start_download_batch("https://youtu.be/abcdefghijk")
            self.assertFalse(rejected["ok"], rejected)
            self.assertIn("media", rejected["error"])
            gate.set()
            deadline = __import__("time").time() + 3
            while __import__("time").time() < deadline:
                if bridge.job_controller.active_job is None:
                    break
                __import__("time").sleep(0.02)
        self.assertIsNone(bridge.job_controller.active_job)

    def test_start_media_job_defaults_to_meeting_and_mom_preset(self):
        captured: dict = {}

        def fake_pipeline(path, config, **kwargs):
            captured.update(kwargs)
            return orchestration.MediaJobResult(ok=True, message="ok")

        bridge = self._bridge()
        with patch.object(media_bridge, "run_media_pipeline", side_effect=fake_pipeline):
            result = bridge.start_media_job({"file_path": str(self.media)})
        self.assertTrue(result["ok"], result)
        self.assertTrue(self._wait(lambda: bool(captured)), self.events)
        self.assertEqual(captured["mode"], "meeting")
        self.assertEqual(captured["preset_id"], "meeting_mom")
        self.assertTrue(captured["auto_summarize"])


class MediaDialogContractTests(unittest.TestCase):
    """Point 3: the native filter must parse in pywebview and cancel must be inert."""

    def test_media_filter_is_a_valid_pywebview_filter(self):
        try:
            from webview.util import parse_file_type
        except Exception:  # pragma: no cover - pywebview is a runtime dependency
            self.skipTest("pywebview is not installed")
        filters = ui_bridge.UiBridge._file_types("media", False)
        self.assertTrue(filters)
        description, extensions = parse_file_type(filters[0])
        self.assertIn("Audio", description)
        for ext in (
            "*.mp4", "*.mkv", "*.webm", "*.mov", "*.m4a",
            "*.mp3", "*.wav", "*.ogg", "*.opus", "*.flac",
        ):
            self.assertIn(ext, extensions)

    def test_pick_media_file_cancel_shapes_are_not_errors(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        for selected in (None, (), []):
            with self.subTest(selected=selected):
                bridge = ui_bridge.UiBridge(
                    config={"output_dir": temporary.name},
                    dialog_handler=lambda kind, value=selected: value,
                )
                result = bridge.pick_media_file()
                self.assertTrue(result["ok"], result)
                self.assertIsNone(result["data"])

    def test_pick_media_file_accepts_a_single_string_path(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        media = Path(temporary.name) / "rapat.mp3"
        media.write_bytes(b"ID3")
        bridge = ui_bridge.UiBridge(
            config={"output_dir": temporary.name},
            dialog_handler=lambda kind: str(media),
        )
        result = bridge.pick_media_file()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["path"], str(media.resolve()))


class JobLockTests(unittest.TestCase):
    """Point 1: one guard, and a mismatched release can never unlock a job."""

    def test_release_with_a_different_name_does_not_unlock(self):
        controller = orchestration.JobController()
        self.assertTrue(controller.try_acquire("media"))
        controller.release("download")
        self.assertEqual(controller.active_job, "media")
        self.assertFalse(controller.try_acquire("download"))
        controller.release("media")
        self.assertIsNone(controller.active_job)
        self.assertTrue(controller.try_acquire("download"))


class CancellationPropagationTests(unittest.TestCase):
    """Point 1: cancel must reach the STT chunk loop and keep the resume state."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config = {
            **config_manager.DEFAULT_CONFIG,
            "output_dir": str(self.root / "Output"),
            "stt_provider": "deepgram",
        }

    def test_media_pipeline_forwards_cancel_event_to_stt(self):
        media = self.root / "rapat.mp3"
        media.write_bytes(b"ID3")
        event = threading.Event()
        captured: dict = {}

        def fake_transcribe(source, workdir, **kwargs):
            captured.update(kwargs)
            return stt_result(provider="deepgram")

        with patch.object(orchestration, "transcribe_media_source", side_effect=fake_transcribe), \
                patch.object(
                    orchestration.stt_engine, "resolve_stt_key",
                    return_value=("test-key", "configured", False),
                ):
            orchestration.run_media_pipeline(
                media, self.config, mode="meeting", title="Weekly Sync",
                workdir=self.root / "work", auto_summarize=False,
                cancel_event=event,
            )
        self.assertIs(captured.get("cancel_event"), event)

    def test_bridge_cancel_mid_media_marks_cancelled_and_releases_lock(self):
        media = self.root / "rapat.mp3"
        media.write_bytes(b"ID3")
        events: list[tuple[str, dict]] = []
        bridge = ui_bridge.UiBridge(
            config={"output_dir": str(self.root / "Output")},
            emit=lambda kind, payload: events.append((kind, payload)),
        )

        def fake_pipeline(path, config, **kwargs):
            kwargs["cancel_event"].set()
            return orchestration.MediaJobResult(
                ok=False, message="Cancelled during transcription; no transcript written.",
                partial=True,
            )

        with patch.object(media_bridge, "run_media_pipeline", side_effect=fake_pipeline):
            started = bridge.start_media_job({"file_path": str(media)})
            self.assertTrue(started["ok"], started)
            deadline = __import__("time").time() + 3
            while __import__("time").time() < deadline:
                states = [payload for kind, payload in events if kind == "job_state"]
                if states and states[-1].get("status") in ("cancelled", "done", "error"):
                    break
                __import__("time").sleep(0.02)
        final = [payload for kind, payload in events if kind == "job_state"][-1]
        self.assertEqual(final["status"], "cancelled")
        self.assertEqual(final["counts"]["cancelled"], 1)
        self.assertIsNone(bridge.job_controller.active_job)

    def test_media_warning_and_failure_messages_are_scrubbed(self):
        media = self.root / "rapat.mp3"
        media.write_bytes(b"ID3")
        key = "dgplainSECRET0123456789abcdef"
        events: list[tuple[str, dict]] = []
        bridge = ui_bridge.UiBridge(
            config={"output_dir": str(self.root / "Output")},
            emit=lambda kind, payload: events.append((kind, payload)),
        )
        bridge._transient_secrets.add(key)

        def fake_pipeline(path, config, **kwargs):
            return orchestration.MediaJobResult(
                ok=False,
                message=f"provider rejected {key}",
                partial=True,
                warnings=[f"chunk failed with {key}"],
            )

        with patch.object(media_bridge, "run_media_pipeline", side_effect=fake_pipeline):
            bridge.start_media_job({"file_path": str(media)})
            deadline = __import__("time").time() + 3
            while __import__("time").time() < deadline:
                states = [payload for kind, payload in events if kind == "job_state"]
                if states and states[-1].get("status") in ("done", "error", "cancelled"):
                    break
                __import__("time").sleep(0.02)
        dumped = json.dumps(events, ensure_ascii=False)
        self.assertNotIn(key, dumped)


class MediaPathSafetyTests(unittest.TestCase):
    """Point 5: Windows MAX_PATH and illegal-character safety for media routing."""

    def test_long_root_and_title_fit_the_export_budget(self):
        root = Path("C:/") / ("portable_root_" + "x" * 140)
        plan = meeting_intake.media_output_plan(
            root, "meeting", "Rapat Mingguan " * 10, day=date(2026, 12, 12)
        )
        worst_summary = plan["summary_dir"] / f"{plan['safe_title']}_{'p' * 40}.md"
        for path in (
            plan["document_dir"], plan["transcript_path"],
            plan["summary_dir"], worst_summary,
        ):
            self.assertLessEqual(
                len(str(path)), exporters.MAX_PATH_LEN, str(path)
            )
        self.assertTrue(plan["safe_title"])

    def test_local_media_long_title_also_fits(self):
        root = Path("C:/") / ("portable_root_" + "y" * 140)
        plan = meeting_intake.media_output_plan(
            root, "local_media", "Podcast Episode " * 10, day=date(2026, 12, 12)
        )
        worst_summary = plan["summary_dir"] / f"{plan['safe_title']}_{'p' * 40}.md"
        for path in (plan["transcript_path"], worst_summary):
            self.assertLessEqual(len(str(path)), exporters.MAX_PATH_LEN, str(path))

    def test_illegal_characters_and_reserved_names_are_sanitized(self):
        plan = meeting_intake.media_output_plan(
            "C:/Output", "meeting", 'Rapat: Q4/Q1? *Final* CON.  '
        )
        self.assertFalse(re.search(r'[\\/:*?"<>|\x00-\x1f]', plan["safe_title"]))
        self.assertFalse(plan["safe_title"].endswith((".", " ")))
        self.assertNotEqual(plan["safe_title"].upper(), "CON")

    def test_long_title_is_consistent_between_path_and_frontmatter(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        # Canonical long form: the CI temp root can be an 8.3 short path.
        base = Path(temporary.name).resolve()
        root = base / ("deep_" + "z" * 100)
        media = base / "rapat.mp3"
        media.write_bytes(b"ID3")
        long_title = "Rapat Mingguan Sangat Panjang " * 6
        config = {
            **config_manager.DEFAULT_CONFIG,
            "output_dir": str(root),
            "stt_provider": "deepgram",
        }
        with patch.object(
            orchestration, "transcribe_media_source",
            return_value=stt_result(provider="deepgram"),
        ), patch.object(
            orchestration.stt_engine, "resolve_stt_key",
            return_value=("test-key", "configured", False),
        ):
            result = orchestration.run_media_pipeline(
                media, config, mode="meeting", title=long_title,
                workdir=Path(temporary.name) / "work", auto_summarize=False,
            )
        plan = meeting_intake.media_output_plan(root, "meeting", long_title)
        self.assertEqual(Path(result.transcript_path), plan["transcript_path"])
        text = Path(result.transcript_path).read_text(encoding="utf-8")
        self.assertIn(f'title: "{plan["safe_title"]}"', text)
        self.assertLessEqual(len(str(result.transcript_path)), exporters.MAX_PATH_LEN)


class PromptV7MigrationTests(unittest.TestCase):
    """Point 4: a v1.7 prompt store upgrades without losing user content."""

    def test_v7_store_keeps_custom_presets_and_user_edits(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        store = Path(temporary.name) / "prompts.json"
        store.write_text(
            json.dumps({
                "version": 1,
                "builtin_version": 7,
                "presets": [
                    {
                        "id": "exhaustive",
                        "name": "My Analyst",
                        "file_tag": "Exhaustive",
                        "system_prompt": "MY CUSTOM EXHAUSTIVE",
                        "customized": True,
                    },
                    {
                        "id": "brief",
                        "name": "Executive Brief",
                        "file_tag": "Brief",
                        "system_prompt": "OLD V7 BRIEF",
                        "customized": False,
                    },
                    {
                        "id": "team-review",
                        "name": "Team Review",
                        "file_tag": "Team",
                        "system_prompt": "USER CREATED PRESET",
                    },
                ],
            }),
            encoding="utf-8",
        )
        with patch.object(prompt_manager, "PROMPTS_PATH", store):
            presets = prompt_manager.load_presets()
        by_id = {preset["id"]: preset for preset in presets}
        self.assertIn("meeting_mom", by_id)
        self.assertEqual(by_id["exhaustive"]["system_prompt"], "MY CUSTOM EXHAUSTIVE")
        self.assertEqual(by_id["exhaustive"]["name"], "My Analyst")
        self.assertEqual(by_id["team-review"]["system_prompt"], "USER CREATED PRESET")
        # An unmodified v7 built-in refreshes to the current default text.
        self.assertNotEqual(by_id["brief"]["system_prompt"], "OLD V7 BRIEF")
        self.assertIn("Core Thesis", by_id["brief"]["system_prompt"])
        payload = json.loads(store.read_text(encoding="utf-8"))
        self.assertEqual(payload["builtin_version"], prompt_manager.BUILTIN_PROMPTS_VERSION)
        self.assertEqual(len(payload["presets"]), 8)  # 7 built-ins + 1 custom

    def test_v7_config_selection_is_not_hijacked(self):
        config, warnings = config_manager.normalize_config(
            {"ai_selected_preset": "brief"}
        )
        self.assertEqual(config["ai_selected_preset"], "brief")
        self.assertFalse(warnings)


class FrozenPortablePathTests(unittest.TestCase):
    """Point 5: every writable/download path stays beside the executable."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_app_root_is_the_executable_folder_when_frozen(self):
        with patch.object(config_manager, "is_frozen", return_value=True), \
                patch.object(
                    config_manager.sys, "executable",
                    str(self.root / "YTTranscript.exe"),
                ):
            self.assertEqual(config_manager.app_root(), self.root.resolve())

    def test_runtime_paths_derive_from_portable_folders(self):
        self.assertEqual(
            audio_engine.FFMPEG_PATH,
            config_manager.BIN_DIR / audio_engine.FFMPEG_NAME,
        )
        self.assertEqual(
            audio_engine.AUDIO_TMP_DIR,
            config_manager.DATA_DIR / "audio_tmp",
        )
        self.assertEqual(
            stt_engine.CHECKPOINT_DIR,
            config_manager.DATA_DIR / "stt_checkpoints",
        )
        self.assertEqual(
            config_manager.resolve_output_dir({"output_dir": "Output"}),
            config_manager.app_root() / "Output",
        )

    def test_writable_modules_never_use_meipass_or_file_paths(self):
        for name in (
            "audio_engine.py", "stt_engine.py", "meeting_intake.py",
            "config_manager.py", "exporters.py",
        ):
            source = (SRC_DIR / name).read_text(encoding="utf-8")
            self.assertNotIn("_MEIPASS", source, name)


class PackagingGuardTests(unittest.TestCase):
    """Point 6: spec/module inclusion and portable state exclusions."""

    def _package_module(self):
        path = ROOT / "scripts" / "package_portable.py"
        spec = importlib.util.spec_from_file_location("package_portable_audit", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_forbidden_sets_cover_user_state_and_sidecars(self):
        module = self._package_module()
        for name in (
            "config.json", "prompts.json", "error.log", "archive.txt",
            "secrets.dat", "watchlist.json", "ffmpeg.exe", "ffprobe.exe",
        ):
            self.assertIn(name, module.FORBIDDEN_FILES)
        for name in ("stt_checkpoints", "audio_tmp"):
            self.assertIn(name, module.FORBIDDEN_DIRS)

    def test_zip_audit_names_every_excluded_artifact(self):
        source = (ROOT / "scripts" / "package_portable.py").read_text(encoding="utf-8")
        zip_audit = source.split("def audit_zip", 1)[1]
        for name in (
            "config.json", "prompts.json", "error.log", "archive.txt",
            "secrets.dat", "watchlist.json", "ffmpeg.exe", "ffprobe.exe",
            "audio_tmp", "stt_checkpoints",
        ):
            self.assertIn(name, zip_audit)

    def test_new_modules_are_importable_and_not_excluded_by_the_spec(self):
        import stt_engine  # noqa: F401
        self.assertTrue(meeting_intake.__file__)
        self.assertTrue(stt_engine.__file__)
        self.assertTrue(audio_engine.__file__)
        spec = (ROOT / "YTTranscript.spec").read_text(encoding="utf-8")
        excludes = spec.split("excludes=[", 1)[1].split("]", 1)[0]
        for module in ("audio_engine", "stt_engine", "meeting_intake"):
            self.assertNotIn(f"'{module}'", excludes)


if __name__ == "__main__":
    unittest.main()
