"""Tests for the DPAPI credential vault (src/secret_vault.py). All HTTP-free."""

from __future__ import annotations

import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import secret_vault  # noqa: E402

SENTINEL = "sk-VAULT-TEST-SECRET-41414141"


class HintTests(unittest.TestCase):
    def test_compute_key_hint_edge_cases(self):
        self.assertEqual(secret_vault.compute_key_hint(""), "")
        self.assertEqual(secret_vault.compute_key_hint("a"), "••••")
        self.assertEqual(secret_vault.compute_key_hint("abcde"), "••••")
        self.assertEqual(secret_vault.compute_key_hint("abcdef"), "••••ef")
        self.assertEqual(secret_vault.compute_key_hint(SENTINEL), "••••4141")
        self.assertEqual(secret_vault.compute_key_hint("sk-proj-xyz"), "••••-xyz")


class VaultPathCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault_file = Path(self.tmp.name) / "secrets.dat"
        patcher = patch.object(secret_vault, "VAULT_PATH", self.vault_file)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(secret_vault.reset_cipher_backend)

    def read_disk(self):
        return self.vault_file.read_text(encoding="utf-8")


@unittest.skipUnless(sys.platform.startswith("win"), "DPAPI round-trip is Windows-only")
class DpapiRoundTripTests(VaultPathCase):
    def test_set_get_clear_round_trip_and_no_plaintext_on_disk(self):
        hint = secret_vault.set_secret("openai-default", SENTINEL)
        self.assertEqual(hint, "••••4141")
        self.assertTrue(self.vault_file.is_file())
        on_disk = self.read_disk()
        self.assertNotIn(SENTINEL, on_disk)

        payload = json.loads(on_disk)
        self.assertEqual(payload["version"], 1)
        entry = payload["entries"]["openai-default"]
        self.assertEqual(entry["hint"], "••••4141")
        self.assertIn("updated_at", entry)
        self.assertTrue(entry["ciphertext_b64"])

        plaintext, status = secret_vault.get_secret("openai-default")
        self.assertEqual(status, "configured")
        self.assertEqual(plaintext, SENTINEL)
        self.assertEqual(secret_vault.get_status_and_hint("openai-default"), ("configured", "••••4141"))
        # M1.2: scrubbing registry holds only tracked in-flight secrets.
        self.assertEqual(secret_vault.list_active_secrets(), [])

        secret_vault.clear_secret("openai-default")
        self.assertEqual(secret_vault.get_secret("openai-default"), (None, "missing"))
        self.assertEqual(secret_vault.get_status_and_hint("openai-default"), ("missing", ""))
        self.assertEqual(secret_vault.list_active_secrets(), [])

    def test_replace_secret_overwrites_entry(self):
        secret_vault.set_secret("p1", SENTINEL)
        secret_vault.set_secret("p1", "sk-REPLACED-KEY-9999")
        plaintext, status = secret_vault.get_secret("p1")
        self.assertEqual((plaintext, status), ("sk-REPLACED-KEY-9999", "configured"))
        self.assertNotIn("sk-REPLACED-KEY-9999", self.read_disk())
        self.assertNotIn(SENTINEL, self.read_disk())

    def test_missing_file_and_missing_profile(self):
        self.assertFalse(self.vault_file.exists())
        self.assertEqual(secret_vault.get_secret("nope"), (None, "missing"))
        secret_vault.set_secret("p1", SENTINEL)
        self.assertEqual(secret_vault.get_secret("other"), (None, "missing"))

    def test_empty_key_clears_and_returns_blank_hint(self):
        secret_vault.set_secret("p1", SENTINEL)
        self.assertEqual(secret_vault.set_secret("p1", ""), "")
        self.assertEqual(secret_vault.get_secret("p1"), (None, "missing"))


class LockedOtherPcTests(VaultPathCase):
    def test_unprotect_failure_reports_locked_without_crashing(self):
        def fake_protect(data: bytes) -> bytes:
            return b"cipher:" + data[::-1]

        def fake_unprotect(blob: bytes) -> bytes:
            raise secret_vault.VaultError("locked to another PC")

        secret_vault.set_cipher_backend(fake_protect, fake_unprotect)
        # Written through the fake backend; reads now fail like another PC.
        secret_vault.set_cipher_backend(fake_protect, fake_unprotect)
        with patch.object(secret_vault, "_custom_unprotect", fake_unprotect):
            hint = secret_vault.set_secret("p1", SENTINEL)
        self.assertEqual(hint, "••••4141")

        with patch.object(secret_vault, "_custom_unprotect", fake_unprotect):
            self.assertEqual(secret_vault.get_secret("p1"), (None, "locked_other_pc"))
            status, stored_hint = secret_vault.get_status_and_hint("p1")
        self.assertEqual(status, "locked_other_pc")
        self.assertEqual(stored_hint, "••••4141")  # preserved outside ciphertext
        self.assertEqual(secret_vault.list_active_secrets(), [])

    def test_injected_backend_round_trip_is_deterministic(self):
        secret_vault.set_cipher_backend(
            lambda data: base64.b64encode(data[::-1]),
            lambda blob: base64.b64decode(blob)[::-1],
        )
        secret_vault.set_secret("p1", SENTINEL)
        self.assertEqual(secret_vault.get_secret("p1"), (SENTINEL, "configured"))
        self.assertNotIn(SENTINEL, self.read_disk())

    def test_corrupted_ciphertext_reports_locked(self):
        self.vault_file.write_text(json.dumps({
            "version": 1,
            "entries": {"p1": {"ciphertext_b64": "!!!not-base64!!!", "hint": "••••4141",
                               "updated_at": "2026-01-01T00:00:00+00:00"}},
        }), encoding="utf-8")
        self.assertEqual(secret_vault.get_secret("p1"), (None, "locked_other_pc"))
        self.assertEqual(secret_vault.get_status_and_hint("p1")[0], "locked_other_pc")

    def test_corrupted_vault_file_surfaces_corrupt_status(self):
        self.vault_file.write_text("{ not json", encoding="utf-8")
        # M1.2: corruption is surfaced explicitly, never silent-empty.
        self.assertEqual(secret_vault.get_secret("p1"), (None, "corrupt"))
        self.assertEqual(secret_vault.get_status_and_hint("p1"), ("corrupt", ""))

    def test_truncated_vault_file_degrades_without_crashing(self):
        valid = json.dumps({
            "version": 1,
            "entries": {"p1": {"ciphertext_b64": "QUJD", "hint": "••••4141",
                               "updated_at": "2026-01-01T00:00:00+00:00"}},
        })
        self.vault_file.write_text(valid[: len(valid) // 2], encoding="utf-8")  # truncated mid-string
        self.assertEqual(secret_vault.get_secret("p1"), (None, "corrupt"))
        self.assertEqual(secret_vault.get_status_and_hint("p1"), ("corrupt", ""))
        self.assertEqual(secret_vault.list_active_secrets(), [])

    def test_empty_short_and_fieldless_ciphertexts_report_locked(self):
        self.vault_file.write_text(json.dumps({
            "version": 1,
            "entries": {
                "p-empty": {"ciphertext_b64": "", "hint": "••••4141", "updated_at": "t"},
                "p-short": {"ciphertext_b64": base64.b64encode(b"tiny").decode(), "hint": "••••4141", "updated_at": "t"},
                "p-fieldless": {"hint": "••••4141"},
                "p-junk": "not-a-dict",
            },
        }), encoding="utf-8")
        for profile_id in ("p-empty", "p-short", "p-fieldless"):
            self.assertEqual(secret_vault.get_secret(profile_id), (None, "locked_other_pc"), profile_id)
            self.assertEqual(secret_vault.get_status_and_hint(profile_id)[0], "locked_other_pc", profile_id)
        self.assertEqual(secret_vault.get_secret("p-junk"), (None, "missing"))
        self.assertEqual(secret_vault.list_active_secrets(), [])

    def test_empty_secrets_never_reach_dpapi(self):
        with self.assertRaises(secret_vault.VaultError):
            secret_vault._protect_data(b"")
        with self.assertRaises(secret_vault.VaultError):
            secret_vault._unprotect_data(b"")
        with self.assertRaises(secret_vault.VaultError):
            secret_vault._dpapi_protect(b"")
        with self.assertRaises(secret_vault.VaultError):
            secret_vault._dpapi_unprotect(b"")


class ScrubberUpgradeTests(unittest.TestCase):
    def test_all_provider_prefixes_and_extra_secrets_scrubbed(self):
        from secret_safety import sanitize

        text = (
            "a sk-livekey123456 b sk-proj-key123456 c sk-ant-key123456 "
            "d sk-or-key123456 e AIzaSyKey123456 f gsk_key123456 g xai-key123456 "
            f"h {SENTINEL} i custom-transient j nvapi-TESTSECRET123456"
        )
        cleaned = sanitize(text, extra_secrets=[SENTINEL, "custom-transient"])
        for fragment in ("sk-livekey123456", "sk-proj-key123456", "sk-ant-key123456",
                         "sk-or-key123456", "AIzaSyKey123456", "gsk_key123456",
                         "xai-key123456", "nvapi-TESTSECRET123456", SENTINEL, "custom-transient"):
            self.assertNotIn(fragment, cleaned)
        self.assertIn("[REDACTED]", cleaned)

    def test_sanitize_accepts_collection_as_api_key_argument(self):
        from secret_safety import sanitize

        cleaned = sanitize(f"leaked {SENTINEL}", [SENTINEL])
        self.assertNotIn(SENTINEL, cleaned)


if __name__ == "__main__":
    unittest.main()
