"""v1.7.0 Stage 2 TDD: Notion exporter + DPAPI write-only token (ADR 0010 §2)."""

from __future__ import annotations

import base64
import json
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
import notion_exporter  # noqa: E402
import orchestration  # noqa: E402
import secret_vault  # noqa: E402
import ui_bridge  # noqa: E402
from secret_safety import sanitize  # noqa: E402

SENTINEL = "ntn_1234567890ABCDEFsentinelSECRET9999"
SENTINEL_SECRET = "secret_1234567890ABCDEFsentinelSECRET9999"
PARENT_ID = "12345678-1234-1234-1234-1234567890ab"
PAGE_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
PAGE_URL = f"https://www.notion.so/{PAGE_ID}"


class FakeResponse:
    def __init__(self, payload=None, status_code=200, text=""):
        self._payload = payload or {}
        self.status_code = status_code
        self.text = text or json.dumps(self._payload)
        self.headers = {}

    def json(self):
        return self._payload


def rich_text_of(block):
    body = block.get(block.get("type", ""), {})
    return body.get("rich_text", []) if isinstance(body, dict) else []


def plain_of(block):
    return "".join(seg.get("text", {}).get("content", "") for seg in rich_text_of(block))


class MarkdownConversionTests(unittest.TestCase):
    def test_headings_paragraphs_lists_quote_divider(self):
        md = (
            "# Title One\n\n"
            "## Title Two\n\n"
            "### Title Three\n\n"
            "#### Title Four\n\n"
            "A paragraph with **bold** and *italic* and `code` and "
            "[a link](https://example.test/x).\n\n"
            "- first bullet\n"
            "- second bullet\n"
            "1. first numbered\n"
            "2. second numbered\n\n"
            "> quoted wisdom\n\n"
            "---\n\n"
            "After divider.\n"
        )
        blocks = notion_exporter.markdown_to_notion_blocks(md)
        types = [b["type"] for b in blocks]
        self.assertEqual(
            types[:4], ["heading_1", "heading_2", "heading_3", "heading_3"], types
        )
        para = blocks[4]
        self.assertEqual(para["type"], "paragraph")
        segs = rich_text_of(para)
        texts = [s["text"]["content"] for s in segs]
        self.assertIn("A paragraph with ", texts)
        self.assertIn("bold", texts)
        self.assertIn("italic", texts)
        self.assertIn("code", texts)
        self.assertIn("a link", texts)
        bold_seg = next(s for s in segs if s["text"]["content"] == "bold")
        self.assertTrue(bold_seg["annotations"]["bold"])
        italic_seg = next(s for s in segs if s["text"]["content"] == "italic")
        self.assertTrue(italic_seg["annotations"]["italic"])
        code_seg = next(s for s in segs if s["text"]["content"] == "code")
        self.assertTrue(code_seg["annotations"]["code"])
        link_seg = next(s for s in segs if s["text"]["content"] == "a link")
        self.assertEqual(link_seg["text"]["link"]["url"], "https://example.test/x")
        self.assertEqual(types[5:9], ["bulleted_list_item", "bulleted_list_item",
                                       "numbered_list_item", "numbered_list_item"])
        self.assertEqual(plain_of(blocks[5]), "first bullet")
        self.assertEqual(blocks[9]["type"], "quote")
        self.assertEqual(plain_of(blocks[9]), "quoted wisdom")
        self.assertEqual(blocks[10]["type"], "divider")
        self.assertEqual(plain_of(blocks[11]), "After divider.")

    def test_fenced_code_and_mermaid_blocks(self):
        md = (
            "```python\nprint('hi')\n```\n\n"
            "```mermaid\nflowchart TD\n  A --> B\n```\n\n"
            "```\nno language\n```\n"
        )
        blocks = notion_exporter.markdown_to_notion_blocks(md)
        self.assertEqual([b["type"] for b in blocks], ["code", "code", "code"])
        self.assertEqual(blocks[0]["code"]["language"], "python")
        self.assertEqual(plain_of(blocks[0]), "print('hi')")
        # Mermaid has no Notion code language: preserved as plain text code.
        self.assertEqual(blocks[1]["code"]["language"], "plain text")
        self.assertIn("flowchart TD", plain_of(blocks[1]))
        self.assertEqual(blocks[2]["code"]["language"], "plain text")

    def test_long_paragraph_rich_text_chunked_at_2000(self):
        long_text = "x" * 4500
        blocks = notion_exporter.markdown_to_notion_blocks(long_text + "\n")
        self.assertEqual(len(blocks), 1)
        segs = rich_text_of(blocks[0])
        self.assertTrue(all(len(s["text"]["content"]) <= 2000 for s in segs))
        self.assertEqual("".join(s["text"]["content"] for s in segs), long_text)
        self.assertGreaterEqual(len(segs), 3)

    def test_long_code_block_split_at_2000(self):
        code = "y" * 4100
        blocks = notion_exporter.markdown_to_notion_blocks(f"```\n{code}\n```\n")
        self.assertTrue(all(b["type"] == "code" for b in blocks))
        self.assertGreaterEqual(len(blocks), 3)
        for block in blocks:
            for seg in rich_text_of(block):
                self.assertLessEqual(len(seg["text"]["content"]), 2000)
        self.assertEqual("".join(plain_of(b) for b in blocks), code)

    def test_frontmatter_stripped_in_conversion(self):
        md = "---\ntitle: \"T\"\n---\n\n# Heading\n\nBody.\n"
        blocks = notion_exporter.markdown_to_notion_blocks(md)
        joined = " ".join(plain_of(b) for b in blocks)
        self.assertNotIn('title: "T"', joined)
        self.assertEqual(blocks[0]["type"], "heading_1")


class NormalizeIdTests(unittest.TestCase):
    def test_normalize_notion_id_variants(self):
        raw_hex = "123456781234123412341234567890ab"
        self.assertEqual(notion_exporter.normalize_notion_id(raw_hex), PARENT_ID)
        self.assertEqual(notion_exporter.normalize_notion_id(PARENT_ID), PARENT_ID)
        self.assertEqual(notion_exporter.normalize_notion_id(PARENT_ID.upper()), PARENT_ID)
        self.assertEqual(
            notion_exporter.normalize_notion_id(
                f"https://www.notion.so/My-Page-{raw_hex}?pvs=4"
            ),
            PARENT_ID,
        )
        self.assertEqual(notion_exporter.normalize_notion_id("  not-an-id  "), "not-an-id")
        self.assertEqual(notion_exporter.normalize_notion_id(""), "")


class ConfigTests(unittest.TestCase):
    def test_export_config_defaults_and_normalization(self):
        defaults = config_manager.DEFAULT_CONFIG
        self.assertEqual(defaults["notion_parent_id"], "")
        self.assertEqual(defaults["notion_parent_type"], "page")
        self.assertIs(defaults["notion_auto_export"], False)
        config, _ = config_manager.normalize_config({})
        self.assertEqual(config["notion_parent_id"], "")
        self.assertEqual(config["notion_parent_type"], "page")
        self.assertIs(config["notion_auto_export"], False)
        config, _ = config_manager.normalize_config(
            {
                "notion_parent_id": "https://www.notion.so/X-123456781234123412341234567890AB?pvs=4",
                "notion_parent_type": "DATABASE",
                "notion_auto_export": "yes",
            }
        )
        self.assertEqual(config["notion_parent_id"], PARENT_ID)
        self.assertEqual(config["notion_parent_type"], "database")
        self.assertIs(config["notion_auto_export"], True)
        config, _ = config_manager.normalize_config({"notion_parent_type": "bogus"})
        self.assertEqual(config["notion_parent_type"], "page")

    def test_save_config_strips_notion_token_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config_path = root / "data" / "config.json"
            config_path.parent.mkdir(parents=True)
            with patch.object(config_manager, "CONFIG_PATH", config_path), \
                    patch.object(config_manager, "ensure_layout", lambda: None), \
                    patch.object(secret_vault, "VAULT_PATH", root / "data" / "secrets.dat"):
                secret_vault.set_cipher_backend(
                    lambda data: base64.b64encode(data[::-1]),
                    lambda blob: base64.b64decode(blob)[::-1],
                )
                try:
                    config, _ = config_manager.normalize_config(
                        {"notion_token": SENTINEL, "notion_api_key": SENTINEL_SECRET}
                    )
                finally:
                    secret_vault.reset_cipher_backend()
                self.assertNotIn("notion_token", config)
                self.assertNotIn("notion_api_key", config)
                saved = config_manager.save_config(
                    {**config, "notion_token": SENTINEL, "notion_api_key": SENTINEL_SECRET}
                )
                self.assertNotIn("notion_token", saved)
                self.assertNotIn("notion_api_key", saved)
                on_disk = config_path.read_text(encoding="utf-8")
                self.assertNotIn(SENTINEL, on_disk)
                self.assertNotIn(SENTINEL_SECRET, on_disk)


class ScrubbingTests(unittest.TestCase):
    def test_notion_token_patterns_scrubbed_without_extra_secrets(self):
        cleaned = sanitize(f"a {SENTINEL} b {SENTINEL_SECRET} c")
        self.assertNotIn(SENTINEL, cleaned)
        self.assertNotIn(SENTINEL_SECRET, cleaned)
        self.assertIn("[REDACTED]", cleaned)


class FakeVaultCase(unittest.TestCase):
    """Bridge with an isolated fake-cipher vault (no DPAPI dependency)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault_file = self.root / "secrets.dat"
        patchers = [
            patch.object(secret_vault, "VAULT_PATH", self.vault_file),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        secret_vault.set_cipher_backend(
            lambda data: base64.b64encode(data[::-1]),
            lambda blob: base64.b64decode(blob)[::-1],
        )
        self.addCleanup(secret_vault.reset_cipher_backend)
        self.output = self.root / "Output"
        self.summary_dir = self.output / "Chan" / "Summary"
        self.summary_dir.mkdir(parents=True)
        self.summary = self.summary_dir / "2026-12-02 - Sample [Exhaustive].md"
        self.summary.write_text(
            "# Summary: Sample\n\n"
            "- **Title:** Sample\n"
            "- **Channel:** Chan\n"
            "- **Date:** 2026-12-02\n"
            "- **Source URL:** https://www.youtube.com/watch?v=abc123XYZ_-\n"
            "- **Preset:** Exhaustive Analyst [Exhaustive]\n\n"
            "Body text.\n",
            encoding="utf-8",
        )
        self.events = []
        # save_config must never touch the real portable config in bridge tests
        # that persist (dismiss/set-token flows call _persist_config only for
        # config writes; token methods do not persist config).
        self.bridge = ui_bridge.UiBridge(
            config={
                "output_dir": str(self.output),
                "notion_parent_id": PARENT_ID,
                "notion_parent_type": "page",
            },
            emit=lambda kind, payload: self.events.append((kind, payload)),
        )


class NotionTokenBridgeTests(FakeVaultCase):
    def test_set_token_write_only_lifecycle(self):
        result = self.bridge.set_notion_token(SENTINEL)
        self.assertTrue(result["ok"], result)
        data = result["data"]
        self.assertEqual(data["notion_token_status"], "configured")
        self.assertEqual(data["notion_token_hint"], "••••9999")
        blob = json.dumps(result)
        self.assertNotIn(SENTINEL, blob)
        # Stored ONLY in the vault under the reserved integration key.
        plaintext, status = secret_vault.get_secret("integration:notion")
        self.assertEqual((plaintext, status), (SENTINEL, "configured"))
        self.assertNotIn(SENTINEL, self.vault_file.read_text(encoding="utf-8"))

        boot = self.bridge.get_bootstrap()
        self.assertTrue(boot["ok"], boot)
        cfg = boot["data"]["config"]
        self.assertEqual(cfg["notion_token_status"], "configured")
        self.assertEqual(cfg["notion_token_hint"], "••••9999")
        self.assertNotIn("notion_token", cfg)
        self.assertNotIn("notion_api_key", cfg)
        self.assertNotIn(SENTINEL, json.dumps(boot))

        # Scrubbing picks up the active integration secret.
        self.assertNotIn(SENTINEL, self.bridge._scrub(f"leak {SENTINEL} leak"))
        # M1.2: orchestration scrubbing covers tracked in-flight secrets —
        # resolving the token for an operation registers it for scrubbing.
        token = notion_exporter.resolve_notion_token("", self.bridge.config)
        secret_vault.track_secret(token)
        try:
            self.assertNotIn(
                SENTINEL, orchestration.scrub(f"leak {SENTINEL}", self.bridge.config)
            )
        finally:
            secret_vault.untrack_secret(token)

    def test_clear_token_returns_to_missing(self):
        self.bridge.set_notion_token(SENTINEL)
        result = self.bridge.clear_notion_token()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["notion_token_status"], "missing")
        self.assertEqual(result["data"]["notion_token_hint"], "")
        self.assertEqual(
            secret_vault.get_secret("integration:notion"), (None, "missing")
        )
        self.assertNotIn(SENTINEL, json.dumps(result))

    def test_missing_by_default_and_locked_other_pc_hides_hint(self):
        boot = self.bridge.get_bootstrap()
        cfg = boot["data"]["config"]
        self.assertEqual(cfg["notion_token_status"], "missing")
        self.assertEqual(cfg["notion_token_hint"], "")

        self.bridge.set_notion_token(SENTINEL)

        def failing_unprotect(_blob):
            raise secret_vault.VaultError("locked to another PC")

        with patch.object(secret_vault, "_custom_unprotect", failing_unprotect):
            boot = self.bridge.get_bootstrap()
            cfg = boot["data"]["config"]
            self.assertEqual(cfg["notion_token_status"], "locked_other_pc")
            self.assertEqual(cfg["notion_token_hint"], "")
            self.assertNotIn(SENTINEL, json.dumps(boot))

    def test_save_settings_strips_stray_notion_token(self):
        with patch.object(
            config_manager, "save_config",
            side_effect=lambda c: config_manager.normalize_config(c)[0],
        ):
            result = self.bridge.save_settings(
                {"notion_token": SENTINEL, "notion_api_key": SENTINEL_SECRET}
            )
        self.assertTrue(result["ok"], result)
        self.assertNotIn(SENTINEL, json.dumps(result))
        self.assertNotIn(SENTINEL_SECRET, json.dumps(result))
        self.assertNotIn("notion_token", result["data"]["config"])
        # A stray settings field must not silently become the vault token.
        self.assertEqual(
            secret_vault.get_secret("integration:notion"), (None, "missing")
        )


class NotionConnectionTests(unittest.TestCase):
    def _mock(self, seen):
        def fake_get(url, **kwargs):
            seen.append(("GET", url, kwargs))
            if url.endswith("/users/me"):
                return FakeResponse({"id": "user-1", "type": "bot"}, 200)
            return FakeResponse({"id": PARENT_ID, "object": "page"}, 200)

        def fake_post(url, **kwargs):
            seen.append(("POST", url, kwargs))
            return FakeResponse({"id": PAGE_ID, "url": PAGE_URL}, 200)

        def fake_patch(url, **kwargs):
            seen.append(("PATCH", url, kwargs))
            return FakeResponse({"results": []}, 200)

        return fake_get, fake_post, fake_patch

    def test_connection_success_checks_token_and_parent(self):
        seen = []
        fake_get, _, _ = self._mock(seen)
        with patch.object(notion_exporter.requests, "get", side_effect=fake_get):
            result = notion_exporter.test_notion_connection(PARENT_ID, "page", SENTINEL)
        self.assertTrue(result.ok, result.message)
        urls = [url for _m, url, _k in seen]
        self.assertTrue(any(u.endswith("/users/me") for u in urls), urls)
        self.assertTrue(any(u.endswith(f"/pages/{PARENT_ID}") for u in urls), urls)
        headers = seen[0][2].get("headers", {})
        self.assertEqual(headers.get("Authorization"), f"Bearer {SENTINEL}")
        self.assertEqual(headers.get("Notion-Version"), "2022-06-28")
        self.assertNotIn(SENTINEL, result.message)

    def test_connection_failure_scrubs_sentinel(self):
        def fake_get(url, **kwargs):
            return FakeResponse(
                {"message": f"bad token {SENTINEL}"}, 401,
                text=f"bad token {SENTINEL}",
            )

        with patch.object(notion_exporter.requests, "get", side_effect=fake_get):
            result = notion_exporter.test_notion_connection(PARENT_ID, "page", SENTINEL)
        self.assertFalse(result.ok)
        self.assertNotIn(SENTINEL, result.message)
        self.assertIn("[REDACTED]", result.message)

    def test_connection_missing_inputs(self):
        self.assertFalse(notion_exporter.test_notion_connection("", "page", SENTINEL).ok)
        result = notion_exporter.test_notion_connection(PARENT_ID, "page", "")
        self.assertFalse(result.ok)
        self.assertIn("token", result.message.lower())

    def test_export_batches_over_100_blocks(self):
        seen = []
        fake_get, fake_post, fake_patch = self._mock(seen)
        md = "\n\n".join(f"Paragraph {i}." for i in range(150)) + "\n"
        blocks = notion_exporter.markdown_to_notion_blocks(md)
        self.assertEqual(len(blocks), 150)
        with patch.object(notion_exporter.requests, "post", side_effect=fake_post), \
                patch.object(notion_exporter.requests, "patch", side_effect=fake_patch), \
                patch.object(notion_exporter.requests, "get", side_effect=fake_get):
            result = notion_exporter.create_notion_page(
                "Big Doc", blocks, PARENT_ID, "page", SENTINEL
            )
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.page_id, PAGE_ID)
        self.assertEqual(result.page_url, PAGE_URL)
        posts = [kw for m, _u, kw in seen if m == "POST"]
        patches = [kw for m, _u, kw in seen if m == "PATCH"]
        self.assertEqual(len(posts), 1)
        self.assertEqual(len(posts[0]["json"]["children"]), 100)
        self.assertEqual(posts[0]["json"]["parent"]["page_id"], PARENT_ID)
        title_prop = posts[0]["json"]["properties"]["title"]
        self.assertEqual(title_prop[0]["text"]["content"], "Big Doc")
        self.assertEqual(len(patches), 1)
        self.assertEqual(len(patches[0]["json"]["children"]), 50)
        self.assertNotIn(SENTINEL, json.dumps(result.to_dict()))

    def test_export_summary_file_to_page(self):
        seen = []
        fake_get, fake_post, fake_patch = self._mock(seen)
        with tempfile.TemporaryDirectory() as tmp:
            md_path = Path(tmp) / "2026-12-02 - Sample [Exhaustive].md"
            md_path.write_text(
                "# Summary: Sample\n\n"
                "- **Title:** Sample Title\n"
                "- **Channel:** Chan\n"
                "- **Date:** 2026-12-02\n"
                "- **Source URL:** https://youtu.be/abc123XYZ_-\n"
                "- **Preset:** Exhaustive Analyst [Exhaustive]\n\n"
                "Hello **world**.\n",
                encoding="utf-8",
            )
            with patch.object(notion_exporter.requests, "post", side_effect=fake_post), \
                    patch.object(notion_exporter.requests, "patch", side_effect=fake_patch):
                result = notion_exporter.export_summary_to_notion(
                    md_path, PARENT_ID, "page", SENTINEL
                )
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.page_url, PAGE_URL)
        payload = seen[0][2]["json"]
        title_text = payload["properties"]["title"][0]["text"]["content"]
        self.assertEqual(title_text, "Sample Title")


class BridgeNotionExportTests(FakeVaultCase):
    def test_bridge_test_and_export_to_notion(self):
        self.bridge.set_notion_token(SENTINEL)
        seen = []

        def fake_get(url, **kwargs):
            seen.append(("GET", url, kwargs))
            if url.endswith("/users/me"):
                return FakeResponse({"id": "user-1"}, 200)
            return FakeResponse({"id": PARENT_ID, "object": "page"}, 200)

        def fake_post(url, **kwargs):
            seen.append(("POST", url, kwargs))
            return FakeResponse({"id": PAGE_ID, "url": PAGE_URL}, 200)

        with patch.object(notion_exporter.requests, "get", side_effect=fake_get), \
                patch.object(notion_exporter.requests, "post", side_effect=fake_post):
            # Bridge resolves tokens through ui_bridge's module reference; the
            # exporter module is shared, so patching its requests covers both.
            conn = self.bridge.test_notion_connection(
                {"notion_parent_id": PARENT_ID, "notion_parent_type": "page"}
            )
            self.assertTrue(conn["ok"], conn)
            self.assertTrue(conn["data"]["ok"], conn)
            self.assertNotIn(SENTINEL, json.dumps(conn))

            exported = self.bridge.export_summary_to_notion(str(self.summary))
        self.assertTrue(exported["ok"], exported)
        self.assertEqual(exported["data"]["page_url"], PAGE_URL)
        self.assertNotIn(SENTINEL, json.dumps(exported))
        for _kind, payload in self.events:
            self.assertNotIn(SENTINEL, json.dumps(payload))

    def test_bridge_export_to_notion_without_token_fails_cleanly(self):
        result = self.bridge.export_summary_to_notion(str(self.summary))
        self.assertFalse(result["ok"], result)
        self.assertIn("token", result["error"].lower())
        self.assertNotIn(SENTINEL, json.dumps(result))

    def test_bridge_export_to_obsidian(self):
        vault = self.root / "Vault"
        vault.mkdir()
        with patch.object(
            config_manager, "save_config",
            side_effect=lambda c: config_manager.normalize_config(c)[0],
        ):
            saved = self.bridge.save_settings(
                {"obsidian_vault_dir": str(vault), "obsidian_subfolder": "YTTranscript"}
            )
        self.assertTrue(saved["ok"], saved)
        result = self.bridge.export_summary_to_obsidian(str(self.summary))
        self.assertTrue(result["ok"], result)
        self.assertTrue(Path(result["data"]["path"]).is_file())

    def test_bridge_export_to_obsidian_missing_vault_fails_cleanly(self):
        result = self.bridge.export_summary_to_obsidian(str(self.summary))
        self.assertFalse(result["ok"], result)
        self.assertIn("vault", result["error"].lower())

    def test_pick_obsidian_vault_dir_uses_folder_dialog(self):
        vault = self.root / "PickedVault"
        bridge = ui_bridge.UiBridge(
            config={"output_dir": str(self.output)},
            dialog_handler=lambda kind: [str(vault)] if kind == "obsidian_vault" else None,
        )
        result = bridge.pick_obsidian_vault_dir()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["path"], str(vault.resolve()))


class AutoExportTests(FakeVaultCase):
    def test_auto_export_failure_warns_but_summary_still_succeeds(self):
        from types import SimpleNamespace

        logs: list[str] = []
        summary_result = SimpleNamespace(
            status="success", summary_path=self.summary, message="ok"
        )
        config = {
            **config_manager.normalize_config({})[0],
            "ai_export_pdf": False,
            "ai_export_html": False,
            "obsidian_auto_export": True,
            "notion_auto_export": True,
            "obsidian_vault_dir": str(self.root / "Vault"),
        }

        def failing_obsidian(_path):
            return SimpleNamespace(ok=False, message=f"[WARN] vault locked by {SENTINEL}")

        def exploding_notion(_path):
            raise RuntimeError(f"notion down {SENTINEL}")

        ok = orchestration.run_post_download_ai(
            self.summary,
            config,
            summarize_fn=lambda *a, **k: summary_result,
            log_cb=logs.append,
            obsidian_fn=failing_obsidian,
            notion_fn=exploding_notion,
        )
        self.assertTrue(ok)
        joined = "\n".join(logs)
        self.assertNotIn(SENTINEL, joined)
        self.assertIn("[WARN] Obsidian export failed", joined)
        self.assertIn("[WARN] Notion export failed", joined)


if __name__ == "__main__":
    unittest.main()
