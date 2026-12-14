"""v1.14.0 Wave 1: Preset Packs export/import and custom preset lifecycle.

Every test runs against a temporary ``prompts.json`` / ``config.json``; the
real user state, the DPAPI vault, native dialogs and the browser are never
touched.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import config_manager  # noqa: E402
import prompt_manager  # noqa: E402
import secret_vault  # noqa: E402
import ui_bridge  # noqa: E402


def pack_payload(presets: list) -> dict:
    return {"schema_version": 1, "app": "YTTranscript", "presets": presets}


def valid_entry(**overrides) -> dict:
    entry = {
        "id": "my-pack",
        "name": "My Pack",
        "file_tag": "MyPack",
        "system_prompt": "Summarize the transcript.",
        "customized": True,
    }
    entry.update(overrides)
    return entry


class PresetPackTestBase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.prompts_path = self.tmp / "prompts.json"
        self.config_path = self.tmp / "config.json"
        self.data_dir = self.tmp / "data"
        self.data_dir.mkdir()
        for patcher in (
            patch.object(prompt_manager, "PROMPTS_PATH", self.prompts_path),
            patch.object(config_manager, "PROMPTS_PATH", self.prompts_path),
            patch.object(config_manager, "CONFIG_PATH", self.config_path),
            patch.object(config_manager, "DATA_DIR", self.data_dir),
            patch.object(secret_vault, "list_active_secrets", return_value=[]),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def save_local(self, presets: list) -> list:
        return prompt_manager.save_presets(presets)

    def write_pack(self, presets: list, name: str = "pack.json") -> Path:
        path = self.tmp / name
        path.write_text(json.dumps(pack_payload(presets)), encoding="utf-8")
        return path

    def make_bridge(self, config: dict | None = None) -> ui_bridge.UiBridge:
        values = dict(config_manager.DEFAULT_CONFIG)
        values.update(config or {})
        return ui_bridge.UiBridge(
            config=values,
            recorder_factory=lambda **kwargs: object(),
        )


class PresetPackContractTests(PresetPackTestBase):
    def test_guard_constants(self):
        self.assertEqual(prompt_manager.PRESET_PACK_SCHEMA_VERSION, 1)
        self.assertEqual(prompt_manager.MAX_PRESET_PACK_BYTES, 512 * 1024)
        self.assertEqual(prompt_manager.MAX_PRESETS_PER_PACK, 50)
        self.assertEqual(prompt_manager.MAX_TOTAL_PRESETS, 64)
        self.assertEqual(prompt_manager.MAX_PRESET_NAME_LEN, 80)
        self.assertEqual(prompt_manager.MAX_PRESET_FILE_TAG_LEN, 40)
        self.assertEqual(prompt_manager.MAX_PRESET_PROMPT_LEN, 16000)
        self.assertTrue(prompt_manager.PRESET_ID_RE.fullmatch("my-pack_2"))
        for bad in ("My Pack", "-leading", "a" * 49, ""):
            self.assertIsNone(prompt_manager.PRESET_ID_RE.fullmatch(bad), bad)

    def test_build_pack_filters_unknown_keys(self):
        pack = prompt_manager.build_preset_pack([valid_entry(evil="payload")])
        self.assertEqual(pack["schema_version"], 1)
        self.assertEqual(pack["app"], "YTTranscript")
        self.assertEqual(len(pack["presets"]), 1)
        self.assertEqual(set(pack["presets"][0]), set(prompt_manager.PRESET_ALLOWED_KEYS))
        self.assertNotIn("evil", pack["presets"][0])

    def test_export_writes_utf8_json_without_temp_leftovers(self):
        dest = self.tmp / "out" / "pack.json"
        result = prompt_manager.export_preset_pack(
            dest,
            presets=[valid_entry(name="Nama \u2014 \u00fcn\u00efcode")],
        )
        self.assertEqual(
            result,
            {"path": str(dest), "count": 1, "schema_version": 1},
        )
        payload = json.loads(dest.read_text(encoding="utf-8"))
        self.assertEqual(payload["presets"][0]["name"], "Nama \u2014 \u00fcn\u00efcode")
        self.assertEqual(list(dest.parent.glob("*.tmp")), [])

    def test_parse_accepts_valid_pack_and_strips_extra_keys(self):
        raw = json.dumps(pack_payload([valid_entry(extra="nope")])).encode("utf-8")
        entries = prompt_manager.parse_preset_pack_bytes(raw)
        self.assertEqual(entries, [valid_entry()])

    def test_parse_rejects_oversized_bytes(self):
        raw = b"x" * (prompt_manager.MAX_PRESET_PACK_BYTES + 1)
        with self.assertRaises(prompt_manager.PresetError) as ctx:
            prompt_manager.parse_preset_pack_bytes(raw)
        self.assertEqual(ctx.exception.code, "PRESET_PACK_TOO_LARGE")

    def test_parse_rejects_invalid_payloads(self):
        cases = {
            "not json": b"{",
            "not utf8": b"\xff\xfe\x00",
            "not object": b"[]",
            "wrong schema": json.dumps(
                {"schema_version": 2, "presets": [valid_entry()]}
            ).encode("utf-8"),
            "missing schema": json.dumps({"presets": [valid_entry()]}).encode("utf-8"),
            "empty presets": json.dumps(
                {"schema_version": 1, "presets": []}
            ).encode("utf-8"),
            "presets not list": json.dumps(
                {"schema_version": 1, "presets": {}}
            ).encode("utf-8"),
            "too many presets": json.dumps(
                {
                    "schema_version": 1,
                    "presets": [valid_entry(id=f"p{index}") for index in range(51)],
                }
            ).encode("utf-8"),
            "item not object": json.dumps(
                {"schema_version": 1, "presets": ["nope"]}
            ).encode("utf-8"),
            "bad id": json.dumps(
                {"schema_version": 1, "presets": [valid_entry(id="Bad ID")]}
            ).encode("utf-8"),
            "duplicate id": json.dumps(
                {
                    "schema_version": 1,
                    "presets": [valid_entry(id="dup"), valid_entry(id="dup")],
                }
            ).encode("utf-8"),
            "empty name": json.dumps(
                {"schema_version": 1, "presets": [valid_entry(name="  ")]}
            ).encode("utf-8"),
            "long name": json.dumps(
                {
                    "schema_version": 1,
                    "presets": [valid_entry(name="x" * 81)],
                }
            ).encode("utf-8"),
            "long file tag": json.dumps(
                {
                    "schema_version": 1,
                    "presets": [valid_entry(file_tag="x" * 41)],
                }
            ).encode("utf-8"),
            "empty prompt": json.dumps(
                {"schema_version": 1, "presets": [valid_entry(system_prompt=" ")]}
            ).encode("utf-8"),
            "long prompt": json.dumps(
                {
                    "schema_version": 1,
                    "presets": [valid_entry(system_prompt="x" * 16001)],
                }
            ).encode("utf-8"),
            "customized not bool": json.dumps(
                {"schema_version": 1, "presets": [valid_entry(customized="yes")]}
            ).encode("utf-8"),
        }
        for label, raw in cases.items():
            with self.subTest(label):
                with self.assertRaises(prompt_manager.PresetError) as ctx:
                    prompt_manager.parse_preset_pack_bytes(raw)
                self.assertEqual(ctx.exception.code, "PRESET_PACK_INVALID")


class PresetPackImportTests(PresetPackTestBase):
    def test_import_missing_file_is_not_found(self):
        with self.assertRaises(prompt_manager.PresetError) as ctx:
            prompt_manager.import_preset_pack(self.tmp / "missing.json")
        self.assertEqual(ctx.exception.code, "PRESET_NOT_FOUND")

    def test_import_rejects_oversized_file_before_reading(self):
        path = self.tmp / "huge.json"
        path.write_bytes(b"x" * (prompt_manager.MAX_PRESET_PACK_BYTES + 1))
        with patch.object(
            Path,
            "read_bytes",
            side_effect=AssertionError("oversized pack must be rejected before reading"),
        ):
            with self.assertRaises(prompt_manager.PresetError) as ctx:
                prompt_manager.import_preset_pack(path)
        self.assertEqual(ctx.exception.code, "PRESET_PACK_TOO_LARGE")

    def test_import_merges_builtin_and_custom_policies(self):
        self.save_local(
            prompt_manager.default_presets()
            + [valid_entry(id="existing-pack", name="Existing")]
        )
        pack = self.write_pack(
            [
                valid_entry(
                    id="brief",
                    name="Brief Imported",
                    system_prompt="Imported brief.",
                    customized=True,
                ),
                valid_entry(
                    id="study",
                    name="Study Skipped",
                    system_prompt="Should never apply.",
                    customized=False,
                ),
                valid_entry(
                    id="existing-pack",
                    name="Existing Updated",
                    system_prompt="Updated prompt.",
                ),
                valid_entry(
                    id="brand-new",
                    name="Brand New",
                    system_prompt="New prompt.",
                ),
            ]
        )
        result = prompt_manager.import_preset_pack(pack)
        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["updated"], 2)
        self.assertEqual(result["skipped"], 1)
        saved = {item["id"]: item for item in prompt_manager.load_presets()}
        self.assertEqual(result["total"], len(saved))
        self.assertEqual(result["presets"], prompt_manager.load_presets())
        self.assertEqual(saved["brief"]["name"], "Brief Imported")
        self.assertTrue(saved["brief"]["customized"])
        self.assertNotEqual(saved["study"]["system_prompt"], "Should never apply.")
        self.assertEqual(saved["existing-pack"]["name"], "Existing Updated")
        self.assertTrue(saved["existing-pack"]["customized"])
        self.assertEqual(saved["brand-new"]["system_prompt"], "New prompt.")
        self.assertTrue(saved["brand-new"]["customized"])

    def test_import_rejects_when_total_limit_exceeded(self):
        presets = prompt_manager.default_presets()
        while len(presets) < prompt_manager.MAX_TOTAL_PRESETS:
            presets.append(valid_entry(id=f"custom-{len(presets)}"))
        self.save_local(presets)
        pack = self.write_pack([valid_entry(id="one-too-many")])
        with self.assertRaises(prompt_manager.PresetError) as ctx:
            prompt_manager.import_preset_pack(pack)
        self.assertEqual(ctx.exception.code, "PRESET_LIMIT_EXCEEDED")
        self.assertEqual(
            len(prompt_manager.load_presets()),
            prompt_manager.MAX_TOTAL_PRESETS,
        )


class CustomPresetLifecycleTests(PresetPackTestBase):
    def test_delete_custom_preset_removes_only_that_entry(self):
        self.save_local(prompt_manager.default_presets() + [valid_entry(id="to-delete")])
        presets = prompt_manager.delete_custom_preset("to-delete")
        self.assertNotIn("to-delete", [item["id"] for item in presets])
        self.assertEqual(len(presets), len(prompt_manager.default_presets()))

    def test_delete_builtin_preset_is_rejected(self):
        with self.assertRaises(prompt_manager.PresetError) as ctx:
            prompt_manager.delete_custom_preset("brief")
        self.assertEqual(ctx.exception.code, "PRESET_BUILTIN_READONLY")

    def test_delete_unknown_preset_is_rejected(self):
        with self.assertRaises(prompt_manager.PresetError) as ctx:
            prompt_manager.delete_custom_preset("ghost")
        self.assertEqual(ctx.exception.code, "PRESET_NOT_FOUND")

    def test_reset_all_presets_keeps_custom_presets(self):
        self.save_local(
            prompt_manager.default_presets() + [valid_entry(id="keep-me")]
        )
        prompt_manager.update_preset("brief", system_prompt="EDITED BRIEF")
        presets = {item["id"]: item for item in prompt_manager.reset_all_presets()}
        self.assertIn("keep-me", presets)
        default_brief = next(
            item for item in prompt_manager.DEFAULT_PRESETS if item["id"] == "brief"
        )
        self.assertEqual(presets["brief"]["system_prompt"], default_brief["system_prompt"])

    def test_update_preset_enforces_limits(self):
        cases = {
            "long name": {"name": "x" * (prompt_manager.MAX_PRESET_NAME_LEN + 1)},
            "long file tag": {
                "file_tag": "x" * (prompt_manager.MAX_PRESET_FILE_TAG_LEN + 1)
            },
            "empty prompt": {"system_prompt": "   "},
            "long prompt": {
                "system_prompt": "x" * (prompt_manager.MAX_PRESET_PROMPT_LEN + 1)
            },
        }
        for label, kwargs in cases.items():
            with self.subTest(label):
                with self.assertRaises(ValueError):
                    prompt_manager.update_preset("brief", **kwargs)

    def test_normalize_drops_unknown_custom_keys(self):
        self.save_local([valid_entry(id="clean-me", evil="payload")])
        raw = json.loads(self.prompts_path.read_text(encoding="utf-8"))
        entry = next(item for item in raw["presets"] if item["id"] == "clean-me")
        self.assertNotIn("evil", entry)
        self.assertEqual(set(entry), set(prompt_manager.PRESET_ALLOWED_KEYS))


class PresetSelectionConfigTests(PresetPackTestBase):
    def test_custom_preset_id_survives_normalization(self):
        self.save_local(prompt_manager.default_presets() + [valid_entry(id="my-pack")])
        config, _warnings = config_manager.normalize_config(
            {"ai_selected_preset": "my-pack"}
        )
        self.assertEqual(config["ai_selected_preset"], "my-pack")

    def test_unknown_preset_falls_back_to_exhaustive(self):
        self.save_local(prompt_manager.default_presets())
        config, _warnings = config_manager.normalize_config(
            {"ai_selected_preset": "ghost"}
        )
        self.assertEqual(config["ai_selected_preset"], "exhaustive")

    def test_deleted_custom_preset_falls_back_to_exhaustive(self):
        self.save_local(prompt_manager.default_presets() + [valid_entry(id="my-pack")])
        config, _warnings = config_manager.normalize_config(
            {"ai_selected_preset": "my-pack"}
        )
        self.assertEqual(config["ai_selected_preset"], "my-pack")
        prompt_manager.delete_custom_preset("my-pack")
        config, _warnings = config_manager.normalize_config(
            {"ai_selected_preset": "my-pack"}
        )
        self.assertEqual(config["ai_selected_preset"], "exhaustive")


class PresetPackBridgeTests(PresetPackTestBase):
    def test_export_presets_pack_uses_save_dialog_and_writes_json(self):
        bridge = self.make_bridge()
        dest = self.tmp / "chosen"
        calls: dict = {}

        def fake_dialog(kind: str, **kwargs):
            calls.update({"kind": kind, **kwargs})
            return [str(dest)]

        with patch.object(bridge, "_dialog", side_effect=fake_dialog):
            result = bridge.export_presets_pack()
        self.assertTrue(result["ok"])
        data = result["data"]
        self.assertFalse(data["cancelled"])
        expected = dest.with_suffix(".json")
        # The bridge returns the resolved path; Windows runners expose the
        # temp dir through an 8.3 short name (RUNNER~1), so compare resolved.
        self.assertEqual(Path(data["path"]).resolve(), expected.resolve())
        self.assertEqual(data["count"], len(prompt_manager.load_presets()))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(calls["kind"], "json")
        self.assertTrue(calls["save"])
        self.assertEqual(calls["save_filename"], "yttranscript-presets.json")
        self.assertTrue(dest.with_suffix(".json").is_file())

    def test_export_cancel_is_ok_and_writes_nothing(self):
        bridge = self.make_bridge()
        with patch.object(bridge, "_dialog", return_value=None):
            result = bridge.export_presets_pack()
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"], {"cancelled": True})
        self.assertEqual(list(self.tmp.glob("*.json")), [])

    def test_export_refuses_app_data_directory(self):
        bridge = self.make_bridge()
        dest = self.data_dir / "config.json"
        with patch.object(bridge, "_dialog", return_value=[str(dest)]):
            result = bridge.export_presets_pack()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_code"], "PRESET_PACK_PATH_BLOCKED")
        self.assertFalse(dest.exists())

    def test_import_presets_pack_counts(self):
        bridge = self.make_bridge()
        path = self.write_pack([valid_entry(id="bridge-new")])
        with patch.object(bridge, "_dialog", return_value=[str(path)]):
            result = bridge.import_presets_pack()
        self.assertTrue(result["ok"])
        data = result["data"]
        self.assertFalse(data["cancelled"])
        self.assertEqual(data["imported"], 1)
        self.assertEqual(data["updated"], 0)
        self.assertEqual(data["skipped"], 0)
        self.assertEqual(data["total"], len(data["presets"]))
        self.assertIn("bridge-new", [item["id"] for item in data["presets"]])

    def test_import_cancel_is_ok(self):
        bridge = self.make_bridge()
        with patch.object(bridge, "_dialog", return_value=None):
            result = bridge.import_presets_pack()
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"], {"cancelled": True})

    def test_import_invalid_pack_returns_error_code(self):
        bridge = self.make_bridge()
        path = self.tmp / "bad.json"
        path.write_text("{}", encoding="utf-8")
        with patch.object(bridge, "_dialog", return_value=[str(path)]):
            result = bridge.import_presets_pack()
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_code"], "PRESET_PACK_INVALID")

    def test_delete_preset_resets_active_selection(self):
        self.save_local(prompt_manager.default_presets() + [valid_entry(id="my-pack")])
        bridge = self.make_bridge({"ai_selected_preset": "my-pack"})
        result = bridge.delete_preset("my-pack")
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["ai_selected_preset"], "exhaustive")
        self.assertNotIn("my-pack", [item["id"] for item in result["data"]["presets"]])
        saved = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["ai_selected_preset"], "exhaustive")

    def test_delete_inactive_custom_preset_keeps_selection(self):
        self.save_local(prompt_manager.default_presets() + [valid_entry(id="other")])
        bridge = self.make_bridge({"ai_selected_preset": "exhaustive"})
        result = bridge.delete_preset("other")
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["ai_selected_preset"], "exhaustive")

    def test_delete_builtin_and_unknown_error_codes(self):
        bridge = self.make_bridge()
        self.assertEqual(
            bridge.delete_preset("brief")["error_code"], "PRESET_BUILTIN_READONLY"
        )
        self.assertEqual(
            bridge.delete_preset("ghost")["error_code"], "PRESET_NOT_FOUND"
        )


if __name__ == "__main__":
    unittest.main()
