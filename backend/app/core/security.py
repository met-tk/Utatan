"""Centralized security guardrails: session auth, local path authorization, safe XML & ZIP parsing."""

from __future__ import annotations

import io
import os
import re
import secrets
import stat
import threading
import uuid
import zipfile
from pathlib import Path
from typing import Literal

from lxml import etree

from app.i18n import t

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
_AUTHORIZED_DIFFSINGER_ARCHIVES: set[Path] = set()

ALLOWED_DIFFSINGER_ARCHIVE_EXTS: frozenset[str] = frozenset({".zip", ".oudep"})

_INVALID_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def reject_network_or_device_path(raw_path: str) -> None:
    r"""Block Windows UNC paths (\\server\share), // paths, quoted UNC paths, and device paths (\\.\, \\?\)."""
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError(t("common.security.empty_path"))
    # Strip surrounding whitespace and quotes repeatedly to block quoted UNC bypasses like '"\\host\share\a.exe"'
    stripped = raw_path.strip()
    while len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in ('"', "'"):
        stripped = stripped[1:-1].strip()
    stripped = stripped.strip('"').strip("'").strip()
    if not stripped:
        raise ValueError(t("common.security.empty_path"))
    # Reject embedded NUL bytes
    if "\x00" in raw_path or "\x00" in stripped:
        raise ValueError(t("common.security.invalid_nul_in_path"))
    if stripped.replace("\\", "/").startswith("//"):
        raise ValueError(t("common.security.network_device_path_forbidden"))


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


def is_reparse_or_symlink(path: Path) -> bool:
    """Return True if path is a symbolic link or Windows NTFS reparse point (junction/mount)."""
    if not os.path.lexists(path):
        return False
    try:
        info = path.lstat()
    except OSError:
        return True
    is_reparse = bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )
    return stat.S_ISLNK(info.st_mode) or is_reparse


def _assert_no_symlink_or_reparse(path: Path) -> None:
    if is_reparse_or_symlink(path):
        raise ValueError(t("common.security.symlink_forbidden"))


def authorize_voicebank_dir(raw_path: str) -> Path:
    """Register a user-selected local directory as an authorized UTAU/OpenUtau/DiffSinger voicebank root."""
    reject_network_or_device_path(raw_path)
    expanded = Path(raw_path).expanduser()
    _assert_no_symlink_or_reparse(expanded)
    resolved = expanded.resolve()
    _assert_no_symlink_or_reparse(resolved)
    if not os.path.lexists(resolved):
        raise ValueError(t("common.security.voicebank_not_dir"))
    try:
        info = resolved.lstat()
    except OSError as exc:
        raise ValueError(t("common.security.voicebank_not_accessible")) from exc
    if not stat.S_ISDIR(info.st_mode) or is_reparse_or_symlink(resolved):
        raise ValueError(t("common.security.voicebank_not_dir"))
    with _AUTH_LOCK:
        _AUTHORIZED_VOICEBANK_DIRS.add(resolved)
    return resolved


def require_authorized_voicebank_dir(raw_path: str) -> Path:
    reject_network_or_device_path(raw_path)
    expanded = Path(raw_path).expanduser()
    _assert_no_symlink_or_reparse(expanded)
    resolved = expanded.resolve()
    with _AUTH_LOCK:
        if resolved not in _AUTHORIZED_VOICEBANK_DIRS:
            raise PermissionError(t("common.security.voicebank_dir_unauthorized"))
    if not os.path.lexists(resolved):
        raise FileNotFoundError(t("common.security.voicebank_dir_not_found"))
    _assert_no_symlink_or_reparse(resolved)
    try:
        info = resolved.lstat()
    except OSError as exc:
        raise FileNotFoundError(t("common.security.voicebank_dir_not_found")) from exc
    if not stat.S_ISDIR(info.st_mode):
        raise FileNotFoundError(t("common.security.voicebank_dir_not_found"))
    return resolved


def authorize_diffsinger_archive(raw_path: str) -> Path:
    """Register a user-selected local .zip/.oudep file as an authorized DiffSinger voicebank archive."""
    reject_network_or_device_path(raw_path)
    expanded = Path(raw_path).expanduser()
    _assert_no_symlink_or_reparse(expanded)
    resolved = expanded.resolve()
    _assert_no_symlink_or_reparse(resolved)
    if resolved.suffix.lower() not in ALLOWED_DIFFSINGER_ARCHIVE_EXTS:
        raise ValueError(t("common.security.diffsinger_archive_ext"))
    if not os.path.lexists(resolved):
        raise ValueError(t("common.security.diffsinger_archive_not_found"))
    try:
        info = resolved.lstat()
    except OSError as exc:
        raise ValueError(t("common.security.diffsinger_archive_not_accessible")) from exc
    if not stat.S_ISREG(info.st_mode) or is_reparse_or_symlink(resolved):
        raise ValueError(t("common.security.diffsinger_archive_not_file"))
    with _AUTH_LOCK:
        _AUTHORIZED_DIFFSINGER_ARCHIVES.add(resolved)
    return resolved


def authorize_diffsinger_import_path(raw_path: str) -> Path:
    """Authorize a user-selected DiffSinger local import target (directory or .zip/.oudep archive)."""
    reject_network_or_device_path(raw_path)
    expanded = Path(raw_path).expanduser()
    _assert_no_symlink_or_reparse(expanded)
    resolved = expanded.resolve()
    _assert_no_symlink_or_reparse(resolved)
    if not os.path.lexists(resolved):
        raise ValueError(t("common.security.diffsinger_import_not_found"))
    try:
        info = resolved.lstat()
    except OSError as exc:
        raise ValueError(t("common.security.diffsinger_import_not_accessible")) from exc
    if stat.S_ISDIR(info.st_mode):
        return authorize_voicebank_dir(raw_path)
    if stat.S_ISREG(info.st_mode):
        return authorize_diffsinger_archive(raw_path)
    raise ValueError(t("common.security.diffsinger_import_type"))


def require_authorized_diffsinger_import_path(raw_path: str) -> Path:
    """Validate that a DiffSinger local import path (directory or .zip/.oudep) was explicitly authorized."""
    reject_network_or_device_path(raw_path)
    expanded = Path(raw_path).expanduser()
    _assert_no_symlink_or_reparse(expanded)
    resolved = expanded.resolve()
    with _AUTH_LOCK:
        in_dirs = resolved in _AUTHORIZED_VOICEBANK_DIRS
        in_archives = resolved in _AUTHORIZED_DIFFSINGER_ARCHIVES
    if not in_dirs and not in_archives:
        raise PermissionError(t("common.security.diffsinger_import_unauthorized"))
    if not os.path.lexists(resolved):
        raise FileNotFoundError(t("common.security.diffsinger_import_not_found"))
    _assert_no_symlink_or_reparse(resolved)
    try:
        info = resolved.lstat()
    except OSError as exc:
        raise FileNotFoundError(t("common.security.diffsinger_import_not_found")) from exc
    if in_dirs and stat.S_ISDIR(info.st_mode):
        return resolved
    if in_archives and stat.S_ISREG(info.st_mode):
        if resolved.suffix.lower() not in ALLOWED_DIFFSINGER_ARCHIVE_EXTS:
            raise ValueError(t("common.security.diffsinger_archive_ext"))
        return resolved
    raise ValueError(t("common.security.diffsinger_import_mismatch"))


def assert_loopback_http_url(raw_url: str) -> str:
    """Restrict external engine URLs (e.g. VOICEVOX) strictly to loopback 127.0.0.1/localhost to prevent SSRF."""
    from urllib.parse import urlparse

    parsed = urlparse(raw_url.strip())
    if parsed.scheme != "http":
        raise ValueError(t("common.security.loopback_scheme_only"))
    if parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError(t("common.security.loopback_host_only"))
    if parsed.port is not None and not (1 <= parsed.port <= 65535):
        raise ValueError(t("common.security.invalid_port"))
    return f"http://{parsed.hostname}:{parsed.port or 50021}"


_OBFUSCATED_IP_HOST_RE = re.compile(r"^(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+))*$", re.IGNORECASE)
_FORBIDDEN_METADATA_HOSTS: frozenset[str] = frozenset({
    "metadata",
    "metadata.google.internal",
    "metadata.goog",
    "instance-data",
    "instance-data.ec2.internal",
    "169.254.169.254",
    "100.100.100.200",
    "fd00:ec2::254",
})
_FORBIDDEN_REBIND_HOST_SUFFIXES: tuple[str, ...] = (
    ".internal",
    ".nip.io",
    ".sslip.io",
    ".localtest.me",
    ".localhost.localdomain",
    ".lvh.me",
    ".vcap.me",
)
_FORBIDDEN_REBIND_EXACT_HOSTS: frozenset[str] = frozenset({
    "nip.io",
    "sslip.io",
    "localtest.me",
    "localhost.localdomain",
    "lvh.me",
    "vcap.me",
})


def _is_forbidden_ip_address(ip_str: str, *, allow_loopback: bool) -> bool:
    import ipaddress

    cleaned_ip = ip_str.split("%", 1)[0].strip()
    try:
        ip = ipaddress.ip_address(cleaned_ip)
    except ValueError:
        return False

    # Unwrap IPv4-mapped IPv6 addresses (e.g. ::ffff:169.254.169.254)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
        cleaned_ip = str(ip)

    if allow_loopback and cleaned_ip in ("127.0.0.1", "::1"):
        return False
    if ip.is_loopback:
        return not allow_loopback
    if (
        ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_reserved
    ):
        return True
    # Carrier-grade NAT 100.64.0.0/10 (includes Alibaba metadata 100.100.100.200)
    if isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network("100.64.0.0/10"):
        return True
    return False


def assert_safe_llm_base_url(raw_url: str, *, resolve_dns: bool = False) -> str:
    """Validate an outbound LLM API base URL against SSRF, DNS rebinding, and unsafe schemes.

    Allows:
    - https:// URLs pointing to public hosts (blocks private/link-local/metadata/rebind domains & IPs)
    - http:// or https:// strictly on loopback (127.0.0.1, localhost, ::1) for local Ollama/LM Studio
    When resolve_dns=True (used before real outbound requests), resolves DNS via socket.getaddrinfo
    and rejects any host resolving to loopback/private/link-local/metadata/reserved IP ranges.
    """
    import socket
    from urllib.parse import urlparse

    if not isinstance(raw_url, str):
        raise ValueError(t("common.security.llm_url_must_be_str"))
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError(t("common.security.llm_url_empty"))
    if len(cleaned) > 2048:
        raise ValueError(t("common.security.llm_url_too_long"))
    if any(ch in cleaned for ch in ("\x00", "\r", "\n", "\t", " ")):
        raise ValueError(t("common.security.llm_url_invalid_chars"))

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError(t("common.security.llm_url_invalid_scheme"))
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(t("common.security.llm_url_userinfo_forbidden"))
    if parsed.query or parsed.fragment:
        raise ValueError(t("common.security.llm_url_query_fragment_forbidden"))

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError(t("common.security.llm_url_missing_host"))

    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(t("common.security.llm_url_invalid_port")) from exc
    if port is not None and not (1 <= port <= 65535):
        raise ValueError(t("common.security.llm_url_port_out_of_range"))

    if (
        host in _FORBIDDEN_METADATA_HOSTS
        or host in _FORBIDDEN_REBIND_EXACT_HOSTS
        or any(host.endswith(suffix) for suffix in _FORBIDDEN_REBIND_HOST_SUFFIXES)
    ):
        raise ValueError(t("common.security.llm_url_forbidden_host"))

    is_explicit_loopback = host in ("127.0.0.1", "localhost", "::1")
    if scheme == "http" and not is_explicit_loopback:
        raise ValueError(t("common.security.llm_url_https_required"))

    # Reject IP literals in forbidden ranges (private, link-local, metadata, unspecified, etc.)
    if _is_forbidden_ip_address(host, allow_loopback=is_explicit_loopback):
        raise ValueError(t("common.security.llm_url_forbidden_ip"))

    # Reject obfuscated numeric/octal/hex IP representations (e.g. 2852039166, 0x7f000001, 0251.0376.0251.0376)
    if not is_explicit_loopback and _OBFUSCATED_IP_HOST_RE.match(host):
        import ipaddress

        try:
            ipaddress.ip_address(host)
        except ValueError as exc:
            raise ValueError(t("common.security.llm_url_obfuscated_ip")) from exc

    if resolve_dns and not is_explicit_loopback:
        target_port = port or (443 if scheme == "https" else 80)
        try:
            addr_infos = socket.getaddrinfo(host, target_port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ValueError(t("common.security.llm_url_dns_failed", host=host)) from exc
        if not addr_infos:
            raise ValueError(t("common.security.llm_url_dns_empty", host=host))
        for entry in addr_infos:
            sockaddr = entry[4]
            if not sockaddr:
                continue
            resolved_ip = str(sockaddr[0])
            if _is_forbidden_ip_address(resolved_ip, allow_loopback=False):
                raise ValueError(t("common.security.llm_url_dns_forbidden_ip"))

    return cleaned.rstrip("/")


def clear_authorized_paths() -> None:
    with _AUTH_LOCK:
        _AUTHORIZED_OPEN_PATHS.clear()
        _AUTHORIZED_SAVE_PATHS.clear()
        _AUTHORIZED_VOICEBANK_DIRS.clear()
        _AUTHORIZED_DIFFSINGER_ARCHIVES.clear()


def require_authorized_path(raw_path: str, mode: Literal["open", "save"]) -> Path:
    """Validate that raw_path is local (non-UNC) and explicitly authorized by the desktop dialog."""
    reject_network_or_device_path(raw_path)
    resolved = Path(raw_path).expanduser().resolve()
    with _AUTH_LOCK:
        allowed = _AUTHORIZED_OPEN_PATHS if mode == "open" else _AUTHORIZED_SAVE_PATHS
        if resolved not in allowed:
            raise PermissionError(t("common.security.path_unauthorized"))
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
        raise ValueError(t("common.security.xml_too_large"))
    if xml_bytes.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff", b"\xff\xfe\x00\x00")) or b"\x00" in xml_bytes[:64]:
        probe = xml_bytes.replace(b"\x00", b"")
    else:
        probe = xml_bytes
    if b"<!ENTITY" in probe.upper() or _INLINE_DTD_SUBSET_RE.search(probe):
        raise ValueError(t("common.security.xml_entity_forbidden"))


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
        raise ValueError(t("common.security.zip_invalid_entry"))
    normalized = filename.replace("\\", "/")
    if normalized.startswith("/") or ":" in normalized:
        raise ValueError(t("common.security.zip_absolute_path", filename=filename))
    parts = [p for p in normalized.split("/") if p]
    if any(p == ".." for p in parts):
        raise ValueError(t("common.security.zip_path_traversal", filename=filename))


def read_zip_entry_limited(zin: zipfile.ZipFile, info: zipfile.ZipInfo, max_bytes: int = MAX_ZIP_ENTRY_BYTES) -> bytes:
    """Stream-read a ZIP entry up to max_bytes to defend against ZIP bombs with forged headers."""
    assert_safe_zip_entry_name(info.filename)
    with zin.open(info, "r") as fp:
        data = fp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(t("common.security.zip_entry_too_large", filename=info.filename))
    return data


def validate_zip_bytes_safe(zip_bytes: bytes) -> None:
    """Verify all entries inside a ZIP archive (.vpr / .vprx) against Zip Slip and ZIP bombs."""
    if len(zip_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError(t("common.security.zip_too_large"))
    total_uncompressed = 0
    try:
        zin = zipfile.ZipFile(io.BytesIO(zip_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise ValueError(t("common.security.zip_corrupted")) from exc
    with zin:
        infos = zin.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError(t("common.security.zip_too_many_entries"))
        for info in infos:
            assert_safe_zip_entry_name(info.filename)
            if info.is_dir():
                continue
            chunk = read_zip_entry_limited(zin, info, MAX_ZIP_ENTRY_BYTES)
            total_uncompressed += len(chunk)
            if total_uncompressed > MAX_ZIP_TOTAL_BYTES:
                raise ValueError(t("common.security.zip_total_too_large"))
