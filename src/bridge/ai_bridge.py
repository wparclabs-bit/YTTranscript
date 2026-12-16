"""AI profiles/keys, presets & packs, connection probes (M2.1)."""

from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import ai_providers
import audio_engine
import audio_recorder
import config_manager
import diagram_dispatcher
import exporters
import flowchart_render
import flowchart_spec
import html_exporter
import library_index
import meeting_intake
import meta_summarizer
import notion_exporter
import obsidian_exporter
import pdf_exporter
import prompt_manager
import secret_vault
import stt_engine
import summarizer
import updater
import watchlist_manager
import whisper_local
import ytdlp_engine as engine
from caption_parser import build_paragraphs, parse_caption_file
from config_manager import (
    ARCHIVE_PATH,
    PROVIDER_KINDS,
    app_root,
    atomic_write_text,
    ensure_layout,
    load_config,
    normalize_config,
    read_archive,
    resolve_output_dir,
    save_config,
)
from error_log import record_error
from exporters import (
    SUMMARY_SUBDIR,
    _fitted_path,
    discover_transcripts,
    save_flowchart_svgs,
    summary_metadata,
    write_all,
)
from meeting_recorder_pipeline import run_recording_pipeline
from orchestration import (
    JobController,
    NoCaptionFallbackError,
    auto_export_after_summary,
    created_item_ids_for_paths,
    effective_custom_prompt,
    post_download_window,
    run_post_download_ai,
    run_media_pipeline,
    scrub,
    transcribe_video_fallback,
)
from secret_safety import sanitize

from bridge.core import STAGE_LABELS, MEDIA_STAGE_PREFIXES, _token_usage_payload

class AiBridge:
    """AiBridge mixin — composed onto UiBridge (src/ui_bridge.py)."""

    def _find_profile(self, profile_id: Any) -> dict[str, Any] | None:
        wanted = str(profile_id or "").strip()
        for profile in self.config.get("ai_profiles") or []:
            if isinstance(profile, dict) and profile.get("id") == wanted:
                return profile
        return None

    def upsert_ai_profile(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            payload = self._payload_from(args, kwargs)
            transient = str(
                payload.pop("transient_api_key", "") or payload.pop("api_key", "") or ""
            )
            kind = str(payload.get("kind") or "openai_compatible").strip()
            if kind not in PROVIDER_KINDS:
                kind = "openai_compatible"
            template = next(
                (t for t in config_manager.PROVIDER_TEMPLATES if t["kind"] == kind),
                config_manager.PROVIDER_TEMPLATES[0],
            )
            profiles = [dict(p) for p in (self.config.get("ai_profiles") or []) if isinstance(p, dict)]
            profile_id = str(payload.get("id") or payload.get("profile_id") or "").strip()
            existing = next((p for p in profiles if p.get("id") == profile_id), None) if profile_id else None
            if existing is not None:
                for key in ("label", "kind", "base_url", "default_model", "requires_key"):
                    if key in payload:
                        existing[key] = payload[key]
                existing["kind"] = kind if "kind" in payload else existing.get("kind", kind)
                profile = existing
            else:
                if not profile_id:
                    profile_id = config_manager.unique_profile_id(
                        payload.get("label") or template["label"], profiles
                    )
                profile = {
                    "id": profile_id,
                    "label": str(payload.get("label") or template["label"]).strip() or template["label"],
                    "kind": kind,
                    "base_url": str(payload.get("base_url") or template["base_url"]).strip() or template["base_url"],
                    "default_model": str(payload.get("default_model") or template["default_model"]).strip()
                                     or template["default_model"],
                    "requires_key": payload.get("requires_key", template["requires_key"]),
                }
                profiles.append(profile)
            previous_profiles = [
                dict(p) for p in (self.config.get("ai_profiles") or []) if isinstance(p, dict)
            ]
            previous_active = self.config.get("ai_active_profile_id")
            self.config["ai_profiles"] = profiles
            if self._find_profile(self.config.get("ai_active_profile_id")) is None:
                self.config["ai_active_profile_id"] = profile_id
            try:
                # M1.2: vault key first, config second; any failure rolls
                # the in-memory profile state back so no half-saved
                # profile is ever visible or persisted.
                if transient.strip():
                    self._transient_secrets.add(transient)
                    secret_vault.set_secret(profile_id, transient)
                saved = self._persist_config()
            except Exception:
                self.config["ai_profiles"] = previous_profiles
                self.config["ai_active_profile_id"] = previous_active
                raise
            if transient.strip():
                self._refresh_secret_cache()
            safe_profiles = [self._safe_profile(p) for p in saved.get("ai_profiles") or []]
            safe_profile = next((p for p in safe_profiles if p.get("id") == profile_id), {})
            return self._ok({
                "profile": safe_profile,
                "profiles": safe_profiles,
                "config": self._safe_config(saved),
            })
        except Exception as exc:
            return self._settings_err(exc)

    def delete_ai_profile(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            payload = self._payload_from(args, kwargs)
            profile_id = str(payload.get("profile_id") or payload.get("id") or "").strip()
            profiles = [dict(p) for p in (self.config.get("ai_profiles") or []) if isinstance(p, dict)]
            if len(profiles) <= 1:
                return self._err_code("Cannot delete the last Provider Profile", "INVALID_INPUT")
            if self._find_profile(profile_id) is None:
                return self._err_code(f"Unknown Provider Profile: {profile_id}", "NOT_FOUND")
            profiles = [p for p in profiles if p.get("id") != profile_id]
            self.config["ai_profiles"] = profiles
            self.config["ai_saved_models"] = [
                item for item in (self.config.get("ai_saved_models") or [])
                if not (isinstance(item, dict) and item.get("profile_id") == profile_id)
            ]
            self.config["ai_recent_models"] = [
                item for item in (self.config.get("ai_recent_models") or [])
                if not (isinstance(item, dict) and item.get("profile_id") == profile_id)
            ]
            if str(self.config.get("ai_active_profile_id") or "") == profile_id:
                self.config["ai_active_profile_id"] = profiles[0]["id"]
                self.config["ai_active_model"] = str(profiles[0].get("default_model") or "")
            try:
                secret_vault.clear_secret(profile_id)
            except Exception:
                pass
            self._refresh_secret_cache()
            saved = self._persist_config()
            return self._ok({
                "profile_id": profile_id,
                "profiles": [self._safe_profile(p) for p in saved.get("ai_profiles") or []],
                "config": self._safe_config(saved),
            })
        except Exception as exc:
            return self._settings_err(exc)

    def set_profile_api_key(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            profile_id = ""
            api_key = ""
            if args and isinstance(args[0], dict):
                payload = dict(args[0])
                profile_id = str(payload.get("profile_id") or payload.get("id") or "")
                api_key = str(payload.get("api_key") or payload.get("transient_api_key") or "")
            elif len(args) >= 2:
                profile_id, api_key = str(args[0] or ""), str(args[1] or "")
            elif args:
                profile_id = str(args[0] or "")
            profile_id = str(kwargs.get("profile_id") or profile_id).strip()
            api_key = str(kwargs.get("api_key") or kwargs.get("transient_api_key") or api_key)
            if self._find_profile(profile_id) is None:
                return self._err_code(f"Unknown Provider Profile: {profile_id}", "NOT_FOUND")
            if api_key.strip():
                self._transient_secrets.add(api_key)
                hint = secret_vault.set_secret(profile_id, api_key)
                self._refresh_secret_cache()
                status = "configured"
            else:
                secret_vault.clear_secret(profile_id)
                self._refresh_secret_cache()
                hint, status = "", "missing"
            safe = self._safe_config()
            safe_profile = next(
                (p for p in safe.get("ai_profiles") or [] if p.get("id") == profile_id), {}
            )
            return self._ok({
                "ok": True,
                "profile_id": profile_id,
                "api_key_status": safe_profile.get("api_key_status", status),
                "api_key_hint": safe_profile.get("api_key_hint", hint),
                "profile": safe_profile,
                "profiles": safe.get("ai_profiles") or [],
                "config": safe,
            })
        except Exception as exc:
            return self._settings_err(exc)

    def clear_profile_api_key(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        payload = self._payload_from(args, kwargs)
        profile_id = str(payload.get("profile_id") or payload.get("id") or "")
        return self.set_profile_api_key(profile_id, "")

    def reset_corrupt_vault(self) -> dict[str, Any]:
        """Explicit recovery from an unrecoverable corrupt vault (M1.2).

        The corrupt file stays quarantined as ``secrets.dat.corrupt.*``
        (never overwritten/deleted); the live vault reinitializes empty
        so the user can re-enter keys in Settings — no Explorer needed.
        """
        try:
            changed = secret_vault.reset_corrupt_vault()
            self._refresh_secret_cache()
            return self._ok({
                "reset": changed,
                "vault_status": secret_vault.vault_health(),
                "vault_warning": secret_vault.last_load_warning(),
                "config": self._safe_config(),
            })
        except Exception as exc:
            return self._settings_err(exc)

    def set_active_ai_selection(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            profile_id = ""
            model = ""
            if args and isinstance(args[0], dict):
                payload = dict(args[0])
                profile_id = str(payload.get("profile_id") or payload.get("id") or "")
                model = str(payload.get("model") or "")
            elif args:
                profile_id = str(args[0] or "")
                model = str(args[1] or "") if len(args) > 1 else ""
            profile_id = str(kwargs.get("profile_id") or profile_id).strip()
            model = str(kwargs.get("model") or model).strip()
            profile = self._find_profile(profile_id)
            if profile is None:
                return self._err_code(f"Unknown Provider Profile: {profile_id}", "NOT_FOUND")
            self.config["ai_active_profile_id"] = profile_id
            self.config["ai_active_model"] = model or str(profile.get("default_model") or "")
            saved = self._persist_config()
            safe = self._safe_config(saved)
            return self._ok({
                "config": safe,
                "profile": next(
                    (p for p in safe.get("ai_profiles") or [] if p.get("id") == profile_id), {}
                ),
                "profiles": safe.get("ai_profiles") or [],
            })
        except Exception as exc:
            return self._settings_err(exc)

    def toggle_saved_model(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            payload = self._payload_from(args, kwargs)
            profile_id = str(payload.get("profile_id") or "")
            model = str(payload.get("model") or "")
            if len(args) >= 2 and isinstance(args[0], str):
                profile_id, model = str(args[0]), str(args[1])
            label = payload.get("label")
            if len(args) >= 3 and isinstance(args[2], str):
                label = args[2]
            saved_now = config_manager.toggle_saved_model(self.config, profile_id, model, label)
            saved = self._persist_config()
            safe = self._safe_config(saved)
            return self._ok({
                "saved": bool(saved_now),
                "saved_models": safe.get("ai_saved_models") or [],
                "config": safe,
            })
        except Exception as exc:
            return self._settings_err(exc)

    def update_saved_model_preset(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Update M2.3 rich overrides on one pinned saved model.

        Accepts ``(saved_id, updates)``, ``(profile_id, model, updates)`` or
        a payload dict ``{saved_id/id, updates}``. Only the allowlisted
        override fields are written (see config_manager); unknown ids are
        ``NOT_FOUND``. Existing ``toggle_saved_model`` callers are unchanged.
        """
        try:
            payload = self._payload_from(args, kwargs)
            saved_id = str(
                kwargs.get("saved_id") or payload.get("saved_id") or payload.get("id") or ""
            ).strip()
            updates: Any = kwargs.get("updates") or payload.get("updates")
            if len(args) >= 3 and isinstance(args[0], str) and isinstance(args[1], str) \
                    and isinstance(args[2], dict):
                saved_id = f"{args[0]}::{args[1]}"
                updates = args[2]
            elif len(args) >= 2 and isinstance(args[0], str) and isinstance(args[1], dict):
                saved_id = str(args[0])
                updates = args[1]
            elif not isinstance(updates, dict) and payload:
                # Flattened payload form: fields beside id/saved_id are updates.
                updates = {
                    key: value for key, value in payload.items()
                    if key not in ("id", "saved_id", "updates")
                }
            if not saved_id:
                return self._err_code("Saved model preset id is required", "INVALID_INPUT")
            if not isinstance(updates, dict):
                return self._err_code("Saved model preset updates must be an object", "INVALID_INPUT")
            entry = config_manager.update_saved_model_preset(self.config, saved_id, updates)
            if entry is None:
                return self._err_code(f"Unknown saved model preset: {saved_id}", "NOT_FOUND")
            saved = self._persist_config()
            safe = self._safe_config(saved)
            safe_entry = next(
                (item for item in safe.get("ai_saved_models") or []
                 if item.get("id") == entry.get("id")),
                entry,
            )
            return self._ok({
                "saved_model": safe_entry,
                "saved_models": safe.get("ai_saved_models") or [],
                "config": safe,
            })
        except Exception as exc:
            return self._settings_err(exc)

    def remove_recent_model(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            payload = self._payload_from(args, kwargs)
            profile_id = str(payload.get("profile_id") or "")
            model = str(payload.get("model") or "")
            if len(args) >= 2 and isinstance(args[0], str):
                profile_id, model = str(args[0]), str(args[1])
            config_manager.remove_recent_model(self.config, profile_id, model)
            saved = self._persist_config()
            safe = self._safe_config(saved)
            return self._ok({
                "recent_models": safe.get("ai_recent_models") or [],
                "config": safe,
            })
        except Exception as exc:
            return self._settings_err(exc)

    def list_presets(self) -> dict[str, Any]:
        try:
            return self._ok({"presets": prompt_manager.load_presets()})
        except Exception as exc:
            return self._err(exc)

    def save_preset(
        self,
        preset_id: str,
        system_prompt: str,
        name: str | None = None,
        file_tag: str | None = None,
    ) -> dict[str, Any]:
        try:
            presets = prompt_manager.update_preset(
                preset_id, name=name, file_tag=file_tag, system_prompt=system_prompt
            )
            preset = next((item for item in presets if item["id"] == preset_id), None)
            return self._ok({"preset": preset, "presets": presets})
        except Exception as exc:
            return self._settings_err(exc)

    def reset_preset(self, preset_id: str) -> dict[str, Any]:
        try:
            presets = prompt_manager.reset_preset(preset_id)
            preset = next((item for item in presets if item["id"] == preset_id), None)
            return self._ok({"preset": preset, "presets": presets})
        except Exception as exc:
            return self._settings_err(exc)

    def reset_all_presets(self) -> dict[str, Any]:
        try:
            presets = prompt_manager.reset_all_presets()
            return self._ok({"presets": presets})
        except Exception as exc:
            return self._settings_err(exc)

    def delete_preset(self, preset_id: str) -> dict[str, Any]:
        """Delete one custom preset (built-ins are read-only)."""
        try:
            presets = prompt_manager.delete_custom_preset(preset_id)
            target_id = str(preset_id or "").strip()
            active = str(self.config.get("ai_selected_preset") or "").strip().lower()
            if active == target_id.lower():
                self.config["ai_selected_preset"] = "exhaustive"
                self._persist_config()
            return self._ok(
                {
                    "presets": presets,
                    "ai_selected_preset": self.config.get("ai_selected_preset"),
                }
            )
        except prompt_manager.PresetError as exc:
            return self._err_code(str(exc), exc.code)
        except Exception as exc:
            return self._settings_err(exc)

    def export_presets_pack(self) -> dict[str, Any]:
        """Save all presets as a JSON Preset Pack through a native Save dialog."""
        try:
            selected = self._dialog(
                "json", save=True, save_filename="yttranscript-presets.json"
            )
            path = self._first(selected)
            if not path:
                return self._ok({"cancelled": True})
            dest = Path(str(path))
            if dest.suffix.lower() != ".json":
                dest = dest.with_suffix(".json")
            resolved = dest.resolve()
            data_root = config_manager.DATA_DIR.resolve()
            if resolved == data_root or data_root in resolved.parents:
                return self._err_code(
                    f"Refusing to overwrite app data with a preset pack: {resolved}",
                    "PRESET_PACK_PATH_BLOCKED",
                )
            result = prompt_manager.export_preset_pack(resolved)
            return self._ok(
                {
                    "cancelled": False,
                    "path": result["path"],
                    "count": result["count"],
                    "schema_version": result["schema_version"],
                }
            )
        except prompt_manager.PresetError as exc:
            return self._err_code(str(exc), exc.code)
        except Exception as exc:
            return self._settings_err(exc)

    def import_presets_pack(self) -> dict[str, Any]:
        """Merge a JSON Preset Pack picked through a native Open dialog."""
        try:
            selected = self._dialog("json")
            path = self._first(selected)
            if not path:
                return self._ok({"cancelled": True})
            result = prompt_manager.import_preset_pack(path)
            return self._ok(
                {
                    "cancelled": False,
                    "imported": result["imported"],
                    "updated": result["updated"],
                    "skipped": result["skipped"],
                    "total": result["total"],
                    "presets": result["presets"],
                }
            )
        except prompt_manager.PresetError as exc:
            return self._err_code(str(exc), exc.code)
        except Exception as exc:
            return self._settings_err(exc)

    def _resolve_bridge_provider(self, args: tuple[Any, ...], kwargs: dict[str, Any]):
        """Resolve test/fetch arguments into a ResolvedProviderConfig.

        Accepts a payload dict ``{profile_id, kind?, base_url?, model?,
        transient_api_key?}`` (saved key resolved in Python), keyword
        arguments, or the legacy positional ``(base_url, api_key, model)``
        form. Returns ``(resolved, transient_key_or_none)``.
        """
        payload: dict[str, Any] = {}
        transient: Any = kwargs.get("transient_api_key")
        if args and isinstance(args[0], dict):
            payload = dict(args[0])
            transient = payload.get("transient_api_key", transient)
        elif kwargs.get("payload") and isinstance(kwargs["payload"], dict):
            payload = dict(kwargs["payload"])
            transient = payload.get("transient_api_key", transient)
        profile_id = kwargs.get("profile_id") or payload.get("profile_id") or payload.get("id")
        if payload or profile_id or transient is not None or kwargs.get("kind") \
                or kwargs.get("base_url") or kwargs.get("model"):
            merged = dict(payload)
            for key in ("kind", "base_url", "model", "profile_id"):
                if kwargs.get(key):
                    merged[key] = kwargs[key]
            resolved = ai_providers.resolve_provider_config(
                self.config,
                profile_id=profile_id,
                kind=merged.get("kind") or kwargs.get("kind"),
                base_url=merged.get("base_url") or kwargs.get("base_url"),
                model=merged.get("model") or kwargs.get("model"),
                transient_api_key=transient,
                payload=merged,
            )
            return resolved, (str(transient) if transient is not None else None)
        # Legacy positional form: (base_url, api_key, model?)
        base_url = str(args[0] or "") if args else ""
        api_key = str(args[1] or "") if len(args) > 1 else ""
        model = str(args[2] or "") if len(args) > 2 else ""
        resolved = ai_providers.ResolvedProviderConfig(
            profile_id="legacy",
            kind="openai_compatible",
            base_url=base_url,
            model=model,
            api_key=api_key,
            requires_key=False,
            label="Provider",
        )
        return resolved, (api_key or None)

    def test_ai_connection(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        if self.job_controller.is_active():
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        resolved_key = ""
        try:
            resolved, transient = self._resolve_bridge_provider(args, kwargs)
            resolved_key = str(getattr(resolved, "api_key", "") or "")
            if transient:
                self._transient_secrets.add(transient)
            result = summarizer.test_connection(resolved)
            if result.ok and self._find_profile(resolved.profile_id) is not None:
                self._record_recent_model(resolved.profile_id, resolved.model)
            return self._ok({
                "ok": bool(result.ok),
                "message": self._scrub(result.message, transient),
                "status_code": result.status_code,
                "profile_id": resolved.profile_id,
                "model": resolved.model,
            })
        except Exception as exc:
            return self._classified_err(exc)
        finally:
            secret_vault.untrack_secret(resolved_key)

    def fetch_ai_models(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        if self.job_controller.is_active():
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        resolved_key = ""
        try:
            resolved, transient = self._resolve_bridge_provider(args, kwargs)
            resolved_key = str(getattr(resolved, "api_key", "") or "")
            if transient:
                self._transient_secrets.add(transient)
            result = summarizer.fetch_models(resolved)
            return self._ok({
                "ok": bool(result.ok),
                "models": list(result.models),
                "message": self._scrub(result.message, transient),
                "status_code": result.status_code,
                "profile_id": resolved.profile_id,
                "discovery_unsupported": bool(
                    getattr(result, "discovery_unsupported", False)
                ),
            })
        except Exception as exc:
            return self._classified_err(exc)
        finally:
            secret_vault.untrack_secret(resolved_key)

    def set_notion_token(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            token = ""
            if args and isinstance(args[0], dict):
                payload = dict(args[0])
                token = str(
                    payload.get("token") or payload.get("notion_token")
                    or payload.get("transient_notion_token") or payload.get("api_key") or ""
                )
            elif args:
                token = str(args[0] or "")
            token = str(
                kwargs.get("token") or kwargs.get("notion_token")
                or kwargs.get("transient_notion_token") or token or ""
            )
            if token.strip():
                self._transient_secrets.add(token)
                secret_vault.set_secret(notion_exporter.NOTION_VAULT_KEY, token)
            else:
                secret_vault.clear_secret(notion_exporter.NOTION_VAULT_KEY)
            self._refresh_secret_cache()
            status, hint = self._notion_token_fields()
            return self._ok({
                "ok": True,
                "notion_token_status": status,
                "notion_token_hint": hint,
                "config": self._safe_config(),
            })
        except Exception as exc:
            return self._settings_err(exc)

    def clear_notion_token(self) -> dict[str, Any]:
        try:
            secret_vault.clear_secret(notion_exporter.NOTION_VAULT_KEY)
            self._refresh_secret_cache()
            status, hint = self._notion_token_fields()
            return self._ok({
                "ok": True,
                "notion_token_status": status,
                "notion_token_hint": hint,
                "config": self._safe_config(),
            })
        except Exception as exc:
            return self._settings_err(exc)

    def test_notion_connection(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        if self.job_controller.is_active():
            return self._err_code(f"Another job is active ({self.job_controller.active_job})", "BUSY")
        try:
            payload = self._payload_from(args, kwargs)
            parent_id = str(
                payload.get("notion_parent_id") or payload.get("parent_id")
                or kwargs.get("notion_parent_id") or kwargs.get("parent_id")
                or self.config.get("notion_parent_id") or ""
            )
            parent_type = str(
                payload.get("notion_parent_type") or payload.get("parent_type")
                or kwargs.get("notion_parent_type") or kwargs.get("parent_type")
                or self.config.get("notion_parent_type") or "page"
            )
            transient = str(
                payload.get("transient_notion_token") or payload.get("notion_token")
                or payload.get("token") or kwargs.get("transient_notion_token")
                or kwargs.get("notion_token") or kwargs.get("token") or ""
            )
            if transient.strip():
                self._transient_secrets.add(transient)
            result = notion_exporter.test_notion_connection(
                parent_id, parent_type, transient, config=self.config
            )
            return self._ok({
                "ok": bool(result.ok),
                "message": self._scrub(result.message, transient or None),
                "status_code": result.status_code,
                "parent_id": result.parent_id,
                "parent_type": result.parent_type,
            })
        except Exception as exc:
            return self._settings_err(exc)
