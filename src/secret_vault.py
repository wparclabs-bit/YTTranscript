"""Cross-platform credential store contract + Windows DPAPI vault.

ADR 0014 §4: a platform-agnostic ``SecretStore`` (``get``/``set``/``delete``/
``status``) fronts every credential backend. ``DpapiSecretStore`` is the
Windows backend today (Android Keystore / Apple Keychain adapters land in
Milestones 3–4 behind the same contract). The module-level functions keep
their legacy shapes and delegate to the default store instance, so every
existing caller (``stt:<provider>`` keys, ``integration:notion``, Provider
Profile keys) stays clean and testable.

Plaintext keys are only ever returned to backend callers. Nothing in this
module is exposed directly to the frontend bridge. Log scrubbing uses the
*tracked* in-flight registry (``track_secret``/``untrack_secret``) instead
of decrypting the whole vault — see :func:`list_tracked_secrets`.

Vault file safety (M1.2): every save first copies a known-good
``secrets.dat`` to ``secrets.dat.bak``. A corrupt main file is recovered
from a valid ``.bak`` when possible; otherwise it is quarantined as
``secrets.dat.corrupt.<timestamp>``, reported with status ``corrupt`` and
never silently overwritten by an unrelated write.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import threading
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

VAULT_VERSION = 1
STATUS_CONFIGURED = "configured"
STATUS_MISSING = "missing"
STATUS_LOCKED = "locked_other_pc"
STATUS_CORRUPT = "corrupt"

CRYPTPROTECT_UI_FORBIDDEN = 0x1

_lock = threading.RLock()

# Test injection point: when set, these replace the DPAPI protect/unprotect.
_custom_protect: Callable[[bytes], bytes] | None = None
_custom_unprotect: Callable[[bytes], bytes] | None = None


class VaultError(RuntimeError):
    """DPAPI (or the injected test cipher) failed to protect/unprotect."""


class VaultCorruptError(VaultError):
    """The vault file is corrupt and unrecoverable; writes are refused
    until the quarantined file is repaired or removed by the user."""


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
# SecretStore contract (ADR 0014 §4)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SecretStatus:
    """Non-secret status + masked hint for one key id (never plaintext)."""

    status: str
    hint: str = ""


@dataclass(frozen=True)
class SecretMeta:
    """Result of a successful ``set`` (status + hint only, never plaintext)."""

    key_id: str
    status: str
    hint: str = ""


class SecretStore(ABC):
    """Platform-agnostic credential store contract.

    ``get`` returns the plaintext secret for backend callers only (or
    ``None`` when missing/locked/corrupt — use ``status`` to tell those
    apart). ``status`` never decrypts-returns anything secret-bearing; it
    verifies decryptability and reports the stored last-4 hint.
    """

    @abstractmethod
    def get(self, key_id: str) -> str | None:
        """Plaintext secret for ``key_id`` (backend only), else ``None``."""

    @abstractmethod
    def set(self, key_id: str, secret: str) -> SecretMeta:
        """Store ``secret`` under ``key_id``; empty secret deletes."""

    @abstractmethod
    def delete(self, key_id: str) -> bool:
        """Remove ``key_id``; True when an entry was removed."""

    @abstractmethod
    def status(self, key_id: str) -> SecretStatus:
        """``configured|missing|locked_other_pc|corrupt`` + masked hint."""


# ---------------------------------------------------------------------------
# Tracked in-flight secrets (active-key-only scrubbing, M1.2)
# ---------------------------------------------------------------------------

_tracked_lock = threading.Lock()
_tracked: dict[str, int] = {}


def track_secret(secret: Any) -> None:
    """Register an in-flight secret for exact-value scrubbing (refcounted)."""
    text = str(secret or "").strip()
    if not text:
        return
    with _tracked_lock:
        _tracked[text] = _tracked.get(text, 0) + 1


def untrack_secret(secret: Any) -> None:
    """Release one ``track_secret`` registration (no-op when untracked)."""
    text = str(secret or "").strip()
    if not text:
        return
    with _tracked_lock:
        count = _tracked.get(text, 0)
        if count <= 1:
            _tracked.pop(text, None)
        else:
            _tracked[text] = count - 1


def clear_tracked_secrets() -> None:
    with _tracked_lock:
        _tracked.clear()


def list_tracked_secrets() -> list[str]:
    """Currently tracked in-flight secrets (longest first for scrubbing)."""
    with _tracked_lock:
        return sorted(_tracked.keys(), key=len, reverse=True)


@contextmanager
def tracked_secret(secret: Any) -> Iterator[None]:
    track_secret(secret)
    try:
        yield
    finally:
        untrack_secret(secret)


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


def _unprotect_data(blob: bytes) -> bytes:
    if not blob:
        raise VaultError("empty ciphertext")
    if _custom_unprotect is not None:
        return _custom_unprotect(blob)
    return _dpapi_unprotect(blob)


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


# ---------------------------------------------------------------------------
# Hints (last-4, M1.2): "••••" + last 4 for >= 8 chars, last 2 for >= 6,
# plain bullets below that. Legacy first-4 hints already stored on disk
# are returned verbatim on read and only replaced on the next write.
# ---------------------------------------------------------------------------

def compute_key_hint(api_key: str) -> str:
    """Last-4 masked hint (``••••9f2a``); ``••••`` for short keys, ``""`` if empty."""
    key = str(api_key or "")
    if not key:
        return ""
    if len(key) < 6:
        return "••••"
    if len(key) < 8:
        return "••••" + key[-2:]
    return "••••" + key[-4:]


# Backwards-friendly alias.
key_hint = compute_key_hint


# ---------------------------------------------------------------------------
# File IO with .bak backup, recovery and corrupt quarantine
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _backup_path(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


_load_state: dict[str, Any] = {"warning": "", "quarantined_signature": None}


def _signature(path: Path) -> tuple[str, int, int] | None:
    try:
        stat = path.stat()
        return (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return None


def _read_vault(path: Path) -> tuple[str, dict[str, Any] | None]:
    """Return ("ok", entries) | ("missing", None) | ("corrupt", None)."""
    if not path.is_file():
        return "missing", None
    try:
        raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return "corrupt", None
    if not isinstance(raw, dict) or not isinstance(raw.get("entries"), dict):
        return "corrupt", None
    return "ok", raw["entries"]


def _warn_sanitized(message: str) -> None:
    _load_state["warning"] = message
    try:  # lazy: avoid import cycles; warning text never contains secrets
        import error_log

        error_log.record_warn(message)
    except Exception:
        pass


def _atomic_copy(source: Path, destination: Path) -> None:
    tmp = destination.with_name(destination.name + ".tmp")
    tmp.write_bytes(source.read_bytes())
    os.replace(tmp, destination)


def _load_vault_detailed() -> tuple[dict[str, Any], str]:
    """Load entries plus health: "ok" | "recovered" | "corrupt"."""
    path = vault_path()
    state, entries = _read_vault(path)
    if state == "ok":
        _load_state["warning"] = ""
        return {"version": VAULT_VERSION, "entries": entries or {}}, "ok"
    if state == "missing":
        _load_state["warning"] = ""
        return {"version": VAULT_VERSION, "entries": {}}, "ok"

    # Corrupt main file: try the known-good backup first.
    backup = _backup_path(path)
    bak_state, bak_entries = _read_vault(backup)
    if bak_state == "ok":
        try:
            _atomic_copy(backup, path)
        except OSError:
            pass
        _warn_sanitized(
            "secrets.dat was corrupt and has been recovered from its backup "
            "(secrets.dat.bak). Verify your saved keys in Settings."
        )
        return {"version": VAULT_VERSION, "entries": bak_entries or {}}, "recovered"

    # Neither file is valid: quarantine the corrupt file exactly once per
    # corrupt version and report "corrupt" instead of silently emptying.
    signature = _signature(path)
    if signature is not None and signature != _load_state.get("quarantined_signature"):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        quarantine = path.with_name(f"{path.name}.corrupt.{stamp}")
        counter = 2
        while quarantine.exists():
            quarantine = path.with_name(f"{path.name}.corrupt.{stamp}-{counter}")
            counter += 1
        try:
            _atomic_copy(path, quarantine)
        except OSError:
            quarantine = path
        _load_state["quarantined_signature"] = signature
        _warn_sanitized(
            f"secrets.dat is corrupt and could not be recovered; the original "
            f"file was preserved as {quarantine.name}. Saved keys cannot be "
            f"read until you restore or remove that file, then re-enter keys "
            f"in Settings."
        )
    return {"version": VAULT_VERSION, "entries": {}}, "corrupt"


def _load_vault() -> dict[str, Any]:
    vault, _health = _load_vault_detailed()
    return vault


def vault_health() -> str:
    """Current vault health: "ok" (incl. recovered) or "corrupt"."""
    _vault, health = _load_vault_detailed()
    return "corrupt" if health == "corrupt" else "ok"


def last_load_warning() -> str:
    """Most recent sanitized vault load warning ("" when healthy)."""
    return str(_load_state.get("warning") or "")


def reset_corrupt_vault() -> bool:
    """Explicit in-app recovery from an unrecoverable corrupt vault.

    Guarantees the corrupt ``secrets.dat`` is copied to its
    ``secrets.dat.corrupt.<timestamp>`` quarantine (via the detailed
    load) and that copy is preserved verbatim, then removes the corrupt
    live files so the vault reinitializes clean. Returns True when a
    corrupt vault was reset; False when healthy (no-op, incl. the
    auto-recovered-from-``.bak`` case). Never touches quarantine files.
    """
    with _lock:
        path = vault_path()
        _vault, health = _load_vault_detailed()
        if health != "corrupt":
            return False
        # _load_vault_detailed has already quarantined a copy of the
        # corrupt main file; remove only the live corrupt files.
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        backup = _backup_path(path)
        if backup.is_file() and _read_vault(backup)[0] == "corrupt":
            try:
                backup.unlink()
            except OSError:
                pass
        _load_state["warning"] = ""
        _load_state["quarantined_signature"] = None
        return True


def _save_vault(vault: dict[str, Any]) -> None:
    """Write ``vault`` atomically, refreshing ``secrets.dat.bak`` from the
    current known-good file first. Refuses to overwrite a corrupt vault."""
    path = vault_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    state, _entries = _read_vault(path)
    if state == "corrupt":
        raise VaultCorruptError(
            "secrets vault is corrupt and cannot be overwritten safely; "
            "restore or remove the quarantined file first"
        )
    if state == "ok":
        try:
            _atomic_copy(path, _backup_path(path))
        except OSError:
            pass  # backup is best-effort; the atomic write below still protects data
    text = json.dumps(vault, indent=2, ensure_ascii=False) + "\n"
    try:
        from config_manager import atomic_write_text

        atomic_write_text(path, text)
    except Exception:  # pragma: no cover - defensive fallback
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)


def _entry(vault: dict[str, Any], profile_id: str) -> dict[str, Any] | None:
    entry = vault.get("entries", {}).get(str(profile_id or "").strip())
    return entry if isinstance(entry, dict) else None


def _decrypt_entry(entry: dict[str, Any]) -> str:
    blob = base64.b64decode(str(entry.get("ciphertext_b64") or ""), validate=True)
    return _unprotect_data(blob).decode("utf-8")


def _get_typed(key_id: str) -> tuple[str | None, str]:
    with _lock:
        vault, health = _load_vault_detailed()
        if health == "corrupt":
            return None, STATUS_CORRUPT
        entry = _entry(vault, key_id)
    if entry is None:
        return None, STATUS_MISSING
    try:
        return _decrypt_entry(entry), STATUS_CONFIGURED
    except Exception:
        return None, STATUS_LOCKED


def _status_typed(key_id: str) -> SecretStatus:
    with _lock:
        vault, health = _load_vault_detailed()
        if health == "corrupt":
            return SecretStatus(STATUS_CORRUPT, "")
        entry = _entry(vault, key_id)
    if entry is None:
        return SecretStatus(STATUS_MISSING, "")
    stored_hint = str(entry.get("hint") or "")
    try:
        plaintext = _decrypt_entry(entry)
    except Exception:
        return SecretStatus(STATUS_LOCKED, stored_hint)
    return SecretStatus(STATUS_CONFIGURED, stored_hint or compute_key_hint(plaintext))


# ---------------------------------------------------------------------------
# Windows DPAPI backend
# ---------------------------------------------------------------------------

class DpapiSecretStore(SecretStore):
    """``SecretStore`` over ``data/secrets.dat`` (Windows DPAPI)."""

    def get(self, key_id: str) -> str | None:
        plaintext, _status = _get_typed(str(key_id or "").strip())
        return plaintext

    def set(self, key_id: str, secret: str) -> SecretMeta:
        key_id = str(key_id or "").strip()
        text = str(secret or "")
        if not key_id:
            raise ValueError("profile_id is required")
        if not text.strip():
            self.delete(key_id)
            return SecretMeta(key_id, STATUS_MISSING, "")
        hint = compute_key_hint(text)
        blob = _protect_data(text.encode("utf-8"))
        with _lock:
            vault, health = _load_vault_detailed()
            if health == "corrupt":
                raise VaultCorruptError(
                    "secrets vault is corrupt and cannot be overwritten safely; "
                    "restore or remove the quarantined file first"
                )
            vault["entries"][key_id] = {
                "ciphertext_b64": base64.b64encode(blob).decode("ascii"),
                "hint": hint,
                "updated_at": _now_iso(),
            }
            _save_vault(vault)
        return SecretMeta(key_id, STATUS_CONFIGURED, hint)

    def delete(self, key_id: str) -> bool:
        key_id = str(key_id or "").strip()
        if not key_id:
            return False
        with _lock:
            vault, health = _load_vault_detailed()
            if health == "corrupt":
                raise VaultCorruptError(
                    "secrets vault is corrupt and cannot be overwritten safely; "
                    "restore or remove the quarantined file first"
                )
            if key_id not in vault["entries"]:
                return False
            del vault["entries"][key_id]
            _save_vault(vault)
        return True

    def status(self, key_id: str) -> SecretStatus:
        return _status_typed(str(key_id or "").strip())

    def reset_corrupt(self) -> bool:
        """DPAPI explicit recovery; see :func:`reset_corrupt_vault`."""
        return reset_corrupt_vault()


_default_store: SecretStore = DpapiSecretStore()


def default_store() -> SecretStore:
    return _default_store


def set_default_store(store: SecretStore) -> None:
    """Swap the default store (tests / future platform wiring)."""
    global _default_store
    _default_store = store


# ---------------------------------------------------------------------------
# Legacy module-level API (delegates to the default store; shapes unchanged)
# ---------------------------------------------------------------------------

def set_secret(profile_id: str, api_key: str) -> str:
    """Encrypt and store ``api_key`` for ``profile_id``; return its hint."""
    return default_store().set(profile_id, api_key).hint


def get_secret(profile_id: str) -> tuple[str | None, str]:
    """Return ``(plaintext_or_none, status)`` for a profile."""
    store = default_store()
    if isinstance(store, DpapiSecretStore):
        return _get_typed(str(profile_id or "").strip())
    status = store.status(str(profile_id or "").strip())
    if status.status != STATUS_CONFIGURED:
        return None, status.status
    return store.get(str(profile_id or "").strip()), STATUS_CONFIGURED


def get_status_and_hint(profile_id: str) -> tuple[str, str]:
    """Return ``(status, hint)`` without returning plaintext.

    Success verifies decryptability (``configured``). A stored entry whose
    ciphertext cannot be decrypted on this PC reports ``locked_other_pc``
    and keeps its stored hint internally; the bridge blanks the hint for
    locked entries (ADR 0009 write-only contract).
    """
    status = default_store().status(str(profile_id or "").strip())
    return status.status, status.hint


def has_secret(profile_id: str) -> bool:
    return default_store().status(str(profile_id or "").strip()).status in (
        STATUS_CONFIGURED,
        STATUS_LOCKED,
    )


def clear_secret(profile_id: str) -> None:
    default_store().delete(profile_id)


def list_active_secrets() -> list[str]:
    """Tracked in-flight secrets only (M1.2: no whole-vault decryption).

    Kept under its legacy name for caller compatibility; prefer
    :func:`list_tracked_secrets` in new code. Callers register the keys
    they actually resolve via ``track_secret`` and release them with
    ``untrack_secret`` when the operation completes.
    """
    return list_tracked_secrets()


def list_profile_ids() -> list[str]:
    with _lock:
        vault, health = _load_vault_detailed()
        if health == "corrupt":
            return []
        return sorted(vault.get("entries", {}).keys())
