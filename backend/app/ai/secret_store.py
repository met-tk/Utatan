"""DPAPI-backed local secret storage for AI API keys (never plaintext on Windows)."""

from __future__ import annotations

import base64
import ctypes
import json
import logging
import os
import stat
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any, Optional

from app.adapters.in_place_patcher import atomic_write_bytes
from app.core.runtime_paths import get_session_data_dir
from app.i18n import t

logger = logging.getLogger("utatan.ai.secrets")

_SECRETS_LOCK = threading.Lock()
_SECRETS_FILENAME = "ai_secrets.json"
_MAX_SECRETS_BYTES = 256 * 1024
_CRYPTPROTECT_UI_FORBIDDEN = 0x01
_DPAPI_ENTROPY = b"Utatan.AI.SecretStore.v1"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _is_reparse_point(info: os.stat_result) -> bool:
    return bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _is_safe_dir(path: Path) -> bool:
    if not os.path.lexists(path):
        return False
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode) and not _is_reparse_point(info)


def _is_owned_by_current_user(path: Path) -> bool:
    """Verify file ownership belongs to the current OS user (Windows SID or POSIX uid)."""
    if os.name != "nt":
        try:
            return path.lstat().st_uid == os.getuid()
        except (OSError, AttributeError):
            return False

    try:
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        advapi32.OpenProcessToken.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.GetTokenInformation.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        advapi32.GetTokenInformation.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        token_handle = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token_handle)
        ):
            return False

        try:
            needed = wintypes.DWORD(0)
            advapi32.GetTokenInformation(token_handle, 1, None, 0, ctypes.byref(needed))
            if needed.value == 0:
                return False
            token_buf = ctypes.create_string_buffer(needed.value)
            if not advapi32.GetTokenInformation(
                token_handle, 1, token_buf, needed.value, ctypes.byref(needed)
            ):
                return False
            cur_user_sid = ctypes.c_void_p.from_buffer(token_buf).value
            if not cur_user_sid:
                return False

            advapi32.GetNamedSecurityInfoW.argtypes = [
                wintypes.LPCWSTR,
                ctypes.c_int,
                wintypes.DWORD,
                ctypes.POINTER(ctypes.c_void_p),
                ctypes.POINTER(ctypes.c_void_p),
                ctypes.POINTER(ctypes.c_void_p),
                ctypes.POINTER(ctypes.c_void_p),
                ctypes.POINTER(ctypes.c_void_p),
            ]
            advapi32.GetNamedSecurityInfoW.restype = wintypes.DWORD
            advapi32.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            advapi32.EqualSid.restype = wintypes.BOOL
            kernel32.LocalFree.argtypes = [ctypes.c_void_p]
            kernel32.LocalFree.restype = ctypes.c_void_p

            owner_sid = ctypes.c_void_p()
            sec_desc = ctypes.c_void_p()
            err = advapi32.GetNamedSecurityInfoW(
                str(path),
                1,  # SE_FILE_OBJECT
                1,  # OWNER_SECURITY_INFORMATION
                ctypes.byref(owner_sid),
                None,
                None,
                None,
                ctypes.byref(sec_desc),
            )
            if err != 0 or not owner_sid.value:
                return False
            try:
                return bool(advapi32.EqualSid(owner_sid, ctypes.c_void_p(cur_user_sid)))
            finally:
                if sec_desc.value:
                    kernel32.LocalFree(sec_desc)
        finally:
            kernel32.CloseHandle(token_handle)
    except Exception:
        return False


def _is_safe_regular_or_absent(path: Path) -> bool:
    if not os.path.lexists(path):
        return True
    try:
        info = path.lstat()
    except OSError:
        return False
    return (
        stat.S_ISREG(info.st_mode)
        and not stat.S_ISLNK(info.st_mode)
        and not _is_reparse_point(info)
        and info.st_nlink == 1
        and _is_owned_by_current_user(path)
    )


def _has_safe_existing_ancestors(path: Path) -> bool:
    cur = path.parent
    while cur != cur.parent:
        if os.path.lexists(cur) and not _is_safe_dir(cur):
            return False
        cur = cur.parent
    return True


def _resolve_secrets_path(*, create_dir: bool = False, base_dir: Optional[Path] = None) -> Optional[Path]:
    root = base_dir if base_dir is not None else get_session_data_dir()
    if root is None:
        return None
    if not _has_safe_existing_ancestors(root):
        return None
    if os.path.lexists(root):
        if not _is_safe_dir(root):
            return None
    else:
        if not create_dir:
            return None
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        if not _is_safe_dir(root):
            return None
    target = root / _SECRETS_FILENAME
    if not _is_safe_regular_or_absent(target):
        return None
    return target


def mask_secret(secret: str) -> str:
    """Return a non-sensitive masked display string keeping only safe prefix/tail hints."""
    cleaned = (secret or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 4:
        return "****"
    if len(cleaned) <= 8:
        return f"****{cleaned[-2:]}"
    tail = cleaned[-4:]
    if cleaned.startswith("sk-") and len(cleaned) >= 12:
        return f"sk-****{tail}"
    return f"****{tail}"


def _make_blob(raw: bytes) -> tuple[_DATA_BLOB, ctypes.Array]:
    buf = ctypes.create_string_buffer(raw, len(raw))
    blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    return blob, buf


def encrypt_secret_dpapi(plaintext: str) -> str:
    """Encrypt UTF-8 plaintext using Windows DPAPI (current user scope, no UI) and return Base64."""
    raw = plaintext.encode("utf-8")
    if os.name != "nt":
        return "posix:" + base64.b64encode(raw).decode("ascii")

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    in_blob, in_buf = _make_blob(raw)
    ent_blob, _ent_buf = _make_blob(_DPAPI_ENTROPY)
    out_blob = _DATA_BLOB()

    try:
        ok = crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "Utatan AI Secret",
            ctypes.byref(ent_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise OSError(t("ai_core.secret.dpapi_encrypt_failed", code=ctypes.get_last_error()))
        try:
            encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            if out_blob.pbData:
                kernel32.LocalFree(out_blob.pbData)
    finally:
        if len(raw) > 0:
            ctypes.memset(in_buf, 0, len(raw))
    return base64.b64encode(encrypted).decode("ascii")


def decrypt_secret_dpapi(b64_ciphertext: str) -> str:
    """Decrypt Base64 DPAPI ciphertext for the current Windows user and zeroize plaintext heap buffer."""
    if not b64_ciphertext:
        return ""
    if b64_ciphertext.startswith("posix:"):
        if os.name == "nt":
            raise ValueError(t("ai_core.secret.windows_reject_non_dpapi"))
        return base64.b64decode(b64_ciphertext[6:].encode("ascii")).decode("utf-8")

    if os.name != "nt":
        raise OSError(t("ai_core.secret.dpapi_unsupported_os"))

    raw = base64.b64decode(b64_ciphertext.encode("ascii"))
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    in_blob, in_buf = _make_blob(raw)
    ent_blob, _ent_buf = _make_blob(_DPAPI_ENTROPY)
    out_blob = _DATA_BLOB()

    try:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            ctypes.byref(ent_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise OSError(t("ai_core.secret.dpapi_decrypt_failed", code=ctypes.get_last_error()))
        try:
            decrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            if out_blob.pbData:
                if out_blob.cbData:
                    ctypes.memset(out_blob.pbData, 0, out_blob.cbData)
                kernel32.LocalFree(out_blob.pbData)
    finally:
        if len(raw) > 0:
            ctypes.memset(in_buf, 0, len(raw))
    return decrypted.decode("utf-8")


def _read_store_unlocked(base_dir: Optional[Path] = None) -> dict[str, dict[str, Any]]:
    target = _resolve_secrets_path(create_dir=False, base_dir=base_dir)
    if target is None or not os.path.lexists(target):
        return {}
    try:
        info = target.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or stat.S_ISLNK(info.st_mode)
            or _is_reparse_point(info)
            or info.st_nlink != 1
            or info.st_size > _MAX_SECRETS_BYTES
            or not _is_owned_by_current_user(target)
        ):
            return {}
        raw = target.read_bytes()
        if len(raw) > _MAX_SECRETS_BYTES:
            return {}
        parsed = json.loads(raw.decode("utf-8"))
        entries = parsed.get("entries") if isinstance(parsed, dict) else None
        if not isinstance(entries, dict):
            return {}
        clean: dict[str, dict[str, Any]] = {}
        for k, v in entries.items():
            if isinstance(k, str) and isinstance(v, dict) and isinstance(v.get("ciphertext"), str):
                clean[k] = v
        return clean
    except Exception:
        logger.warning("Ignoring unreadable ai_secrets.json")
        return {}


def _write_store_unlocked(entries: dict[str, dict[str, Any]], base_dir: Optional[Path] = None) -> None:
    target = _resolve_secrets_path(create_dir=True, base_dir=base_dir)
    if target is None:
        raise OSError(t("ai_core.secret.store_path_unsafe"))
    payload = {
        "schema_version": "1",
        "entries": entries,
    }
    raw = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    if len(raw) > _MAX_SECRETS_BYTES:
        raise ValueError(t("ai_core.secret.store_too_large"))
    atomic_write_bytes(target, raw)
    if os.name != "nt":
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass


def save_secret(key_name: str, plaintext: str, *, base_dir: Optional[Path] = None) -> dict[str, Any]:
    """Encrypt and persist a secret under key_name; returns non-sensitive status metadata."""
    clean_name = (key_name or "").strip()
    if not clean_name or len(clean_name) > 64:
        raise ValueError(t("ai_core.secret.invalid_key_name"))
    clean_secret = (plaintext or "").strip()
    if not clean_secret:
        delete_secret(clean_name, base_dir=base_dir)
        return {"has_key": False, "masked": ""}
    if len(clean_secret) > 8192:
        raise ValueError(t("ai_core.secret.secret_too_long"))

    ciphertext = encrypt_secret_dpapi(clean_secret)
    masked = mask_secret(clean_secret)
    with _SECRETS_LOCK:
        entries = _read_store_unlocked(base_dir=base_dir)
        entries[clean_name] = {
            "scheme": "dpapi" if os.name == "nt" else "posix",
            "ciphertext": ciphertext,
            "masked": masked,
            "updated_at": time.time(),
        }
        _write_store_unlocked(entries, base_dir=base_dir)
    return {"has_key": True, "masked": masked}


def load_secret(key_name: str, *, base_dir: Optional[Path] = None) -> Optional[str]:
    """Decrypt and return the stored secret for backend use only (never send to frontend)."""
    clean_name = (key_name or "").strip()
    if not clean_name:
        return None
    with _SECRETS_LOCK:
        entries = _read_store_unlocked(base_dir=base_dir)
        entry = entries.get(clean_name)
    if not entry:
        return None
    ciphertext = entry.get("ciphertext")
    if not isinstance(ciphertext, str) or not ciphertext:
        return None
    try:
        return decrypt_secret_dpapi(ciphertext)
    except Exception as exc:
        logger.warning("Failed to decrypt stored secret %s: %s", clean_name, exc)
        return None


def delete_secret(key_name: str, *, base_dir: Optional[Path] = None) -> bool:
    """Remove a stored secret entry if present."""
    clean_name = (key_name or "").strip()
    if not clean_name:
        return False
    with _SECRETS_LOCK:
        entries = _read_store_unlocked(base_dir=base_dir)
        if clean_name not in entries:
            return False
        entries.pop(clean_name, None)
        _write_store_unlocked(entries, base_dir=base_dir)
        return True


def get_secret_status(key_name: str, *, base_dir: Optional[Path] = None) -> dict[str, Any]:
    """Return non-sensitive existence and masked tail info for UI display."""
    clean_name = (key_name or "").strip()
    if not clean_name:
        return {"has_key": False, "masked": ""}
    with _SECRETS_LOCK:
        entries = _read_store_unlocked(base_dir=base_dir)
        entry = entries.get(clean_name)
    if not entry or not entry.get("ciphertext"):
        return {"has_key": False, "masked": ""}
    masked = entry.get("masked")
    return {
        "has_key": True,
        "masked": str(masked) if isinstance(masked, str) and masked else "****",
    }
