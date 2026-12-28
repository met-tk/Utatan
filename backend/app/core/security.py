"""Centralized security guardrails: session auth, local path authorization, safe XML & ZIP parsing."""

from __future__ import annotations

import io
import os
import re
import secrets
import threading
import uuid
import zipfile
from pathlib import Path
from typing import Literal

from lxml import etree

# Per-process cryptographic session token & instance identity
SESSION_TOKEN: str = os.environ.get("UTATAN_SESSION_TOKEN") or secrets.token_urlsafe(32)
INSTANCE_ID: str = uuid.uuid4().hex

MAX_UPLOAD_BYTES: int = 50 * 1024 * 1024      # 50 MiB upload / open limit
MAX_XML_BYTES: int = 20 * 1024 * 1024         # 20 MiB XML document limit
MAX_ZIP_ENTRY_BYTES: int = 25 * 1024 * 1024   # 25 MiB per ZIP member
MAX_ZIP_TOTAL_BYTES: int = 80 * 1024 * 1024   # 80 MiB total uncompressed ZIP budget
MAX_ZIP_ENTRIES: int = 512

_AUTH_LOCK = threading.Lock()
_AUTHORIZED_OPEN_PATHS: set[Path] = set()
_AUTHORIZED_SAVE_PATHS: set[Path] = set()
_AUTHORIZED_VOICEBANK_DIRS: set[Path] = set()

_INVALID_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def reject_network_or_device_path(raw_path: str) -> None:
    r"""Block Windows UNC paths (\\server\share), // paths, and device paths (\\.\, \\?\)."""
    if not raw_path or not raw_path.strip():
        raise ValueError("Empty path")
    stripped = raw_path.strip()
    if stripped.replace("\\", "/").startswith("//"):
        raise ValueError("Network/UNC and device paths are not permitted")
    # Also reject embedded NUL bytes
    if "\x00" in stripped:
        raise ValueError("Invalid NUL byte in path")


def authorize_open_path(raw_path: str, allow_in_place_save: bool = False) -> Path:
    """Register a user-selected native dialog path as authorized for local open (and optional patch)."""
    reject_network_or_device_path(raw_path)
    resolved = Path(raw_path).expanduser().resolve()
    with _AUTH_LOCK:
        _AUTHORIZED_OPEN_PATHS.add(resolved)
        if allow_in_place_save:
            _AUTHORIZED_SAVE_PATHS.add(resolved)
    return resolved


def authorize_save_path(raw_path: str) -> Path:
    """Register a user-selected native save dialog path as authorized for local write."""
    reject_network_or_device_path(raw_path)
    resolved = Path(raw_path).expanduser().resolve()
    with _AUTH_LOCK:
        _AUTHORIZED_SAVE_PATHS.add(resolved)
    return resolved


def authorize_voicebank_dir(raw_path: str) -> Path:
    """Register a user-selected local directory as an authorized UTAU/OpenUtau voicebank root."""
    reject_network_or_device_path(raw_path)
    resolved = Path(raw_path).expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError("Voicebank path is not a directory")
    with _AUTH_LOCK:
        _AUTHORIZED_VOICEBANK_DIRS.add(resolved)
    return resolved


def require_authorized_voicebank_dir(raw_path: str) -> Path:
    reject_network_or_device_path(raw_path)
    resolved = Path(raw_path).expanduser().resolve()
    with _AUTH_LOCK:
        if resolved not in _AUTHORIZED_VOICEBANK_DIRS:
            raise PermissionError("Voicebank directory is not authorized by user dialog")
    if not resolved.is_dir():
        raise FileNotFoundError("Voicebank directory not found")
    return resolved


def assert_loopback_http_url(raw_url: str) -> str:
    """Restrict external engine URLs (e.g. VOICEVOX) strictly to loopback 127.0.0.1/localhost to prevent SSRF."""
    from urllib.parse import urlparse

    parsed = urlparse(raw_url.strip())
    if parsed.scheme != "http":
        raise ValueError("Only local http:// loopback URLs are permitted")
    if parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("Engine URL must point to localhost or 127.0.0.1")
    if parsed.port is not None and not (1 <= parsed.port <= 65535):
        raise ValueError("Invalid port")
    return f"http://{parsed.hostname}:{parsed.port or 50021}"


def clear_authorized_paths() -> None:
    with _AUTH_LOCK:
        _AUTHORIZED_OPEN_PATHS.clear()
        _AUTHORIZED_SAVE_PATHS.clear()
        _AUTHORIZED_VOICEBANK_DIRS.clear()


def require_authorized_path(raw_path: str, mode: Literal["open", "save"]) -> Path:
    """Validate that raw_path is local (non-UNC) and explicitly authorized by the desktop dialog."""
    reject_network_or_device_path(raw_path)
    resolved = Path(raw_path).expanduser().resolve()
    with _AUTH_LOCK:
        allowed = _AUTHORIZED_OPEN_PATHS if mode == "open" else _AUTHORIZED_SAVE_PATHS
        if resolved not in allowed:
            raise PermissionError("Path is not authorized by user file dialog")
    return resolved


def sanitize_filename_stem(name: str, fallback: str = "Untitled") -> str:
    """Sanitize a user-provided project name into a safe single-segment filename stem."""
    if not name:
        return fallback
    # Strip any directory components first
    leaf = name.replace("\\", "/").split("/")[-1]
    cleaned = _INVALID_FILENAME_RE.sub("_", leaf).strip(" .")
    if not cleaned or cleaned in (".", "..") or cleaned.upper() in _WINDOWS_RESERVED_NAMES:
        return fallback
    return cleaned[:120]


_INLINE_DTD_SUBSET_RE = re.compile(rb"<!DOCTYPE[^>]*\[", re.IGNORECASE | re.DOTALL)


def assert_safe_xml_bytes(xml_bytes: bytes) -> None:
    """Reject oversized XML payloads, ENTITY declarations, and inline DTD subsets (incl. UTF-16/UTF-32)."""
    if len(xml_bytes) > MAX_XML_BYTES:
        raise ValueError("XML payload exceeds maximum allowed size")
    if xml_bytes.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")) or b"\x00" in xml_bytes[:64]:
        probe = xml_bytes.replace(b"\x00", b"")
    else:
        probe = xml_bytes
    if b"<!ENTITY" in probe.upper() or _INLINE_DTD_SUBSET_RE.search(probe):
        raise ValueError("XML ENTITY and inline DTD subset declarations are forbidden")


def parse_safe_xml(xml_bytes: bytes, *, strip_cdata: bool = False) -> etree._Element:
    """Parse XML strictly with entity resolution, DTD loading, and network access disabled."""
    assert_safe_xml_bytes(xml_bytes)
    parser = etree.XMLParser(
        strip_cdata=strip_cdata,
        remove_blank_text=False,
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        huge_tree=False,
    )
    return etree.fromstring(xml_bytes, parser=parser)


def assert_safe_zip_entry_name(filename: str) -> None:
    """Prevent Zip Slip path traversal or absolute paths inside ZIP archives."""
    if not filename or "\x00" in filename:
        raise ValueError("Invalid ZIP entry filename")
    normalized = filename.replace("\\", "/")
    if normalized.startswith("/") or ":" in normalized:
        raise ValueError(f"Absolute path forbidden in ZIP entry: {filename}")
    parts = [p for p in normalized.split("/") if p]
    if any(p == ".." for p in parts):
        raise ValueError(f"Path traversal forbidden in ZIP entry: {filename}")


def read_zip_entry_limited(zin: zipfile.ZipFile, info: zipfile.ZipInfo, max_bytes: int = MAX_ZIP_ENTRY_BYTES) -> bytes:
    """Stream-read a ZIP entry up to max_bytes to defend against ZIP bombs with forged headers."""
    assert_safe_zip_entry_name(info.filename)
    with zin.open(info, "r") as fp:
        data = fp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"ZIP entry exceeds uncompressed size limit: {info.filename}")
    return data


def validate_zip_bytes_safe(zip_bytes: bytes) -> None:
    """Verify all entries inside a ZIP archive (.vpr / .vprx) against Zip Slip and ZIP bombs."""
    if len(zip_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError("ZIP archive exceeds maximum allowed size")
    total_uncompressed = 0
    try:
        zin = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise ValueError("ZIP 工程容器已损坏或格式无效") from exc
    with zin:
        infos = zin.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError("ZIP archive contains too many entries")
        for info in infos:
            assert_safe_zip_entry_name(info.filename)
            if info.is_dir():
                continue
            chunk = read_zip_entry_limited(zin, info, MAX_ZIP_ENTRY_BYTES)
            total_uncompressed += len(chunk)
            if total_uncompressed > MAX_ZIP_TOTAL_BYTES:
                raise ValueError("ZIP archive exceeds total uncompressed size limit")
