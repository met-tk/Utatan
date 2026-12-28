"""Dual-channel GitHub Releases auto-updater aligned with met-tk (CSPBrushManager / OnKyou) architecture.

Features:
- Detects installed (verified installed.json), portable, and dev modes cleanly.
- 3-tier version check: GitHub Releases API -> official Utatan-updates.json -> opt-in
  multi-mirror consensus (requiring >= 2 distinct apex-domain mirrors agreeing on identical
  version, size, and SHA-256, with global public-IP pinning to block LAN SSRF).
- Strict HTTPS redirect whitelist (GitHub release CDNs / selected mirror only).
- Mandatory size + SHA-256 verification before apply.
- PE version resource inspection for Windows installer (.exe) and strict path-safety
  audit for portable (.zip) updates before handing off.
"""

from __future__ import annotations

import contextlib
import ctypes
import hashlib
import http.client
import ipaddress
import json
import logging
import os
import re
import shutil
import socket
import stat
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional

from app.core.runtime_paths import (
    APP_ID,
    get_app_root,
    get_bundle_root,
    get_install_paths,
    get_version,
    is_frozen,
)

logger = logging.getLogger("utatan.updater")

REPOSITORY = "met-tk/Utatan"
RELEASES_URL = f"https://github.com/{REPOSITORY}/releases"
API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=30"
MANIFEST_URL = f"{RELEASES_URL}/latest/download/Utatan-updates.json"

# Reviewed mirror pool aligned with met-tk/CSPBrushManager & OnKyou (opt-in only)
MIRRORS: tuple[str, ...] = (
    "https://hk.gh-proxy.org",
    "https://ghproxy.icu",
    "https://fastfile.asfd.cn",
    "https://gh.monlor.com",
    "https://github.ihnic.com",
    "https://github.880824.xyz",
    "https://gh-proxy.gdpicp.top",
    "https://git.yylx.win",
)
MIRROR_LISTS: tuple[str, ...] = tuple(
    f"https://{node}.jsdelivr.net/gh/mihsian77/MirrorHub@main/active-nodes.json"
    for node in ("cdn", "fastly", "gcore")
)
SHARED_SUFFIXES = {
    "com.cn",
    "net.cn",
    "org.cn",
    "gov.cn",
    "edu.cn",
    "co.uk",
    "eu.org",
    "nyc.mn",
    "dpdns.org",
    "xx.kg",
    "pages.dev",
    "workers.dev",
}
PUBLIC_DOMAIN_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
TRUSTED_CDNS = {
    "release-assets.githubusercontent.com",
    "github-releases.githubusercontent.com",
    "objects.githubusercontent.com",
}

MAX_PACKAGE_BYTES = 512 * 1024 * 1024  # 512 MiB (covers embedded VOICEVOX s0.vvm runtime)
MAX_UNZIPPED_BYTES = 1280 * 1024 * 1024
MAX_METADATA_BYTES = 2 * 1024 * 1024
STREAM_STALL_TIMEOUT = 45.0
NUMBER_RE = r"(?:0|[1-9][0-9]{0,5})"
SEMVER_RE = rf"{NUMBER_RE}\.{NUMBER_RE}\.{NUMBER_RE}"
EXPECTED_SETUP_DESCRIPTIONS = {"Utatan 安装程序", "Utatan Setup"}

_WINDOWS_RESERVED_RE = re.compile(r"(?i)^(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\..*)?$")


def version_key(version: str) -> tuple[int, int, int]:
    if not isinstance(version, str) or not re.fullmatch(SEMVER_RE, version):
        raise ValueError("版本号格式无效")
    major, minor, patch = map(int, version.split("."))
    return (major, minor, patch)


def _assert_private_path(path: Path, expect_dir: bool = False) -> None:
    info = path.lstat()
    is_reparse = bool(getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    if stat.S_ISLNK(info.st_mode) or is_reparse:
        raise ValueError("更新目录包含符号链接或异常重解析点")
    if expect_dir:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("更新路径不是有效目录")
    else:
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("更新文件不是受保护的常规文件")


def detect_distribution(root: Optional[Path] = None, frozen: Optional[bool] = None) -> tuple[str, Path, bool]:
    """
    Detect distribution channel:
    Returns (mode, storage_dir, can_auto_update) where mode in ('dev', 'installed', 'portable').
    """
    is_pkg = is_frozen() if frozen is None else frozen
    app_root = (root or get_app_root()).resolve()
    if not is_pkg:
        return "dev", app_root, False

    install_dir, user_data_dir = get_install_paths()
    marker = app_root / "installed.json"
    if not os.path.lexists(marker):
        return "portable", app_root, True

    if install_dir is None or user_data_dir is None:
        raise ValueError("无法定位系统本地应用目录")

    if app_root != install_dir.resolve():
        raise ValueError("请从原安装目录启动，或重新运行安装程序修复 Utatan")

    try:
        _assert_private_path(app_root, expect_dir=True)
        _assert_private_path(marker, expect_dir=False)
        if marker.stat().st_size > 1024:
            raise ValueError("安装标记异常")
        meta = json.loads(marker.read_bytes().decode("utf-8"))
        if not isinstance(meta, dict) or meta.get("appId") != APP_ID or meta.get("installed") is not True:
            raise ValueError("安装标记不匹配")
    except (OSError, ValueError) as exc:
        raise ValueError("安装标记异常，请使用安装包修复 Utatan") from exc

    return "installed", user_data_dir, True


def package_name(version: str, channel: str) -> str:
    suffix = {
        "installed": "setup-win-x64.exe",
        "portable": "portable-win-x64.zip",
        "dev": "setup-win-x64.exe",
    }[channel]
    return f"Utatan-{version}-{suffix}"


def _asset_info(manifest: dict[str, Any], name: str, limit: int) -> tuple[str, int, Optional[str]]:
    assets = manifest.get("assets")
    matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name] if isinstance(assets, list) else []
    asset = matches[0] if len(matches) == 1 else {}
    url = f"{RELEASES_URL}/download/{manifest['tag_name']}/{name}"
    size = asset.get("size")
    if (
        asset.get("state") != "uploaded"
        or asset.get("browser_download_url") != url
        or type(size) is not int
        or not (0 < size <= limit)
    ):
        raise ValueError(f"发布页缺少可校验的更新文件 {name}")
    digest = asset.get("digest")
    return url, size, digest if isinstance(digest, str) else None


def _is_public_ip(value: str) -> bool:
    addr = ipaddress.ip_address(value)
    return (
        addr.is_global
        and not addr.is_multicast
        and not addr.is_reserved
        and not getattr(addr, "ipv4_mapped", None)
        and not getattr(addr, "scope_id", None)
    )


def _mirror_apex(domain: str) -> str:
    labels = domain.lower().split(".")
    suffix = ".".join(labels[-2:])
    return ".".join(labels[-3:]) if suffix in SHARED_SUFFIXES else suffix


class _TrustedRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        address = urllib.parse.urlsplit(newurl)
        original = urllib.parse.urlsplit(req.full_url) if req else None
        # Allow same-host HTTPS port-443 redirects on built-in mirrors (covers proxied GitHub CDN 302s)
        same_mirror = bool(
            original
            and f"https://{original.netloc}" in MIRRORS
            and address.netloc == original.netloc
            and address.port in (None, 443)
            and not address.username
            and not address.password
        )
        tagged_manifest = bool(
            req
            and req.full_url == MANIFEST_URL
            and re.fullmatch(
                re.escape(RELEASES_URL) + rf"/download/v{SEMVER_RE}/Utatan-updates\.json",
                newurl,
            )
        )
        if address.scheme != "https" or not (address.netloc in TRUSTED_CDNS or same_mirror or tagged_manifest):
            raise ValueError("更新源重定向到未受信任地址")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _PublicHTTPSConnection(http.client.HTTPSConnection):
    """Pin global public IP before TLS handshake so dynamic mirror nodes cannot reach LAN/loopback."""

    def connect(self) -> None:
        addresses = socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not _is_public_ip(item[4][0]) for item in addresses):
            raise ValueError("镜像节点解析地址不受允许")
        last_err: Optional[OSError] = None
        for family, kind, protocol, _, address in addresses:
            raw: Optional[socket.socket] = None
            try:
                raw = socket.socket(family, kind, protocol)
                raw.settimeout(self.timeout)
                raw.connect(address)
                self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
                return
            except OSError as exc:
                last_err = exc
                if raw is not None:
                    try:
                        raw.close()
                    except OSError:
                        pass
        raise last_err or OSError("无法连接到公网镜像节点")


class _PublicHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):  # type: ignore[override]
        return self.do_open(_PublicHTTPSConnection, req)


def _open_url(url: str, version: Optional[str] = None, timeout: Optional[float] = None):
    ver = version or get_version()
    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"Utatan/{ver}", "Accept-Encoding": "identity"},
    )
    mirror = f"https://{urllib.parse.urlsplit(url).netloc}" in MIRRORS
    effective_timeout = timeout if timeout is not None else (6 if url in MIRROR_LISTS else 9 if mirror else 15)
    handlers: list[Any] = [_TrustedRedirect()]
    if mirror and not urllib.request.getproxies():
        handlers.append(_PublicHTTPSHandler())
    opener = urllib.request.build_opener(*handlers)
    resp = opener.open(req, timeout=effective_timeout)
    if resp.status != 200:
        resp.close()
        raise ValueError("更新服务器未返回完整响应")
    return resp


def _fetch_bytes(url: str, limit: int) -> bytes:
    with _open_url(url) as resp:
        data = resp.read(limit + 1)
    if len(data) > limit:
        raise ValueError("版本元数据超过安全体积上限")
    return data


def _official_checksum(manifest: dict[str, Any], version: str, name: str) -> str:
    url, length, digest = _asset_info(manifest, f"Utatan-{version}-SHA256SUMS.txt", 256 * 1024)
    try:
        data = _fetch_bytes(url, length)
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError("无法获取官方 SHA-256 校验清单，请稍后重试") from exc
    if len(data) != length or (digest is not None and digest != "sha256:" + hashlib.sha256(data).hexdigest()):
        raise ValueError("校验清单与官方发布记录不符")
    matches = re.findall(rb"^([a-fA-F0-9]{64}) [ *]" + re.escape(name.encode("ascii")) + rb"\r?$", data, re.M)
    if len(matches) != 1:
        raise ValueError("校验清单缺少唯一的文件摘要记录")
    return "sha256:" + matches[0].decode("ascii").lower()


def select_release(
    manifest: Any,
    current: Optional[str] = None,
    channel: str = "installed",
    *,
    checksums: bool = False,
) -> Optional[dict[str, Any]]:
    """Parse GitHub Releases list or single-release Utatan-updates.json manifest."""
    cur_ver = current or get_version()
    if isinstance(manifest, list):
        if not manifest:
            return None
        stable: dict[str, dict[str, Any]] = {}
        for item in manifest:
            if not isinstance(item, dict):
                raise ValueError("无法识别发布信息")
            if item.get("draft") is True or item.get("prerelease") is True:
                continue
            tag = item.get("tag_name")
            if not isinstance(tag, str) or not re.fullmatch("v" + SEMVER_RE, tag) or tag in stable:
                raise ValueError("正式版本标记异常")
            stable[tag] = item
        if not stable:
            return None
        manifest = stable[max(stable, key=lambda t: version_key(t[1:]))]

    if not isinstance(manifest, dict):
        raise ValueError("无法识别发布信息")

    tag = manifest.get("tag_name")
    if (
        not isinstance(tag, str)
        or not re.fullmatch("v" + SEMVER_RE, tag)
        or manifest.get("draft") is not False
        or manifest.get("prerelease") is not False
        or manifest.get("html_url") != f"{RELEASES_URL}/tag/{tag}"
    ):
        raise ValueError("无法确认正式版本来源")

    version = tag[1:]
    if version_key(version) <= version_key(cur_ver):
        return None

    asset_name = package_name(version, channel)
    url, size, digest = _asset_info(manifest, asset_name, MAX_PACKAGE_BYTES)
    if digest is None and checksums:
        digest = _official_checksum(manifest, version, asset_name)
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-fA-F0-9]{64}", digest):
        raise ValueError("更新包缺少有效的 SHA-256 校验值")

    raw_notes = manifest.get("body")
    notes = (
        re.split(r"^## (?:下载|验证|SHA-256)", raw_notes, flags=re.M)[0].strip()
        if isinstance(raw_notes, str)
        else ""
    )
    return {
        "version": version,
        "tag": tag,
        "notes": notes[:1600],
        "url": url,
        "release_url": f"{RELEASES_URL}/tag/{tag}",
        "asset_name": asset_name,
        "size": size,
        "sha256": digest[7:].lower(),
        "channel": channel,
    }


def _mirror_nodes(data: Any) -> list[str]:
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), list):
        return []
    candidates: list[tuple[float, str]] = []
    for entry in data["nodes"]:
        if (
            not isinstance(entry, dict)
            or entry.get("category") != "universal_proxy"
            or entry.get("verified") is not True
            or not isinstance(entry.get("capabilities"), list)
            or "release" not in entry["capabilities"]
            or not isinstance(entry.get("domain"), str)
        ):
            continue
        host = entry["domain"].strip().lower()
        if (
            len(host) > 253
            or not PUBLIC_DOMAIN_RE.fullmatch(host)
            or host.endswith((".local", ".internal", ".localhost", ".lan", ".home", ".arpa"))
            or host in SHARED_SUFFIXES
        ):
            continue
        lat = entry.get("latency_ms")
        latency = float(lat) if type(lat) in (int, float) and 0 <= lat < 60000 else 60000.0
        candidates.append((latency, host))

    excluded = {"github.com", "githubusercontent.com", "jsdelivr.net", "github.io"}
    excluded.update(_mirror_apex(urllib.parse.urlsplit(base).hostname or "") for base in MIRRORS)
    result: list[str] = []
    for _, host in sorted(candidates):
        apex = _mirror_apex(host)
        if apex not in excluded:
            result.append(host)
            excluded.add(apex)
            if len(result) == 10:
                break
    return result


def _corroborate_mirror(host: str, channel: str, current: str) -> Optional[dict[str, Any]]:
    with contextlib.closing(_PublicHTTPSConnection(host, timeout=8)) as conn:
        conn.request("GET", f"/{MANIFEST_URL}", headers={"User-Agent": f"Utatan/{current}"})
        with conn.getresponse() as resp:
            if resp.status != 200:
                raise ValueError("镜像未返回有效版本清单")
            data = resp.read(MAX_METADATA_BYTES + 1)
            if len(data) > MAX_METADATA_BYTES:
                raise ValueError("镜像清单过大")
    manifest = json.loads(data)
    # Require at least one valid release for this channel before accepting an "up-to-date" vote
    latest_any = select_release(manifest, current="0.0.0", channel=channel, checksums=False)
    if latest_any is None:
        raise ValueError("镜像清单缺少当前平台有效版本")
    return select_release(manifest, current=current, channel=channel, checksums=False)


def mirror_consensus(channel: str, current: str, cancel: Optional[threading.Event] = None) -> Optional[dict[str, Any]]:
    """Require >= 2 independent apex-domain mirrors (with >= 1 built-in anchor) to agree."""
    votes: dict[tuple[str, int, str], dict[str, Any]] = {}
    voters: dict[tuple[str, int, str], set[str]] = {}
    vote_has_builtin: dict[tuple[str, int, str], bool] = {}
    mirror_origins: dict[tuple[str, int, str], list[str]] = {}
    uptodate_voters: set[str] = set()
    uptodate_has_builtin = False

    built_in_hosts = [urllib.parse.urlsplit(base).hostname or "" for base in MIRRORS if base]
    built_in_set = {h.lower() for h in built_in_hosts if h}

    def probe_hosts(hosts: list[str]) -> Optional[dict[str, Any]]:
        nonlocal uptodate_has_builtin
        for host in hosts:
            if cancel and cancel.is_set():
                raise InterruptedError()
            try:
                rel = _corroborate_mirror(host, channel, current)
            except Exception:
                continue
            apex = _mirror_apex(host)
            is_builtin = host.lower() in built_in_set
            if rel is None:
                uptodate_voters.add(apex)
                if is_builtin:
                    uptodate_has_builtin = True
                if len(uptodate_voters) >= 2 and uptodate_has_builtin and not votes:
                    return None
                continue
            key = (rel["version"], rel["size"], rel["sha256"])
            voters.setdefault(key, set()).add(apex)
            votes.setdefault(key, rel)
            if is_builtin:
                vote_has_builtin[key] = True
                origin = f"https://{host}"
                if origin in MIRRORS:
                    mirror_origins.setdefault(key, []).append(origin)
            # Align with OnKyou v1.0.25 anti-Sybil rule: unsigned installer/update consensus
            # must include at least 1 vote from the built-in reviewed mirror pool.
            if len(voters[key]) >= 2 and vote_has_builtin.get(key, False):
                winner = dict(votes[key])
                winner["mirror_bases"] = list(dict.fromkeys(mirror_origins.get(key, [])))
                return winner
        return None

    winner = probe_hosts([h for h in built_in_hosts if h])
    if winner is None and len(uptodate_voters) >= 2 and uptodate_has_builtin and not votes:
        return None
    if winner is None and (any(vote_has_builtin.values()) or uptodate_has_builtin):
        dynamic: list[str] = []
        for list_url in MIRROR_LISTS:
            if cancel and cancel.is_set():
                raise InterruptedError()
            try:
                dynamic = _mirror_nodes(json.loads(_fetch_bytes(list_url, 64 * 1024)))
                if dynamic:
                    break
            except Exception:
                continue
        if dynamic:
            winner = probe_hosts(dynamic)
    if winner is None:
        if len(uptodate_voters) >= 2 and uptodate_has_builtin and not votes:
            return None
        raise ValueError("镜像未能交叉确认版本，请检查网络后重试")
    return winner


def check_latest(
    channel: str = "installed",
    current: Optional[str] = None,
    use_mirrors: bool = False,
    cancel: Optional[threading.Event] = None,
) -> Optional[dict[str, Any]]:
    cur_ver = current or get_version()
    for url, source in ((API_URL, "github"), (MANIFEST_URL, "manifest")):
        if cancel and cancel.is_set():
            raise InterruptedError()
        try:
            data = _fetch_bytes(url, MAX_METADATA_BYTES)
            manifest = json.loads(data)
            release = select_release(manifest, current=cur_ver, channel=channel, checksums=True)
            if release is None and url == MANIFEST_URL:
                if select_release(manifest, current="0.0.0", channel=channel, checksums=False) is None:
                    raise ValueError("官方更新清单缺少当前平台有效版本")
            if release:
                release["source"] = source
                release["use_mirrors"] = use_mirrors
            return release
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and url == API_URL:
                # Repo has no published releases yet
                return None
            if url == MANIFEST_URL and not use_mirrors:
                raise ValueError(f"无法连接 GitHub 发布页（HTTP {exc.code}）") from exc
        except (OSError, http.client.HTTPException) as exc:
            if url == MANIFEST_URL and not use_mirrors:
                raise ValueError("无法连接 GitHub，请检查网络或开启镜像交叉校验后重试") from exc

    release = mirror_consensus(channel=channel, current=cur_ver, cancel=cancel)
    if release:
        release["source"] = "mirrors"
        release["use_mirrors"] = use_mirrors
    return release


def verify_setup_pe(path: Path, expected_version: str) -> None:
    """Verify Windows PE fixed version & FileDescription without executing downloaded setup."""
    if os.name != "nt":
        return
    api = ctypes.WinDLL("version", use_last_error=True)
    size = api.GetFileVersionInfoSizeW(str(path), None)
    if not (0 < size <= 1024 * 1024):
        raise ValueError("安装包缺少有效的版本资源信息")
    buf = ctypes.create_string_buffer(size)
    if not api.GetFileVersionInfoW(str(path), 0, size, buf):
        raise ValueError("无法读取安装包版本资源")

    def query_field(sub_block: str, ctype: Any, min_len: int):
        ptr = ctypes.POINTER(ctype)()
        length = ctypes.c_uint()
        if not api.VerQueryValueW(buf, sub_block, ctypes.byref(ptr), ctypes.byref(length)) or length.value < min_len:
            raise ValueError("安装包身份字段不完整")
        return ptr, int(length.value)

    fixed, _ = query_field("\\", ctypes.c_uint32, 16)
    actual_ver = (fixed[2] >> 16, fixed[2] & 65535, fixed[3] >> 16, fixed[3] & 65535)
    if fixed[0] != 0xFEEF04BD or actual_ver != (*version_key(expected_version), 0):
        raise ValueError("安装包版本号与发布清单不匹配")

    trans, _ = query_field(r"\VarFileInfo\Translation", ctypes.c_uint16, 4)
    prefix = rf"\StringFileInfo\{trans[0]:04x}{trans[1]:04x}"
    desc_ptr, desc_len = query_field(prefix + r"\FileDescription", ctypes.c_wchar, 1)
    desc = ctypes.wstring_at(desc_ptr, desc_len).rstrip("\x00").strip()
    if desc not in EXPECTED_SETUP_DESCRIPTIONS:
        raise ValueError("安装包应用身份标识不匹配")


def validate_portable_zip(zip_path: Path, expected_version: str) -> list[tuple[str, zipfile.ZipInfo]]:
    """Audit every member of a portable ZIP before extraction (path traversal, symlinks, version)."""
    prefix = "Utatan/"
    seen: set[str] = set()
    entries: list[tuple[str, zipfile.ZipInfo]] = []
    total_size = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            orig = info.orig_filename
            if not orig.startswith(prefix):
                raise ValueError("便携更新包根目录结构无效")
            rel = orig[len(prefix) :]
            if not rel or rel.startswith("/") or "\\" in rel:
                raise ValueError("便携更新包包含非法路径")
            parts = rel.split("/")
            if any(
                p in ("", ".", "..")
                or p.endswith((".", " "))
                or ":" in p
                or any(ord(ch) < 32 for ch in p)
                or _WINDOWS_RESERVED_RE.match(p)
                for p in parts
            ):
                raise ValueError("便携更新包包含非法文件名或保留设备名")
            top_name = parts[0].casefold()
            if top_name in ("data", ".updates", "installed.json"):
                raise ValueError("便携更新包不得包含用户数据目录或安装标记")
            # Reject symlinks or encrypted entries
            if (stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)) or (info.external_attr & 0x400) or (info.flag_bits & 1):
                raise ValueError("便携更新包包含符号链接或加密条目")
            key = rel.casefold()
            if key in seen or len(rel) > 220:
                raise ValueError("便携更新包包含重复或过长路径")
            total_size += info.file_size
            if len(entries) >= 12000 or total_size > MAX_UNZIPPED_BYTES:
                raise ValueError("便携更新包解压大小超过安全上限")
            seen.add(key)
            entries.append((rel, info))

        names = {rel for rel, _ in entries}
        if "Utatan.exe" not in names or "VERSION" not in names:
            raise ValueError("便携更新包缺少核心可执行文件或 VERSION")
        ver_info = zf.getinfo(prefix + "VERSION")
        if ver_info.file_size > 32:
            raise ValueError("便携更新包 VERSION 文件异常")
        with zf.open(ver_info, "r") as vfh:
            raw_ver = vfh.read(33)
        if len(raw_ver) > 32:
            raise ValueError("便携更新包 VERSION 文件实际体积超出上限")
        pkg_ver = raw_ver.decode("ascii", errors="strict").strip()
        if pkg_ver != expected_version:
            raise ValueError("便携更新包内部版本号与发布标签不一致")

    return entries


class UpdateManager:
    """Thread-safe stateful updater coordinating check, streaming download, verification, and handoff."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_cancel: Optional[threading.Event] = None
        self._active_job_id: Optional[str] = None
        self._shutdown_cb: Optional[Callable[[], None]] = None
        self._phase: str = "idle"
        self._error: Optional[str] = None
        self._release: Optional[dict[str, Any]] = None
        self._downloaded_path: Optional[Path] = None
        self._received_bytes: int = 0
        self._total_bytes: int = 0

    def set_shutdown_callback(self, cb: Callable[[], None]) -> None:
        self._shutdown_cb = cb

    def _detect_safe(self) -> tuple[str, Path, bool, Optional[str]]:
        try:
            mode, storage, can_auto = detect_distribution()
            return mode, storage, can_auto, None
        except ValueError as exc:
            return "installed", get_app_root(), False, str(exc)

    def _status_unlocked(self, mode: str, can_auto: bool, dist_err: Optional[str]) -> dict[str, Any]:
        pct = (
            int(round((self._received_bytes / self._total_bytes) * 100))
            if self._total_bytes > 0
            else None
        )
        return {
            "current_version": get_version(),
            "repository": REPOSITORY,
            "releases_url": RELEASES_URL,
            "mode": mode,
            "can_auto_update": can_auto and dist_err is None,
            "phase": self._phase,
            "error": self._error or dist_err,
            "received_bytes": self._received_bytes,
            "total_bytes": self._total_bytes,
            "percent": pct,
            "ready_to_apply": self._downloaded_path is not None and self._downloaded_path.is_file(),
            "update": dict(self._release) if self._release else None,
        }

    def _read_prior_failure(self, storage: Path) -> Optional[str]:
        """Surface any recorded failure written by apply-update.ps1 during a prior update attempt."""
        failed_path = storage / ".updates" / "failed"
        if not os.path.lexists(failed_path):
            return None
        try:
            _assert_private_path(storage / ".updates", expect_dir=True)
            _assert_private_path(failed_path, expect_dir=False)
            if failed_path.stat().st_size > 16384:
                return None
            text = failed_path.read_text(encoding="utf-8", errors="replace").strip()
            return text[:600] if text else None
        except (OSError, ValueError):
            return None

    def _clear_prior_failure(self, storage: Path) -> None:
        updates_dir = storage / ".updates"
        failed_path = updates_dir / "failed"
        if os.path.lexists(failed_path):
            try:
                _assert_private_path(updates_dir, expect_dir=True)
                _assert_private_path(failed_path, expect_dir=False)
                failed_path.unlink(missing_ok=True)
            except (OSError, ValueError):
                pass

    def get_status(self) -> dict[str, Any]:
        mode, storage, can_auto, dist_err = self._detect_safe()
        prior_err = None
        if can_auto and dist_err is None:
            with self._lock:
                is_idle = self._phase == "idle" and self._error is None
            if is_idle:
                prior_err = self._read_prior_failure(storage)
        with self._lock:
            if prior_err and self._phase == "idle" and self._error is None:
                self._error = f"上次自动更新未完成：{prior_err}"
            return self._status_unlocked(mode, can_auto, dist_err)

    def check(self, use_mirrors: bool = False) -> dict[str, Any]:
        mode, storage, can_auto, dist_err = self._detect_safe()
        if dist_err:
            with self._lock:
                self._phase = "error"
                self._error = dist_err
                return self._status_unlocked(mode, can_auto, dist_err)
        if can_auto:
            self._clear_prior_failure(storage)

        cancel_ev = threading.Event()
        job_id = uuid.uuid4().hex[:12]
        with self._lock:
            if self._phase in ("checking", "downloading", "verifying", "extracting", "installing"):
                return self._status_unlocked(mode, can_auto, dist_err)
            self._active_cancel = cancel_ev
            self._active_job_id = job_id
            self._phase = "checking"
            self._error = None

        try:
            release = check_latest(channel=mode, use_mirrors=use_mirrors, cancel=cancel_ev)
            with self._lock:
                if self._active_job_id != job_id:
                    return self._status_unlocked(mode, can_auto, dist_err)
                self._release = release
                if release:
                    self._phase = "available"
                    self._total_bytes = int(release["size"])
                    self._received_bytes = 0
                else:
                    self._phase = "up-to-date"
                self._active_job_id = None
                return self._status_unlocked(mode, can_auto, dist_err)
        except InterruptedError:
            with self._lock:
                if self._active_job_id == job_id:
                    self._phase = "available" if self._release else "idle"
                    self._active_job_id = None
                return self._status_unlocked(mode, can_auto, dist_err)
        except Exception as exc:
            with self._lock:
                if self._active_job_id == job_id:
                    self._phase = "error"
                    self._error = str(exc) or "检查更新失败"
                    self._active_job_id = None
                return self._status_unlocked(mode, can_auto, dist_err)

    def start_download_and_apply(self, use_mirrors: bool = False) -> dict[str, Any]:
        mode, storage, can_auto, dist_err = self._detect_safe()
        if not can_auto or dist_err:
            raise ValueError(dist_err or "当前开发运行模式不支持自动覆盖安装，请前往发布页下载")

        cancel_ev = threading.Event()
        job_id = uuid.uuid4().hex[:12]
        with self._lock:
            if self._phase in ("checking", "downloading", "verifying", "extracting", "installing"):
                return self._status_unlocked(mode, can_auto, dist_err)
            if not self._release:
                raise ValueError("尚未检测到可安装的更新版本")
            release = dict(self._release)
            self._active_cancel = cancel_ev
            self._active_job_id = job_id
            self._phase = "downloading"
            self._error = None
            self._received_bytes = 0
            self._total_bytes = int(release["size"])
            self._downloaded_path = None
            status = self._status_unlocked(mode, can_auto, dist_err)

        t = threading.Thread(
            target=self._download_verify_and_handoff,
            args=(release, mode, storage, use_mirrors, job_id, cancel_ev),
            name=f"utatan-updater-{job_id}",
            daemon=True,
        )
        t.start()
        return status

    def cancel(self) -> dict[str, Any]:
        mode, _, can_auto, dist_err = self._detect_safe()
        with self._lock:
            if self._active_cancel is not None:
                self._active_cancel.set()
            if self._phase in ("checking", "downloading", "extracting"):
                self._active_job_id = None
                self._phase = "available" if self._release else "idle"
                self._received_bytes = 0
            return self._status_unlocked(mode, can_auto, dist_err)

    def _safe_remove_dir(self, path: Optional[Path]) -> None:
        if path is None or not os.path.lexists(path):
            return
        try:
            _assert_private_path(path, expect_dir=True)
            shutil.rmtree(path, ignore_errors=True)
        except (OSError, ValueError):
            pass

    def _download_verify_and_handoff(
        self,
        release: dict[str, Any],
        mode: str,
        storage: Path,
        use_mirrors: bool,
        job_id: str,
        cancel_ev: threading.Event,
    ) -> None:
        update_dir = storage / ".updates"
        dest: Optional[Path] = None
        dest_part: Optional[Path] = None
        stage_dir: Optional[Path] = None
        replaced_dest = False
        handoff_committed = False
        try:
            if os.path.lexists(storage):
                _assert_private_path(storage, expect_dir=True)
            update_dir.mkdir(parents=True, exist_ok=True)
            _assert_private_path(update_dir, expect_dir=True)

            dest = update_dir / release["asset_name"]
            if os.path.lexists(dest):
                _assert_private_path(dest, expect_dir=False)
            dest_part = update_dir / f"{release['asset_name']}.{job_id}.part"
            if os.path.lexists(dest_part):
                _assert_private_path(dest_part, expect_dir=False)
                dest_part.unlink()

            urls = [release["url"]]
            if use_mirrors:
                mirror_bases = list(release.get("mirror_bases") or []) + [
                    b for b in MIRRORS if b not in (release.get("mirror_bases") or [])
                ]
                urls.extend(f"{base.rstrip('/')}/{release['url']}" for base in mirror_bases)

            downloaded = False
            last_err: Optional[Exception] = None
            for url in urls:
                if cancel_ev.is_set():
                    raise InterruptedError()
                try:
                    hasher = hashlib.sha256()
                    received = 0
                    with _open_url(url, timeout=STREAM_STALL_TIMEOUT) as resp, dest_part.open("wb") as fh:
                        while True:
                            if cancel_ev.is_set():
                                raise InterruptedError()
                            chunk = resp.read(64 * 1024)
                            if not chunk:
                                break
                            received += len(chunk)
                            if received > int(release["size"]):
                                raise ValueError("下载体积超出官方清单声明")
                            fh.write(chunk)
                            hasher.update(chunk)
                            with self._lock:
                                if self._active_job_id == job_id:
                                    self._received_bytes = received
                    if received != int(release["size"]):
                        raise ValueError("下载文件不完整")
                    with self._lock:
                        if self._active_job_id != job_id or cancel_ev.is_set():
                            raise InterruptedError()
                        self._phase = "verifying"
                    if hasher.hexdigest().lower() != release["sha256"]:
                        raise ValueError("SHA-256 校验失败，已拦截异常更新包")
                    downloaded = True
                    break
                except InterruptedError:
                    raise
                except Exception as exc:
                    last_err = exc
                    if dest_part and os.path.lexists(dest_part):
                        try:
                            dest_part.unlink()
                        except OSError:
                            pass
                    with self._lock:
                        if self._active_job_id == job_id:
                            self._received_bytes = 0
                            self._phase = "downloading"
                    continue

            if not downloaded:
                raise ValueError(str(last_err) if last_err else "更新包下载失败")

            if cancel_ev.is_set():
                raise InterruptedError()
            if os.path.lexists(dest):
                _assert_private_path(dest, expect_dir=False)
            os.replace(dest_part, dest)
            dest_part = None
            replaced_dest = True

            self._clear_prior_failure(storage)

            if mode == "installed":
                verify_setup_pe(dest, release["version"])
                self._spawn_and_handshake_helper(
                    mode="installed",
                    version=release["version"],
                    storage=storage,
                    update_dir=update_dir,
                    dest=dest,
                    installer_path=dest,
                    stage_dir=None,
                    job_id=job_id,
                    cancel_ev=cancel_ev,
                )
                handoff_committed = True
            else:
                _assert_private_path(get_app_root(), expect_dir=True)
                entries = validate_portable_zip(dest, release["version"])
                with self._lock:
                    if self._active_job_id != job_id or cancel_ev.is_set():
                        raise InterruptedError()
                    self._phase = "extracting"
                stage_dir = update_dir / f"stage-{release['version']}-{job_id}"
                self._safe_remove_dir(stage_dir)
                stage_dir.mkdir(parents=True, exist_ok=True)
                stage_root_resolved = stage_dir.resolve()
                extracted_bytes = 0
                with zipfile.ZipFile(dest, "r") as zf:
                    for rel, info in entries:
                        if cancel_ev.is_set():
                            raise InterruptedError()
                        target = (stage_dir / rel).resolve()
                        target.relative_to(stage_root_resolved)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(info, "r") as src, target.open("wb") as out:
                            while True:
                                if cancel_ev.is_set():
                                    raise InterruptedError()
                                buf = src.read(256 * 1024)
                                if not buf:
                                    break
                                extracted_bytes += len(buf)
                                if extracted_bytes > MAX_UNZIPPED_BYTES:
                                    raise ValueError("便携更新包实际解压体积超出安全上限")
                                out.write(buf)

                self._spawn_and_handshake_helper(
                    mode="portable",
                    version=release["version"],
                    storage=storage,
                    update_dir=update_dir,
                    dest=dest,
                    installer_path=None,
                    stage_dir=stage_dir,
                    job_id=job_id,
                    cancel_ev=cancel_ev,
                )
                handoff_committed = True

            if self._shutdown_cb is not None:
                threading.Timer(0.8, self._shutdown_cb).start()

        except InterruptedError:
            if dest_part and os.path.lexists(dest_part):
                try:
                    dest_part.unlink()
                except OSError:
                    pass
            if not handoff_committed:
                with self._lock:
                    owns_job = self._active_job_id == job_id
                    if owns_job:
                        self._active_job_id = None
                        self._phase = "available" if self._release else "idle"
                        self._received_bytes = 0
                if owns_job and replaced_dest and dest and os.path.lexists(dest):
                    try:
                        dest.unlink()
                    except OSError:
                        pass
                self._safe_remove_dir(stage_dir)
        except Exception as exc:
            logger.exception("Update failed")
            if dest_part and os.path.lexists(dest_part):
                try:
                    dest_part.unlink()
                except OSError:
                    pass
            if not handoff_committed:
                with self._lock:
                    owns_job = self._active_job_id == job_id
                    if owns_job:
                        self._active_job_id = None
                        self._phase = "error"
                        self._error = str(exc) or "应用更新失败"
                if owns_job and replaced_dest and dest and os.path.lexists(dest):
                    try:
                        dest.unlink()
                    except OSError:
                        pass
                self._safe_remove_dir(stage_dir)

    def _spawn_and_handshake_helper(
        self,
        *,
        mode: str,
        version: str,
        storage: Path,
        update_dir: Path,
        dest: Path,
        installer_path: Optional[Path],
        stage_dir: Optional[Path],
        job_id: str,
        cancel_ev: threading.Event,
    ) -> None:
        """Copy apply-update.ps1 with UTF-8 BOM to update_dir, launch it, and complete ready/running handshake."""
        apply_src = self._find_apply_script()
        _assert_private_path(apply_src, expect_dir=False)

        script_copy = update_dir / "apply-update.ps1"
        if os.path.lexists(script_copy):
            _assert_private_path(script_copy, expect_dir=False)
        raw_script = apply_src.read_bytes()
        if not raw_script.startswith(b"\xef\xbb\xbf"):
            raw_script = b"\xef\xbb\xbf" + raw_script
        script_copy.write_bytes(raw_script)

        ready_file = update_dir / "ready"
        running_file = update_dir / "running"
        for marker in (ready_file, running_file):
            if os.path.lexists(marker):
                _assert_private_path(marker, expect_dir=False)
                marker.unlink(missing_ok=True)

        env = os.environ.copy()
        env.update(
            {
                "UTATAN_UPDATER_MODE": mode,
                "UTATAN_UPDATER_PID": str(os.getpid()),
                "UTATAN_UPDATER_VERSION": version,
                "UTATAN_UPDATER_APP_DIR": str(get_app_root()),
                "UTATAN_UPDATER_STORAGE_DIR": str(storage),
                "UTATAN_UPDATER_UPDATE_DIR": str(update_dir),
                "UTATAN_UPDATER_INSTALLER": str(installer_path) if installer_path else "",
                "UTATAN_UPDATER_NEW_DIR": str(stage_dir) if stage_dir else "",
                "UTATAN_UPDATER_READY": str(ready_file),
                "UTATAN_UPDATER_RUNNING": str(running_file),
            }
        )

        ps_exe = str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe")
        creation_flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        )
        proc = subprocess.Popen(
            [
                ps_exe,
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_copy),
            ],
            env=env,
            creationflags=creation_flags,
            close_fds=True,
        )

        # Handshake step 1: wait up to 15s for helper to write its PID into ready_file
        deadline = time.monotonic() + 15.0
        helper_ready = False
        while time.monotonic() < deadline:
            if cancel_ev.is_set():
                try:
                    proc.terminate()
                except OSError:
                    pass
                raise InterruptedError()
            if ready_file.is_file():
                try:
                    _assert_private_path(ready_file, expect_dir=False)
                    pid_text = ready_file.read_text(encoding="utf-8").strip()
                    if pid_text.isdigit() and int(pid_text) == proc.pid and proc.poll() is None:
                        helper_ready = True
                        break
                except (OSError, ValueError):
                    pass
            if proc.poll() is not None:
                raise ValueError(f"更新辅助进程异常退出（退出码 {proc.returncode}），请检查安全软件拦截或手动安装")
            time.sleep(0.1)

        if not helper_ready:
            try:
                proc.terminate()
            except OSError:
                pass
            raise ValueError("更新辅助进程启动超时，请检查系统 PowerShell 策略或前往发布页手动安装")

        # Irreversible handoff point: atomically lock phase='installing' BEFORE writing running_file
        with self._lock:
            if self._active_job_id != job_id or cancel_ev.is_set():
                try:
                    proc.terminate()
                except OSError:
                    pass
                raise InterruptedError()
            self._downloaded_path = dest
            self._phase = "installing"

        # Handshake step 2: signal helper to wait for our exit and execute installation + relaunch
        tmp_running = update_dir / f"running.{os.getpid()}.tmp"
        tmp_running.write_text(str(os.getpid()), encoding="ascii")
        os.replace(tmp_running, running_file)

    def _find_apply_script(self) -> Path:
        for cand in (
            get_app_root() / "apply-update.ps1",
            get_bundle_root() / "installer" / "apply-update.ps1",
            get_app_root() / "installer" / "apply-update.ps1",
        ):
            if cand.is_file():
                return cand
        raise FileNotFoundError("缺少自动更新辅助脚本 apply-update.ps1")

    def open_release_page(self) -> str:
        with self._lock:
            target = (
                self._release["release_url"]
                if self._release and isinstance(self._release.get("release_url"), str)
                else RELEASES_URL
            )
        if not target.startswith(RELEASES_URL):
            raise ValueError("发布页链接校验失败")
        if hasattr(os, "startfile"):
            os.startfile(target, "open")  # type: ignore[attr-defined]
        return target


update_manager = UpdateManager()
