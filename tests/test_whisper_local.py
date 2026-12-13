"""Phase B Slice B1-A TDD: local whisper.cpp backend (offline, fully mocked).

No test downloads the real binary/model, touches the real DPAPI vault, or
reads/writes the real ``data/`` tree: downloads are faked through
``whisper_local.requests.get``, vault paths point at a temp file with the xor
cipher backend, and binary/model directories are redirected to temp dirs.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import audio_engine  # noqa: E402
import config_manager  # noqa: E402
import secret_vault  # noqa: E402
import stt_engine  # noqa: E402
import ui_bridge  # noqa: E402
import whisper_local  # noqa: E402


def xor_cipher(data: bytes) -> bytes:
    return bytes(byte ^ 0x5A for byte in data)


def make_zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name, payload in entries.items():
            bundle.writestr(name, payload)
    return buffer.getvalue()


def sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def make_wav_16k_mono(path: Path) -> Path:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * 1600)
    return path


class FakeStreamResponse:
    """Minimal context-manager response for ``requests.get(..., stream=True)``."""

    def __init__(self, body: bytes, chunk_size: int = 8, on_chunk=None):
        self._body = body
        self._chunk_size = chunk_size
        self._on_chunk = on_chunk
        self.status_code = 200
        self.headers = {"Content-Length": str(len(body))}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_content(self, chunk_size=None):
        index = 0
        for start in range(0, len(self._body), self._chunk_size):
            yield self._body[start:start + self._chunk_size]
            if self._on_chunk is not None:
                self._on_chunk(index)
            index += 1


def make_chunk(tmp: Path, index: int, start_sec: float) -> audio_engine.AudioChunk:
    path = tmp / f"chunk_{index:03d}.mp3"
    path.write_bytes(b"ID3" + bytes([index + 1]) * 256)
    return audio_engine.AudioChunk(
        index=index, path=path, start_sec=start_sec,
        duration_sec=600.0, size_bytes=path.stat().st_size)


def completed(stdout: str = "", stderr: str = "", returncode: int = 0):
    return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)


# ---------------------------------------------------------------------------
# Catalog (pinned, recon-verified literals)
# ---------------------------------------------------------------------------

class CatalogTests(unittest.TestCase):
    def test_release_tag_is_pinned_b5907(self):
        self.assertEqual(whisper_local.WHISPER_RELEASE_TAG, "b5907")

    def test_binary_variants_match_recon(self):
        variants = whisper_local.BINARY_VARIANTS
        self.assertEqual(set(variants), {"cpu", "blas", "cuda12", "cuda11"})
        expected = {
            "cpu": ("whisper-bin-x64.zip", 9168428,
                    "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b"),
            "blas": ("whisper-blas-bin-x64.zip", 21955392,
                     "98a4691eb23a3a2afe91b0773bea5b2b4bcd5e7432a49e588724e84268711f11"),
            "cuda12": ("whisper-bin-win-cuda-12.4.0-x64.zip", 735571214,
                       "34f872ce724ca1ff0a4afca481853e5ee74250f8cb22153e499f953562846039"),
            "cuda11": ("whisper-bin-win-cuda-11.8.0-x64.zip", 766166703,
                       "0ac127220f4f2f97b93a183327a67d177cdbd8c755f0d5c91b56fda7196eff77"),
        }
        for key, (asset, size, digest) in expected.items():
            entry = variants[key]
            self.assertEqual(entry["asset"], asset, key)
            self.assertEqual(entry["size"], size, key)
            self.assertEqual(entry["sha256"], digest, key)
            self.assertEqual(
                entry["url"],
                f"https://github.com/ggml-org/whisper.cpp/releases/download/b5907/{asset}",
                key,
            )

    def test_model_catalog_matches_recon(self):
        models = whisper_local.WHISPER_MODELS
        self.assertEqual(
            set(models), {"tiny", "base", "small", "medium", "large-v3-turbo-q5_0"})
        expected = {
            "tiny": (77691713,
                     "be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21"),
            "base": (147951465,
                     "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe"),
            "small": (487601967,
                      "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b"),
            "medium": (1533763059,
                       "6c14d5adee5f86394037b4e4e8b59f1673b6cee10e3cf0b11bbdbee79c156208"),
            "large-v3-turbo-q5_0": (574041195,
                                    "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2"),
        }
        for model_id, (size, digest) in expected.items():
            entry = models[model_id]
            self.assertEqual(entry["id"], model_id)
            self.assertEqual(entry["file"], f"ggml-{model_id}.bin")
            self.assertEqual(entry["size"], size, model_id)
            self.assertEqual(entry["sha256"], digest, model_id)
            self.assertEqual(
                entry["url"],
                f"https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-{model_id}.bin",
                model_id,
            )

    def test_canonical_model_lookups_accept_id_or_filename(self):
        self.assertEqual(whisper_local.canonical_model_file("small"), "ggml-small.bin")
        self.assertEqual(whisper_local.canonical_model_file("ggml-base.bin"), "ggml-base.bin")
        self.assertEqual(whisper_local.canonical_model_id("ggml-tiny.bin"), "tiny")
        self.assertIsNone(whisper_local.canonical_model_file("gemini-3.8-flash"))
        self.assertIsNone(whisper_local.canonical_model_file("../ggml-tiny.bin"))
        self.assertIsNone(whisper_local.canonical_model_file(""))


# ---------------------------------------------------------------------------
# Hardware detection
# ---------------------------------------------------------------------------

def fake_nvidia_run(cuda_version: str | None, gpu: str | None = "NVIDIA GeForce RTX 4070"):
    def run(cmd, **kwargs):
        joined = " ".join(str(part) for part in cmd)
        if "--query-gpu" in joined:
            if gpu is None:
                raise FileNotFoundError("nvidia-smi missing")
            return completed(stdout=f"{gpu}, 560.35\n")
        # plain `nvidia-smi` header carries the CUDA version
        version = cuda_version or "12.4"
        return completed(stdout=f"NVIDIA-SMI 560.35  Driver Version: 560.35  CUDA Version: {version}   |")
    return run


class HardwareDetectionTests(unittest.TestCase):
    def setUp(self):
        whisper_local.reset_whisper_hardware_cache()
        self.addCleanup(whisper_local.reset_whisper_hardware_cache)

    def test_result_is_cached_until_force_refresh(self):
        calls: list[int] = []
        fake = fake_nvidia_run("12.4")

        def counting_run(cmd, **kwargs):
            calls.append(1)
            return fake(cmd, **kwargs)

        with patch.object(whisper_local.subprocess, "run", side_effect=counting_run):
            first = whisper_local.detect_whisper_hardware()
            calls_after_first = len(calls)
            second = whisper_local.detect_whisper_hardware()
            self.assertEqual(second, first)
            self.assertEqual(len(calls), calls_after_first)  # no re-spawn
            whisper_local.detect_whisper_hardware(force_refresh=True)
            self.assertGreater(len(calls), calls_after_first)

    def test_cuda_124_recommends_cuda12(self):
        with patch.object(whisper_local.subprocess, "run", side_effect=fake_nvidia_run("12.4")):
            info = whisper_local.detect_whisper_hardware()
        self.assertEqual(info["cuda_version"], "12.4")
        self.assertEqual(info["gpu_name"], "NVIDIA GeForce RTX 4070")
        self.assertEqual(info["driver_version"], "560.35")
        self.assertEqual(info["recommended_variant"], "cuda12")
        self.assertGreaterEqual(info["cpu_threads"], 1)

    def test_cuda_118_recommends_cuda11(self):
        with patch.object(whisper_local.subprocess, "run", side_effect=fake_nvidia_run("11.8")):
            info = whisper_local.detect_whisper_hardware()
        self.assertEqual(info["recommended_variant"], "cuda11")

    def test_old_cuda_falls_back_to_blas(self):
        with patch.object(whisper_local.subprocess, "run", side_effect=fake_nvidia_run("11.0")):
            info = whisper_local.detect_whisper_hardware()
        self.assertEqual(info["recommended_variant"], "blas")

    def test_missing_nvidia_smi_never_throws(self):
        def run(cmd, **kwargs):
            raise FileNotFoundError("nvidia-smi missing")
        with patch.object(whisper_local.subprocess, "run", side_effect=run):
            info = whisper_local.detect_whisper_hardware()
        self.assertIsNone(info["gpu_name"])
        self.assertIsNone(info["cuda_version"])
        self.assertIn(info["recommended_variant"], {"cpu", "blas"})

    def test_timeout_never_throws(self):
        def run(cmd, **kwargs):
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout") or 2)
        with patch.object(whisper_local.subprocess, "run", side_effect=run):
            info = whisper_local.detect_whisper_hardware()
        self.assertIsNone(info["gpu_name"])
        self.assertIn(info["recommended_variant"], {"cpu", "blas"})


# ---------------------------------------------------------------------------
# Binary installer
# ---------------------------------------------------------------------------

class BinaryInstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.dest = self.tmp / "bin" / "whisper"
        self.zip_bytes = make_zip({
            "Release/whisper-cli.exe": b"MZ" + b"\x00" * 64,
            "Release/whisper.dll": b"whisper-dll",
            "Release/ggml.dll": b"ggml-dll",
            "Release/main.exe": b"MZ" + b"shim",
            "Release/test-whisper.exe": b"MZ" + b"test",
            "Release/notes.txt": b"ignore me",
        })
        self.digest = sha256_hex(self.zip_bytes)

    def _install(self, **overrides):
        kwargs = {"cancel_event": None, "progress_cb": None}
        kwargs.update(overrides)
        with patch.dict(whisper_local.BINARY_VARIANTS["cpu"],
                        {"sha256": self.digest, "size": len(self.zip_bytes)}):
            with patch.object(whisper_local.requests, "get",
                              return_value=FakeStreamResponse(self.zip_bytes)):
                return whisper_local.install_whisper_binary(
                    "cpu", destination_dir=self.dest, **kwargs)

    def test_happy_path_installs_allowlist_and_manifest(self):
        messages: list[str] = []
        status = self._install(progress_cb=messages.append)
        self.assertTrue(status.available)
        self.assertEqual(status.variant, "cpu")
        installed = {path.name for path in self.dest.iterdir()}
        self.assertEqual(
            installed, {"whisper-cli.exe", "whisper.dll", "ggml.dll", ".installed.json"})
        manifest = json.loads((self.dest / ".installed.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["tag"], "b5907")
        self.assertEqual(manifest["variant"], "cpu")
        self.assertEqual(manifest["sha256"], self.digest)
        self.assertEqual(manifest["asset"], "whisper-bin-x64.zip")
        self.assertTrue(any("installed" in message.lower() for message in messages))

    def test_sha256_mismatch_is_rejected_and_nothing_installed(self):
        with patch.dict(whisper_local.BINARY_VARIANTS["cpu"], {"sha256": "0" * 64}):
            with patch.object(whisper_local.requests, "get",
                              return_value=FakeStreamResponse(self.zip_bytes)):
                with self.assertRaises(whisper_local.WhisperLocalError):
                    whisper_local.install_whisper_binary(
                        "cpu", destination_dir=self.dest)
        self.assertFalse((self.dest / "whisper-cli.exe").exists())
        leftovers = list(self.dest.parent.glob(".whisper-install-*")) if self.dest.parent.exists() else []
        self.assertEqual(leftovers, [])

    def test_zipslip_entry_is_rejected(self):
        evil = make_zip({
            "Release/whisper-cli.exe": b"MZ" + b"\x00" * 8,
            "../evil.dll": b"evil",
        })
        with patch.dict(whisper_local.BINARY_VARIANTS["cpu"],
                        {"sha256": sha256_hex(evil), "size": len(evil)}):
            with patch.object(whisper_local.requests, "get",
                              return_value=FakeStreamResponse(evil)):
                with self.assertRaises(whisper_local.WhisperLocalError):
                    whisper_local.install_whisper_binary(
                        "cpu", destination_dir=self.dest)
        self.assertFalse((self.tmp / "bin" / "evil.dll").exists())
        self.assertFalse((self.dest / "whisper-cli.exe").exists())

    def test_cancel_mid_download_cleans_up(self):
        event = threading.Event()

        def cancel_after_first(index):
            if index == 0:
                event.set()

        with patch.dict(whisper_local.BINARY_VARIANTS["cpu"],
                        {"sha256": self.digest, "size": len(self.zip_bytes)}):
            with patch.object(whisper_local.requests, "get",
                              return_value=FakeStreamResponse(
                                  self.zip_bytes, chunk_size=4, on_chunk=cancel_after_first)):
                with self.assertRaises(whisper_local.WhisperCancelledError):
                    whisper_local.install_whisper_binary(
                        "cpu", destination_dir=self.dest, cancel_event=event)
        self.assertFalse((self.dest / "whisper-cli.exe").exists())
        leftovers = list(self.dest.parent.glob(".whisper-install-*")) if self.dest.parent.exists() else []
        self.assertEqual(leftovers, [])

    def test_unknown_variant_is_rejected(self):
        with self.assertRaises(whisper_local.WhisperLocalError):
            whisper_local.install_whisper_binary("vulkan", destination_dir=self.dest)

    def test_status_of_missing_binary(self):
        status = whisper_local.get_whisper_binary_status(binary_dir=self.dest)
        self.assertFalse(status.available)
        self.assertEqual(status.variant, "")


# ---------------------------------------------------------------------------
# Model manager
# ---------------------------------------------------------------------------

class ModelManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.models_dir = self.tmp / "models" / "whisper"
        self.body = b"GGML" + b"\x01" * 4096
        self.digest = sha256_hex(self.body)

    def _install_tiny(self, response=None, **kwargs):
        with patch.dict(whisper_local.WHISPER_MODELS["tiny"],
                        {"sha256": self.digest, "size": len(self.body)}):
            with patch.object(whisper_local.requests, "get",
                              return_value=response or FakeStreamResponse(self.body)):
                return whisper_local.install_whisper_model(
                    "tiny", models_dir=self.models_dir, **kwargs)

    def test_download_verify_and_atomic_rename(self):
        result = self._install_tiny()
        self.assertTrue(result["downloaded"])
        final = self.models_dir / "ggml-tiny.bin"
        self.assertEqual(final.read_bytes(), self.body)
        self.assertFalse((self.models_dir / "ggml-tiny.bin.part").exists())
        listed = {entry["id"]: entry for entry in whisper_local.list_whisper_models(self.models_dir)}
        self.assertTrue(listed["tiny"]["downloaded"])
        self.assertFalse(listed["base"]["downloaded"])

    def test_install_accepts_filename_form(self):
        with patch.dict(whisper_local.WHISPER_MODELS["tiny"],
                        {"sha256": self.digest, "size": len(self.body)}):
            with patch.object(whisper_local.requests, "get",
                              return_value=FakeStreamResponse(self.body)):
                result = whisper_local.install_whisper_model(
                    "ggml-tiny.bin", models_dir=self.models_dir)
        self.assertEqual(result["file"], "ggml-tiny.bin")

    def test_sha256_mismatch_deletes_part(self):
        with patch.dict(whisper_local.WHISPER_MODELS["tiny"], {"sha256": "0" * 64}):
            with patch.object(whisper_local.requests, "get",
                              return_value=FakeStreamResponse(self.body)):
                with self.assertRaises(whisper_local.WhisperLocalError):
                    whisper_local.install_whisper_model(
                        "tiny", models_dir=self.models_dir)
        self.assertFalse((self.models_dir / "ggml-tiny.bin.part").exists())
        self.assertFalse((self.models_dir / "ggml-tiny.bin").exists())

    def test_cancel_mid_download_deletes_part(self):
        event = threading.Event()

        def cancel_after_first(index):
            if index == 0:
                event.set()

        with patch.dict(whisper_local.WHISPER_MODELS["tiny"],
                        {"sha256": self.digest, "size": len(self.body)}):
            with patch.object(whisper_local.requests, "get",
                              return_value=FakeStreamResponse(
                                  self.body, chunk_size=8, on_chunk=cancel_after_first)):
                with self.assertRaises(whisper_local.WhisperCancelledError):
                    whisper_local.install_whisper_model(
                        "tiny", models_dir=self.models_dir, cancel_event=event)
        self.assertFalse((self.models_dir / "ggml-tiny.bin.part").exists())
        self.assertFalse((self.models_dir / "ggml-tiny.bin").exists())

    def test_delete_valid_and_traversal_rejected(self):
        self._install_tiny()
        self.assertTrue(whisper_local.delete_whisper_model("tiny", models_dir=self.models_dir))
        self.assertFalse((self.models_dir / "ggml-tiny.bin").exists())
        self.assertFalse(whisper_local.delete_whisper_model("tiny", models_dir=self.models_dir))
        for bad in ("../ggml-tiny.bin", "..\\secrets", "ggml-evil.bin", "nope"):
            with self.assertRaises(whisper_local.WhisperLocalError, msg=bad):
                whisper_local.delete_whisper_model(bad, models_dir=self.models_dir)


# ---------------------------------------------------------------------------
# Subprocess runner
# ---------------------------------------------------------------------------

def make_fake_popen(mode: str, cancel_event: threading.Event | None = None):
    payload = {"transcription": [
        {"offsets": {"from": 0, "to": 1500}, "text": "  halo dunia  "},
        {"offsets": {"from": 1500, "to": 2750}, "text": "baris kedua"},
        {"offsets": {"from": 2750, "to": 3000}, "text": "   "},
    ]}

    class FakePopen:
        instances: list = []

        def __init__(self, cmd, **kwargs):
            self.cmd = [str(part) for part in cmd]
            self.kwargs = kwargs
            self.terminated = False
            self.killed = False
            self._polls = 0
            idx = len(FakePopen.instances)
            FakePopen.instances.append(self)
            if mode == "hang":
                self.returncode = None
            elif mode == "gpu_fail_first" and idx == 0:
                self.returncode = 1
            else:
                self.returncode = 0

        def poll(self):
            self._polls += 1
            if mode == "hang" and cancel_event is not None and self._polls >= 3:
                cancel_event.set()
            if self.terminated:
                return -15
            return self.returncode

        def terminate(self):
            self.terminated = True
            self.returncode = -15

        def kill(self):
            self.killed = True
            self.returncode = -9

        def wait(self, timeout=None):
            return self.returncode if self.returncode is not None else 0

        def communicate(self, timeout=None):
            if self.returncode == 1:
                return "", "CUDA error: out of memory"
            if self.returncode == 0:
                prefix = self.cmd[self.cmd.index("-of") + 1]
                Path(f"{prefix}.json").write_text(
                    json.dumps(payload), encoding="utf-8")
                return "", ""
            return "", ""

    FakePopen.instances = []
    return FakePopen


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.binary_dir = self.tmp / "bin" / "whisper"
        self.binary_dir.mkdir(parents=True)
        (self.binary_dir / "whisper-cli.exe").write_bytes(b"MZ" + b"\x00" * 32)
        (self.binary_dir / ".installed.json").write_text(json.dumps({
            "tag": "b5907", "variant": "cuda12", "asset": "whisper-bin-win-cuda-12.4.0-x64.zip",
            "sha256": "0" * 64, "bytes": 1, "installed_at": "2026-12-12T00:00:00Z",
        }), encoding="utf-8")
        self.models_dir = self.tmp / "models" / "whisper"
        self.models_dir.mkdir(parents=True)
        (self.models_dir / "ggml-tiny.bin").write_bytes(b"GGML" + b"\x00" * 64)
        self.wav_path = make_wav_16k_mono(self.tmp / "chunk.wav")

    def _chunk(self, path: Path):
        return audio_engine.AudioChunk(
            index=0, path=path, start_sec=0.0, duration_sec=1.0,
            size_bytes=path.stat().st_size)

    def _run(self, fake_cls, chunk=None, **kwargs):
        kwargs.setdefault("model", "tiny")
        kwargs.setdefault("binary_dir", self.binary_dir)
        kwargs.setdefault("models_dir", self.models_dir)
        with patch.object(whisper_local.subprocess, "Popen", fake_cls):
            return whisper_local.transcribe_chunk_whisper_local(
                chunk or self._chunk(self.wav_path), **kwargs)

    def test_parses_offsets_to_standard_segments(self):
        fake = make_fake_popen("ok")
        result = self._run(fake)
        self.assertEqual(result.model, "ggml-tiny.bin")
        self.assertEqual(
            [(s.start_sec, s.end_sec, s.speaker, s.text) for s in result.segments],
            [(0.0, 1.5, "", "halo dunia"), (1.5, 2.75, "", "baris kedua")],
        )
        cmd = fake.instances[0].cmd
        self.assertIn("-oj", cmd)
        self.assertNotIn("-ojf", cmd)
        self.assertIn("-l", cmd)
        self.assertIn("-t", cmd)
        self.assertTrue(
            all(part.endswith(".wav") is False or "whisper-local-" in part or str(self.wav_path) in part
                for part in cmd))
        # temp output dir cleaned up in finally
        prefix = cmd[cmd.index("-of") + 1]
        self.assertFalse(Path(f"{prefix}.json").exists())

    def test_diarize_true_adds_explicit_warning(self):
        fake = make_fake_popen("ok")
        result = self._run(fake, diarize=True)
        self.assertTrue(any("diarization" in w.lower() for w in result.warnings))

    def test_cancel_kills_subprocess(self):
        event = threading.Event()
        fake = make_fake_popen("hang", cancel_event=event)
        with self.assertRaises(whisper_local.WhisperCancelledError):
            self._run(fake, cancel_event=event)
        self.assertTrue(fake.instances[0].terminated)

    def test_cuda_failure_retries_once_with_no_gpu(self):
        fake = make_fake_popen("gpu_fail_first")
        result = self._run(fake)
        self.assertEqual(len(result.segments), 2)
        self.assertEqual(len(fake.instances), 2)
        self.assertIn("--no-gpu", fake.instances[1].cmd)
        self.assertTrue(any("--no-gpu" in w for w in result.warnings))

    def test_missing_model_is_actionable(self):
        fake = make_fake_popen("ok")
        with self.assertRaises(whisper_local.WhisperLocalError) as ctx:
            self._run(fake, model="medium")
        self.assertIn("not installed", str(ctx.exception))

    def test_non_wav_without_ffmpeg_is_actionable(self):
        mp3 = self.tmp / "chunk.mp3"
        mp3.write_bytes(b"ID3" + b"\x00" * 128)
        missing = audio_engine.FfmpegStatus(False, "missing", "", "", True)
        fake = make_fake_popen("ok")
        with patch.object(audio_engine, "get_ffmpeg_status", return_value=missing):
            with self.assertRaises(whisper_local.WhisperLocalError) as ctx:
                self._run(fake, chunk=self._chunk(mp3))
        self.assertIn("audio engine", str(ctx.exception).lower())

    def test_wav_convert_command_shape(self):
        cmd = whisper_local.build_wav_convert_command(
            Path("ffmpeg.exe"), Path("in.mp3"), Path("out.wav"))
        joined = " ".join(cmd)
        self.assertIn("pcm_s16le", joined)
        self.assertIn("16000", joined)
        self.assertIn("-ac", cmd)
        self.assertIn("1", cmd)

    def test_parse_json_fallback_timestamps(self):
        payload = {"transcription": [
            {"timestamps": {"from": "00:00:01.000", "to": "00:00:02.500"}, "text": "aman"},
        ]}
        parsed = whisper_local.parse_whisper_json(payload)
        self.assertEqual(parsed, [(1.0, 2.5, "aman")])


# ---------------------------------------------------------------------------
# Pipeline integration + keyless behaviour
# ---------------------------------------------------------------------------

class PipelineIntegrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        secret_vault.set_vault_path(self.tmp / "secrets.dat")
        secret_vault.set_cipher_backend(xor_cipher, xor_cipher)
        self.addCleanup(secret_vault.reset_cipher_backend)
        self.addCleanup(secret_vault.set_vault_path, None)
        self.binary_dir = self.tmp / "bin" / "whisper"
        self.models_dir = self.tmp / "data" / "models" / "whisper"
        self.binary_dir.mkdir(parents=True)
        self.models_dir.mkdir(parents=True)
        (self.binary_dir / "whisper-cli.exe").write_bytes(b"MZ" + b"\x00" * 16)
        (self.binary_dir / ".installed.json").write_text(json.dumps({
            "tag": "b5907", "variant": "cpu", "asset": "whisper-bin-x64.zip",
            "sha256": "0" * 64, "bytes": 1, "installed_at": "2026-12-12T00:00:00Z",
        }), encoding="utf-8")
        (self.models_dir / "ggml-tiny.bin").write_bytes(b"GGML" + b"\x00" * 32)
        self._patches = [
            patch.object(whisper_local, "BIN_WHISPER_DIR", self.binary_dir),
            patch.object(whisper_local, "MODELS_DIR", self.models_dir),
            patch.object(audio_engine, "get_ffmpeg_status",
                         return_value=audio_engine.FfmpegStatus(
                             True, "bundled_sidecar", "bin/ffmpeg.exe", "7.1", True)),
        ]
        for patcher in self._patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_resolve_key_is_keyless_and_never_touches_vault(self):
        def boom_for_local(key):
            if key == "stt:whisper_local":
                raise AssertionError(f"vault touched for keyless provider: {key}")
            return "", "missing"

        def boom_status(key):
            if key == "stt:whisper_local":
                raise AssertionError(f"vault touched for keyless provider: {key}")
            return "missing", ""

        with patch.object(secret_vault, "get_secret", side_effect=boom_for_local):
            with patch.object(secret_vault, "get_status_and_hint", side_effect=boom_status):
                key, status, reused = stt_engine.resolve_stt_key("whisper_local", {})
                statuses = stt_engine.stt_key_statuses({})
        self.assertEqual((key, status, reused), ("", "configured", False))
        self.assertEqual(statuses["whisper_local"],
                         {"status": "configured", "hint": "local", "reused_from_ai": False})

    def test_readiness_matrix(self):
        config = {"stt_provider": "whisper_local", "stt_model": "ggml-tiny.bin"}
        entry = stt_engine.stt_readiness(config)["whisper_local"]
        self.assertEqual(set(entry), {"ready", "configured", "reused_from_ai", "locked"})
        self.assertTrue(entry["ready"], entry)
        self.assertTrue(entry["configured"])
        # selected model missing -> not ready
        entry = stt_engine.stt_readiness(
            {"stt_provider": "whisper_local", "stt_model": "ggml-medium.bin"})["whisper_local"]
        self.assertFalse(entry["ready"])
        self.assertTrue(entry["configured"])

    def test_readiness_no_binary(self):
        missing = self.tmp / "nope" / "whisper"
        with patch.object(whisper_local, "BIN_WHISPER_DIR", missing):
            entry = stt_engine.stt_readiness(
                {"stt_provider": "whisper_local", "stt_model": "ggml-tiny.bin"})["whisper_local"]
        self.assertFalse(entry["ready"])

    def test_test_connection_is_offline(self):
        with patch.object(whisper_local.subprocess, "run",
                          return_value=completed(stdout="whisper.cpp version: 1.9.6")) as run:
            result = stt_engine.test_stt_connection(
                "whisper_local", api_key="", model="ggml-tiny.bin")
        self.assertTrue(result.ok, result.message)
        self.assertIn("ready", result.message.lower())
        self.assertEqual(run.call_count, 1)
        self.assertIn("--version", " ".join(str(p) for p in run.call_args[0][0]))

    def test_test_connection_missing_model_fails(self):
        result = stt_engine.test_stt_connection(
            "whisper_local", api_key="", model="ggml-medium.bin")
        self.assertFalse(result.ok)
        self.assertIn("not installed", result.message.lower())

    def test_config_switch_isolation(self):
        config, _warnings = config_manager.normalize_config({
            "stt_provider": "whisper_local", "stt_model": "gemini-3.8-flash"})
        self.assertEqual(config["stt_model"], "ggml-small.bin")
        config, _warnings = config_manager.normalize_config({
            "stt_provider": "whisper_local", "stt_model": "tiny"})
        self.assertEqual(config["stt_model"], "ggml-tiny.bin")
        config, _warnings = config_manager.normalize_config({
            "stt_provider": "gemini", "stt_model": "ggml-small.bin"})
        self.assertEqual(config["stt_model"], "")
        config, _warnings = config_manager.normalize_config({
            "stt_provider": "whisper_local", "stt_whisper_variant": "bogus"})
        self.assertEqual(config["stt_whisper_variant"], "cpu")
        config, _warnings = config_manager.normalize_config({
            "stt_provider": "whisper_local", "stt_whisper_variant": "cuda12"})
        self.assertEqual(config["stt_whisper_variant"], "cuda12")

    def test_checkpoint_resume_with_local_provider(self):
        chunks = [make_chunk(self.tmp, 0, 0.0), make_chunk(self.tmp, 1, 600.0)]
        calls: list[int] = []
        state = {"fail_second": True}

        def fake_runner(item, **kwargs):
            index = int(getattr(item, "index", 0))
            calls.append(index)
            if state["fail_second"] and index == 1:
                raise RuntimeError("simulated local failure")
            return stt_engine.ChunkTranscript(
                segments=[stt_engine.TranscriptSegment(0.0, 1.0, "", f"teks {index}")],
                model="ggml-tiny.bin")

        checkpoint_dir = self.tmp / "checkpoints"
        with patch.object(whisper_local, "transcribe_chunk_whisper_local", fake_runner):
            first = stt_engine.transcribe_chunks(
                chunks, provider="whisper_local", api_key="",
                model="ggml-tiny.bin", checkpoint_dir=checkpoint_dir,
                min_interval_sec=0)
        self.assertTrue(first.partial)
        self.assertEqual(first.chunks_completed, 1)
        self.assertTrue(Path(first.checkpoint_path).is_file())

        state["fail_second"] = False
        calls.clear()
        with patch.object(whisper_local, "transcribe_chunk_whisper_local", fake_runner):
            second = stt_engine.transcribe_chunks(
                chunks, provider="whisper_local", api_key="",
                model="ggml-tiny.bin", checkpoint_dir=checkpoint_dir,
                min_interval_sec=0)
        self.assertFalse(second.partial)
        self.assertEqual(calls, [1])  # chunk 0 resumed from checkpoint, not re-run
        self.assertEqual(second.chunks_completed, 2)
        self.assertFalse(Path(checkpoint_dir).exists() and list(checkpoint_dir.glob("*.json")))


# ---------------------------------------------------------------------------
# Packaging guard
# ---------------------------------------------------------------------------

def load_package_module():
    spec = importlib.util.spec_from_file_location(
        "package_portable_whisper_test", ROOT / "scripts" / "package_portable.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PackagingGuardTests(unittest.TestCase):
    def test_audit_rejects_whisper_sidecar_and_models(self):
        module = load_package_module()
        with tempfile.TemporaryDirectory() as temporary:
            portable = Path(temporary)
            (portable / "bin" / "whisper").mkdir(parents=True)
            (portable / "bin" / "whisper" / "whisper-cli.exe").write_bytes(b"MZ")
            with patch.object(module, "PORTABLE", portable):
                with self.assertRaises(AssertionError):
                    module.audit()

    def test_audit_rejects_model_weights(self):
        module = load_package_module()
        with tempfile.TemporaryDirectory() as temporary:
            portable = Path(temporary)
            models = portable / "data" / "models" / "whisper"
            models.mkdir(parents=True)
            (models / "ggml-tiny.bin").write_bytes(b"GGML")
            with patch.object(module, "PORTABLE", portable):
                with self.assertRaises(AssertionError):
                    module.audit()

    def test_audit_rejects_live_recordings_and_raw_wavs(self):
        module = load_package_module()
        with tempfile.TemporaryDirectory() as temporary:
            portable = Path(temporary)
            session = portable / "data" / "recordings" / "rec_test"
            session.mkdir(parents=True)
            (session / "mic_000.wav").write_bytes(b"RIFF")
            with patch.object(module, "PORTABLE", portable):
                with self.assertRaises(AssertionError):
                    module.audit()
        with tempfile.TemporaryDirectory() as temporary:
            portable = Path(temporary)
            (portable / "data").mkdir(parents=True)
            (portable / "data" / "stray.wav").write_bytes(b"RIFF")
            with patch.object(module, "PORTABLE", portable):
                with self.assertRaises(AssertionError):
                    module.audit()

    def test_zip_audit_rejects_recordings_wav(self):
        module = load_package_module()
        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / "bundle.zip"
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("YTTranscript/README.md", "x")
                bundle.writestr("YTTranscript/YTTranscript.exe", "x")
                bundle.writestr("YTTranscript/_internal/frontend/dist/index.html", "x")
                bundle.writestr("YTTranscript/data/recordings/rec_test/mic_000.wav", "x")
            with patch.object(module, "ARCHIVE", archive):
                with self.assertRaises(AssertionError):
                    module.audit_zip()

    def test_zip_audit_rejects_whisper_entries(self):
        module = load_package_module()
        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / "bundle.zip"
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("YTTranscript/README.md", "x")
                bundle.writestr("YTTranscript/YTTranscript.exe", "x")
                bundle.writestr("YTTranscript/_internal/frontend/dist/index.html", "x")
                bundle.writestr("YTTranscript/bin/whisper/whisper-cli.exe", "x")
                bundle.writestr("YTTranscript/data/models/whisper/ggml-tiny.bin", "x")
            with patch.object(module, "ARCHIVE", archive):
                with self.assertRaises(AssertionError):
                    module.audit_zip()


# ---------------------------------------------------------------------------
# Bridge
# ---------------------------------------------------------------------------

class WhisperBridgeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        secret_vault.set_vault_path(self.tmp / "secrets.dat")
        secret_vault.set_cipher_backend(xor_cipher, xor_cipher)
        self.addCleanup(secret_vault.reset_cipher_backend)
        self.addCleanup(secret_vault.set_vault_path, None)
        self.binary_dir = self.tmp / "bin" / "whisper"
        self.models_dir = self.tmp / "models" / "whisper"
        config = dict(config_manager.DEFAULT_CONFIG)
        config["stt_provider"] = "whisper_local"
        config["stt_model"] = "ggml-tiny.bin"
        self.bridge = ui_bridge.UiBridge(config=config)
        self._patchers = [
            patch.object(whisper_local, "BIN_WHISPER_DIR", self.binary_dir),
            patch.object(whisper_local, "MODELS_DIR", self.models_dir),
            patch.object(audio_engine, "get_ffmpeg_status",
                         return_value=audio_engine.FfmpegStatus(
                             True, "bundled_sidecar", "bin/ffmpeg.exe", "7.1", True)),
            patch.object(whisper_local, "detect_whisper_hardware",
                         return_value={
                             "cpu_threads": 8, "gpu_name": None, "driver_version": None,
                             "cuda_version": None, "recommended_variant": "blas",
                         }),
        ]
        for patcher in self._patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_get_whisper_status_payload(self):
        result = self.bridge.get_whisper_status()
        self.assertTrue(result["ok"], result)
        data = result["data"]
        self.assertIn("hardware", data)
        self.assertIn("binary", data)
        self.assertIn("models", data)
        self.assertIn("readiness", data)
        self.assertEqual(data["active_model"], "ggml-tiny.bin")
        self.assertFalse(data["binary"]["available"])
        self.assertFalse(data["readiness"]["ready"])

    def test_install_binary_via_bridge_releases_lock(self):
        zip_bytes = make_zip({
            "Release/whisper-cli.exe": b"MZ" + b"\x00" * 32,
            "Release/whisper.dll": b"dll",
        })
        with patch.dict(whisper_local.BINARY_VARIANTS["cpu"],
                        {"sha256": sha256_hex(zip_bytes), "size": len(zip_bytes)}):
            with patch.object(whisper_local.requests, "get",
                              return_value=FakeStreamResponse(zip_bytes)):
                result = self.bridge.install_whisper_binary("cpu")
                self.assertTrue(result["ok"], result)
                self.assertTrue(result["data"]["started"])
                thread = self.bridge._threads[-1]
                thread.join(timeout=10)
        self.assertFalse(thread.is_alive())
        self.assertTrue((self.binary_dir / "whisper-cli.exe").is_file())
        self.assertIsNone(self.bridge.job_controller.active_job)

    def test_install_model_and_delete_via_bridge(self):
        body = b"GGML" + b"\x03" * 2048
        with patch.dict(whisper_local.WHISPER_MODELS["tiny"],
                        {"sha256": sha256_hex(body), "size": len(body)}):
            with patch.object(whisper_local.requests, "get",
                              return_value=FakeStreamResponse(body)):
                result = self.bridge.install_whisper_model("tiny")
                self.assertTrue(result["ok"], result)
                self.bridge._threads[-1].join(timeout=10)
        self.assertTrue((self.models_dir / "ggml-tiny.bin").is_file())
        self.assertIsNone(self.bridge.job_controller.active_job)

        deleted = self.bridge.delete_whisper_model("tiny")
        self.assertTrue(deleted["ok"], deleted)
        self.assertFalse((self.models_dir / "ggml-tiny.bin").exists())

        traversal = self.bridge.delete_whisper_model("../ggml-tiny.bin")
        self.assertFalse(traversal["ok"])

    def test_cancel_model_download_via_bridge_cleans_part_and_releases_lock(self):
        import time as _time

        body = b"GGML" + b"\x02" * 200_000
        started = threading.Event()

        def slow_chunk(index):
            if index == 0:
                started.set()
            _time.sleep(0.005)

        response = FakeStreamResponse(body, chunk_size=1024, on_chunk=slow_chunk)
        with patch.dict(whisper_local.WHISPER_MODELS["tiny"],
                        {"sha256": sha256_hex(body), "size": len(body)}):
            with patch.object(whisper_local.requests, "get", return_value=response):
                result = self.bridge.install_whisper_model("tiny")
                self.assertTrue(result["ok"], result)
                self.assertTrue(started.wait(timeout=10), "download never started")
                cancelled = self.bridge.cancel_whisper_download()
                self.assertTrue(cancelled["ok"], cancelled)
                self.assertTrue(cancelled["data"]["cancelled"])
                self.assertTrue(self.bridge._cancel_event.is_set())
                thread = self.bridge._threads[-1]
                thread.join(timeout=10)
        self.assertFalse(thread.is_alive())
        self.assertIsNone(self.bridge.job_controller.active_job)
        self.assertFalse((self.models_dir / "ggml-tiny.bin").exists())
        self.assertEqual(list(self.models_dir.glob("*.part")), [])
        stages = [
            event["payload"].get("stage")
            for event in self.bridge.events
            if event["type"] == "job_state"
        ]
        self.assertIn("cancelled", stages)

    def test_bridge_test_connection_evaluates_draft_model_override(self):
        self.binary_dir.mkdir(parents=True, exist_ok=True)
        (self.binary_dir / "whisper-cli.exe").write_bytes(b"MZ" + b"\x00" * 16)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        (self.models_dir / "ggml-tiny.bin").write_bytes(b"GGML" + b"\x00" * 16)
        # Saved config points at small (not downloaded); draft picks tiny.
        self.bridge.config["stt_model"] = "ggml-small.bin"
        with patch.object(whisper_local.subprocess, "run",
                          return_value=completed(stdout="whisper.cpp version: 1.9.6")):
            saved = self.bridge.test_stt_connection("whisper_local")
            draft = self.bridge.test_stt_connection("whisper_local", "ggml-tiny.bin")
        self.assertTrue(saved["ok"], saved)
        self.assertFalse(saved["data"]["ok"], saved)
        self.assertTrue(draft["ok"], draft)
        self.assertTrue(draft["data"]["ok"], draft)

    def test_bridge_test_connection_keyless_offline(self):
        self.binary_dir.mkdir(parents=True, exist_ok=True)
        (self.binary_dir / "whisper-cli.exe").write_bytes(b"MZ" + b"\x00" * 16)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        (self.models_dir / "ggml-tiny.bin").write_bytes(b"GGML" + b"\x00" * 16)
        with patch.object(whisper_local.subprocess, "run",
                          return_value=completed(stdout="whisper.cpp version: 1.9.6")):
            result = self.bridge.test_stt_connection("whisper_local")
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["data"]["ok"], result)


if __name__ == "__main__":
    unittest.main()
