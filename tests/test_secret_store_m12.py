"""M1.2 tests: SecretStore contract + DPAPI vault hardening (ADR 0014 §4)."""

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

import ai_providers  # noqa: E402
import config_manager  # noqa: E402
import secret_vault  # noqa: E402
import ui_bridge  # noqa: E402

KEY_A = "sk-ACTIVE-KEY-00001111"
KEY_B = "sk-UNRELATED-KEY-22223333"
KEY_C = "sk-LEGACY-PLAINTEXT-44445555"


def fake_cipher():
    secret_vault.set_cipher_backend(
        lambda data: base64.b64encode(data[::-1]),
        lambda blob: base64.b64decode(blob)[::-1],
    )


class VaultCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault_file = self.root / "data" / "secrets.dat"
        self.config_path = self.root / "data" / "config.json"
        for patcher in (
            patch.object(secret_vault, "VAULT_PATH", self.vault_file),
            patch.object(config_manager, "CONFIG_PATH", self.config_path),
            patch.object(config_manager, "ensure_layout", lambda: None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(secret_vault.reset_cipher_backend)
        self.addCleanup(secret_vault.clear_tracked_secrets)
        fake_cipher()

    def bak_file(self):
        return self.vault_file.with_name(self.vault_file.name + ".bak")


class HintTests(unittest.TestCase):
    def test_last4_hints(self):
        self.assertEqual(secret_vault.compute_key_hint(KEY_A), "••••1111")
        self.assertEqual(secret_vault.compute_key_hint("abcdefgh"), "••••efgh")
        self.assertEqual(secret_vault.compute_key_hint("abcdefg"), "••••fg")
        self.assertEqual(secret_vault.compute_key_hint("abcdef"), "••••ef")
        self.assertEqual(secret_vault.compute_key_hint("abcde"), "••••")
        self.assertEqual(secret_vault.compute_key_hint("a"), "••••")
        self.assertEqual(secret_vault.compute_key_hint(""), "")



class LegacyHintTests(VaultCase):
    def test_existing_first4_hint_entry_loads_cleanly(self):
        secret_vault.set_secret("p1", KEY_A)
        payload = json.loads(self.vault_file.read_text(encoding="utf-8"))
        payload["entries"]["p1"]["hint"] = "sk-A••••"  # legacy first-4 hint
        self.vault_file.write_text(json.dumps(payload), encoding="utf-8")
        plaintext, status = secret_vault.get_secret("p1")
        self.assertEqual((plaintext, status), (KEY_A, "configured"))
        self.assertEqual(secret_vault.get_status_and_hint("p1"), ("configured", "sk-A••••"))


class SecretStoreContractTests(VaultCase):
    def test_dpapi_store_contract_and_module_delegation(self):
        store = secret_vault.DpapiSecretStore()
        self.assertIsInstance(store, secret_vault.SecretStore)
        meta = store.set("p1", KEY_A)
        self.assertEqual(meta.key_id, "p1")
        self.assertEqual(meta.status, "configured")
        self.assertEqual(meta.hint, "••••1111")
        self.assertEqual(store.get("p1"), KEY_A)
        status = store.status("p1")
        self.assertEqual((status.status, status.hint), ("configured", "••••1111"))
        self.assertEqual(store.status("nope").status, "missing")
        self.assertIsNone(store.get("nope"))
        self.assertTrue(store.delete("p1"))
        self.assertFalse(store.delete("p1"))
        # Module-level delegations keep the legacy shapes exactly.
        hint = secret_vault.set_secret("p2", KEY_B)
        self.assertEqual(hint, "••••3333")
        self.assertEqual(secret_vault.get_secret("p2"), (KEY_B, "configured"))
        self.assertEqual(secret_vault.get_status_and_hint("p2"), ("configured", "••••3333"))
        self.assertTrue(secret_vault.has_secret("p2"))
        secret_vault.clear_secret("p2")
        self.assertEqual(secret_vault.get_secret("p2"), (None, "missing"))


class BackupRecoveryTests(VaultCase):
    def test_bak_created_and_recovery_on_corrupt_main(self):
        secret_vault.set_secret("p1", KEY_A)
        secret_vault.set_secret("p2", KEY_B)
        self.assertTrue(self.bak_file().is_file())
        bak = json.loads(self.bak_file().read_text(encoding="utf-8"))
        self.assertIn("p1", bak["entries"])  # known-good previous state
        self.vault_file.write_text("{ corrupt", encoding="utf-8")
        plaintext, status = secret_vault.get_secret("p1")
        self.assertEqual((plaintext, status), (KEY_A, "configured"))
        warning = secret_vault.last_load_warning()
        self.assertIn("recover", warning.lower())
        self.assertNotIn(KEY_A, warning)
        # Main file restored to a parseable vault again.
        json.loads(self.vault_file.read_text(encoding="utf-8"))

    def test_corrupt_both_quarantines_and_refuses_overwrite(self):
        secret_vault.set_secret("p1", KEY_A)
        secret_vault.set_secret("p2", KEY_B)
        self.vault_file.write_text("{ garbage-main", encoding="utf-8")
        self.bak_file().write_text("{ garbage-bak", encoding="utf-8")
        self.assertEqual(secret_vault.get_secret("p1"), (None, "corrupt"))
        self.assertEqual(secret_vault.get_status_and_hint("p1"), ("corrupt", ""))
        self.assertFalse(secret_vault.has_secret("p1"))
        quarantined = list(self.root.rglob("secrets.dat.corrupt.*"))
        self.assertEqual(len(quarantined), 1)
        self.assertIn("garbage-main", quarantined[0].read_text(encoding="utf-8"))
        with self.assertRaises(secret_vault.VaultCorruptError):
            secret_vault.set_secret("p3", KEY_A)
        # Corrupt main file preserved verbatim — never silently overwritten.
        self.assertEqual(self.vault_file.read_text(encoding="utf-8"), "{ garbage-main")


class BridgeAtomicityTests(VaultCase):
    def make_bridge(self):
        return ui_bridge.UiBridge(config=config_manager.normalize_config({})[0])

    def test_upsert_rolls_back_when_vault_write_fails(self):
        bridge = self.make_bridge()
        config_manager.save_config(bridge.config)
        before = self.config_path.read_text(encoding="utf-8")
        with patch.object(secret_vault, "set_secret", side_effect=secret_vault.VaultError("disk full")):
            result = bridge.upsert_ai_profile({
                "id": "new-profile", "label": "New", "kind": "openai_compatible",
                "transient_api_key": KEY_A,
            })
        self.assertFalse(result["ok"], result)
        self.assertEqual(result.get("error_code"), "VAULT_WRITE_FAILED")
        self.assertNotIn(KEY_A, json.dumps(result))
        self.assertEqual(self.config_path.read_text(encoding="utf-8"), before)
        ids = [p.get("id") for p in bridge.config.get("ai_profiles") or []]
        self.assertNotIn("new-profile", ids)

    def test_save_settings_propagates_vault_failure(self):
        bridge = self.make_bridge()
        config_manager.save_config(bridge.config)
        with patch.object(secret_vault, "set_secret", side_effect=secret_vault.VaultError("disk full")):
            result = bridge.save_settings({"ai_api_key": KEY_C, "ai_active_model": "gpt-x"})
        self.assertFalse(result["ok"], result)
        self.assertEqual(result.get("error_code"), "VAULT_WRITE_FAILED")
        self.assertNotIn(KEY_C, json.dumps(result))

    def test_save_settings_migrates_legacy_key_on_success(self):
        bridge = self.make_bridge()
        result = bridge.save_settings({"ai_api_key": KEY_C})
        self.assertTrue(result["ok"], result)
        self.assertNotIn(KEY_C, json.dumps(result))
        self.assertEqual(secret_vault.get_secret("openai-default")[0], KEY_C)
        self.assertNotIn(KEY_C, self.config_path.read_text(encoding="utf-8"))


class ActiveScrubbingTests(VaultCase):
    def profile_config(self):
        return config_manager.normalize_config({
            "ai_profiles": [{
                "id": "p-active", "label": "Active", "kind": "openai_compatible",
                "base_url": "https://api.openai.com/v1", "default_model": "m1",
                "requires_key": True,
            }],
            "ai_active_profile_id": "p-active",
            "ai_active_model": "m1",
        })[0]

    def test_resolve_tracks_only_active_key_and_scrubs_it(self):
        secret_vault.set_secret("p-active", KEY_A)
        secret_vault.set_secret("integration:notion", KEY_B)
        decrypted: list[bytes] = []
        real_unprotect = secret_vault._unprotect_data

        def counting_unprotect(blob: bytes) -> bytes:
            decrypted.append(blob)
            return real_unprotect(blob)

        cfg = self.profile_config()
        with patch.object(secret_vault, "_unprotect_data", counting_unprotect):
            resolved = ai_providers.resolve_provider_config(cfg, profile_id="p-active")
            self.assertEqual(resolved.api_key, KEY_A)
            decrypted.clear()
            cleaned = ai_providers.sanitize_error(f"boom {KEY_A} failed", resolved.api_key)
        self.assertNotIn(KEY_A, cleaned)
        self.assertIn(KEY_A, secret_vault.list_tracked_secrets())
        self.assertNotIn(KEY_B, secret_vault.list_tracked_secrets())
        self.assertEqual(secret_vault.list_active_secrets(), secret_vault.list_tracked_secrets())
        # Scrubbing the active key must not decrypt unrelated vault entries.
        self.assertEqual(decrypted, [])
        secret_vault.untrack_secret(KEY_A)
        self.assertEqual(secret_vault.list_tracked_secrets(), [])

    def test_summarize_clears_tracked_key_in_finally(self):
        import summarizer

        secret_vault.set_secret("p-active", KEY_A)
        secret_vault.set_secret("integration:notion", KEY_B)
        root = self.root / "Output" / "Chan" / "Transcript"
        root.mkdir(parents=True)
        source = root / "2024-01-02 - Sample.md"
        source.write_text(
            "---\ntitle: Sample\nchannel: Chan\ndate: 2024-01-02T00:00:00+00:00\n"
            "language: en\nurl: https://www.youtube.com/watch?v=abcdefghijk\n---\n\n"
            "[00:05] Hello world transcript body.\n",
            encoding="utf-8",
        )
        cfg = self.profile_config()
        cfg["output_dir"] = str(self.root / "Output")
        cfg["ai_overwrite_existing"] = True

        class Resp:
            status_code = 200

            def json(self):
                return {"choices": [{"message": {"content": "# Summary\n\n- Point"}}]}

        with patch.object(ai_providers.requests, "post", return_value=Resp()):
            result = summarizer.summarize_file(source, cfg, preset_key="brief")
        self.assertEqual(result.status, "success", result.message)
        self.assertNotIn(KEY_A, secret_vault.list_tracked_secrets())


class PlaintextFallbackTests(VaultCase):
    def test_resolve_ignores_config_and_payload_plaintext_keys(self):
        secret_vault.set_secret("p-active", KEY_A)
        cfg = config_manager.normalize_config({
            "ai_profiles": [{
                "id": "p-active", "label": "Active", "kind": "openai_compatible",
                "base_url": "https://api.openai.com/v1", "default_model": "m1",
                "requires_key": True,
            }],
            "ai_active_profile_id": "p-active",
            "ai_active_model": "m1",
        })[0]
        cfg["ai_api_key"] = KEY_C
        resolved = ai_providers.resolve_provider_config(
            cfg, profile_id="p-active", payload={"api_key": KEY_C}
        )
        self.assertEqual(resolved.api_key, KEY_A)
        secret_vault.untrack_secret(KEY_A)
        transient = ai_providers.resolve_provider_config(
            cfg, profile_id="p-active", transient_api_key=KEY_B
        )
        self.assertEqual(transient.api_key, KEY_B)
        secret_vault.untrack_secret(KEY_B)

    def test_resolve_without_vault_entry_is_empty_not_legacy(self):
        cfg = config_manager.normalize_config({
            "ai_profiles": [{
                "id": "p-active", "label": "Active", "kind": "openai_compatible",
                "base_url": "https://api.openai.com/v1", "default_model": "m1",
                "requires_key": True,
            }],
            "ai_active_profile_id": "p-active",
            "ai_active_model": "m1",
            "ai_api_key": KEY_C,
        })[0]
        cfg["ai_api_key"] = KEY_C
        resolved = ai_providers.resolve_provider_config(cfg, profile_id="p-active")
        self.assertEqual(resolved.api_key, "")


class LoadMigrationRegressionTests(VaultCase):
    def test_load_config_still_migrates_legacy_key_once(self):
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(json.dumps({
            "ai_api_base_url": "https://api.openai.com/v1",
            "ai_model": "gpt-x",
            "ai_api_key": KEY_C,
        }), encoding="utf-8")
        config, _warnings = config_manager.load_config()
        self.assertEqual(secret_vault.get_secret(config["ai_active_profile_id"])[0], KEY_C)
        self.assertNotIn(KEY_C, self.config_path.read_text(encoding="utf-8"))
        self.assertNotIn("ai_api_key", config)


class ResetCorruptVaultTests(VaultCase):
    def corrupt_both(self):
        secret_vault.set_secret("p1", KEY_A)
        secret_vault.set_secret("p2", KEY_B)
        self.vault_file.write_text("{ garbage-main", encoding="utf-8")
        self.bak_file().write_text("{ garbage-bak", encoding="utf-8")

    def test_reset_preserves_quarantine_and_unblocks_writes(self):
        self.corrupt_both()
        # Blind overwrite is still refused before any explicit reset.
        with self.assertRaises(secret_vault.VaultCorruptError):
            secret_vault.set_secret("p3", KEY_A)
        quarantined = sorted(self.root.rglob("secrets.dat.corrupt.*"))
        self.assertEqual(len(quarantined), 1)
        quarantine_before = quarantined[0].read_text(encoding="utf-8")
        self.assertEqual(quarantine_before, "{ garbage-main")

        self.assertTrue(secret_vault.reset_corrupt_vault())
        # Quarantine copy preserved verbatim; vault reinitialized clean.
        self.assertTrue(quarantined[0].is_file())
        self.assertEqual(quarantined[0].read_text(encoding="utf-8"), quarantine_before)
        self.assertEqual(secret_vault.vault_health(), "ok")
        secret_vault.set_secret("p3", KEY_A)
        self.assertEqual(secret_vault.get_secret("p3"), (KEY_A, "configured"))
        # Later writes never touch the quarantine artifact.
        self.assertEqual(quarantined[0].read_text(encoding="utf-8"), quarantine_before)
        # Resetting a healthy vault is a no-op.
        self.assertFalse(secret_vault.reset_corrupt_vault())

    def test_bridge_reset_action_recovers_and_reports_ok(self):
        self.corrupt_both()
        bridge = ui_bridge.UiBridge(config=config_manager.normalize_config({})[0])
        boot = bridge.get_bootstrap()
        self.assertEqual(boot["data"]["vault_status"], "corrupt")
        self.assertEqual(boot["data"]["config"]["vault_status"], "corrupt")
        result = bridge.reset_corrupt_vault()
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["data"]["reset"])
        self.assertEqual(result["data"]["vault_status"], "ok")
        self.assertEqual(result["data"]["config"]["vault_status"], "ok")
        saved = bridge.set_profile_api_key("openai-default", KEY_A)
        self.assertTrue(saved["ok"], saved)


class TrackedRegistryThreadSafetyTests(VaultCase):
    def test_concurrent_track_untrack_and_snapshot_copy(self):
        import threading

        shared = "sk-SHARED-TRACKED-77778888"
        errors: list[BaseException] = []

        def worker(index: int) -> None:
            try:
                own = f"sk-WORKER-{index}-SECRET-1234abcd"
                for _ in range(200):
                    secret_vault.track_secret(own)
                    secret_vault.track_secret(shared)
                    snapshot = secret_vault.list_tracked_secrets()
                    snapshot.append("mutated-copy")  # must not affect registry
                    secret_vault.untrack_secret(shared)
                    secret_vault.untrack_secret(own)
            except BaseException as exc:  # pragma: no cover - failure signal
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(secret_vault.list_tracked_secrets(), [])
        self.assertNotIn("mutated-copy", secret_vault.list_tracked_secrets())


class PackagingGuardTests(unittest.TestCase):
    def test_gitignore_covers_bak_and_corrupt_variants(self):
        ignore = (Path(__file__).resolve().parents[1] / ".gitignore").read_text(encoding="utf-8")
        for pattern in ("secrets.dat.bak", "secrets.dat.*", "data/secrets.dat.bak", "data/secrets.dat.*"):
            self.assertIn(pattern, ignore)

    def test_portable_audit_rejects_vault_sidecar_files(self):
        import importlib.util

        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location(
            "package_portable_guard", root / "scripts" / "package_portable.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for name in (
            "secrets.dat", "secrets.dat.bak", "secrets.dat.tmp",
            "secrets.dat.corrupt.20260101T000000", "config.json",
        ):
            self.assertTrue(module._is_forbidden_filename(name), name)
        for name in ("YTTranscript.exe", "secrets-backup.txt", "my-secrets.dat"):
            self.assertFalse(module._is_forbidden_filename(name), name)
        self.assertIn("secrets.dat.bak", module.FORBIDDEN_FILES)


if __name__ == "__main__":
    unittest.main()
