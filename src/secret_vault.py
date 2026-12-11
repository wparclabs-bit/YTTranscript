"""Windows DPAPI credential vault (``data/secrets.dat``).

API keys are encrypted at rest with Windows DPAPI
(``crypt32.CryptProtectData`` / ``CryptUnprotectData`` via stdlib ``ctypes``,
``CRYPTPROTECT_UI_FORBIDDEN``) — zero new dependencies. The on-disk file is a
JSON wrapper written atomically; each entry keeps a non-secret ``hint``
outside the ciphertext so the app can report ``missing`` vs
``locked_other_pc`` without decrypting (see ADR 0009).

Plaintext keys are only ever returned to backend callers
(:func:`get_secret` / :func:`list_active_secrets` for log scrubbing).
Nothing in this module is exposed directly to the frontend bridge.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

VAULT_VERSION = 1
STATUS_CONFIGURED = "configured"
STATUS_MISSING = "missing"
STATUS_LOCKED = "locked_other_pc"

CRYPTPROTECT_UI_FORBIDDEN = 0x1

_lock = threading.RLock()

# Test injection point: when set, these replace the DPAPI protect/unprotect.
_custom_protect: Callable[[bytes], bytes] | None = None
_custom_unprotect: Callable[[bytes], bytes] | None = None


class VaultError(RuntimeError):
    """DPAPI (or the injected test cipher) failed to protect/unprotect."""


def set_cipher_backend(
    protect: Callable[[bytes], bytes] | None,
    unprotect: Callable[[bytes], bytes] | None,
) -> None:
    """Inject a cipher backend (unit tests); ``None`` restores DPAPI."""
    global _custom_protect, _custom_unprotect
    _custom_protect = protect
    _custom_unprotect = unprotect


def reset_cipher_backend() -> None:
    set_cipher_backend(None, None)


# ---------------------------------------------------------------------------
# Vault location (patch-friendly: tests may patch VAULT_PATH, CONFIG_PATH or
# DATA_DIR on config_manager; the default follows CONFIG_PATH's folder).
# ---------------------------------------------------------------------------

def _default_vault_path() -> Path:
    try:  # lazy: avoids a config_manager <-> secret_vault import cycle
        import config_manager

        return Path(config_manager.CONFIG_PATH).parent / "secrets.dat"
    except Exception:
        return Path(__file__).resolve().parents[1] / "data" / "secrets.dat"


VAULT_PATH: Path = _default_vault_path()
_DEFAULT_VAULT_PATH: Path = VAULT_PATH
_vault_path_override: Path | None = None


def vault_path() -> Path:
    if _vault_path_override is not None:
        return Path(_vault_path_override)
    if Path(VAULT_PATH) != _DEFAULT_VAULT_PATH:
        return Path(VAULT_PATH)
    return _default_vault_path()


def set_vault_path(path: str | Path | None) -> None:
    """Point the vault at ``path`` (tests); ``None`` restores the default."""
    global _vault_path_override
    _vault_path_override = Path(path) if path else None


# ---------------------------------------------------------------------------
# DPAPI plumbing
# ---------------------------------------------------------------------------

class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _free_blob(kernel32: Any, blob_out: _DataBlob) -> None:
    """LocalFree the DPAPI output buffer when one was allocated (NULL-safe)."""
    if ctypes.cast(blob_out.pbData, ctypes.c_void_p).value:
        kernel32.LocalFree(blob_out.pbData)


def _dpapi_protect(data: bytes) -> bytes:
    if not data:
        raise VaultError("refusing to encrypt an empty secret")
    if os.name != "nt":  # pragma: no cover - production target is Windows
        raise VaultError("DPAPI is only available on Windows")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buffer = ctypes.create_string_buffer(bytes(data), len(data))
    blob_in = _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    blob_out = _DataBlob()
    try:
        ok = crypt32.CryptProtectData(
            ctypes.byref(blob_in), None, None, None, None,
            CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out),
        )
        if not ok:
            raise VaultError("CryptProtectData failed")
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        _free_blob(kernel32, blob_out)


def _dpapi_unprotect(blob: bytes) -> bytes:
    if not blob:
        raise VaultError("empty ciphertext")
    if os.name != "nt":  # pragma: no cover - production target is Windows
        raise VaultError("DPAPI is only available on Windows")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buffer = ctypes.create_string_buffer(bytes(blob), len(blob))
    blob_in = _DataBlob(len(blob), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    blob_out = _DataBlob()
    try:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None,
            CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(blob_out),
        )
        if not ok:
            raise VaultError("CryptUnprotectData failed (locked to another PC/user)")
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        _free_blob(kernel32, blob_out)


def _protect_data(data: bytes) -> bytes:
    if not data:
        raise VaultError("refusing to encrypt an empty secret")
    if _custom_protect is not None:
        return _custom_protect(data)
    return _dpapi_protect(data)


def _unprotect_data(blob: bytes) -> bytes:
    if not blob:
        raise VaultError("empty ciphertext")
    if _custom_unprotect is not None:
        return _custom_unprotect(blob)
    return _dpapi_unprotect(blob)


# ---------------------------------------------------------------------------
# Hints
# ---------------------------------------------------------------------------

def compute_key_hint(api_key: str) -> str:
    """First 4 key characters + ``••••`` (``••••`` for short keys, ``""`` if empty)."""
    key = str(api_key or "")
    if not key:
        return ""
    if len(key) < 6:
        return "••••"
    return key[:4] + "••••"


# Backwards-friendly alias.
key_hint = compute_key_hint


# ---------------------------------------------------------------------------
# File IO
# ---------------------------------------------------------------------------

def _load_vault() -> dict[str, Any]:
    path = vault_path()
    if not path.is_file():
        return {"version": VAULT_VERSION, "entries": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {"version": VAULT_VERSION, "entries": {}}
    if not isinstance(raw, dict) or not isinstance(raw.get("entries"), dict):
        return {"version": VAULT_VERSION, "entries": {}}
    return {"version": VAULT_VERSION, "entries": raw["entries"]}


def _save_vault(vault: dict[str, Any]) -> None:
    path = vault_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(vault, indent=2, ensure_ascii=False) + "\n"
    try:
        from config_manager import atomic_write_text

        atomic_write_text(path, text)
    except Exception:  # pragma: no cover - defensive fallback
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def set_secret(profile_id: str, api_key: str) -> str:
    """Encrypt and store ``api_key`` for ``profile_id``; return its hint."""
    profile_id = str(profile_id or "").strip()
    key = str(api_key or "")
    if not profile_id:
        raise ValueError("profile_id is required")
    if not key.strip():
        clear_secret(profile_id)
        return ""
    hint = compute_key_hint(key)
    blob = _protect_data(key.encode("utf-8"))
    with _lock:
        vault = _load_vault()
        vault["entries"][profile_id] = {
            "ciphertext_b64": base64.b64encode(blob).decode("ascii"),
            "hint": hint,
            "updated_at": _now_iso(),
        }
        _save_vault(vault)
    return hint


def _entry(vault: dict[str, Any], profile_id: str) -> dict[str, Any] | None:
    entry = vault.get("entries", {}).get(str(profile_id or "").strip())
    return entry if isinstance(entry, dict) else None


def _decrypt_entry(entry: dict[str, Any]) -> str:
    blob = base64.b64decode(str(entry.get("ciphertext_b64") or ""), validate=True)
    return _unprotect_data(blob).decode("utf-8")


def get_secret(profile_id: str) -> tuple[str | None, str]:
    """Return ``(plaintext_or_none, status)`` for a profile."""
    with _lock:
        entry = _entry(_load_vault(), profile_id)
    if entry is None:
        return None, STATUS_MISSING
    try:
        return _decrypt_entry(entry), STATUS_CONFIGURED
    except Exception:
        return None, STATUS_LOCKED


def get_status_and_hint(profile_id: str) -> tuple[str, str]:
    """Return ``(status, hint)`` without returning plaintext.

    Success verifies decryptability (``configured``). A stored entry whose
    ciphertext cannot be decrypted on this PC reports ``locked_other_pc``
    and keeps its stored hint internally; the bridge blanks the hint for
    locked entries (ADR 0009 write-only contract).
    """
    with _lock:
        entry = _entry(_load_vault(), profile_id)
    if entry is None:
        return STATUS_MISSING, ""
    stored_hint = str(entry.get("hint") or "")
    try:
        plaintext = _decrypt_entry(entry)
    except Exception:
        return STATUS_LOCKED, stored_hint
    return STATUS_CONFIGURED, stored_hint or compute_key_hint(plaintext)


def has_secret(profile_id: str) -> bool:
    with _lock:
        return _entry(_load_vault(), profile_id) is not None


def clear_secret(profile_id: str) -> None:
    profile_id = str(profile_id or "").strip()
    if not profile_id:
        return
    with _lock:
        vault = _load_vault()
        if profile_id in vault["entries"]:
            del vault["entries"][profile_id]
            _save_vault(vault)


def list_active_secrets() -> list[str]:
    """Plaintexts of every decryptable entry (internal scrubbing only)."""
    secrets: list[str] = []
    with _lock:
        entries = list(_load_vault().get("entries", {}).items())
    for _profile_id, entry in entries:
        if not isinstance(entry, dict):
            continue
        try:
            secrets.append(_decrypt_entry(entry))
        except Exception:
            continue
    return secrets


def list_profile_ids() -> list[str]:
    with _lock:
        return sorted(_load_vault().get("entries", {}).keys())
