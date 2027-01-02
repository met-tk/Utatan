"""Standalone stdio <-> Streamable HTTP MCP bridge and secure discovery file helpers."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import secrets
import stat
import sys
import time
import urllib.error
from urllib.parse import urlparse
import urllib.request
from typing import Any, Optional

from app.adapters.in_place_patcher import atomic_write_bytes
from app.ai.schemas import INTERNAL_MCP_TOKEN, MCP_SESSION_TOKEN
from app.core.runtime_paths import get_session_data_dir
from app.core.security import INSTANCE_ID
from app.i18n import lang_context, normalize_lang, t

BRIDGE_FILENAME = "bridge.json"
MAX_BRIDGE_FILE_BYTES = 16 * 1024  # 16 KiB
HTTP_FORWARD_TIMEOUT_SEC = 120.0


def _is_reparse_point(info: os.stat_result) -> bool:
    return bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _is_safe_plain_dir(path: Path) -> bool:
    if not os.path.lexists(path):
        return False
    try:
        info = path.lstat()
    except OSError:
        return False
    return (
        stat.S_ISDIR(info.st_mode)
        and not stat.S_ISLNK(info.st_mode)
        and not _is_reparse_point(info)
    )


def _has_safe_existing_ancestors(path: Path) -> bool:
    cur = path.parent
    while cur != cur.parent:
        if os.path.lexists(cur):
            if not _is_safe_plain_dir(cur):
                return False
        cur = cur.parent
    return True


def _is_owned_by_current_user(path: Path) -> bool:
    """Verify file ownership belongs to the current OS user."""
    if os.name != "nt":
        try:
            return path.lstat().st_uid == os.getuid()
        except (OSError, AttributeError):
            return False

    try:
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        # Retrieve current process user SID via OpenProcessToken + GetTokenInformation(TokenUser=1)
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
        TOKEN_QUERY = 0x0008
        if not advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token_handle)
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
            # First pointer field of TOKEN_USER is SID_AND_ATTRIBUTES.Sid
            cur_user_sid = ctypes.c_void_p.from_buffer(token_buf).value
            if not cur_user_sid:
                return False

            # Retrieve file owner SID via GetNamedSecurityInfoW(SE_FILE_OBJECT=1, OWNER_SECURITY_INFORMATION=1)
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


def _is_safe_regular_bridge_file(path: Path, *, check_owner: bool = True) -> bool:
    if not _has_safe_existing_ancestors(path):
        return False
    if not os.path.lexists(path):
        return False
    try:
        info = path.lstat()
    except OSError:
        return False
    if (
        not stat.S_ISREG(info.st_mode)
        or stat.S_ISLNK(info.st_mode)
        or _is_reparse_point(info)
        or info.st_nlink != 1
        or info.st_size > MAX_BRIDGE_FILE_BYTES
    ):
        return False
    if check_owner and not _is_owned_by_current_user(path):
        return False
    return True


def _validate_loopback_mcp_url(raw_url: str) -> str:
    parsed = urlparse(raw_url.strip())
    if parsed.scheme != "http":
        raise ValueError(t("ai_core.bridge.http_only"))
    if parsed.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError(t("ai_core.bridge.loopback_only"))
    if parsed.port is None or not (1 <= parsed.port <= 65535):
        raise ValueError(t("ai_core.bridge.invalid_port"))
    path = parsed.path or "/api/ai/mcp"
    if not path.startswith("/api/ai/mcp"):
        raise ValueError(t("ai_core.bridge.invalid_path"))
    return f"http://127.0.0.1:{parsed.port}{path}"


def get_bridge_discovery_path(*, create_dir: bool = False) -> Optional[Path]:
    """Return safe path to user-private bridge.json for live Utatan instance discovery."""
    session_dir = get_session_data_dir()
    if session_dir is None:
        return None
    if not _has_safe_existing_ancestors(session_dir):
        return None
    if os.path.lexists(session_dir):
        if not _is_safe_plain_dir(session_dir):
            return None
    else:
        if not create_dir:
            return None
        try:
            session_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        if not _is_safe_plain_dir(session_dir):
            return None
    target = session_dir / BRIDGE_FILENAME
    if os.path.lexists(target) and not _is_safe_regular_bridge_file(target, check_owner=True):
        return None
    return target


def write_bridge_discovery_file(
    port: int,
    token: Optional[str] = None,
    *,
    pid: Optional[int] = None,
) -> Optional[Path]:
    """Atomically write bridge.json in user-private session dir with port and MCP bearer token."""
    if isinstance(port, bool):
        raise ValueError(t("ai_core.bridge.port_must_be_int"))
    port_int = int(port)
    if not (1 <= port_int <= 65535):
        raise ValueError(t("ai_core.bridge.port_out_of_range", port=port_int))
    active_token = (token or MCP_SESSION_TOKEN).strip()
    if not active_token:
        raise ValueError(t("ai_core.bridge.token_empty"))
    if secrets.compare_digest(active_token, INTERNAL_MCP_TOKEN):
        raise ValueError(t("ai_core.bridge.internal_token_forbidden"))

    target = get_bridge_discovery_path(create_dir=True)
    if target is None:
        return None

    payload = {
        "schema_version": "1",
        "port": port_int,
        "url": f"http://127.0.0.1:{port_int}/api/ai/mcp",
        "token": active_token,
        "pid": int(pid if pid is not None else os.getpid()),
        "instance_id": INSTANCE_ID,
        "updated_at": time.time(),
    }
    raw = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    atomic_write_bytes(target, raw)
    if os.name != "nt":
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
    return target


def read_bridge_discovery_file() -> Optional[dict[str, Any]]:
    """Read and strictly verify bridge.json (regular file, no symlink/reparse, same user)."""
    target = get_bridge_discovery_path(create_dir=False)
    if target is None or not os.path.lexists(target):
        return None
    if not _is_safe_regular_bridge_file(target, check_owner=True):
        return None
    try:
        with target.open("rb") as fp:
            raw_bytes = fp.read(MAX_BRIDGE_FILE_BYTES + 1)
        if len(raw_bytes) > MAX_BRIDGE_FILE_BYTES:
            return None
        data = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(data, dict):
            return None
        port = int(data.get("port", 0))
        if not (1 <= port <= 65535):
            return None
        token = str(data.get("token") or "").strip()
        if not token:
            return None
        url = _validate_loopback_mcp_url(
            str(data.get("url") or f"http://127.0.0.1:{port}/api/ai/mcp")
        )
        return {
            "port": port,
            "url": url,
            "token": token,
            "pid": int(data.get("pid", 0) or 0),
            "instance_id": str(data.get("instance_id") or ""),
            "updated_at": float(data.get("updated_at", 0.0) or 0.0),
        }
    except Exception:
        return None


def _read_bridge_pid_unlocked(target: Path) -> Optional[int]:
    """Read integer pid from a verified bridge.json file; returns None if missing/corrupt."""
    try:
        with target.open("rb") as fp:
            raw_bytes = fp.read(MAX_BRIDGE_FILE_BYTES + 1)
        if len(raw_bytes) > MAX_BRIDGE_FILE_BYTES:
            return None
        data = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(data, dict):
            return None
        raw_pid = data.get("pid")
        if isinstance(raw_pid, bool) or raw_pid is None:
            return None
        pid_val = int(raw_pid)
        return pid_val if pid_val > 0 else None
    except Exception:
        return None


def remove_bridge_discovery_file(only_if_pid: Optional[int] = None) -> bool:
    """Safely delete bridge.json on clean application shutdown.

    When `only_if_pid` is provided, only removes the file if its recorded `pid` matches
    `only_if_pid` or the file is corrupted / missing a valid `pid`, preventing an exiting
    older instance from deleting a newly launched instance's discovery metadata.
    """
    target = get_bridge_discovery_path(create_dir=False)
    if target is None or not os.path.lexists(target):
        return False
    if not _is_safe_regular_bridge_file(target, check_owner=True):
        return False
    if only_if_pid is not None:
        recorded_pid = _read_bridge_pid_unlocked(target)
        if recorded_pid is not None and recorded_pid != int(only_if_pid):
            return False
    try:
        target.unlink()
        return True
    except OSError:
        return False


def _resolve_active_endpoint() -> Optional[tuple[str, str]]:
    """Resolve (mcp_url, bearer_token) with strict priority for internal harness env vars."""
    internal_tok = os.environ.get("UTATAN_INTERNAL_MCP_TOKEN", "").strip()
    if internal_tok:
        internal_url = (
            os.environ.get("UTATAN_INTERNAL_MCP_URL", "").strip()
            or os.environ.get("UTATAN_MCP_URL", "").strip()
        )
        if not internal_url:
            return None
        try:
            return _validate_loopback_mcp_url(internal_url), internal_tok
        except ValueError:
            return None

    env_url = os.environ.get("UTATAN_MCP_URL", "").strip()
    env_tok = os.environ.get("UTATAN_MCP_TOKEN", "").strip()
    if env_url and env_tok:
        try:
            return _validate_loopback_mcp_url(env_url), env_tok
        except ValueError:
            return None

    info = read_bridge_discovery_file()
    if info is None:
        return None
    return str(info["url"]), str(info["token"])


def forward_jsonrpc_over_http(
    raw_json_bytes: bytes,
    *,
    url: str,
    token: str,
    mcp_session_id: Optional[str] = None,
    source: str = "external_mcp",
    timeout_sec: float = HTTP_FORWARD_TIMEOUT_SEC,
) -> tuple[int, bytes, Optional[str]]:
    """Forward a raw JSON-RPC payload to the local Streamable HTTP MCP endpoint."""
    safe_url = _validate_loopback_mcp_url(url)
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {token}",
        "X-Utatan-MCP-Source": source,
    }
    if mcp_session_id:
        headers["Mcp-Session-Id"] = mcp_session_id
    env_lang = normalize_lang(os.environ.get("UTATAN_LANG"))
    if env_lang is not None:
        headers["X-Utatan-Lang"] = env_lang

    # Bypass system HTTP proxies strictly for loopback communication
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(safe_url, data=raw_json_bytes, headers=headers, method="POST")
    try:
        with opener.open(req, timeout=timeout_sec) as resp:
            status = int(getattr(resp, "status", 200))
            body = resp.read()
            new_sid = resp.headers.get("Mcp-Session-Id") or mcp_session_id
            return status, body, new_sid
    except urllib.error.HTTPError as exc:
        body = exc.read() if exc.fp is not None else b""
        return int(exc.code), body, mcp_session_id


def _write_stdout_line_utf8(text: str) -> None:
    payload = text + "\n"
    out_buf = getattr(sys.stdout, "buffer", None)
    if out_buf is not None:
        out_buf.write(payload.encode("utf-8"))
        out_buf.flush()
    else:
        sys.stdout.write(payload)
        sys.stdout.flush()


def _write_stdout_json(obj: Any) -> None:
    line = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    _write_stdout_line_utf8(line)


def _extract_request_id(raw_bytes: bytes) -> tuple[bool, Any]:
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
        if isinstance(parsed, dict) and "id" in parsed and parsed["id"] is not None:
            return True, parsed["id"]
    except Exception:
        pass
    return False, None


def _read_next_stdio_message(stdin_buf: Any) -> Optional[bytes]:
    """Read one JSON-RPC message from stdin (supports newline-delimited JSON and Content-Length framing)."""
    while True:
        line = stdin_buf.readline()
        if not line:
            return None
        stripped = line.strip()
        if not stripped:
            continue
        low = stripped.lower()
        if low.startswith(b"content-length:"):
            try:
                content_len = int(stripped.split(b":", 1)[1].strip())
            except ValueError:
                continue
            # Consume remaining header lines until blank separator line
            while True:
                hdr = stdin_buf.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            if content_len <= 0 or content_len > 2 * 1024 * 1024:
                continue
            return stdin_buf.read(content_len)
        return stripped


def run_stdio_bridge(source: Optional[str] = None) -> int:
    """Run clean stdio <-> loopback HTTP MCP bridge loop (zero non-JSON stdout output)."""
    default_src = "acp" if os.environ.get("UTATAN_INTERNAL_MCP_TOKEN", "").strip() else "external_mcp"
    eff_source = (source or os.environ.get("UTATAN_MCP_SOURCE") or default_src).strip() or default_src
    stdin_buf = getattr(sys.stdin, "buffer", None)
    if stdin_buf is None:
        return 1

    endpoint = _resolve_active_endpoint()
    mcp_session_id: Optional[str] = None
    env_lang = os.environ.get("UTATAN_LANG", "").strip() or None

    with lang_context(env_lang):
        while True:
            raw_msg = _read_next_stdio_message(stdin_buf)
            if raw_msg is None:
                break

            if endpoint is None:
                endpoint = _resolve_active_endpoint()

            if endpoint is None:
                has_id, req_id = _extract_request_id(raw_msg)
                if has_id:
                    _write_stdout_json(
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "error": {
                                "code": -32001,
                                "message": t("ai_core.bridge.no_instance"),
                            },
                        }
                    )
                continue

            url, token = endpoint
            try:
                status, body, mcp_session_id = forward_jsonrpc_over_http(
                    raw_msg,
                    url=url,
                    token=token,
                    mcp_session_id=mcp_session_id,
                    source=eff_source,
                )
            except (urllib.error.URLError, OSError, TimeoutError):
                # Re-discover once in case Utatan restarted on a different loopback port
                refreshed = _resolve_active_endpoint()
                if refreshed is not None and refreshed != endpoint:
                    endpoint = refreshed
                    mcp_session_id = None
                    try:
                        status, body, mcp_session_id = forward_jsonrpc_over_http(
                            raw_msg,
                            url=endpoint[0],
                            token=endpoint[1],
                            mcp_session_id=None,
                            source=eff_source,
                        )
                    except Exception as exc2:
                        has_id, req_id = _extract_request_id(raw_msg)
                        if has_id:
                            _write_stdout_json(
                                {
                                    "jsonrpc": "2.0",
                                    "id": req_id,
                                    "error": {
                                        "code": -32002,
                                        "message": t("ai_core.bridge.connect_failed_detail", detail=exc2),
                                    },
                                }
                            )
                        continue
                else:
                    has_id, req_id = _extract_request_id(raw_msg)
                    if has_id:
                        _write_stdout_json(
                            {
                                "jsonrpc": "2.0",
                                "id": req_id,
                                "error": {
                                    "code": -32002,
                                    "message": t("ai_core.bridge.connect_failed"),
                                },
                            }
                        )
                    continue

            if status == 202 or not body.strip():
                continue

            if status >= 400:
                try:
                    parsed_err = json.loads(body.decode("utf-8"))
                    if isinstance(parsed_err, dict) and parsed_err.get("jsonrpc") == "2.0":
                        _write_stdout_json(parsed_err)
                        continue
                except Exception:
                    pass
                has_id, req_id = _extract_request_id(raw_msg)
                if has_id:
                    _write_stdout_json(
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "error": {
                                "code": -32003,
                                "message": t("ai_core.bridge.http_error", status=status),
                            },
                        }
                    )
                continue

            try:
                parsed_ok = json.loads(body.decode("utf-8"))
                _write_stdout_json(parsed_ok)
            except Exception:
                text_out = body.decode("utf-8", errors="replace").strip()
                if text_out:
                    _write_stdout_line_utf8(text_out)

    return 0


if __name__ == "__main__":
    raise SystemExit(run_stdio_bridge())
