"""Subprocess lifecycle guard (Windows Job Objects), safe argv launch, sandbox dir, and CLI detection."""

from __future__ import annotations

import asyncio
import ctypes
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from app.core.runtime_paths import get_session_data_dir
from app.core.security import is_reparse_or_symlink, reject_network_or_device_path
from app.i18n import get_current_lang, t

logger = logging.getLogger("utatan.ai.process_guard")

# Windows Job Object constants
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

_VERSION_RE = re.compile(r"(\d+\.\d+\.\d+(?:-[0-9A-Za-z.\-]+)?)")
# Block Windows cmd.exe metacharacters (BatBadBut mitigation)
_CMD_META_RE = re.compile(r'[\r\n\x00&|<>^%!\"`]')
_NPM_SHIM_JS_RE = re.compile(
    r'"%dp0%\\([^"\r\n]+\.(?:c?m?js))"',
    re.IGNORECASE,
)


def _win_kernel32() -> ctypes.WinDLL:
    return ctypes.WinDLL("kernel32", use_last_error=True)


def _resolve_npm_cmd_shim_to_node(cmd_path: Path) -> Optional[list[str]]:
    """Safely resolve a standard npm .cmd shim to [node.exe, script.js] without spawning cmd.exe."""
    try:
        if not cmd_path.is_file() or is_reparse_or_symlink(cmd_path):
            return None
        if cmd_path.stat().st_size > 16 * 1024:
            return None
        text = cmd_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None

    match = _NPM_SHIM_JS_RE.search(text)
    if not match:
        return None

    rel_script = match.group(1).replace("\\", os.sep)
    base_dir = cmd_path.resolve().parent
    try:
        script_path = (base_dir / rel_script).resolve()
    except OSError:
        return None

    # Ensure resolved script remains inside shim directory and is a plain regular file
    try:
        script_path.relative_to(base_dir)
    except ValueError:
        return None
    if not script_path.is_file() or is_reparse_or_symlink(script_path):
        return None

    local_node = base_dir / "node.exe"
    if local_node.is_file() and not is_reparse_or_symlink(local_node):
        node_exe = str(local_node.resolve())
    else:
        found_node = shutil.which("node")
        if not found_node:
            return None
        node_exe = str(Path(found_node).resolve())

    return [node_exe, str(script_path)]


def build_safe_subprocess_argv(
    exe_path: str,
    extra_args: Sequence[str] = (),
) -> list[str]:
    """Construct an exec argv safely, eliminating Windows cmd.exe BatBadBut injection vectors."""
    reject_network_or_device_path(exe_path)
    clean_exe = exe_path.strip().strip('"').strip("'").strip()
    reject_network_or_device_path(clean_exe)
    args_list = [str(a) for a in extra_args]
    for arg in args_list:
        if "\x00" in arg:
            raise ValueError(t("ai_core.proc.arg_nul"))

    path_obj = Path(clean_exe)
    if os.name == "nt" and path_obj.suffix.lower() in (".cmd", ".bat"):
        node_entry = _resolve_npm_cmd_shim_to_node(path_obj)
        if node_entry is not None:
            return [*node_entry, *args_list]
        # Strict fallback: refuse any cmd.exe metacharacters in batch path or any argument
        if _CMD_META_RE.search(clean_exe):
            raise ValueError(t("ai_core.proc.batch_path_unsafe"))
        for arg in args_list:
            if _CMD_META_RE.search(arg):
                raise ValueError(t("ai_core.proc.batch_arg_unsafe"))
        return ["cmd.exe", "/d", "/c", clean_exe, *args_list]

    return [clean_exe, *args_list]


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class WindowsJobObject:
    """Wraps a Windows Job Object configured with KILL_ON_JOB_CLOSE."""

    def __init__(self) -> None:
        self._handle: Optional[int] = None
        self._lock = threading.Lock()
        if os.name != "nt":
            return

        kernel32 = _win_kernel32()
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            logger.warning("CreateJobObjectW failed (code=%s)", ctypes.get_last_error())
            return

        info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = kernel32.SetInformationJobObject(
            job,
            _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            logger.warning("SetInformationJobObject failed (code=%s)", ctypes.get_last_error())
            kernel32.CloseHandle(job)
            return
        self._handle = int(job)

    def __del__(self) -> None:
        try:
            self.terminate_and_close()
        except Exception:
            pass

    @property
    def handle(self) -> Optional[int]:
        return self._handle

    def assign_pid(self, pid: int) -> bool:
        if os.name != "nt" or not self._handle or pid <= 0:
            return False
        with self._lock:
            if not self._handle:
                return False
            kernel32 = _win_kernel32()
            kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL

            hproc = kernel32.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, pid)
            if not hproc:
                logger.debug("OpenProcess failed for pid=%s (code=%s)", pid, ctypes.get_last_error())
                return False
            try:
                ok = bool(kernel32.AssignProcessToJobObject(wintypes.HANDLE(self._handle), hproc))
                if not ok:
                    logger.debug(
                        "AssignProcessToJobObject failed for pid=%s (code=%s)",
                        pid,
                        ctypes.get_last_error(),
                    )
                return ok
            finally:
                kernel32.CloseHandle(hproc)

    def terminate_and_close(self) -> None:
        if os.name != "nt":
            return
        with self._lock:
            handle = self._handle
            self._handle = None
        if not handle:
            return
        kernel32 = _win_kernel32()
        kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        try:
            kernel32.TerminateJobObject(wintypes.HANDLE(handle), 1)
        except Exception:
            pass
        try:
            kernel32.CloseHandle(wintypes.HANDLE(handle))
        except Exception:
            pass


_REGISTRY_LOCK = threading.Lock()
_MANAGED_PROCESSES: set["ManagedSubprocess"] = set()


class ManagedSubprocess:
    """Async subprocess wrapper bound to a Windows Job Object and global shutdown registry."""

    def __init__(
        self,
        args: Sequence[str],
        *,
        cwd: Optional[Path | str] = None,
        env: Optional[Mapping[str, str]] = None,
        name: str = "harness",
        limit: int = 16 * 1024 * 1024,
    ) -> None:
        self.args = [str(a) for a in args]
        self.cwd = str(cwd) if cwd is not None else str(get_ai_sandbox_dir())
        self.env = dict(env) if env is not None else None
        self.name = name
        self.limit = limit
        self.process: Optional[asyncio.subprocess.Process] = None
        self._job: Optional[WindowsJobObject] = None
        self._closed = False

    async def start(self) -> asyncio.subprocess.Process:
        if self.process is not None and self.process.returncode is None:
            return self.process

        # Release any stale Job Object handle before respawning
        if self._job is not None:
            self._job.terminate_and_close()
            self._job = None

        kwargs: dict[str, Any] = {
            "stdin": asyncio.subprocess.PIPE,
            "stdout": asyncio.subprocess.PIPE,
            "stderr": asyncio.subprocess.PIPE,
            "cwd": self.cwd,
            "env": self.env,
            "limit": self.limit,
        }
        if os.name == "nt":
            kwargs["creationflags"] = _CREATE_NO_WINDOW

        self._job = WindowsJobObject() if os.name == "nt" else None
        try:
            proc = await asyncio.create_subprocess_exec(*self.args, **kwargs)
        except Exception:
            if self._job is not None:
                self._job.terminate_and_close()
                self._job = None
            raise

        self.process = proc
        self._closed = False
        if self._job is not None and proc.pid:
            self._job.assign_pid(proc.pid)

        with _REGISTRY_LOCK:
            _MANAGED_PROCESSES.add(self)
        return proc

    @property
    def pid(self) -> Optional[int]:
        return self.process.pid if self.process is not None else None

    @property
    def is_running(self) -> bool:
        return self.process is not None and self.process.returncode is None

    async def terminate(self, timeout: float = 3.0) -> None:
        proc = self.process
        job = self._job
        self._closed = True
        with _REGISTRY_LOCK:
            _MANAGED_PROCESSES.discard(self)

        if proc is not None:
            try:
                if proc.stdin is not None and not proc.stdin.is_closing():
                    proc.stdin.close()
            except Exception:
                pass
            if proc.returncode is None:
                try:
                    proc.terminate()
                except ProcessLookupError:
                    pass
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(proc.wait(), timeout=timeout)
                except asyncio.TimeoutError:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                    try:
                        await asyncio.wait_for(proc.wait(), timeout=1.5)
                    except Exception:
                        pass
            transport = getattr(proc, "_transport", None)
            if transport is not None:
                try:
                    transport.close()
                except Exception:
                    pass

        if job is not None:
            job.terminate_and_close()
            self._job = None

    def terminate_sync(self) -> None:
        """Best-effort synchronous termination used during process exit / lifespan shutdown."""
        proc = self.process
        job = self._job
        self._closed = True
        with _REGISTRY_LOCK:
            _MANAGED_PROCESSES.discard(self)

        if job is not None:
            job.terminate_and_close()
            self._job = None

        if proc is not None and proc.returncode is None:
            try:
                proc.kill()
            except Exception:
                pass


def terminate_all_managed_processes() -> int:
    """Reliably terminate all managed AI harness subprocesses and their child process trees."""
    with _REGISTRY_LOCK:
        items = list(_MANAGED_PROCESSES)
        _MANAGED_PROCESSES.clear()
    count = 0
    for item in items:
        try:
            item.terminate_sync()
            count += 1
        except Exception as exc:
            logger.debug("Error terminating managed process %s: %s", item.name, exc)
    return count


def get_ai_sandbox_dir() -> Path:
    """Create and return an isolated empty sandbox directory under session_data_dir for harnesses."""
    base = get_session_data_dir()
    if base is None:
        fallback = Path.home() / ".utatan_ai_sandbox"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback
    sandbox = base / "ai_sandbox"
    if os.path.lexists(sandbox):
        if is_reparse_or_symlink(sandbox):
            raise ValueError(t("ai_core.proc.sandbox_symlink"))
        info = sandbox.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError(t("ai_core.proc.sandbox_not_dir"))
        return sandbox
    sandbox.mkdir(parents=True, exist_ok=True)
    if is_reparse_or_symlink(sandbox):
        raise ValueError(t("ai_core.proc.sandbox_unsafe"))
    return sandbox


def _probe_binary_version(exe_path: str, timeout: float = 3.0) -> tuple[bool, str, str]:
    """Run `<exe> --version` safely without creating a console window or risking cmd.exe injection."""
    if not exe_path:
        return False, "", t("ai_core.proc.exe_not_found")
    try:
        cmd = build_safe_subprocess_argv(exe_path, ("--version",))
    except ValueError as exc:
        return False, "", str(exc)

    path_obj = Path(exe_path.strip().strip('"').strip("'").strip())
    if not path_obj.is_file():
        return False, "", t("ai_core.proc.path_not_exist")

    kwargs: dict[str, Any] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": timeout,
    }
    if os.name == "nt":
        kwargs["creationflags"] = _CREATE_NO_WINDOW

    try:
        proc = subprocess.run(cmd, **kwargs)
        combined = f"{proc.stdout or ''}\n{proc.stderr or ''}".strip()
        match = _VERSION_RE.search(combined)
        version = match.group(1) if match else (combined.splitlines()[0][:64] if combined else "")
        if proc.returncode == 0:
            return True, version, ""
        return False, version, t("ai_core.proc.probe_exit_code", code=proc.returncode)
    except subprocess.TimeoutExpired:
        return False, "", t("ai_core.proc.probe_timeout")
    except OSError as exc:
        return False, "", t("ai_core.proc.launch_failed", detail=exc)


def _dedupe_existing_paths(candidates: Sequence[Optional[str | Path]]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for raw in candidates:
        if not raw:
            continue
        s = str(raw).strip()
        if not s:
            continue
        try:
            reject_network_or_device_path(s)
            clean_s = s.strip('"').strip("'").strip()
            p = Path(os.path.expandvars(clean_s)).expanduser()
            if not p.is_file():
                continue
            resolved = str(p.resolve())
        except Exception:
            continue
        key = os.path.normcase(resolved)
        if key not in seen:
            seen.add(key)
            result.append(resolved)
    return result


_DETECT_CACHE_LOCK = threading.Lock()
_DETECT_CACHE_TS: float = 0.0
_DETECT_CACHE_KEY: str = ""
_DETECT_CACHE_RESULT: Optional[dict[str, dict[str, Any]]] = None
_DETECT_CACHE_TTL_SEC = 45.0


def detect_local_harnesses(
    overrides: Optional[Mapping[str, str]] = None,
    *,
    force_refresh: bool = False,
) -> dict[str, dict[str, Any]]:
    """Scan PATH and common Windows locations for local Antigravity (agy), Codex, and ACP CLIs."""
    global _DETECT_CACHE_TS, _DETECT_CACHE_KEY, _DETECT_CACHE_RESULT

    norm_overrides = {
        k: str(v).strip()
        for k, v in (overrides or {}).items()
        if isinstance(k, str) and isinstance(v, str) and v.strip()
    }
    cache_key = repr((get_current_lang(), sorted(norm_overrides.items())))
    now = time.monotonic()
    with _DETECT_CACHE_LOCK:
        if (
            not force_refresh
            and _DETECT_CACHE_RESULT is not None
            and _DETECT_CACHE_KEY == cache_key
            and (now - _DETECT_CACHE_TS) < _DETECT_CACHE_TTL_SEC
        ):
            return {k: dict(v) for k, v in _DETECT_CACHE_RESULT.items()}

    local_appdata = os.environ.get("LOCALAPPDATA", "")
    appdata = os.environ.get("APPDATA", "")
    userprofile = os.environ.get("USERPROFILE", str(Path.home()))

    agy_candidates = _dedupe_existing_paths([
        norm_overrides.get("antigravity") or norm_overrides.get("agy"),
        shutil.which("agy"),
        Path(local_appdata) / "agy" / "bin" / "agy.exe" if local_appdata else None,
        Path(local_appdata) / "Programs" / "Antigravity" / "agy.exe" if local_appdata else None,
        Path(local_appdata) / "Microsoft" / "WindowsApps" / "agy.exe" if local_appdata else None,
        Path(appdata) / "npm" / "agy.cmd" if appdata else None,
    ])

    raw_codex_candidates = _dedupe_existing_paths([
        norm_overrides.get("codex"),
        shutil.which("codex"),
        Path(userprofile) / ".codex" / "plugins" / ".plugin-appserver" / "codex.exe",
        Path(local_appdata) / "Microsoft" / "WindowsApps" / "codex.exe" if local_appdata else None,
        Path(appdata) / "npm" / "codex.cmd" if appdata else None,
        Path(local_appdata) / "Programs" / "Codex" / "codex.exe" if local_appdata else None,
        Path(userprofile) / ".codex" / ".sandbox-bin" / "codex.exe",
    ])
    if not norm_overrides.get("codex") and len(raw_codex_candidates) > 1:
        def _codex_rank(exe_str: str) -> tuple[int, int]:
            p = Path(exe_str)
            has_host = 0 if (p.parent / "codex-code-mode-host.exe").is_file() else 1
            is_sandbox_bin = 1 if ".sandbox-bin" in str(p).lower() else 0
            return (has_host, is_sandbox_bin)

        codex_candidates = sorted(raw_codex_candidates, key=_codex_rank)
    else:
        codex_candidates = raw_codex_candidates

    extra_acp_candidates = _dedupe_existing_paths([
        norm_overrides.get("acp"),
        shutil.which("codex-acp"),
        shutil.which("claude-code-acp"),
        shutil.which("gemini"),
        Path(appdata) / "npm" / "codex-acp.cmd" if appdata else None,
        Path(appdata) / "npm" / "claude-code-acp.cmd" if appdata else None,
        Path(appdata) / "npm" / "gemini.cmd" if appdata else None,
    ])

    def _build_entry(
        label: str,
        candidates: list[str],
        override_path: Optional[str],
    ) -> dict[str, Any]:
        if override_path:
            try:
                reject_network_or_device_path(override_path)
            except ValueError as exc:
                return {
                    "name": label,
                    "installed": False,
                    "ready": False,
                    "path": override_path,
                    "version": "",
                    "candidates": candidates,
                    "error": str(exc),
                }
            cleaned_ov = override_path.strip().strip('"').strip("'").strip()
            if not Path(os.path.expandvars(cleaned_ov)).expanduser().is_file():
                return {
                    "name": label,
                    "installed": False,
                    "ready": False,
                    "path": override_path,
                    "version": "",
                    "candidates": candidates,
                    "error": t("ai_core.proc.override_not_exist"),
                }
        chosen = candidates[0] if candidates else ""
        if not chosen:
            return {
                "name": label,
                "installed": False,
                "ready": False,
                "path": "",
                "version": "",
                "candidates": [],
                "error": t("ai_core.proc.cli_not_detected"),
            }
        ok, version, err = _probe_binary_version(chosen)
        return {
            "name": label,
            "installed": True,
            "ready": ok,
            "path": chosen,
            "version": version,
            "candidates": candidates,
            "error": err,
        }

    result = {
        "antigravity": _build_entry(
            "Antigravity CLI (agy)",
            agy_candidates,
            norm_overrides.get("antigravity") or norm_overrides.get("agy"),
        ),
        "codex": _build_entry(
            "Codex CLI (codex)",
            codex_candidates,
            norm_overrides.get("codex"),
        ),
        "acp": _build_entry(
            "Custom ACP CLI",
            extra_acp_candidates,
            norm_overrides.get("acp"),
        ),
    }

    with _DETECT_CACHE_LOCK:
        _DETECT_CACHE_TS = time.monotonic()
        _DETECT_CACHE_KEY = cache_key
        _DETECT_CACHE_RESULT = {k: dict(v) for k, v in result.items()}
    return result


def get_stdio_mcp_bridge_command() -> list[str]:
    """Build the command argv to launch Utatan's local stdio MCP bridge."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--mcp-stdio"]
    return [sys.executable, "-m", "app.ai.mcp_stdio_bridge"]
